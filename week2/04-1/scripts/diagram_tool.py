#!/usr/bin/env python3
"""Validate source-bound diagram IR and generate deterministic, editable SVG.

Python standard library only. This tool checks mechanical consistency; it does
not certify scientific semantics or replace reading the original sources.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = "source-bound-diagram/v1"
ENTITY_KINDS = {"apparatus", "process", "stage", "input", "output", "data", "decision", "terminator", "annotation"}
CONNECTION_KINDS = {"material", "energy", "information", "sequence", "dependency"}
DIRECTIONS = {"forward", "reverse", "bidirectional", "none", "unknown"}
EVIDENCE = {"explicit", "inferred", "uncertain"}
PORT_DIRECTIONS = {"in", "out", "bidirectional", "unknown"}
DIAGRAM_TYPES = {"apparatus", "workflow", "technical_route", "chart", "mixed"}
FLOW_COLORS = {
    "material": "#0072B2",
    "energy": "#D55E00",
    "information": "#009E73",
    "sequence": "#4B5563",
    "dependency": "#CC79A7",
}
SERIES_COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#7A5195", "#6B7280"]
NODE_FILLS = {
    "apparatus": "#E3F2FD", "process": "#FFFFFF", "stage": "#E8F5E9",
    "input": "#F3F4F6", "output": "#F3F4F6", "data": "#FFF4E5",
    "decision": "#FFF8E1", "terminator": "#ECEFF1", "annotation": "#FFFFFF",
}


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_ir(ir: Any) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    def add(severity: str, code: str, message: str, location: str = "") -> None:
        item = {"code": code, "message": message, "location": location}
        (errors if severity == "error" else warnings).append(item)

    if not isinstance(ir, dict):
        add("error", "ir_not_object", "IR root must be a JSON object.")
        return finish_validation(ir, errors, warnings)

    if ir.get("schema_version") != SCHEMA_VERSION:
        add("error", "schema_version", f"schema_version must be {SCHEMA_VERSION}.", "schema_version")
    if not isinstance(ir.get("case_id"), str) or not ir.get("case_id", "").strip():
        add("error", "case_id", "A non-empty case_id copied from the actual case is required.", "case_id")
    if not isinstance(ir.get("title"), str) or not ir.get("title", "").strip():
        add("error", "title", "A non-empty source-grounded title is required.", "title")
    if ir.get("diagram_type") not in DIAGRAM_TYPES:
        add("error", "diagram_type", f"diagram_type must be one of {sorted(DIAGRAM_TYPES)}.", "diagram_type")

    canvas = ir.get("canvas", {})
    if not isinstance(canvas, dict):
        add("error", "canvas_type", "canvas must be an object.", "canvas")
        canvas = {}
    width, height = canvas.get("width", 1600), canvas.get("height", 1000)
    for name, value, low in (("width", width, 640), ("height", height, 480)):
        if not is_number(value) or not low <= value <= 10000:
            add("error", "canvas_size", f"canvas {name} must be a finite number in [{low}, 10000].", f"canvas.{name}")

    register = ir.get("source_register")
    source_map: dict[str, dict[str, Any]] = {}
    if not isinstance(register, list) or not register:
        add("error", "source_register", "source_register must contain the actual input sources.", "source_register")
        register = []
    for index, src in enumerate(register):
        loc = f"source_register[{index}]"
        if not isinstance(src, dict):
            add("error", "source_type", "Source entry must be an object.", loc)
            continue
        sid = src.get("id")
        if not isinstance(sid, str) or not sid.strip():
            add("error", "source_id", "Source id must be a non-empty string.", loc)
            continue
        if sid in source_map:
            add("error", "duplicate_source_id", f"Duplicate source id: {sid}.", loc)
        if not isinstance(src.get("file"), str) or not src.get("file", "").strip():
            add("error", "source_file", "Source file must identify an actual input file.", loc)
        if not isinstance(src.get("locator"), str) or not src.get("locator", "").strip():
            add("error", "source_locator", "Source locator must identify a page, section, region, or data field.", loc)
        source_map[sid] = src

    def check_refs(value: Any, location: str) -> None:
        if not isinstance(value, list) or not value:
            add("error", "missing_source_refs", "At least one source reference is required.", location)
            return
        for ref in value:
            if ref not in source_map:
                add("error", "unknown_source_ref", f"Unknown source reference: {ref!r}.", location)

    entities = ir.get("entities")
    if not isinstance(entities, list):
        add("error", "entities_type", "entities must be an array (empty is valid for chart-only work).", "entities")
        entities = []
    entity_map: dict[str, dict[str, Any]] = {}
    for index, entity in enumerate(entities):
        loc = f"entities[{index}]"
        if not isinstance(entity, dict):
            add("error", "entity_type", "Entity must be an object.", loc)
            continue
        eid = entity.get("id")
        if not isinstance(eid, str) or not eid.strip():
            add("error", "entity_id", "Entity id must be a non-empty string.", loc)
            continue
        if eid in entity_map:
            add("error", "duplicate_entity_id", f"Duplicate entity id: {eid}.", loc)
        if not isinstance(entity.get("label"), str) or not entity.get("label", "").strip():
            add("error", "entity_label", "Entity label must be non-empty and match the source terminology.", loc)
        if entity.get("kind") not in ENTITY_KINDS:
            add("error", "entity_kind", f"Unknown entity kind: {entity.get('kind')!r}.", loc)
        check_refs(entity.get("source_refs"), loc + ".source_refs")
        if "rank" in entity and (not isinstance(entity["rank"], int) or isinstance(entity["rank"], bool) or entity["rank"] < 0):
            add("error", "entity_rank", "Entity rank must be a non-negative integer.", loc + ".rank")
        position = entity.get("position")
        if position is not None:
            if not isinstance(position, dict) or not is_number(position.get("x")) or not is_number(position.get("y")):
                add("error", "entity_position", "Explicit position requires finite numeric x and y.", loc + ".position")
            elif position["x"] < 0 or position["y"] < 0:
                add("error", "negative_entity_position", "Explicit positions must be non-negative to prevent canvas clipping; adjust layout instead.", loc + ".position")
        entity_map[eid] = entity

    ports = ir.get("ports", [])
    if not isinstance(ports, list):
        add("error", "ports_type", "ports must be an array.", "ports")
        ports = []
    port_map: dict[str, dict[str, Any]] = {}
    for index, port in enumerate(ports):
        loc = f"ports[{index}]"
        if not isinstance(port, dict):
            add("error", "port_type", "Port must be an object.", loc)
            continue
        pid = port.get("id")
        if not isinstance(pid, str) or not pid.strip():
            add("error", "port_id", "Port id must be a non-empty string.", loc)
            continue
        if pid in port_map:
            add("error", "duplicate_port_id", f"Duplicate port id: {pid}.", loc)
        if port.get("entity_id") not in entity_map:
            add("error", "port_entity", f"Port {pid} references an unknown entity.", loc)
        if port.get("direction") not in PORT_DIRECTIONS:
            add("error", "port_direction", f"Unknown port direction: {port.get('direction')!r}.", loc)
        if "source_refs" in port:
            check_refs(port["source_refs"], loc + ".source_refs")
        port_map[pid] = port

    connections = ir.get("connections")
    if not isinstance(connections, list):
        add("error", "connections_type", "connections must be an array.", "connections")
        connections = []
    connection_ids: set[str] = set()
    connected_entities: set[str] = set()
    for index, conn in enumerate(connections):
        loc = f"connections[{index}]"
        if not isinstance(conn, dict):
            add("error", "connection_type", "Connection must be an object.", loc)
            continue
        cid = conn.get("id")
        if not isinstance(cid, str) or not cid.strip():
            add("error", "connection_id", "Connection id must be a non-empty string.", loc)
        elif cid in connection_ids:
            add("error", "duplicate_connection_id", f"Duplicate connection id: {cid}.", loc)
        else:
            connection_ids.add(cid)
        source, target = conn.get("from"), conn.get("to")
        if source not in entity_map or target not in entity_map:
            add("error", "connection_endpoint", f"Connection {cid!r} has an unknown from/to entity.", loc)
        else:
            connected_entities.update((source, target))
        if conn.get("kind") not in CONNECTION_KINDS:
            add("error", "connection_kind", f"Unknown connection kind: {conn.get('kind')!r}.", loc)
        if conn.get("direction") not in DIRECTIONS:
            add("error", "connection_direction", f"Unknown direction: {conn.get('direction')!r}.", loc)
        if conn.get("evidence_status") not in EVIDENCE:
            add("error", "evidence_status", f"Unknown evidence status: {conn.get('evidence_status')!r}.", loc)
        elif conn.get("evidence_status") != "explicit":
            add("warning", "non_explicit_relation", "Inferred/uncertain relations require native scientific review and disclosure.", loc)
        check_refs(conn.get("source_refs"), loc + ".source_refs")
        for endpoint_name, entity_id, allowed in (("from_port", source, {"out", "bidirectional", "unknown"}), ("to_port", target, {"in", "bidirectional", "unknown"})):
            pid = conn.get(endpoint_name)
            if pid is None:
                continue
            port = port_map.get(pid)
            if port is None:
                add("error", "unknown_port", f"Unknown {endpoint_name}: {pid!r}.", loc)
            elif port.get("entity_id") != entity_id:
                add("error", "port_owner", f"{endpoint_name} does not belong to the connection endpoint.", loc)
            elif port.get("direction") not in allowed:
                add("error", "port_direction_mismatch", f"{endpoint_name} direction {port.get('direction')!r} is incompatible.", loc)

    if len(entities) > 1 and connections:
        for eid in entity_map:
            if eid not in connected_entities and entity_map[eid].get("kind") not in {"annotation", "input", "output"}:
                add("warning", "isolated_entity", f"Entity {eid!r} has no connection; confirm this is intended.", f"entities[{eid}]")

    steps = ir.get("steps", [])
    if not isinstance(steps, list):
        add("error", "steps_type", "steps must be an array.", "steps")
        steps = []
    step_ids: set[str] = set()
    order_seen: dict[tuple[str, int], str] = {}
    for index, step in enumerate(steps):
        loc = f"steps[{index}]"
        if not isinstance(step, dict):
            add("error", "step_type", "Step must be an object.", loc)
            continue
        sid = step.get("id")
        if not isinstance(sid, str) or not sid.strip():
            add("error", "step_id", "Step id must be a non-empty string.", loc)
        elif sid in step_ids:
            add("error", "duplicate_step_id", f"Duplicate step id: {sid}.", loc)
        else:
            step_ids.add(sid)
        order = step.get("order")
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            add("error", "step_order", "Step order must be a positive integer.", loc)
        else:
            key = (str(step.get("branch", "main")), order)
            if key in order_seen:
                add("error", "duplicate_step_order", f"Duplicate order {order} in branch {key[0]!r}; use distinct orders or explicit branches.", loc)
            order_seen[key] = str(sid)
        if step.get("entity_id") not in entity_map:
            add("error", "step_entity", f"Step {sid!r} references an unknown entity.", loc)
        check_refs(step.get("source_refs"), loc + ".source_refs")

    series = ir.get("data_series", [])
    if not isinstance(series, list):
        add("error", "series_type", "data_series must be an array.", "data_series")
        series = []
    series_ids: set[str] = set()
    x_labels, y_labels, chart_types = set(), set(), set()
    for index, item in enumerate(series):
        loc = f"data_series[{index}]"
        if not isinstance(item, dict):
            add("error", "series_item_type", "Data series must be an object.", loc)
            continue
        sid = item.get("id")
        if not isinstance(sid, str) or not sid.strip():
            add("error", "series_id", "Series id must be a non-empty string.", loc)
        elif sid in series_ids:
            add("error", "duplicate_series_id", f"Duplicate series id: {sid}.", loc)
        else:
            series_ids.add(sid)
        if not isinstance(item.get("label"), str) or not item.get("label", "").strip():
            add("error", "series_label", "Series label must be non-empty.", loc)
        xs, ys = item.get("x"), item.get("y")
        if not isinstance(xs, list) or not isinstance(ys, list) or len(xs) != len(ys) or len(xs) < 1:
            add("error", "series_length", "x and y must be equally sized, non-empty numeric arrays.", loc)
        elif not all(is_number(v) for v in xs + ys):
            add("error", "series_numeric", "All x/y values must be finite JSON numbers, not strings or null.", loc)
        check_refs(item.get("source_refs"), loc + ".source_refs")
        x_labels.add(str(item.get("x_label", "")))
        y_labels.add(str(item.get("y_label", "")))
        chart_type = item.get("chart_type", "line")
        if chart_type not in {"line", "scatter", "bar"}:
            add("error", "chart_type", f"Unsupported chart type: {chart_type!r}.", loc)
        chart_types.add(chart_type)
    if len(x_labels) > 1 or len(y_labels) > 1:
        add("error", "axis_semantics", "A single chart requires consistent x_label and y_label across series; create separate panels otherwise.", "data_series")
    if "bar" in chart_types and len(chart_types) > 1:
        add("error", "mixed_bar_chart", "The deterministic renderer does not mix bar and line/scatter series in one panel.", "data_series")
    if not entities and not series:
        add("error", "empty_diagram", "The IR contains neither entities nor data series.")
    if ir.get("diagram_type") == "chart" and entities:
        add("warning", "chart_with_entities", "chart type contains entities; use mixed only if both are intentional.")

    uncertainties = ir.get("uncertainties", [])
    if not isinstance(uncertainties, list):
        add("error", "uncertainties_type", "uncertainties must be an array.", "uncertainties")
    for conn in connections:
        if isinstance(conn, dict) and conn.get("evidence_status") in {"inferred", "uncertain"} and not uncertainties:
            add("warning", "uncertainty_not_listed", "Non-explicit connections exist but uncertainties is empty.", "uncertainties")
            break
    return finish_validation(ir, errors, warnings)


def finish_validation(ir: Any, errors: list[dict[str, str]], warnings: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "tool": "diagram_tool",
        "tool_version": TOOL_VERSION,
        "case_id": ir.get("case_id") if isinstance(ir, dict) else None,
        "status": "failed" if errors else "passed",
        "mechanical_consistency": "failed" if errors else "passed",
        "scientific_semantics": "not_determined_by_script",
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def build_source_map(ir: dict[str, Any]) -> dict[str, Any]:
    register = {src["id"]: src for src in ir.get("source_register", []) if isinstance(src, dict) and "id" in src}
    rows: list[dict[str, Any]] = []
    for collection, element_type in (("entities", "entity"), ("ports", "port"), ("connections", "connection"), ("steps", "step"), ("data_series", "data_series")):
        for item in ir.get(collection, []) or []:
            if not isinstance(item, dict) or "id" not in item:
                continue
            refs = item.get("source_refs", [])
            rows.append({
                "element_type": element_type,
                "element_id": item["id"],
                "source_refs": refs,
                "sources": [register[ref] for ref in refs if ref in register],
            })
    return {"case_id": ir.get("case_id"), "source_register": list(register.values()), "elements": rows}


def xml_id(raw: str, used: set[str]) -> str:
    base = "n-" + re.sub(r"[^A-Za-z0-9_.-]", "-", raw)
    if base in used:
        base += "-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    used.add(base)
    return base


def text_units(char: str) -> int:
    return 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1


def wrap_text(text: str, max_units: int = 25, max_lines: int = 4) -> tuple[list[str], bool]:
    lines, current, units, truncated = [], "", 0, False
    for char in str(text).replace("\n", " ").strip():
        width = text_units(char)
        if units + width > max_units and current:
            lines.append(current.strip())
            current, units = "", 0
            if len(lines) == max_lines:
                truncated = True
                break
        current += char
        units += width
    if not truncated and current.strip():
        lines.append(current.strip())
    if len(lines) > max_lines:
        lines, truncated = lines[:max_lines], True
    consumed = "".join(lines).replace(" ", "")
    original = str(text).replace("\n", "").replace(" ", "")
    if len(consumed) < len(original):
        truncated = True
    if truncated and lines:
        lines[-1] = lines[-1][:-1] + "…" if len(lines[-1]) > 1 else "…"
    return lines or [""], truncated


def text_svg(x: float, y: float, lines: list[str], size: int = 18, anchor: str = "middle", color: str = "#172B4D", weight: str = "400", line_height: float = 1.25, extra: str = "") -> str:
    tspans = []
    for index, line in enumerate(lines):
        dy = "0" if index == 0 else f"{size * line_height:.2f}"
        tspans.append(f'<tspan x="{x:.2f}" dy="{dy}">{escape(line)}</tspan>')
    return f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" fill="{color}" {extra}>' + "".join(tspans) + "</text>"


def compute_layout(ir: dict[str, Any]) -> tuple[dict[str, dict[str, float]], float, float, dict[str, Any], list[dict[str, str]]]:
    canvas = ir.get("canvas", {})
    base_w, base_h = float(canvas.get("width", 1600)), float(canvas.get("height", 1000))
    series = ir.get("data_series", []) or []
    entities = ir.get("entities", []) or []
    warnings: list[dict[str, str]] = []
    if not entities:
        return {}, base_w, max(base_h, 720), {"mode": "chart_only", "expanded": False}, warnings

    margin, top = 90.0, 150.0
    chart_extra = 500.0 if series else 0.0
    graph_bottom_reserve = 150.0 + chart_extra
    explicit = all(isinstance(e.get("position"), dict) for e in entities)
    ranks: dict[str, int] = {}
    if explicit:
        max_x = max(float(e["position"]["x"]) + 220 for e in entities)
        max_y = max(float(e["position"]["y"]) + 110 for e in entities)
        width, height = max(base_w, max_x + margin), max(base_h, max_y + graph_bottom_reserve)
        boxes = {e["id"]: {"x": float(e["position"]["x"]), "y": float(e["position"]["y"]), "w": 200.0, "h": 100.0} for e in entities}
        expanded = width > base_w or height > base_h
        return boxes, width, height, {"mode": "explicit", "expanded": expanded}, warnings

    for index, entity in enumerate(entities):
        ranks[entity["id"]] = int(entity.get("rank", 0))
    if not ir.get("connections") and ir.get("steps"):
        for step in ir["steps"]:
            if "rank" not in next(e for e in entities if e["id"] == step["entity_id"]):
                ranks[step["entity_id"]] = max(0, int(step["order"]) - 1)

    adjacency: dict[str, list[str]] = defaultdict(list)
    accepted: list[tuple[str, str]] = []

    def reachable(start: str, goal: str) -> bool:
        stack, seen = [start], set()
        while stack:
            node = stack.pop()
            if node == goal:
                return True
            if node in seen:
                continue
            seen.add(node)
            stack.extend(adjacency.get(node, []))
        return False

    for conn in ir.get("connections", []) or []:
        source, target = conn["from"], conn["to"]
        if conn.get("direction") == "reverse":
            source, target = target, source
        if conn.get("direction") not in {"forward", "reverse"} or source == target:
            continue
        if reachable(target, source):
            continue  # retain the visible cycle edge but exclude it from rank assignment
        adjacency[source].append(target)
        accepted.append((source, target))
    for _ in range(max(1, len(entities))):
        changed = False
        for source, target in accepted:
            if "rank" not in next(e for e in entities if e["id"] == target) and ranks[target] < ranks[source] + 1:
                ranks[target] = ranks[source] + 1
                changed = True
        if not changed:
            break

    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for entity in entities:
        groups[ranks[entity["id"]]].append(entity)
    ordered_groups = [(rank, groups[rank]) for rank in sorted(groups)]
    count_ranks, max_group = len(ordered_groups), max(len(group) for _, group in ordered_groups)
    needed_w = margin * 2 + count_ranks * 200 + max(0, count_ranks - 1) * 70
    graph_needed_h = max_group * 125 + 80
    width = max(base_w, needed_w)
    height = max(base_h, top + graph_needed_h + graph_bottom_reserve)
    graph_h = height - top - graph_bottom_reserve
    node_w = min(220.0, (width - 2 * margin - max(0, count_ranks - 1) * 55) / count_ranks)
    node_w = max(130.0, node_w)
    node_h = 100.0
    boxes: dict[str, dict[str, float]] = {}
    for rank_index, (_, group) in enumerate(ordered_groups):
        x = margin + rank_index * ((width - 2 * margin - node_w) / max(1, count_ranks - 1))
        group_space = graph_h - node_h
        for item_index, entity in enumerate(group):
            y = top + (item_index + 0.5) * group_space / len(group)
            boxes[entity["id"]] = {"x": x, "y": y, "w": node_w, "h": node_h}
    expanded = width > base_w or height > base_h
    if expanded:
        warnings.append({"code": "canvas_expanded", "message": f"Canvas expanded to {width:.0f} x {height:.0f} to reduce overlap.", "location": "canvas"})
    return boxes, width, height, {"mode": "layered", "expanded": expanded, "rank_count": count_ranks, "max_nodes_per_rank": max_group}, warnings


def fmt(value: float) -> str:
    if abs(value) >= 1000 or (value != 0 and abs(value) < 0.001):
        return f"{value:.3e}"
    return f"{value:.6g}"


def nice_ticks(low: float, high: float, target: int = 5) -> list[float]:
    """Readable 1/2/2.5/5×10^n ticks inside the existing data domain."""
    if not (math.isfinite(low) and math.isfinite(high) and high > low):
        return [low]
    raw = (high - low) / max(2, target)
    magnitude = 10 ** math.floor(math.log10(raw))
    normalized = raw / magnitude
    if normalized <= 1.5:
        nice = 1.0
    elif normalized <= 2.25:
        nice = 2.0
    elif normalized <= 3.75:
        nice = 2.5
    elif normalized <= 5.5:
        nice = 5.0
    else:
        nice = 10.0
    step = nice * magnitude
    epsilon = step * 1e-9
    first = math.ceil((low - epsilon) / step)
    last = math.floor((high + epsilon) / step)
    ticks = [(first + index) * step for index in range(max(0, last - first + 1))]
    return ticks if len(ticks) >= 2 else [low + (high - low) * index / 4 for index in range(5)]


def render_chart(ir: dict[str, Any], width: float, y0: float, height: float) -> tuple[str, list[dict[str, str]]]:
    series = ir.get("data_series", []) or []
    if not series:
        return "", []
    warnings: list[dict[str, str]] = []
    x, y = 100.0, y0
    w, h = width - 200.0, height
    left, right, top, bottom = x + 100, x + w - 40, y + 60, y + h - 85
    if right <= left + 50 or bottom <= top + 50:
        return "", [{"code": "chart_area_too_small", "message": "Chart panel is too small; increase canvas height.", "location": "data_series"}]
    xs_all = [float(v) for item in series for v in item["x"]]
    ys_all = [float(v) for item in series for v in item["y"]]
    xmin, xmax, ymin, ymax = min(xs_all), max(xs_all), min(ys_all), max(ys_all)
    if any(item.get("chart_type", "line") == "bar" for item in series):
        ymin, ymax = min(0.0, ymin), max(0.0, ymax)
    if xmin == xmax:
        xmin, xmax = xmin - 0.5, xmax + 0.5
    if ymin == ymax:
        ymin, ymax = ymin - 0.5, ymax + 0.5
    xpad, ypad = (xmax - xmin) * 0.03, (ymax - ymin) * 0.08
    xmin, xmax, ymin, ymax = xmin - xpad, xmax + xpad, ymin - ypad, ymax + ypad

    def sx(v: float) -> float:
        return left + (v - xmin) / (xmax - xmin) * (right - left)

    def sy(v: float) -> float:
        return bottom - (v - ymin) / (ymax - ymin) * (bottom - top)

    out = ['<g id="layer-chart" data-layer="chart">', f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="#FFFFFF" stroke="#CBD5E1"/>']
    x_ticks, y_ticks = nice_ticks(xmin, xmax), nice_ticks(ymin, ymax)
    for tx in x_ticks:
        px = sx(tx)
        out.append(f'<line x1="{px:.2f}" y1="{top:.2f}" x2="{px:.2f}" y2="{bottom:.2f}" stroke="#E5E7EB"/>')
        out.append(text_svg(px, bottom + 25, [fmt(tx)], size=14, color="#4B5563"))
    for ty in y_ticks:
        py = sy(ty)
        out.append(f'<line x1="{left:.2f}" y1="{py:.2f}" x2="{right:.2f}" y2="{py:.2f}" stroke="#E5E7EB"/>')
        out.append(text_svg(left - 12, py + 5, [fmt(ty)], size=14, anchor="end", color="#4B5563"))
    out.append(f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="#374151" stroke-width="1.5"/>')
    out.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="#374151" stroke-width="1.5"/>')
    x_label, y_label = series[0].get("x_label", ""), series[0].get("y_label", "")
    out.append(text_svg((left + right) / 2, bottom + 58, [x_label], size=17))
    out.append(f'<text x="{x + 25}" y="{(top + bottom) / 2}" transform="rotate(-90 {x + 25} {(top + bottom) / 2})" text-anchor="middle" font-size="17" fill="#172B4D">{escape(y_label)}</text>')

    unique_x = sorted(set(xs_all))
    min_gap = min((b - a for a, b in zip(unique_x, unique_x[1:])), default=(xmax - xmin) / 10)
    group_width = max(2.0, abs(sx(xmin + min_gap) - sx(xmin)) * 0.7)
    for sidx, item in enumerate(series):
        color = SERIES_COLORS[sidx % len(SERIES_COLORS)]
        points = [(sx(float(a)), sy(float(b))) for a, b in zip(item["x"], item["y"])]
        chart_type = item.get("chart_type", "line")
        sid_attr = quoteattr(str(item["id"]))
        out.append(f'<g id="series-{escape(str(item["id"]))}" data-series-id={sid_attr} data-source-refs={quoteattr(",".join(item.get("source_refs", [])))}>')
        if chart_type == "bar":
            bar_width = max(1.0, group_width / len(series) * 0.85)
            for px, py in points:
                offset = (sidx - (len(series) - 1) / 2) * group_width / len(series)
                base = sy(max(0.0, ymin))
                rect_y, rect_h = min(py, base), max(1.0, abs(base - py))
                out.append(f'<rect x="{px + offset - bar_width / 2:.2f}" y="{rect_y:.2f}" width="{bar_width:.2f}" height="{rect_h:.2f}" fill="{color}" fill-opacity="0.75"><title>{escape(item["label"])}</title></rect>')
        else:
            if chart_type == "line" and len(points) > 1:
                path = "M " + " L ".join(f"{px:.2f} {py:.2f}" for px, py in points)
                out.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5"/>')
            for pidx, (px, py) in enumerate(points):
                original_x, original_y = item["x"][pidx], item["y"][pidx]
                out.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="4" fill="{color}"><title>{escape(item["label"])}: ({fmt(float(original_x))}, {fmt(float(original_y))})</title></circle>')
        out.append('</g>')
        legend_x = left + sidx * min(260, (right - left) / max(1, len(series)))
        out.append(f'<line x1="{legend_x}" y1="{y + 25}" x2="{legend_x + 30}" y2="{y + 25}" stroke="{color}" stroke-width="3"/>')
        source_suffix = " [" + ", ".join(item.get("source_refs", [])) + "]"
        label_lines, truncated = wrap_text(item["label"] + source_suffix, max_units=28, max_lines=1)
        if truncated:
            warnings.append({"code": "legend_label_truncated", "message": f"Series legend {item['id']} was truncated; full label remains in IR and source map.", "location": item["id"]})
        out.append(text_svg(legend_x + 38, y + 31, label_lines, size=14, anchor="start"))
    out.append('</g>')
    return "".join(out), warnings


def render_svg(ir: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    boxes, width, height, layout, layout_warnings = compute_layout(ir)
    canvas = ir.get("canvas", {})
    background = canvas.get("background", "#FFFFFF")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(background)):
        background = "#FFFFFF"
    used_ids: set[str] = set()
    entity_ids = {eid: xml_id(eid, used_ids) for eid in boxes}
    entities = ir.get("entities", []) or []
    steps_by_entity: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for step in ir.get("steps", []) or []:
        steps_by_entity[step["entity_id"]].append(step)
    ports_by_entity: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for port in ir.get("ports", []) or []:
        ports_by_entity[port["entity_id"]].append(port)

    defs = ['<defs>']
    for kind, color in FLOW_COLORS.items():
        defs.append(f'<marker id="arrow-{kind}" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto-start-reverse" markerUnits="strokeWidth"><path d="M0,0 L10,4 L0,8 Z" fill="{color}"/></marker>')
    defs.append('<filter id="soft-shadow" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="2" stdDeviation="2" flood-color="#0F172A" flood-opacity="0.12"/></filter></defs>')
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-labelledby="svg-title svg-desc">',
        f'<title id="svg-title">{escape(ir["title"])}</title>',
        f'<desc id="svg-desc">Editable source-bound {escape(ir["diagram_type"])} diagram. Case {escape(ir["case_id"])}. Scientific semantics require review against the registered sources.</desc>',
        f'<metadata>generator=diagram_tool {TOOL_VERSION}; schema={SCHEMA_VERSION}; case_id={escape(ir["case_id"])}</metadata>',
        "".join(defs),
        f'<rect id="canvas-background" x="0" y="0" width="{width}" height="{height}" fill="{background}"/>',
        '<g id="layer-title" data-layer="title">',
        text_svg(width / 2, 55, wrap_text(ir["title"], max_units=90, max_lines=1)[0], size=30, weight="600"),
        f'<text x="{width - 40}" y="88" text-anchor="end" font-size="13" fill="#64748B">Case: {escape(ir["case_id"])}</text>',
        '</g>',
    ]

    connections_out = ['<g id="layer-connections" data-layer="connections" fill="none">']
    render_warnings = list(layout_warnings)
    for conn in ir.get("connections", []) or []:
        source, target = conn["from"], conn["to"]
        if source not in boxes or target not in boxes:
            continue
        direction = conn.get("direction", "forward")
        start_id, end_id = (target, source) if direction == "reverse" else (source, target)
        start_port = conn.get("to_port") if direction == "reverse" else conn.get("from_port")
        end_port = conn.get("from_port") if direction == "reverse" else conn.get("to_port")
        a, b = boxes[start_id], boxes[end_id]
        acx, acy = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
        bcx, bcy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        kind = conn.get("kind", "sequence")
        color = FLOW_COLORS.get(kind, FLOW_COLORS["sequence"])
        dash = ' stroke-dasharray="8 5"' if conn.get("evidence_status") != "explicit" or direction == "unknown" else ""
        if kind == "information" and not dash:
            dash = ' stroke-dasharray="3 4"'
        marker_end = "" if direction in {"none", "unknown"} else f' marker-end="url(#arrow-{kind})"'
        marker_start = f' marker-start="url(#arrow-{kind})"' if direction == "bidirectional" else ""

        def port_offset(entity_id: str, port_id: str | None) -> float:
            ports = ports_by_entity.get(entity_id, [])
            if not port_id or port_id not in {p["id"] for p in ports}:
                return 0.0
            index = next(i for i, p in enumerate(ports) if p["id"] == port_id)
            return (index - (len(ports) - 1) / 2) * 16

        if start_id == end_id:
            x, y, w = a["x"], a["y"], a["w"]
            path = f'M {acx:.2f} {a["y"]:.2f} C {acx:.2f} {y - 80:.2f}, {x + w + 90:.2f} {y - 60:.2f}, {x + w + 60:.2f} {acy:.2f} L {a["x"] + a["w"]:.2f} {acy:.2f}'
            label_x, label_y = x + w + 65, y - 45
        elif abs(bcx - acx) >= abs(bcy - acy):
            if bcx >= acx:
                sx, ex = a["x"] + a["w"], b["x"]
            else:
                sx, ex = a["x"], b["x"] + b["w"]
            sy = acy + port_offset(start_id, start_port)
            ey = bcy + port_offset(end_id, end_port)
            mid = (sx + ex) / 2
            path = f'M {sx:.2f} {sy:.2f} L {mid:.2f} {sy:.2f} L {mid:.2f} {ey:.2f} L {ex:.2f} {ey:.2f}'
            label_x, label_y = mid, (sy + ey) / 2 - 10
        else:
            if bcy >= acy:
                sx, ex, sy, ey = acx, bcx, a["y"] + a["h"], b["y"]
            else:
                sx, ex, sy, ey = acx, bcx, a["y"], b["y"] + b["h"]
            mid = (sy + ey) / 2
            path = f'M {sx:.2f} {sy:.2f} L {sx:.2f} {mid:.2f} L {ex:.2f} {mid:.2f} L {ex:.2f} {ey:.2f}'
            label_x, label_y = (sx + ex) / 2 + 8, mid - 8
        cid = escape(str(conn["id"]))
        out_attrs = f'data-connection-id={quoteattr(str(conn["id"]))} data-source-refs={quoteattr(",".join(conn.get("source_refs", [])))} data-evidence={quoteattr(str(conn.get("evidence_status")))}'
        connections_out.append(f'<g id="conn-{cid}" {out_attrs}>')
        connections_out.append(f'<path d="{path}" stroke="{color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"{dash}{marker_end}{marker_start}/>')
        label = conn.get("label", "")
        if direction == "unknown":
            label = (label + " " if label else "") + "[direction unknown]"
        if conn.get("evidence_status") != "explicit":
            label = (label + " " if label else "") + f'[{conn["evidence_status"]}]'
        if label:
            lines, truncated = wrap_text(label, max_units=32, max_lines=2)
            if truncated:
                render_warnings.append({"code": "connection_label_truncated", "message": f"Connection label {conn['id']} was truncated; full text remains in IR.", "location": conn["id"]})
            connections_out.append(f'<rect x="{label_x - 6}" y="{label_y - 18}" width="4" height="4" fill="none"/>')
            connections_out.append(text_svg(label_x, label_y, lines, size=14, color=color, extra='paint-order="stroke" stroke="#FFFFFF" stroke-width="4" stroke-linejoin="round"'))
        connections_out.append(f'<title>{escape(str(conn.get("label", conn["id"])))}; sources: {escape(", ".join(conn.get("source_refs", [])))}</title></g>')
    connections_out.append('</g>')
    out.extend(connections_out)

    nodes_out = ['<g id="layer-entities" data-layer="entities" font-family="Arial, Noto Sans CJK SC, Microsoft YaHei, sans-serif">']
    for entity in entities:
        eid = entity["id"]
        if eid not in boxes:
            continue
        box = boxes[eid]
        x, y, w, h = box["x"], box["y"], box["w"], box["h"]
        kind = entity.get("kind", "process")
        fill = NODE_FILLS.get(kind, "#FFFFFF")
        stroke = "#64748B" if kind != "stage" else "#2E7D32"
        rx = 16 if kind in {"apparatus", "terminator"} else 7
        if kind == "decision":
            shape = f'<path d="M {x + w/2} {y} L {x+w} {y+h/2} L {x+w/2} {y+h} L {x} {y+h/2} Z" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>'
        else:
            shape = f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.8" filter="url(#soft-shadow)"/>'
        nodes_out.append(f'<g id="{entity_ids[eid]}" data-element-id={quoteattr(eid)} data-kind={quoteattr(kind)} data-source-refs={quoteattr(",".join(entity.get("source_refs", [])))}>')
        nodes_out.append(shape)
        step_badges = steps_by_entity.get(eid, [])
        if step_badges:
            badge = ",".join(str(s["order"]) if s.get("branch", "main") == "main" else f'{s.get("branch")}:{s["order"]}' for s in step_badges)
            nodes_out.append(f'<circle cx="{x + 18}" cy="{y + 18}" r="15" fill="#172B4D"/>')
            nodes_out.append(text_svg(x + 18, y + 24, [badge], size=12, color="#FFFFFF", weight="600"))
        lines, truncated = wrap_text(entity["label"], max_units=max(14, int(w / 8)), max_lines=3)
        if truncated:
            render_warnings.append({"code": "entity_label_truncated", "message": f"Entity label {eid} was truncated; full text remains in IR and SVG title.", "location": eid})
        start_y = y + 33 if len(lines) > 1 else y + 43
        nodes_out.append(text_svg(x + w / 2, start_y, lines, size=17, weight="500"))
        refs = ", ".join(entity.get("source_refs", []))
        ref_lines, refs_truncated = wrap_text(refs, max_units=38, max_lines=1)
        if refs_truncated:
            render_warnings.append({"code": "source_caption_truncated", "message": f"Source caption for {eid} was truncated; all references remain in the SVG group attribute and source_map.json.", "location": eid})
        nodes_out.append(text_svg(x + w / 2, y + h - 12, ref_lines, size=11, color="#64748B"))
        nodes_out.append(f'<title>{escape(entity["label"])}; kind={escape(kind)}; sources={escape(", ".join(entity.get("source_refs", [])))}</title>')
        nodes_out.append('</g>')
    nodes_out.append('</g>')
    out.extend(nodes_out)

    annotations = ir.get("annotations", []) or []
    out.append('<g id="layer-annotations" data-layer="annotations">')
    for index, annotation in enumerate(annotations):
        if not isinstance(annotation, dict):
            continue
        ax = float(annotation.get("x", 40)) if is_number(annotation.get("x", 40)) else 40
        ay = float(annotation.get("y", height - 100)) if is_number(annotation.get("y", height - 100)) else height - 100
        text = str(annotation.get("text", ""))
        if text:
            out.append(f'<g id="annotation-{index}" data-source-refs={quoteattr(",".join(annotation.get("source_refs", [])))}>{text_svg(ax, ay, wrap_text(text, 70, 3)[0], size=14, anchor="start", color="#475569")}</g>')
    out.append('</g>')

    if ir.get("data_series"):
        chart_y = (max((b["y"] + b["h"] for b in boxes.values()), default=120) + 70) if boxes else 130
        chart_height = max(420, height - chart_y - 110)
        chart_svg, chart_warnings = render_chart(ir, width, chart_y, chart_height)
        out.append(chart_svg)
        render_warnings.extend(chart_warnings)

    present_kinds = list(dict.fromkeys(c.get("kind", "sequence") for c in ir.get("connections", []) or []))
    if present_kinds:
        out.append('<g id="layer-legend" data-layer="legend">')
        legend_y = height - 42
        total_width = len(present_kinds) * 220
        legend_x = max(40, (width - total_width) / 2)
        for index, kind in enumerate(present_kinds):
            lx = legend_x + index * 220
            color = FLOW_COLORS[kind]
            dash = ' stroke-dasharray="3 4"' if kind == "information" else ""
            out.append(f'<line x1="{lx}" y1="{legend_y}" x2="{lx + 45}" y2="{legend_y}" stroke="{color}" stroke-width="2.5"{dash} marker-end="url(#arrow-{kind})"/>')
            out.append(text_svg(lx + 58, legend_y + 5, [kind.replace("_", " ").title()], size=14, anchor="start", color="#374151"))
        out.append('</g>')
    out.append('</svg>')
    report = {
        "tool": "diagram_tool", "tool_version": TOOL_VERSION,
        "canvas": {"width": int(width), "height": int(height), "viewBox": f"0 0 {int(width)} {int(height)}"},
        "layout": layout, "editable": True, "layers": ["title", "connections", "entities", "annotations"] + (["chart"] if ir.get("data_series") else []) + (["legend"] if present_kinds else []),
        "text_remains_text": True, "rasterized": False, "warnings": render_warnings,
        "font_embedding": "not_applicable_to_plain_svg; availability must be checked in target renderer",
        "scientific_semantics": "requires_review_against_registered_sources",
    }
    return "\n".join(out) + "\n", report


def contract_fields(case: dict[str, Any]) -> list[str]:
    contract = case.get("output_contract", {})
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("key", item.get("id")))
                if isinstance(name, str):
                    fields.append(name)
        return list(dict.fromkeys(fields))
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"].keys())
    if isinstance(contract.get("fields"), list):
        return contract_fields({"output_contract": contract["fields"]})
    metadata = {"$schema", "$id", "title", "description", "type", "required", "additionalProperties", "definitions", "$defs"}
    return [key for key in contract if key not in metadata]


def empty_for_contract(contract: Any, field: str) -> Any:
    spec = None
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            spec = contract["properties"].get(field)
        elif field in contract:
            spec = contract[field]
        elif isinstance(contract.get("fields"), list):
            spec = next((x for x in contract["fields"] if isinstance(x, dict) and x.get("name", x.get("key", x.get("id"))) == field), None)
    elif isinstance(contract, list):
        spec = next((x for x in contract if isinstance(x, dict) and x.get("name", x.get("key", x.get("id"))) == field), None)
    kind = spec.get("type") if isinstance(spec, dict) else None
    if kind == "array" or (isinstance(spec, dict) and spec.get("type") == "list"):
        return []
    if kind == "object":
        return {}
    if kind == "boolean":
        return False
    if kind in {"number", "integer"}:
        return None
    return None


def apply_output_contract(case: dict[str, Any], result: dict[str, Any]) -> list[str]:
    fields = contract_fields(case)
    contract = case.get("output_contract", {})
    missing = []
    for field in fields:
        if field not in result:
            result[field] = empty_for_contract(contract, field)
            missing.append(field)
    result["contract_coverage"] = {"required_fields_observed": fields, "initially_missing_fields": missing, "note": "Presence is checked mechanically; the Agent must populate each field with truthful case-specific content before completion."}
    return missing


def run_case(case_path: Path, ir_path: Path, output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        case, ir = load_json(case_path), load_json(ir_path)
    except (OSError, json.JSONDecodeError) as exc:
        result = {"case_id": None, "status": "failed", "errors": [{"code": "input_read_failed", "message": str(exc)}], "sources": [], "uncertainties": [], "change_records": []}
        dump_json(output_dir / "result.json", result)
        print(json.dumps(result, ensure_ascii=False), file=sys.stderr)
        return 2
    if not isinstance(case, dict):
        case = {}
    validation = validate_ir(ir)
    if isinstance(ir, dict) and case.get("case_id") is not None and ir.get("case_id") != case.get("case_id"):
        validation["errors"].append({"code": "case_id_mismatch", "message": "IR case_id does not match actual case.json.", "location": "case_id"})
        validation["error_count"] = len(validation["errors"])
        validation["status"] = validation["mechanical_consistency"] = "failed"
    dump_json(output_dir / "validation.json", validation)
    if validation["status"] == "failed":
        result = {
            "case_id": case.get("case_id", ir.get("case_id") if isinstance(ir, dict) else None),
            "status": "partial", "primary_result": None, "artifacts": [{"kind": "validation", "path": "validation.json"}],
            "sources": ir.get("source_register", []) if isinstance(ir, dict) else [],
            "uncertainties": [{"message": "Diagram generation stopped because IR validation failed.", "affected_elements": ["diagram.svg"]}],
            "change_records": [], "errors": validation["errors"], "validation": {"path": "validation.json", "scientific_semantics": "not_determined_by_script"},
        }
        apply_output_contract(case, result)
        dump_json(output_dir / "result.json", result)
        print(json.dumps({"status": "failed", "errors": validation["error_count"], "report": str(output_dir / "validation.json")}, ensure_ascii=False), file=sys.stderr)
        return 2

    svg, render_report = render_svg(ir)
    (output_dir / "diagram.svg").write_text(svg, encoding="utf-8", newline="\n")
    dump_json(output_dir / "ir.validated.json", ir)
    source_map = build_source_map(ir)
    dump_json(output_dir / "source_map.json", source_map)
    dump_json(output_dir / "render_report.json", render_report)
    changes = ir.get("change_records", []) or []
    dump_json(output_dir / "changes.json", {"case_id": ir["case_id"], "operation": "generated_from_validated_ir", "tool_version": TOOL_VERSION, "records": changes})
    uncertainties = list(ir.get("uncertainties", []) or [])
    uncertainties.append({"code": "exports_pending", "message": "Only editable SVG has been generated by this command; requested PNG/PDF exports and visual review remain pending."})
    artifacts = [
        {"kind": "editable_source", "path": "diagram.svg"},
        {"kind": "validated_ir", "path": "ir.validated.json"},
        {"kind": "source_map", "path": "source_map.json"},
        {"kind": "validation", "path": "validation.json"},
        {"kind": "render_report", "path": "render_report.json"},
        {"kind": "change_records", "path": "changes.json"},
    ]
    result = {
        "case_id": ir["case_id"], "status": "partial",
        "primary_result": {"title": ir["title"], "diagram_type": ir["diagram_type"], "editable_svg": "diagram.svg"},
        "artifacts": artifacts, "sources": ir["source_register"], "uncertainties": uncertainties,
        "change_records": changes, "validation": {"mechanical": "validation.json", "render": "render_report.json", "scientific_semantics": "native_review_required"},
        "errors": [],
    }
    apply_output_contract(case, result)
    dump_json(output_dir / "result.json", result)
    print(json.dumps({"status": "partial", "case_id": ir["case_id"], "svg": str(output_dir / "diagram.svg"), "warnings": validation["warning_count"] + len(render_report["warnings"]), "next": "export, inspect previews, then finalize result.json"}, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="Validate IR without rendering")
    validate.add_argument("--ir", required=True)
    validate.add_argument("--report", required=True)
    render = sub.add_parser("render", help="Render an editable SVG from valid IR")
    render.add_argument("--ir", required=True)
    render.add_argument("--output", required=True, help="Output SVG path")
    render.add_argument("--report", help="Optional render report path")
    run = sub.add_parser("run", help="Validate IR and write a complete partial case bundle")
    run.add_argument("--case", required=True)
    run.add_argument("--ir", required=True)
    run.add_argument("--output", required=True, help="Output directory")
    args = parser.parse_args(argv)

    try:
        ir = load_json(args.ir)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Cannot read IR: {exc}", file=sys.stderr)
        return 2
    if args.command == "run":
        return run_case(Path(args.case), Path(args.ir), Path(args.output))
    validation = validate_ir(ir)
    if args.command == "validate":
        dump_json(args.report, validation)
        print(json.dumps(validation, ensure_ascii=False))
        return 0 if validation["status"] == "passed" else 2
    if validation["status"] == "failed":
        if args.report:
            dump_json(args.report, validation)
        print(json.dumps(validation, ensure_ascii=False), file=sys.stderr)
        return 2
    svg, report = render_svg(ir)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(svg, encoding="utf-8", newline="\n")
    if args.report:
        dump_json(args.report, {"validation": validation, "render": report})
    print(json.dumps({"status": "success", "output": str(target), "canvas": report["canvas"], "warnings": report["warnings"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
