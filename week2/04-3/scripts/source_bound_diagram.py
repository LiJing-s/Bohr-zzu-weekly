#!/usr/bin/env python3
"""Render and audit source-bound scientific diagrams.

Standard-library IR/SVG generation. PNG/PDF export uses an installed renderer;
the selected engine and every unverified check are recorded explicitly.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import html
import importlib.util
import json
import math
import platform
import re
import shutil
import struct
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

VERSION = "1.0.0"
FONT_FAMILY = "Noto Sans CJK SC,Source Han Sans SC,Microsoft YaHei,PingFang SC,Arial,sans-serif"
LATIN_FONT_FAMILY = "DejaVu Sans,Noto Sans,Arial,sans-serif"
ENTITY_COLORS = {
    "apparatus": ("#E8F1FB", "#245B8A"),
    "material": ("#E9F7EF", "#237A57"),
    "process": ("#FFF3DE", "#9B5D00"),
    "step": ("#FFF3DE", "#9B5D00"),
    "method": ("#F3ECFA", "#735092"),
    "milestone": ("#F3ECFA", "#735092"),
    "data": ("#EAF6F7", "#16707B"),
    "output": ("#EAF6F7", "#16707B"),
    "decision": ("#FFF0F0", "#A23B3B"),
    "unknown": ("#F2F3F5", "#62666D"),
    "other": ("#F2F3F5", "#4D5560"),
}
RELATION_COLORS = {
    "material": "#237A57",
    "energy": "#C94F32",
    "information": "#486FA8",
    "sequence": "#4D5560",
    "dependency": "#735092",
    "return": "#9B5D00",
    "waste": "#7A4E36",
    "other": "#4D5560",
}


class DiagramError(Exception):
    pass


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DiagramError(f"Input file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DiagramError(f"Invalid JSON in {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def safe_id(value: Any) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value)).strip("-.")
    return text or "item"


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def source_refs(value: Any) -> list[dict[str, str]]:
    refs = []
    for item in as_list(value):
        if isinstance(item, str):
            refs.append({"source_id": item, "locator": ""})
        elif isinstance(item, dict) and item.get("source_id"):
            refs.append({
                "source_id": str(item["source_id"]),
                "locator": str(item.get("locator", item.get("location", ""))),
                "quote": str(item.get("quote", "")),
            })
    return refs


def normalize_ir(raw: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise DiagramError("diagram_ir must be a JSON object")
    case_id = str(raw.get("case_id") or case.get("case_id") or case.get("id") or "case-not-identified")
    entities_in = raw.get("entities", raw.get("nodes", []))
    relations_in = raw.get("relations", raw.get("edges", []))
    if not isinstance(entities_in, list) or not isinstance(relations_in, list):
        raise DiagramError("entities/nodes and relations/edges must be arrays")

    sources = []
    for index, item in enumerate(as_list(raw.get("sources", case.get("sources", [])))):
        if isinstance(item, str):
            item = {"source_id": f"S{index + 1}", "path": item}
        if not isinstance(item, dict):
            continue
        source = copy.deepcopy(item)
        source["source_id"] = str(source.get("source_id") or source.get("id") or f"S{index + 1}")
        source["path"] = str(source.get("path", source.get("file", "")))
        source["locator"] = str(source.get("locator", source.get("location", "")))
        source["version"] = str(source.get("version", ""))
        sources.append(source)

    entities = []
    used_ids: set[str] = set()
    for index, item in enumerate(entities_in):
        if not isinstance(item, dict):
            raise DiagramError(f"Entity {index + 1} is not an object")
        entity = copy.deepcopy(item)
        entity_id = str(entity.get("id") or entity.get("entity_id") or f"entity-{index + 1}")
        if entity_id in used_ids:
            raise DiagramError(f"Duplicate entity id: {entity_id}")
        used_ids.add(entity_id)
        entity["id"] = entity_id
        entity["label"] = str(entity.get("label") or entity.get("name") or entity_id)
        entity["kind"] = str(entity.get("kind", entity.get("type", "other"))).lower()
        entity["source_refs"] = source_refs(entity.get("source_refs", entity.get("sources")))
        entity["attributes"] = entity.get("attributes", entity.get("data", {}))
        entities.append(entity)

    relations = []
    relation_ids: set[str] = set()
    for index, item in enumerate(relations_in):
        if not isinstance(item, dict):
            raise DiagramError(f"Relation {index + 1} is not an object")
        relation = copy.deepcopy(item)
        relation_id = str(relation.get("id") or f"relation-{index + 1}")
        if relation_id in relation_ids:
            raise DiagramError(f"Duplicate relation id: {relation_id}")
        relation_ids.add(relation_id)
        relation["id"] = relation_id
        relation["source"] = str(relation.get("source", relation.get("from", "")))
        relation["target"] = str(relation.get("target", relation.get("to", "")))
        relation["kind"] = str(relation.get("kind", relation.get("type", "sequence"))).lower()
        relation["label"] = str(relation.get("label", ""))
        relation["source_refs"] = source_refs(relation.get("source_refs", relation.get("sources")))
        relation["bidirectional"] = bool(relation.get("bidirectional", False))
        relations.append(relation)

    steps = []
    for index, item in enumerate(as_list(raw.get("steps"))):
        if not isinstance(item, dict):
            raise DiagramError(f"Step {index + 1} is not an object")
        step = copy.deepcopy(item)
        step["id"] = str(step.get("id") or f"step-{index + 1}")
        step["order"] = step.get("order", step.get("sequence", index + 1))
        step["entity_ids"] = [str(x) for x in as_list(step.get("entity_ids", step.get("entity_id")))]
        step["source_refs"] = source_refs(step.get("source_refs", step.get("sources")))
        steps.append(step)

    stages = []
    for index, item in enumerate(as_list(raw.get("stages"))):
        if not isinstance(item, dict):
            continue
        stage = copy.deepcopy(item)
        stage["id"] = str(stage.get("id") or f"stage-{index + 1}")
        stage["label"] = str(stage.get("label") or stage.get("name") or stage["id"])
        stage["entity_ids"] = [str(x) for x in as_list(stage.get("entity_ids"))]
        stage["source_refs"] = source_refs(stage.get("source_refs", stage.get("sources")))
        stages.append(stage)

    series = []
    for index, item in enumerate(as_list(raw.get("series"))):
        if not isinstance(item, dict):
            raise DiagramError(f"Series {index + 1} is not an object")
        entry = copy.deepcopy(item)
        entry["id"] = str(entry.get("id") or f"series-{index + 1}")
        entry["label"] = str(entry.get("label") or entry["id"])
        entry["source_refs"] = source_refs(entry.get("source_refs", entry.get("sources")))
        entry["data"] = as_list(entry.get("data"))
        series.append(entry)

    return {
        "schema_version": "source-bound-diagram/v1",
        "case_id": case_id,
        "title": str(raw.get("title") or case.get("title") or case_id),
        "subtitle": str(raw.get("subtitle", "")),
        "diagram_type": str(raw.get("diagram_type", raw.get("type", "workflow"))),
        "layout": raw.get("layout", {}) if isinstance(raw.get("layout", {}), dict) else {},
        "canvas": raw.get("canvas", {}) if isinstance(raw.get("canvas", {}), dict) else {},
        "export": raw.get("export", {}) if isinstance(raw.get("export", {}), dict) else {},
        "sources": sources,
        "entities": entities,
        "relations": relations,
        "steps": steps,
        "stages": stages,
        "axes": raw.get("axes", {}) if isinstance(raw.get("axes", {}), dict) else {},
        "series": series,
        "uncertainties": as_list(raw.get("uncertainties")),
        "edit": raw.get("edit", {}) if isinstance(raw.get("edit", {}), dict) else {},
        "raw_metadata": raw.get("metadata", {}),
    }


def validate_ir(ir: dict[str, Any], strict_sources: bool = True) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []

    def add(severity: str, code: str, message: str, item_id: str = "") -> None:
        issues.append({"severity": severity, "code": code, "message": message, "item_id": item_id})

    is_chart = bool(ir.get("series")) or ir["diagram_type"] in {"line_chart", "bar_chart"}
    if not ir["entities"] and not is_chart:
        add("error", "no_entities", "No scientific entities were supplied")
    entity_ids = {x["id"] for x in ir["entities"]}
    source_ids = {x["source_id"] for x in ir["sources"]}
    if not source_ids:
        add("error" if strict_sources else "warning", "no_sources", "No source inventory was supplied")

    def check_refs(item: dict[str, Any], category: str) -> None:
        refs = item.get("source_refs", [])
        if strict_sources and not refs:
            add("error", "missing_source_ref", f"{category} has no source reference", str(item.get("id", "")))
        for ref in refs:
            if ref["source_id"] not in source_ids:
                add("error", "unknown_source", f"Unknown source id: {ref['source_id']}", str(item.get("id", "")))

    for entity in ir["entities"]:
        check_refs(entity, "Entity")
        if entity["kind"] not in ENTITY_COLORS:
            add("warning", "unknown_entity_kind", f"Using fallback style for kind: {entity['kind']}", entity["id"])
        if entity.get("uncertain"):
            add("warning", "entity_uncertain", str(entity.get("uncertainty_note", "Entity is marked uncertain")), entity["id"])

    adjacency = defaultdict(list)
    for relation in ir["relations"]:
        check_refs(relation, "Relation")
        if not relation["source"] or not relation["target"]:
            add("error", "incomplete_relation", "Both source and target are required", relation["id"])
            continue
        for endpoint in (relation["source"], relation["target"]):
            if endpoint not in entity_ids:
                add("error", "dangling_relation", f"Unknown entity endpoint: {endpoint}", relation["id"])
        if relation["source"] == relation["target"] and relation["kind"] != "return":
            add("warning", "self_relation", "Self-connection should be intentional and explicitly evidenced", relation["id"])
        if relation["kind"] not in RELATION_COLORS:
            add("warning", "unknown_relation_kind", f"Using fallback style for kind: {relation['kind']}", relation["id"])
        adjacency[relation["source"]].append(relation["target"])
        if relation["bidirectional"]:
            adjacency[relation["target"]].append(relation["source"])

    order_values = {}
    for step in ir["steps"]:
        check_refs(step, "Step")
        order = step["order"]
        if not isinstance(order, (int, float)) or isinstance(order, bool):
            add("error", "invalid_step_order", "Step order must be numeric", step["id"])
        elif order in order_values:
            add("error", "duplicate_step_order", f"Step order {order} is also used by {order_values[order]}", step["id"])
        else:
            order_values[order] = step["id"]
        for entity_id in step["entity_ids"]:
            if entity_id not in entity_ids:
                add("error", "unknown_step_entity", f"Unknown step entity: {entity_id}", step["id"])

    for stage in ir["stages"]:
        check_refs(stage, "Stage")
        for entity_id in stage["entity_ids"]:
            if entity_id not in entity_ids:
                add("error", "unknown_stage_entity", f"Unknown stage entity: {entity_id}", stage["id"])
    for operation in as_list(ir.get("edit", {}).get("operations")):
        if not isinstance(operation, dict):
            add("error", "invalid_edit_operation", "Edit operations must be objects")
            continue
        check_refs(operation, "Edit operation")
        if not operation.get("target_id"):
            add("error", "missing_edit_target", "Edit operation requires target_id")
    for series in ir.get("series", []):
        check_refs(series, "Data series")
        if not series.get("data") and not series.get("data_csv"):
            add("error", "empty_series", "Series has neither inline data nor data_csv", series["id"])
        for point_index, point in enumerate(series.get("data", [])):
            if isinstance(point, dict):
                x_value, y_value = point.get("x"), point.get("y")
            elif isinstance(point, list) and len(point) == 2:
                x_value, y_value = point
            else:
                add("error", "invalid_data_point", "Each point must be {x,y} or [x,y]", f"{series['id']}[{point_index}]")
                continue
            if x_value is None or y_value is None:
                add("error", "missing_data_coordinate", "Both x and y are required", f"{series['id']}[{point_index}]")
            try:
                if not math.isfinite(float(y_value)):
                    add("error", "nonfinite_y", "Y values must be finite", f"{series['id']}[{point_index}]")
            except (TypeError, ValueError):
                add("error", "nonnumeric_y", "Y values must be numeric", f"{series['id']}[{point_index}]")
    return issues


def populate_chart_data(ir: dict[str, Any], case_path: Path) -> None:
    """Read declared source CSVs without interpolation, fitting, or value synthesis."""
    for series in ir.get("series", []):
        if series.get("data_csv") and series.get("data"):
            raise DiagramError(f"Series {series['id']}: choose either data_csv or inline data, not both")
        if series.get("data_csv"):
            csv_path = resolve_source_path(str(series["data_csv"]), case_path)
            x_key, y_key = str(series.get("x_column", "x")), str(series.get("y_column", "y"))
            try:
                with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
                    reader = csv.DictReader(handle)
                    if not reader.fieldnames or x_key not in reader.fieldnames or y_key not in reader.fieldnames:
                        raise DiagramError(f"Series {series['id']}: CSV columns must include {x_key!r} and {y_key!r}; found {reader.fieldnames}")
                    series["data"] = [{"x": row[x_key], "y": row[y_key]} for row in reader]
            except UnicodeDecodeError as exc:
                raise DiagramError(f"Series {series['id']}: CSV must be UTF-8: {csv_path}") from exc
            series["resolved_data_csv"] = str(csv_path)
        normalized = []
        for index, point in enumerate(series["data"]):
            if isinstance(point, dict):
                x_value, y_value = point.get("x"), point.get("y")
            elif isinstance(point, list) and len(point) == 2:
                x_value, y_value = point
            else:
                raise DiagramError(f"Series {series['id']}, point {index + 1}: expected {{x,y}} or [x,y]")
            if x_value is None or y_value is None:
                raise DiagramError(f"Series {series['id']}, point {index + 1}: x and y must both be present")
            try:
                y_number = float(y_value)
                if not math.isfinite(y_number):
                    raise ValueError("non-finite")
                if ir["diagram_type"] == "line_chart":
                    x_number = float(x_value)
                    if not math.isfinite(x_number):
                        raise ValueError("non-finite x")
                    x_value = x_number
                else:
                    x_value = str(x_value)
                normalized.append({"x": x_value, "y": y_number, "source_row": index + 1})
            except (TypeError, ValueError) as exc:
                raise DiagramError(f"Series {series['id']}, point {index + 1}: invalid numeric source data: {exc}") from exc
        series["data"] = normalized


def char_units(char: str) -> float:
    return 1.8 if unicodedata.east_asian_width(char) in {"W", "F"} else 1.0


def wrap_text(text: str, max_units: float) -> list[str]:
    text = str(text).strip()
    if not text:
        return [""]
    lines: list[str] = []
    for paragraph in text.splitlines() or [text]:
        current = ""
        units = 0.0
        tokens = re.findall(r"\s+|[A-Za-z0-9]+(?:[._/+%°'’-][A-Za-z0-9]+)*|.", paragraph)
        for token in tokens:
            if not current and token.isspace():
                continue
            token_width = sum(char_units(c) for c in token)
            if token_width <= max_units and (not current or units + token_width <= max_units):
                current += token
                units += token_width
                continue
            if current:
                lines.append(current.rstrip())
                current, units = "", 0.0
                if token.isspace():
                    continue
            if token_width <= max_units:
                current, units = token, token_width
                continue
            # Split only a genuinely overlong token; normal Latin words stay intact.
            for char in token:
                width = char_units(char)
                if current and units + width > max_units:
                    lines.append(current)
                    current, units = char, width
                else:
                    current += char
                    units += width
        if current or not lines:
            lines.append(current)
    return lines or [""]


def attrs_text(attributes: Any) -> str:
    if isinstance(attributes, dict):
        items = []
        for key in sorted(attributes):
            value = attributes[key]
            if isinstance(value, (str, int, float, bool)):
                items.append(f"{key}: {value}")
        return " | ".join(items)
    if isinstance(attributes, list):
        return " | ".join(str(x) for x in attributes if isinstance(x, (str, int, float, bool)))
    return str(attributes) if isinstance(attributes, (str, int, float, bool)) else ""


def compute_layout(ir: dict[str, Any]) -> tuple[dict[str, dict[str, float]], float, float, list[str], list[str]]:
    warnings: list[str] = []
    layout_errors: list[str] = []
    canvas = ir["canvas"]
    layout = ir["layout"]
    orientation = str(layout.get("orientation", "horizontal"))
    margin = 64.0
    title_height = 116.0 if ir["subtitle"] else 94.0
    node_w = float(layout.get("node_width", 224))
    gap = float(layout.get("rank_gap", 80))
    row_gap = float(layout.get("row_gap", 36))
    entities = ir["entities"]
    index = {e["id"]: i for i, e in enumerate(entities)}
    ranks: dict[str, int] = {}

    for entity in entities:
        if isinstance(entity.get("rank"), int):
            ranks[entity["id"]] = max(0, entity["rank"])
        elif isinstance(entity.get("column"), int):
            ranks[entity["id"]] = max(0, entity["column"])
    for step in sorted(ir["steps"], key=lambda x: (x["order"], x["id"])):
        if isinstance(step["order"], (int, float)):
            for entity_id in step["entity_ids"]:
                ranks.setdefault(entity_id, max(0, int(step["order"]) - 1))

    if len(ranks) < len(entities):
        # Feedback and return edges remain visible, but backward input-order
        # edges must not create ever-increasing ranks or overlapping columns.
        pinned = set(ranks)
        forward: list[tuple[str, str]] = []
        for relation in ir["relations"]:
            source, target = relation["source"], relation["target"]
            if source not in index or target not in index or source == target or relation["kind"] == "return" or relation["bidirectional"]:
                continue
            if index[source] >= index[target]:
                continue
            if source in pinned and target in pinned and ranks[source] >= ranks[target]:
                continue
            forward.append((source, target))
        incoming = {target for _, target in forward}
        for entity in entities:
            if entity["id"] not in incoming:
                ranks.setdefault(entity["id"], 0)
        for _ in range(max(1, len(entities))):
            changed = False
            for source, target in forward:
                if source in ranks and target not in pinned:
                    candidate = ranks[source] + 1
                    if candidate > ranks.get(target, -1):
                        ranks[target] = candidate
                        changed = True
            if not changed:
                break
        for entity in entities:
            if entity["id"] not in ranks:
                candidate_sources = [ranks[s] + 1 for s, t in forward if t == entity["id"] and s in ranks]
                ranks[entity["id"]] = max(candidate_sources, default=0)

    dimensions: dict[str, dict[str, float]] = {}
    ordered_entities = {entity_id for step in ir["steps"] for entity_id in step["entity_ids"]}
    for entity in entities:
        label_width = node_w - (76 if entity["id"] in ordered_entities else 28)
        lines = wrap_text(entity["label"], max(8.0, label_width / 10.0))
        attr = attrs_text(entity.get("attributes", {}))
        if attr:
            lines += wrap_text(attr, max(8.0, (node_w - 28) / 9.0))[:2]
        height = max(float(entity.get("height", 0)), 62 + 20 * len(lines))
        dimensions[entity["id"]] = {"w": float(entity.get("width", node_w)), "h": height}

    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for entity in entities:
        groups[ranks[entity["id"]]].append(entity)
    n_ranks = max(groups, default=0) + 1
    auto_width = 2 * margin + n_ranks * node_w + max(0, n_ranks - 1) * gap
    if orientation == "vertical":
        auto_width = 2 * margin + max((sum(dimensions[e["id"]]["w"] for e in group) + row_gap * (len(group) - 1) for group in groups.values()), default=node_w)
    width = float(canvas.get("width", max(960, auto_width)))
    if width < auto_width and not bool(canvas.get("strict_size", False)):
        warnings.append(f"Canvas width expanded from {width:g} to {auto_width:g} to prevent node overlap")
        width = auto_width
    manual_height = canvas.get("height")

    rank_y: dict[int, float] = {}
    if orientation == "vertical":
        cursor_y = title_height
        for rank in sorted(groups):
            rank_y[rank] = cursor_y
            cursor_y += max(dimensions[e["id"]]["h"] for e in groups[rank]) + gap
    for rank, group in groups.items():
        x = margin + rank * (node_w + gap)
        if n_ranks > 1 and orientation == "horizontal":
            x = margin + rank * ((width - 2 * margin - node_w) / max(1, n_ranks - 1))
        cursor_y = title_height
        cursor_x = margin
        for row, entity in enumerate(group):
            dim = dimensions[entity["id"]]
            explicit_x = entity.get("x")
            explicit_y = entity.get("y")
            if orientation == "vertical":
                px = cursor_x
                py = rank_y[rank]
                cursor_x += dim["w"] + row_gap
            else:
                px = x
                py = cursor_y
                cursor_y += dim["h"] + row_gap
            dim["x"] = float(explicit_x) if isinstance(explicit_x, (int, float)) else px
            dim["y"] = float(explicit_y) if isinstance(explicit_y, (int, float)) else py

    content_bottom = max((d["y"] + d["h"] for d in dimensions.values()), default=title_height + 100)
    feedback_depth = 0.0
    for relation in ir["relations"]:
        if relation["source"] not in dimensions or relation["target"] not in dimensions:
            continue
        a, b = dimensions[relation["source"]], dimensions[relation["target"]]
        if relation["kind"] == "return" or b["x"] < a["x"]:
            feedback_depth = max(feedback_depth, max(a["y"] + a["h"], b["y"] + b["h"]) + 64 + min(60, abs(b["x"] - a["x"]) * 0.03))
    source_lines = max(1, math.ceil(len(ir["sources"]) / 4))
    legend_rows = legend_row_count(ir, width)
    auto_height = max(content_bottom + 134 + 24 * (legend_rows - 1) + 22 * source_lines, feedback_depth + 154 + 24 * (legend_rows - 1))
    height = float(manual_height) if isinstance(manual_height, (int, float)) else auto_height
    for entity in entities:
        dim = dimensions[entity["id"]]
        if dim["x"] < 0 or dim["y"] < 0 or dim["x"] + dim["w"] > width or dim["y"] + dim["h"] > height:
            layout_errors.append(f"Canvas overflow: {entity['id']}")
    ids = [e["id"] for e in entities]
    for i, left_id in enumerate(ids):
        for right_id in ids[i + 1:]:
            a, b = dimensions[left_id], dimensions[right_id]
            overlap_w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            overlap_h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if overlap_w > 1 and overlap_h > 1:
                layout_errors.append(f"Node overlap: {left_id} / {right_id}")
    return dimensions, width, height, warnings, layout_errors


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def legend_row_count(ir: dict[str, Any], width: float) -> int:
    x, rows = 64.0, 1
    entries = [("entity", kind if kind in ENTITY_COLORS else f"{kind} (fallback)") for kind in sorted({e["kind"] for e in ir["entities"]})]
    entries += [("relation", kind) for kind in sorted({r["kind"] for r in ir["relations"]})]
    for category, label in entries:
        entry_width = (33 if category == "entity" else 54) + sum(char_units(c) for c in label) * 6
        if x > 64 and x + entry_width > width - 64:
            rows += 1
            x = 64.0
        x += entry_width
    return rows


def text_font(value: Any) -> str:
    """Cairo does not consistently fall back across family lists; select explicitly."""
    return FONT_FAMILY if any(unicodedata.east_asian_width(c) in {"W", "F"} for c in str(value)) else LATIN_FONT_FAMILY


def source_badges(entity: dict[str, Any]) -> str:
    return ",".join(dict.fromkeys(ref["source_id"] for ref in entity.get("source_refs", [])))


def render_svg(ir: dict[str, Any], ir_hash: str) -> tuple[str, dict[str, Any]]:
    pos, width, height, layout_warnings, layout_errors = compute_layout(ir)
    node_ids = {e["id"]: safe_id(e["id"]) for e in ir["entities"]}
    seen_safe = defaultdict(int)
    for entity in ir["entities"]:
        base = node_ids[entity["id"]]
        seen_safe[base] += 1
        if seen_safe[base] > 1:
            node_ids[entity["id"]] = f"{base}-{seen_safe[base]}"
    order_by_entity: dict[str, Any] = {}
    for step in sorted(ir["steps"], key=lambda x: (x["order"], x["id"])):
        for entity_id in step["entity_ids"]:
            order_by_entity[entity_id] = step["order"]

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" viewBox="0 0 {width:g} {height:g}" role="img" aria-labelledby="diagram-title diagram-desc">',
        '<title id="diagram-title">' + esc(ir["title"]) + '</title>',
        '<desc id="diagram-desc">Source-bound editable scientific diagram. All entity and relation identifiers are preserved.</desc>',
        '<metadata id="diagram-provenance">' + esc(json.dumps({
            "schema_version": ir["schema_version"], "case_id": ir["case_id"],
            "generator_version": VERSION, "ir_sha256": ir_hash,
        }, ensure_ascii=False)) + '</metadata>',
        '<defs>',
    ]
    for kind, color in RELATION_COLORS.items():
        out.append(f'<marker id="arrow-{kind}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="{color}"/></marker>')
    out += ['</defs>', f'<rect id="background" x="0" y="0" width="{width:g}" height="{height:g}" fill="#FFFFFF"/>']
    out.append('<g id="layer-title" font-family="' + FONT_FAMILY + '">')
    out.append(f'<text id="title" x="64" y="48" font-size="26" font-weight="700" fill="#17242D">{esc(ir["title"])}</text>')
    if ir["subtitle"]:
        out.append(f'<text id="subtitle" x="64" y="77" font-size="14" fill="#53616B">{esc(ir["subtitle"])}</text>')
    out.append('</g>')

    out.append('<g id="layer-stages" font-family="' + FONT_FAMILY + '">')
    for stage in ir["stages"]:
        members = [pos[x] for x in stage["entity_ids"] if x in pos]
        if not members:
            continue
        x = min(p["x"] for p in members) - 18
        y = min(p["y"] for p in members) - 38
        x2 = max(p["x"] + p["w"] for p in members) + 18
        y2 = max(p["y"] + p["h"] for p in members) + 18
        out.append(f'<g id="stage-{safe_id(stage["id"])}" data-stage-id="{esc(stage["id"])}">')
        out.append(f'<rect x="{x:g}" y="{y:g}" width="{x2-x:g}" height="{y2-y:g}" rx="14" fill="#F6F8FA" stroke="#CBD3D9" stroke-dasharray="5 4"/>')
        out.append(f'<text x="{x+12:g}" y="{y+23:g}" font-size="15" font-weight="700" fill="#53616B">{esc(stage["label"])}</text>')
        out.append('</g>')
    out.append('</g>')

    out.append('<g id="layer-relations" font-family="' + FONT_FAMILY + '">')
    for relation in ir["relations"]:
        if relation["source"] not in pos or relation["target"] not in pos:
            continue
        a, b = pos[relation["source"]], pos[relation["target"]]
        same_position = abs(a["x"] - b["x"]) < 1 and abs(a["y"] - b["y"]) < 1
        vertical_forward = abs((a["x"] + a["w"] / 2) - (b["x"] + b["w"] / 2)) < 1 and b["y"] > a["y"] and relation["kind"] not in {"return", "information"}
        if vertical_forward:
            x1, y1 = a["x"] + a["w"] / 2, a["y"] + a["h"]
            x2, y2 = b["x"] + b["w"] / 2, b["y"]
            d = f"M {x1:g} {y1:g} L {x2:g} {y2:g}"
            label_x, label_y = x1 + 48, (y1 + y2) / 2
        elif (relation["kind"] == "return" or b["x"] < a["x"]) and not same_position:
            x1, y1 = a["x"], a["y"] + a["h"] / 2
            x2, y2 = b["x"] + b["w"], b["y"] + b["h"] / 2
            depth = max(a["y"] + a["h"], b["y"] + b["h"]) + 64 + min(60, abs(b["x"] - a["x"]) * 0.03)
            d = f"M {x1:g} {y1:g} C {x1-70:g} {y1:g}, {x1-70:g} {depth:g}, {x1:g} {depth:g} L {x2:g} {depth:g} C {x2+70:g} {depth:g}, {x2+70:g} {y2:g}, {x2:g} {y2:g}"
            label_x, label_y = (x1 + x2) / 2, depth - 3
        elif same_position:
            x1, y1 = a["x"] + a["w"], a["y"] + a["h"] / 2
            d = f"M {x1:g} {y1:g} C {x1+90:g} {y1-65:g}, {x1+90:g} {y1+65:g}, {x1:g} {y1:g}"
            label_x, label_y = x1 + 72, y1 - 50
        else:
            x1, y1 = a["x"] + a["w"], a["y"] + a["h"] / 2
            x2, y2 = b["x"], b["y"] + b["h"] / 2
            delta = max(35, (x2 - x1) * 0.45)
            d = f"M {x1:g} {y1:g} C {x1+delta:g} {y1:g}, {x2-delta:g} {y2:g}, {x2:g} {y2:g}"
            label_x, label_y = (x1 + x2) / 2, (y1 + y2) / 2 - 9
        kind = relation["kind"] if relation["kind"] in RELATION_COLORS else "other"
        color = RELATION_COLORS[kind]
        dash = "7 5" if kind in {"information", "dependency"} else ("3 4" if relation.get("uncertain") else "none")
        dash_attr = f' stroke-dasharray="{dash}"' if dash != "none" else ""
        marker_start = f' marker-start="url(#arrow-{kind})"' if relation["bidirectional"] else ""
        out.append(f'<g id="relation-{safe_id(relation["id"])}" data-relation-id="{esc(relation["id"])}" data-source="{esc(relation["source"])}" data-target="{esc(relation["target"])}">')
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.2"{dash_attr} marker-end="url(#arrow-{kind})"{marker_start}/>')
        if relation["label"]:
            label_lines = wrap_text(relation["label"], 28)
            text = " / ".join(label_lines[:2])
            label_w = min(300, max(66, sum(char_units(c) for c in text) * 7 + 20))
            out.append(f'<rect x="{label_x-label_w/2:g}" y="{label_y-14:g}" width="{label_w:g}" height="24" rx="4" fill="#FFFFFF" opacity="0.94"/>')
            out.append(f'<text x="{label_x:g}" y="{label_y+4:g}" text-anchor="middle" font-family="{text_font(text)}" font-size="12" fill="{color}">{esc(text)}</text>')
        out.append('</g>')
    out.append('</g>')

    out.append('<g id="layer-entities" font-family="' + FONT_FAMILY + '">')
    for entity in ir["entities"]:
        p = pos[entity["id"]]
        kind = entity["kind"] if entity["kind"] in ENTITY_COLORS else "other"
        fill, stroke = ENTITY_COLORS[kind]
        dash = ' stroke-dasharray="6 4"' if entity.get("uncertain") else ""
        out.append(f'<g id="entity-{node_ids[entity["id"]]}" data-entity-id="{esc(entity["id"])}" data-kind="{esc(entity["kind"])}">')
        out.append(f'<rect x="{p["x"]:g}" y="{p["y"]:g}" width="{p["w"]:g}" height="{p["h"]:g}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.8"{dash}/>')
        if entity["id"] in order_by_entity:
            out.append(f'<circle cx="{p["x"]+20:g}" cy="{p["y"]+20:g}" r="14" fill="{stroke}"/>')
            out.append(f'<text x="{p["x"]+20:g}" y="{p["y"]+25:g}" text-anchor="middle" font-size="13" font-weight="700" fill="#FFFFFF">{esc(order_by_entity[entity["id"]])}</text>')
        has_order = entity["id"] in order_by_entity
        label_lines = wrap_text(entity["label"], max(8.0, (p["w"] - (76 if has_order else 28)) / 10.0))
        label_x = p["x"] + p["w"] / 2 + (14 if has_order else 0)
        text_y = p["y"] + 31
        out.append(f'<text id="label-{node_ids[entity["id"]]}" x="{label_x:g}" y="{text_y:g}" text-anchor="middle" font-size="18" font-weight="600" fill="#17242D">')
        for line_no, line in enumerate(label_lines):
            out.append(f'<tspan x="{label_x:g}" dy="{0 if line_no == 0 else 22:g}">{esc(line)}</tspan>')
        out.append('</text>')
        attr = attrs_text(entity.get("attributes", {}))
        cursor_y = text_y + 22 * max(0, len(label_lines) - 1) + 24
        if attr:
            attr_lines = wrap_text(attr, max(8.0, (p["w"] - 28) / 9.0))[:2]
            out.append(f'<text x="{p["x"]+p["w"]/2:g}" y="{cursor_y:g}" text-anchor="middle" font-family="{text_font(attr)}" font-size="13" fill="#46545E">')
            for line_no, line in enumerate(attr_lines):
                out.append(f'<tspan x="{p["x"]+p["w"]/2:g}" dy="{0 if line_no == 0 else 18:g}">{esc(line)}</tspan>')
            out.append('</text>')
            cursor_y += 18 * len(attr_lines)
        badges = source_badges(entity)
        if badges:
            out.append(f'<text x="{p["x"]+p["w"]/2:g}" y="{p["y"]+p["h"]-12:g}" text-anchor="middle" font-size="11" fill="{stroke}">Sources: {esc(badges)}</text>')
        out.append('</g>')
    out.append('</g>')

    legend_rows = legend_row_count(ir, width)
    legend_y = height - 94 - 24 * (legend_rows - 1)
    out.append(f'<g id="layer-legend" font-family="{FONT_FAMILY}">')
    out.append(f'<line x1="64" y1="{legend_y:g}" x2="{width-64:g}" y2="{legend_y:g}" stroke="#D8DEE3"/>')
    x = 64.0
    row = 0
    for kind in sorted({e["kind"] for e in ir["entities"]}):
        style = ENTITY_COLORS.get(kind, ENTITY_COLORS["other"])
        label = kind if kind in ENTITY_COLORS else f"{kind} (fallback)"
        entry_width = 33 + sum(char_units(c) for c in label) * 6
        if x > 64 and x + entry_width > width - 64:
            row, x = row + 1, 64.0
        y = legend_y + 24 * row
        out.append(f'<rect x="{x:g}" y="{y+16:g}" width="17" height="13" rx="3" fill="{style[0]}" stroke="{style[1]}"/>')
        out.append(f'<text x="{x+23:g}" y="{y+28:g}" font-size="11" fill="#46545E">{esc(label)}</text>')
        x += entry_width
    for kind in sorted({r["kind"] for r in ir["relations"]}):
        normalized = kind if kind in RELATION_COLORS else "other"
        color = RELATION_COLORS[normalized]
        entry_width = 54 + sum(char_units(c) for c in kind) * 6
        if x > 64 and x + entry_width > width - 64:
            row, x = row + 1, 64.0
        y = legend_y + 24 * row
        out.append(f'<path d="M {x:g} {y+23:g} L {x+27:g} {y+23:g}" stroke="{color}" stroke-width="2" marker-end="url(#arrow-{normalized})"/>')
        out.append(f'<text x="{x+34:g}" y="{y+28:g}" font-size="11" fill="#46545E">{esc(kind)}</text>')
        x += entry_width
    out.append('</g>')

    out.append(f'<g id="layer-footnotes" font-family="{FONT_FAMILY}">')
    footer = f"case_id: {ir['case_id']} | IR SHA-256: {ir_hash[:16]}"
    if ir["uncertainties"]:
        footer += f" | Declared uncertainties: {len(ir['uncertainties'])} (see source_map.json)"
    out.append(f'<text x="64" y="{height-42:g}" font-size="10.5" fill="#68747C">{esc(footer)}</text>')
    source_text = " | ".join(f"{s['source_id']}: {s.get('path') or s.get('locator') or s.get('version') or 'source record'}" for s in ir["sources"])
    for i, line in enumerate(wrap_text(source_text, max(60, (width - 128) / 6.2))[:2]):
        out.append(f'<text x="64" y="{height-24+i*12:g}" font-size="9.5" fill="#68747C">{esc(line)}</text>')
    out.append('</g></svg>')
    audit = {"positions": pos, "width": width, "height": height, "layout_warnings": layout_warnings, "layout_errors": layout_errors}
    return "\n".join(out) + "\n", audit


def render_chart_svg(ir: dict[str, Any], ir_hash: str) -> tuple[str, dict[str, Any]]:
    width = float(ir["canvas"].get("width", 1200))
    height = float(ir["canvas"].get("height", 720))
    left, right, top, bottom = 112.0, 48.0, 112.0, 156.0
    plot_w, plot_h = width - left - right, height - top - bottom
    if plot_w < 200 or plot_h < 160:
        raise DiagramError("Chart canvas is too small for axes, labels, sources and legend")
    series = ir["series"]
    is_line = ir["diagram_type"] == "line_chart"
    palette = ["#245B8A", "#C94F32", "#237A57", "#735092", "#9B5D00", "#16707B", "#A23B3B", "#4D5560"]
    all_y = [p["y"] for s in series for p in s["data"]]
    if not all_y:
        raise DiagramError("Chart requires at least one actual source data point")
    axes = ir["axes"]

    def nice_axis(lower: float, upper: float, intervals: int = 5) -> tuple[float, float, list[float]]:
        raw_step = (upper - lower) / intervals
        magnitude = 10 ** math.floor(math.log10(raw_step)) if raw_step > 0 else 1.0
        residual = raw_step / magnitude
        multiplier = next((x for x in (1, 2, 2.5, 5, 10) if residual <= x), 10)
        step = multiplier * magnitude
        lo, hi = math.floor(lower / step) * step, math.ceil(upper / step) * step
        count = int(round((hi - lo) / step))
        return lo, hi, [lo + i * step for i in range(count + 1)]

    y_min = float(axes.get("y_min", min(0.0, min(all_y)) if not is_line else min(all_y)))
    y_max = float(axes.get("y_max", max(all_y)))
    if "y_min" not in axes and not is_line:
        y_min = min(0.0, y_min)
    if "y_max" not in axes and not is_line:
        y_max = max(0.0, y_max)
    if y_max <= y_min:
        delta = max(1.0, abs(y_max) * 0.1)
        y_min, y_max = y_min - delta / 2, y_max + delta / 2
    if "y_min" not in axes:
        y_min -= (y_max - y_min) * 0.06
    if "y_max" not in axes:
        y_max += (y_max - y_min) * 0.06
    y_ticks = [y_min + (y_max - y_min) * i / 5 for i in range(6)]
    if "y_min" not in axes and "y_max" not in axes:
        y_min, y_max, y_ticks = nice_axis(y_min, y_max)

    categories: list[str] = []
    for s in series:
        for point in s["data"]:
            if not is_line and str(point["x"]) not in categories:
                categories.append(str(point["x"]))
    all_x = [float(p["x"]) for s in series for p in s["data"]] if is_line else []
    x_min = float(axes.get("x_min", min(all_x) if all_x else 0))
    x_max = float(axes.get("x_max", max(all_x) if all_x else 1))
    if x_max <= x_min:
        x_min, x_max = x_min - 0.5, x_max + 0.5
    x_ticks = [x_min + (x_max - x_min) * i / 5 for i in range(6)]
    if is_line and "x_min" not in axes and "x_max" not in axes:
        x_min, x_max, x_ticks = nice_axis(x_min, x_max)

    def y_pos(value: float) -> float:
        return top + (y_max - value) / (y_max - y_min) * plot_h

    def x_pos(value: float) -> float:
        return left + (value - x_min) / (x_max - x_min) * plot_w

    def category_center(index: int) -> float:
        return left + (index + 0.5) / max(1, len(categories)) * plot_w

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" viewBox="0 0 {width:g} {height:g}" role="img" aria-labelledby="chart-title chart-desc">',
        f'<title id="chart-title">{esc(ir["title"])}</title>',
        '<desc id="chart-desc">Editable chart generated only from declared source data. No interpolation or fitting.</desc>',
        f'<metadata id="chart-provenance">{esc(json.dumps({"case_id": ir["case_id"], "ir_sha256": ir_hash, "generator_version": VERSION, "data_transformation": "direct source points only"}, ensure_ascii=False))}</metadata>',
        f'<rect id="background" x="0" y="0" width="{width:g}" height="{height:g}" fill="#FFFFFF"/>',
        f'<g id="layer-title" font-family="{FONT_FAMILY}"><text x="64" y="50" font-size="25" font-weight="700" fill="#17242D">{esc(ir["title"])}</text>',
        f'<text x="64" y="77" font-size="13" fill="#53616B">Direct source data; no interpolation, fitting or smoothing</text></g>',
        f'<g id="layer-axes" font-family="{LATIN_FONT_FAMILY}">',
    ]
    for value in y_ticks:
        y = y_pos(value)
        out.append(f'<line x1="{left:g}" y1="{y:g}" x2="{width-right:g}" y2="{y:g}" stroke="#E3E8EC"/>')
        out.append(f'<text x="{left-12:g}" y="{y+4:g}" text-anchor="end" font-size="12" fill="#53616B">{esc(f"{value:.6g}")}</text>')
    out += [
        f'<line x1="{left:g}" y1="{top:g}" x2="{left:g}" y2="{height-bottom:g}" stroke="#53616B" stroke-width="1.4"/>',
        f'<line x1="{left:g}" y1="{height-bottom:g}" x2="{width-right:g}" y2="{height-bottom:g}" stroke="#53616B" stroke-width="1.4"/>',
    ]
    if is_line:
        for value in x_ticks:
            x = x_pos(value)
            out.append(f'<line x1="{x:g}" y1="{height-bottom:g}" x2="{x:g}" y2="{height-bottom+6:g}" stroke="#53616B"/>')
            out.append(f'<text x="{x:g}" y="{height-bottom+24:g}" text-anchor="middle" font-size="12" fill="#53616B">{esc(f"{value:.6g}")}</text>')
    else:
        for index, category in enumerate(categories):
            x = category_center(index)
            out.append(f'<text x="{x:g}" y="{height-bottom+24:g}" text-anchor="middle" font-size="12" fill="#53616B">{esc(category)}</text>')
    x_label = str(axes.get("x_label", "x"))
    y_label = str(axes.get("y_label", "y"))
    out.append(f'<text x="{left+plot_w/2:g}" y="{height-bottom+54:g}" text-anchor="middle" font-family="{text_font(x_label)}" font-size="15" fill="#17242D">{esc(x_label)}</text>')
    out.append(f'<text x="34" y="{top+plot_h/2:g}" text-anchor="middle" font-family="{text_font(y_label)}" font-size="15" fill="#17242D" transform="rotate(-90 34 {top+plot_h/2:g})">{esc(y_label)}</text></g>')

    out.append(f'<g id="layer-data-series" font-family="{FONT_FAMILY}">')
    for s_index, entry in enumerate(series):
        color = str(entry.get("color") or palette[s_index % len(palette)])
        points = entry["data"]
        out.append(f'<g id="series-{safe_id(entry["id"])}" data-series-id="{esc(entry["id"])}">')
        if is_line:
            coords = " ".join(f"{x_pos(float(p['x'])):g},{y_pos(p['y']):g}" for p in points)
            out.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2.5"/>')
            for p_index, point in enumerate(points):
                x, y = x_pos(float(point["x"])), y_pos(point["y"])
                out.append(f'<circle id="series-{safe_id(entry["id"])}-point-{p_index+1}" data-source-row="{point["source_row"]}" data-x="{point["x"]}" data-y="{point["y"]}" cx="{x:g}" cy="{y:g}" r="4" fill="#FFFFFF" stroke="{color}" stroke-width="2"/>')
        else:
            band = plot_w / max(1, len(categories))
            bar_w = band * 0.72 / max(1, len(series))
            zero_y = y_pos(min(y_max, max(y_min, 0.0)))
            for point in points:
                category_index = categories.index(str(point["x"]))
                x = left + category_index * band + band * 0.14 + s_index * bar_w
                y = y_pos(point["y"])
                rect_y, rect_h = min(y, zero_y), abs(zero_y - y)
                out.append(f'<rect id="series-{safe_id(entry["id"])}-category-{safe_id(point["x"])}" data-source-row="{point["source_row"]}" data-x="{esc(point["x"])}" data-y="{point["y"]}" x="{x:g}" y="{rect_y:g}" width="{bar_w:g}" height="{rect_h:g}" fill="{color}" opacity="0.88"/>')
        out.append('</g>')
    out.append('</g>')

    legend_y = height - 76
    out.append(f'<g id="layer-legend" font-family="{FONT_FAMILY}">')
    x = left
    for s_index, entry in enumerate(series):
        color = str(entry.get("color") or palette[s_index % len(palette)])
        source_ids = ",".join(dict.fromkeys(ref["source_id"] for ref in entry["source_refs"]))
        label = f"{entry['label']} [{source_ids}]"
        entry_width = 52 + sum(char_units(c) for c in label) * 7
        if x + entry_width > width - right:
            legend_y += 22
            x = left
        out.append(f'<line x1="{x:g}" y1="{legend_y:g}" x2="{x+26:g}" y2="{legend_y:g}" stroke="{color}" stroke-width="3"/>')
        out.append(f'<text x="{x+34:g}" y="{legend_y+5:g}" font-size="13" fill="#46545E">{esc(label)}</text>')
        x += entry_width
    out.append('</g>')
    footer = f"case_id: {ir['case_id']} | IR SHA-256: {ir_hash[:16]} | Actual points: {sum(len(s['data']) for s in series)}"
    out.append(f'<g id="layer-footnotes" font-family="{LATIN_FONT_FAMILY}"><text x="64" y="{height-20:g}" font-size="10.5" fill="#68747C">{esc(footer)}</text></g></svg>')
    audit = {"width": width, "height": height, "positions": {}, "layout_warnings": [], "layout_errors": [], "chart": {"type": ir["diagram_type"], "series": len(series), "actual_points": sum(len(s['data']) for s in series), "interpolation": False, "fitting": False}}
    return "\n".join(out) + "\n", audit


def resolve_source_path(path_text: str, case_path: Path) -> Path:
    path = Path(path_text)
    candidates = [path] if path.is_absolute() else [Path("/input") / path, case_path.parent / path, path]
    existing = next((x.resolve() for x in candidates if x.is_file()), None)
    if not existing:
        raise DiagramError(f"Base/source file not found: {path_text}")
    return existing


def svg_length(value: str | None, fallback: float) -> float:
    if not value:
        return fallback
    match = re.fullmatch(r"\s*([0-9.]+)\s*(px|pt|mm|cm|in)?\s*", value)
    if not match:
        return fallback
    number = float(match.group(1))
    factor = {None: 1.0, "px": 1.0, "pt": 96 / 72, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96.0}[match.group(2)]
    return number * factor


def apply_source_preserving_edit(ir: dict[str, Any], ir_hash: str, case_path: Path) -> tuple[str, dict[str, Any]]:
    edit = ir["edit"]
    base_svg = resolve_source_path(str(edit.get("base_svg", "")), case_path)
    original_hash = sha256_file(base_svg)
    try:
        root = ET.parse(base_svg).getroot()
    except (ET.ParseError, OSError) as exc:
        raise DiagramError(f"Cannot parse base SVG {base_svg}: {exc}") from exc
    if root.tag.split("}")[-1] != "svg":
        raise DiagramError(f"Base file is not SVG: {base_svg}")
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    by_id = {element.attrib.get("id"): element for element in root.iter() if element.attrib.get("id")}
    parent = {child: node for node in root.iter() for child in node}
    changes = []
    allowed_attributes = {"fill", "stroke", "stroke-width", "opacity", "font-size", "font-family", "x", "y", "x1", "x2", "y1", "y2", "d", "transform", "width", "height"}
    for index, operation in enumerate(as_list(edit.get("operations"))):
        if not isinstance(operation, dict):
            continue
        op = str(operation.get("op", ""))
        target_id = str(operation.get("target_id", ""))
        target = by_id.get(target_id)
        if target is None:
            raise DiagramError(f"Edit operation {index + 1}: target id not found: {target_id}")
        if op == "replace_text":
            previous = "".join(target.itertext()).strip()
            expected = operation.get("old_text")
            if expected is not None and previous != str(expected):
                raise DiagramError(f"Edit operation {index + 1}: old_text mismatch for {target_id}: {previous!r}")
            for child in list(target):
                target.remove(child)
            target.text = str(operation.get("new_text", ""))
            changes.append({"op": op, "target_id": target_id, "old_text": previous, "new_text": target.text, "source_refs": operation.get("source_refs", [])})
        elif op == "set_attribute":
            attribute = str(operation.get("attribute", ""))
            if attribute not in allowed_attributes:
                raise DiagramError(f"Edit operation {index + 1}: attribute is not allowed: {attribute}")
            previous = target.attrib.get(attribute)
            target.set(attribute, str(operation.get("value", "")))
            changes.append({"op": op, "target_id": target_id, "attribute": attribute, "old_value": previous, "new_value": target.attrib[attribute], "source_refs": operation.get("source_refs", [])})
        elif op == "move_element":
            dx, dy = float(operation.get("dx", 0)), float(operation.get("dy", 0))
            previous = target.attrib.get("transform", "")
            transform = f"{previous} translate({dx:g} {dy:g})".strip()
            target.set("transform", transform)
            changes.append({"op": op, "target_id": target_id, "old_transform": previous, "new_transform": transform, "source_refs": operation.get("source_refs", [])})
        elif op == "remove_element":
            parent[target].remove(target)
            changes.append({"op": op, "target_id": target_id, "source_refs": operation.get("source_refs", [])})
        else:
            raise DiagramError(f"Edit operation {index + 1}: unsupported op: {op or 'missing'}")
    metadata = ET.Element("{http://www.w3.org/2000/svg}metadata", {"id": "source-preserving-edit-provenance"})
    metadata.text = json.dumps({"case_id": ir["case_id"], "ir_sha256": ir_hash, "base_svg_sha256": original_hash}, ensure_ascii=False)
    root.insert(0, metadata)
    text = ET.tostring(root, encoding="unicode", xml_declaration=False) + "\n"
    view_box = [float(x) for x in root.attrib.get("viewBox", "0 0 0 0").replace(",", " ").split()]
    fallback_w = view_box[2] if len(view_box) == 4 else 960.0
    fallback_h = view_box[3] if len(view_box) == 4 else 540.0
    width = svg_length(root.attrib.get("width"), fallback_w)
    height = svg_length(root.attrib.get("height"), fallback_h)
    audit = {
        "width": width, "height": height, "positions": {}, "layout_warnings": [], "layout_errors": [],
        "edit_audit": {"mode": "source_preserving_svg_edit", "base_svg": str(base_svg), "base_svg_sha256": original_hash, "edited_svg_sha256": sha256_bytes(text.encode("utf-8")), "operations": changes, "unrelated_elements_intentionally_preserved": True},
    }
    return text, audit


def run_command(command: list[str], timeout: int = 120) -> dict[str, Any]:
    try:
        completed = subprocess.run(command, text=True, capture_output=True, timeout=timeout, check=False)
        return {
            "command": command,
            "returncode": completed.returncode,
            "stdout": completed.stdout[-6000:],
            "stderr": completed.stderr[-6000:],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": command, "returncode": -1, "stdout": "", "stderr": str(exc)}


def select_engine(requested: str) -> str:
    if requested != "auto":
        return requested
    if importlib.util.find_spec("cairosvg"):
        return "cairosvg"
    if shutil.which("inkscape"):
        return "inkscape"
    if shutil.which("rsvg-convert"):
        return "rsvg-convert"
    if shutil.which("convert"):
        return "convert"
    return "none"


def export_diagram(svg: Path, png: Path, pdf: Path, width: float, height: float, dpi: int, requested: str) -> dict[str, Any]:
    engine = select_engine(requested)
    record: dict[str, Any] = {"requested_engine": requested, "selected_engine": engine, "png": {}, "pdf": {}, "commands_or_calls": []}
    pixel_width = max(1, round(width * dpi / 96))
    pixel_height = max(1, round(height * dpi / 96))
    record["requested_dpi"] = dpi
    record["expected_png_pixels"] = [pixel_width, pixel_height]

    if engine == "cairosvg":
        try:
            import cairosvg  # type: ignore
            record["engine_version"] = getattr(cairosvg, "__version__", "unknown")
            cairosvg.svg2png(url=str(svg), write_to=str(png), output_width=pixel_width, output_height=pixel_height)
            record["png"] = {"status": "written", "vector_source": True}
            record["commands_or_calls"].append("cairosvg.svg2png")
        except Exception as exc:  # external renderer errors must be retained
            record["png"] = {"status": "failed", "error": str(exc)}
        try:
            cairosvg.svg2pdf(url=str(svg), write_to=str(pdf))
            record["pdf"] = {"status": "written", "vector_pdf": True}
            record["commands_or_calls"].append("cairosvg.svg2pdf")
        except Exception as exc:
            record["pdf"] = {"status": "failed", "error": str(exc)}
    elif engine in {"inkscape", "rsvg-convert"}:
        executable = shutil.which(engine)
        if not executable:
            return record | {"error": f"Requested renderer is not installed: {engine}"}
        if engine == "inkscape":
            png_cmd = [executable, str(svg), "--export-type=png", f"--export-filename={png}", f"--export-dpi={dpi}"]
            pdf_cmd = [executable, str(svg), "--export-type=pdf", f"--export-filename={pdf}"]
        else:
            png_cmd = [executable, "-f", "png", "-w", str(pixel_width), "-h", str(pixel_height), "-o", str(png), str(svg)]
            pdf_cmd = [executable, "-f", "pdf", "-o", str(pdf), str(svg)]
        png_run, pdf_run = run_command(png_cmd), run_command(pdf_cmd)
        record["commands_or_calls"] += [png_run, pdf_run]
        record["png"] = {"status": "written" if png_run["returncode"] == 0 else "failed", "vector_source": True}
        record["pdf"] = {"status": "written" if pdf_run["returncode"] == 0 else "failed", "vector_pdf": True}
    elif engine == "convert":
        executable = shutil.which("convert")
        command = [executable or "convert", f"MSVG:{svg}", "-resize", f"{pixel_width}x{pixel_height}!", f"PNG32:{png}"]
        result = run_command(command)
        record["commands_or_calls"].append(result)
        record["png"] = {"status": "written" if result["returncode"] == 0 else "failed", "vector_source": True, "renderer": "ImageMagick MSVG"}
        record["pdf"] = {"status": "not_attempted", "reason": "No vector PDF renderer was found; a raster PDF was not substituted"}
    else:
        record["png"] = {"status": "not_attempted", "reason": "No supported renderer found"}
        record["pdf"] = {"status": "not_attempted", "reason": "No supported renderer found"}
    return record


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise DiagramError("Not a valid PNG with an IHDR header")
    return struct.unpack(">II", data[16:24])


def font_diagnostics() -> dict[str, Any]:
    result: dict[str, Any] = {"requested_family": FONT_FAMILY, "checks": []}
    if not shutil.which("fc-match"):
        return result | {"status": "not_checked", "reason": "fontconfig fc-match unavailable"}
    for label, pattern in [("latin", "DejaVu Sans"), ("cjk_representative", "Noto Sans CJK SC:charset=4e2d"), ("greek_representative", "DejaVu Sans:charset=03b1"), ("superscript_minus", "DejaVu Sans:charset=207b")]:
        run = run_command(["fc-match", "-f", "%{family}|%{file}\n", pattern])
        result["checks"].append({"character_group": label, **run})
    result["status"] = "checked" if all(x["returncode"] == 0 for x in result["checks"]) else "partial"
    return result


def validate_exports(svg: Path, png: Path, pdf: Path, record: dict[str, Any], output_dir: Path) -> list[dict[str, Any]]:
    checks = []

    def add(check_id: str, passed: bool | None, evidence: Any) -> None:
        checks.append({"id": check_id, "status": "pass" if passed is True else ("not_checked" if passed is None else "fail"), "evidence": evidence})

    try:
        root = ET.parse(svg).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        images = root.findall(f".//{ns}image")
        add("svg_xml_parse", True, "SVG is well-formed XML")
        add("svg_no_embedded_raster", not images, f"image elements: {len(images)}")
        generated_groups = root.findall(f".//{ns}g[@id='layer-entities']/{ns}g")
        texts = root.findall(f".//{ns}text")
        identified_shapes = [x for x in root.iter() if x.attrib.get("id") and x.tag.split("}")[-1] in {"rect", "path", "circle", "ellipse", "polygon", "polyline", "line", "text"}]
        add("svg_editable_groups", bool(generated_groups or (texts and identified_shapes)), {"generated_entity_groups": len(generated_groups), "text_elements": len(texts), "identified_editable_elements": len(identified_shapes)})
    except Exception as exc:
        add("svg_xml_parse", False, str(exc))

    if png.exists():
        try:
            dims = list(png_dimensions(png))
            add("png_signature_and_dimensions", dims == record["expected_png_pixels"], {"actual": dims, "expected": record["expected_png_pixels"]})
        except Exception as exc:
            add("png_signature_and_dimensions", False, str(exc))
    else:
        add("png_signature_and_dimensions", False, record["png"])

    if pdf.exists():
        data = pdf.read_bytes()
        add("pdf_signature", data.startswith(b"%PDF-") and len(data) > 500, {"bytes": len(data)})
        if shutil.which("pdfinfo"):
            info = run_command(["pdfinfo", str(pdf)])
            add("pdfinfo_parse", info["returncode"] == 0, info)
        else:
            add("pdfinfo_parse", None, "pdfinfo unavailable")
        if shutil.which("pdffonts"):
            fonts = run_command(["pdffonts", str(pdf)])
            embedding = []
            for line in fonts["stdout"].splitlines()[2:]:
                match = re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
                if match:
                    embedding.append({"font_record": line, "embedded": match.group(1) == "yes", "subset": match.group(2) == "yes", "unicode": match.group(3) == "yes"})
            font_pass = fonts["returncode"] == 0 and bool(embedding) and all(x["embedded"] for x in embedding)
            add("pdf_font_inventory", font_pass if embedding else (None if fonts["returncode"] == 0 else False), fonts | {"parsed_embedding": embedding, "criterion": "Every listed font must be embedded; no-font PDFs require separate visual inspection"})
        else:
            add("pdf_font_inventory", None, "pdffonts unavailable")
        if shutil.which("pdftoppm"):
            target = output_dir / "pdf_render_check.png"
            render = run_command(["pdftoppm", "-singlefile", "-f", "1", "-r", "120", "-png", str(pdf), str(target.with_suffix(""))])
            add("pdf_real_render", render["returncode"] == 0 and target.exists(), render)
        else:
            add("pdf_real_render", None, "pdftoppm unavailable")
    else:
        add("pdf_signature", False, record["pdf"])
    return checks


def contract_field_names(contract: Any) -> list[str]:
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]))
        return names
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("fields"), list):
        return contract_field_names(contract["fields"])
    if isinstance(contract.get("properties"), dict):
        return [str(x) for x in contract["properties"]]
    return [str(x) for x in contract if isinstance(contract[x], (str, int, float, bool, list, dict)) and x not in {"description", "title", "schema_version"}]


def default_for_contract_field(name: str, standard: dict[str, Any]) -> Any:
    aliases = {
        "case_id": "case_id", "input_id": "case_id", "id": "case_id",
        "status": "status", "run_status": "status",
        "sources": "sources", "evidence": "sources", "source_records": "sources",
        "uncertainty": "uncertainties", "uncertainties": "uncertainties",
        "changes": "change_records", "change_records": "change_records", "modifications": "change_records",
        "outputs": "artifacts", "artifacts": "artifacts", "files": "artifacts",
        "main_result": "main_result", "result_summary": "main_result",
        "editable_source": "editable_source", "source_file": "editable_source",
        "errors": "errors", "warnings": "warnings",
    }
    if name in standard:
        return copy.deepcopy(standard[name])
    if name in aliases:
        return copy.deepcopy(standard.get(aliases[name]))
    return None


def make_result(case: dict[str, Any], ir: dict[str, Any], status: str, artifacts: list[dict[str, Any]], errors: list[str], warnings: list[str], checks: list[dict[str, Any]], visual_review: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
    result: dict[str, Any] = {}
    for key in ("result_template", "result"):
        if isinstance(case.get(key), dict):
            result.update(copy.deepcopy(case[key]))
    source_map = {s["source_id"]: s for s in ir["sources"]}
    standard = {
        "case_id": ir["case_id"],
        "status": status,
        "main_result": {"title": ir["title"], "diagram_type": ir["diagram_type"], "editable_and_exported": {"diagram.svg", "preview.png", "export.pdf"}.issubset({x.get("path") for x in artifacts})},
        "artifacts": artifacts,
        "editable_source": "diagram.svg" if Path("diagram.svg").name in {x.get("path") for x in artifacts} else None,
        "sources": list(source_map.values()),
        "uncertainties": ir["uncertainties"],
        "change_records": [{"action": "created_source_bound_render", "generator_version": VERSION, "original_inputs_overwritten": False}],
        "errors": errors,
        "warnings": warnings,
        "validation": checks,
        "visual_review": visual_review or {"status": "not_performed_by_script", "instruction": "Inspect preview.png and pdf_render_check.png; do not infer semantic or glyph correctness from export success."},
    }
    for key, value in standard.items():
        if key in {"sources", "uncertainties", "change_records", "errors", "warnings", "validation"} and key in result and isinstance(result[key], list):
            result[key] = result[key] + copy.deepcopy(value)
        else:
            result[key] = value
    fields = contract_field_names(case.get("output_contract"))
    coverage = []
    for name in fields:
        if name not in result:
            result[name] = default_for_contract_field(name, standard)
        coverage.append({"field": name, "present": name in result, "mapped": result.get(name) is not None})
    report = {"declared_fields": fields, "coverage": coverage, "unmapped_fields": [x["field"] for x in coverage if not x["mapped"]], "note": "Unknown contract fields are set to null, never fabricated. Agent must map them from actual evidence before final delivery."}
    result["contract_coverage"] = report
    return result, report


def artifact_record(path: Path, output_dir: Path, role: str, media_type: str) -> dict[str, Any]:
    return {"path": str(path.relative_to(output_dir)), "role": role, "media_type": media_type, "bytes": path.stat().st_size, "sha256": sha256_file(path)}


def write_chart_data_csv(path: Path, ir: dict[str, Any]) -> None:
    def safe(value: Any) -> Any:
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["case_id", "series_id", "series_label", "x", "y", "source_row", "source_ids"])
        for series in ir["series"]:
            ids = ";".join(dict.fromkeys(ref["source_id"] for ref in series["source_refs"]))
            for point in series["data"]:
                writer.writerow([safe(ir["case_id"]), safe(series["id"]), safe(series["label"]), safe(point["x"]), point["y"], point["source_row"], safe(ids)])


def source_manifest(ir: dict[str, Any], case_path: Path, task_path: Path | None) -> list[dict[str, Any]]:
    inventory = []
    for source in ir["sources"]:
        record = copy.deepcopy(source)
        path_text = source.get("path", "")
        if path_text:
            path = Path(path_text)
            candidates = [path]
            if not path.is_absolute():
                candidates = [Path("/input") / path, case_path.parent / path, path]
            existing = next((x for x in candidates if x.is_file()), None)
            if existing:
                record["resolved_path"] = str(existing)
                record["bytes"] = existing.stat().st_size
                record["sha256"] = sha256_file(existing)
            else:
                record["file_check"] = "not_resolved_read_locator_or_inline_source_record"
        inventory.append(record)
    for label, path in [("case.json", case_path), ("task.md", task_path)]:
        if path and path.is_file():
            inventory.append({"source_id": f"__input_{label}", "path": str(path), "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    return inventory


def extract_embedded_ir(case: dict[str, Any]) -> dict[str, Any] | None:
    for key in ("diagram_ir", "figure_ir"):
        if isinstance(case.get(key), dict):
            return case[key]
    if isinstance(case.get("entities"), list) or isinstance(case.get("nodes"), list):
        return case
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate source-bound IR, render editable SVG/PNG/PDF, and write auditable results.")
    parser.add_argument("--case", required=True, type=Path, help="Actual case.json")
    parser.add_argument("--task", type=Path, help="Actual task.md, included in input manifest")
    parser.add_argument("--ir", type=Path, help="Source-reviewed diagram_ir.json; otherwise case.diagram_ir/figure_ir is used")
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--renderer", choices=["auto", "cairosvg", "inkscape", "rsvg-convert", "convert", "none"], default="auto")
    parser.add_argument("--allow-missing-source-refs", action="store_true", help="Downgrade missing source references to warnings; use only for explicit incomplete drafts")
    parser.add_argument("--visual-review", type=Path, help="JSON written after actual inspection; copied into result.json without asserting review itself")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    args.work.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)

    try:
        case = load_json(args.case)
        if not isinstance(case, dict):
            raise DiagramError("case.json must contain an object")
        raw_ir = load_json(args.ir) if args.ir else extract_embedded_ir(case)
        if raw_ir is None:
            template = {
                "case_id": case.get("case_id", case.get("id", "case-not-identified")),
                "title": "TO BE FILLED FROM ACTUAL SOURCES",
                "diagram_type": "apparatus | workflow | technical_route",
                "sources": case.get("sources", []),
                "entities": [{"id": "replace-me", "label": "EVIDENCE REQUIRED", "kind": "unknown", "source_refs": [{"source_id": "S1", "locator": "page/section/paragraph"}]}],
                "relations": [],
                "steps": [], "stages": [], "uncertainties": [],
            }
            template_path = args.work / "diagram_ir.template.json"
            write_json(template_path, template)
            result = {"case_id": template["case_id"], "status": "input_required", "next_action": "Read actual sources and fill this template; do not render placeholder text.", "template": str(template_path), "errors": [], "uncertainties": []}
            write_json(args.out / "result.json", result)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2

        ir = normalize_ir(raw_ir, case)
        populate_chart_data(ir, args.case)
        ir_bytes = json.dumps(raw_ir, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ir_hash = sha256_bytes(ir_bytes)
        write_json(args.work / "diagram_ir.normalized.json", ir)
        issues = validate_ir(ir, strict_sources=not args.allow_missing_source_refs)
        errors = [x["message"] for x in issues if x["severity"] == "error"]
        warnings = [x["message"] for x in issues if x["severity"] == "warning"]
        inventory = source_manifest(ir, args.case, args.task)
        write_json(args.out / "input_manifest.json", inventory)
        write_json(args.out / "source_map.json", {k: ir[k] for k in ("schema_version", "case_id", "sources", "entities", "relations", "steps", "stages", "uncertainties", "edit", "axes", "series")} | {"ir_sha256": ir_hash})
        visual_review = load_json(args.visual_review) if args.visual_review else None

        if errors:
            result, _ = make_result(case, ir, "failed", [], errors, warnings, [{"id": "ir_validation", "status": "fail", "evidence": issues}], visual_review)
            write_json(args.out / "result.json", result)
            write_json(args.out / "validation.json", {"issues": issues, "checks": []})
            print(json.dumps({"status": "failed", "errors": errors}, ensure_ascii=False, indent=2))
            return 2

        if ir.get("edit", {}).get("base_svg"):
            svg_text, layout = apply_source_preserving_edit(ir, ir_hash, args.case)
        elif ir.get("series"):
            svg_text, layout = render_chart_svg(ir, ir_hash)
        else:
            svg_text, layout = render_svg(ir, ir_hash)
        svg_path = args.out / "diagram.svg"
        svg_path.write_text(svg_text, encoding="utf-8")
        warnings += layout["layout_warnings"]
        errors += layout["layout_errors"]
        dpi = int(ir["export"].get("dpi", 144))
        if dpi < 72 or dpi > 600:
            warnings.append(f"Requested DPI {dpi} is outside supported 72-600 range; clamped")
            dpi = min(600, max(72, dpi))
        png_path, pdf_path = args.out / "preview.png", args.out / "export.pdf"
        export_record = export_diagram(svg_path, png_path, pdf_path, layout["width"], layout["height"], dpi, args.renderer)
        write_json(args.work / "export_record.json", export_record)
        checks = validate_exports(svg_path, png_path, pdf_path, export_record, args.out)
        checks.insert(0, {"id": "ir_validation", "status": "pass", "evidence": issues})
        checks.insert(1, {"id": "layout_no_overlap_and_within_canvas", "status": "fail" if layout["layout_errors"] else ("not_checked" if layout.get("edit_audit") else "pass"), "evidence": layout["layout_errors"] or ("Base-SVG edit: inspect actual preview; auto-layout overlap check is not applicable" if layout.get("edit_audit") else [])})
        fonts = font_diagnostics()
        checks.append({"id": "font_discovery", "status": fonts["status"], "evidence": fonts})
        failed_checks = [x for x in checks if x["status"] == "fail"]
        for check in failed_checks:
            errors.append(f"Export validation failed: {check['id']}")

        if ir.get("series"):
            write_chart_data_csv(args.out / "chart_data.csv", ir)
        artifacts = []
        artifact_specs = [
            (svg_path, "editable_layered_source", "image/svg+xml"),
            (png_path, "rendered_png_preview", "image/png"),
            (pdf_path, "rendered_pdf", "application/pdf"),
            (args.out / "pdf_render_check.png", "pdf_rerender_inspection", "image/png"),
            (args.out / "source_map.json", "source_and_relation_evidence", "application/json"),
            (args.out / "input_manifest.json", "input_integrity_manifest", "application/json"),
        ]
        if ir.get("series"):
            artifact_specs.append((args.out / "chart_data.csv", "actual_plotted_source_data", "text/csv"))
        for path, role, media in artifact_specs:
            if path.is_file():
                artifacts.append(artifact_record(path, args.out, role, media))
        validation = {
            "schema_version": "diagram-validation/v1",
            "case_id": ir["case_id"], "generator_version": VERSION,
            "checks": checks, "issues": issues, "layout": layout,
            "export": export_record,
            "scientific_visual_review": visual_review or {"status": "not_performed_by_script"},
        }
        write_json(args.out / "validation.json", validation)
        changes = {
            "original_inputs_overwritten": False,
            "generator": {"name": "source-bound-scientific-diagrams", "version": VERSION, "python": platform.python_version()},
            "ir_sha256": ir_hash,
            "selected_renderer": export_record.get("selected_engine"),
            "outputs": [{k: x[k] for k in ("path", "bytes", "sha256")} for x in artifacts],
            "limitations": ["Automated checks do not independently judge whether the input sources are scientifically sound.", "A human or Agent must inspect actual raster/PDF previews for glyph, overlap and semantic correspondence."],
        }
        if layout.get("edit_audit"):
            changes["source_preserving_edit"] = layout["edit_audit"]
        write_json(args.out / "change_record.json", changes)
        artifacts.append(artifact_record(args.out / "source_map.json", args.out, "source_and_relation_evidence", "application/json")) if not any(x["path"] == "source_map.json" for x in artifacts) else None
        artifacts.append(artifact_record(args.out / "validation.json", args.out, "automated_validation", "application/json"))
        artifacts.append(artifact_record(args.out / "change_record.json", args.out, "version_and_change_record", "application/json"))
        status = "success" if not errors else "partial"
        result, contract_report = make_result(case, ir, status, artifacts, errors, warnings, checks, visual_review)
        if contract_report["unmapped_fields"]:
            status = "partial"
            result["status"] = "partial"
            result["warnings"] = result.get("warnings", []) + ["Unmapped output_contract fields are null; final Agent mapping is required"]
        write_json(args.out / "result.json", result)
        summary = {"status": status, "case_id": ir["case_id"], "result": str(args.out / "result.json"), "renderer": export_record.get("selected_engine"), "errors": errors, "warnings": warnings, "unmapped_contract_fields": contract_report["unmapped_fields"]}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if status == "success" else 1
    except DiagramError as exc:
        failure = {"status": "failed", "error": str(exc), "case_id": None}
        write_json(args.out / "result.json", failure)
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        failure = {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "case_id": None}
        write_json(args.out / "result.json", failure)
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
