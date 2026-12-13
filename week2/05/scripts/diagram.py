#!/usr/bin/env python3
"""Generate, source-preserving edit, render and inspect scientific SVG schematics.

Only Python's standard library is required for SVG operations. Rendering uses an
already installed backend selected at run time; this script never installs tools.
Structural checks do not establish scientific correctness.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import importlib.util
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
import xml.etree.ElementTree as ET
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"
SVG = f"{{{SVG_NS}}}"
SPEC_VERSION = "source-bound-schematic/v1"
EDIT_VERSION = "source-preserving-edit/v1"
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,127}$")


class ToolError(RuntimeError):
    """A deterministic, user-actionable failure."""


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ToolError(f"Input does not exist: {path}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ToolError(f"Input is not valid UTF-8 JSON: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ToolError(f"Top-level JSON value must be an object: {path}")
    return value


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ToolError(f"Input does not exist: {path}") from exc
    except UnicodeDecodeError as exc:
        raise ToolError(f"Input is not UTF-8: {path}") from exc


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_output(path: Path, overwrite: bool, original: Path | None = None) -> None:
    if original is not None and path.resolve() == original.resolve():
        raise ToolError("In-place editing is forbidden; choose a separate --output file")
    if path.exists() and not overwrite:
        raise ToolError(f"Output already exists; repeat with --overwrite to replace it: {path}")
    if path.exists() and not path.is_file():
        raise ToolError(f"Output exists and is not a regular file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)


def atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(data)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_json(path: Path, value: Any) -> None:
    atomic_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def require_object(value: Any, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ToolError(f"{context} must be an object")
    return value


def nonempty(value: Any, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"{context} must be a non-empty string")
    return value.strip()


def stable_id(value: Any, context: str) -> str:
    text = nonempty(value, context)
    if not ID_RE.fullmatch(text):
        raise ToolError(f"{context} is not a stable portable ID: {text!r}")
    return text


def positive_number(value: Any, context: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ToolError(f"{context} must be a finite positive number")
    return float(value)


def provenance(value: Any, context: str) -> dict[str, str]:
    source = require_object(value, context)
    result = {
        "file": nonempty(source.get("file"), f"{context}.file"),
        "locator": nonempty(source.get("locator"), f"{context}.locator"),
    }
    if "quote" in source:
        result["quote"] = nonempty(source["quote"], f"{context}.quote")
    return result


RELATIONS: dict[str, dict[str, Any]] = {
    "activation": {"label": "activation", "color": "#13795b", "dash": None, "end": "activation-arrow"},
    "inhibition": {"label": "inhibition", "color": "#b42318", "dash": None, "end": "inhibition-bar"},
    "causal": {"label": "causal", "color": "#175cd3", "dash": None, "end": "causal-arrow"},
    "correlation": {"label": "correlation", "color": "#475467", "dash": "7 5", "start": "correlation-dot", "end": "correlation-dot"},
    "contains": {"label": "contains", "color": "#6941c6", "dash": "3 3", "start": "contains-diamond", "end": "contains-arrow"},
    "parallel": {"label": "parallel", "color": "#6941c6", "dash": "9 4 2 4"},
    "upstream": {"label": "upstream", "color": "#026aa2", "dash": None, "end": "upstream-arrow"},
    "downstream": {"label": "downstream", "color": "#026aa2", "dash": None, "end": "downstream-arrow"},
    "temporal": {"label": "temporal", "color": "#b54708", "dash": "8 4", "end": "temporal-arrow"},
}

KIND_COLORS = {
    "protein": "#e0f2fe",
    "gene": "#ede9fe",
    "drug": "#ffead5",
    "process": "#dcfae6",
    "sample": "#f4f3ff",
    "apparatus": "#f2f4f7",
    "material": "#fef0c7",
    "entity": "#ffffff",
}


def validate_spec(spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, float]]:
    if spec.get("schema_version") != SPEC_VERSION:
        raise ToolError(f"schema_version must be {SPEC_VERSION!r}")
    nonempty(spec.get("case_id"), "case_id")
    nonempty(spec.get("title"), "title")
    canvas = require_object(spec.get("canvas"), "canvas")
    size = {
        "width": positive_number(canvas.get("width"), "canvas.width"),
        "height": positive_number(canvas.get("height"), "canvas.height"),
    }
    if size["width"] < 400 or size["height"] < 260:
        raise ToolError("Canvas must be at least 400 by 260 SVG units")
    font = spec.get("font_family", "DejaVu Sans")
    nonempty(font, "font_family")
    groups_raw = spec.get("groups")
    if not isinstance(groups_raw, list) or not groups_raw:
        raise ToolError("groups must be a non-empty array with source locators")
    entities_raw = spec.get("entities")
    if not isinstance(entities_raw, list) or not entities_raw:
        raise ToolError("entities must be a non-empty array")
    relations_raw = spec.get("relations", [])
    if not isinstance(relations_raw, list):
        raise ToolError("relations must be an array")

    groups: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, value in enumerate(groups_raw):
        group = require_object(value, f"groups[{index}]")
        gid = stable_id(group.get("id"), f"groups[{index}].id")
        if gid in seen:
            raise ToolError(f"Duplicate ID: {gid}")
        seen.add(gid)
        groups.append({"id": gid, "label": nonempty(group.get("label"), f"groups[{index}].label"),
                       "source": provenance(group.get("source"), f"groups[{index}].source")})

    group_ids = {item["id"] for item in groups}
    entities: list[dict[str, Any]] = []
    for index, value in enumerate(entities_raw):
        entity = require_object(value, f"entities[{index}]")
        eid = stable_id(entity.get("id"), f"entities[{index}].id")
        if eid in seen:
            raise ToolError(f"Duplicate ID: {eid}")
        seen.add(eid)
        group = nonempty(entity.get("group"), f"entities[{index}].group")
        if group not in group_ids:
            raise ToolError(f"entities[{index}].group does not reference a declared group: {group}")
        normalized = {
            "id": eid,
            "label": nonempty(entity.get("label"), f"entities[{index}].label"),
            "kind": nonempty(entity.get("kind", "entity"), f"entities[{index}].kind"),
            "group": group,
            "source": provenance(entity.get("source"), f"entities[{index}].source"),
        }
        if "annotation" in entity:
            normalized["annotation"] = nonempty(entity["annotation"], f"entities[{index}].annotation")
        geometry = {key: entity[key] for key in ("x", "y", "width", "height") if key in entity}
        if geometry and set(geometry) != {"x", "y", "width", "height"}:
            raise ToolError(f"entities[{index}] must specify all of x, y, width and height, or none")
        for key, number in geometry.items():
            geometry[key] = positive_number(number, f"entities[{index}].{key}") if key in ("width", "height") else float(number)
            if not math.isfinite(geometry[key]):
                raise ToolError(f"entities[{index}].{key} must be finite")
        normalized["geometry"] = geometry or None
        entities.append(normalized)

    entity_ids = {item["id"] for item in entities}
    relations: list[dict[str, Any]] = []
    for index, value in enumerate(relations_raw):
        relation = require_object(value, f"relations[{index}]")
        rid = stable_id(relation.get("id"), f"relations[{index}].id")
        if rid in seen:
            raise ToolError(f"Duplicate ID: {rid}")
        seen.add(rid)
        source = nonempty(relation.get("source_entity"), f"relations[{index}].source_entity")
        target = nonempty(relation.get("target_entity"), f"relations[{index}].target_entity")
        if source not in entity_ids or target not in entity_ids:
            raise ToolError(f"relations[{index}] references an unknown entity")
        if source == target:
            raise ToolError(f"relations[{index}] must connect two distinct entities")
        kind = nonempty(relation.get("type"), f"relations[{index}].type")
        if kind not in RELATIONS:
            raise ToolError(f"Unsupported relation type {kind!r}; choose one of {', '.join(RELATIONS)}")
        relations.append({"id": rid, "source_entity": source, "target_entity": target, "type": kind,
                          "label": relation.get("label", RELATIONS[kind]["label"]),
                          "source": provenance(relation.get("source"), f"relations[{index}].source")})
        nonempty(relations[-1]["label"], f"relations[{index}].label")
    return groups, entities, relations, size


def text_width(text: str, font_size: float) -> float:
    units = sum(1.0 if ord(character) > 0x2E7F else 0.56 for character in text)
    return units * font_size


def wrap_label(text: str, max_width: float, font_size: float, max_lines: int = 3) -> list[str]:
    if text_width(text, font_size) <= max_width:
        return [text]
    tokens = text.split() if " " in text else list(text)
    separator = " " if " " in text else ""
    lines: list[str] = []
    current = ""
    for token in tokens:
        candidate = token if not current else current + separator + token
        if current and text_width(candidate, font_size) > max_width:
            lines.append(current)
            current = token
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        raise ToolError(f"Label {text!r} needs {len(lines)} lines; enlarge its entity box or shorten only with source support")
    return lines


def layout(groups: list[dict[str, Any]], entities: list[dict[str, Any]], size: dict[str, float]) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, float]]]:
    width, height = size["width"], size["height"]
    used_types = set()
    # Reserve a consistent title, group heading and legend zone.
    margin, gap, top = 42.0, 24.0, 94.0
    legend_height = 108.0
    band_height = height - top - legend_height - 30.0
    if band_height < 115:
        raise ToolError("Canvas height leaves insufficient space for entities and legend")
    band_width = (width - 2 * margin - gap * (len(groups) - 1)) / len(groups)
    if band_width < 150:
        raise ToolError("Too many groups for this canvas; increase width or reduce groups")
    group_boxes: dict[str, dict[str, float]] = {}
    for index, group in enumerate(groups):
        group_boxes[group["id"]] = {"x": margin + index * (band_width + gap), "y": top,
                                    "width": band_width, "height": band_height}
    boxes: dict[str, dict[str, float]] = {}
    for group in groups:
        members = [entity for entity in entities if entity["group"] == group["id"]]
        automatic = [entity for entity in members if entity["geometry"] is None]
        box = group_boxes[group["id"]]
        entity_width = min(210.0, box["width"] - 28.0)
        entity_height = min(84.0, max(62.0, (box["height"] - 48.0 - 24.0 * max(0, len(automatic) - 1)) / max(1, len(automatic))))
        required = len(automatic) * entity_height + max(0, len(automatic) - 1) * 24.0
        if required > box["height"] - 44.0:
            raise ToolError(f"Entities in group {group['id']!r} do not fit without overlap; enlarge the canvas")
        start_y = box["y"] + 40.0 + (box["height"] - 44.0 - required) / 2.0
        for index, entity in enumerate(automatic):
            boxes[entity["id"]] = {"x": box["x"] + (box["width"] - entity_width) / 2.0,
                                   "y": start_y + index * (entity_height + 24.0),
                                   "width": entity_width, "height": entity_height}
    for entity in entities:
        if entity["geometry"] is not None:
            boxes[entity["id"]] = dict(entity["geometry"])
    for eid, box in boxes.items():
        if box["x"] < 0 or box["y"] < 0 or box["x"] + box["width"] > width or box["y"] + box["height"] > height - legend_height:
            raise ToolError(f"Entity {eid!r} exceeds the usable canvas")
    entity_list = list(boxes.items())
    for index, (first_id, first) in enumerate(entity_list):
        for second_id, second in entity_list[index + 1:]:
            if first["x"] < second["x"] + second["width"] and first["x"] + first["width"] > second["x"] and first["y"] < second["y"] + second["height"] and first["y"] + first["height"] > second["y"]:
                raise ToolError(f"Entity boxes overlap: {first_id}, {second_id}")
    return group_boxes, boxes


def sub(parent: ET.Element, tag: str, attributes: dict[str, Any] | None = None, text: str | None = None) -> ET.Element:
    element = ET.SubElement(parent, SVG + tag, {key: str(value) for key, value in (attributes or {}).items()})
    if text is not None:
        element.text = text
    return element


def svg_text(parent: ET.Element, text: str, attributes: dict[str, Any], max_width: float | None = None, size: float = 16.0) -> ET.Element:
    element = sub(parent, "text", attributes)
    lines = wrap_label(text, max_width, size) if max_width else [text]
    if len(lines) == 1:
        element.text = text
    else:
        for index, line in enumerate(lines):
            tspan = sub(element, "tspan", {"x": attributes.get("x", 0), "dy": 0 if index == 0 else size * 1.16}, line)
    return element


def add_marker(defs: ET.Element, marker_id: str, color: str, shape: str) -> None:
    marker = sub(defs, "marker", {"id": marker_id, "viewBox": "0 0 12 12", "refX": 10 if shape != "bar" else 2,
                                  "refY": 6, "markerWidth": 10, "markerHeight": 10,
                                  "orient": "auto-start-reverse", "markerUnits": "strokeWidth"})
    if shape == "arrow":
        sub(marker, "path", {"d": "M 1 1 L 11 6 L 1 11 z", "fill": color})
    elif shape == "bar":
        sub(marker, "path", {"d": "M 4 0 L 4 12", "stroke": color, "stroke-width": 3})
    elif shape == "dot":
        sub(marker, "circle", {"cx": 6, "cy": 6, "r": 3.5, "fill": "#ffffff", "stroke": color, "stroke-width": 1.8})
    elif shape == "diamond":
        sub(marker, "path", {"d": "M 6 1 L 11 6 L 6 11 L 1 6 z", "fill": "#ffffff", "stroke": color, "stroke-width": 1.5})


def connection_ends(source: dict[str, float], target: dict[str, float], target_offset: float = 0.0) -> tuple[float, float, float, float]:
    scx, scy = source["x"] + source["width"] / 2, source["y"] + source["height"] / 2
    tcx, tcy = target["x"] + target["width"] / 2, target["y"] + target["height"] / 2
    dx, dy = tcx - scx, tcy - scy
    if abs(dx) >= abs(dy):
        if dx >= 0:
            return source["x"] + source["width"], scy, target["x"], tcy + target_offset
        return source["x"], scy, target["x"] + target["width"], tcy + target_offset
    if dy >= 0:
        return scx, source["y"] + source["height"], tcx + target_offset, target["y"]
    return scx, source["y"], tcx + target_offset, target["y"] + target["height"]


def target_port_offsets(relations: list[dict[str, Any]], boxes: dict[str, dict[str, float]]) -> dict[str, float]:
    """Separate converging connectors so activation/inhibition markers remain visible."""
    incoming: dict[str, list[str]] = {}
    for relation in relations:
        incoming.setdefault(relation["target_entity"], []).append(relation["id"])
    offsets: dict[str, float] = {}
    for target_id, relation_ids in incoming.items():
        box = boxes[target_id]
        count = len(relation_ids)
        # Spread ports over the usable side while retaining a marker-safe margin.
        span = min(box["width"], box["height"]) - 28.0
        if span <= 0 and count > 1:
            raise ToolError(f"Entity {target_id!r} is too small for multiple visible relation ports")
        step = span / max(1, count)
        for index, relation_id in enumerate(relation_ids):
            offsets[relation_id] = (index - (count - 1) / 2.0) * step
    return offsets


def build_svg(spec: dict[str, Any], spec_path: Path) -> tuple[bytes, dict[str, Any]]:
    groups, entities, relations, size = validate_spec(spec)
    group_boxes, boxes = layout(groups, entities, size)
    font = spec.get("font_family", "DejaVu Sans")
    root = ET.Element(SVG + "svg", {"width": str(size["width"]), "height": str(size["height"]),
                                    "viewBox": f"0 0 {size['width']:g} {size['height']:g}",
                                    "role": "img", "aria-labelledby": "figure-title figure-description",
                                    "data-case-id": spec["case_id"], "data-spec-version": SPEC_VERSION})
    sub(root, "title", {"id": "figure-title"}, spec["title"])
    sub(root, "desc", {"id": "figure-description"},
        "Editable source-bound schematic. Scientific correctness must be checked against the cited materials; structural validation alone is insufficient.")
    defs = sub(root, "defs", {"id": "relation-markers"})
    used_types = list(dict.fromkeys(relation["type"] for relation in relations))
    for kind in used_types:
        style = RELATIONS[kind]
        if style.get("end"):
            shape = "bar" if kind == "inhibition" else "dot" if kind == "correlation" else "arrow"
            add_marker(defs, style["end"], style["color"], shape)
        if style.get("start") and style["start"] != style.get("end"):
            add_marker(defs, style["start"], style["color"], "diamond" if kind == "contains" else "dot")
    metadata = {"schema_version": SPEC_VERSION, "case_id": spec["case_id"], "synthetic": bool(spec.get("synthetic", False)),
                "provenance": {"groups": {g["id"]: g["source"] for g in groups},
                               "entities": {e["id"]: e["source"] for e in entities},
                               "relations": {r["id"]: r["source"] for r in relations}}}
    sub(root, "metadata", {"id": "source-provenance"}, json.dumps(metadata, ensure_ascii=False))
    sub(root, "rect", {"id": "canvas-background", "x": 0, "y": 0, "width": size["width"], "height": size["height"], "fill": "#ffffff"})
    svg_text(root, spec["title"], {"id": "title-text", "x": size["width"] / 2, "y": 45, "text-anchor": "middle",
                                   "font-family": font, "font-size": 25, "font-weight": 600, "fill": "#101828"}, size["width"] - 80, 25)
    group_layer = sub(root, "g", {"id": "layer-groups"})
    for group in groups:
        box = group_boxes[group["id"]]
        container = sub(group_layer, "g", {"id": f"group-{group['id']}", "data-group-id": group["id"],
                                           "data-source-file": group["source"]["file"], "data-source-locator": group["source"]["locator"]})
        sub(container, "rect", {"x": box["x"], "y": box["y"], "width": box["width"], "height": box["height"],
                                "rx": 10, "fill": "#f9fafb", "stroke": "#d0d5dd", "stroke-width": 1.2})
        svg_text(container, group["label"], {"id": f"group-label-{group['id']}", "x": box["x"] + box["width"] / 2,
                                              "y": box["y"] + 25, "text-anchor": "middle", "font-family": font,
                                              "font-size": 15, "font-weight": 600, "fill": "#344251"}, box["width"] - 20, 15)

    connection_layer = sub(root, "g", {"id": "layer-connections"})
    port_offsets = target_port_offsets(relations, boxes)
    for relation in relations:
        style = RELATIONS[relation["type"]]
        x1, y1, x2, y2 = connection_ends(boxes[relation["source_entity"]], boxes[relation["target_entity"]], port_offsets[relation["id"]])
        container = sub(connection_layer, "g", {"id": f"relation-{relation['id']}", "data-relation-id": relation["id"],
                                                "data-relation-type": relation["type"], "data-source-entity": relation["source_entity"],
                                                "data-target-entity": relation["target_entity"],
                                                "data-source-file": relation["source"]["file"],
                                                "data-source-locator": relation["source"]["locator"]})
        attributes = {"id": f"connector-{relation['id']}", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                      "stroke": style["color"], "stroke-width": 2.5, "fill": "none"}
        if style.get("dash"):
            attributes["stroke-dasharray"] = style["dash"]
        if style.get("start"):
            attributes["marker-start"] = f"url(#{style['start']})"
        if style.get("end"):
            attributes["marker-end"] = f"url(#{style['end']})"
        sub(container, "line", attributes)
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        label_width = min(150.0, text_width(str(relation["label"]), 12) + 14)
        sub(container, "rect", {"id": f"relation-label-bg-{relation['id']}", "x": mx - label_width / 2,
                                "y": my - 11, "width": label_width, "height": 18, "rx": 3, "fill": "#ffffff", "fill-opacity": 0.92})
        svg_text(container, str(relation["label"]), {"id": f"relation-label-{relation['id']}", "x": mx, "y": my + 2,
                                                     "text-anchor": "middle", "font-family": font, "font-size": 12,
                                                     "fill": style["color"]}, label_width - 8, 12)

    entity_layer = sub(root, "g", {"id": "layer-entities"})
    for entity in entities:
        box = boxes[entity["id"]]
        container = sub(entity_layer, "g", {"id": f"entity-{entity['id']}", "data-entity-id": entity["id"],
                                            "data-kind": entity["kind"], "data-group": entity["group"],
                                            "data-source-file": entity["source"]["file"],
                                            "data-source-locator": entity["source"]["locator"]})
        sub(container, "rect", {"id": f"box-{entity['id']}", "x": box["x"], "y": box["y"], "width": box["width"],
                                "height": box["height"], "rx": 9, "fill": KIND_COLORS.get(entity["kind"], KIND_COLORS["entity"]),
                                "stroke": "#344054", "stroke-width": 1.5})
        lines = wrap_label(entity["label"], box["width"] - 20, 17)
        text = svg_text(container, entity["label"], {"id": f"label-{entity['id']}", "x": box["x"] + box["width"] / 2,
                                                      "y": box["y"] + box["height"] / 2 - (len(lines) - 1) * 9 + 6,
                                                      "text-anchor": "middle", "font-family": font, "font-size": 17,
                                                      "fill": "#101828"}, box["width"] - 20, 17)
        if entity.get("annotation"):
            svg_text(container, entity["annotation"], {"id": f"annotation-{entity['id']}", "x": box["x"] + box["width"] / 2,
                                                        "y": box["y"] + box["height"] - 8, "text-anchor": "middle",
                                                        "font-family": font, "font-size": 11, "fill": "#475467"}, box["width"] - 16, 11)

    legend = sub(root, "g", {"id": "layer-legend"})
    legend_y = size["height"] - 91
    svg_text(legend, "Relationship legend", {"id": "legend-title", "x": 42, "y": legend_y, "font-family": font,
                                              "font-size": 14, "font-weight": 600, "fill": "#344054"})
    columns = max(1, min(3, len(used_types)))
    for index, kind in enumerate(used_types):
        style = RELATIONS[kind]
        column, row = index % columns, index // columns
        x, y = 42 + column * ((size["width"] - 84) / columns), legend_y + 28 + row * 24
        item = sub(legend, "g", {"id": f"legend-{kind}", "data-relation-type": kind})
        attrs = {"x1": x, "y1": y - 4, "x2": x + 42, "y2": y - 4, "stroke": style["color"], "stroke-width": 2.5}
        if style.get("dash"):
            attrs["stroke-dasharray"] = style["dash"]
        if style.get("start"):
            attrs["marker-start"] = f"url(#{style['start']})"
        if style.get("end"):
            attrs["marker-end"] = f"url(#{style['end']})"
        sub(item, "line", attrs)
        sub(item, "text", {"x": x + 54, "y": y, "font-family": font, "font-size": 13, "fill": "#344054"}, style["label"])
    ET.register_namespace("", SVG_NS)
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    report = {"case_id": spec["case_id"], "schema_version": SPEC_VERSION, "synthetic": bool(spec.get("synthetic", False)),
              "spec_sha256": file_sha256(spec_path), "font_family": font, "generated_at": now(),
              "entities": [entity["id"] for entity in entities], "relations": [
                  {"id": relation["id"], "type": relation["type"], "source_entity": relation["source_entity"],
                   "target_entity": relation["target_entity"]} for relation in relations]}
    return data, report


def parse_svg(path: Path) -> tuple[ET.ElementTree, ET.Element]:
    text = read_text(path)
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I):
        raise ToolError("DTD and entity declarations are not accepted in SVG input")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ToolError(f"SVG is not parseable XML: {exc}") from exc
    if root.tag != SVG + "svg":
        raise ToolError("Root element is not an SVG element")
    return ET.ElementTree(root), root


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def own_text(element: ET.Element) -> str:
    return "".join(element.itertext()).strip()


def element_signatures(root: ET.Element) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for element in root.iter():
        eid = element.get("id")
        if not eid:
            continue
        if eid in result:
            raise ToolError(f"Duplicate SVG id: {eid}")
        result[eid] = {
            "tag": element.tag,
            "attributes": dict(element.attrib),
            "direct_text": (element.text or "").strip(),
            "children": [(child.tag, child.get("id")) for child in list(element)],
        }
    return result


def inspect_svg(path: Path, spec: dict[str, Any] | None = None) -> dict[str, Any]:
    _, root = parse_svg(path)
    width = positive_number(float(root.get("width")), "SVG width") if root.get("width") else None
    height = positive_number(float(root.get("height")), "SVG height") if root.get("height") else None
    view_box = root.get("viewBox", "")
    if not view_box and (width is None or height is None):
        raise ToolError("SVG needs a viewBox or explicit numeric width and height")
    if view_box:
        parts = view_box.replace(",", " ").split()
        if len(parts) != 4:
            raise ToolError("SVG viewBox must contain four numbers")
        try:
            vx, vy, vw, vh = map(float, parts)
        except ValueError as exc:
            raise ToolError("SVG viewBox contains a non-numeric value") from exc
        if vw <= 0 or vh <= 0:
            raise ToolError("SVG viewBox has non-positive dimensions")
    else:
        vx, vy, vw, vh = 0.0, 0.0, width, height
    signatures = element_signatures(root)
    texts = [element for element in root.iter() if local_name(element.tag) == "text"]
    images = [element.get("id") for element in root.iter() if local_name(element.tag) == "image"]
    scripts = [element.get("id") for element in root.iter() if local_name(element.tag) == "script"]
    entity_nodes = {element.get("data-entity-id"): element for element in root.iter() if element.get("data-entity-id")}
    relation_nodes = {element.get("data-relation-id"): element for element in root.iter() if element.get("data-relation-id")}
    boxes: dict[str, tuple[float, float, float, float]] = {}
    canvas_violations: list[str] = []
    for eid, node in entity_nodes.items():
        box = next((child for child in node if local_name(child.tag) == "rect"), None)
        label = next((child for child in node if local_name(child.tag) == "text"), None)
        if box is None or label is None:
            canvas_violations.append(f"Entity {eid} lacks an editable text label or rectangle")
            continue
        try:
            x, y = float(box.get("x")), float(box.get("y"))
            w, h = positive_number(float(box.get("width")), "entity width"), positive_number(float(box.get("height")), "entity height")
        except (TypeError, ValueError) as exc:
            raise ToolError(f"Entity {eid} has invalid rectangle geometry") from exc
        boxes[eid] = (x, y, w, h)
        if x < vx or y < vy or x + w > vx + vw or y + h > vy + vh:
            canvas_violations.append(f"Entity {eid} exceeds the viewBox")
        label_text = own_text(label)
        if not label_text:
            canvas_violations.append(f"Entity {eid} has an empty text label")
        font_size = float(label.get("font-size", 16))
        if text_width(label_text, font_size) > w * 1.65:
            canvas_violations.append(f"Entity {eid} label may overflow; inspect the rendered preview")
    overlaps: list[str] = []
    entries = list(boxes.items())
    for index, (first_id, first) in enumerate(entries):
        for second_id, second in entries[index + 1:]:
            x1, y1, w1, h1 = first
            x2, y2, w2, h2 = second
            if x1 < x2 + w2 and x1 + w1 > x2 and y1 < y2 + h2 and y1 + h1 > y2:
                overlaps.append(f"{first_id}/{second_id}")
    symbol_checks: list[dict[str, Any]] = []
    for rid, node in relation_nodes.items():
        kind = node.get("data-relation-type")
        line = next((child for child in node if local_name(child.tag) == "line"), None)
        problems: list[str] = []
        if kind not in RELATIONS:
            problems.append("unknown relation type")
        if line is None:
            problems.append("missing connector line")
        elif kind in RELATIONS:
            expected = RELATIONS[kind]
            if line.get("marker-end") != (f"url(#{expected['end']})" if expected.get("end") else None):
                problems.append("wrong end symbol")
            if line.get("marker-start") != (f"url(#{expected['start']})" if expected.get("start") else None):
                problems.append("wrong start symbol")
            if bool(line.get("stroke-dasharray")) != bool(expected.get("dash")):
                problems.append("wrong line pattern")
        symbol_checks.append({"id": rid, "type": kind, "source_entity": node.get("data-source-entity"),
                              "target_entity": node.get("data-target-entity"), "ok": not problems, "problems": problems})
    spec_checks: list[str] = []
    if spec is not None:
        _, entities, relations, _ = validate_spec(spec)
        for entity in entities:
            node = entity_nodes.get(entity["id"])
            if node is None:
                spec_checks.append(f"Missing entity: {entity['id']}")
            elif own_text(next((child for child in node if local_name(child.tag) == "text"), ET.Element("empty"))) != entity["label"]:
                spec_checks.append(f"Entity label differs from specification: {entity['id']}")
        for relation in relations:
            node = relation_nodes.get(relation["id"])
            if node is None:
                spec_checks.append(f"Missing relation: {relation['id']}")
            elif (node.get("data-source-entity"), node.get("data-target-entity"), node.get("data-relation-type")) != (relation["source_entity"], relation["target_entity"], relation["type"]):
                spec_checks.append(f"Relation direction/type differs from specification: {relation['id']}")
    problems = canvas_violations + overlaps + spec_checks + [f"Relation {item['id']}: {p}" for item in symbol_checks for p in item["problems"]]
    return {"svg": str(path), "sha256": file_sha256(path), "structural_status": "pass" if not problems else "fail",
            "structural_scope": "XML, IDs, editable text, canvas geometry, entity overlap and relation symbols; not scientific validity",
            "viewBox": view_box or None, "editable_text_elements": len(texts), "embedded_image_elements": images,
            "script_elements": scripts, "unique_id_count": len(signatures), "entities": sorted(entity_nodes),
            "relations": symbol_checks, "entity_overlaps": overlaps, "canvas_or_text_warnings": canvas_violations,
            "specification_mismatches": spec_checks, "problems": problems}


def find_target(root: ET.Element, target_id: str) -> ET.Element:
    primary = [element for element in root.iter()
               if target_id in {element.get("id"), element.get("data-entity-id"), element.get("data-relation-id")}]
    candidates = primary or [element for element in root.iter()
                             if element.get("id") in {f"entity-{target_id}", f"relation-{target_id}", f"label-{target_id}"}]
    if len(candidates) != 1:
        matches = [element.get("id") for element in candidates]
        raise ToolError(f"Edit target must resolve to exactly one element: {target_id}; matches={matches}")
    return candidates[0]


def descendants(element: ET.Element) -> set[str]:
    return {child.get("id") for child in element.iter() if child.get("id")}


def edit_svg(source_path: Path, operations_path: Path, output_path: Path) -> dict[str, Any]:
    edit = load_json(operations_path)
    if edit.get("schema_version") != EDIT_VERSION:
        raise ToolError(f"Edit schema_version must be {EDIT_VERSION!r}")
    nonempty(edit.get("case_id"), "case_id")
    operations = edit.get("operations")
    if not isinstance(operations, list) or not operations:
        raise ToolError("operations must be a non-empty array")
    tree, root = parse_svg(source_path)
    before = element_signatures(root)
    changed_targets: list[str] = []
    change_records: list[dict[str, Any]] = []
    for index, raw in enumerate(operations):
        operation = require_object(raw, f"operations[{index}]")
        kind = nonempty(operation.get("op"), f"operations[{index}].op")
        target_id = nonempty(operation.get("target_id"), f"operations[{index}].target_id")
        evidence = provenance(operation.get("source"), f"operations[{index}].source")
        target = find_target(root, target_id)
        if kind == "replace_text":
            labels = [child for child in target.iter() if local_name(child.tag) == "text"]
            if len(labels) != 1:
                raise ToolError(f"replace_text target must contain exactly one text element: {target_id}")
            label = labels[0]
            previous = own_text(label)
            expected = operation.get("expected")
            if expected is not None and previous != expected:
                raise ToolError(f"Expected text mismatch for {target_id}: expected {expected!r}, found {previous!r}")
            replacement = nonempty(operation.get("text"), f"operations[{index}].text")
            label.text = replacement
            for child in list(label):
                label.remove(child)
            changed_targets.extend(descendants(target) or {target.get("id") or target_id})
            change_records.append({"op": kind, "target_id": target_id, "before": previous, "after": replacement, "source": evidence})
        elif kind == "set_attribute":
            name = nonempty(operation.get("name"), f"operations[{index}].name")
            if name not in {"fill", "stroke", "stroke-width", "opacity"}:
                raise ToolError(f"Attribute editing is restricted to fill, stroke, stroke-width and opacity; got {name}")
            value = nonempty(operation.get("value"), f"operations[{index}].value")
            previous = target.get(name)
            if "expected" in operation and previous != operation["expected"]:
                raise ToolError(f"Expected attribute mismatch for {target_id}/{name}")
            target.set(name, value)
            changed_targets.append(target.get("id") or target_id)
            change_records.append({"op": kind, "target_id": target_id, "attribute": name,
                                   "before": previous, "after": value, "source": evidence})
        else:
            raise ToolError(f"Unsupported edit operation: {kind}")
    after_root = copy.deepcopy(root)
    after = element_signatures(after_root)
    if set(before) != set(after):
        raise ToolError("Edit changed the set of stable IDs; this is not a source-preserving local edit")
    allowed = set(changed_targets)
    unintended = [eid for eid in before if before[eid] != after[eid] and eid not in allowed]
    if unintended:
        raise ToolError(f"Edit changed non-target elements: {unintended}")
    ET.register_namespace("", SVG_NS)
    atomic_bytes(output_path, ET.tostring(root, encoding="utf-8", xml_declaration=True))
    inspection = inspect_svg(output_path)
    if inspection["structural_status"] != "pass":
        raise ToolError(f"Edited SVG failed structural inspection: {inspection['problems']}")
    return {"case_id": edit["case_id"], "schema_version": EDIT_VERSION, "source_svg": str(source_path),
            "output_svg": str(output_path), "source_sha256": file_sha256(source_path),
            "output_sha256": file_sha256(output_path), "changed_ids": sorted(set(changed_targets)),
            "non_target_changes": unintended, "change_records": change_records, "inspection": inspection,
            "edited_at": now()}


def font_report(required: list[str]) -> dict[str, Any]:
    executable = shutil.which("fc-list")
    if not executable:
        return {"tool": None, "required_fonts": required, "missing": required,
                "status": "unknown", "detail": "fc-list is unavailable; font availability was not established"}
    try:
        result = subprocess.run([executable, ":", "family"], capture_output=True, text=True, timeout=20, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"tool": executable, "required_fonts": required, "missing": required,
                "status": "unknown", "detail": str(exc)}
    installed = {name.strip().casefold() for line in result.stdout.splitlines() for name in line.split(",") if name.strip()}
    missing = [font for font in required if font.casefold() not in installed]
    return {"tool": executable, "required_fonts": required, "missing": missing,
            "status": "pass" if not missing else "fail"}


def renderer_available(name: str) -> bool:
    if name == "cairosvg":
        return importlib.util.find_spec("cairosvg") is not None
    return shutil.which(name) is not None


def render_with(backend: str, svg: Path, output: Path, kind: str, dpi: int, width_pixels: int | None) -> dict[str, Any]:
    if backend == "cairosvg":
        import cairosvg  # type: ignore
        if kind == "png":
            cairosvg.svg2png(url=str(svg), write_to=str(output), dpi=dpi,
                             output_width=width_pixels if width_pixels else None)
        else:
            cairosvg.svg2pdf(url=str(svg), write_to=str(output), dpi=dpi)
        return {"backend": backend, "format": kind, "command": None}
    if backend == "rsvg-convert":
        command = ["rsvg-convert", "--format", kind, "--dpi-x", str(dpi), "--dpi-y", str(dpi)]
        if kind == "png" and width_pixels:
            command.extend(["--width", str(width_pixels)])
        command.extend(["--output", str(output), str(svg)])
    elif backend == "convert":
        command = ["convert", "-background", "white"]
        if kind == "pdf":
            command.extend(["-density", str(dpi), str(svg), str(output)])
        else:
            command.extend([str(svg), "-alpha", "remove", "-alpha", "off"])
            if width_pixels:
                command.extend(["-resize", f"{width_pixels}x"])
            command.append(f"PNG32:{output}")
    elif backend == "libreoffice":
        if kind == "png" and width_pixels:
            raise ToolError("libreoffice backend cannot guarantee --width-pixels; use a backend with explicit raster-width control")
        # Conversion occurs in a temporary directory so the requested filename is exact.
        with tempfile.TemporaryDirectory(prefix="svg-render-") as directory:
            profile = Path(directory) / "profile"
            command = ["libreoffice", "--headless", f"-env:UserInstallation={profile.as_uri()}",
                       "--convert-to", kind, "--outdir", directory, str(svg)]
            completed = subprocess.run(command, capture_output=True, text=True, timeout=120)
            produced = Path(directory) / f"{svg.stem}.{kind}"
            if completed.returncode == 0 and produced.is_file():
                shutil.copyfile(produced, output)
            stderr = (completed.stderr or completed.stdout).strip()
            if completed.returncode != 0 or not output.is_file():
                raise ToolError(f"libreoffice {kind} export failed: {stderr}")
            return {"backend": backend, "format": kind, "command": command,
                    "returncode": completed.returncode, "diagnostic": stderr or None}
    else:
        raise ToolError(f"Unsupported renderer: {backend}")
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"{backend} failed to start or timed out: {exc}") from exc
    diagnostic = (completed.stderr or completed.stdout).strip()
    if completed.returncode != 0 or not output.is_file():
        raise ToolError(f"{backend} {kind} export failed with exit {completed.returncode}: {diagnostic}")
    return {"backend": backend, "format": kind, "command": command,
            "returncode": completed.returncode, "diagnostic": diagnostic or None}


def verify_png(path: Path) -> dict[str, Any]:
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ToolError(f"PNG signature/IHDR check failed: {path}")
    width, height = struct.unpack(">II", header[16:24])
    if width < 1 or height < 1:
        raise ToolError(f"PNG has zero dimensions: {path}")
    return {"format": "png", "signature": "pass", "width_pixels": width, "height_pixels": height,
            "bytes": path.stat().st_size, "sha256": file_sha256(path)}


def verify_pdf(path: Path) -> dict[str, Any]:
    with path.open("rb") as stream:
        signature = stream.read(5)
    if signature != b"%PDF-":
        raise ToolError(f"PDF signature check failed: {path}")
    if path.stat().st_size <= len(signature):
        raise ToolError(f"PDF is empty: {path}")
    result: dict[str, Any] = {"format": "pdf", "signature": "pass", "bytes": path.stat().st_size,
                              "sha256": file_sha256(path)}
    executable = shutil.which("pdfinfo")
    if executable:
        completed = subprocess.run([executable, str(path)], capture_output=True, text=True, timeout=30)
        result["pdfinfo_returncode"] = completed.returncode
        if completed.returncode != 0:
            raise ToolError(f"pdfinfo could not open the PDF: {completed.stderr.strip()}")
        for line in completed.stdout.splitlines():
            if line.startswith("Pages:"):
                result["pages"] = int(line.split(":", 1)[1].strip())
            elif line.startswith("Page size:"):
                result["page_size"] = line.split(":", 1)[1].strip()
        if result.get("pages", 0) < 1:
            raise ToolError("PDF has no pages")
        result["openability"] = "pdfinfo parsed successfully"
    else:
        data = path.read_bytes()
        result["pages_heuristic"] = len(re.findall(rb"/Type\s*/Page\b", data))
        result["openability"] = "not established: pdfinfo unavailable"
    fonts = shutil.which("pdffonts")
    if fonts:
        completed = subprocess.run([fonts, str(path)], capture_output=True, text=True, timeout=30)
        result["pdffonts_returncode"] = completed.returncode
        result["pdffonts_output"] = completed.stdout.splitlines() if completed.returncode == 0 else None
    else:
        result["pdffonts_output"] = None
    if result.get("pdffonts_returncode") == 0 and len(result.get("pdffonts_output") or []) <= 2:
        result["font_warning"] = "No PDF fonts were listed; text may be rasterized. Do not claim searchable text or embedded fonts without further evidence."
    return result


def command_generate(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec)
    output, report_path = Path(args.output), Path(args.report)
    ensure_output(output, args.overwrite)
    ensure_output(report_path, args.overwrite)
    spec = load_json(spec_path)
    svg, report = build_svg(spec, spec_path)
    atomic_bytes(output, svg)
    report.update({"output_svg": str(output), "output_sha256": file_sha256(output),
                   "inspection": inspect_svg(output, spec),
                   "font_check": font_report([spec.get("font_family", "DejaVu Sans")])})
    if report["inspection"]["structural_status"] != "pass":
        atomic_json(report_path, report)
        raise ToolError(f"Generated SVG failed inspection; see {report_path}")
    atomic_json(report_path, report)
    print(json.dumps({"status": "generated", "svg": str(output), "report": str(report_path)}, ensure_ascii=False))
    return 0


def command_edit(args: argparse.Namespace) -> int:
    source, output, report_path = Path(args.input), Path(args.output), Path(args.report)
    ensure_output(output, args.overwrite, original=source)
    ensure_output(report_path, args.overwrite)
    report = edit_svg(source, Path(args.operations), output)
    atomic_json(report_path, report)
    print(json.dumps({"status": "edited", "svg": str(output), "report": str(report_path),
                      "non_target_changes": report["non_target_changes"]}, ensure_ascii=False))
    return 0


def command_inspect(args: argparse.Namespace) -> int:
    report_path = Path(args.report)
    ensure_output(report_path, args.overwrite)
    report = inspect_svg(Path(args.svg), load_json(Path(args.spec)) if args.spec else None)
    atomic_json(report_path, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["structural_status"] == "pass" else 1


def command_render(args: argparse.Namespace) -> int:
    svg, report_path = Path(args.svg), Path(args.report)
    png = Path(args.png) if args.png else None
    pdf = Path(args.pdf) if args.pdf else None
    if not png and not pdf:
        raise ToolError("Specify at least one of --png or --pdf")
    # Parse before creating any export; preserve valid sources when rendering fails.
    inspection = inspect_svg(svg)
    outputs = [(path, "png") for path in [png] if path] + [(path, "pdf") for path in [pdf] if path]
    for path, _ in outputs:
        ensure_output(path, args.overwrite)
    ensure_output(report_path, args.overwrite)
    required_fonts = args.require_font or [args.font] if args.font else args.require_font or []
    fonts = font_report(required_fonts)
    report: dict[str, Any] = {"source_svg": str(svg), "source_sha256": file_sha256(svg), "source_inspection": inspection,
                              "font_check": fonts, "exports": [], "attempts": [], "status": "partial", "started_at": now()}
    if required_fonts and fonts["status"] != "pass":
        report["error"] = "Required font availability was not established; no export was attempted"
        atomic_json(report_path, report)
        raise ToolError(report["error"])
    # Prefer vector-aware backends; ImageMagick is the last resort because some
    # builds omit SVG marker glyphs or rasterize PDF text.
    requested = [args.renderer] if args.renderer != "auto" else ["rsvg-convert", "cairosvg", "libreoffice", "convert"]
    backends = [name for name in requested if renderer_available(name)]
    if args.renderer != "auto" and not backends:
        report["error"] = f"Requested renderer is unavailable: {args.renderer}"
        atomic_json(report_path, report)
        raise ToolError(report["error"])
    if not backends:
        report["error"] = "No declared local SVG renderer is available; editable SVG remains preserved"
        atomic_json(report_path, report)
        raise ToolError(report["error"])
    failed = False
    for output, kind in outputs:
        export: dict[str, Any] | None = None
        messages: list[str] = []
        for backend in backends:
            try:
                if output.exists() and args.overwrite:
                    output.unlink()
                attempt = render_with(backend, svg, output, kind, args.dpi, args.width_pixels if kind == "png" else None)
                report["attempts"].append({**attempt, "output": str(output), "status": "renderer_returned"})
                export = verify_png(output) if kind == "png" else verify_pdf(output)
                export.update({"path": str(output), "renderer": backend})
                break
            except Exception as exc:  # preserve every failed backend attempt, then record fallback
                failed_attempt = {"backend": backend, "format": kind, "output": str(output), "status": "failed", "error": str(exc)}
                report["attempts"].append(failed_attempt)
                messages.append(str(exc))
                if output.exists() and output.stat().st_size == 0:
                    output.unlink()
        if export is None:
            failed = True
            report["exports"].append({"path": str(output), "format": kind, "status": "failed", "errors": messages})
        else:
            export["status"] = "verified"
            report["exports"].append(export)
    report["status"] = "partial" if failed else "pass"
    report["completed_at"] = now()
    atomic_json(report_path, report)
    print(json.dumps({"status": report["status"], "report": str(report_path), "exports": report["exports"]}, ensure_ascii=False))
    return 1 if failed else 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    commands = result.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="validate a relation specification and generate editable SVG")
    generate.add_argument("--spec", required=True)
    generate.add_argument("--output", required=True)
    generate.add_argument("--report", required=True)
    generate.add_argument("--overwrite", action="store_true")
    generate.set_defaults(func=command_generate)
    edit = commands.add_parser("edit", help="apply evidence-backed local edits without in-place replacement")
    edit.add_argument("--input", required=True)
    edit.add_argument("--operations", required=True)
    edit.add_argument("--output", required=True)
    edit.add_argument("--report", required=True)
    edit.add_argument("--overwrite", action="store_true")
    edit.set_defaults(func=command_edit)
    inspect = commands.add_parser("inspect", help="inspect SVG structure, editability, relation symbols and geometry")
    inspect.add_argument("--svg", required=True)
    inspect.add_argument("--spec")
    inspect.add_argument("--report", required=True)
    inspect.add_argument("--overwrite", action="store_true")
    inspect.set_defaults(func=command_inspect)
    render = commands.add_parser("render", help="render and verify PNG/PDF using installed local backends")
    render.add_argument("--svg", required=True)
    render.add_argument("--png")
    render.add_argument("--pdf")
    render.add_argument("--report", required=True)
    render.add_argument("--renderer", choices=["auto", "rsvg-convert", "cairosvg", "convert", "libreoffice", "none"], default="auto")
    render.add_argument("--dpi", type=int, default=300)
    render.add_argument("--width-pixels", type=int)
    render.add_argument("--font", help="font to inspect; does not prove substitution absence")
    render.add_argument("--require-font", action="append", help="fail unless this exact family is listed by fc-list; repeatable")
    render.add_argument("--overwrite", action="store_true")
    render.set_defaults(func=command_render)
    return result


def main() -> int:
    args = parser().parse_args()
    if getattr(args, "dpi", 300) < 72 or getattr(args, "dpi", 300) > 2400:
        print("error: --dpi must be between 72 and 2400", file=sys.stderr)
        return 2
    if getattr(args, "width_pixels", None) is not None and args.width_pixels < 1:
        print("error: --width-pixels must be positive", file=sys.stderr)
        return 2
    try:
        return args.func(args)
    except ToolError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
