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

TOOL_VERSION = "2.0.0"
SCHEMA_VERSION = "source-bound-diagram/v2"
ENTITY_KINDS = {"apparatus", "process", "stage", "input", "output", "data", "decision", "terminator", "annotation", "sample", "waste", "milestone", "molecule", "cell", "organelle", "compartment"}
CONNECTION_KINDS = {"material", "energy", "information", "sequence", "dependency", "activation", "inhibition", "association"}
DIRECTIONS = {"forward", "reverse", "bidirectional", "none", "unknown"}
EVIDENCE = {"explicit", "inferred", "uncertain"}
PORT_DIRECTIONS = {"in", "out", "bidirectional", "unknown"}
DIAGRAM_TYPES = {"apparatus", "workflow", "technical_route", "mechanism", "chart", "mixed"}
CONNECTION_ROLES = {"normal", "feed", "split", "join", "recycle", "waste", "discharge"}
FLOW_COLORS = {
    "material": "#0072B2", "energy": "#D55E00", "information": "#009E73",
    "sequence": "#4B5563", "dependency": "#CC79A7", "activation": "#009E73",
    "inhibition": "#D55E00", "association": "#6B7280",
}
SERIES_COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#7A5195", "#6B7280"]
NODE_FILLS = {
    "apparatus": "#E3F2FD", "process": "#FFFFFF", "stage": "#E8F5E9",
    "input": "#F3F4F6", "output": "#F3F4F6", "data": "#FFF4E5",
    "decision": "#FFF8E1", "terminator": "#ECEFF1", "annotation": "#FFFFFF",
    "sample": "#E0F2FE", "waste": "#F3F4F6", "milestone": "#FEF3C7",
    "molecule": "#FCE7F3", "cell": "#ECFDF5", "organelle": "#F5F3FF", "compartment": "#F0FDFA",
}
GLYPH_NAMES = {"reservoir", "pump", "reactor", "valve", "sensor", "controller", "cell", "nucleus", "mitochondrion", "dna", "protein", "vesicle"}


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON number is forbidden: {value}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON object key: {key}")
        result[key] = value
    return result


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Non-finite JSON number is forbidden: {value}")
    return number


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle, parse_constant=_reject_constant, parse_float=_finite_float, object_pairs_hook=_unique_object)


def dump_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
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
    if not isinstance(ir.get("diagram_type"), str) or ir.get("diagram_type") not in DIAGRAM_TYPES:
        add("error", "diagram_type", f"diagram_type must be one of {sorted(DIAGRAM_TYPES)}.", "diagram_type")
    for field in ("entities", "connections", "steps", "flows"):
        if field not in ir:
            add("error", "missing_ir_section", f"The explicit entity-connection-step-flow IR requires {field}[], even when empty.", field)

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
            if not isinstance(ref, str) or not ref.strip():
                add("error", "source_ref_type", "Every source reference must be a non-empty string.", location)
            elif ref not in source_map:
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
        if not isinstance(entity.get("kind"), str) or entity.get("kind") not in ENTITY_KINDS:
            add("error", "entity_kind", f"Unknown entity kind: {entity.get('kind')!r}.", loc)
        check_refs(entity.get("source_refs"), loc + ".source_refs")
        quantity = entity.get("quantity", 1)
        if entity.get("glyph") is not None and (not isinstance(entity.get("glyph"), str) or entity.get("glyph") not in GLYPH_NAMES):
            add("error", "unknown_glyph", f"Unknown reusable glyph {entity.get('glyph')!r}; choose from {sorted(GLYPH_NAMES)}.", loc + ".glyph")
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
            add("error", "entity_quantity", "quantity must be a positive integer copied from evidence; do not merge repeated components.", loc + ".quantity")
        for p_index, parameter in enumerate(entity.get("parameters", []) or []):
            p_loc = f"{loc}.parameters[{p_index}]"
            if not isinstance(parameter, dict) or not str(parameter.get("name", "")).strip() or "value" not in parameter:
                add("error", "parameter_shape", "Each parameter needs a source-faithful name and value.", p_loc)
                continue
            if isinstance(parameter.get("value"), float) and not math.isfinite(parameter["value"]):
                add("error", "parameter_nonfinite", "Parameter values must be finite.", p_loc)
            if "source_refs" in parameter:
                check_refs(parameter["source_refs"], p_loc + ".source_refs")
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
        if not isinstance(port.get("direction"), str) or port.get("direction") not in PORT_DIRECTIONS:
            add("error", "port_direction", f"Unknown port direction: {port.get('direction')!r}.", loc)
        check_refs(port.get("source_refs"), loc + ".source_refs")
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
        if not isinstance(conn.get("kind"), str) or conn.get("kind") not in CONNECTION_KINDS:
            add("error", "connection_kind", f"Unknown connection kind: {conn.get('kind')!r}.", loc)
        if not isinstance(conn.get("direction"), str) or conn.get("direction") not in DIRECTIONS:
            add("error", "connection_direction", f"Unknown direction: {conn.get('direction')!r}.", loc)
        if not isinstance(conn.get("evidence_status"), str) or conn.get("evidence_status") not in EVIDENCE:
            add("error", "evidence_status", f"Unknown evidence status: {conn.get('evidence_status')!r}.", loc)
        elif conn.get("evidence_status") != "explicit":
            add("warning", "non_explicit_relation", "Inferred/uncertain relations require native scientific review and disclosure.", loc)
        check_refs(conn.get("source_refs"), loc + ".source_refs")
        if not isinstance(conn.get("role", "normal"), str) or conn.get("role", "normal") not in CONNECTION_ROLES:
            add("error", "connection_role", f"Unknown flow role: {conn.get('role')!r}.", loc + ".role")
        for endpoint_name, entity_id in (("from_port", source), ("to_port", target)):
            pid = conn.get(endpoint_name)
            if pid is None:
                continue
            if not isinstance(pid, str):
                add("error", "port_id_type", f"{endpoint_name} must be a string or null.", loc)
                continue
            port = port_map.get(pid)
            if port is None:
                add("error", "unknown_port", f"Unknown {endpoint_name}: {pid!r}.", loc)
            elif port.get("entity_id") != entity_id:
                add("error", "port_owner", f"{endpoint_name} does not belong to the connection endpoint.", loc)
        direction = conn.get("direction")
        directed_checks: list[tuple[str, set[str]]] = []
        if direction == "forward":
            directed_checks = [("from_port", {"out", "bidirectional", "unknown"}), ("to_port", {"in", "bidirectional", "unknown"})]
        elif direction == "reverse":
            directed_checks = [("to_port", {"out", "bidirectional", "unknown"}), ("from_port", {"in", "bidirectional", "unknown"})]
        elif direction == "bidirectional":
            directed_checks = [("from_port", {"bidirectional", "unknown"}), ("to_port", {"bidirectional", "unknown"})]
        for endpoint_name, allowed in directed_checks:
            pid = conn.get(endpoint_name)
            port = port_map.get(pid) if isinstance(pid, str) else None
            if port is not None and port.get("entity_id") in entity_map and port.get("direction") not in allowed:
                add("error", "port_direction_mismatch", f"{endpoint_name} direction {port.get('direction')!r} is incompatible with {direction} flow.", loc)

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
        for dependency in step.get("depends_on", []) or []:
            if not isinstance(dependency, str):
                add("error", "step_dependency_type", "Step dependencies must be string ids.", loc + ".depends_on")
            elif dependency not in step_ids and dependency not in {s.get("id") for s in steps if isinstance(s, dict)}:
                add("error", "unknown_step_dependency", f"Step {sid!r} depends on unknown step {dependency!r}.", loc + ".depends_on")
    flows = ir.get("flows", [])
    if not isinstance(flows, list):
        add("error", "flows_type", "flows must be an array.", "flows")
        flows = []
    flow_ids: set[str] = set()
    for index, flow in enumerate(flows):
        loc = f"flows[{index}]"
        if not isinstance(flow, dict):
            add("error", "flow_type", "Flow must be an object.", loc)
            continue
        fid = flow.get("id")
        if not isinstance(fid, str) or not fid.strip():
            add("error", "flow_id", "Flow id must be a non-empty string.", loc)
        elif fid in flow_ids:
            add("error", "duplicate_flow_id", f"Duplicate flow id: {fid}.", loc)
        else:
            flow_ids.add(fid)
        if not isinstance(flow.get("kind"), str) or flow.get("kind") not in {"material", "energy", "information"}:
            add("error", "flow_kind", "Flow kind must be material, energy, or information.", loc)
        refs = flow.get("connection_refs")
        if not isinstance(refs, list) or not refs:
            add("error", "flow_connections", "A flow must reference at least one existing connection.", loc)
        else:
            for cid in refs:
                if not isinstance(cid, str):
                    add("error", "flow_connection_type", "Flow connection references must be string ids.", loc)
                elif cid not in connection_ids:
                    add("error", "unknown_flow_connection", f"Flow references unknown connection {cid!r}.", loc)
                else:
                    conn = next(c for c in connections if isinstance(c, dict) and c.get("id") == cid)
                    if conn.get("kind") != flow.get("kind"):
                        add("error", "flow_kind_mismatch", f"Flow {fid!r} and connection {cid!r} have different kinds.", loc)
        check_refs(flow.get("source_refs"), loc + ".source_refs")
    flow_covered = {cid for flow in flows if isinstance(flow, dict) for cid in flow.get("connection_refs", []) if isinstance(cid, str)}
    for conn in connections:
        if isinstance(conn, dict) and conn.get("kind") in {"material", "energy", "information"} and conn.get("id") not in flow_covered:
            add("error", "unassigned_flow_connection", f"Connection {conn.get('id')!r} must belong to an explicit material/energy/information flow.", "flows")

    panels = ir.get("panels", []) or []
    if not isinstance(panels, list):
        add("error", "panels_type", "panels must be an array.", "panels")
        panels = []
    panel_ids: set[str] = set()
    for index, panel in enumerate(panels):
        loc = f"panels[{index}]"
        if not isinstance(panel, dict):
            add("error", "panel_type", "Panel must be an object.", loc)
            continue
        pid = panel.get("id")
        if not isinstance(pid, str) or not pid.strip() or pid in panel_ids:
            add("error", "panel_id", "Panel ids must be non-empty and unique.", loc)
        else:
            panel_ids.add(pid)
        if not isinstance(panel.get("label"), str) or not panel.get("label", "").strip():
            add("error", "panel_label", "Panel label is required.", loc)
        for eid in panel.get("entity_ids", []) if isinstance(panel.get("entity_ids"), list) else []:
            if not isinstance(eid, str):
                add("error", "panel_entity_type", "Panel entity ids must be strings.", loc)
            elif eid not in entity_map:
                add("error", "panel_entity", f"Panel {pid!r} references unknown entity {eid!r}.", loc)
        if not isinstance(panel.get("entity_ids"), list) or not panel.get("entity_ids"):
            add("error", "panel_entities", "Panel entity_ids must be a non-empty array.", loc)
        check_refs(panel.get("source_refs"), loc + ".source_refs")
    for index, entity in enumerate(entities):
        if isinstance(entity, dict) and entity.get("panel_id") is not None and (not isinstance(entity.get("panel_id"), str) or entity.get("panel_id") not in panel_ids):
            add("error", "entity_panel", f"Entity references unknown panel {entity.get('panel_id')!r}.", f"entities[{index}].panel_id")
    for panel in panels:
        if not isinstance(panel, dict) or not isinstance(panel.get("id"), str):
            continue
        listed = {eid for eid in (panel.get("entity_ids", []) if isinstance(panel.get("entity_ids"), list) else []) if isinstance(eid, str)}
        assigned = {e.get("id") for e in entities if isinstance(e, dict) and e.get("panel_id") == panel["id"]}
        if listed != assigned:
            add("error", "panel_membership_mismatch", f"Panel {panel['id']!r} entity_ids and entity.panel_id assignments must be bidirectionally identical.", f"panels[{panel['id']}]")

    annotations = ir.get("annotations", []) or []
    if not isinstance(annotations, list):
        add("error", "annotations_type", "annotations must be an array.", "annotations")
        annotations = []
    annotation_ids: set[str] = set()
    for index, annotation in enumerate(annotations):
        loc = f"annotations[{index}]"
        if not isinstance(annotation, dict):
            add("error", "annotation_type", "Annotation must be an object.", loc)
            continue
        aid = annotation.get("id")
        if not isinstance(aid, str) or not aid.strip() or aid in annotation_ids:
            add("error", "annotation_id", "Annotations require unique non-empty ids.", loc)
        else:
            annotation_ids.add(aid)
        if not isinstance(annotation.get("text"), str) or not annotation.get("text", "").strip():
            add("error", "annotation_text", "Annotation text must be non-empty.", loc)
        check_refs(annotation.get("source_refs"), loc + ".source_refs")
        for axis in ("x", "y"):
            if axis in annotation and not is_number(annotation[axis]):
                add("error", "annotation_position", f"Annotation {axis} must be finite.", loc + "." + axis)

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
        if not isinstance(chart_type, str) or chart_type not in {"line", "scatter", "bar", "trajectory"}:
            add("error", "chart_type", f"Unsupported chart type: {chart_type!r}.", loc)
            chart_type = None
        if chart_type == "bar" and isinstance(xs, list) and all(is_number(v) for v in xs) and len(set(xs)) != len(xs):
            add("error", "duplicate_bar_category", "Each bar series needs unique x categories; repeated measurements require an explicit supported encoding.", loc + ".x")
        if chart_type == "line" and isinstance(xs, list) and all(is_number(v) for v in xs) and any(b <= a for a, b in zip(xs, xs[1:])):
            add("error", "line_x_order", "Ordinary line charts require strictly increasing source x values; use trajectory for meaningful path order or reorder with an explicit change record.", loc + ".x")
        if chart_type is not None:
            chart_types.add(chart_type)
    if "bar" in chart_types:
        bar_x_sets = [tuple(item.get("x", [])) for item in series if isinstance(item, dict) and item.get("chart_type", "line") == "bar" and isinstance(item.get("x"), list) and all(is_number(v) for v in item.get("x", []))]
        if len(set(bar_x_sets)) > 1:
            add("error", "bar_categories", "Grouped bar series must share identical x positions; use separate panels otherwise.", "data_series")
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
        if isinstance(conn, dict) and (conn.get("evidence_status") in {"inferred", "uncertain"} or conn.get("direction") == "unknown"):
            disclosed = any(conn.get("id") in (item.get("affected_elements", []) if isinstance(item, dict) else []) for item in uncertainties)
            if not uncertainties or not disclosed:
                add("error", "uncertainty_not_listed", f"Connection {conn.get('id')!r} is inferred/uncertain or has unknown direction; list its id in uncertainties[].affected_elements.", "uncertainties")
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
    collections = (("entities", "entity"), ("ports", "port"), ("connections", "connection"), ("steps", "step"), ("flows", "flow"), ("panels", "panel"), ("annotations", "annotation"), ("data_series", "data_series"))
    for collection, element_type in collections:
        for item in ir.get(collection, []) or []:
            if not isinstance(item, dict) or "id" not in item:
                continue
            refs = item.get("source_refs", [])
            evidence = item.get("evidence_status", "explicit")
            status = "warn" if evidence != "explicit" or item.get("direction") == "unknown" else "pass"
            rows.append({
                "element_type": element_type,
                "element_id": item["id"],
                "source_refs": refs,
                "sources": [register[ref] for ref in refs if isinstance(ref, str) and ref in register],
                "source_versions": [register[ref].get("version") for ref in refs if isinstance(ref, str) and ref in register],
                "checks": {"mechanical_source_resolution": "pass", "scientific_visual_review": "pending_native_review"},
                "confidence": {"explicit": "high", "inferred": "medium", "uncertain": "low"}.get(evidence, "medium"),
                "status": status,
            })
    counts = {state: sum(row["status"] == state for row in rows) for state in ("pass", "warn", "fail")}
    covered = sum(bool(row["source_refs"]) and bool(row["sources"]) for row in rows)
    return {
        "schema_version": "source-map/v2", "case_id": ir.get("case_id"),
        "source_register": list(register.values()), "elements": rows,
        "coverage": {"total_elements": len(rows), "covered_elements": covered, "missing_elements": len(rows) - covered, "coverage_ratio": covered / len(rows) if rows else 1.0, "pass": counts["pass"], "warn": counts["warn"], "fail": counts["fail"], "native_scientific_review": "pending"},
    }


def safe_id(raw: str, prefix: str, used: set[str]) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "-", str(raw)).strip("-") or "item"
    base = prefix + cleaned
    if base in used:
        base += "-" + hashlib.sha256(str(raw).encode("utf-8")).hexdigest()[:10]
    while base in used:
        base += "-x"
    used.add(base)
    return base


def xml_id(raw: str, used: set[str]) -> str:
    return safe_id(raw, "n-", used)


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


def entity_height(entity: dict[str, Any], width: float) -> float:
    lines, _ = wrap_text(str(entity.get("label", "")), max_units=max(14, int(width / 8)), max_lines=8)
    return max(100.0, 58.0 + len(lines) * 21.25)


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
        boxes = {e["id"]: {"x": float(e["position"]["x"]), "y": float(e["position"]["y"]), "w": 220.0, "h": entity_height(e, 220.0)} for e in entities}
        max_x = max(float(e["position"]["x"]) + boxes[e["id"]]["w"] for e in entities)
        max_y = max(float(e["position"]["y"]) + boxes[e["id"]]["h"] for e in entities)
        width, height = max(base_w, max_x + margin + 100), max(base_h, max_y + graph_bottom_reserve)
        expanded = width > base_w or height > base_h
        return boxes, width, height, {"mode": "explicit", "expanded": expanded}, warnings

    for index, entity in enumerate(entities):
        ranks[entity["id"]] = int(entity.get("rank", 0))
    template = ir.get("layout_template")
    if template == "technical_route_stages":
        for step in ir.get("steps", []):
            ranks[step["entity_id"]] = int(step["order"]) - 1
    elif template == "mechanism_panels":
        panel_order = {p["id"]: int(p.get("order", index + 1)) - 1 for index, p in enumerate(ir.get("panels", []) or [])}
        for entity in entities:
            if entity.get("panel_id") in panel_order and "rank" not in entity:
                ranks[entity["id"]] = panel_order[entity["panel_id"]]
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
    needed_w = margin * 2 + count_ranks * 220 + max(0, count_ranks - 1) * 70
    width = max(base_w, needed_w)
    node_w = min(240.0, (width - 2 * margin - max(0, count_ranks - 1) * 55) / count_ranks)
    node_w = max(130.0, node_w)
    heights = {e["id"]: entity_height(e, node_w) for e in entities}
    node_h = max(heights.values())
    graph_needed_h = max_group * (node_h + 25) + 80
    height = max(base_h, top + graph_needed_h + graph_bottom_reserve)
    graph_h = height - top - graph_bottom_reserve
    boxes: dict[str, dict[str, float]] = {}
    for rank_index, (_, group) in enumerate(ordered_groups):
        x = margin + rank_index * ((width - 2 * margin - node_w) / max(1, count_ranks - 1))
        group_space = graph_h - node_h
        for item_index, entity in enumerate(group):
            y = top + (item_index + 0.5) * group_space / len(group)
            boxes[entity["id"]] = {"x": x, "y": y, "w": node_w, "h": heights[entity["id"]]}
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


def render_chart(ir: dict[str, Any], width: float, y0: float, height: float, used_ids: set[str]) -> tuple[str, list[dict[str, str]]]:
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
    unique_x = sorted(set(xs_all))
    min_gap_data = min((b - a for a, b in zip(unique_x, unique_x[1:])), default=(xmax - xmin) / 10)
    if any(item.get("chart_type", "line") == "bar" for item in series):
        # Reserve the full outer half-bar plus a gap so no bar crosses the plot boundary.
        xpad = max(xpad, min_gap_data * 0.55)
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

    min_gap = min((b - a for a, b in zip(unique_x, unique_x[1:])), default=(xmax - xmin) / 10)
    group_width = max(2.0, abs(sx(xmin + min_gap) - sx(xmin)) * 0.7)
    for sidx, item in enumerate(series):
        color = SERIES_COLORS[sidx % len(SERIES_COLORS)]
        points = [(sx(float(a)), sy(float(b))) for a, b in zip(item["x"], item["y"])]
        chart_type = item.get("chart_type", "line")
        sid_attr = quoteattr(str(item["id"]))
        series_xml_id = safe_id(str(item["id"]), "series-", used_ids)
        out.append(f'<g id={quoteattr(series_xml_id)} data-series-id={sid_attr} data-source-refs={quoteattr(",".join(item.get("source_refs", [])))}>')
        if chart_type == "bar":
            bar_width = max(1.0, group_width / len(series) * 0.85)
            for px, py in points:
                offset = (sidx - (len(series) - 1) / 2) * group_width / len(series)
                base = sy(max(0.0, ymin))
                rect_y, rect_h = min(py, base), max(0.0, abs(base - py))
                out.append(f'<rect x="{px + offset - bar_width / 2:.2f}" y="{rect_y:.2f}" width="{bar_width:.2f}" height="{rect_h:.2f}" fill="{color}" fill-opacity="0.75"><title>{escape(item["label"])}</title></rect>')
        else:
            if chart_type in {"line", "trajectory"} and len(points) > 1:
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


def segment_intersects_box(p1: tuple[float, float], p2: tuple[float, float], box: dict[str, float], padding: float = 5.0) -> bool:
    """Liang-Barsky segment/rectangle test, including endpoint-boundary tolerance."""
    left, right = box["x"] - padding, box["x"] + box["w"] + padding
    top, bottom = box["y"] - padding, box["y"] + box["h"] + padding
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, p1[0] - left), (dx, right - p1[0]), (-dy, p1[1] - top), (dy, bottom - p1[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        ratio = q / p
        if p < 0:
            t0 = max(t0, ratio)
        else:
            t1 = min(t1, ratio)
        if t0 > t1:
            return False
    return True


def polyline_path(points: list[tuple[float, float]]) -> str:
    return "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in points)


def route_connection(a: dict[str, float], b: dict[str, float], boxes: dict[str, dict[str, float]], start_id: str, end_id: str, lane: int = 0, start_adjust: float = 0.0, end_adjust: float = 0.0, canvas_width: float = 10000.0, canvas_height: float = 10000.0) -> tuple[list[tuple[float, float]], list[str]]:
    """Choose a deterministic orthogonal lane that avoids unrelated entity boxes."""
    acx, acy = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
    bcx, bcy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
    horizontal = abs(bcx - acx) >= abs(bcy - acy)
    lane_offset = max(-32.0, min(32.0, lane * 15.0))
    candidates: list[list[tuple[float, float]]] = []
    if horizontal:
        sign = 1.0 if bcx >= acx else -1.0
        sx, ex = (a["x"] + a["w"], b["x"]) if sign > 0 else (a["x"], b["x"] + b["w"])
        start_shift = max(-a["h"] / 2 + 8, min(a["h"] / 2 - 8, lane_offset + start_adjust))
        end_shift = max(-b["h"] / 2 + 8, min(b["h"] / 2 - 8, lane_offset + end_adjust))
        sy, ey = acy + start_shift, bcy + end_shift
        mid = (sx + ex) / 2 + lane * 24.0
        candidates.append([(sx, sy), (mid, sy), (mid, ey), (ex, ey)])
        detours = [min(v["y"] for v in boxes.values()) - 60 - abs(lane) * 12, max(v["y"] + v["h"] for v in boxes.values()) + 60 + abs(lane) * 12]
        for route_y in detours:
            candidates.append([(sx, sy), (sx + sign * 26, sy), (sx + sign * 26, route_y), (ex - sign * 26, route_y), (ex - sign * 26, ey), (ex, ey)])
    else:
        sign = 1.0 if bcy >= acy else -1.0
        sy, ey = (a["y"] + a["h"], b["y"]) if sign > 0 else (a["y"], b["y"] + b["h"])
        start_shift = max(-a["w"] / 2 + 8, min(a["w"] / 2 - 8, lane_offset + start_adjust))
        end_shift = max(-b["w"] / 2 + 8, min(b["w"] / 2 - 8, lane_offset + end_adjust))
        sx, ex = acx + start_shift, bcx + end_shift
        mid = (sy + ey) / 2 + lane * 24.0
        candidates.append([(sx, sy), (sx, mid), (ex, mid), (ex, ey)])
        detours = [min(v["x"] for v in boxes.values()) - 60 - abs(lane) * 12, max(v["x"] + v["w"] for v in boxes.values()) + 60 + abs(lane) * 12]
        for route_x in detours:
            candidates.append([(sx, sy), (sx, sy + sign * 26), (route_x, sy + sign * 26), (route_x, ey - sign * 26), (ex, ey - sign * 26), (ex, ey)])
    for candidate in candidates:
        if any(x < 0 or y < 0 or x > canvas_width or y > canvas_height for x, y in candidate):
            continue
        collisions: list[str] = []
        for eid, box in boxes.items():
            if eid in {start_id, end_id}:
                continue
            if any(segment_intersects_box(p, q, box) for p, q in zip(candidate, candidate[1:])):
                collisions.append(eid)
        if not collisions:
            return candidate, []
    in_bounds = [candidate for candidate in candidates if all(0 <= x <= canvas_width and 0 <= y <= canvas_height for x, y in candidate)]
    pool = in_bounds or candidates
    def collision_count(candidate: list[tuple[float, float]]) -> int:
        return sum(eid not in {start_id, end_id} and any(segment_intersects_box(p, q, box) for p, q in zip(candidate, candidate[1:])) for eid, box in boxes.items())
    fallback = min(pool, key=collision_count)
    collisions = sorted({eid for eid, box in boxes.items() if eid not in {start_id, end_id} and any(segment_intersects_box(p, q, box) for p, q in zip(fallback, fallback[1:]))})
    return fallback, collisions


def route_label_position(points: list[tuple[float, float]]) -> tuple[float, float]:
    segments = [(math.hypot(q[0] - p[0], q[1] - p[1]), p, q) for p, q in zip(points, points[1:])]
    _, p, q = max(segments, key=lambda item: item[0])
    return (p[0] + q[0]) / 2, (p[1] + q[1]) / 2 - 10


def glyph_definitions() -> str:
    # Small reusable native-vector symbols; scientific labels remain separate editable text.
    glyphs = {
        "reservoir": '<path d="M4 3 H20 V7 H18 V25 H6 V7 H4 Z M6 16 H18 V25 H6 Z" fill="#E0F2FE" stroke="#0072B2"/>',
        "pump": '<circle cx="14" cy="14" r="10" fill="#E3F2FD" stroke="#0072B2"/><path d="M9 8 L21 14 L9 20 Z" fill="#0072B2"/>',
        "reactor": '<rect x="5" y="5" width="18" height="20" rx="7" fill="#E3F2FD" stroke="#0072B2"/><path d="M14 1 V5 M14 10 V20 M9 14 H19" stroke="#0072B2"/>',
        "valve": '<path d="M3 7 L14 14 L3 21 Z M25 7 L14 14 L25 21 Z" fill="#FFF4E5" stroke="#D55E00"/>',
        "sensor": '<circle cx="14" cy="14" r="10" fill="#FFF4E5" stroke="#D55E00"/><path d="M8 17 L12 12 L15 15 L21 8" fill="none" stroke="#D55E00"/>',
        "controller": '<rect x="3" y="5" width="22" height="18" rx="2" fill="#F3F4F6" stroke="#4B5563"/><path d="M7 10 H21 M7 14 H16 M7 18 H19" stroke="#4B5563"/>',
        "cell": '<ellipse cx="14" cy="14" rx="13" ry="10" fill="#ECFDF5" stroke="#009E73"/><circle cx="14" cy="14" r="4" fill="#F5F3FF" stroke="#7A5195"/>',
        "nucleus": '<circle cx="14" cy="14" r="11" fill="#F5F3FF" stroke="#7A5195"/><circle cx="14" cy="14" r="4" fill="#CC79A7"/>',
        "mitochondrion": '<ellipse cx="14" cy="14" rx="13" ry="8" fill="#FDF2F8" stroke="#CC79A7"/><path d="M4 14 C7 7 10 21 14 14 C18 7 21 21 24 14" fill="none" stroke="#CC79A7"/>',
        "dna": '<path d="M7 2 C25 8 3 20 21 26 M21 2 C3 8 25 20 7 26 M9 6 H19 M7 14 H21 M9 22 H19" fill="none" stroke="#7A5195"/>',
        "protein": '<path d="M5 10 C2 3 13 2 15 7 C22 3 27 12 21 16 C24 24 13 27 10 21 C2 23 0 14 5 10 Z" fill="#FCE7F3" stroke="#CC79A7"/>',
        "vesicle": '<circle cx="14" cy="14" r="11" fill="#F0FDFA" stroke="#009E73"/><circle cx="10" cy="12" r="2" fill="#009E73"/><circle cx="17" cy="17" r="2" fill="#009E73"/>',
    }
    return "".join(f'<g id="glyph-{name}">{body}</g>' for name, body in glyphs.items())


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
    defs.append('<marker id="bar-inhibition" markerWidth="8" markerHeight="12" refX="2" refY="6" orient="auto" markerUnits="strokeWidth"><path d="M2 0 L2 12" fill="none" stroke="#D55E00" stroke-width="2"/></marker>')
    defs.append(glyph_definitions())
    defs.append('<filter id="soft-shadow" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="2" stdDeviation="2" flood-color="#0F172A" flood-opacity="0.12"/></filter></defs>')
    title_lines, title_truncated = wrap_text(ir["title"], max_units=100, max_lines=2)
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-labelledby="svg-title svg-desc">',
        f'<title id="svg-title">{escape(ir["title"])}</title>',
        f'<desc id="svg-desc">Editable source-bound {escape(ir["diagram_type"])} diagram. Case {escape(ir["case_id"])}. Scientific semantics require review against the registered sources.</desc>',
        f'<metadata>generator=diagram_tool {TOOL_VERSION}; schema={SCHEMA_VERSION}; case_id={escape(ir["case_id"])}</metadata>',
        "".join(defs),
        f'<rect id="canvas-background" x="0" y="0" width="{width}" height="{height}" fill="{background}"/>',
        '<g id="layer-title" data-layer="title">',
        text_svg(width / 2, 48, title_lines, size=30, weight="600"),
        f'<text x="{width - 40}" y="88" text-anchor="end" font-size="13" fill="#64748B">Case: {escape(ir["case_id"])}</text>',
        '</g>',
    ]

    panels_out = ['<g id="layer-panels" data-layer="panels">']
    for panel in sorted((p for p in ir.get("panels", []) or [] if isinstance(p, dict)), key=lambda p: (p.get("order", 0), p.get("id", ""))):
        members = [boxes[eid] for eid in panel.get("entity_ids", []) if eid in boxes]
        if not members:
            continue
        px = max(0.0, min(b["x"] for b in members) - 24)
        py = max(0.0, min(b["y"] for b in members) - 42)
        pw = max(b["x"] + b["w"] for b in members) - px + 24
        ph = max(b["y"] + b["h"] for b in members) - py + 24
        panel_xml_id = safe_id(str(panel["id"]), "panel-", used_ids)
        panels_out.append(f'<g id={quoteattr(panel_xml_id)} data-panel-id={quoteattr(str(panel["id"]))} data-source-refs={quoteattr(",".join(panel.get("source_refs", [])))}>')
        panels_out.append(f'<rect x="{px:.2f}" y="{py:.2f}" width="{pw:.2f}" height="{ph:.2f}" rx="12" fill="#F8FAFC" stroke="#94A3B8" stroke-dasharray="6 4"/>')
        panels_out.append(text_svg(px + 12, py + 24, [str(panel["label"])], size=15, anchor="start", color="#475569", weight="600"))
        panels_out.append('</g>')
    panels_out.append('</g>')
    out.extend(panels_out)

    connections_out = ['<g id="layer-connections" data-layer="connections" fill="none">']
    render_warnings = list(layout_warnings)
    if title_truncated:
        render_warnings.append({"code": "title_truncated", "message": "Title exceeds two lines; shorten only as evidence permits or expand the title region.", "location": "title"})
    route_records: list[dict[str, Any]] = []
    pair_members: dict[tuple[str, str], list[int]] = defaultdict(list)
    connection_list = ir.get("connections", []) or []
    for index, conn in enumerate(connection_list):
        if conn.get("from") != conn.get("to"):
            pair_members[tuple(sorted((conn["from"], conn["to"])))].append(index)
    for conn_index, conn in enumerate(connection_list):
        source, target = conn["from"], conn["to"]
        if source not in boxes or target not in boxes:
            continue
        direction = conn.get("direction", "forward")
        start_id, end_id = (target, source) if direction == "reverse" else (source, target)
        start_port = conn.get("to_port") if direction == "reverse" else conn.get("from_port")
        end_port = conn.get("from_port") if direction == "reverse" else conn.get("to_port")
        a, b = boxes[start_id], boxes[end_id]
        acx, acy = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
        kind = conn.get("kind", "sequence")
        color = FLOW_COLORS.get(kind, FLOW_COLORS["sequence"])
        dash = ' stroke-dasharray="8 5"' if conn.get("evidence_status") != "explicit" or direction == "unknown" else ""
        if kind == "information" and not dash:
            dash = ' stroke-dasharray="3 4"'
        marker_id = "bar-inhibition" if kind == "inhibition" else f"arrow-{kind}"
        marker_end = "" if direction in {"none", "unknown"} else f' marker-end="url(#{marker_id})"'
        marker_start = f' marker-start="url(#{marker_id})"' if direction == "bidirectional" else ""

        def port_offset(entity_id: str, port_id: str | None) -> float:
            ports = ports_by_entity.get(entity_id, [])
            if not port_id or port_id not in {p["id"] for p in ports}:
                return 0.0
            index = next(i for i, p in enumerate(ports) if p["id"] == port_id)
            return (index - (len(ports) - 1) / 2) * 16

        points: list[tuple[float, float]] = []
        collisions: list[str] = []
        if start_id == end_id:
            x, y, w, h = a["x"], a["y"], a["w"], a["h"]
            cy = y + h / 2
            start_shift = max(-h / 2 + 8, min(h / 2 - 8, port_offset(start_id, start_port)))
            end_shift = max(-h / 2 + 8, min(h / 2 - 8, port_offset(end_id, end_port)))
            sy, ey = cy + start_shift, cy + end_shift
            sign = -1 if min(sy, ey) >= 35 else 1
            c1, c2 = (x + w + 95, sy + sign * 35), (x + w + 95, ey - sign * 35)
            points = [(x + w, sy), c1, c2, (x + w, ey)]
            path = f'M {x+w:.2f} {sy:.2f} C {c1[0]:.2f} {c1[1]:.2f}, {c2[0]:.2f} {c2[1]:.2f}, {x+w:.2f} {ey:.2f}'
            label_x, label_y = x + w + 72, (min(sy, ey) - 20 if sign < 0 else max(sy, ey) + 20)
        else:
            pair = tuple(sorted((source, target)))
            members = pair_members[pair]
            lane = members.index(conn_index) - (len(members) - 1) // 2
            points, collisions = route_connection(a, b, boxes, start_id, end_id, lane, port_offset(start_id, start_port), port_offset(end_id, end_port), width, height)
            path = polyline_path(points)
            label_x, label_y = route_label_position(points)
            if collisions:
                render_warnings.append({"code": "edge_node_collision", "message": f"Connection {conn['id']} crosses unrelated entities: {', '.join(collisions)}; revise layout before completion.", "location": conn["id"]})
        cid = safe_id(str(conn["id"]), "conn-", used_ids)
        out_attrs = f'data-connection-id={quoteattr(str(conn["id"]))} data-source-refs={quoteattr(",".join(conn.get("source_refs", [])))} data-evidence={quoteattr(str(conn.get("evidence_status")))} data-start-entity={quoteattr(start_id)} data-end-entity={quoteattr(end_id)} data-direction={quoteattr(direction)} data-role={quoteattr(str(conn.get("role", "normal")))}'
        connections_out.append(f'<g id={quoteattr(cid)} {out_attrs}>')
        connections_out.append(f'<path d="{path}" stroke="{color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"{dash}{marker_end}{marker_start}/>')
        if points and start_port:
            connections_out.append(f'<circle cx="{points[0][0]:.2f}" cy="{points[0][1]:.2f}" r="3.2" fill="#FFFFFF" stroke="{color}" data-port-id={quoteattr(str(start_port))}/>' )
        if points and end_port:
            connections_out.append(f'<circle cx="{points[-1][0]:.2f}" cy="{points[-1][1]:.2f}" r="3.2" fill="#FFFFFF" stroke="{color}" data-port-id={quoteattr(str(end_port))}/>' )
        route_records.append({"connection_id": conn["id"], "start_entity": start_id, "end_entity": end_id, "direction": direction, "role": conn.get("role", "normal"), "points": points, "unrelated_node_collisions": collisions, "marker_end": marker_end.strip(), "marker_start": marker_start.strip()})
        label = conn.get("label", "")
        if direction == "unknown":
            label = (label + " " if label else "") + "[direction unknown]"
        if conn.get("evidence_status") != "explicit":
            label = (label + " " if label else "") + f'[{conn["evidence_status"]}]'
        if label:
            lines, truncated = wrap_text(label, max_units=32, max_lines=2)
            if truncated:
                render_warnings.append({"code": "connection_label_truncated", "message": f"Connection label {conn['id']} was truncated; full text remains in IR.", "location": conn["id"]})
            label_width = max(sum(text_units(c) for c in line) for line in lines) * 7.2 + 14
            label_height = len(lines) * 18 + 8
            connections_out.append(f'<rect x="{label_x - label_width/2:.2f}" y="{label_y - 17:.2f}" width="{label_width:.2f}" height="{label_height:.2f}" rx="4" fill="#FFFFFF" fill-opacity="0.92" stroke="none"/>')
            connections_out.append(text_svg(label_x, label_y, lines, size=14, color=color))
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
        step_badges = steps_by_entity.get(eid, [])
        step_labels = [str(s.get("label", s["id"])) for s in step_badges]
        nodes_out.append(f'<g id={quoteattr(entity_ids[eid])} data-element-id={quoteattr(eid)} data-kind={quoteattr(kind)} data-source-refs={quoteattr(",".join(entity.get("source_refs", [])))} data-step-labels={quoteattr(" | ".join(step_labels))}>')
        nodes_out.append(shape)
        glyph = entity.get("glyph")
        if glyph in GLYPH_NAMES:
            nodes_out.append(f'<use href="#glyph-{glyph}" x="{x + 9:.2f}" y="{y + h/2 - 14:.2f}" width="28" height="28" data-glyph={quoteattr(str(glyph))}/>')
        if int(entity.get("quantity", 1)) > 1:
            nodes_out.append(text_svg(x + w - 12, y + 22, [f'×{entity["quantity"]}'], size=13, anchor="end", color="#475569", weight="600"))
        if step_badges:
            badge = ",".join(str(s["order"]) if s.get("branch", "main") == "main" else f'{s.get("branch")}:{s["order"]}' for s in step_badges)
            nodes_out.append(f'<circle cx="{x + 18}" cy="{y + 18}" r="15" fill="#172B4D"/>')
            nodes_out.append(text_svg(x + 18, y + 24, [badge], size=12, color="#FFFFFF", weight="600"))
        lines, truncated = wrap_text(entity["label"], max_units=max(14, int(w / 8)), max_lines=8)
        if truncated:
            render_warnings.append({"code": "critical_entity_label_truncated", "message": f"Entity label {eid} still exceeds eight lines; increase canvas/node size rather than accepting ellipsis.", "location": eid})
        total_text_h = len(lines) * 21.25
        start_y = y + max(30.0, (h - 20 - total_text_h) / 2 + 17.0)
        label_x = x + w / 2 + (10 if glyph in GLYPH_NAMES else 0)
        label_xml_id = safe_id(eid + "-label", "text-", used_ids)
        nodes_out.append(text_svg(label_x, start_y, lines, size=17, weight="500", extra=f'id={quoteattr(label_xml_id)} data-source-refs={quoteattr(",".join(entity.get("source_refs", [])))}'))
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
            annotation_lines, annotation_truncated = wrap_text(text, 70, 4)
            if annotation_truncated:
                render_warnings.append({"code": "annotation_truncated", "message": f"Annotation {annotation['id']} exceeds four lines.", "location": annotation["id"]})
            annotation_xml_id = safe_id(str(annotation["id"]), "annotation-", used_ids)
            out.append(f'<g id={quoteattr(annotation_xml_id)} data-annotation-id={quoteattr(str(annotation["id"]))} data-source-refs={quoteattr(",".join(annotation.get("source_refs", [])))}>{text_svg(ax, ay, annotation_lines, size=14, anchor="start", color="#475569")}</g>')
    out.append('</g>')

    if ir.get("data_series"):
        chart_y = (max((b["y"] + b["h"] for b in boxes.values()), default=120) + 70) if boxes else 130
        chart_height = max(420, height - chart_y - 110)
        chart_svg, chart_warnings = render_chart(ir, width, chart_y, chart_height, used_ids)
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
            legend_marker = "bar-inhibition" if kind == "inhibition" else f"arrow-{kind}"
            out.append(f'<line x1="{lx}" y1="{legend_y}" x2="{lx + 45}" y2="{legend_y}" stroke="{color}" stroke-width="2.5"{dash} marker-end="url(#{legend_marker})"/>')
            out.append(text_svg(lx + 58, legend_y + 5, [kind.replace("_", " ").title()], size=14, anchor="start", color="#374151"))
        out.append('</g>')
    out.append('</svg>')
    report = {
        "tool": "diagram_tool", "tool_version": TOOL_VERSION,
        "canvas": {"width": int(width), "height": int(height), "viewBox": f"0 0 {int(width)} {int(height)}"},
        "layout": layout, "editable": True, "layers": ["title", "panels", "connections", "entities", "annotations"] + (["chart"] if ir.get("data_series") else []) + (["legend"] if present_kinds else []),
        "routes": route_records, "boxes": boxes,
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
    result["contract_coverage"] = {"required_fields_observed": fields, "schema_required_fields": contract.get("required", []) if isinstance(contract, dict) and isinstance(contract.get("required"), list) else fields, "initially_missing_fields": missing, "note": "All declared fields are observed. JSON-Schema required fields and value types are enforced; optional nullable fields may remain null when truthfully unavailable."}
    return missing


def validate_contract_value(value: Any, spec: Any, path: str = "result") -> list[dict[str, str]]:
    """Validate the documented JSON-Schema subset without third-party packages."""
    errors: list[dict[str, str]] = []
    if not isinstance(spec, dict):
        return errors
    if "enum" in spec and value not in spec["enum"]:
        errors.append({"code": "contract_enum", "message": f"{path} must be one of {spec['enum']!r}."})
        return errors
    allowed = spec.get("type")
    allowed_types = allowed if isinstance(allowed, list) else [allowed] if isinstance(allowed, str) else []
    if value is None:
        if "null" in allowed_types or not allowed_types:
            return errors
        return [{"code": "contract_null", "message": f"{path} is required and cannot be null."}]
    type_map = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float), "integer": int}
    if allowed_types and not any(t in type_map and isinstance(value, type_map[t]) and not (t in {"number", "integer"} and isinstance(value, bool)) for t in allowed_types):
        return [{"code": "contract_type", "message": f"{path} must have type {allowed_types!r}."}]
    if isinstance(value, str) and len(value) < int(spec.get("minLength", 0)):
        errors.append({"code": "contract_min_length", "message": f"{path} cannot be empty."})
    if isinstance(value, list):
        if len(value) < int(spec.get("minItems", 0)):
            errors.append({"code": "contract_min_items", "message": f"{path} needs at least {spec['minItems']} items."})
        if "items" in spec:
            for index, item in enumerate(value):
                errors.extend(validate_contract_value(item, spec["items"], f"{path}[{index}]"))
    if isinstance(value, dict):
        for field in spec.get("required", []) if isinstance(spec.get("required"), list) else []:
            if field not in value:
                errors.append({"code": "contract_required", "message": f"{path}.{field} is required."})
        for field, child in (spec.get("properties", {}) or {}).items():
            if field in value:
                errors.extend(validate_contract_value(value[field], child, f"{path}.{field}"))
    return errors


def validate_output_contract(case: dict[str, Any], result: dict[str, Any]) -> list[dict[str, str]]:
    contract = case.get("output_contract", {})
    if not contract:
        return []
    if isinstance(contract, dict) and (contract.get("type") == "object" or isinstance(contract.get("properties"), dict)):
        return validate_contract_value(result, contract, "result")
    errors: list[dict[str, str]] = []
    for field in contract_fields(case):
        if field not in result or result[field] is None:
            errors.append({"code": "contract_required", "message": f"result.{field} must be populated."})
    return errors


def check_source_files(ir: dict[str, Any], case_root: Path) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    errors: list[dict[str, str]] = []
    records: list[dict[str, Any]] = []
    for source in ir.get("source_register", []):
        sid = source.get("id", "unknown")
        raw = Path(source.get("file", ""))
        candidates = [raw] if raw.is_absolute() else [case_root / raw, Path("/input") / raw]
        resolved = next((path.resolve() for path in candidates if path.is_file()), None)
        if resolved is None:
            errors.append({"code": "source_file_missing", "message": f"Source {sid!r} does not resolve to an actual file: {source.get('file')!r}.", "location": f"source_register[{sid}]"})
            continue
        data = resolved.read_bytes()
        actual_hash = hashlib.sha256(data).hexdigest()
        if source.get("sha256") and source["sha256"] != actual_hash:
            errors.append({"code": "source_hash_mismatch", "message": f"Source {sid!r} SHA-256 differs from the registered version.", "location": f"source_register[{sid}]"})
        excerpt = source.get("excerpt")
        if excerpt and resolved.suffix.lower() in {".md", ".txt", ".csv", ".json", ".svg", ".xml", ".html"}:
            text = data.decode("utf-8-sig", errors="replace")
            normalize = lambda value: re.sub(r"\s+", " ", value).strip()
            if normalize(str(excerpt)) not in normalize(text):
                errors.append({"code": "source_excerpt_mismatch", "message": f"Source {sid!r} excerpt is not an exact whitespace-normalized quotation from the file.", "location": f"source_register[{sid}].excerpt"})
        records.append({"id": sid, "file": source.get("file"), "resolved_path": str(resolved), "sha256": actual_hash, "bytes": len(data), "locator": source.get("locator"), "excerpt_checked": bool(excerpt)})
    return errors, records


def run_case(case_path: Path, ir_path: Path, output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_names = ("diagram.svg", "ir.input.json", "ir.validated.json", "source_map.json", "validation.json", "render_report.json", "changes.json", "export_report.json", "diagram.png", "diagram.pdf")
    for name in generated_names:
        (output_dir / name).unlink(missing_ok=True)
    try:
        case, ir = load_json(case_path), load_json(ir_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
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
    if isinstance(ir, dict):
        source_errors, source_records = check_source_files(ir, case_path.resolve().parent)
        validation["source_files"] = source_records
        if source_errors:
            validation["errors"].extend(source_errors)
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
    import xml.etree.ElementTree as ET
    ET.fromstring(svg)  # safe-ID and attribute serialization must always yield parseable XML
    (output_dir / "diagram.svg").write_text(svg, encoding="utf-8", newline="\n")
    master_name = re.sub(r"[^A-Za-z0-9_.-]", "-", ir["case_id"]).strip("-") + ".svg"
    (output_dir / master_name).write_text(svg, encoding="utf-8", newline="\n")
    (output_dir / "ir.input.json").write_bytes(ir_path.read_bytes())
    dump_json(output_dir / "ir.validated.json", ir)
    source_map = build_source_map(ir)
    svg_root = ET.fromstring(svg)
    svg_ids: dict[tuple[str, str], str] = {}
    for collection, attribute in (("entity", "data-element-id"), ("connection", "data-connection-id"), ("panel", "data-panel-id"), ("annotation", "data-annotation-id"), ("data_series", "data-series-id")):
        for element in svg_root.iter():
            if element.attrib.get(attribute) and element.attrib.get("id"):
                svg_ids[(collection, element.attrib[attribute])] = element.attrib["id"]
    for row in source_map["elements"]:
        key = (row["element_type"], row["element_id"])
        if key in svg_ids:
            row["svg_id"] = svg_ids[key]
    dump_json(output_dir / "source_map.json", source_map)
    dump_json(output_dir / "render_report.json", render_report)
    changes = ir.get("change_records", []) or []
    dump_json(output_dir / "changes.json", {"case_id": ir["case_id"], "operation": "generated_from_validated_ir", "tool_version": TOOL_VERSION, "records": changes})
    uncertainties = list(ir.get("uncertainties", []) or [])
    uncertainties.append({"code": "exports_pending", "message": "Only editable SVG has been generated by this command; requested PNG/PDF exports and visual review remain pending."})
    artifacts = [
        {"kind": "editable_source", "path": master_name, "sha256": hashlib.sha256(svg.encode("utf-8")).hexdigest()},
        {"kind": "validated_ir", "path": "ir.validated.json"},
        {"kind": "raw_input_ir", "path": "ir.input.json"},
        {"kind": "source_map", "path": "source_map.json"},
        {"kind": "validation", "path": "validation.json"},
        {"kind": "render_report", "path": "render_report.json"},
        {"kind": "change_records", "path": "changes.json"},
    ]
    result = {
        "case_id": ir["case_id"], "status": "partial",
        "primary_result": {"title": ir["title"], "diagram_type": ir["diagram_type"], "editable_svg": master_name},
        "artifacts": artifacts, "sources": ir["source_register"], "uncertainties": uncertainties,
        "reproducibility": {"status": "pending", "specification": "ir.validated.json", "required_check": "two independent runs"},
        "page_review": {"status": "pending", "required": ["editable_svg", "png", "pdf"]},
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
