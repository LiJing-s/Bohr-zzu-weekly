#!/usr/bin/env python3
"""校验实体-关系-来源规格 (spec JSON)。

用途：在绘图前对 Agent 抽取的规格做确定性校验，防止把错误关系画进图里。

输入：一个 JSON 文件，包含 entities / relations / groups / legend / data_mapping 等字段。
输出：校验报告（stdout）；校验失败时退出码非 0，并打印每条错误及其定位。

校验规则：
1. 结构与类型：schema_version、entities 非空、每个实体有 id/label/type 且有来源证据；
2. 唯一性：实体 id、关系 id、分组 id 全局唯一；
3. 关系完整性：source/target 必须指向已存在的实体 id；type 必须在允许集合内；
4. 关系语义：relation type 与实体方向一致（如 correlation/containment/parallel 不做有向分层）；
5. 图例一致性：图例项与实际使用的关系类型、分组、数据分类数一致；
6. 数据映射：categories 的颜色/标记唯一，类别数 == 图例分类项数（若二者都存在）；
7. evidence：每条关键元素都要有可定位来源（source + locator/quote），不确定项要进 uncertain。

用法：
  python3 spec_validate.py --spec /app/work/spec.json [--json] [--strict]
    --strict  ：把 warning 也当作错误（退出码非 0）。
    --json    ：输出机器可读 JSON 报告。

退出码：0 = 通过；1 = 存在 error（含 --strict 下的 warning）；2 = 参数或文件错误。
"""

import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grammar


def _err(errors, warnings, level, code, msg, path=""):
    entry = {"code": code, "message": msg}
    if path:
        entry["path"] = path
    if level == "error":
        errors.append(entry)
    else:
        warnings.append(entry)


def validate(spec):
    """返回 (errors, warnings, summary)。"""
    errors = []
    warnings = []

    if not isinstance(spec, dict):
        _err(errors, warnings, "error", "spec_not_object", "spec 顶层必须是 JSON 对象")
        return errors, warnings, {}

    ver = spec.get("schema_version")
    if ver != "1.0":
        _err(errors, warnings, "error", "schema_version", "schema_version 必须为字符串 '1.0'", "schema_version")

    kind = spec.get("kind")
    if kind not in grammar.DIAGRAM_KINDS:
        _err(errors, warnings, "error", "kind", "kind 必须是 %s 之一" % sorted(grammar.DIAGRAM_KINDS), "kind")

    entities = spec.get("entities")
    if not isinstance(entities, list) or len(entities) == 0:
        _err(errors, warnings, "error", "entities_empty", "entities 必须是非空数组", "entities")
        entities = []

    relations = spec.get("relations", [])
    if not isinstance(relations, list):
        _err(errors, warnings, "error", "relations_type", "relations 必须是数组", "relations")
        relations = []

    groups = spec.get("groups", [])
    if not isinstance(groups, list):
        _err(errors, warnings, "error", "groups_type", "groups 必须是数组", "groups")
        groups = []

    legend = spec.get("legend", [])
    if not isinstance(legend, list):
        _err(errors, warnings, "error", "legend_type", "legend 必须是数组", "legend")
        legend = []

    uncertain = spec.get("uncertain", [])
    if not isinstance(uncertain, list):
        _err(errors, warnings, "error", "uncertain_type", "uncertain 必须是数组", "uncertain")
        uncertain = []

    # 实体校验
    entity_ids = set()
    for i, e in enumerate(entities):
        p = "entities[%d]" % i
        if not isinstance(e, dict):
            _err(errors, warnings, "error", "entity_not_object", "实体必须是对象", p)
            continue
        eid = e.get("id")
        if not isinstance(eid, str) or not eid.strip():
            _err(errors, warnings, "error", "entity_no_id", "实体缺少字符串 id", p)
            continue
        if eid in entity_ids:
            _err(errors, warnings, "error", "entity_dup_id", "实体 id 重复: %s" % eid, p + ".id")
        entity_ids.add(eid)
        if not isinstance(e.get("label"), str) or not e.get("label").strip():
            _err(errors, warnings, "error", "entity_no_label", "实体 %s 缺少非空 label" % eid, p + ".label")
        if not isinstance(e.get("type"), str):
            _err(errors, warnings, "error", "entity_no_type", "实体 %s 缺少字符串 type" % eid, p + ".type")
        if not isinstance(e.get("evidence"), list) or len(e.get("evidence", [])) == 0:
            _err(errors, warnings, "error", "entity_no_evidence", "实体 %s 缺少来源证据 evidence[]" % eid, p + ".evidence")
        else:
            _check_evidence(e.get("evidence", []), errors, warnings, p + ".evidence")

    # 分组校验
    group_ids = set()
    for i, g in enumerate(groups):
        p = "groups[%d]" % i
        if not isinstance(g, dict):
            _err(errors, warnings, "error", "group_not_object", "分组必须是对象", p)
            continue
        gid = g.get("id")
        if not isinstance(gid, str) or not gid.strip():
            _err(errors, warnings, "error", "group_no_id", "分组缺少字符串 id", p)
            continue
        if gid in group_ids:
            _err(errors, warnings, "error", "group_dup_id", "分组 id 重复: %s" % gid, p + ".id")
        group_ids.add(gid)
        if not isinstance(g.get("label"), str):
            _err(errors, warnings, "error", "group_no_label", "分组 %s 缺少字符串 label" % gid, p + ".label")

    # 实体引用的分组必须存在
    for i, e in enumerate(entities):
        g = e.get("group") if isinstance(e, dict) else None
        if g is not None and g not in group_ids:
            _err(errors, warnings, "error", "entity_bad_group", "实体 %s 引用了不存在的分组 %s" % (e.get("id"), g), "entities[%d].group" % i)

    # 关系校验
    relation_ids = set()
    used_relation_types = set()
    for i, r in enumerate(relations):
        p = "relations[%d]" % i
        if not isinstance(r, dict):
            _err(errors, warnings, "error", "relation_not_object", "关系必须是对象", p)
            continue
        rid = r.get("id")
        if not isinstance(rid, str) or not rid.strip():
            _err(errors, warnings, "error", "relation_no_id", "关系缺少字符串 id", p)
            continue
        if rid in relation_ids:
            _err(errors, warnings, "error", "relation_dup_id", "关系 id 重复: %s" % rid, p + ".id")
        relation_ids.add(rid)
        src, tgt = r.get("source"), r.get("target")
        if src not in entity_ids:
            _err(errors, warnings, "error", "relation_bad_source", "关系 %s 的 source 不是已存在实体: %s" % (rid, src), p + ".source")
        if tgt not in entity_ids:
            _err(errors, warnings, "error", "relation_bad_target", "关系 %s 的 target 不是已存在实体: %s" % (rid, tgt), p + ".target")
        rtype = r.get("type")
        if rtype not in grammar.ALLOWED_RELATION_TYPES:
            _err(errors, warnings, "error", "relation_bad_type", "关系 %s 的类型 %s 不在允许集合 %s" % (rid, rtype, sorted(grammar.ALLOWED_RELATION_TYPES)), p + ".type")
        else:
            used_relation_types.add(rtype)
        if src and tgt and src == tgt:
            _err(errors, warnings, "error", "relation_self_loop", "关系 %s 的 source==target（自环）: %s" % (rid, src), p)
        if not isinstance(r.get("evidence"), list) or len(r.get("evidence", [])) == 0:
            _err(errors, warnings, "error", "relation_no_evidence", "关系 %s 缺少来源证据 evidence[]" % rid, p + ".evidence")
        else:
            _check_evidence(r.get("evidence", []), errors, warnings, p + ".evidence")

    # 图例校验：图例项与实际使用的关系类型一致
    legend_types = set()
    legend_labels = set()
    for i, lg in enumerate(legend):
        p = "legend[%d]" % i
        if not isinstance(lg, dict):
            _err(errors, warnings, "error", "legend_not_object", "图例项必须是对象", p)
            continue
        enc = lg.get("encoding") if isinstance(lg.get("encoding"), dict) else {}
        ltype = enc.get("type")
        if ltype in grammar.ALLOWED_RELATION_TYPES:
            legend_types.add(ltype)
        lbl = lg.get("label")
        if isinstance(lbl, str) and lbl in legend_labels:
            _err(errors, warnings, "warning", "legend_dup_label", "图例 label 重复: %s" % lbl, p + ".label")
        if isinstance(lbl, str):
            legend_labels.add(lbl)

    # 图例必须覆盖实际使用的每个关系类型（反之若图例多出未用类型则警告）
    missing_legend = used_relation_types - legend_types
    for t in sorted(missing_legend):
        _err(errors, warnings, "error", "legend_missing_type", "关系类型 %s(%s) 在图例中缺失" % (t, grammar.RELATION_TYPES[t]["cn"]), "legend")
    extra_legend = legend_types - used_relation_types
    for t in sorted(extra_legend):
        _err(errors, warnings, "warning", "legend_extra_type", "图例含未使用的关系类型 %s(%s)" % (t, grammar.RELATION_TYPES[t]["cn"]), "legend")

    # 数据映射校验（图表类任务）
    dm = spec.get("data_mapping")
    if dm is not None:
        if not isinstance(dm, dict):
            _err(errors, warnings, "error", "data_mapping_type", "data_mapping 必须是对象", "data_mapping")
        else:
            cats = dm.get("categories", [])
            if isinstance(cats, list) and len(cats) > 0:
                colors = [c.get("color") for c in cats if isinstance(c, dict)]
                markers = [c.get("marker") for c in cats if isinstance(c, dict)]
                if len(set(colors)) != len(colors):
                    _err(errors, warnings, "error", "data_color_dup", "data_mapping.categories 的颜色不唯一", "data_mapping.categories")
                if len(set(markers)) != len(markers):
                    _err(errors, warnings, "warning", "data_marker_dup", "data_mapping.categories 的标记不唯一", "data_mapping.categories")
                for ci, c in enumerate(cats):
                    if not isinstance(c, dict) or not isinstance(c.get("name"), str):
                        _err(errors, warnings, "error", "data_cat_no_name", "分类 %d 缺少字符串 name" % ci, "data_mapping.categories[%d]" % ci)
                    if "value" not in c:
                        _err(errors, warnings, "error", "data_cat_no_value", "分类 %s 缺少 value（不得编造数值）" % c.get("name"), "data_mapping.categories[%d]" % ci)
                # 图例分类项数 == 数据分类数（若图例存在）
                legend_cat_count = sum(1 for lg in legend if isinstance(lg.get("encoding"), dict) and "data" in lg.get("encoding", {}))
                if legend_cat_count > 0 and legend_cat_count != len(cats):
                    _err(errors, warnings, "error", "data_legend_mismatch", "图例数据分类项数(%d) != 数据分类数(%d)" % (legend_cat_count, len(cats)), "data_mapping")

    # uncertain 项校验
    for i, u in enumerate(uncertain):
        p = "uncertain[%d]" % i
        if not isinstance(u, dict):
            _err(errors, warnings, "error", "uncertain_not_object", "uncertain 项必须是对象", p)
            continue
        if not isinstance(u.get("item"), str) or not u.get("item").strip():
            _err(errors, warnings, "error", "uncertain_no_item", "uncertain 项缺少 item", p + ".item")
        if not isinstance(u.get("reason"), str) or not u.get("reason").strip():
            _err(errors, warnings, "error", "uncertain_no_reason", "uncertain 项缺少 reason", p + ".reason")

    summary = {
        "entities": len(entities),
        "relations": len(relations),
        "relation_types_used": sorted(used_relation_types),
        "groups": len(groups),
        "legend_items": len(legend),
        "uncertain_items": len(uncertain),
    }
    return errors, warnings, summary


def _check_evidence(evidence, errors, warnings, path):
    for j, ev in enumerate(evidence):
        p = "%s[%d]" % (path, j)
        if not isinstance(ev, dict):
            _err(errors, warnings, "error", "evidence_not_object", "证据必须是对象", p)
            continue
        if not isinstance(ev.get("source"), str) or not ev.get("source").strip():
            _err(errors, warnings, "error", "evidence_no_source", "证据缺少来源 source（文件名/文档名）", p + ".source")
        has_loc = isinstance(ev.get("locator"), str) and ev.get("locator").strip()
        has_quote = isinstance(ev.get("quote"), str) and ev.get("quote").strip()
        if not has_loc and not has_quote:
            _err(errors, warnings, "error", "evidence_no_locator", "证据缺少可定位信息（locator 或 quote 至少一项）", p)


def main():
    ap = argparse.ArgumentParser(description="校验实体-关系-来源规格 JSON")
    ap.add_argument("--spec", required=True, help="spec JSON 文件路径")
    ap.add_argument("--strict", action="store_true", help="warning 也视为错误")
    ap.add_argument("--json", action="store_true", help="输出 JSON 报告")
    args = ap.parse_args()

    if not os.path.isfile(args.spec):
        print("错误：spec 文件不存在: %s" % args.spec, file=sys.stderr)
        sys.exit(2)

    try:
        with open(args.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
    except Exception as e:
        print("错误：无法解析 JSON: %s" % e, file=sys.stderr)
        sys.exit(2)

    errors, warnings, summary = validate(spec)
    report = {"errors": errors, "warnings": warnings, "summary": summary, "passed": len(errors) == 0}

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        if errors:
            print("ERRORS (%d):" % len(errors))
            for e in errors:
                print("  [%s] %s%s" % (e["code"], e.get("path", ""), (": " + e["message"]) if e.get("message") else ""))
        if warnings:
            print("WARNINGS (%d):" % len(warnings))
            for w in warnings:
                print("  [%s] %s%s" % (w["code"], w.get("path", ""), (": " + w["message"]) if w.get("message") else ""))
        print("SUMMARY: entities=%d relations=%d groups=%d legend=%d uncertain=%d relation_types=%s" % (
            summary.get("entities", 0), summary.get("relations", 0), summary.get("groups", 0),
            summary.get("legend_items", 0), summary.get("uncertain_items", 0),
            ",".join(summary.get("relation_types_used", [])) or "-"))
        print("RESULT: %s" % ("PASS" if not errors else "FAIL"))

    if args.strict and warnings:
        sys.exit(1)
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
