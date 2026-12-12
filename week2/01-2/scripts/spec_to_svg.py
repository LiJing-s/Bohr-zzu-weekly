#!/usr/bin/env python3
"""Validate a source-bound relation specification and generate editable SVG."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from pathlib import Path
from xml.etree import ElementTree as ET

ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
DIRECTED = {"activation", "inhibition", "causation", "contains", "upstream", "temporal"}
RELATION_TYPES = DIRECTED | {"correlation", "parallel"}
COLORS = {
    "activation": "#19734a", "inhibition": "#b62935", "causation": "#245b9e",
    "correlation": "#72519a", "contains": "#5b6570", "parallel": "#68747e",
    "upstream": "#a45a13", "temporal": "#263b55",
}
MARKERS = {
    "activation": "arrow", "causation": "arrow", "upstream": "arrow", "temporal": "arrow",
    "inhibition": "bar", "contains": "diamond", "correlation": "none", "parallel": "none",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_ok(value: object) -> bool:
    return isinstance(value, dict) and all(isinstance(value.get(k), str) and value[k].strip() for k in ("file", "locator"))


def text_units(text: str) -> float:
    total = 0.0
    for char in text:
        total += 1.0 if unicodedata.east_asian_width(char) in {"W", "F"} else 0.56
    return total


def wrap_label(text: str, max_units: float, max_lines: int) -> tuple[list[str], bool]:
    if not text or text_units(text) > max_units * max_lines:
        return [], False
    lines, current = [], ""
    for char in text:
        candidate = current + char
        if current and text_units(candidate) > max_units:
            lines.append(current.rstrip())
            current = char.lstrip()
        else:
            current = candidate
    if current:
        lines.append(current)
    return (lines, 0 < len(lines) <= max_lines)


MARKUP_RE = re.compile(r"([~^])([^~^]+)\1")


def parse_markup(text: str) -> list[tuple[str, str]]:
    """Parse ~subscript~ and ^superscript^ markup into (kind, content) tokens."""
    tokens: list[tuple[str, str]] = []
    pos = 0
    for match in MARKUP_RE.finditer(text):
        if match.start() > pos:
            tokens.append(("text", text[pos:match.start()]))
        tokens.append(("sub" if match.group(1) == "~" else "sup", match.group(2)))
        pos = match.end()
    if pos < len(text):
        tokens.append(("text", text[pos:]))
    return tokens


def validate(spec: dict) -> tuple[list[dict], list[dict], list[dict], dict, list[str], list[str]]:
    errors, warnings = [], []
    nodes = spec.get("nodes")
    relations = spec.get("relations")
    categories = spec.get("categories", [])
    canvas = spec.get("canvas", {})
    if not isinstance(spec.get("case_id"), str) or not spec["case_id"].strip():
        errors.append("case_id must be a non-empty string")
    if not isinstance(canvas, dict):
        errors.append("canvas must be an object"); canvas = {}
    width, height = canvas.get("width", 1200), canvas.get("height", 675)
    if not isinstance(width, int) or not 320 <= width <= 5000:
        errors.append("canvas.width must be an integer in [320, 5000]"); width = 1200
    if not isinstance(height, int) or not 240 <= height <= 5000:
        errors.append("canvas.height must be an integer in [240, 5000]"); height = 675
    canvas = {"width": width, "height": height}
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty array"); nodes = []
    if not isinstance(relations, list):
        errors.append("relations must be an array"); relations = []
    if not isinstance(categories, list):
        errors.append("categories must be an array when present"); categories = []
    node_ids, category_ids = set(), set()
    for index, category in enumerate(categories):
        where = f"categories[{index}]"
        if not isinstance(category, dict):
            errors.append(f"{where} must be an object"); continue
        cid = category.get("id")
        if not isinstance(cid, str) or not ID_RE.match(cid) or cid in category_ids:
            errors.append(f"{where}.id is invalid or duplicated")
        else:
            category_ids.add(cid)
        if not isinstance(category.get("label"), str) or not category["label"].strip():
            errors.append(f"{where}.label is required")
        if not isinstance(category.get("color"), str) or not re.match(r"^#[0-9A-Fa-f]{6}$", category["color"]):
            errors.append(f"{where}.color must be #RRGGBB")
        if category.get("marker", "rect") not in {"rect", "round", "diamond"}:
            errors.append(f"{where}.marker must be rect, round, or diamond")
        if not source_ok(category.get("source")):
            errors.append(f"{where}.source requires file and locator")
    prepared_nodes = []
    for index, node in enumerate(nodes):
        where = f"nodes[{index}]"
        if not isinstance(node, dict):
            errors.append(f"{where} must be an object"); continue
        nid = node.get("id")
        if not isinstance(nid, str) or not ID_RE.match(nid) or nid in node_ids:
            errors.append(f"{where}.id is invalid or duplicated"); continue
        node_ids.add(nid)
        label = node.get("label")
        if not isinstance(label, str) or not label.strip():
            errors.append(f"{where}.label is required"); label = ""
        if not source_ok(node.get("source")):
            errors.append(f"{where}.source requires file and locator")
        category = node.get("category")
        if categories and category not in category_ids:
            errors.append(f"{where}.category does not reference a declared category")
        for field in ("value", "unit"):
            if field in node and not isinstance(node[field], (str, int, float)):
                errors.append(f"{where}.{field} must be scalar")
        if ("value" in node) != ("unit" in node):
            errors.append(f"{where}: value and unit must occur together")
        prepared = dict(node, label=label)
        if "size_value" in node:
            try:
                size_value = float(node["size_value"])
            except (TypeError, ValueError):
                errors.append(f"{where}.size_value must be a number"); size_value = None
            else:
                if not math.isfinite(size_value) or size_value <= 0:
                    errors.append(f"{where}.size_value must be a positive finite number"); size_value = None
            if not isinstance(node.get("size_unit"), str) or not node["size_unit"].strip():
                errors.append(f"{where}.size_unit is required with size_value")
            prepared["size_value"] = size_value
        elif "size_unit" in node:
            errors.append(f"{where}: size_unit requires size_value")
        prepared_nodes.append(prepared)
    prepared_relations = []
    for index, relation in enumerate(relations):
        where = f"relations[{index}]"
        if not isinstance(relation, dict):
            errors.append(f"{where} must be an object"); continue
        rid = relation.get("id")
        if not isinstance(rid, str) or not ID_RE.match(rid):
            errors.append(f"{where}.id is invalid")
        rtype = relation.get("type")
        if rtype not in RELATION_TYPES:
            errors.append(f"{where}.type is not supported: {rtype!r}")
        if relation.get("source") not in node_ids or relation.get("target") not in node_ids:
            errors.append(f"{where} endpoints must reference declared nodes")
        if not source_ok(relation.get("evidence")):
            errors.append(f"{where}.evidence requires file and locator")
        if "label" in relation and not isinstance(relation["label"], str):
            errors.append(f"{where}.label must be a string")
        prepared_relations.append(dict(relation))
    groups = spec.get("groups", [])
    prepared_groups, group_ids, group_of_node = [], set(), {}
    if not isinstance(groups, list):
        errors.append("groups must be an array when present"); groups = []
    for index, group in enumerate(groups):
        where = f"groups[{index}]"
        if not isinstance(group, dict):
            errors.append(f"{where} must be an object"); continue
        gid = group.get("id")
        if not isinstance(gid, str) or not ID_RE.match(gid) or gid in group_ids:
            errors.append(f"{where}.id is invalid or duplicated"); continue
        group_ids.add(gid)
        if not isinstance(group.get("label"), str) or not group["label"].strip():
            errors.append(f"{where}.label is required")
        members = group.get("members")
        if not isinstance(members, list) or not members:
            errors.append(f"{where}.members must be a non-empty array"); members = []
        for mid in members:
            if mid not in node_ids:
                errors.append(f"{where}.members references unknown node: {mid}")
            elif mid in group_of_node:
                errors.append(f"node {mid} belongs to more than one group")
            else:
                group_of_node[mid] = gid
        if not source_ok(group.get("source")):
            errors.append(f"{where}.source requires file and locator")
        prepared_groups.append(dict(group, members=list(members)))
    for node in prepared_nodes:
        declared = node.get("group")
        if declared is not None and declared not in group_ids:
            errors.append(f"node {node.get('id')}.group references unknown group: {declared}")
        elif declared is not None and group_of_node.get(node["id"]) and group_of_node[node["id"]] != declared:
            errors.append(f"node {node.get('id')}.group conflicts with its declared members")
    return prepared_nodes, prepared_relations, prepared_groups, categories, canvas, errors, warnings


def layout(nodes: list[dict], groups: list[dict], canvas: dict, relations: list[dict], errors: list[str], warnings: list[str]) -> None:
    width, height = canvas["width"], canvas["height"]
    used_types = {r.get("type") for r in relations}
    legend_entries = len(used_types) + len({n.get("category") for n in nodes if n.get("category")})
    legend_rows = max(1, math.ceil(legend_entries / 6))
    bottom = height - 35 - 28 * legend_rows
    if groups:
        _layout_groups(nodes, groups, canvas, bottom, errors)
    elif not any(any(k in n for k in ("x", "y", "width", "height", "layer")) for n in nodes) and _layout_directed(nodes, relations, canvas, bottom, warnings):
        pass
    elif any(any(k in n for k in ("x", "y", "width", "height", "layer")) for n in nodes):
        layers = {n.get("layer", 0) for n in nodes}
        if not all(isinstance(v, int) and v >= 0 for v in layers):
            errors.append("node.layer must be a non-negative integer"); layers = {0}
        max_layer = max(layers, default=0)
        by_layer = {layer: [n for n in nodes if n.get("layer", 0) == layer] for layer in layers}
        for layer, members in by_layer.items():
            for row, node in enumerate(members):
                nw, nh = node.get("width", 180), node.get("height", 72)
                node["width"], node["height"] = nw, nh
                node.setdefault("x", 40 + (width - 80 - nw) * layer / max(1, max_layer))
                node.setdefault("y", 75 + row * 105)
    else:
        per_row = max(1, min(4, (width - 60) // 200))
        for index, node in enumerate(nodes):
            node["width"], node["height"] = node.get("width", 180), node.get("height", 72)
            node["x"] = 40 + (index % per_row) * ((width - 80) / per_row)
            node["y"] = 75 + (index // per_row) * 105
    _apply_relative_size(nodes)
    boxes = []
    for index, node in enumerate(nodes):
        try:
            x, y = float(node["x"]), float(node["y"])
            nw, nh = float(node["width"]), float(node["height"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"nodes[{index}] has invalid geometry"); continue
        if not all(math.isfinite(v) for v in (x, y, nw, nh)) or nw < 80 or nh < 44:
            errors.append(f"nodes[{index}] has invalid dimensions"); continue
        node.update(x=x, y=y, width=nw, height=nh)
        if x < 0 or y < 0 or x + nw > width or y + nh > bottom:
            errors.append(f"node {node.get('id')} exceeds canvas or enters legend area")
        max_units = max(4.0, (nw - 18) / 16)
        max_lines = max(1, int((nh - 14) // 20))
        tokens = parse_markup(node["label"])
        has_markup = len(tokens) > 1
        base = "".join(content for _, content in tokens) if has_markup else node["label"]
        lines, ok = wrap_label(base, max_units, max_lines)
        if not ok:
            errors.append(f"node {node.get('id')} label cannot fit its box")
        node["_lines"] = lines
        node["_spans"] = tokens if (has_markup and ok and len(lines) == 1) else None
        boxes.append((node.get("id"), x, y, nw, nh))
    for i, (aid, ax, ay, aw, ah) in enumerate(boxes):
        for bid, bx, by, bw, bh in boxes[i + 1:]:
            if ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by:
                errors.append(f"nodes {aid} and {bid} overlap")
    for group in groups:
        if "_x" not in group:
            continue
        gx, gy, gw, gh = group["_x"], group["_y"], group["_w"], group["_h"]
        if gx < 0 or gy < 0 or gx + gw > width or gy + gh > bottom:
            errors.append(f"group {group.get('id')} exceeds canvas or enters legend area")
        for mid in group.get("members", []):
            node = next((n for n in nodes if n["id"] == mid), None)
            if node is None:
                continue
            inside = (node["x"] >= gx and node["y"] >= gy and node["x"] + node["width"] <= gx + gw
                      and node["y"] + node["height"] <= gy + gh)
            if not inside:
                errors.append(f"node {mid} lies outside its group {group.get('id')} boundary")


def _apply_relative_size(nodes: list[dict]) -> None:
    """Scale non-grouped node area proportionally to size_value, keeping center."""
    sized = [n for n in nodes if isinstance(n.get("size_value"), (int, float)) and n["size_value"] > 0]
    if not sized:
        return
    max_size = max(n["size_value"] for n in sized)
    grouped = {n["id"] for n in nodes if "_group" in n}
    for node in sized:
        if node["id"] in grouped:
            continue
        nw = 90 + 170 * math.sqrt(node["size_value"] / max_size)
        nh = 46 + 0.42 * nw
        cx, cy = node["x"] + node["width"] / 2, node["y"] + node["height"] / 2
        node["width"], node["height"] = nw, nh
        node["x"], node["y"] = cx - nw / 2, cy - nh / 2


def _layout_directed(nodes: list[dict], relations: list[dict], canvas: dict, bottom: float, warnings: list[str]) -> bool:
    """Place nodes left-to-right by topological rank of directed relations.

    Returns False when there are no directed relations or the directed subgraph has
    a cycle, so the caller can fall back to another layout.
    """
    directed = [r for r in relations if r.get("type") in DIRECTED]
    if not directed:
        return False
    node_ids = {n["id"] for n in nodes}
    adjacency = {nid: set() for nid in node_ids}
    indegree = {nid: 0 for nid in node_ids}
    for relation in directed:
        source, target = relation["source"], relation["target"]
        if source not in node_ids or target not in node_ids:
            continue
        if source == target:
            warnings.append(f"self-loop relation {relation.get('id')} ignored in automatic ranking")
            continue
        if target not in adjacency[source]:
            adjacency[source].add(target)
            indegree[target] += 1
    queue = sorted(nid for nid, deg in indegree.items() if deg == 0)
    order = []
    while queue:
        node = queue.pop(0)
        order.append(node)
        for neighbor in sorted(adjacency[node]):
            indegree[neighbor] -= 1
            if indegree[neighbor] == 0:
                queue.append(neighbor)
    if len(order) != len(node_ids):
        warnings.append("directed relations contain a cycle; automatic left-to-right ranking was not applied")
        return False
    rank = {nid: 0 for nid in node_ids}
    for node in order:
        for neighbor in adjacency[node]:
            rank[neighbor] = max(rank[neighbor], rank[node] + 1)
    max_rank = max(rank.values(), default=0)
    width = canvas["width"]
    columns = {}
    for nid, r in rank.items():
        columns.setdefault(r, []).append(nid)
    node_w = 150.0
    col_w = (width - 80 - node_w) / max(1, max_rank)
    for r, members in sorted(columns.items()):
        content_height = len(members) * 60 + max(0, len(members) - 1) * 26
        start_y = 75 + max(0.0, (bottom - 75 - content_height) / 2)
        for row, nid in enumerate(sorted(members)):
            node = next(n for n in nodes if n["id"] == nid)
            node["width"], node["height"] = node_w, 60
            node["x"] = 40 + r * col_w
            node["y"] = start_y + row * (node["height"] + 26)
    return True


def _layout_groups(nodes: list[dict], groups: list[dict], canvas: dict, bottom: float, errors: list[str]) -> None:
    width = canvas["width"]
    node_map = {n["id"]: n for n in nodes}
    grouped_ids = {mid for g in groups for mid in g.get("members", []) if mid in node_map}
    num_groups = max(1, len(groups))
    column_w = (width - 40) / num_groups
    group_boxes = []
    for gi, group in enumerate(groups):
        members = [node_map[mid] for mid in group.get("members", []) if mid in node_map]
        col_x = 20 + gi * column_w
        content_x = col_x + 14
        for row, node in enumerate(members):
            nw, nh = node.get("width", 140), node.get("height", 56)
            node["width"], node["height"] = nw, nh
            node["x"] = content_x + (column_w - 28 - nw) / 2
            node["y"] = 78 + 34 + row * (nh + 16)
            node["_group"] = group["id"]
        if members:
            min_x = min(n["x"] for n in members) - 10
            min_y = min(n["y"] for n in members) - 32
            max_x = max(n["x"] + n["width"] for n in members) + 10
            max_y = max(n["y"] + n["height"] for n in members) + 10
        else:
            min_x, min_y, max_x, max_y = col_x + 10, 70, col_x + column_w - 10, 150
        group["_x"], group["_y"], group["_w"], group["_h"] = min_x, min_y, max_x - min_x, max_y - min_y
        group_boxes.append((group["id"], min_x, min_y, max_x - min_x, max_y - min_y))
    for i, (aid, ax, ay, aw, ah) in enumerate(group_boxes):
        for bid, bx, by, bw, bh in group_boxes[i + 1:]:
            if ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by:
                errors.append(f"groups {aid} and {bid} overlap")
    ungrouped = [n for n in nodes if n["id"] not in grouped_ids]
    max_bottom = max((ay + ah for _, _, ay, _, ah in group_boxes), default=70)
    per_row = max(1, min(4, (width - 60) // 200))
    for index, node in enumerate(ungrouped):
        node["width"], node["height"] = node.get("width", 180), node.get("height", 72)
        node["x"] = 40 + (index % per_row) * ((width - 80) / per_row)
        node["y"] = max_bottom + 24 + (index // per_row) * 105


def esc(value: object) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def attrs(**values: object) -> str:
    return " ".join(f'{key.replace("_", "-")}="{esc(value)}"' for key, value in values.items() if value is not None)


def boundary(node: dict, toward: tuple[float, float]) -> tuple[float, float]:
    cx, cy = node["x"] + node["width"] / 2, node["y"] + node["height"] / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if not dx and not dy:
        return cx, cy
    scale = min((node["width"] / 2 + 4) / abs(dx) if dx else float("inf"),
                (node["height"] / 2 + 4) / abs(dy) if dy else float("inf"))
    return cx + dx * scale, cy + dy * scale


def symbol_path(rtype: str, symbol_id: str, end: tuple[float, float], previous: tuple[float, float]) -> str:
    """Draw relation endpoints as explicit paths for renderer-independent visibility."""
    if rtype not in DIRECTED:
        return ""
    dx, dy = end[0] - previous[0], end[1] - previous[1]
    length = math.hypot(dx, dy)
    if length == 0:
        raise ValueError(f"cannot draw endpoint symbol for {symbol_id}")
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    color = COLORS[rtype]
    if MARKERS[rtype] == "arrow":
        base = (end[0] - ux * 12, end[1] - uy * 12)
        left = (base[0] + px * 5, base[1] + py * 5)
        right = (base[0] - px * 5, base[1] - py * 5)
        points = f"{end[0]:g},{end[1]:g} {left[0]:g},{left[1]:g} {right[0]:g},{right[1]:g}"
        return f'<polygon id="symbol-{esc(symbol_id)}" data-symbol="arrow" points="{points}" fill="{color}"/>'
    if MARKERS[rtype] == "bar":
        left = (end[0] + px * 8, end[1] + py * 8)
        right = (end[0] - px * 8, end[1] - py * 8)
        return f'<path id="symbol-{esc(symbol_id)}" data-symbol="bar" d="M {left[0]:g} {left[1]:g} L {right[0]:g} {right[1]:g}" stroke="{color}" stroke-width="2.4"/>'
    center = (end[0] - ux * 6, end[1] - uy * 6)
    p1 = (center[0] + ux * 6, center[1] + uy * 6)
    p2 = (center[0] + px * 5, center[1] + py * 5)
    p3 = (center[0] - ux * 6, center[1] - uy * 6)
    p4 = (center[0] - px * 5, center[1] - py * 5)
    points = " ".join(f"{x:g},{y:g}" for x, y in (p1, p2, p3, p4))
    return f'<polygon id="symbol-{esc(symbol_id)}" data-symbol="diamond" points="{points}" fill="white" stroke="{color}" stroke-width="1.5"/>'


def generate_svg(spec: dict, nodes: list[dict], relations: list[dict], groups: list[dict], categories: list[dict], canvas: dict) -> str:
    width, height = canvas["width"], canvas["height"]
    font = esc(spec.get("font_family", "sans-serif"))
    title = esc(spec.get("title", "Source-bound relationship schematic"))
    category_map = {c["id"]: c for c in categories}
    chunks = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="svg-title">',
              f'<title id="svg-title">{title}</title>',
              f'<rect id="canvas-background" x="0" y="0" width="{width}" height="{height}" fill="white"/>',
              f'<text id="figure-title" x="{width / 2:g}" y="30" text-anchor="middle" font-family="{font}" font-size="20" font-weight="600" fill="#17232d">{title}</text>']
    if groups:
        chunks.append('<g id="groups">')
        for group in groups:
            gx, gy, gw, gh = group["_x"], group["_y"], group["_w"], group["_h"]
            chunks.append(f'<g id="group-{esc(group["id"])}" data-group-id="{esc(group["id"])}" data-source-file="{esc(group["source"]["file"])}" data-source-locator="{esc(group["source"]["locator"])}">')
            chunks.append(f'<rect id="group-box-{esc(group["id"])}" x="{gx:g}" y="{gy:g}" width="{gw:g}" height="{gh:g}" rx="10" fill="#f5f8fb" fill-opacity="0.7" stroke="#8aa0b3" stroke-width="1.4" stroke-dasharray="5 4"/>')
            chunks.append(f'<text id="group-label-{esc(group["id"])}" x="{gx + gw / 2:g}" y="{gy + 20:g}" text-anchor="middle" font-family="{font}" font-size="15" font-weight="600" fill="#3d4c59">{esc(group["label"])}</text>')
            chunks.append('</g>')
        chunks.append('</g>')
    chunks.append('<g id="relations">')
    node_map = {n["id"]: n for n in nodes}
    for relation in relations:
        rtype = relation["type"]
        source, target = node_map[relation["source"]], node_map[relation["target"]]
        sc = (source["x"] + source["width"] / 2, source["y"] + source["height"] / 2)
        tc = (target["x"] + target["width"] / 2, target["y"] + target["height"] / 2)
        if source["id"] == target["id"]:
            x, y = source["x"] + source["width"] / 2, source["y"]
            path = f"M {x - 25:g} {y:g} C {x - 45:g} {y - 55:g}, {x + 45:g} {y - 55:g}, {x + 25:g} {y:g}"
            lx, ly = x, y - 52
            end, previous = (x + 25, y), (x + 45, y - 55)
        else:
            start, end = boundary(source, tc), boundary(target, sc)
            path = f"M {start[0]:g} {start[1]:g} L {end[0]:g} {end[1]:g}"
            lx, ly = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2 - 8
            previous = start
        dash = ' stroke-dasharray="7 5"' if rtype == "correlation" else (' stroke-dasharray="2 5"' if rtype == "parallel" else "")
        source_info = relation["evidence"]
        chunks.append(f'<g id="relation-{esc(relation["id"])}" data-relation-type="{rtype}" data-source="{esc(relation["source"])}" data-target="{esc(relation["target"])}" data-source-file="{esc(source_info["file"])}" data-source-locator="{esc(source_info["locator"])}">')
        chunks.append(f'<path id="edge-{esc(relation["id"])}" d="{path}" fill="none" stroke="{COLORS[rtype]}" stroke-width="2"{dash}/>')
        chunks.append(symbol_path(rtype, relation["id"], end, previous))
        if relation.get("label"):
            chunks.append(f'<text id="edge-label-{esc(relation["id"])}" x="{lx:g}" y="{ly:g}" text-anchor="middle" font-family="{font}" font-size="12" fill="{COLORS[rtype]}" stroke="white" stroke-width="3" paint-order="stroke">{esc(relation["label"])}</text>')
        chunks.append('</g>')
    chunks.append('</g><g id="entities">')
    for node in nodes:
        category = category_map.get(node.get("category"), {})
        fill = category.get("color", "#e8eef3")
        source_info = node["source"]
        chunks.append(f'<g id="node-{esc(node["id"])}" data-entity-id="{esc(node["id"])}" data-category="{esc(node.get("category", "default"))}" data-source-file="{esc(source_info["file"])}" data-source-locator="{esc(source_info["locator"])}">')
        x, y, nw, nh = node["x"], node["y"], node["width"], node["height"]
        if category.get("marker") == "diamond":
            points = f"{x + nw / 2:g},{y:g} {x + nw:g},{y + nh / 2:g} {x + nw / 2:g},{y + nh:g} {x:g},{y + nh / 2:g}"
            chunks.append(f'<polygon id="shape-{esc(node["id"])}" points="{points}" fill="{fill}" fill-opacity="0.18" stroke="{fill}" stroke-width="1.8"/>')
        else:
            radius = 18 if category.get("marker") == "round" else 5
            chunks.append(f'<rect id="shape-{esc(node["id"])}" x="{x:g}" y="{y:g}" width="{nw:g}" height="{nh:g}" rx="{radius}" fill="{fill}" fill-opacity="0.18" stroke="{fill}" stroke-width="1.8"/>')
        lines = node["_lines"]
        start_y = y + nh / 2 - (len(lines) - 1) * 10 + 5
        spans = node.get("_spans")
        if spans is not None:
            chunks.append(f'<text id="label-{esc(node["id"])}" x="{x + nw / 2:g}" y="{start_y:g}" text-anchor="middle" font-family="{font}" font-size="16" fill="#15232e">')
            offset = 0.0
            for kind, content in spans:
                target = 4.0 if kind == "sub" else (-4.0 if kind == "sup" else 0.0)
                dy = target - offset
                offset = target
                if kind == "text":
                    chunks.append(f'<tspan dy="{dy:g}">{esc(content)}</tspan>')
                else:
                    chunks.append(f'<tspan dy="{dy:g}" font-size="11">{esc(content)}</tspan>')
            chunks.append('</text>')
        else:
            chunks.append(f'<text id="label-{esc(node["id"])}" x="{x + nw / 2:g}" y="{start_y:g}" text-anchor="middle" font-family="{font}" font-size="16" fill="#15232e">')
            for index, line in enumerate(lines):
                dy = 0 if index == 0 else 20
                chunks.append(f'<tspan x="{x + nw / 2:g}" dy="{dy}">{esc(line)}</tspan>')
            chunks.append('</text>')
        if node.get("size_value") is not None:
            chunks.append(f'<text id="size-{esc(node["id"])}" data-size-value="{node["size_value"]:g}" x="{x + nw / 2:g}" y="{y + nh - 5:g}" text-anchor="middle" font-family="{font}" font-size="10" fill="#42505b">{node["size_value"]:g} {esc(node["size_unit"])}</text>')
            if "value" in node:
                chunks.append(f'<text id="value-{esc(node["id"])}" x="{x + nw / 2:g}" y="{y + nh - 17:g}" text-anchor="middle" font-family="{font}" font-size="10" fill="#42505b">{esc(node["value"])} {esc(node["unit"])}</text>')
        elif "value" in node:
            chunks.append(f'<text id="value-{esc(node["id"])}" x="{x + nw / 2:g}" y="{y + nh - 5:g}" text-anchor="middle" font-family="{font}" font-size="10" fill="#42505b">{esc(node["value"])} {esc(node["unit"])}</text>')
        chunks.append('</g>')
    chunks.append('</g>')
    entries = [("relation", t, t, COLORS[t]) for t in sorted({r["type"] for r in relations})]
    entries += [("category", c["id"], c["label"], c["color"]) for c in categories if c["id"] in {n.get("category") for n in nodes}]
    rows = max(1, math.ceil(len(entries) / 6))
    y0 = height - 28 * rows - 8
    chunks.append('<g id="legend">')
    for index, (kind, key, label, color) in enumerate(entries):
        col, row = index % 6, index // 6
        x, y = 24 + col * ((width - 48) / 6), y0 + row * 28
        chunks.append(f'<g id="legend-{kind}-{esc(key)}" data-legend-kind="{kind}" data-legend-key="{esc(key)}">')
        if kind == "relation":
            dash = ' stroke-dasharray="7 5"' if key == "correlation" else (' stroke-dasharray="2 5"' if key == "parallel" else "")
            chunks.append(f'<path d="M {x:g} {y:g} L {x + 34:g} {y:g}" stroke="{color}" stroke-width="2" fill="none"{dash}/>')
            chunks.append(symbol_path(key, f"legend-{key}", (x + 34, y), (x, y)))
        else:
            chunks.append(f'<rect x="{x:g}" y="{y - 7:g}" width="28" height="14" rx="3" fill="{color}" fill-opacity="0.18" stroke="{color}"/>')
        chunks.append(f'<text x="{x + 43:g}" y="{y + 4:g}" font-family="{font}" font-size="12" fill="#263640">{esc(label)}</text></g>')
    chunks.append('</g></svg>')
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + "\n".join(chunks) + "\n"


def write_json(path: Path, data: dict, force: bool = False) -> None:
    if path.exists() and not force:
        raise FileExistsError(f"refusing to overwrite {path}; use --force")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--validation-report", type=Path)
    parser.add_argument("--force", action="store_true", help="replace only generated outputs")
    args = parser.parse_args()
    report = {"status": "failed", "errors": [], "warnings": []}
    try:
        if args.spec.resolve() == args.out.resolve():
            raise ValueError("input specification and SVG output must differ")
        if args.validation_report and args.validation_report.resolve() in {args.spec.resolve(), args.out.resolve()}:
            raise ValueError("validation report must differ from input specification and SVG output")
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        if not isinstance(spec, dict):
            raise ValueError("specification root must be an object")
        nodes, relations, groups, categories, canvas, errors, warnings = validate(spec)
        layout(nodes, groups, canvas, relations, errors, warnings)
        report.update(case_id=spec.get("case_id"), spec_sha256=sha256(args.spec), errors=errors, warnings=warnings,
                      counts={"nodes": len(nodes), "relations": len(relations), "groups": len(groups), "categories": len(categories)})
        if errors:
            if args.validation_report:
                write_json(args.validation_report, report, args.force)
            print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
            return 2
        svg = generate_svg(spec, nodes, relations, groups, categories, canvas)
        root = ET.fromstring(svg)
        ids = [e.get("id") for e in root.iter() if e.get("id")]
        if len(ids) != len(set(ids)):
            raise ValueError("internal error: duplicate SVG IDs")
        if args.out.exists() and not args.force:
            raise FileExistsError(f"refusing to overwrite {args.out}; use --force")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(svg, encoding="utf-8")
        report.update(status="success", svg_sha256=sha256(args.out), svg_bytes=args.out.stat().st_size,
                      editable_text_elements=len(root.findall(".//{http://www.w3.org/2000/svg}text")),
                      relation_types=sorted({r["type"] for r in relations}))
        if args.validation_report:
            write_json(args.validation_report, report, args.force)
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except Exception as exc:
        report["errors"] = report.get("errors", []) + [f"{type(exc).__name__}: {exc}"]
        if args.validation_report and not args.validation_report.exists():
            write_json(args.validation_report, report, True)
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
