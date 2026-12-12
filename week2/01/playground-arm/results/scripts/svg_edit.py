#!/usr/bin/env python3
"""对已有 SVG 做局部保源修改（source-preserving edit）。

用途：修改已有可编辑源文件时，只改变任务要求的目标元素，尽量保留非目标对象的
结构、坐标、样式和 ID；修改前后做差异检查，防止"局部改标签"被执行为"整张重画"。

patch JSON 格式：
{
  "edits": [
    {"op": "set_text", "target": "entity-e1-label", "value": "转录因子 X"},
    {"op": "set_attr", "target": "entity-e1-box", "attr": "fill", "value": "#f0f6ff"},
    {"op": "set_attr", "target": "entity-e2-box", "attr": "stroke", "value": "#d1242f"},
    {"op": "relabel_relation", "target": "r1", "type": "inhibition"},
    {"op": "remove", "target": "entity-e3"}
  ]
}

- set_text：修改 <text> 内容（标签保源改名）。
- set_attr：修改任意元素的一个属性（如 fill/stroke/坐标）。
- relabel_relation：改变一条关系边的类型（如 抑制->激活），按原 source/target 锚点重建
  边的线型与箭头，其余不变。
- remove：删除目标元素子树。

差异检查：递归比较所有带 id 的元素子树签名；未被任何 patch 指定的元素若发生改变，
会作为 warning 报告（--strict 时退出非 0），便于发现"整张重画"。

用法：
  python3 svg_edit.py --input in.svg --patch patch.json --out out.svg [--diff-json diff.json] [--strict]
退出码：0 = 成功；1 = patch 引用缺失或 strict 下发现非目标变化；2 = 参数/文件错误。
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grammar

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def _local(tag):
    return tag.split("}", 1)[1] if "}" in tag else tag


def _signature(el):
    """递归子树签名：用于判断元素是否被改动。"""
    return (
        _local(el.tag),
        tuple(sorted(el.attrib.items())),
        (el.text or "").strip(),
        tuple(_signature(c) for c in list(el)),
    )


def _id_map(root):
    """返回 {id: element}，只取有 id 属性的元素。"""
    m = {}
    for el in root.iter():
        if el.attrib.get("id"):
            m[el.attrib["id"]] = el
    return m


def _parse(path):
    try:
        return ET.parse(path)
    except ET.ParseError as e:
        print("错误：SVG 解析失败: %s" % e, file=sys.stderr)
        sys.exit(2)


def _find_box(root, entity_id):
    """找到 entity-<id>-box 的 <rect>，返回 (x,y,w,h) 浮点元组或 None。"""
    for el in root.iter():
        if _local(el.tag) == "rect" and el.attrib.get("id") == "entity-%s-box" % entity_id:
            try:
                return (float(el.attrib["x"]), float(el.attrib["y"]),
                        float(el.attrib.get("width", 0)), float(el.attrib.get("height", 0)))
            except (KeyError, ValueError):
                return None
    return None


def _arrow_points(tip_x, tip_y, dx, dy, size=10):
    import math
    length = math.hypot(dx, dy)
    if length < 1e-6:
        dx, dy = 1, 0
        length = 1
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    bx, by = tip_x - ux * size, tip_y - uy * size
    return (tip_x, tip_y), (bx + px * size * 0.55, by + py * size * 0.55), (bx - px * size * 0.55, by - py * size * 0.55)


def _rebuild_edge(root, rel_el, new_type):
    """按原 source/target 实体框锚点重建一条关系边（<g> 子元素）。"""
    src = rel_el.attrib.get("data-source")
    tgt = rel_el.attrib.get("data-target")
    if not src or not tgt:
        print("错误：关系边缺少 data-source/data-target，无法重建: %s" % rel_el.attrib.get("id"), file=sys.stderr)
        return False
    sb = _find_box(root, src)
    tb = _find_box(root, tgt)
    if sb is None or tb is None:
        print("错误：找不到实体框 %s 或 %s，无法重建边 %s" % (src, tgt, rel_el.attrib.get("id")), file=sys.stderr)
        return False
    x1, y1 = sb[0] + sb[2], sb[1] + sb[3] / 2
    x2, y2 = tb[0], tb[1] + tb[3] / 2
    dx, dy = x2 - x1, y2 - y1
    info = grammar.RELATION_TYPES[new_type]
    color = info["color"]
    stroke = info["stroke"]
    dash = "" if stroke == "solid" else ("stroke-dasharray=\"8,5\"" if stroke == "dashed" else "stroke-dasharray=\"2,4\"")

    # 清空原 <g> 子元素
    for c in list(rel_el):
        rel_el.remove(c)

    def add(tag, attrib, text=None):
        sub = ET.SubElement(rel_el, "{%s}%s" % (SVG_NS, tag), attrib)
        if text is not None:
            sub.text = text
        return sub

    arrow = info["arrow"]
    if arrow == "none":
        add("line", {"x1": "%.1f" % x1, "y1": "%.1f" % y1, "x2": "%.1f" % x2, "y2": "%.1f" % y2,
                     "stroke": color, "stroke-width": "2", "fill": "none", "stroke-dasharray": dash.replace("stroke-dasharray=\"", "").replace("\"", "") or None})
    elif arrow == "bar":
        add("line", {"x1": "%.1f" % x1, "y1": "%.1f" % y1, "x2": "%.1f" % (x2 - 6), "y2": "%.1f" % y2,
                     "stroke": color, "stroke-width": "2", "fill": "none"})
        import math
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        add("line", {"x1": "%.1f" % (x2 - ux * 3 + px * 6), "y1": "%.1f" % (y2 - uy * 3 + py * 6),
                     "x2": "%.1f" % (x2 - ux * 3 - px * 6), "y2": "%.1f" % (y2 - uy * 3 - py * 6),
                     "stroke": color, "stroke-width": "2.5"})
    elif arrow == "arrow-double":
        import math
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        for off in (-2.5, 2.5):
            add("line", {"x1": "%.1f" % (x1 + px * off), "y1": "%.1f" % (y1 + py * off),
                         "x2": "%.1f" % (x2 - 8 + px * off), "y2": "%.1f" % (y2 - 8 + py * off),
                         "stroke": color, "stroke-width": "1.4", "fill": "none"})
        pts = _arrow_points(x2, y2, dx, dy, 10)
        add("polygon", {"points": " ".join("%.1f,%.1f" % p for p in pts), "fill": color})
    else:
        add("line", {"x1": "%.1f" % x1, "y1": "%.1f" % y1, "x2": "%.1f" % (x2 - 2), "y2": "%.1f" % y2,
                     "stroke": color, "stroke-width": "2", "fill": "none"})
        pts = _arrow_points(x2, y2, dx, dy, 10)
        add("polygon", {"points": " ".join("%.1f,%.1f" % p for p in pts), "fill": color})

    rel_el.attrib["data-rel-type"] = new_type
    return True


def main():
    ap = argparse.ArgumentParser(description="对已有 SVG 做局部保源修改")
    ap.add_argument("--input", required=True, help="输入 SVG 路径")
    ap.add_argument("--patch", required=True, help="patch JSON 路径")
    ap.add_argument("--out", required=True, help="输出 SVG 路径")
    ap.add_argument("--diff-json", help="把差异报告写入 JSON 文件")
    ap.add_argument("--strict", action="store_true", help="非目标元素被改动时报错")
    args = ap.parse_args()

    if not os.path.isfile(args.input):
        print("错误：输入 SVG 不存在: %s" % args.input, file=sys.stderr)
        sys.exit(2)
    if not os.path.isfile(args.patch):
        print("错误：patch 不存在: %s" % args.patch, file=sys.stderr)
        sys.exit(2)
    try:
        with open(args.patch, "r", encoding="utf-8") as f:
            patch = json.load(f)
    except Exception as e:
        print("错误：patch JSON 解析失败: %s" % e, file=sys.stderr)
        sys.exit(2)

    tree = _parse(args.input)
    root = tree.getroot()
    before = {k: _signature(v) for k, v in _id_map(root).items()}

    edits = patch.get("edits", [])
    if not isinstance(edits, list) or not edits:
        print("错误：patch.edits 必须是非空数组", file=sys.stderr)
        sys.exit(2)

    affected_ids = set()
    changes = []
    for i, e in enumerate(edits):
        op = e.get("op")
        target = e.get("target")
        if not op or not target:
            print("错误：edits[%d] 缺少 op/target" % i, file=sys.stderr)
            sys.exit(2)
        if op == "relabel_relation":
            tid = target if target.startswith("rel-") else "rel-" + target
            el = None
            for it in root.iter():
                if it.attrib.get("id") == tid:
                    el = it
                    break
            if el is None:
                print("错误：找不到关系边 %s" % tid, file=sys.stderr)
                sys.exit(1)
            new_type = e.get("type")
            if new_type not in grammar.ALLOWED_RELATION_TYPES:
                print("错误：未知关系类型 %s" % new_type, file=sys.stderr)
                sys.exit(1)
            if not _rebuild_edge(root, el, new_type):
                sys.exit(1)
            affected_ids.add(tid)
            changes.append({"op": op, "target": tid, "type": new_type})
        elif op == "set_text":
            el = None
            for it in root.iter():
                if it.attrib.get("id") == target:
                    el = it
                    break
            if el is None:
                print("错误：找不到元素 %s" % target, file=sys.stderr)
                sys.exit(1)
            el.text = str(e.get("value", ""))
            affected_ids.add(target)
            changes.append({"op": op, "target": target})
        elif op == "set_attr":
            el = None
            for it in root.iter():
                if it.attrib.get("id") == target:
                    el = it
                    break
            if el is None:
                print("错误：找不到元素 %s" % target, file=sys.stderr)
                sys.exit(1)
            attr = e.get("attr")
            if not attr:
                print("错误：set_attr 需要 attr 字段", file=sys.stderr)
                sys.exit(2)
            el.attrib[attr] = str(e.get("value", ""))
            affected_ids.add(target)
            changes.append({"op": op, "target": target, "attr": attr})
        elif op == "remove":
            el = None
            for it in root.iter():
                if it.attrib.get("id") == target:
                    el = it
                    break
            if el is None:
                print("错误：找不到元素 %s" % target, file=sys.stderr)
                sys.exit(1)
            parent = None
            for p in root.iter():
                if el in list(p):
                    parent = p
                    break
            if parent is not None:
                parent.remove(el)
            affected_ids.add(target)
            changes.append({"op": op, "target": target})
        else:
            print("错误：未知 op: %s" % op, file=sys.stderr)
            sys.exit(2)

    # 差异检查：受 patch 影响的元素及其祖先（<g> 容器）的子树变化是预期的，
    # 只有既非目标、又非目标祖先的元素发生变化才报告。
    parent_of = {}
    for p in root.iter():
        for c in list(p):
            parent_of[c] = p

    def _ancestors(el):
        out = set()
        cur = el
        while cur is not None:
            cur = parent_of.get(cur)
            if cur is not None and cur.attrib.get("id"):
                out.add(cur.attrib["id"])
        return out

    allowed_ids = set(affected_ids)
    for it in root.iter():
        if it.attrib.get("id") in affected_ids:
            allowed_ids |= _ancestors(it)

    after = {k: _signature(v) for k, v in _id_map(root).items()}
    changed_non_target = []
    for k in before:
        if k in allowed_ids:
            continue
        if k not in after:
            changed_non_target.append({"id": k, "change": "removed"})
        elif after[k] != before[k]:
            changed_non_target.append({"id": k, "change": "modified"})

    diff_report = {"changes": changes, "changed_non_target": changed_non_target}

    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    tree.write(args.out, encoding="utf-8", xml_declaration=True)

    if args.diff_json:
        with open(args.diff_json, "w", encoding="utf-8") as f:
            json.dump(diff_report, f, ensure_ascii=False, indent=2)

    print("已应用 %d 处修改，输出: %s" % (len(changes), args.out))
    for c in changes:
        print("  - %s %s" % (c["op"], c["target"]))
    if changed_non_target:
        print("WARNING: 以下非目标元素发生改变（%d 项）：" % len(changed_non_target))
        for c in changed_non_target:
            print("  - %s: %s" % (c["id"], c["change"]))
    else:
        print("差异检查通过：非目标元素均未改变（保源修改）。")

    if args.strict and changed_non_target:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
