#!/usr/bin/env python3
"""Verify bilingual alignment and assemble the Harbor deliverables.

Required work files: case_manifest.json and translations.json. segments.json is
strongly recommended for coverage checks; glossary.json and contract_values.json
are optional. Outputs result.json, bilingual_alignment.md, verification_report.md,
and evidence_map.json. Pure standard library; no network access.
"""
import argparse
from collections import Counter
import json
import os
import re
import sys

QUALIFIERS = {
    "uncertain": ["尚不清楚", "不确定", "未知"], "unclear": ["尚不清楚", "不清楚"],
    "may": ["可能", "可"], "might": ["可能"], "could": ["可能", "可以"],
    "possibly": ["可能"], "perhaps": ["也许", "可能"], "potentially": ["潜在", "可能"],
    "suggest": ["提示", "表明", "暗示"], "imply": ["暗示", "意味着", "提示"],
    "indicate": ["提示", "表明", "显示"], "show": ["表明", "显示"],
    "demonstrate": ["表明", "显示", "证明"], "confirm": ["证实", "确认"],
    "prove": ["证明"], "establish": ["确立", "证实"],
    "associated": ["相关", "关联"], "correlated": ["相关"],
    "although": ["尽管", "虽然"], "whereas": ["而", "然而"],
    "however": ["然而", "但是"], "despite": ["尽管", "虽然"],
    "preliminary": ["初步"], "in vitro": ["体外", "离体"], "in vivo": ["体内", "在体"],
}
NEGATION = {
    "not": ["不", "未", "没有", "无", "非"], "no": ["无", "没有", "不", "非"],
    "without": ["不", "无", "未", "没有"], "never": ["从不", "从未", "绝不"],
    "none": ["没有", "无", "均不", "无一"], "cannot": ["不能", "无法", "不可能"],
    "only": ["仅", "只", "只有"], "except": ["除", "除了"], "unless": ["除非"],
}
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?")


def load_json(path, default=None):
    if not os.path.isfile(path):
        return default
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def compact(value):
    return re.sub(r"\s+", "", value or "")


def normalize_number(value):
    return value.replace(",", "")


def check_numbers(src, tgt):
    source_numbers = Counter(normalize_number(item) for item in NUMBER_RE.findall(src))
    target_numbers = Counter(normalize_number(item) for item in NUMBER_RE.findall(tgt))
    missing = []
    for number, count in source_numbers.items():
        deficit = count - target_numbers.get(number, 0)
        if deficit > 0:
            missing.extend([number] * deficit)
    return missing


def check_citations(src, tgt):
    missing = []
    target_compact = compact(tgt)
    patterns = [
        r"\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]",
        r"\b[A-Z][A-Za-z'-]+(?:\s+et\s+al\.)?,\s*(?:19|20)\d{2}[a-z]?\b",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, src):
            if compact(match.group(0)) not in target_compact:
                missing.append(match.group(0))
    return missing


def check_figrefs(src, tgt):
    missing = []
    target_compact = compact(tgt)
    pattern = r"(?:Fig(?:ure)?\.?|Table|Eq(?:uation)?\.?)\s*\(?\s*(\d+[a-z]?(?:\s*[-,–]\s*\d+[a-z]?)?)\s*\)?"
    for match in re.finditer(pattern, src, re.I):
        numbers = re.findall(r"\d+[a-z]?", match.group(1))
        if numbers and not all(number in target_compact for number in numbers):
            missing.append(match.group(0))
    return missing


def check_formulas(src, tgt):
    """Check explicit TeX delimiters; layout-mangled equations still need review."""
    target_compact = compact(tgt)
    missing = []
    for pattern in (r"\$[^$]+\$", r"\\\(.+?\\\)", r"\\\[.+?\\\]"):
        for match in re.finditer(pattern, src, re.S):
            if compact(match.group(0)) not in target_compact:
                missing.append(match.group(0))
    return missing


def check_negation(src, tgt):
    issues = []
    for token in re.findall(r"[A-Za-z]+", src):
        low = token.lower()
        if low in NEGATION and not any(hint in tgt for hint in NEGATION[low]):
            issues.append(token)
    return issues


def check_qualifiers(src, tgt):
    issues = []
    low_src = src.lower()
    for key, hints in QUALIFIERS.items():
        if re.search(r"\b" + re.escape(key) + r"\b", low_src):
            if not any(hint in tgt for hint in hints):
                issues.append(key)
    return issues


def glossary_consistency(seg, glossary):
    src = seg.get("source") or ""
    tgt = seg.get("target") or ""
    problems = []
    for term, target in glossary.items():
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
        if re.search(pattern, src, re.I) and target not in tgt:
            problems.append({"term": term, "expected": target})
    return problems


def contract_fields(contract):
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if name:
                    fields.append(str(name))
        return fields
    if not isinstance(contract, dict):
        return []
    for key in ("properties", "fields"):
        value = contract.get(key)
        if isinstance(value, dict):
            return [str(name) for name in value]
        if isinstance(value, list):
            return contract_fields(value)
    required = contract.get("required")
    if isinstance(required, list) and all(isinstance(item, str) for item in required):
        return list(required)
    metadata = {"description", "title", "type", "additionalProperties", "$schema"}
    return [str(key) for key in contract if key not in metadata]


def add_review(review, item, loc, reason, suggestion):
    review.append({"item": item, "loc": loc, "reason": reason, "suggestion": suggestion})


def map_contract_field(field, values):
    low = field.lower()
    direct = {
        "case_id", "status", "status_reason", "language_direction", "scope",
        "sources", "evidence", "uncertainty", "change_records", "artifacts",
        "translation", "terminology_table", "verification_report",
    }
    if field in direct:
        return values.get(field)
    if any(key in low for key in ("glossary", "terminology", "term_table")) or "术语" in field or "词表" in field:
        return values["terminology_table"]
    if any(key in low for key in ("bilingual", "translation", "segments", "alignment")) or any(key in field for key in ("译文", "翻译", "对照", "段落")):
        if any(key in low for key in ("file", "path", "artifact")) or "文件" in field or "路径" in field:
            return "bilingual_alignment.md"
        return values["translation"]
    if any(key in low for key in ("verification", "review", "check")) or any(key in field for key in ("核验", "审校", "检查")):
        if any(key in low for key in ("file", "path", "artifact")) or "文件" in field or "路径" in field:
            return "verification_report.md"
        return values["verification_report"]
    if "evidence" in low or "证据" in field:
        if any(key in low for key in ("file", "path", "artifact")) or "文件" in field or "路径" in field:
            return "evidence_map.json"
        return values["evidence"]
    if any(key in low for key in ("summary", "coverage")) or any(key in field for key in ("摘要", "覆盖", "统计")):
        return values["verification_report"]["summary"]
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    try:
        manifest = load_json(os.path.join(args.work, "case_manifest.json"), {}) or {}
        segment_data = load_json(os.path.join(args.work, "segments.json"), {}) or {}
        translation_data = load_json(os.path.join(args.work, "translations.json"), {}) or {}
        glossary_data = load_json(os.path.join(args.work, "glossary.json"), {"terms": []}) or {"terms": []}
        contract_values = load_json(os.path.join(args.work, "contract_values.json"), {}) or {}
        if not isinstance(translation_data, dict) or not isinstance(translation_data.get("segments", []), list):
            raise ValueError("translations.json must contain a segments array")
        if not isinstance(contract_values, dict):
            raise ValueError("contract_values.json must be a JSON object")

        os.makedirs(args.output, exist_ok=True)
        case_id = manifest.get("case_id")
        contract = manifest.get("output_contract") or {}
        fields = contract_fields(contract)
        source_segments = segment_data.get("segments", []) or []
        translations = translation_data.get("segments", []) or []
        source_ids = [item.get("seg_id") for item in source_segments if item.get("seg_id")]
        source_id_set = set(source_ids)

        raw_unit_ids = [item.get("seg_id") for item in translations if item.get("seg_id")]
        duplicated_units = sorted(key for key, count in Counter(raw_unit_ids).items() if count > 1)
        covered_ids = []
        for unit in translations:
            ids = unit.get("source_ids") or ([unit.get("seg_id")] if unit.get("seg_id") else [])
            if not isinstance(ids, list):
                raise ValueError(f"source_ids must be an array for {unit.get('seg_id')}")
            covered_ids.extend(str(item) for item in ids if item)
        duplicated_sources = sorted(key for key, count in Counter(covered_ids).items() if count > 1)
        covered_set = set(covered_ids)
        missing = [item for item in source_ids if item not in covered_set]
        extra = sorted(item for item in covered_set if source_id_set and item not in source_id_set)

        terms = glossary_data.get("terms", []) or []
        locked_glossary = {
            item["source"]: item["target"] for item in terms
            if item.get("source") and item.get("target") and item.get("status") == "locked"
        }
        review = []
        out_segments = []
        for unit in translations:
            sid = unit.get("seg_id")
            src = unit.get("source") or ""
            tgt = unit.get("target") or ""
            loc = unit.get("locator") or sid
            flags = unit.get("flags") or []
            if not sid or not src:
                add_review(review, "对齐字段", loc, "译文单元缺 seg_id 或 source", "补齐原文与对齐标识")
            if not tgt:
                add_review(review, "未译段", loc, "无译文", "补译或说明无法翻译的原因")
                out_segments.append({
                    "seg_id": sid, "source_ids": unit.get("source_ids") or [sid],
                    "page": unit.get("page"), "kind": unit.get("kind"), "loc": unit.get("locator"),
                    "src": src, "tgt": "", "status": "untranslated", "flags": flags,
                    "verification": {key: "warn" for key in ("numbers", "citations", "figrefs", "formulas", "negation", "qualifiers", "referents")},
                })
                continue

            miss_num = check_numbers(src, tgt)
            miss_cit = check_citations(src, tgt)
            miss_fig = check_figrefs(src, tgt)
            miss_formula = check_formulas(src, tgt)
            miss_neg = check_negation(src, tgt)
            miss_qua = check_qualifiers(src, tgt)
            glossary_problems = glossary_consistency(unit, locked_glossary)
            verification = {
                "numbers": "ok" if not miss_num else "warn",
                "citations": "ok" if not miss_cit else "warn",
                "figrefs": "ok" if not miss_fig else "warn",
                "formulas": "ok" if not miss_formula else "warn",
                "negation": "ok" if not miss_neg else "warn",
                "qualifiers": "ok" if not miss_qua else "warn",
                "referents": "ok" if not flags else "warn",
            }
            out_segments.append({
                "seg_id": sid, "source_ids": unit.get("source_ids") or [sid],
                "page": unit.get("page"), "kind": unit.get("kind"), "loc": unit.get("locator"),
                "src": src, "tgt": tgt, "rationale": unit.get("rationale"),
                "sentences": unit.get("sentences"), "flags": flags, "verification": verification,
            })
            checks = [
                ("数字/单位", miss_num, "核对数值、符号、数量级与单位是否守恒"),
                ("文献引用", miss_cit, "引用标记与作者-年份应原位保留"),
                ("图表/公式编号", miss_fig, "编号与指向应保留"),
                ("显式公式", miss_formula, "核对 TeX 或公式转写是否完整"),
                ("否定/限定", miss_neg, "核对否定与限定范围"),
                ("限定强度", miss_qua, "不得删除或提升断言强度"),
            ]
            for item, missing_items, suggestion in checks:
                if missing_items:
                    add_review(review, item, loc, "译文中未找到：" + ", ".join(sorted(set(missing_items))), suggestion)
            for problem in glossary_problems:
                add_review(review, "术语一致性", loc, f"{problem['term']} 未用锁定译名 {problem['expected']}", "按术语表回填或记录有依据的例外")

        if not source_ids:
            add_review(review, "覆盖核验", None, "segments.json 缺失或为空，无法证明原文段落覆盖完整", "运行 extract_pdf.py 或手工提供带 seg_id 的原文段落清单")
        for item in missing:
            add_review(review, "漏译/未对齐", item, "原文 seg_id 未被任何译文单元覆盖", "补译；合并段用 source_ids 列出全部原文 seg_id")
        for item in extra:
            add_review(review, "额外对齐", item, "译文引用了原文清单之外的 seg_id", "核对段号")
        for item in duplicated_sources:
            add_review(review, "重复对齐", item, "同一原文 seg_id 被多个译文单元覆盖", "去重或说明有意的分段关系")
        for item in duplicated_units:
            add_review(review, "重复段号", item, "译文单元 seg_id 重复", "为每个译文单元使用唯一 seg_id")
        if not case_id:
            add_review(review, "输入标识", None, "case_id 缺失", "从 case.json 回填")

        terminology_table = [{
            "src": item.get("source"), "tgt": item.get("target"),
            "abbrev": item.get("abbrev") or (item.get("source") if item.get("kind") == "acronym" else None),
            "first_use": item.get("first_use") or ("page " + str(min(item["pages"])) if item.get("pages") else None),
            "note": item.get("rationale") or item.get("note"), "status": item.get("status"),
        } for item in terms]
        for item in terms:
            if item.get("status") in ("review", "proposed"):
                add_review(review, "术语未锁定", item.get("first_use"), f"{item.get('source')} status={item.get('status')}", "确认译名后设为 locked，或保留不确定说明")

        title_unit = next((item for item in out_segments if item.get("kind") == "title"), None)
        translation = {
            "title": ({"src": title_unit.get("src"), "tgt": title_unit.get("tgt"), "loc": title_unit.get("loc")} if title_unit else None),
            "segments": out_segments,
            "figures_tables": [{
                "kind": item.get("kind"), "ref": item.get("seg_id"), "loc": item.get("loc"),
                "src": item.get("src"), "tgt": item.get("tgt"),
            } for item in out_segments if item.get("kind") in ("caption", "formula", "table")],
            "references": [{
                "id": item.get("seg_id"), "loc": item.get("loc"), "src": item.get("src"), "tgt": item.get("tgt"),
                "parsed": False, "note": "参考文献条目按原文保留，解析状态需人工核对",
            } for item in out_segments if item.get("kind") == "reference"],
        }
        translated_source_count = len(covered_set & source_id_set) if source_id_set else sum(1 for item in out_segments if item.get("tgt"))
        verification_report = {
            "summary": {
                "segments_total": len(source_ids), "segments_translated": translated_source_count,
                "translation_units": len(translations), "terms_locked": len(locked_glossary),
                "human_review_items": len(review), "missing": missing, "extra": extra,
                "duplicated_sources": duplicated_sources, "duplicated_units": duplicated_units,
            },
            "needs_human_review": review,
        }
        evidence = [{
            "seg_id": item.get("seg_id"), "source_ids": item.get("source_ids"),
            "page": item.get("page"), "locator": item.get("loc"),
            "source_quote": item.get("src"), "target": item.get("tgt"),
        } for item in out_segments]
        uncertainty = []
        for unit in translations:
            for flag in unit.get("flags") or []:
                uncertainty.append({"item": str(flag), "loc": unit.get("locator") or unit.get("seg_id")})
        for item in terms:
            if item.get("status") in ("review", "proposed"):
                uncertainty.append({"item": "术语未锁定", "term": item.get("source"), "reason": f"status={item.get('status')}"})

        artifact_names = ["bilingual_alignment.md", "verification_report.md", "evidence_map.json", "result.json"]
        result = {
            "case_id": case_id,
            "status": "partial",
            "language_direction": manifest.get("language_direction") or translation_data.get("language_direction") or "en2zh",
            "scope": manifest.get("scope") or translation_data.get("scope") or "见 task.md",
            "translation": translation,
            "terminology_table": terminology_table,
            "verification_report": verification_report,
            "sources": manifest.get("files") or ([{"path": segment_data.get("pdf"), "type": "pdf"}] if segment_data.get("pdf") else []),
            "evidence": evidence,
            "uncertainty": uncertainty,
            "change_records": [{
                "id": "assemble-1", "step": "verify_and_assemble",
                "note": "由脚本执行确定性对齐与守恒检查；warn 表示需人工核对，不等于已确认翻译错误。",
            }],
            "artifacts": artifact_names,
            "output_contract": {},
        }

        unmapped_fields = []
        for field in fields:
            if field in contract_values:
                value = contract_values[field]
            else:
                value = map_contract_field(field, result)
                if value is None and field not in result and field != "status_reason":
                    unmapped_fields.append(field)
            result["output_contract"][field] = value
            result[field] = value
        if unmapped_fields:
            add_review(review, "输出契约", None, "以下字段需显式赋值：" + ", ".join(unmapped_fields), "在 contract_values.json 中按 task.md 提供值后重新装配")
            verification_report["summary"]["human_review_items"] = len(review)

        if not translations:
            status, reason = "failed", "translations.json 缺失或为空，未生成任何译文段"
        elif missing or extra or duplicated_sources or duplicated_units or not source_ids or review or unmapped_fields:
            status, reason = "partial", f"存在 {len(review)} 项待确认或覆盖/契约问题"
        else:
            status, reason = "success", ""
        result["status"] = status
        if reason:
            result["status_reason"] = reason
        # Keep mirrored status fields synchronized after final status is known.
        for field in fields:
            if field == "status" and field not in contract_values:
                result["output_contract"][field] = status
                result[field] = status
            elif field == "status_reason" and field not in contract_values:
                result["output_contract"][field] = reason
                result[field] = reason

        with open(os.path.join(args.output, "bilingual_alignment.md"), "w", encoding="utf-8") as handle:
            handle.write("# 双语对照译文\n\n")
            for item in out_segments:
                handle.write(f"## {item.get('seg_id')}（第 {item.get('page')} 页 · {item.get('kind') or ''}）\n\n")
                handle.write(f"- 定位：{item.get('loc') or ''}\n- 原文：{item.get('src') or ''}\n- 译文：{item.get('tgt') or ''}\n")
                if item.get("rationale"):
                    handle.write(f"- 依据：{item['rationale']}\n")
                if item.get("flags"):
                    handle.write(f"- 标注：{'；'.join(item['flags'])}\n")
                handle.write("\n")
        with open(os.path.join(args.output, "verification_report.md"), "w", encoding="utf-8") as handle:
            handle.write(f"# 译文核验报告\n\n状态：{status}\n\n")
            handle.write("## 覆盖\n\n")
            handle.write(f"- 原文段：{len(source_ids)}\n- 已覆盖原文段：{translated_source_count}\n- 漏译/未对齐：{len(missing)}\n- 重复对齐：{len(duplicated_sources)}\n\n")
            handle.write("## 待人工确认\n\n")
            if review:
                for item in review:
                    handle.write(f"- [{item.get('item')}] {item.get('loc')}：{item.get('reason')} → {item.get('suggestion')}\n")
            else:
                handle.write("无\n")
        with open(os.path.join(args.output, "evidence_map.json"), "w", encoding="utf-8") as handle:
            json.dump(evidence, handle, ensure_ascii=False, indent=2)
        with open(os.path.join(args.output, "result.json"), "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)

        print(json.dumps({
            "status": status, "status_reason": reason,
            "summary": verification_report["summary"], "unmapped_contract_fields": unmapped_fields,
            "output": args.output, "artifacts": artifact_names,
        }, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"ERROR: assembly failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
