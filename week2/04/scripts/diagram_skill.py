#!/usr/bin/env python3
"""Deterministic source-bound scientific SVG generation, editing and verification.

Runtime dependency: Python 3.10+ standard library. Renderers and font tools are
probed at run time; this program never installs software or accesses the network.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
import zlib
import xml.etree.ElementTree as ET
from typing import Any, Iterable

TOOL_VERSION = "1.0.0"
SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
RELATIONS = {
    "connection": {"color": "#52525b", "dash": None, "marker": None},
    "material": {"color": "#2563eb", "dash": None, "marker": "arrow-material"},
    "activation": {"color": "#15803d", "dash": None, "marker": "arrow-activation"},
    "inhibition": {"color": "#b91c1c", "dash": None, "marker": "bar-inhibition"},
    "causal": {"color": "#7c3aed", "dash": None, "marker": "arrow-causal"},
    "correlation": {"color": "#64748b", "dash": "7 5", "marker": "arrow-correlation"},
    "contains": {"color": "#0f766e", "dash": None, "marker": "arrow-contains"},
    "parallel": {"color": "#64748b", "dash": "3 4", "marker": None},
    "upstream": {"color": "#0369a1", "dash": None, "marker": "arrow-upstream"},
    "sequence": {"color": "#c2410c", "dash": None, "marker": "arrow-sequence"},
}


class SkillError(Exception):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number is forbidden: {value}")


def ensure_finite_json(value: Any, path: str = "$") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non-finite JSON number at {path}")
    if isinstance(value, dict):
        for key, child in value.items():
            ensure_finite_json(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            ensure_finite_json(child, f"{path}[{index}]")


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle, parse_constant=reject_json_constant)
        ensure_finite_json(value)
        return value
    except FileNotFoundError as exc:
        raise SkillError(f"input does not exist: {path}") from exc
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise SkillError(f"invalid UTF-8 JSON: {path}: {exc}") from exc


def atomic_text(path: Path, text: str, force: bool = False) -> None:
    if path.exists() and not force:
        raise SkillError(f"refusing to overwrite existing output without --force: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def write_json(path: Path, value: Any, force: bool = False) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", force)


def emit(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def ensure_distinct_paths(**named_paths: Path | None) -> None:
    seen: dict[Path, str] = {}
    for name, path in named_paths.items():
        if path is None:
            continue
        resolved = path.resolve()
        if resolved in seen:
            raise SkillError(f"input/output path alias refused: {name} and {seen[resolved]} both resolve to {resolved}")
        seen[resolved] = name


def ensure_new_destinations(force: bool, **named_paths: Path | None) -> None:
    for name, path in named_paths.items():
        if path and path.exists() and not force:
            raise SkillError(f"refusing to overwrite existing {name} without --force: {path}")


def require_id(value: Any, where: str) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise SkillError(f"{where} must match {ID_RE.pattern}")
    return value


def validate_evidence(value: Any, where: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(value, dict):
        return [f"{where} must be an object"]
    for key in ("file", "locator"):
        if not isinstance(value.get(key), str) or not value.get(key, "").strip():
            errors.append(f"{where}.{key} must be a non-empty source locator")
    if "quote" in value and not isinstance(value["quote"], str):
        errors.append(f"{where}.quote must be text when supplied")
    return errors


def validate_spec(spec: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(spec, dict):
        return ["specification root must be an object"]
    if spec.get("schema_version") != "source-bound-diagram/v1":
        errors.append("schema_version must be source-bound-diagram/v1")
    for key in ("case_id", "title"):
        if not isinstance(spec.get(key), str) or not spec.get(key, "").strip():
            errors.append(f"{key} must be non-empty text")
    nodes = spec.get("nodes")
    edges = spec.get("edges")
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes must be a non-empty array")
        nodes = []
    if not isinstance(edges, list):
        errors.append("edges must be an array")
        edges = []
    ids: set[str] = set()
    layers: set[int] = set()
    for index, node in enumerate(nodes):
        where = f"nodes[{index}]"
        if not isinstance(node, dict):
            errors.append(f"{where} must be an object")
            continue
        try:
            node_id = require_id(node.get("id"), f"{where}.id")
            if node_id in ids:
                errors.append(f"duplicate element id: {node_id}")
            ids.add(node_id)
        except SkillError as exc:
            errors.append(str(exc))
        if not isinstance(node.get("label"), str) or not node.get("label", "").strip():
            errors.append(f"{where}.label must be non-empty text")
        layer = node.get("layer", 0)
        if isinstance(layer, bool) or not isinstance(layer, int) or layer < 0:
            errors.append(f"{where}.layer must be a non-negative integer")
        else:
            layers.add(layer)
        if "group" in node and (not isinstance(node["group"], str) or not node["group"].strip()):
            errors.append(f"{where}.group must be non-empty text when supplied")
        if "kind" in node and node["kind"] not in ("apparatus", "process", "entity", "data", "milestone"):
            errors.append(f"{where}.kind has unsupported value {node['kind']!r}")
        errors.extend(validate_evidence(node.get("source"), f"{where}.source"))
    edge_ids: set[str] = set()
    for index, edge in enumerate(edges):
        where = f"edges[{index}]"
        if not isinstance(edge, dict):
            errors.append(f"{where} must be an object")
            continue
        try:
            edge_id = require_id(edge.get("id"), f"{where}.id")
            if edge_id in ids or edge_id in edge_ids:
                errors.append(f"duplicate element id: {edge_id}")
            edge_ids.add(edge_id)
        except SkillError as exc:
            errors.append(str(exc))
        source, target = edge.get("source"), edge.get("target")
        if source not in ids:
            errors.append(f"{where}.source references unknown node {source!r}")
        if target not in ids:
            errors.append(f"{where}.target references unknown node {target!r}")
        if source == target and source in ids:
            errors.append(f"{where} self-loops are not supported by the deterministic layout")
        if edge.get("relation") not in RELATIONS:
            errors.append(f"{where}.relation must be one of {sorted(RELATIONS)}")
        if "label" in edge and not isinstance(edge["label"], str):
            errors.append(f"{where}.label must be text")
        errors.extend(validate_evidence(edge.get("evidence"), f"{where}.evidence"))
    canvas = spec.get("canvas", {})
    if not isinstance(canvas, dict):
        errors.append("canvas must be an object")
    else:
        for key in ("width", "height"):
            if key in canvas and (isinstance(canvas[key], bool) or not isinstance(canvas[key], (int, float)) or not math.isfinite(canvas[key]) or canvas[key] < 300):
                errors.append(f"canvas.{key} must be a finite number >= 300")
    if layers and layers != set(range(max(layers) + 1)):
        errors.append("node layers must be contiguous integers beginning at 0")
    return errors


def load_valid_spec(path: Path) -> dict[str, Any]:
    spec = read_json(path)
    errors = validate_spec(spec)
    if errors:
        raise SkillError("invalid relationship specification: " + "; ".join(errors))
    return spec


def command_validate(args: argparse.Namespace) -> int:
    ensure_distinct_paths(specification=args.spec, report=args.report)
    ensure_new_destinations(args.force, report=args.report)
    spec = read_json(args.spec)
    errors = validate_spec(spec)
    report = {
        "status": "valid" if not errors else "invalid",
        "spec": str(args.spec),
        "nodes": len(spec.get("nodes", [])) if isinstance(spec, dict) else 0,
        "edges": len(spec.get("edges", [])) if isinstance(spec, dict) else 0,
        "errors": errors,
    }
    if args.report:
        write_json(args.report, report, args.force)
    emit(report)
    return 0 if not errors else 2


def text_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in "WFA" else 1 for char in text)


def wrap_label(text: str, limit: int = 22, max_lines: int = 3) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text.strip():
        candidate = current + char
        if current and text_width(candidate) > limit:
            lines.append(current)
            current = char
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        raise SkillError(f"label requires more than {max_lines} lines; refusing to truncate scientific text: {text!r}")
    return lines or [""]


def svg_element(tag: str, **attrs: Any) -> ET.Element:
    converted = {}
    for key, value in attrs.items():
        if value is not None:
            converted[key.rstrip("_").replace("_", "-")] = str(value)
    return ET.Element(f"{{{SVG_NS}}}{tag}", converted)


def sub(parent: ET.Element, tag: str, **attrs: Any) -> ET.Element:
    child = svg_element(tag, **attrs)
    parent.append(child)
    return child


def layout_spec(spec: dict[str, Any]) -> tuple[float, float, dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    nodes = spec["nodes"]
    layers = sorted({node.get("layer", 0) for node in nodes})
    layer_index = {layer: index for index, layer in enumerate(layers)}
    groups: list[str] = []
    for node in nodes:
        group = node.get("group", "Main")
        if group not in groups:
            groups.append(group)
    node_w, node_h, col_w = 190, 70, 250
    margin_x, title_h, header_h, gap_y, group_gap, legend_h = 60, 82, 44, 20, 24, 112
    lane_heights: dict[str, int] = {}
    for group in groups:
        maximum = 1
        for layer in layers:
            count = sum(1 for node in nodes if node.get("group", "Main") == group and node.get("layer", 0) == layer)
            maximum = max(maximum, count)
        lane_heights[group] = header_h + maximum * (node_h + gap_y) + 18
    required_w = margin_x * 2 + len(layers) * col_w
    required_h = title_h + sum(lane_heights.values()) + group_gap * (len(groups) - 1) + legend_h
    canvas = spec.get("canvas", {})
    width = float(canvas.get("width", max(760, required_w)))
    height = float(canvas.get("height", max(460, required_h)))
    if width < required_w or height < required_h:
        raise SkillError(f"canvas {width:g}x{height:g} is too small; required at least {required_w}x{required_h}")
    positions: dict[str, dict[str, Any]] = {}
    lanes: list[dict[str, Any]] = []
    y = title_h
    for group in groups:
        lane_h = lane_heights[group]
        lanes.append({"id": group, "x": 28, "y": y, "width": width - 56, "height": lane_h})
        for layer in layers:
            cell_nodes = [node for node in nodes if node.get("group", "Main") == group and node.get("layer", 0) == layer]
            for row, node in enumerate(cell_nodes):
                x = margin_x + layer_index[layer] * col_w + (col_w - node_w) / 2
                node_y = y + header_h + row * (node_h + gap_y)
                positions[node["id"]] = {"x": x, "y": node_y, "width": node_w, "height": node_h, "layer": layer, "group": group}
        y += lane_h + group_gap
    return width, height, positions, lanes, layer_index


def add_marker(defs: ET.Element, marker_id: str, color: str, bar: bool = False) -> None:
    marker = sub(defs, "marker", id=marker_id, viewBox="0 0 12 12", refX=10 if not bar else 2,
                 refY=6, markerWidth=9, markerHeight=9, orient="auto", markerUnits="strokeWidth")
    if bar:
        sub(marker, "line", x1=3, y1=1, x2=3, y2=11, stroke=color, stroke_width=2.2)
    else:
        sub(marker, "path", d="M 1 1 L 11 6 L 1 11 z", fill=color)


def border_points(a: dict[str, Any], b: dict[str, Any]) -> tuple[float, float, float, float]:
    ax, ay = a["x"] + a["width"] / 2, a["y"] + a["height"] / 2
    bx, by = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        raise SkillError("coincident nodes cannot be connected")
    def endpoint(center_x: float, center_y: float, width: float, height: float, sign: float) -> tuple[float, float]:
        tx = abs((width / 2) / dx) if dx else math.inf
        ty = abs((height / 2) / dy) if dy else math.inf
        scale = min(tx, ty) * sign
        return center_x + dx * scale, center_y + dy * scale
    x1, y1 = endpoint(ax, ay, a["width"], a["height"], 1)
    x2, y2 = endpoint(bx, by, b["width"], b["height"], -1)
    return x1, y1, x2, y2


def segments_cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float], d: tuple[float, float]) -> bool:
    def orient(p: tuple[float, float], q: tuple[float, float], r: tuple[float, float]) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return orient(a, b, c) * orient(a, b, d) < 0 and orient(c, d, a) * orient(c, d, b) < 0


def point_hits_nodes(point: tuple[float, float], positions: dict[str, dict[str, Any]], excluded: set[str]) -> list[str]:
    x, y = point
    hits = []
    for node_id, node in positions.items():
        if node_id in excluded:
            continue
        if node["x"] - 2 <= x <= node["x"] + node["width"] + 2 and node["y"] - 2 <= y <= node["y"] + node["height"] + 2:
            hits.append(node_id)
    return hits


def quadratic_route(source: dict[str, Any], target: dict[str, Any], where: str,
                    positions: dict[str, dict[str, Any]], excluded: set[str]) -> tuple[str, list[tuple[float, float]], tuple[float, float], list[str]] | None:
    if where == "below":
        sx, sy = source["x"] + source["width"] / 2, source["y"] + source["height"]
        tx, ty = target["x"] + target["width"] / 2, target["y"] + target["height"]
        group = source["group"] if source["group"] == target["group"] else None
        obstacles = [node for node in positions.values() if group is None or node["group"] == group]
        control_y = max(node["y"] + node["height"] for node in obstacles) + 55
    else:
        sx, sy = source["x"] + source["width"] / 2, source["y"]
        tx, ty = target["x"] + target["width"] / 2, target["y"]
        group = source["group"] if source["group"] == target["group"] else None
        obstacles = [node for node in positions.values() if group is None or node["group"] == group]
        control_y = min(node["y"] for node in obstacles) - 55
    control_x = (sx + tx) / 2
    points = []
    collisions: set[str] = set()
    for index in range(65):
        t = index / 64
        x = (1 - t) ** 2 * sx + 2 * (1 - t) * t * control_x + t ** 2 * tx
        y = (1 - t) ** 2 * sy + 2 * (1 - t) * t * control_y + t ** 2 * ty
        points.append((x, y))
        collisions.update(point_hits_nodes((x, y), positions, excluded))
    if collisions:
        return None
    path = f"M {sx:g} {sy:g} Q {control_x:g} {control_y:g} {tx:g} {ty:g}"
    return path, points, points[len(points) // 2], []


def generate_svg(spec: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    width, height, positions, lanes, _ = layout_spec(spec)
    root = svg_element("svg", id="scientific-diagram", viewBox=f"0 0 {width:g} {height:g}",
                       width=f"{width:g}", height=f"{height:g}", role="img",
                       aria_label=spec["title"], data_case_id=spec["case_id"],
                       data_schema_version=spec["schema_version"])
    metadata = sub(root, "metadata", id="relationship-spec")
    metadata.text = json.dumps(spec, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    defs = sub(root, "defs", id="relation-markers")
    for relation, style in RELATIONS.items():
        if style["marker"]:
            add_marker(defs, style["marker"], style["color"], relation == "inhibition")
    sub(root, "rect", id="canvas-background", x=0, y=0, width=width, height=height, fill="#ffffff")
    title = sub(root, "text", id="diagram-title", x=width / 2, y=42, text_anchor="middle",
                font_family="Noto Sans CJK SC,Source Han Sans SC,Microsoft YaHei,SimSun,DejaVu Sans,sans-serif",
                font_size=24, font_weight=600, fill="#18181b")
    title.text = spec["title"]
    groups_root = sub(root, "g", id="groups")
    for index, lane in enumerate(lanes):
        group = sub(groups_root, "g", id=f"lane-{index}", data_group=lane["id"])
        sub(group, "rect", id=f"lane-{index}-background", x=lane["x"], y=lane["y"], width=lane["width"],
            height=lane["height"], rx=12, fill="#fafafa", stroke="#d4d4d8", stroke_width=1)
        label = sub(group, "text", id=f"lane-{index}-label", x=lane["x"] + 16, y=lane["y"] + 28,
                    font_size=15, font_weight=600, fill="#3f3f46", font_family="Noto Sans CJK SC,DejaVu Sans,sans-serif")
        label.text = lane["id"]
    edges_root = sub(root, "g", id="edges")
    edge_geometry: list[tuple[str, list[tuple[float, float]], set[str]]] = []
    routed_edges: list[str] = []
    for edge in spec["edges"]:
        style = RELATIONS[edge["relation"]]
        source_position, target_position = positions[edge["source"]], positions[edge["target"]]
        excluded = {edge["source"], edge["target"]}
        x1, y1, x2, y2 = border_points(source_position, target_position)
        direct_points = [(x1, y1), (x2, y2)]
        direct_collisions: set[str] = set()
        for index in range(65):
            t = index / 64
            direct_collisions.update(point_hits_nodes((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t), positions, excluded))
        skip_layers = abs(source_position["layer"] - target_position["layer"]) > 1
        routing = "direct"
        route = None
        if skip_layers or direct_collisions:
            for where in ("below", "above"):
                route = quadratic_route(source_position, target_position, where, positions, excluded)
                if route:
                    routing = f"quadratic-{where}"
                    break
            if not route:
                raise SkillError(f"no collision-free route for edge {edge['id']}; revise grouping/layers rather than certifying a false connection")
        group = sub(edges_root, "g", id=f"edge-{edge['id']}", data_relation=edge["relation"],
                    data_source=edge["source"], data_target=edge["target"], data_routing=routing)
        line_attrs: dict[str, Any] = {"id": f"edge-{edge['id']}-line", "stroke": style["color"],
                                      "stroke_width": 2.2, "fill": "none"}
        if style["dash"]:
            line_attrs["stroke_dasharray"] = style["dash"]
        if style["marker"]:
            line_attrs["marker_end"] = f"url(#{style['marker']})"
        if route:
            path_d, points, label_point, _ = route
            line_attrs["d"] = path_d
            sub(group, "path", **line_attrs)
            routed_edges.append(edge["id"])
            label_x, label_y = label_point[0], label_point[1] - 7
        else:
            points = direct_points
            line_attrs.update(x1=round(x1, 2), y1=round(y1, 2), x2=round(x2, 2), y2=round(y2, 2))
            sub(group, "line", **line_attrs)
            label_x, label_y = (x1 + x2) / 2, (y1 + y2) / 2 - 7
        if edge.get("label"):
            label = sub(group, "text", id=f"edge-{edge['id']}-label", x=label_x, y=label_y,
                        text_anchor="middle", font_size=13, fill=style["color"], stroke="#ffffff", stroke_width=3,
                        paint_order="stroke", font_family="Noto Sans CJK SC,DejaVu Sans,sans-serif")
            label.text = edge["label"]
        edge_geometry.append((edge["id"], points, excluded))
    nodes_root = sub(root, "g", id="nodes")
    for node in spec["nodes"]:
        position = positions[node["id"]]
        kind = node.get("kind", "entity")
        group = sub(nodes_root, "g", id=f"node-{node['id']}", data_node_id=node["id"], data_kind=kind,
                    data_source_file=node["source"]["file"], data_source_locator=node["source"]["locator"])
        shape_type = "ellipse" if kind in ("data", "milestone") else "rect"
        shape_attrs: dict[str, Any] = {"id": f"node-{node['id']}-shape", "fill": "#ffffff", "stroke": "#27272a", "stroke_width": 1.6}
        if shape_type == "rect":
            shape_attrs.update(x=position["x"], y=position["y"], width=position["width"], height=position["height"],
                               rx=12 if kind == "apparatus" else 5)
        else:
            shape_attrs.update(cx=position["x"] + position["width"] / 2, cy=position["y"] + position["height"] / 2,
                               rx=position["width"] / 2, ry=position["height"] / 2)
        sub(group, shape_type, **shape_attrs)
        lines = wrap_label(node["label"])
        text = sub(group, "text", id=f"node-{node['id']}-label", x=position["x"] + position["width"] / 2,
                   y=position["y"] + position["height"] / 2 - (len(lines) - 1) * 9 + 5,
                   text_anchor="middle", font_size=16, fill="#18181b", data_full_label=node["label"],
                   font_family="Noto Sans CJK SC,Source Han Sans SC,Microsoft YaHei,SimSun,DejaVu Sans,sans-serif")
        for line_index, line in enumerate(lines):
            tspan = sub(text, "tspan", x=position["x"] + position["width"] / 2,
                        dy=0 if line_index == 0 else 19, id=f"node-{node['id']}-label-line-{line_index}")
            tspan.text = line
        if "value" in node or "unit" in node:
            value_text = " ".join(str(node[key]) for key in ("value", "unit") if key in node)
            annotation = sub(group, "text", id=f"node-{node['id']}-value", x=position["x"] + position["width"] / 2,
                             y=position["y"] + position["height"] - 7, text_anchor="middle", font_size=11,
                             fill="#52525b", font_family="DejaVu Sans,sans-serif")
            annotation.text = value_text
    used_relations = list(dict.fromkeys(edge["relation"] for edge in spec["edges"]))
    legend = sub(root, "g", id="legend", data_relation_count=len(used_relations))
    legend_title = sub(legend, "text", id="legend-title", x=40, y=height - 82, font_size=14,
                       font_weight=600, fill="#3f3f46", font_family="Noto Sans CJK SC,DejaVu Sans,sans-serif")
    legend_title.text = "关系图例 / Relation legend"
    for index, relation in enumerate(used_relations):
        style = RELATIONS[relation]
        x = 42 + (index % 5) * max(145, (width - 84) / 5)
        y = height - 52 + (index // 5) * 25
        item = sub(legend, "g", id=f"legend-{relation}", data_relation=relation)
        attrs: dict[str, Any] = {"x1": x, "y1": y, "x2": x + 38, "y2": y, "stroke": style["color"], "stroke_width": 2.2}
        if style["dash"]:
            attrs["stroke_dasharray"] = style["dash"]
        if style["marker"]:
            attrs["marker_end"] = f"url(#{style['marker']})"
        sub(item, "line", **attrs)
        label = sub(item, "text", id=f"legend-{relation}-label", x=x + 48, y=y + 5, font_size=13,
                    fill="#3f3f46", font_family="Noto Sans CJK SC,DejaVu Sans,sans-serif")
        label.text = relation
    crossings: set[tuple[str, str]] = set()
    for index, (first_id, first_points, first_nodes) in enumerate(edge_geometry):
        for second_id, second_points, second_nodes in edge_geometry[index + 1:]:
            if first_nodes & second_nodes:
                continue
            if any(segments_cross(a, b, c, d)
                   for a, b in zip(first_points, first_points[1:])
                   for c, d in zip(second_points, second_points[1:])):
                crossings.add((first_id, second_id))
    xml_ids = [element.get("id") for element in walk(root) if element.get("id")]
    duplicate_xml_ids = sorted({item for item in xml_ids if xml_ids.count(item) > 1})
    if duplicate_xml_ids:
        raise SkillError(f"generated XML id collision; rename source ids to avoid reserved prefixes: {duplicate_xml_ids}")
    ET.indent(root, space="  ")
    report = {
        "status": "generated",
        "case_id": spec["case_id"],
        "canvas": {"width": width, "height": height},
        "nodes": len(spec["nodes"]),
        "edges": len(spec["edges"]),
        "relations": used_relations,
        "collision_avoiding_routed_edges": routed_edges,
        "possible_edge_crossings": sorted([list(item) for item in crossings]),
        "editable_text": True,
        "embedded_raster_images": 0,
    }
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n", report


def command_generate(args: argparse.Namespace) -> int:
    ensure_distinct_paths(specification=args.spec, svg_output=args.out, report=args.report)
    ensure_new_destinations(args.force, svg_output=args.out, report=args.report)
    spec = load_valid_spec(args.spec)
    svg, report = generate_svg(spec)
    atomic_text(args.out, svg, args.force)
    report.update({"svg": str(args.out), "sha256": sha256(args.out), "bytes": args.out.stat().st_size})
    if args.report:
        write_json(args.report, report, args.force)
    emit(report)
    return 0


def local_name(tag: Any) -> str:
    # ElementTree uses callable sentinels for comments and processing instructions.
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_svg(path: Path) -> ET.Element:
    try:
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
        root = ET.parse(path, parser=parser).getroot()
    except (ET.ParseError, OSError) as exc:
        raise SkillError(f"cannot parse SVG {path}: {exc}") from exc
    if local_name(root.tag) != "svg":
        raise SkillError(f"not an SVG document: {path}")
    return root


def walk(root: ET.Element) -> Iterable[ET.Element]:
    yield root
    for child in root:
        yield from walk(child)


def command_inspect(args: argparse.Namespace) -> int:
    ensure_distinct_paths(svg=args.svg, expected_spec=args.expect_spec, report=args.report)
    ensure_new_destinations(args.force, report=args.report)
    errors: list[str] = []
    warnings: list[str] = []
    try:
        root = parse_svg(args.svg)
    except SkillError as exc:
        report = {"status": "invalid", "svg": str(args.svg), "errors": [str(exc)], "warnings": []}
        if args.report:
            write_json(args.report, report, args.force)
        emit(report)
        return 2
    elements = list(walk(root))
    ids = [element.get("id") for element in elements if element.get("id")]
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        errors.append(f"duplicate XML ids: {duplicates}")
    images = [element for element in elements if local_name(element.tag) == "image"]
    if images:
        errors.append("raster image elements found; editable vector-only output required")
    texts = [element for element in elements if local_name(element.tag) == "text"]
    if not texts:
        errors.append("no editable SVG text elements found")
    view_box = root.get("viewBox")
    if not view_box:
        errors.append("missing viewBox")
        bounds = None
    else:
        try:
            bounds = [float(value) for value in re.split(r"[ ,]+", view_box.strip())]
            if len(bounds) != 4 or bounds[2] <= 0 or bounds[3] <= 0:
                raise ValueError
        except ValueError:
            errors.append(f"invalid viewBox: {view_box}")
            bounds = None
    if bounds:
        for text in texts:
            try:
                x, y = float(text.get("x", "0")), float(text.get("y", "0"))
                if not (bounds[0] <= x <= bounds[0] + bounds[2] and bounds[1] <= y <= bounds[1] + bounds[3]):
                    warnings.append(f"text anchor outside canvas: {text.get('id', '(no id)')}")
            except ValueError:
                warnings.append(f"non-numeric text anchor: {text.get('id', '(no id)')}")
    expected: dict[str, Any] | None = None
    if args.expect_spec:
        expected = load_valid_spec(args.expect_spec)
        actual_nodes = {element.get("data-node-id") for element in elements if element.get("data-node-id")}
        expected_nodes = {node["id"] for node in expected["nodes"]}
        if actual_nodes != expected_nodes:
            errors.append(f"node id mismatch: expected {sorted(expected_nodes)}, got {sorted(actual_nodes)}")
        actual_edges = {element.get("id")[5:] for element in elements
                        if element.get("id", "").startswith("edge-") and element.get("data-relation")}
        expected_edges = {edge["id"] for edge in expected["edges"]}
        if actual_edges != expected_edges:
            errors.append(f"edge id mismatch: expected {sorted(expected_edges)}, got {sorted(actual_edges)}")
        by_id = {element.get("id"): element for element in elements if element.get("id")}
        for edge in expected["edges"]:
            group = by_id.get(f"edge-{edge['id']}")
            if group is None or group.get("data-relation") != edge["relation"] or group.get("data-source") != edge["source"] or group.get("data-target") != edge["target"]:
                errors.append(f"edge semantics changed or missing: {edge['id']}")
        for node in expected["nodes"]:
            label = by_id.get(f"node-{node['id']}-label")
            if label is None or label.get("data-full-label") != node["label"]:
                errors.append(f"editable node label mismatch: {node['id']}")
        metadata = by_id.get("relationship-spec")
        if metadata is None or not metadata.text:
            errors.append("embedded relationship specification is missing")
        else:
            try:
                embedded = json.loads(metadata.text)
                if embedded != expected:
                    errors.append("embedded relationship specification differs from input")
            except json.JSONDecodeError:
                errors.append("embedded relationship specification is invalid JSON")
    report = {
        "status": "valid" if not errors else "invalid",
        "svg": str(args.svg),
        "sha256": sha256(args.svg),
        "bytes": args.svg.stat().st_size,
        "viewBox": view_box,
        "xml_ids": len(ids),
        "editable_text_elements": len(texts),
        "raster_image_elements": len(images),
        "errors": errors,
        "warnings": sorted(set(warnings)),
        "expected_spec_checked": bool(expected),
        "expected_spec_sha256": sha256(args.expect_spec) if expected else None,
    }
    if args.report:
        write_json(args.report, report, args.force)
    emit(report)
    return 0 if not errors else 2


def canonical_outside_targets(element: ET.Element, targets: set[str]) -> Any:
    element_id = element.get("id")
    if element_id in targets:
        return ("authorized-target-subtree", element_id)
    return (element.tag, tuple(sorted(element.attrib.items())), element.text or "", element.tail or "",
            tuple(canonical_outside_targets(child, targets) for child in element))


def element_map(root: ET.Element) -> dict[str, ET.Element]:
    result: dict[str, ET.Element] = {}
    for element in walk(root):
        element_id = element.get("id")
        if element_id:
            if element_id in result:
                raise SkillError(f"duplicate XML id: {element_id}")
            result[element_id] = element
    return result


def update_embedded_spec(after_map: dict[str, ET.Element], changes: list[dict[str, Any]], targets: set[str]) -> None:
    metadata = after_map.get("relationship-spec")
    if metadata is None or not metadata.text:
        return
    try:
        spec = json.loads(metadata.text)
    except json.JSONDecodeError as exc:
        raise SkillError("cannot update stale embedded relationship specification: invalid JSON") from exc
    changed = False
    for change in changes:
        if change.get("op") != "replace_text":
            continue
        target = change["element_id"]
        if target == "diagram-title" and isinstance(spec, dict):
            spec["title"] = change["after"]
            changed = True
        for node in spec.get("nodes", []) if isinstance(spec, dict) else []:
            if target == f"node-{node.get('id')}-label":
                node["label"] = change["after"]
                changed = True
        for edge in spec.get("edges", []) if isinstance(spec, dict) else []:
            if target == f"edge-{edge.get('id')}-label":
                edge["label"] = change["after"]
                changed = True
    if changed:
        metadata.text = json.dumps(spec, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        targets.add("relationship-spec")
        changes.append({"op": "synchronize_embedded_spec", "element_id": "relationship-spec"})


def command_edit(args: argparse.Namespace) -> int:
    ensure_distinct_paths(input_svg=args.input, operations=args.operations, output_svg=args.out, report=args.report)
    ensure_new_destinations(args.force, output_svg=args.out, report=args.report)
    before = parse_svg(args.input)
    operations_doc = read_json(args.operations)
    operations = operations_doc.get("operations") if isinstance(operations_doc, dict) else operations_doc
    if not isinstance(operations, list) or not operations:
        raise SkillError("operations must be a non-empty array or an object containing operations")
    if isinstance(operations_doc, dict) and "expected_input_sha256" in operations_doc:
        if operations_doc["expected_input_sha256"] != sha256(args.input):
            raise SkillError("input SVG sha256 does not match expected_input_sha256")
    before_map = element_map(before)
    after = parse_svg(args.input)
    after_map = element_map(after)
    allowed_attributes = {"fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "font-size", "font-family"}
    changes: list[dict[str, Any]] = []
    targets: set[str] = set()
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise SkillError(f"operations[{index}] must be an object")
        target = require_id(operation.get("element_id"), f"operations[{index}].element_id")
        if target not in after_map:
            raise SkillError(f"operations[{index}] target not found: {target}")
        element = after_map[target]
        op = operation.get("op")
        if op == "replace_text":
            if local_name(element.tag) != "text":
                raise SkillError(f"replace_text target must be an SVG text element: {target}")
            if not isinstance(operation.get("text"), str) or not operation["text"].strip():
                raise SkillError(f"operations[{index}].text must be non-empty text")
            old = "".join(element.itertext())
            children = list(element)
            if children:
                # Keep every existing tspan and its stable ID. Empty trailing tspans
                # have no rendered content and can be edited again later.
                element.text = None
                children[0].text = operation["text"]
                for child in children[1:]:
                    child.text = ""
            else:
                element.text = operation["text"]
            if "data-full-label" in element.attrib:
                element.set("data-full-label", operation["text"])
            changes.append({"op": op, "element_id": target, "before": old, "after": operation["text"]})
        elif op == "set_attribute":
            name = operation.get("name")
            value = operation.get("value")
            if name not in allowed_attributes:
                raise SkillError(f"attribute {name!r} is not editable; allowed: {sorted(allowed_attributes)}")
            if not isinstance(value, (str, int, float)) or isinstance(value, float) and not math.isfinite(value):
                raise SkillError(f"operations[{index}].value must be text or a finite number")
            old = element.get(name)
            element.set(name, str(value))
            changes.append({"op": op, "element_id": target, "name": name, "before": old, "after": str(value)})
        else:
            raise SkillError(f"unsupported operation {op!r}; use replace_text or set_attribute")
        targets.add(target)
    update_embedded_spec(after_map, changes, targets)
    new_map = element_map(after)
    if set(new_map) != set(before_map):
        raise SkillError("edit changed the XML id set; non-target structural change refused")
    preserved = canonical_outside_targets(before, targets) == canonical_outside_targets(after, targets)
    non_target_changes = [] if preserved else ["document content outside authorized target subtrees"]
    if not preserved:
        raise SkillError("non-target document content (including comments or un-IDed nodes) changed; refusing output")
    atomic_text(args.out, '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(after, encoding="unicode") + "\n", args.force)
    report = {
        "status": "edited",
        "input": str(args.input),
        "output": str(args.out),
        "input_sha256": sha256(args.input),
        "output_sha256": sha256(args.out),
        "changes": changes,
        "target_ids": sorted(targets),
        "non_target_semantic_changes": non_target_changes,
        "comments_and_processing_instructions_preserved": True,
        "preserved_non_target_ids": sorted(set(before_map) - targets),
    }
    write_json(args.report, report, args.force)
    emit(report)
    return 0


def probe_backend() -> dict[str, Any]:
    commands = {}
    for name in ("rsvg-convert", "inkscape", "convert", "fc-match", "fc-list", "pdftotext", "pdftoppm", "pdfinfo"):
        commands[name] = shutil.which(name)
    modules = {}
    for name in ("cairosvg", "PIL", "pypdf"):
        modules[name] = importlib.util.find_spec(name) is not None
    return {"commands": commands, "python_modules": modules}


def select_backend(requested: str) -> str:
    available = probe_backend()
    if requested != "auto":
        if requested == "cairosvg" and not available["python_modules"]["cairosvg"]:
            raise SkillError("requested renderer cairosvg is unavailable")
        if requested in ("rsvg-convert", "inkscape", "convert") and not available["commands"][requested]:
            raise SkillError(f"requested renderer {requested} is unavailable")
        if requested not in ("cairosvg", "rsvg-convert", "inkscape", "convert"):
            raise SkillError(f"unknown renderer: {requested}")
        return requested
    if available["python_modules"]["cairosvg"]:
        return "cairosvg"
    for name in ("rsvg-convert", "inkscape", "convert"):
        if available["commands"][name]:
            return name
    raise SkillError("no SVG renderer available; editable SVG is preserved but PNG/PDF cannot be produced")


def backend_version(backend: str) -> str:
    if backend == "cairosvg":
        return importlib.metadata.version("cairosvg")
    command = shutil.which(backend)
    if not command:
        return "unavailable"
    try:
        result = subprocess.run([command, "--version"], capture_output=True, text=True, timeout=15, check=False)
        return (result.stdout or result.stderr).splitlines()[0]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"version probe failed: {exc}"


def check_font(requested: str | None) -> dict[str, Any]:
    if not requested:
        return {"requested": None, "status": "not_requested"}
    command = shutil.which("fc-match")
    if not command:
        raise SkillError(f"font {requested!r} was requested but fc-match is unavailable; font cannot be verified")
    result = subprocess.run([command, "-f", "%{family}\n", requested], capture_output=True, text=True, timeout=15, check=False)
    if result.returncode != 0:
        raise SkillError(f"fc-match failed for {requested!r}: {result.stderr.strip()}")
    actual = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
    normalized = lambda text: re.sub(r"[\s_-]+", "", text).casefold()
    families = [item.strip() for item in actual.split(",") if item.strip()]
    if not any(normalized(requested) == normalized(family) for family in families):
        raise SkillError(f"requested font {requested!r} is unavailable; fontconfig substitutes {actual!r}")
    return {"requested": requested, "resolved": actual, "status": "matched"}


def png_dimensions(path: Path) -> list[int]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise SkillError(f"invalid PNG signature: {path}")
    offset, dimensions, saw_idat, saw_iend = 8, None, False, False
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise SkillError(f"truncated PNG chunk {kind!r}: {path}")
        payload = data[offset + 8:offset + 8 + length]
        expected_crc = struct.unpack(">I", data[offset + 8 + length:end])[0]
        if zlib.crc32(kind + payload) & 0xffffffff != expected_crc:
            raise SkillError(f"PNG CRC mismatch in {kind!r}: {path}")
        if kind == b"IHDR" and dimensions is None:
            if length != 13:
                raise SkillError(f"invalid PNG IHDR: {path}")
            dimensions = list(struct.unpack(">II", payload[:8]))
        elif kind == b"IDAT":
            saw_idat = True
        elif kind == b"IEND":
            saw_iend = True
            break
        offset = end
    if not dimensions or not all(value > 0 for value in dimensions) or not saw_idat or not saw_iend:
        raise SkillError(f"incomplete PNG or zero pixel dimensions: {path}")
    try:
        image = importlib.import_module("PIL.Image").open(path)
        image.load()
    except ImportError:
        pass
    except Exception as exc:
        raise SkillError(f"PNG pixel decoding failed: {path}: {exc}") from exc
    return dimensions


def pdf_page_count(path: Path) -> int:
    with path.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            raise SkillError(f"invalid PDF signature: {path}")
    try:
        pypdf = importlib.import_module("pypdf")
    except ImportError:
        command = shutil.which("pdfinfo")
        if not command:
            raise SkillError("PDF readability requires pypdf or declared pdfinfo; neither is available")
        result = subprocess.run([command, str(path)], capture_output=True, text=True, timeout=30, check=False)
        match = re.search(r"^Pages:\s+(\d+)$", result.stdout, re.MULTILINE)
        if result.returncode != 0 or not match:
            raise SkillError(f"pdfinfo could not open PDF: {result.stderr.strip()}")
        count = int(match.group(1))
    else:
        try:
            count = len(pypdf.PdfReader(str(path)).pages)
        except Exception as exc:
            raise SkillError(f"PDF parser could not open {path}: {exc}") from exc
    if count < 1:
        raise SkillError(f"PDF has no pages: {path}")
    return count


def artifact_record(path: Path, role: str, relative_to: Path | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {"role": role, "path": str(path.relative_to(relative_to)) if relative_to else str(path)}
    if not path.is_file():
        record.update({"exists": False, "valid": False, "error": "not a regular file"})
        return record
    record.update({"exists": True, "bytes": path.stat().st_size, "sha256": sha256(path)})
    try:
        if path.stat().st_size == 0:
            raise SkillError("empty file")
        suffix = path.suffix.lower()
        if suffix == ".png":
            record["pixel_dimensions"] = png_dimensions(path)
            record["format"] = "PNG"
        elif suffix == ".pdf":
            record["pages"] = pdf_page_count(path)
            record["format"] = "PDF"
        elif suffix == ".svg":
            svg_root = parse_svg(path)
            record["format"] = "SVG"
            record["case_id"] = svg_root.get("data-case-id")
        elif suffix == ".json":
            parsed = read_json(path)
            record["format"] = "JSON"
            if isinstance(parsed, dict) and "case_id" in parsed:
                record["case_id"] = parsed["case_id"]
        else:
            record["format"] = suffix.lstrip(".") or "unknown"
        record["valid"] = True
    except (SkillError, OSError, ValueError) as exc:
        record.update({"valid": False, "error": str(exc)})
    return record


def run_renderer(backend: str, source: Path, png: Path | None, pdf: Path | None) -> list[str]:
    commands: list[str] = []
    if backend == "cairosvg":
        cairosvg = importlib.import_module("cairosvg")
        if png:
            cairosvg.svg2png(url=str(source), write_to=str(png))
            commands.append("cairosvg.svg2png")
        if pdf:
            cairosvg.svg2pdf(url=str(source), write_to=str(pdf))
            commands.append("cairosvg.svg2pdf")
        return commands
    executable = shutil.which(backend)
    if not executable:
        raise SkillError(f"renderer disappeared after probe: {backend}")
    for target in [item for item in (png, pdf) if item]:
        if backend == "rsvg-convert":
            command = [executable, "-f", "png" if target.suffix.lower() == ".png" else "pdf", "-o", str(target), str(source)]
        elif backend == "inkscape":
            command = [executable, str(source), f"--export-filename={target}"]
        else:
            command = [executable, str(source), str(target)]
        commands.append(" ".join(command))
        result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        if result.returncode != 0:
            raise SkillError(f"{backend} failed for {target.name}: {result.stderr.strip() or result.stdout.strip()}")
    return commands


def safe_render_target(out_dir: Path, value: str | None) -> Path | None:
    if not value:
        return None
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise SkillError(f"render output must remain under --out-dir: {value}")
    target = (out_dir / relative).resolve()
    try:
        target.relative_to(out_dir.resolve())
    except ValueError as exc:
        raise SkillError(f"render output escapes --out-dir: {value}") from exc
    return target


def assert_safe_svg_for_render(root: ET.Element) -> None:
    forbidden_tags = {"script", "foreignObject", "image", "animate", "animateMotion", "animateTransform", "set"}

    def check_urls(text: str) -> None:
        for reference in re.findall(r"url\(\s*([^)]+?)\s*\)", text, flags=re.IGNORECASE):
            if not reference.strip().strip("\"'").startswith("#"):
                raise SkillError("external CSS/attribute URL references are refused for rendering")

    for element in walk(root):
        if local_name(element.tag) in forbidden_tags:
            raise SkillError(f"unsafe or non-vector SVG element refused for rendering: {local_name(element.tag)}")
        for name, value in element.attrib.items():
            if local_name(name) == "href" and not value.startswith("#"):
                raise SkillError("external/file/data SVG references are refused; use self-contained vector source")
            check_urls(value)
        if local_name(element.tag) == "style" and element.text:
            if re.search(r"@import|https?:|file:", element.text, flags=re.IGNORECASE):
                raise SkillError("external SVG stylesheet content is refused for rendering")
            check_urls(element.text)


def command_render(args: argparse.Namespace) -> int:
    ensure_distinct_paths(input_svg=args.input, report=args.report)
    ensure_new_destinations(args.force, report=args.report)
    started: dict[str, Any] = {"tool_version": TOOL_VERSION, "input": str(args.input), "input_sha256": None}
    targets: list[Path] = []
    published: list[str] = []
    try:
        started["input_sha256"] = sha256(args.input)
        root = parse_svg(args.input)
        assert_safe_svg_for_render(root)
        backend = select_backend(args.backend)
        font = check_font(args.font)
        if args.font:
            normalized = lambda text: re.sub(r"[\s_-]+", "", text).casefold().strip("\"'")
            used = any(normalized(args.font) in {normalized(family) for family in element.get("font-family", "").split(",")}
                       for element in walk(root) if local_name(element.tag) == "text")
            if not used:
                raise SkillError(f"requested font {args.font!r} is not used by any SVG text font-family")
        args.out_dir.mkdir(parents=True, exist_ok=True)
        png = safe_render_target(args.out_dir, args.png)
        pdf = safe_render_target(args.out_dir, args.pdf)
        targets = [target for target in (png, pdf) if target]
        if not targets:
            raise SkillError("at least one of --png or --pdf is required")
        ensure_distinct_paths(input_svg=args.input, report=args.report, png=png, pdf=pdf)
        ensure_new_destinations(args.force, png=png, pdf=pdf)
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".render-", dir=args.out_dir) as temporary_name:
            temporary = Path(temporary_name)
            temporary_png = temporary / png.name if png else None
            temporary_pdf = temporary / pdf.name if pdf else None
            invocations = run_renderer(backend, args.input, temporary_png, temporary_pdf)
            temporary_targets = [target for target in (temporary_png, temporary_pdf) if target]
            for target in temporary_targets:
                record = artifact_record(target, target.suffix.lower().lstrip("."))
                if not record.get("valid"):
                    raise SkillError(f"rendered artifact failed validation: {record.get('error')}")
            for source, destination in zip(temporary_targets, targets):
                os.replace(source, destination)
                published.append(str(destination))
        artifacts = [artifact_record(target, target.suffix.lower().lstrip("."), args.out_dir) for target in targets]
        report = {**started, "status": "complete", "backend": backend,
                  "backend_version": backend_version(backend), "font": font, "invocations": invocations,
                  "artifacts": artifacts, "published_artifacts": published, "errors": []}
        write_json(args.report, report, args.force)
        emit(report)
        return 0
    except Exception as exc:
        report = {**started, "status": "partial", "backend": args.backend, "font_requested": args.font,
                  "errors": [f"{type(exc).__name__}: {exc}"], "editable_source_preserved": args.input.is_file(),
                  "published_artifacts": published,
                  "preexisting_outputs_left_unchanged": [str(target) for target in targets if target.exists() and str(target) not in published],
                  "note": "Rendering used temporary files. No renderer was installed and no alternative backend was silently selected."}
        write_json(args.report, report, args.force)
        emit(report)
        return 2


def command_probe(args: argparse.Namespace) -> int:
    report = {"tool_version": TOOL_VERSION, "python": sys.version.split()[0], **probe_backend(), "fonts": {}}
    for font in args.font:
        try:
            report["fonts"][font] = check_font(font)
        except SkillError as exc:
            report["fonts"][font] = {"status": "unavailable", "error": str(exc)}
    if args.out:
        write_json(args.out, report, args.force)
    emit(report)
    return 0


def find_output_contract(value: Any) -> Any:
    if isinstance(value, dict):
        if "output_contract" in value:
            return value["output_contract"]
        for child in value.values():
            found = find_output_contract(child)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = find_output_contract(child)
            if found is not None:
                return found
    return None


def contract_fields(contract: Any) -> tuple[list[str], str]:
    if isinstance(contract, list):
        fields = [item if isinstance(item, str) else item.get("name", item.get("key")) for item in contract if isinstance(item, (str, dict))]
        if fields and all(isinstance(item, str) and item for item in fields):
            return fields, "field-list"
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"]), "json-schema-properties"
        fields = contract.get("fields")
        if isinstance(fields, dict):
            return list(fields), "field-mapping"
        if isinstance(fields, list):
            names = [item if isinstance(item, str) else item.get("name", item.get("key")) for item in fields if isinstance(item, (str, dict))]
            if names and all(isinstance(item, str) and item for item in names):
                return names, "field-list"
    return [], "unrecognized"


def json_type_matches(value: Any, expected: str) -> bool:
    return {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "boolean": isinstance(value, bool),
        "null": value is None,
    }.get(expected, True)


def validate_schema_subset(value: Any, schema: Any, path: str = "$") -> list[str]:
    if not isinstance(schema, dict):
        return []
    errors: list[str] = []
    expected_type = schema.get("type")
    if expected_type:
        types = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(json_type_matches(value, item) for item in types):
            return [f"{path}: expected type {types}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value is outside enum {schema['enum']}")
    if isinstance(value, str) and "minLength" in schema and len(value) < schema["minLength"]:
        errors.append(f"{path}: string shorter than minLength {schema['minLength']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            errors.append(f"{path}: non-finite number")
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: value below minimum {schema['minimum']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required property {key}")
        properties = schema.get("properties", {})
        for key, child in value.items():
            if key in properties:
                errors.extend(validate_schema_subset(child, properties[key], f"{path}.{key}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: additional property forbidden: {key}")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems {schema['minItems']}")
        if "items" in schema:
            for index, child in enumerate(value):
                errors.extend(validate_schema_subset(child, schema["items"], f"{path}[{index}]"))
    return errors


def normalize_artifact_inputs(raw: list[Any], output_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    records: list[dict[str, Any]] = []
    errors: list[str] = []
    roles: set[str] = set()
    for index, item in enumerate(raw):
        if isinstance(item, str):
            if "=" in item:
                role, relative = item.split("=", 1)
            else:
                role, relative = "artifact", item
        elif isinstance(item, dict):
            role, relative = item.get("role", "artifact"), item.get("path")
        else:
            errors.append(f"artifacts[{index}] must be a path string or object")
            continue
        if not isinstance(role, str) or not role or not isinstance(relative, str) or not relative:
            errors.append(f"artifacts[{index}] requires non-empty role and path")
            continue
        if role in roles:
            errors.append(f"duplicate artifact role: {role}")
        roles.add(role)
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            errors.append(f"artifact path must be relative and remain in output directory: {relative}")
            continue
        candidate = (output_dir / relative_path).resolve()
        try:
            candidate.relative_to(output_dir.resolve())
        except ValueError:
            errors.append(f"artifact escapes output directory: {relative}")
            continue
        records.append(artifact_record(candidate, role, output_dir.resolve()))
    return records, errors


def verify_run_evidence(records: list[dict[str, Any]], output_dir: Path, case_id: str, complete: bool) -> list[str]:
    errors: list[str] = []
    by_role = {record["role"]: record for record in records}
    required_roles = {"editable_source", "png_preview", "pdf_preview", "relationship_spec", "render_report", "svg_inspection"}
    if complete:
        for role in sorted(required_roles - set(by_role)):
            errors.append(f"complete result requires artifact role {role}")
    spec_record = by_role.get("relationship_spec")
    if spec_record and spec_record.get("valid"):
        if spec_record.get("case_id") != case_id:
            errors.append("relationship-spec case_id does not match case.json")
        specification = read_json(output_dir / spec_record["path"])
        spec_errors = validate_spec(specification)
        if spec_errors:
            errors.append(f"delivered relationship specification is invalid: {spec_errors}")
    svg_record = by_role.get("editable_source")
    if svg_record and svg_record.get("case_id") not in (None, case_id):
        errors.append("editable SVG data-case-id does not match case.json")
    if svg_record and svg_record.get("valid"):
        svg_sha = svg_record["sha256"]
        inspection_record = by_role.get("svg_inspection")
        if inspection_record and inspection_record.get("valid"):
            inspection = read_json(output_dir / inspection_record["path"])
            if not isinstance(inspection, dict):
                errors.append("SVG inspection report must be a JSON object")
            else:
                if inspection.get("status") != "valid" or inspection.get("sha256") != svg_sha:
                    errors.append("SVG inspection report is not valid or does not match delivered SVG sha256")
                if inspection.get("expected_spec_checked") is not True:
                    errors.append("SVG inspection did not check an expected relationship specification")
                if spec_record and inspection.get("expected_spec_sha256") != spec_record.get("sha256"):
                    errors.append("SVG inspection specification hash does not match delivered relationship specification")
        render_record = by_role.get("render_report")
        if render_record and render_record.get("valid"):
            render = read_json(output_dir / render_record["path"])
            if not isinstance(render, dict):
                errors.append("render report must be a JSON object")
            else:
                if render.get("status") != "complete" or render.get("input_sha256") != svg_sha:
                    errors.append("render report is incomplete or does not match delivered SVG sha256")
                render_artifacts = render.get("artifacts", [])
                if not isinstance(render_artifacts, list):
                    errors.append("render report artifacts must be an array")
                    render_artifacts = []
                rendered_hashes = {Path(item.get("path", "")).suffix.lower(): item.get("sha256")
                                   for item in render_artifacts if isinstance(item, dict)}
                for role, suffix in (("png_preview", ".png"), ("pdf_preview", ".pdf")):
                    artifact = by_role.get(role)
                    if artifact and artifact.get("valid") and rendered_hashes.get(suffix) != artifact.get("sha256"):
                        errors.append(f"render report hash does not match {role}")
    return errors


def append_uncertainty(result: dict[str, Any], message: str) -> None:
    current = result.get("uncertainty")
    if not isinstance(current, list):
        current = []
        result["uncertainty"] = current
    current.append(message)


def command_result(args: argparse.Namespace) -> int:
    ensure_distinct_paths(case=args.case, draft=args.draft, result_output=args.out)
    ensure_new_destinations(args.force, result_output=args.out)
    case = read_json(args.case)
    if not isinstance(case, dict) or not isinstance(case.get("case_id"), str) or not case["case_id"]:
        raise SkillError("case.json must contain a non-empty top-level case_id")
    draft = read_json(args.draft)
    if not isinstance(draft, dict):
        raise SkillError("draft result must be a JSON object")
    result = dict(draft)
    if "case_id" in result and result["case_id"] != case["case_id"]:
        raise SkillError(f"draft case_id {result['case_id']!r} does not match case {case['case_id']!r}")
    result["case_id"] = case["case_id"]
    result["status"] = args.status
    for key in ("sources", "uncertainty", "change_records"):
        result.setdefault(key, [])
    contract = find_output_contract(case)
    fields, contract_kind = contract_fields(contract)
    generated_fields = {"case_id", "status", "sources", "uncertainty", "change_records", "artifacts", "validation"}
    missing = [field for field in fields if field not in result and field not in generated_fields]
    for field in missing:
        result[field] = None
    required_missing = []
    if contract_kind == "json-schema-properties":
        required_missing = [field for field in contract.get("required", []) if field not in draft and field not in generated_fields]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    try:
        args.out.resolve().relative_to(args.output_dir.resolve())
    except ValueError as exc:
        raise SkillError("result.json must be written inside --output-dir") from exc
    raw_artifacts = args.artifact if args.artifact else result.get("artifacts", [])
    if not isinstance(raw_artifacts, list):
        raise SkillError("artifacts must be an array")
    records, artifact_errors = normalize_artifact_inputs(raw_artifacts, args.output_dir)
    for record in records:
        ensure_distinct_paths(result_output=args.out, artifact=args.output_dir / record["path"])
    result["artifacts"] = records
    invalid_artifacts = [record for record in records if not record.get("valid")]
    evidence_errors = verify_run_evidence(records, args.output_dir, case["case_id"], args.status == "complete")
    if args.status == "complete" and not records:
        evidence_errors.append("complete result cannot contain zero artifacts")
    result["validation"] = {"pending_schema_validation": True}
    schema_errors = validate_schema_subset(result, contract) if contract_kind == "json-schema-properties" else []
    validation = {
        "contract_kind": contract_kind,
        "expected_fields": fields,
        "fields_missing_from_draft": missing,
        "required_fields_missing_from_draft": required_missing,
        "all_recognized_fields_present": all(field in result for field in fields),
        "missing_fields_set_to_null": missing,
        "schema_errors": schema_errors,
        "case_id_matches": True,
        "artifacts_checked": len(records),
        "invalid_artifacts": invalid_artifacts,
        "artifact_path_errors": artifact_errors,
        "run_evidence_errors": evidence_errors,
    }
    result["validation"] = validation
    fatal = bool(contract_kind == "unrecognized" or required_missing or missing and args.status == "complete" or
                 schema_errors or artifact_errors or invalid_artifacts or evidence_errors)
    if fatal:
        result["status"] = "partial"
        append_uncertainty(result, "Delivery validation failed; inspect result.validation before claiming completeness.")
    if contract_kind == "unrecognized":
        append_uncertainty(result, "output_contract structure was not recognized; field completeness requires manual verification")
    write_json(args.out, result, args.force)
    emit({"status": result["status"], "result": str(args.out), "validation": validation})
    return 2 if fatal else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=TOOL_VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a source-bound relationship specification")
    validate.add_argument("--spec", type=Path, required=True)
    validate.add_argument("--report", type=Path)
    validate.add_argument("--force", action="store_true")
    validate.set_defaults(func=command_validate)
    generate = commands.add_parser("generate", help="generate an editable SVG from a validated specification")
    generate.add_argument("--spec", type=Path, required=True)
    generate.add_argument("--out", type=Path, required=True)
    generate.add_argument("--report", type=Path)
    generate.add_argument("--force", action="store_true")
    generate.set_defaults(func=command_generate)
    inspect_parser = commands.add_parser("inspect", help="inspect SVG editability and optional expected semantics")
    inspect_parser.add_argument("--svg", type=Path, required=True)
    inspect_parser.add_argument("--expect-spec", type=Path)
    inspect_parser.add_argument("--report", type=Path)
    inspect_parser.add_argument("--force", action="store_true")
    inspect_parser.set_defaults(func=command_inspect)
    edit = commands.add_parser("edit", help="apply local edits while semantically preserving non-target XML")
    edit.add_argument("--input", type=Path, required=True)
    edit.add_argument("--operations", type=Path, required=True)
    edit.add_argument("--out", type=Path, required=True)
    edit.add_argument("--report", type=Path, required=True)
    edit.add_argument("--force", action="store_true")
    edit.set_defaults(func=command_edit)
    render = commands.add_parser("render", help="render real PNG/PDF and verify signatures and readability")
    render.add_argument("--input", type=Path, required=True)
    render.add_argument("--out-dir", type=Path, required=True)
    render.add_argument("--png", default="diagram.png")
    render.add_argument("--pdf", default="diagram.pdf")
    render.add_argument("--backend", default="auto", help="auto, cairosvg, rsvg-convert, inkscape, or convert")
    render.add_argument("--font", help="required font family; fontconfig substitution is reported as failure")
    render.add_argument("--report", type=Path, required=True)
    render.add_argument("--force", action="store_true")
    render.set_defaults(func=command_render)
    probe = commands.add_parser("probe", help="report available renderers, PDF tools and fonts without installing")
    probe.add_argument("--font", action="append", default=[])
    probe.add_argument("--out", type=Path)
    probe.add_argument("--force", action="store_true")
    probe.set_defaults(func=command_probe)
    result = commands.add_parser("finalize-result", help="preserve output_contract fields and validate artifacts")
    result.add_argument("--case", type=Path, required=True)
    result.add_argument("--draft", type=Path, required=True)
    result.add_argument("--output-dir", type=Path, required=True)
    result.add_argument("--out", type=Path, required=True)
    result.add_argument("--status", choices=("complete", "partial", "failed"), required=True)
    result.add_argument("--artifact", action="append", default=[], help="role=path relative to --output-dir; repeatable")
    result.add_argument("--force", action="store_true")
    result.set_defaults(func=command_result)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except SkillError as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except OSError as exc:
        print(json.dumps({"status": "error", "error": f"filesystem failure: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
