#!/usr/bin/env python3
"""Deterministic, evidence-bound graphical abstract SVG generator.

Python 3.10+ standard library only. The input specification, not this script,
is responsible for scientific extraction. No timestamps or randomness enter
the SVG, layout, or source map.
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

sys.dont_write_bytecode = True
from quality_checks import build_coverage, evidence_semantics, make_source_ref

GENERATOR_VERSION = "editable-graphical-abstract/2.0.0"
PANELS = ("problem", "method", "result", "conclusion")
PANEL_COLORS = {
    "problem": "#0072B2",
    "method": "#E69F00",
    "result": "#009E73",
    "conclusion": "#CC79A7",
}
PANEL_FILLS = {
    "problem": "#E5F1F7",
    "method": "#FBF1DC",
    "result": "#E2F2EC",
    "conclusion": "#F5E8F0",
}
PALETTE = {
    "blue": "#0072B2",
    "orange": "#E69F00",
    "green": "#009E73",
    "vermillion": "#D55E00",
    "purple": "#CC79A7",
    "sky_blue": "#56B4E9",
}
GROUP_COLORS = tuple(PALETTE.values())
FONT = "Noto Sans CJK SC, DejaVu Sans, Arial, sans-serif"
ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
RELATION_ORDER = (
    "causal", "activation", "process", "binding", "transport",
    "inhibition", "association", "condition", "reversible",
)


class SpecError(ValueError):
    """Raised when a specification cannot be rendered without information loss."""


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SpecError(f"Cannot read UTF-8 JSON {path}: {exc}") from exc


def dump_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def slug(value: str) -> str:
    out = re.sub(r"[^A-Za-z0-9_-]+", "-", value).strip("-")
    return out or hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]


def attr(value: Any) -> str:
    return quoteattr(str(value))


def fmt_number(value: float | int) -> str:
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        raise SpecError("Non-finite numeric values are not valid scientific data")
    return format(value, ".12g")


def char_units(char: str) -> float:
    if char == "\t":
        return 2.0
    if unicodedata.east_asian_width(char) in ("W", "F"):
        return 1.0
    if char.isspace():
        return 0.32
    if char in "ilI.,:;|!'`":
        return 0.30
    if char in "MW@#%":
        return 0.86
    return 0.57


def text_width(text: str, font_size: float) -> float:
    return sum(char_units(c) for c in text) * font_size


def tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9_./+\-]+\s*|\s+|.", text, flags=re.DOTALL)


def wrap_text(text: str, max_width: float, font_size: float, max_lines: int) -> list[str]:
    text = " ".join(str(text).split())
    if not text:
        return []
    lines: list[str] = []
    current = ""
    for token in tokens(text):
        candidate = current + token
        if current and text_width(candidate.rstrip(), font_size) > max_width:
            lines.append(current.rstrip())
            current = token.lstrip()
            if text_width(current, font_size) > max_width:
                fragment = ""
                for char in current:
                    if fragment and text_width(fragment + char, font_size) > max_width:
                        lines.append(fragment)
                        fragment = char
                    else:
                        fragment += char
                current = fragment
        else:
            current = candidate
    if current.strip():
        lines.append(current.rstrip())
    if len(lines) > max_lines:
        raise SpecError(f"Text needs {len(lines)} lines (limit {max_lines}) at {font_size}px: {text}")
    return lines


def text_svg(
    x: float, y: float, text: str, size: float = 18, fill: str = "#1A1A1A",
    anchor: str = "start", weight: int | str = 400, max_width: float | None = None,
    max_lines: int = 1, line_height: float | None = None, extra: str = "",
) -> str:
    lines = wrap_text(text, max_width, size, max_lines) if max_width else [text]
    if not lines:
        return ""
    lh = line_height or size * 1.25
    start_y = y - (len(lines) - 1) * lh / 2
    pieces = [
        f"<text x={attr(round(x, 2))} y={attr(round(start_y, 2))} "
        f"font-family={attr(FONT)} font-size={attr(round(size, 2))} "
        f"font-weight={attr(weight)} fill={attr(fill)} text-anchor={attr(anchor)} {extra}>"
    ]
    for index, line in enumerate(lines):
        dy = 0 if index == 0 else lh
        pieces.append(f'<tspan x={attr(round(x, 2))} dy={attr(round(dy, 2))}>{escape(line)}</tspan>')
    pieces.append("</text>")
    return "".join(pieces)


def evidence_record(element_id: str, role: str, label: str, evidence: dict[str, Any], missing: bool = False) -> dict[str, Any]:
    confidence = float(evidence.get("confidence", 0))
    quote = str(evidence.get("quote", ""))
    source_file = str(evidence.get("source_file", ""))
    status = evidence.get("status")
    if status not in ("anchored", "low_confidence", "missing"):
        status = "missing" if missing else ("low_confidence" if confidence < 0.8 else "anchored")
    if status == "anchored" and confidence < 0.8:
        status = "low_confidence"
    check = "fail" if not quote.strip() or not source_file.strip() else ("warn" if status != "anchored" else "pass")
    return {
        "element_id": element_id,
        "role": role,
        "label": label,
        "source_file": source_file,
        "page": evidence.get("page"),
        "line": evidence.get("line"),
        "quote": quote,
        "confidence": confidence,
        "source_ref": make_source_ref(evidence),
        "check": check,
        "evidence_status": status,
        "source_version": evidence.get("source_version"),
        "evidence_kind": evidence.get("evidence_kind"),
        "figure_ref": evidence.get("figure_ref"),
        "text_ref": evidence.get("text_ref"),
        "figure_text_consistent": evidence.get("figure_text_consistent"),
    }


def normalize_evidence_refs(spec: dict[str, Any]) -> None:
    for collection in ("entities", "relations", "data", "legend"):
        for item in spec.get(collection, []) or []:
            evidence = item.get("evidence")
            if isinstance(evidence, dict):
                evidence["source_ref"] = make_source_ref(evidence)
                confidence = evidence.get("confidence")
                if evidence.get("status") == "anchored" and isinstance(confidence, (int, float)) and not isinstance(confidence, bool) and confidence < 0.8:
                    evidence["status"] = "low_confidence"
    if isinstance(spec.get("scale"), dict) and isinstance(spec["scale"].get("evidence"), dict):
        evidence = spec["scale"]["evidence"]
        evidence["source_ref"] = make_source_ref(evidence)


def validate_spec(spec: dict[str, Any]) -> None:
    required = ("spec_version", "case_id", "title", "mode", "canvas", "panels", "entities", "relations", "data", "uncertainty")
    for key in required:
        if key not in spec:
            raise SpecError(f"Missing required spec field: {key}")
    if spec["spec_version"] not in ("1.0.0", "1.1.0"):
        raise SpecError("spec_version must be 1.0.0 (legacy) or 1.1.0 (verbatim numeric provenance)")
    normalize_evidence_refs(spec)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", str(spec["case_id"])) or ".." in str(spec["case_id"]):
        raise SpecError("case_id must be a safe filename component containing only ASCII letters, digits, dot, underscore or hyphen")
    if spec["mode"] not in ("generate", "edit"):
        raise SpecError("mode must be generate or edit")
    if spec["canvas"].get("preset") not in ("a4_landscape", "wide_16_9"):
        raise SpecError("canvas.preset must be a4_landscape or wide_16_9")
    for panel in PANELS:
        if panel not in spec["panels"]:
            raise SpecError(f"Missing panel: {panel}")
        for key in ("title", "summary"):
            if key not in spec["panels"][panel]:
                raise SpecError(f"Panel {panel} lacks {key}")
    seen: set[str] = set()
    entity_ids: set[str] = set()
    per_panel: dict[str, int] = defaultdict(int)
    for collection, id_key in ((spec["entities"], "id"), (spec["relations"], "id"), (spec["data"], "id"), (spec.get("legend", []), "id")):
        if not isinstance(collection, list):
            raise SpecError("entities, relations, data and legend must be arrays")
        for item in collection:
            item_id = item.get(id_key, "")
            if not isinstance(item_id, str) or not ID_RE.fullmatch(item_id):
                raise SpecError(f"Invalid or missing ASCII ID: {item_id!r}")
            if item_id in seen:
                raise SpecError(f"Duplicate ID across scientific elements: {item_id}")
            seen.add(item_id)
            evidence = item.get("evidence")
            if not isinstance(evidence, dict):
                raise SpecError(f"{item_id} lacks evidence")
            for field in ("source_file", "quote", "confidence"):
                if field not in evidence:
                    raise SpecError(f"{item_id} evidence lacks {field}")
            if not str(evidence["source_file"]).strip() or not str(evidence["quote"]).strip():
                raise SpecError(f"{item_id} evidence source_file/quote cannot be empty")
            confidence = evidence["confidence"]
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
                raise SpecError(f"{item_id} confidence must be in [0,1]")
    for entity in spec["entities"]:
        entity_ids.add(entity["id"])
        if entity.get("panel") not in PANELS:
            raise SpecError(f"Entity {entity['id']} has invalid panel")
        if not entity.get("label") or not entity.get("kind"):
            raise SpecError(f"Entity {entity['id']} needs label and kind")
        per_panel[entity["panel"]] += 1
    for panel, count in per_panel.items():
        if count > 8:
            raise SpecError(f"Panel {panel} has {count} nodes; maximum 8. Compress narrative without dropping key evidence.")
    for relation in spec["relations"]:
        if relation.get("from") not in entity_ids or relation.get("to") not in entity_ids:
            raise SpecError(f"Relation {relation['id']} has unresolved from/to")
        if relation["from"] == relation["to"]:
            raise SpecError(f"Self-loop {relation['id']} needs a manual, source-bound layout")
        if relation.get("type") not in RELATION_ORDER:
            raise SpecError(f"Relation {relation['id']} has invalid type")
    for datum in spec["data"]:
        if datum.get("panel") not in PANELS:
            raise SpecError(f"Datum {datum['id']} has invalid panel")
        value = datum.get("value")
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
            raise SpecError(f"Datum {datum['id']} value must be finite numeric or null")
        if not str(datum.get("unit", "")).strip():
            raise SpecError(f"Datum {datum['id']} must state unit or 未报告")
        if datum.get("error") is not None and (isinstance(datum["error"], bool) or not isinstance(datum["error"], (int, float)) or not math.isfinite(datum["error"]) or datum["error"] < 0):
            raise SpecError(f"Datum {datum['id']} error must be a nonnegative number")
        has_interval = datum.get("lower") is not None or datum.get("upper") is not None
        if has_interval:
            if datum.get("lower") is None or datum.get("upper") is None or value is None:
                raise SpecError(f"Datum {datum['id']} lower/upper interval requires both bounds and a numeric value")
            if datum.get("error") is not None:
                raise SpecError(f"Datum {datum['id']} cannot mix error with lower/upper without an explicit interval convention")
            if any(isinstance(datum[k], bool) or not isinstance(datum[k], (int, float)) or not math.isfinite(datum[k]) for k in ("lower", "upper")):
                raise SpecError(f"Datum {datum['id']} interval bounds must be finite numbers")
            if datum["lower"] > datum["upper"]:
                raise SpecError(f"Datum {datum['id']} lower bound exceeds upper bound")
        if datum.get("sample_size") is not None and (isinstance(datum["sample_size"], bool) or not isinstance(datum["sample_size"], int) or datum["sample_size"] < 1):
            raise SpecError(f"Datum {datum['id']} sample_size must be a positive integer or null")
    for custom in spec.get("legend", []):
        if not custom.get("label") or not custom.get("meaning"):
            raise SpecError(f"Custom legend {custom['id']} needs label and meaning")
    scale = spec.get("scale")
    if scale is not None:
        if not scale.get("label") or isinstance(scale.get("length_px"), bool) or not isinstance(scale.get("length_px"), (int, float)) or not math.isfinite(scale["length_px"]) or scale["length_px"] <= 0:
            raise SpecError("scale needs a label and a finite positive length_px")
        evidence = scale.get("evidence")
        if not isinstance(evidence, dict) or not evidence.get("source_file") or not evidence.get("quote") or not isinstance(evidence.get("confidence"), (int, float)):
            raise SpecError("scale needs source_file, quote and numeric confidence evidence")
    if spec["spec_version"] == "1.1.0":
        semantic = evidence_semantics(spec)
        if semantic["status"] == "fail":
            raise SpecError("Evidence semantics failed: " + json.dumps(semantic, ensure_ascii=False, sort_keys=True))


def build(spec: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any]]:
    validate_spec(spec)
    preset = spec["canvas"]["preset"]
    width, height = (1600, 1131) if preset == "a4_landscape" else (1600, 900)
    physical = ("297mm", "210mm") if preset == "a4_landscape" else ("1600px", "900px")
    margin, gap, panel_y = 80, 15, 140
    panel_w = (width - 2 * margin - 3 * gap) / 4
    panel_h = height - 340
    panel_boxes: dict[str, dict[str, float]] = {}
    svg: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{physical[0]}" height="{physical[1]}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="svg-title svg-desc">',
        f'<title id="svg-title">{escape(spec["title"])}</title>',
        '<desc id="svg-desc">Evidence-bound editable graphical abstract. Element-level sources are in source_map.json.</desc>',
        '<defs>',
        '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#333333"/></marker>',
        '</defs>',
        f'<g id="bg"><rect x="0" y="0" width="{width}" height="{height}" fill="#FFFFFF"/></g>',
        '<g id="title">',
        text_svg(width / 2, 62, spec["title"], 38, anchor="middle", weight=700, max_width=width - 2 * margin, max_lines=2, extra='id="main-title"'),
        text_svg(width / 2, 111, "PROBLEM  →  METHOD  →  RESULT  →  CONCLUSION", 16, fill="#666666", anchor="middle", weight=600),
        '</g>',
    ]
    for index, panel in enumerate(PANELS):
        x = margin + index * (panel_w + gap)
        panel_boxes[panel] = {"x": round(x, 2), "y": panel_y, "width": round(panel_w, 2), "height": panel_h}
        pdata = spec["panels"][panel]
        svg.extend([
            f'<g id="panel-{panel}">',
            f'<rect x={attr(round(x, 2))} y="{panel_y}" width={attr(round(panel_w, 2))} height="{panel_h}" rx="18" fill="{PANEL_FILLS[panel]}" stroke="{PANEL_COLORS[panel]}" stroke-width="2"/>',
            f'<rect x={attr(round(x, 2))} y="{panel_y}" width={attr(round(panel_w, 2))} height="8" rx="4" fill="{PANEL_COLORS[panel]}"/>',
            text_svg(x + 20, panel_y + 38, pdata["title"], 24, fill=PANEL_COLORS[panel], weight=700, max_width=panel_w - 40, max_lines=1),
            text_svg(x + 20, panel_y + 86, pdata["summary"], 17, fill="#333333", max_width=panel_w - 40, max_lines=3, line_height=22),
            '</g>',
        ])

    entities_by_panel: dict[str, list[dict[str, Any]]] = {p: [] for p in PANELS}
    data_by_panel: dict[str, list[dict[str, Any]]] = {p: [] for p in PANELS}
    for entity in spec["entities"]:
        entities_by_panel[entity["panel"]].append(entity)
    for datum in spec["data"]:
        data_by_panel[datum["panel"]].append(datum)
    for values in entities_by_panel.values():
        values.sort(key=lambda e: (e.get("order", 100), e["id"]))
    for values in data_by_panel.values():
        values.sort(key=lambda d: (str(d.get("unit", "未报告")), d["id"]))

    layout_nodes: dict[str, dict[str, Any]] = {}
    node_svg: list[str] = []
    data_svg: list[str] = []
    records: list[dict[str, Any]] = []
    chart_layouts: dict[str, Any] = {}
    data_group_names = sorted({str(d.get("group", "未分组")) for d in spec["data"]})
    group_color = {name: GROUP_COLORS[i % len(GROUP_COLORS)] for i, name in enumerate(data_group_names)}
    if len(data_group_names) > len(GROUP_COLORS):
        raise SpecError("More than six data groups require shape/label encoding and a manual legend")

    for panel in PANELS:
        box = panel_boxes[panel]
        entities = entities_by_panel[panel]
        data_items = data_by_panel[panel]
        content_y = panel_y + 135
        bottom = panel_y + panel_h - 22
        entity_area = min(310, panel_h * 0.44) if data_items else panel_h - 158
        n = len(entities)
        if n:
            columns = 1 if n <= (2 if data_items else 4) else 2
            rows = math.ceil(n / columns)
            col_gap, row_gap = 10, 12
            node_w = (panel_w - 40 - (columns - 1) * col_gap) / columns
            node_h = min(88, (entity_area - (rows - 1) * row_gap) / rows)
            if node_h < 58:
                raise SpecError(f"Panel {panel} cannot fit {n} nodes at readable size")
            for idx, entity in enumerate(entities):
                row, col = divmod(idx, columns)
                nx = box["x"] + 20 + col * (node_w + col_gap)
                ny = content_y + row * (node_h + row_gap)
                cx, cy = nx + node_w / 2, ny + node_h / 2
                layout_nodes[entity["id"]] = {
                    "x": round(nx, 2), "y": round(ny, 2), "width": round(node_w, 2),
                    "height": round(node_h, 2), "cx": round(cx, 2), "cy": round(cy, 2), "panel": panel,
                }
                kind = entity["kind"].lower()
                shape = "ellipse" if kind in ("cell", "tissue", "organism") else "rect"
                color = PALETTE.get(entity.get("color", ""), PANEL_COLORS[panel])
                node_svg.append(f'<g id="node-{entity["id"]}" data-entity-kind={attr(entity["kind"])}>')
                if shape == "ellipse":
                    node_svg.append(f'<ellipse cx={attr(round(cx, 2))} cy={attr(round(cy, 2))} rx={attr(round(node_w / 2, 2))} ry={attr(round(node_h / 2, 2))} fill="#FFFFFF" stroke="{color}" stroke-width="3"/>')
                else:
                    radius = 24 if kind in ("molecule", "protein", "gene", "complex") else 8
                    node_svg.append(f'<rect x={attr(round(nx, 2))} y={attr(round(ny, 2))} width={attr(round(node_w, 2))} height={attr(round(node_h, 2))} rx="{radius}" fill="#FFFFFF" stroke="{color}" stroke-width="3"/>')
                label = entity["label"]
                if entity.get("sublabel"):
                    label += "\n" + str(entity["sublabel"])
                node_svg.append(text_svg(cx, cy, label, 18 if columns == 1 else 16, anchor="middle", weight=600, max_width=node_w - 18, max_lines=3, line_height=20, extra=f'id="text-{entity["id"]}"'))
                node_svg.append('</g>')
                records.append(evidence_record(f'node-{entity["id"]}', "entity", entity["label"], entity["evidence"]))
        chart_top = content_y + (entity_area + 16 if n else 0)
        if data_items:
            by_unit: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for datum in data_items:
                by_unit[str(datum.get("unit") or "未报告")].append(datum)
            total_rows = len(data_items)
            required = len(by_unit) * 52 + total_rows * 43
            available = bottom - chart_top
            if required > available:
                raise SpecError(f"Panel {panel} needs {required}px for data but only {available:.1f}px remains")
            unit_heights = {unit: 52 + len(items) * 43 for unit, items in by_unit.items()}
            cursor = chart_top
            for unit in sorted(by_unit):
                items = by_unit[unit]
                chart_height = unit_heights[unit]
                chart_id = f'chart-{panel}-{slug(unit)}'
                values = [float(d["value"]) for d in items if d["value"] is not None]
                lower_candidates = [0.0] + values
                upper_candidates = [0.0] + values
                for item in items:
                    if item["value"] is None:
                        continue
                    if item.get("error") is not None:
                        lower_candidates.append(float(item["value"]) - float(item["error"]))
                        upper_candidates.append(float(item["value"]) + float(item["error"]))
                    if item.get("lower") is not None:
                        lower_candidates.append(float(item["lower"]))
                        upper_candidates.append(float(item["upper"]))
                has_values = bool(values)
                min_value = min(lower_candidates)
                max_value = max(upper_candidates)
                if math.isclose(min_value, max_value):
                    max_value = min_value + 1.0
                span = max_value - min_value
                chart_x = box["x"] + 116
                chart_w = panel_w - 136
                zero_x = chart_x + (0 - min_value) / span * chart_w
                data_svg.append(
                    f'<g id="{chart_id}" data-unit={attr(unit)} data-chart-x={attr(round(chart_x, 2))} '
                    f'data-chart-width={attr(round(chart_w, 2))} data-min={attr(fmt_number(min_value))} '
                    f'data-max={attr(fmt_number(max_value))} data-value-encoding="zero-baseline-length">'
                )
                range_label = f'{fmt_number(min_value)}–{fmt_number(max_value)} {unit}' if has_values else f'数值缺失 · {unit}（不设定量程）'
                data_svg.append(text_svg(box["x"] + 18, cursor + 10, range_label, 14, fill="#666666", weight=600, max_width=panel_w - 36, max_lines=1))
                if has_values:
                    data_svg.append(f'<line x1={attr(round(chart_x, 2))} y1={attr(round(cursor + 29, 2))} x2={attr(round(chart_x + chart_w, 2))} y2={attr(round(cursor + 29, 2))} stroke="#B3B3B3" stroke-width="1"/>')
                for row, datum in enumerate(items):
                    y = cursor + 49 + row * 43
                    element_id = f'data-{datum["id"]}'
                    color = group_color[str(datum.get("group", "未分组"))]
                    group_name = str(datum.get("group", "未分组"))
                    data_svg.append(
                        f'<g id="{element_id}" data-datum-id={attr(datum["id"])} data-group={attr(group_name)} '
                        f'data-value={attr("" if datum["value"] is None else fmt_number(datum["value"]))}>'
                    )
                    data_svg.append(text_svg(box["x"] + 18, y + 3, datum["label"], 14, max_width=92, max_lines=2, line_height=16))
                    value = datum["value"]
                    if value is None:
                        data_svg.append(text_svg(chart_x + chart_w / 2, y + 3, "数据缺失 / not reported", 13, fill="#666666", anchor="middle", max_width=chart_w, max_lines=1))
                    else:
                        value_x = chart_x + (float(value) - min_value) / span * chart_w
                        left, bar_w = min(zero_x, value_x), abs(value_x - zero_x)
                        data_svg.append(f'<rect x={attr(round(left, 2))} y={attr(round(y - 10, 2))} width={attr(round(bar_w, 2))} height="20" rx="3" fill="{color}"/>')
                        if datum.get("error") is not None or datum.get("lower") is not None:
                            if datum.get("error") is not None:
                                low_bound = float(value) - float(datum["error"])
                                high_bound = float(value) + float(datum["error"])
                            else:
                                low_bound = float(datum["lower"])
                                high_bound = float(datum["upper"])
                            ex1 = chart_x + (low_bound - min_value) / span * chart_w
                            ex2 = chart_x + (high_bound - min_value) / span * chart_w
                            data_svg.append(f'<line x1={attr(round(ex1, 2))} y1={attr(round(y, 2))} x2={attr(round(ex2, 2))} y2={attr(round(y, 2))} stroke="#333333" stroke-width="2"/>')
                        verbatim = datum.get("verbatim", {}) if isinstance(datum.get("verbatim"), dict) else {}
                        value_text = f'{verbatim.get("value", fmt_number(value))} {verbatim.get("unit", unit)}'
                        if datum.get("error") is not None:
                            value_text += f' ± {verbatim.get("error", fmt_number(datum["error"]))}'
                        elif datum.get("lower") is not None:
                            value_text += f' [{verbatim.get("lower", fmt_number(datum["lower"]))}, {verbatim.get("upper", fmt_number(datum["upper"]))}]'
                        if datum.get("sample_size") is not None:
                            value_text += f'; n={verbatim.get("sample_size", datum["sample_size"])}'
                        data_svg.append(text_svg(chart_x + chart_w / 2, y - 15, value_text, 12, fill="#333333", anchor="middle", max_width=chart_w + 50, max_lines=1))
                    data_svg.append('</g>')
                    records.append(evidence_record(element_id, "data", datum["label"], datum["evidence"], missing=value is None))
                    chart_layouts[datum["id"]] = {"panel": panel, "unit": unit, "y": round(y, 2), "zero_x": round(zero_x, 2) if has_values else None, "min": min_value if has_values else None, "max": max_value if has_values else None}
                if min_value < 0 < max_value:
                    data_svg.append(f'<line x1={attr(round(zero_x, 2))} y1={attr(round(cursor + 29, 2))} x2={attr(round(zero_x, 2))} y2={attr(round(cursor + chart_height - 5, 2))} stroke="#666666" stroke-width="1.5"/>')
                data_svg.append('</g>')
                cursor += chart_height

    # Edge endpoints are trimmed to nodes; labels are kept in a separate top layer.
    edge_svg: list[str] = []
    edge_label_svg: list[str] = []
    edge_layouts: dict[str, Any] = {}
    for relation in sorted(spec["relations"], key=lambda r: r["id"]):
        source = layout_nodes[relation["from"]]
        target = layout_nodes[relation["to"]]
        x1, y1, x2, y2 = source["cx"], source["cy"], target["cx"], target["cy"]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length == 0:
            raise SpecError(f'Relation {relation["id"]} has coincident endpoints')
        ux, uy = dx / length, dy / length
        source_trim = min(source["width"] / 2 + 3, source["height"] / 2 + 3)
        target_trim = min(target["width"] / 2 + 8, target["height"] / 2 + 8)
        sx, sy = x1 + ux * source_trim, y1 + uy * source_trim
        tx, ty = x2 - ux * target_trim, y2 - uy * target_trim
        rtype = relation["type"]
        dash = ' stroke-dasharray="9 7"' if rtype in ("association", "condition") else ""
        marker_end = "" if rtype == "inhibition" else ' marker-end="url(#arrow)"'
        marker_start = ' marker-start="url(#arrow)"' if rtype == "reversible" else ""
        edge_svg.append(f'<g id="edge-{relation["id"]}" data-relation-type={attr(rtype)}>')
        edge_svg.append(f'<line x1={attr(round(sx, 2))} y1={attr(round(sy, 2))} x2={attr(round(tx, 2))} y2={attr(round(ty, 2))} stroke="#333333" stroke-width="3" fill="none"{dash}{marker_end}{marker_start}/>')
        if rtype == "inhibition":
            px, py = -uy * 10, ux * 10
            edge_svg.append(f'<line x1={attr(round(tx - px, 2))} y1={attr(round(ty - py, 2))} x2={attr(round(tx + px, 2))} y2={attr(round(ty + py, 2))} stroke="#D55E00" stroke-width="4"/>')
        label_x, label_y = (sx + tx) / 2, (sy + ty) / 2 - 14
        if relation.get("label"):
            edge_label_svg.append(text_svg(label_x, label_y, relation["label"], 15, fill="#333333", anchor="middle", weight=600, max_width=180, max_lines=2, line_height=18, extra=f'id="edge-text-{relation["id"]}"'))
        edge_svg.append('</g>')
        edge_layouts[relation["id"]] = {"from": relation["from"], "to": relation["to"], "type": rtype, "start": [round(sx, 2), round(sy, 2)], "end": [round(tx, 2), round(ty, 2)]}
        records.append(evidence_record(f'edge-{relation["id"]}', "relation", relation.get("label") or rtype, relation["evidence"]))

    svg.extend(node_svg)
    svg.extend(data_svg)
    # Draw trimmed edges above nodes so arrowheads/T terminals remain visible.
    svg.extend(edge_svg)
    svg.extend(edge_label_svg)

    # Visual-encoding legends are derived from actual spec elements and are themselves mapped.
    legend_items: list[dict[str, Any]] = []
    present_types = [t for t in RELATION_ORDER if any(r["type"] == t for r in spec["relations"])]
    for rtype in present_types:
        relation = next(r for r in spec["relations"] if r["type"] == rtype)
        legend_items.append({"id": f"rel-{rtype}", "label": rtype, "kind": "relation", "relation_type": rtype, "evidence": relation["evidence"]})
    for group in data_group_names:
        datum = next(d for d in spec["data"] if str(d.get("group", "未分组")) == group)
        legend_items.append({"id": f"group-{slug(group)}", "label": group, "kind": "group", "color": group_color[group], "evidence": datum["evidence"]})
    for custom in spec.get("legend", []):
        legend_items.append({"id": custom["id"], "label": f'{custom["label"]}: {custom["meaning"]}', "kind": "custom", "color": PALETTE.get(custom.get("color", ""), "#666666"), "evidence": custom["evidence"]})
    legend_ids = [item["id"] for item in legend_items]
    if len(legend_ids) != len(set(legend_ids)):
        raise SpecError("Legend IDs collide with automatic relation/group legend IDs")
    if len(legend_items) > 14:
        raise SpecError("More than 14 legend entries exceed the single-page footer")
    legend_y = height - 166
    svg.append('<g id="legend">')
    svg.append(f'<rect x="{margin}" y="{legend_y}" width="{width - 2 * margin}" height="78" rx="12" fill="#F5F5F5" stroke="#E6E6E6"/>')
    if legend_items:
        columns = min(7, len(legend_items))
        rows = math.ceil(len(legend_items) / columns)
        item_w = (width - 2 * margin - 24) / columns
        for idx, item in enumerate(legend_items):
            row, col = divmod(idx, columns)
            ix = margin + 12 + col * item_w
            iy = legend_y + (26 if rows == 1 else 21 + row * 34)
            element_id = f'legend-{item["id"]}'
            metadata = f'data-legend-kind={attr(item["kind"])}'
            if item["kind"] == "relation":
                metadata += f' data-relation-type={attr(item["relation_type"])}'
            elif item["kind"] == "group":
                metadata += f' data-group={attr(item["label"])} data-color={attr(item["color"])}'
            else:
                custom = next(c for c in spec.get("legend", []) if c["id"] == item["id"])
                metadata += f' data-target-ids={attr(",".join(custom.get("target_ids", [])))}'
            svg.append(f'<g id="{element_id}" {metadata}>')
            if item["kind"] == "relation":
                rtype = item["relation_type"]
                dash = ' stroke-dasharray="9 7"' if rtype in ("association", "condition") else ""
                marker_end = "" if rtype == "inhibition" else ' marker-end="url(#arrow)"'
                marker_start = ' marker-start="url(#arrow)"' if rtype == "reversible" else ""
                svg.append(f'<line x1={attr(round(ix, 2))} y1="{iy}" x2={attr(round(ix + 34, 2))} y2="{iy}" stroke="#333333" stroke-width="3"{dash}{marker_end}{marker_start}/>')
                if rtype == "inhibition":
                    svg.append(f'<line x1={attr(round(ix + 34, 2))} y1="{iy - 8}" x2={attr(round(ix + 34, 2))} y2="{iy + 8}" stroke="#D55E00" stroke-width="4"/>')
            else:
                svg.append(f'<rect x={attr(round(ix, 2))} y="{iy - 9}" width="22" height="18" rx="3" fill="{item["color"]}"/>')
            svg.append(text_svg(ix + 44, iy + 5, item["label"], 14, max_width=item_w - 50, max_lines=1))
            svg.append('</g>')
            records.append(evidence_record(element_id, "legend", item["label"], item["evidence"]))
    else:
        svg.append(text_svg(margin + 20, legend_y + 45, "Line and color meanings are stated on the diagram; no additional encoding.", 15, fill="#666666"))
    svg.append('</g>')

    scale = spec.get("scale")
    svg.append('<g id="scalebar">')
    if scale:
        sx, sy = margin, height - 61
        length = float(scale["length_px"])
        svg.append(f'<line x1="{sx}" y1="{sy}" x2={attr(round(sx + length, 2))} y2="{sy}" stroke="#333333" stroke-width="3"/>')
        svg.append(f'<line x1="{sx}" y1="{sy - 6}" x2="{sx}" y2="{sy + 6}" stroke="#333333" stroke-width="2"/>')
        svg.append(f'<line x1={attr(round(sx + length, 2))} y1="{sy - 6}" x2={attr(round(sx + length, 2))} y2="{sy + 6}" stroke="#333333" stroke-width="2"/>')
        svg.append(text_svg(sx + length + 12, sy + 5, scale["label"], 15))
        records.append(evidence_record("scalebar", "scale", scale["label"], scale["evidence"]))
    else:
        svg.append(text_svg(margin, height - 56, "Schematic · not to scale; data scales are labeled within panels.", 15, fill="#666666"))
    svg.append('</g>')
    svg.append('<g id="annotation"/>')
    svg.append('<g id="source-note">')
    svg.append(text_svg(width - margin, height - 56, "Sources: source_map.json  |  Specification: spec.json", 14, fill="#666666", anchor="end"))
    svg.append(text_svg(margin, height - 25, f'{GENERATOR_VERSION}  |  Evidence confidence <0.8 or missing data requires review.', 12, fill="#666666"))
    svg.append('</g>')
    svg.append('</svg>')

    source_map = {
        "schema_version": "1.1.0",
        "case_id": spec["case_id"],
        "generator_version": GENERATOR_VERSION,
        "records": sorted(records, key=lambda r: r["element_id"]),
        "coverage": build_coverage(records),
    }
    layout = {
        "generator_version": GENERATOR_VERSION,
        "case_id": spec["case_id"],
        "canvas": {"preset": preset, "width": width, "height": height, "physical_width": physical[0], "physical_height": physical[1]},
        "algorithm": "four-panel-grid-v1",
        "panels": panel_boxes,
        "entities": layout_nodes,
        "relations": edge_layouts,
        "data": chart_layouts,
    }
    return "\n".join(svg) + "\n", layout, source_map


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        spec = load_json(args.spec)
        if not isinstance(spec, dict):
            raise SpecError("Top-level spec must be an object")
        svg, layout, source_map = build(spec)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        case_id = spec["case_id"]
        (args.output_dir / f"{case_id}.svg").write_text(svg, encoding="utf-8")
        dump_json(args.output_dir / "spec.json", spec)
        dump_json(args.output_dir / "layout.json", layout)
        dump_json(args.output_dir / "source_map.json", source_map)
        print(json.dumps({"status": "success", "case_id": case_id, "svg": str(args.output_dir / f'{case_id}.svg'), "source_records": len(source_map["records"])}, ensure_ascii=False))
        return 0
    except (SpecError, OSError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
