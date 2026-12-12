#!/usr/bin/env python3
"""把实体-关系-来源规格 (spec JSON) 渲染成结构化可编辑 SVG。

生成的 SVG 满足：
- 文字全部保留为 <text> 元素（不转路径、不栅格化），字体族可替换；
- 实体、连接线、箭头、图例、分组使用有意义的分组和稳定 id（entity-<id>、rel-<id>、
  legend-<id>、group-<id>），便于后续局部修改；
- 箭头用显式 polygon/line 绘制（不依赖 <marker>），在 LibreOffice / 浏览器 /
  cairosvg 中都能正确渲染方向；
- 激活、抑制、因果、相关、包含、并列、上下游、时序、转化 使用不同视觉编码；
- 图例由实际使用的关系类型自动生成，保证图例与图内编码一致。

用法：
  python3 svg_build.py --spec spec.json --out figure.svg [--png-preview-dir DIR]
退出码：0 = 成功；1 = spec 校验失败；2 = 参数/文件错误。
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import grammar
from spec_validate import validate as spec_validate


# ---------- 文本宽度估算（用于盒子自适应，避免文字溢出） ----------
def _char_width(ch, font_size):
    o = ord(ch)
    # 粗略：中日韩全角字符按 font_size，其他按 0.55 * font_size
    if (0x4E00 <= o <= 0x9FFF) or (0x3000 <= o <= 0x303F) or (0xFF00 <= o <= 0xFFEF):
        return font_size
    return 0.55 * font_size


def text_width(s, font_size):
    return sum(_char_width(c, font_size) for c in s)


def escape_xml(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


# ---------- 布局 ----------
class Entity:
    def __init__(self, spec, idx):
        self.id = spec["id"]
        self.label = spec.get("label", "")
        self.type = spec.get("type", "other")
        self.group = spec.get("group")
        self.idx = idx
        self.x = None
        self.y = None
        self.w = None
        self.h = None
        self.layer = 0
        self.parent = None      # containment 父实体 id
        self.children = []      # containment 子实体 id 列表


def build_layout(spec):
    """返回 (entities_by_id, ordered_entities, groups, warnings, canvas_bbox)。"""
    warnings = []
    ents = {}
    for i, e in enumerate(spec.get("entities", [])):
        ents[e["id"]] = Entity(e, i)

    rels = spec.get("relations", [])

    # 1. 建立 containment 父子关系
    for r in rels:
        if r.get("type") == "containment" and r.get("source") in ents and r.get("target") in ents:
            parent, child = r["source"], r["target"]
            ents[child].parent = parent
            ents[parent].children.append(child)

    # 顶层实体 = 没有 parent 的实体
    top = [e for e in ents.values() if e.parent is None]

    # 2. 有向边驱动的分层（拓扑排序，Kahn）
    directed_edges = [(r["source"], r["target"]) for r in rels
                      if r.get("type") in grammar.RELATION_TYPES
                      and grammar.RELATION_TYPES[r["type"]]["directed"]
                      and r.get("source") in ents and r.get("target") in ents]
    indeg = {eid: 0 for eid in ents}
    adj = {eid: [] for eid in ents}
    for s, t in directed_edges:
        # 跳过被包含实体之间的分层（它们画在父框内）
        if ents[s].parent is not None and ents[t].parent is not None:
            continue
        adj[s].append(t)
        indeg[t] = indeg.get(t, 0) + 1

    # Kahn 分层
    from collections import deque
    layer_of = {}
    queue = deque(sorted([eid for eid in ents if indeg[eid] == 0], key=lambda x: ents[x].idx))
    while queue:
        s = queue.popleft()
        ls = layer_of.get(s, 0)
        layer_of[s] = ls
        for t in adj[s]:
            layer_of[t] = max(layer_of.get(t, 0), ls + 1)
            indeg[t] -= 1
            if indeg[t] == 0:
                queue.append(t)
    # 有环时剩余节点按输入顺序补层
    remaining = [eid for eid in ents if eid not in layer_of]
    if remaining:
        warnings.append("存在环或无法分层的节点，已按输入顺序补层: %s" % ",".join(remaining))
        for eid in sorted(remaining, key=lambda x: ents[x].idx):
            layer_of[eid] = layer_of.get(eid, 0)
    for e in ents.values():
        e.layer = layer_of.get(e.id, 0)

    # 3. 按层分组（只对顶层实体做层内排序，被包含实体跟随父实体）
    layers = {}
    for e in top:
        layers.setdefault(e.layer, []).append(e)

    # 层内按 group 聚类，再按输入顺序；barycenter 简单排序可减少交叉
    for layer in layers.values():
        layer.sort(key=lambda e: (e.group or "", e.idx))

    # 4. 分配坐标（顶层实体）；先估算盒子尺寸
    x_cursor = grammar.LAYOUT["margin"]
    positions = {}
    for layer_idx in sorted(layers.keys()):
        members = layers[layer_idx]
        y_cursor = grammar.LAYOUT["margin"]
        for e in members:
            w = max(grammar.LAYOUT["entity_w"], int(text_width(e.label, grammar.FONT_SIZE)) + 40)
            e.w = w
            e.h = grammar.LAYOUT["entity_h"]
            e.x = x_cursor
            e.y = y_cursor
            positions[e.id] = (x_cursor, y_cursor)
            y_cursor += grammar.LAYOUT["entity_h"] + grammar.LAYOUT["entity_gap_y"]
        # 本层最大高度
        if members:
            layer_h = (members[-1].y - members[0].y) + members[-1].h
        else:
            layer_h = 0
        x_cursor += max(grammar.LAYOUT["entity_w"], 0) + grammar.LAYOUT["layer_gap_x"]

    # 5. containment：父框扩展以容纳子实体（子实体垂直堆叠在父标签下方）
    for e in ents.values():
        if e.children:
            # 子实体相对父实体左上角摆放
            child_y = e.y + 34
            child_x = e.x + 16
            max_child_w = 0
            for cid in e.children:
                c = ents[cid]
                c.w = max(grammar.LAYOUT["entity_w"], int(text_width(c.label, grammar.FONT_SIZE)) + 40)
                c.h = grammar.LAYOUT["entity_h"]
                c.x = child_x
                c.y = child_y
                child_y += c.h + 12
                max_child_w = max(max_child_w, c.w)
            e.w = max(e.w, max_child_w + 32)
            e.h = max(e.h, (child_y - e.y) + 8)

    # 6. 分组容器：包围组成员（含被包含实体的 bbox 之后计算）
    group_boxes = []
    for g in spec.get("groups", []):
        gid = g["id"]
        members = [e for e in ents.values() if e.group == gid]
        if not members:
            warnings.append("分组 %s 没有成员实体" % gid)
            continue
        minx = min(e.x for e in members)
        miny = min(e.y for e in members)
        maxx = max(e.x + e.w for e in members)
        maxy = max(e.y + e.h for e in members)
        pad = 26
        group_boxes.append({
            "id": gid, "label": g.get("label", gid),
            "x": minx - pad, "y": miny - pad - 6,
            "w": (maxx - minx) + 2 * pad, "h": (maxy - miny) + 2 * pad + 6,
        })

    # 7. 计算画布尺寸（含图例高度）
    all_ents = list(ents.values())
    max_x = max((e.x + e.w for e in all_ents), default=0) + grammar.LAYOUT["margin"]
    max_y = max((e.y + e.h for e in all_ents), default=0)
    for gb in group_boxes:
        max_x = max(max_x, gb["x"] + gb["w"] + grammar.LAYOUT["margin"])
        max_y = max(max_y, gb["y"] + gb["h"])
    legend_h = legend_height(spec)
    title_h = 40 if spec.get("title") else 0
    canvas_w = max(grammar.LAYOUT["min_w"], int(max_x) + grammar.LAYOUT["margin"])
    canvas_h = max(grammar.LAYOUT["min_h"], int(max_y) + legend_h + title_h + 60)

    bbox = {"w": canvas_w, "h": canvas_h}
    return ents, all_ents, group_boxes, warnings, bbox


def legend_height(spec):
    used = set()
    for r in spec.get("relations", []):
        if r.get("type") in grammar.RELATION_TYPES:
            used.add(r["type"])
    n = len(used)
    if n == 0:
        return 0
    return n * (grammar.LAYOUT["legend_item_h"] + grammar.LAYOUT["legend_gap"]) + 24


def _edge_anchors(e1, e2, ents, offset=0.0):
    """返回 (x1,y1,x2,y2) 连接 e1 右边界到 e2 左边界（简单直线锚点）。

    offset 为垂直于边的位移，用于同一对实体间多条边错开，避免重叠。
    """
    x1 = ents[e1].x + ents[e1].w
    y1 = ents[e1].y + ents[e1].h / 2
    x2 = ents[e2].x
    y2 = ents[e2].y + ents[e2].h / 2
    if offset:
        import math
        length = math.hypot(x2 - x1, y2 - y1) or 1
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        px, py = -uy, ux
        y1 += py * offset
        y2 += py * offset
        x1 += px * offset
        x2 += px * offset
    return x1, y1, x2, y2


def arrow_points(tip_x, tip_y, dx, dy, size=10):
    """返回实心三角箭头的三个点 (tip, base1, base2)。"""
    length = math.hypot(dx, dy)
    if length < 1e-6:
        dx, dy = 1, 0
        length = 1
    ux, uy = dx / length, dy / length
    px, py = -uy, ux  # 垂直方向
    bx, by = tip_x - ux * size, tip_y - uy * size
    return (tip_x, tip_y), (bx + px * size * 0.55, by + py * size * 0.55), (bx - px * size * 0.55, by - py * size * 0.55)


def draw_edge_svg(parts, r, ents, color, rtype, offset=0.0):
    """向 parts 追加一条边的 SVG 片段（显式箭头，不依赖 marker）。

    每条边用 <g id="rel-<id>" data-rel-type=... data-source=... data-target=...> 包裹，
    便于 svg_edit.py 做局部保源修改（如把抑制改成激活）。
    """
    e1, e2 = r["source"], r["target"]
    x1, y1, x2, y2 = _edge_anchors(e1, e2, ents, offset)
    dx, dy = x2 - x1, y2 - y1
    tip_x, tip_y = x2, y2
    stroke_style = grammar.RELATION_TYPES[rtype]["stroke"]
    dash = "" if stroke_style == "solid" else ("stroke-dasharray=\"8,5\" " if stroke_style == "dashed" else "stroke-dasharray=\"2,4\" ")
    rid = escape_xml(r["id"])
    g_attr = 'id="rel-%s" data-rel-type="%s" data-source="%s" data-target="%s"' % (
        rid, rtype, escape_xml(e1), escape_xml(e2))
    parts.append('<g %s>' % g_attr)

    arrow = grammar.RELATION_TYPES[rtype]["arrow"]
    if arrow == "none":
        # 无箭头（相关/并列）：只画线
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2" %sfill="none"/>'
                     % (x1, y1, x2, y2, color, dash))
    elif arrow == "bar":
        # 抑制：线 + 末端短横杠
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2" fill="none"/>'
                     % (x1, y1, x2 - 6, y2, color))
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2.5"/>'
                     % (x2 - ux * 3 + px * 6, y2 - uy * 3 + py * 6, x2 - ux * 3 - px * 6, y2 - uy * 3 - py * 6, color))
    elif arrow == "diamond":
        # 包含：菱形（通常不画边，这里兜底）
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        cx, cy = x2 - ux * 4, y2 - uy * 4
        pts = [(cx, cy - 6), (cx + 6, cy), (cx, cy + 6), (cx - 6, cy)]
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2" fill="none"/>'
                     % (x1, y1, cx, cy, color))
        parts.append('<polygon points="%s" fill="%s"/>' % (
            " ".join("%.1f,%.1f" % p for p in pts), color))
    elif arrow == "arrow-double":
        # 转化：双线 + 实心三角
        length = math.hypot(dx, dy) or 1
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        for off in (-2.5, 2.5):
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.4" fill="none"/>'
                         % (x1 + px * off, y1 + py * off, x2 - 8 + px * off, y2 - 8 + py * off, color))
        pts = arrow_points(tip_x, tip_y, dx, dy, size=10)
        parts.append('<polygon points="%s" fill="%s"/>' % (" ".join("%.1f,%.1f" % p for p in pts), color))
    else:
        # 普通实心箭头
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2" fill="none"/>'
                     % (x1, y1, x2 - 2, y2, color))
        pts = arrow_points(tip_x, tip_y, dx, dy, size=10)
        parts.append('<polygon points="%s" fill="%s"/>' % (" ".join("%.1f,%.1f" % p for p in pts), color))

    parts.append('</g>')


def build_svg(spec):
    ents, ordered, group_boxes, warnings, bbox = build_layout(spec)
    parts = []
    W, H = bbox["w"], bbox["h"]

    parts.append('<?xml version="1.0" encoding="UTF-8"?>')
    parts.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
                 'font-family="%s">' % (W, H, W, H, grammar.FONT_FAMILY))
    parts.append('<!-- Generated by svg_build.py from a source-bound relationship spec. '
                 'Text is kept as <text>; groups and ids are stable for source-preserving edits. -->')

    # 标题
    if spec.get("title"):
        parts.append('<text id="title" x="%.1f" y="%.1f" font-size="%d" font-weight="bold" fill="%s">%s</text>'
                     % (grammar.LAYOUT["margin"], 28, grammar.TITLE_FONT, grammar.COLORS["title"], escape_xml(spec["title"])))

    title_offset = 40 if spec.get("title") else 0

    # 分组容器（背景，先画）
    for gb in group_boxes:
        parts.append('<g id="group-%s">' % escape_xml(gb["id"]))
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="%s" stroke-width="1.5" stroke-dasharray="6,4" rx="10"/>'
                     % (gb["x"], gb["y"] + title_offset, gb["w"], gb["h"], grammar.COLORS["container_fill"], grammar.COLORS["container_stroke"]))
        parts.append('<text id="group-%s-label" x="%.1f" y="%.1f" font-size="%d" font-weight="bold" fill="%s">%s</text>'
                     % (escape_xml(gb["id"]), gb["x"] + 10, gb["y"] + title_offset + 18, grammar.SMALL_FONT, grammar.COLORS["muted_text"], escape_xml(gb["label"])))
        parts.append('</g>')

    # 实体框（先画所有框，再画文字，保证文字在上层）
    for e in ordered:
        ey = e.y + title_offset
        fill = grammar.COLORS["entity_fill"]
        stroke = grammar.COLORS["entity_stroke"]
        parts.append('<g id="entity-%s" data-type="%s" data-group="%s">'
                     % (escape_xml(e.id), escape_xml(e.type), escape_xml(e.group or "")))
        parts.append('<rect id="entity-%s-box" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="8" fill="%s" stroke="%s" stroke-width="1.8"/>'
                     % (escape_xml(e.id), e.x, ey, e.w, e.h, fill, stroke))
        # 标签
        parts.append('<text id="entity-%s-label" x="%.1f" y="%.1f" font-size="%d" text-anchor="middle" fill="%s">%s</text>'
                     % (escape_xml(e.id), e.x + e.w / 2, ey + e.h / 2 + 5, grammar.FONT_SIZE, grammar.COLORS["text"], escape_xml(e.label)))
        # 类型小字（若为容器父框，标签上移）
        if e.type and e.type != "other":
            parts.append('<text id="entity-%s-type" x="%.1f" y="%.1f" font-size="%d" text-anchor="middle" fill="%s">%s</text>'
                         % (escape_xml(e.id), e.x + e.w / 2, ey + 18, grammar.SMALL_FONT, grammar.COLORS["muted_text"], escape_xml(e.type)))
        parts.append('</g>')

    # 边（在实体之上画）；同一对实体间的多条边垂直错开，避免重叠
    from collections import Counter
    edge_keys = [r.get("id") for r in spec.get("relations", [])]
    pair_count = Counter()
    pair_index = {}
    for r in spec.get("relations", []):
        key = (r.get("source"), r.get("target"))
        pair_index[r.get("id")] = pair_count[key]
        pair_count[key] += 1
    used = set()
    for r in spec.get("relations", []):
        rtype = r.get("type")
        if rtype not in grammar.RELATION_TYPES:
            continue
        used.add(rtype)
        if rtype == "containment":
            continue  # 包含已用嵌套表达，不画箭头边
        if r.get("source") not in ents or r.get("target") not in ents:
            continue
        color = grammar.RELATION_TYPES[rtype]["color"]
        key = (r.get("source"), r.get("target"))
        n = pair_count[key]
        idx = pair_index[r.get("id")]
        offset = (idx - (n - 1) / 2.0) * 20.0 if n > 1 else 0.0
        draw_edge_svg(parts, r, ents, color, rtype, offset)

    # 图例（自动由实际使用的类型生成）
    legend_x = grammar.LAYOUT["margin"]
    legend_y = max((e.y + e.h for e in ordered), default=0) + title_offset + 40
    for gb in group_boxes:
        legend_y = max(legend_y, gb["y"] + gb["h"] + title_offset + 20)
    parts.append('<g id="legend">')
    parts.append('<text id="legend-title" x="%.1f" y="%.1f" font-size="%d" font-weight="bold" fill="%s">图例</text>'
                 % (legend_x, legend_y, grammar.LEGEND_FONT, grammar.COLORS["text"]))
    ly = legend_y + grammar.LAYOUT["legend_gap"]
    for t in sorted(used, key=lambda x: grammar.RELATION_TYPES[x]["cn"]):
        info = grammar.RELATION_TYPES[t]
        sx = legend_x + 14
        ey = ly
        # 画示例符号
        if info["arrow"] == "bar":
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>'
                         % (sx, ey, sx + 26, ey, info["color"]))
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2.5"/>'
                         % (sx + 26, ey - 5, sx + 26, ey + 5, info["color"]))
        elif info["arrow"] == "none":
            dash = 'stroke-dasharray="8,5"' if info["stroke"] == "dashed" else 'stroke-dasharray="2,4"'
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2" %s/>'
                         % (sx, ey, sx + 26, ey, info["color"], dash))
        else:
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>'
                         % (sx, ey, sx + 20, ey, info["color"]))
            pts = arrow_points(sx + 26, ey, 1, 0, size=7)
            parts.append('<polygon points="%s" fill="%s"/>' % (" ".join("%.1f,%.1f" % p for p in pts), info["color"]))
        parts.append('<text id="legend-%s" x="%.1f" y="%.1f" font-size="%d" fill="%s">%s</text>'
                     % (escape_xml(t), sx + 40, ey + 4, grammar.LEGEND_FONT, grammar.COLORS["text"], info["cn"]))
        ly += grammar.LAYOUT["legend_item_h"] + grammar.LAYOUT["legend_gap"]
    parts.append('</g>')

    parts.append('</svg>')
    return "\n".join(parts) + "\n", warnings


def main():
    ap = argparse.ArgumentParser(description="spec -> 可编辑 SVG")
    ap.add_argument("--spec", required=True, help="spec JSON 文件路径")
    ap.add_argument("--out", required=True, help="输出 SVG 文件路径")
    ap.add_argument("--warnings-json", help="可选：把布局警告写入 JSON 文件")
    args = ap.parse_args()

    if not os.path.isfile(args.spec):
        print("错误：spec 文件不存在: %s" % args.spec, file=sys.stderr)
        sys.exit(2)
    try:
        with open(args.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
    except Exception as e:
        print("错误：无法解析 spec JSON: %s" % e, file=sys.stderr)
        sys.exit(2)

    # 先校验 spec
    errors, warnings_spec, summary = spec_validate(spec)
    if errors:
        print("spec 校验失败，拒绝生成 SVG：", file=sys.stderr)
        for e in errors:
            print("  [%s] %s%s" % (e["code"], e.get("path", ""), (": " + e["message"]) if e.get("message") else ""), file=sys.stderr)
        sys.exit(1)

    svg, warnings_layout = build_svg(spec)
    outdir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(outdir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(svg)

    all_warnings = list(warnings_spec) + list(warnings_layout)
    if args.warnings_json:
        with open(args.warnings_json, "w", encoding="utf-8") as f:
            json.dump({"warnings": all_warnings}, f, ensure_ascii=False, indent=2)

    print("已生成 SVG: %s" % args.out)
    print("实体数=%d 关系数=%d 图例项=%d 画布=%s" % (
        summary.get("entities", 0), summary.get("relations", 0),
        summary.get("legend_items", 0), "auto"))
    if all_warnings:
        print("WARNINGS (%d):" % len(all_warnings))
        for w in all_warnings:
            print("  - %s" % w)
    sys.exit(0)


if __name__ == "__main__":
    main()
