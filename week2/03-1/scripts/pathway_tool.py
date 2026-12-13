#!/usr/bin/env python3
"""Deterministic evidence-bound biological pathway SVG toolkit.

Core validation, layout, SVG editing, and result finalization use only the
Python standard library. Optional exporters are detected at runtime.
"""
from __future__ import annotations

import argparse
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
import uuid
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

ENTITY_TYPES = {"gene", "protein", "complex", "family", "cell_type", "small_molecule", "rna", "other"}
RELATION_TYPES = {
    "activation", "inhibition", "binding", "phosphorylation", "ubiquitination",
    "acetylation", "methylation", "recruitment", "transport", "transcription",
    "translation", "degradation", "other",
}
DIRECTIONS = {"directed", "undirected", "unknown"}
EVIDENCE = {"direct", "indirect", "uncertain"}
STATUSES = {"complete", "partial", "failed"}
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

REL_STYLE = {
    "activation": {"color": "#2166ac", "marker": "arrow", "label": "Activation"},
    "inhibition": {"color": "#b2182b", "marker": "bar", "label": "Inhibition"},
    "binding": {"color": "#555555", "marker": "circle", "label": "Binding"},
    "phosphorylation": {"color": "#762a83", "marker": "arrow", "label": "Phosphorylation"},
    "ubiquitination": {"color": "#8c510a", "marker": "arrow", "label": "Ubiquitination"},
    "acetylation": {"color": "#8073ac", "marker": "arrow", "label": "Acetylation"},
    "methylation": {"color": "#4d4d4d", "marker": "arrow", "label": "Methylation"},
    "recruitment": {"color": "#008837", "marker": "open-arrow", "label": "Recruitment"},
    "transport": {"color": "#1b7837", "marker": "transport", "label": "Transport"},
    "transcription": {"color": "#4393c3", "marker": "arrow", "label": "Transcription"},
    "translation": {"color": "#4393c3", "marker": "arrow", "label": "Translation"},
    "degradation": {"color": "#d6604d", "marker": "arrow", "label": "Degradation"},
    "other": {"color": "#666666", "marker": "arrow", "label": "Other relation"},
}
ENTITY_FILL = {
    "gene": "#e8f1fa", "protein": "#f7f7f7", "complex": "#eee7f5",
    "family": "#f3eee7", "cell_type": "#e8f5e9", "small_molecule": "#fff4d6",
    "rna": "#e0f2f1", "other": "#f1f1f1",
}


class ToolError(Exception):
    pass


def load_json(path: str | Path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ToolError(f"File not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ToolError(f"Invalid JSON in {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc


def dump_json(path: str | Path, value) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=False)
        handle.write("\n")
    os.replace(temporary, target)


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def valid_id(value) -> bool:
    return isinstance(value, str) and bool(ID_RE.fullmatch(value))


def validate_model(model) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []

    def add(level: str, code: str, message: str, subject_id=None):
        item = {"code": code, "message": message}
        if subject_id is not None:
            item["subject_id"] = subject_id
        (errors if level == "error" else warnings).append(item)

    if not isinstance(model, dict):
        return {"valid": False, "errors": [{"code": "MODEL_TYPE", "message": "Model must be a JSON object."}], "warnings": []}
    if model.get("schema_version") != "bio-pathway/v1":
        add("error", "SCHEMA_VERSION", "schema_version must be 'bio-pathway/v1'.")
    if not isinstance(model.get("case_id"), str) or not model.get("case_id"):
        add("error", "CASE_ID", "A non-empty case_id is required.")
    if not isinstance(model.get("title"), str) or not model.get("title", "").strip():
        add("error", "TITLE", "A non-empty figure title is required.")
    if model.get("status") not in STATUSES:
        add("error", "STATUS", "status must be complete, partial, or failed.")
    if model.get("status") == "complete" and (not isinstance(model.get("entities"), list) or not model.get("entities")):
        add("error", "EMPTY_COMPLETE_MODEL", "A complete biological figure requires at least one evidence-bound entity; use partial or failed for an empty model.")

    def unique_ids(items, label):
        result = {}
        if not isinstance(items, list):
            add("error", "LIST_REQUIRED", f"{label} must be a list.")
            return result
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                add("error", "OBJECT_REQUIRED", f"{label}[{index}] must be an object.")
                continue
            item_id = item.get("id")
            if not valid_id(item_id):
                add("error", "ID_FORMAT", f"{label}[{index}] has an invalid id; use a letter followed by letters, digits, dot, underscore, or hyphen.")
                continue
            if item_id in result:
                add("error", "DUPLICATE_ID", f"Duplicate {label} id: {item_id}.", item_id)
            else:
                result[item_id] = item
        return result

    sources = unique_ids(model.get("sources"), "sources")
    entities = unique_ids(model.get("entities"), "entities")
    relations = unique_ids(model.get("relations"), "relations")
    compartments = unique_ids(model.get("compartments", []), "compartments")

    def check_refs(owner, owner_id):
        refs = owner.get("source_refs")
        if not isinstance(refs, list) or not refs:
            add("error", "SOURCE_REFS_REQUIRED", "At least one structured source reference is required.", owner_id)
            return
        for ref in refs:
            if not isinstance(ref, dict):
                add("error", "SOURCE_REF_TYPE", "Each source reference must be an object.", owner_id)
                continue
            source_id = ref.get("source_id")
            if source_id not in sources:
                add("error", "UNKNOWN_SOURCE", f"Unknown source_id: {source_id!r}.", owner_id)
            if not isinstance(ref.get("locator"), str) or not ref.get("locator", "").strip():
                add("error", "SOURCE_LOCATOR", "A precise source locator is required.", owner_id)
            if ref.get("quote") is not None and not isinstance(ref.get("quote"), str):
                add("error", "SOURCE_QUOTE", "quote must be a string or null.", owner_id)

    for source_id, source in sources.items():
        if not isinstance(source.get("path"), str) or not source.get("path", "").strip():
            add("error", "SOURCE_PATH", "A source path or resolvable source identifier is required.", source_id)
        if not isinstance(source.get("kind"), str) or not source.get("kind", "").strip():
            add("error", "SOURCE_KIND", "Source kind is required.", source_id)
        digest = source.get("sha256")
        if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)):
            add("error", "SOURCE_HASH", "sha256 must contain 64 hexadecimal characters or be null.", source_id)

    compartment_orders = set()
    for compartment_id, compartment in compartments.items():
        order = compartment.get("order")
        if not isinstance(order, int) or isinstance(order, bool):
            add("error", "COMPARTMENT_ORDER", "Compartment order must be an integer.", compartment_id)
        elif order in compartment_orders:
            add("error", "COMPARTMENT_ORDER_DUPLICATE", f"Duplicate compartment order {order}.", compartment_id)
        else:
            compartment_orders.add(order)
        if not isinstance(compartment.get("label"), str) or not compartment.get("label", "").strip():
            add("error", "COMPARTMENT_LABEL", "Compartment label is required.", compartment_id)

    label_types: dict[str, set] = {}
    for entity_id, entity in entities.items():
        label = entity.get("label")
        if not isinstance(label, str) or not label.strip():
            add("error", "ENTITY_LABEL", "A non-empty source-bound label is required.", entity_id)
        else:
            label_types.setdefault(label.casefold(), set()).add(entity.get("entity_type"))
            if wrap_label(label, max_units=12)[-1].endswith("…"):
                add("error", "LABEL_TRUNCATION", "Entity label exceeds three wrapped lines; use a shorter source-backed display label and preserve the full name in canonical_label/aliases.", entity_id)
        entity_type = entity.get("entity_type")
        if entity_type not in ENTITY_TYPES:
            add("error", "ENTITY_TYPE", f"Unsupported entity_type {entity_type!r}.", entity_id)
        compartment = entity.get("compartment")
        if compartment is not None and compartment not in compartments:
            add("error", "UNKNOWN_COMPARTMENT", f"Unknown compartment {compartment!r}.", entity_id)
        if entity.get("aliases") is not None and not isinstance(entity.get("aliases"), list):
            add("error", "ALIASES_TYPE", "aliases must be a list when present.", entity_id)
        data = entity.get("data", {})
        if not isinstance(data, dict):
            add("error", "ENTITY_DATA", "data must be an object.", entity_id)
        else:
            for key, value in data.items():
                if value is not None and not finite_number(value):
                    add("error", "ENTITY_DATA_NUMERIC", f"data.{key} must be numeric or null.", entity_id)
        check_refs(entity, entity_id)

    for label, types in label_types.items():
        if len(types) > 1:
            add("warning", "AMBIGUOUS_LABEL", f"The label {label!r} is used for multiple entity types; verify gene/protein and family/member distinctions.")

    for relation_id, relation in relations.items():
        source = relation.get("source")
        target = relation.get("target")
        if source not in entities:
            add("error", "EDGE_SOURCE", f"Unknown source entity {source!r}.", relation_id)
        if target not in entities:
            add("error", "EDGE_TARGET", f"Unknown target entity {target!r}.", relation_id)
        relation_type = relation.get("relation_type")
        if relation_type not in RELATION_TYPES:
            add("error", "RELATION_TYPE", f"Unsupported relation_type {relation_type!r}.", relation_id)
        if relation_type == "other" and not isinstance(relation.get("label"), str):
            add("error", "OTHER_LABEL", "relation_type 'other' requires a specific label.", relation_id)
        direction = relation.get("direction")
        if direction not in DIRECTIONS:
            add("error", "DIRECTION", f"Unsupported direction {direction!r}.", relation_id)
        elif relation_type == "binding" and direction == "directed":
            add("error", "DIRECTION_RELATION_COMPATIBILITY", "Binding is undirected in this schema; use a directed regulatory relation instead when the source establishes direction.", relation_id)
        elif relation_type != "binding" and direction == "undirected":
            add("error", "DIRECTION_RELATION_COMPATIBILITY", f"{relation_type} must be directed or explicitly unknown, not undirected.", relation_id)
        evidence = relation.get("evidence_strength")
        if evidence not in EVIDENCE:
            add("error", "EVIDENCE", f"Unsupported evidence_strength {evidence!r}.", relation_id)
        check_refs(relation, relation_id)

    uncertainties = unique_ids(model.get("uncertainties", []), "uncertainties")
    uncertainty_subjects = set()
    known_subjects = set(entities) | set(relations) | set(sources) | set(compartments)
    for uncertainty_id, uncertainty in uncertainties.items():
        subject = uncertainty.get("subject_id")
        if subject:
            uncertainty_subjects.add(subject)
            if subject not in known_subjects and not str(subject).startswith(("export:", "contract:", "case:")):
                add("warning", "UNCERTAINTY_SUBJECT", f"Uncertainty subject {subject!r} is not a declared model object.", uncertainty_id)
        if not isinstance(uncertainty.get("issue"), str) or not uncertainty.get("issue", "").strip():
            add("error", "UNCERTAINTY_ISSUE", "An uncertainty issue description is required.", uncertainty_id)
        if uncertainty.get("category") not in {"missing_material", "unresolved_judgement", "execution_failure", "export_limitation"}:
            add("error", "UNCERTAINTY_CATEGORY", "Use missing_material, unresolved_judgement, execution_failure, or export_limitation.", uncertainty_id)
    for relation_id, relation in relations.items():
        needs_uncertainty = relation.get("direction") == "unknown" or relation.get("evidence_strength") == "uncertain"
        if needs_uncertainty and relation_id not in uncertainty_subjects:
            add("error", "UNCERTAINTY_REQUIRED", "Unknown direction or uncertain evidence needs a matching uncertainty record.", relation_id)
    if compartments:
        for entity_id, entity in entities.items():
            if entity.get("compartment") is None and entity_id not in uncertainty_subjects:
                add("error", "COMPARTMENT_UNCERTAINTY_REQUIRED", "An entity without a compartment in a compartmentalized model needs an uncertainty record and is rendered in a separate unspecified region.", entity_id)

    changes = unique_ids(model.get("change_records", []), "change_records")
    for change_id, change in changes.items():
        if not isinstance(change.get("reason"), str) or not change.get("reason", "").strip():
            add("error", "CHANGE_REASON", "A change reason is required.", change_id)
        if change.get("source_refs"):
            check_refs(change, change_id)

    encodings = model.get("data_encodings", {})
    if not isinstance(encodings, dict):
        add("error", "ENCODINGS_TYPE", "data_encodings must be an object.")
        encodings = {}
    for channel in ("node_color", "node_size"):
        encoding = encodings.get(channel)
        if encoding is None:
            continue
        if not isinstance(encoding, dict):
            add("error", "ENCODING_TYPE", f"{channel} must be an object.")
            continue
        field = encoding.get("field")
        if not isinstance(field, str) or not field:
            add("error", "ENCODING_FIELD", f"{channel}.field is required.")
            continue
        domain = encoding.get("domain")
        if not isinstance(domain, list) or len(domain) != 2 or not all(finite_number(v) for v in domain) or domain[0] >= domain[1]:
            add("error", "ENCODING_DOMAIN", f"{channel}.domain must be increasing finite [low, high].")
            continue
        present = [e.get("data", {}).get(field) for e in entities.values() if isinstance(e.get("data", {}), dict) and e.get("data", {}).get(field) is not None]
        if not present:
            add("warning", "ENCODING_NO_VALUES", f"No entity supplies data.{field}; the missing-value style will be used.")
        for value in present:
            if finite_number(value) and not domain[0] <= value <= domain[1]:
                add("error", "ENCODING_RANGE", f"Value {value} for data.{field} lies outside declared domain {domain}.")
        if channel == "node_color":
            colors = encoding.get("colors")
            if not isinstance(colors, list) or len(colors) not in (2, 3) or not all(isinstance(c, str) and HEX_RE.fullmatch(c) for c in colors):
                add("error", "COLOR_SCALE", "node_color.colors must contain two or three #RRGGBB values.")
            if not isinstance(encoding.get("missing"), str) or not HEX_RE.fullmatch(encoding.get("missing", "")):
                add("error", "COLOR_MISSING", "node_color.missing must be a #RRGGBB value.")
        else:
            size_range = encoding.get("range")
            if not isinstance(size_range, list) or len(size_range) != 2 or not all(finite_number(v) for v in size_range) or not 48 <= size_range[0] <= size_range[1] <= 140:
                add("error", "SIZE_SCALE", "node_size.range must be increasing heights between 48 and 140.")
            if not finite_number(encoding.get("missing")) or not 48 <= encoding.get("missing") <= 140:
                add("error", "SIZE_MISSING", "node_size.missing must be a height between 48 and 140.")
        if not isinstance(encoding.get("label"), str) or not encoding.get("label", "").strip():
            add("error", "ENCODING_LABEL", f"{channel}.label is required for the legend.")

    layout = model.get("layout", {})
    if not isinstance(layout, dict):
        add("error", "LAYOUT_TYPE", "layout must be an object.")
    else:
        for key, low, high in (("width", 800, 5000), ("height", 600, 5000)):
            if key in layout and (not isinstance(layout[key], int) or isinstance(layout[key], bool) or not low <= layout[key] <= high):
                add("error", "LAYOUT_SIZE", f"layout.{key} must be an integer between {low} and {high}.")
        font = layout.get("font_family")
        if font and "sans-serif" not in font and "serif" not in font:
            add("warning", "FONT_NOT_VERIFIED", "A custom font has no generic fallback and its availability is not verified; inspect actual exports.")

    return {
        "schema_version": "bio-pathway-validation/v1",
        "case_id": model.get("case_id"),
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "sources": len(sources), "entities": len(entities), "relations": len(relations),
            "compartments": len(compartments), "uncertainties": len(uncertainties),
            "change_records": len(changes),
        },
    }


def topology_ranks(model):
    entity_ids = sorted(e["id"] for e in model.get("entities", []) if isinstance(e, dict) and valid_id(e.get("id")))
    directed = [r for r in model.get("relations", []) if r.get("direction") == "directed" and r.get("source") in entity_ids and r.get("target") in entity_ids and r.get("source") != r.get("target")]
    adjacency = {eid: [] for eid in entity_ids}
    for relation in directed:
        adjacency[relation["source"]].append((relation["target"], relation["id"]))
    for values in adjacency.values():
        values.sort()
    colors = {eid: 0 for eid in entity_ids}
    back_edges = set()

    def visit(node):
        colors[node] = 1
        for target, relation_id in adjacency[node]:
            if colors[target] == 0:
                visit(target)
            elif colors[target] == 1:
                back_edges.add(relation_id)
        colors[node] = 2

    for entity_id in entity_ids:
        if colors[entity_id] == 0:
            visit(entity_id)
    indegree = {eid: 0 for eid in entity_ids}
    forward = {eid: [] for eid in entity_ids}
    for relation in directed:
        if relation["id"] in back_edges:
            continue
        forward[relation["source"]].append(relation["target"])
        indegree[relation["target"]] += 1
    ready = sorted(eid for eid in entity_ids if indegree[eid] == 0)
    ranks = {eid: 0 for eid in entity_ids}
    visited = set()
    while ready:
        node = ready.pop(0)
        visited.add(node)
        for target in sorted(forward[node]):
            ranks[target] = max(ranks[target], ranks[node] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort()
    for index, entity_id in enumerate(eid for eid in entity_ids if eid not in visited):
        ranks[entity_id] = max(ranks.values(), default=0) + 1 + index
    return ranks, back_edges


def hex_rgb(value):
    return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))


def rgb_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in rgb)


def interpolate_color(colors, domain, value):
    if value is None:
        return None
    low, high = domain
    fraction = max(0.0, min(1.0, (value - low) / (high - low)))
    if len(colors) == 2:
        left, right, local = colors[0], colors[1], fraction
    else:
        if fraction <= 0.5:
            left, right, local = colors[0], colors[1], fraction * 2
        else:
            left, right, local = colors[1], colors[2], (fraction - 0.5) * 2
    a, b = hex_rgb(left), hex_rgb(right)
    return rgb_hex(tuple(a[i] + (b[i] - a[i]) * local for i in range(3)))


def display_width(text):
    return sum(2 if ord(char) > 255 else 1 for char in str(text))


def wrap_label(text, max_units=24, max_lines=3):
    words = str(text).split()
    if not words:
        return [""]
    lines, current = [], ""
    for word in words:
        while display_width(word) > max_units:
            if current:
                lines.append(current)
                current = ""
            segment = ""
            for char in word:
                if display_width(segment + char) > max_units:
                    lines.append(segment)
                    segment = char
                else:
                    segment += char
            word = segment
        candidate = (current + " " + word).strip()
        if current and display_width(candidate) > max_units:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        kept = lines[:max_lines]
        last = kept[-1]
        kept[-1] = (last[:max(1, len(last) - 1)] + "…") if last else "…"
        return kept
    return lines


def svg_tag(name):
    return f"{{{SVG_NS}}}{name}"


def add_text(parent, x, y, lines, font_size=18, fill="#17202a", anchor="middle", weight="normal", style="normal", css_class=None, element_id=None):
    attrs = {"x": f"{x:.2f}", "y": f"{y:.2f}", "font-size": str(font_size), "fill": fill,
             "text-anchor": anchor, "font-weight": weight, "font-style": style}
    if css_class:
        attrs["class"] = css_class
    if element_id:
        attrs["id"] = element_id
    text = ET.SubElement(parent, svg_tag("text"), attrs)
    if isinstance(lines, str):
        lines = [lines]
    for index, line in enumerate(lines):
        tspan = ET.SubElement(text, svg_tag("tspan"), {"x": f"{x:.2f}", "dy": "0" if index == 0 else f"{font_size * 1.2:.2f}"})
        tspan.text = str(line)
    return text


def legend_data(model):
    relations = model.get("relations", [])
    relation_types = sorted({r.get("relation_type") for r in relations if r.get("relation_type") in REL_STYLE})
    entity_types = sorted({e.get("entity_type") for e in model.get("entities", []) if e.get("entity_type") in ENTITY_TYPES})
    color_active = bool(model.get("data_encodings", {}).get("node_color"))
    variants = []
    if any(r.get("direction") == "unknown" for r in relations):
        variants.append({"value": "unknown_direction", "label": "Unknown direction (?): no target marker", "dash": "8 5"})
    if any(r.get("evidence_strength") == "uncertain" for r in relations):
        variants.append({"value": "uncertain_evidence", "label": "Uncertain evidence (?): dashed", "dash": "8 5"})
    if any(r.get("evidence_strength") == "indirect" for r in relations):
        variants.append({"value": "indirect_evidence", "label": "Indirect evidence: dashed", "dash": "3 4"})
    data = {
        "relation_types": [{"value": value, "label": REL_STYLE[value]["label"], "color": REL_STYLE[value]["color"], "marker": REL_STYLE[value]["marker"]} for value in relation_types],
        "evidence_variants": variants,
        "entity_types": [{"value": value, "fill": "#f7f7f7" if color_active else ENTITY_FILL[value], "font_style": "italic" if value == "gene" else "normal", "shape": "ellipse" if value == "small_molecule" else "rect", "double_border": value == "complex", "dashed": value == "family"} for value in entity_types],
        "entity_fill_note": "Node fill is data-encoded" if color_active else "Entity type fill",
        "node_color": model.get("data_encodings", {}).get("node_color"),
        "node_size": model.get("data_encodings", {}).get("node_size"),
        "semantics": {"dashed_unknown": "Unknown direction has no target marker and is dashed with '?'.", "source_trace": "Stable data-source-refs attributes link visual elements to model source records."},
    }
    return data


def legend_layout(model, width):
    data = legend_data(model)
    columns = max(1, int((width * 0.47 - 55) // 235))
    relation_count = len(data["relation_types"]) + len(data["evidence_variants"])
    relation_rows = max(1, math.ceil(relation_count / columns))
    has_data = bool(data["node_color"] or data["node_size"])
    height = max(150, 68 + relation_rows * 32 + (72 if has_data else 0), 68 + len(data["entity_types"]) * 27)
    return data, int(height), columns


def node_height(entity, encoding):
    if not encoding:
        return 64.0
    value = entity.get("data", {}).get(encoding["field"])
    if value is None:
        return float(encoding["missing"])
    low, high = encoding["domain"]
    fraction = max(0.0, min(1.0, (value - low) / (high - low)))
    return float(encoding["range"][0] + fraction * (encoding["range"][1] - encoding["range"][0]))


def compute_positions(model, width, height, legend_height):
    entities = sorted(model.get("entities", []), key=lambda e: e["id"])
    ranks, back_edges = topology_ranks(model)
    compartments = sorted(model.get("compartments", []), key=lambda c: (c["order"], c["id"]))
    unspecified_id = "__unspecified__"
    if compartments and any(entity.get("compartment") is None for entity in entities):
        compartments.append({"id": unspecified_id, "label": "Unspecified compartment", "order": max(c["order"] for c in compartments) + 1})
    else:
        unspecified_id = None
    graph_top, graph_bottom = 105.0, height - legend_height - 110.0
    left, right = 55.0, width - 55.0
    positions, boxes, bands = {}, {}, []
    if len(compartments) > 1:
        band_width = (right - left) / len(compartments)
        for index, compartment in enumerate(compartments):
            x0 = left + index * band_width
            bands.append({"id": compartment["id"], "label": compartment["label"], "x": x0, "width": band_width})
        groups = {c["id"]: [] for c in compartments}
        for entity in entities:
            compartment_id = entity.get("compartment")
            if compartment_id is None and unspecified_id:
                compartment_id = unspecified_id
            groups.setdefault(compartment_id, []).append(entity)
        for compartment_id, group in groups.items():
            if not group:
                continue
            index = next((i for i, c in enumerate(compartments) if c["id"] == compartment_id), len(compartments) - 1)
            x = left + (index + 0.5) * band_width
            group.sort(key=lambda e: (ranks.get(e["id"], 0), e["id"]))
            for row, entity in enumerate(group):
                y = graph_top + (row + 1) * (graph_bottom - graph_top) / (len(group) + 1)
                positions[entity["id"]] = (x, y)
    else:
        if compartments:
            bands.append({"id": compartments[0]["id"], "label": compartments[0]["label"], "x": left, "width": right - left})
        groups = {}
        for entity in entities:
            groups.setdefault(ranks.get(entity["id"], 0), []).append(entity)
        columns = sorted(groups)
        column_count = max(1, len(columns))
        for index, rank in enumerate(columns):
            x = left + (index + 0.5) * (right - left) / column_count
            group = sorted(groups[rank], key=lambda e: e["id"])
            for row, entity in enumerate(group):
                y = graph_top + (row + 1) * (graph_bottom - graph_top) / (len(group) + 1)
                positions[entity["id"]] = (x, y)
    size_encoding = model.get("data_encodings", {}).get("node_size")
    for entity in entities:
        x, y = positions[entity["id"]]
        box_height = node_height(entity, size_encoding)
        box_width = 176.0 if entity.get("entity_type") != "small_molecule" else 150.0
        boxes[entity["id"]] = {"x": x - box_width / 2, "y": y - box_height / 2, "width": box_width, "height": box_height, "cx": x, "cy": y}
    return positions, boxes, bands, back_edges, (left, graph_top, right - left, graph_bottom - graph_top)


def boundary_point(box, toward):
    dx, dy = toward[0] - box["cx"], toward[1] - box["cy"]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return box["cx"], box["cy"]
    tx = (box["width"] / 2) / abs(dx) if abs(dx) > 1e-9 else float("inf")
    ty = (box["height"] / 2) / abs(dy) if abs(dy) > 1e-9 else float("inf")
    scale = min(tx, ty)
    return box["cx"] + dx * scale, box["cy"] + dy * scale


def add_markers(defs):
    markers = {
        "arrow": '<marker id="marker-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="context-stroke"/></marker>',
        "open-arrow": '<marker id="marker-open-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M 1 1 L 9 5 L 1 9" fill="none" stroke="context-stroke" stroke-width="1.6"/></marker>',
        "transport": '<marker id="marker-transport" viewBox="0 0 12 10" refX="11" refY="5" markerWidth="9" markerHeight="8" orient="auto-start-reverse"><path d="M 0 0 L 6 5 L 0 10 M 5 0 L 11 5 L 5 10" fill="none" stroke="context-stroke" stroke-width="1.6"/></marker>',
        "bar": '<marker id="marker-bar" viewBox="0 0 10 12" refX="8" refY="6" markerWidth="8" markerHeight="10" orient="auto"><path d="M 8 0 L 8 12" fill="none" stroke="context-stroke" stroke-width="2.4"/></marker>',
        "circle": '<marker id="marker-circle" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="7" markerHeight="7"><circle cx="5" cy="5" r="3" fill="#ffffff" stroke="context-stroke" stroke-width="1.5"/></marker>',
    }
    for fragment in markers.values():
        defs.append(ET.fromstring(fragment))


def render_model_svg(model, output_path):
    layout = model.get("layout", {})
    width = int(layout.get("width", 1600))
    height = int(layout.get("height", 1000))
    font_family = layout.get("font_family", "Arial, Helvetica, sans-serif")
    legend, legend_height, relation_columns = legend_layout(model, width)
    if legend_height > height * 0.45:
        raise ToolError(f"Legend needs {legend_height}px but exceeds 45% of canvas height; increase layout.height or simplify visible categories.")
    positions, boxes, bands, back_edges, graph_bounds = compute_positions(model, width, height, legend_height)
    root = ET.Element(svg_tag("svg"), {
        "width": str(width), "height": str(height), "viewBox": f"0 0 {width} {height}",
        "role": "img", "aria-labelledby": "figure-title figure-description",
        "font-family": font_family, "data-schema-version": "bio-pathway/v1",
        "data-case-id": str(model.get("case_id", "")),
    })
    title = ET.SubElement(root, svg_tag("title"), {"id": "figure-title"})
    title.text = model.get("title", "Biological pathway")
    description = ET.SubElement(root, svg_tag("desc"), {"id": "figure-description"})
    description.text = "Editable evidence-bound pathway figure. Entity and relation groups carry stable IDs and source references."
    metadata = ET.SubElement(root, svg_tag("metadata"), {"id": "pathway-model-json"})
    metadata.text = json.dumps(model, ensure_ascii=False, sort_keys=True)
    defs = ET.SubElement(root, svg_tag("defs"), {"id": "pathway-markers"})
    add_markers(defs)
    color_encoding = legend["node_color"]
    if color_encoding:
        gradient = ET.SubElement(defs, svg_tag("linearGradient"), {"id": "legend-data-gradient", "x1": "0%", "x2": "100%", "y1": "0%", "y2": "0%"})
        for index, color in enumerate(color_encoding["colors"]):
            ET.SubElement(gradient, svg_tag("stop"), {"offset": f"{index * 100 / (len(color_encoding['colors']) - 1):.0f}%", "stop-color": color})
    ET.SubElement(root, svg_tag("rect"), {"id": "background", "x": "0", "y": "0", "width": str(width), "height": str(height), "fill": "#ffffff"})
    display_title = wrap_label(model.get("title", "Biological pathway"), max_units=max(20, int(width / 22)), max_lines=1)
    add_text(root, width / 2, 45, display_title, font_size=28, weight="bold", element_id="figure-title-text")
    add_text(root, width / 2, 75, f"case_id: {model.get('case_id', '')}  |  evidence model: bio-pathway/v1", font_size=13, fill="#555555", element_id="figure-subtitle")

    compartment_group = ET.SubElement(root, svg_tag("g"), {"id": "compartments", "class": "compartment-layer"})
    gx, gy, gw, gh = graph_bounds
    if bands:
        for index, band in enumerate(bands):
            group = ET.SubElement(compartment_group, svg_tag("g"), {"id": f"compartment-{band['id']}", "class": "compartment", "data-compartment-id": band["id"]})
            ET.SubElement(group, svg_tag("rect"), {"x": f"{band['x']:.2f}", "y": f"{gy:.2f}", "width": f"{band['width']:.2f}", "height": f"{gh:.2f}", "fill": "#f7f9fb" if index % 2 == 0 else "#ffffff", "stroke": "#c8d0d8", "stroke-width": "1.2"})
            add_text(group, band["x"] + 12, gy + 24, band["label"], font_size=15, fill="#46545f", anchor="start", weight="bold", css_class="compartment-label")
    else:
        ET.SubElement(compartment_group, svg_tag("rect"), {"id": "graph-field", "x": f"{gx:.2f}", "y": f"{gy:.2f}", "width": f"{gw:.2f}", "height": f"{gh:.2f}", "fill": "#fbfcfd", "stroke": "#d7dde2"})

    edge_group = ET.SubElement(root, svg_tag("g"), {"id": "relations", "class": "relation-layer"})
    for relation in sorted(model.get("relations", []), key=lambda r: r["id"]):
        source_id, target_id = relation["source"], relation["target"]
        if source_id not in boxes or target_id not in boxes:
            continue
        relation_type = relation.get("relation_type", "other")
        style = REL_STYLE.get(relation_type, REL_STYLE["other"])
        source_box, target_box = boxes[source_id], boxes[target_id]
        start = boundary_point(source_box, (target_box["cx"], target_box["cy"]))
        end = boundary_point(target_box, (source_box["cx"], source_box["cy"]))
        is_feedback = relation["id"] in back_edges or (end[0] < start[0] - 20 and relation.get("direction") == "directed")
        if source_id == target_id:
            x, y = source_box["cx"], source_box["y"]
            path_data = f"M {x - 25:.2f} {y:.2f} C {x - 95:.2f} {y - 100:.2f}, {x + 95:.2f} {y - 100:.2f}, {x + 25:.2f} {y:.2f}"
            label_x, label_y = x, y - 92
        elif is_feedback:
            graph_bottom = graph_bounds[1] + graph_bounds[3]
            legend_top = graph_bottom + 110
            control_y = graph_bottom + 45 + (sum(ord(c) for c in relation["id"]) % 3) * 12
            control_y = min(control_y, legend_top - 32)
            path_data = f"M {start[0]:.2f} {start[1]:.2f} C {start[0]:.2f} {control_y:.2f}, {end[0]:.2f} {control_y:.2f}, {end[0]:.2f} {end[1]:.2f}"
            label_x = (start[0] + end[0]) / 2
            label_y = min(legend_top - 8, control_y + 18)
        elif abs(start[0] - end[0]) < 20:
            bend = 55 if relation["id"] < "R2" else -55
            path_data = f"M {start[0]:.2f} {start[1]:.2f} Q {(start[0] + end[0]) / 2 + bend:.2f} {(start[1] + end[1]) / 2:.2f}, {end[0]:.2f} {end[1]:.2f}"
            label_x, label_y = (start[0] + end[0]) / 2 + bend, (start[1] + end[1]) / 2
        else:
            path_data = f"M {start[0]:.2f} {start[1]:.2f} L {end[0]:.2f} {end[1]:.2f}"
            label_x, label_y = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2 - 9
        refs = [f"{ref.get('source_id')}:{ref.get('locator')}" for ref in relation.get("source_refs", [])]
        group_attrs = {"id": f"edge-{relation['id']}", "class": f"relation relation-{relation_type}", "data-relation-id": relation["id"], "data-relation-type": relation_type, "data-direction": relation.get("direction", "unknown"), "data-source-refs": " | ".join(refs)}
        group = ET.SubElement(edge_group, svg_tag("g"), group_attrs)
        path_attrs = {"id": f"path-{relation['id']}", "d": path_data, "fill": "none", "stroke": style["color"], "stroke-width": "2.6", "stroke-linecap": "round"}
        if relation.get("direction") == "unknown" or relation.get("evidence_strength") == "uncertain":
            path_attrs["stroke-dasharray"] = "8 5"
        elif relation.get("evidence_strength") == "indirect":
            path_attrs["stroke-dasharray"] = "3 4"
        if relation.get("direction") != "unknown":
            if relation_type == "binding":
                path_attrs["marker-start"] = "url(#marker-circle)"
                path_attrs["marker-end"] = "url(#marker-circle)"
            elif relation.get("direction") == "directed":
                path_attrs["marker-end"] = f"url(#marker-{style['marker']})"
        ET.SubElement(group, svg_tag("path"), path_attrs)
        relation_label = relation.get("label") or style["label"]
        if relation.get("direction") == "unknown" or relation.get("evidence_strength") == "uncertain":
            relation_label = str(relation_label) + " ?"
        label = add_text(group, label_x, label_y, relation_label, font_size=13, fill=style["color"], weight="bold", css_class="relation-label", element_id=f"label-{relation['id']}")
        label.set("paint-order", "stroke")
        label.set("stroke", "#ffffff")
        label.set("stroke-width", "4")
        label.set("stroke-linejoin", "round")

    node_group = ET.SubElement(root, svg_tag("g"), {"id": "entities", "class": "entity-layer"})
    color_encoding = model.get("data_encodings", {}).get("node_color")
    for entity in sorted(model.get("entities", []), key=lambda e: e["id"]):
        entity_id = entity["id"]
        box = boxes[entity_id]
        entity_type = entity.get("entity_type", "other")
        refs = [f"{ref.get('source_id')}:{ref.get('locator')}" for ref in entity.get("source_refs", [])]
        group_attrs = {"id": f"node-{entity_id}", "class": f"entity entity-{entity_type}", "data-entity-id": entity_id, "data-entity-type": entity_type, "data-compartment": str(entity.get("compartment") or ""), "data-source-refs": " | ".join(refs)}
        for data_key, data_value in entity.get("data", {}).items():
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", data_key):
                group_attrs[f"data-value-{data_key}"] = "" if data_value is None else str(data_value)
        group = ET.SubElement(node_group, svg_tag("g"), group_attrs)
        node_title = ET.SubElement(group, svg_tag("title"))
        data_description = "; ".join(f"{key}={value}" for key, value in entity.get("data", {}).items())
        node_title.text = f"{entity.get('label')} ({entity_type}); sources: {' | '.join(refs)}; data: {data_description}"
        fill = ENTITY_FILL.get(entity_type, "#f1f1f1")
        if color_encoding:
            value = entity.get("data", {}).get(color_encoding["field"])
            fill = interpolate_color(color_encoding["colors"], color_encoding["domain"], value) if value is not None else color_encoding["missing"]
        shape_attrs = {"id": f"shape-{entity_id}", "fill": fill, "stroke": "#34495e", "stroke-width": "1.8"}
        if entity_type == "family":
            shape_attrs["stroke-dasharray"] = "5 3"
        if entity_type == "small_molecule":
            ET.SubElement(group, svg_tag("ellipse"), {**shape_attrs, "cx": f"{box['cx']:.2f}", "cy": f"{box['cy']:.2f}", "rx": f"{box['width'] / 2:.2f}", "ry": f"{box['height'] / 2:.2f}"})
        else:
            ET.SubElement(group, svg_tag("rect"), {**shape_attrs, "x": f"{box['x']:.2f}", "y": f"{box['y']:.2f}", "width": f"{box['width']:.2f}", "height": f"{box['height']:.2f}", "rx": "15" if entity_type in ("protein", "cell_type") else "3"})
            if entity_type == "complex":
                ET.SubElement(group, svg_tag("rect"), {"id": f"shape-inner-{entity_id}", "x": f"{box['x'] + 5:.2f}", "y": f"{box['y'] + 5:.2f}", "width": f"{box['width'] - 10:.2f}", "height": f"{box['height'] - 10:.2f}", "rx": "2", "fill": "none", "stroke": "#6c5b7b", "stroke-width": "1"})
        words = str(entity.get("label", entity_id)).split()
        longest_word = max((display_width(word) for word in words), default=1)
        max_units = max(12, min(24, longest_word))
        lines = wrap_label(entity.get("label", entity_id), max_units=max_units)
        max_line_units = max((display_width(line) for line in lines), default=1)
        horizontal_limit = (box["width"] - 24) / (max_line_units * 0.66)
        label_font_size = min(17.0, box["height"] / (len(lines) * 1.45), horizontal_limit)
        if label_font_size < 8.0:
            raise ToolError(f"Entity {entity_id} label cannot fit its node at the minimum 8-unit font; shorten the source-backed display label.")
        label_font_size = max(8.0, label_font_size)
        label_y = box["cy"] - (len(lines) - 1) * label_font_size * 0.6 + label_font_size * 0.35
        add_text(group, box["cx"], label_y, lines, font_size=round(label_font_size, 2), weight="bold", style="italic" if entity_type == "gene" else "normal", css_class="entity-label", element_id=f"text-{entity_id}")

    legend_group = ET.SubElement(root, svg_tag("g"), {"id": "legend", "class": "legend-layer"})
    legend_y = height - legend_height
    ET.SubElement(legend_group, svg_tag("rect"), {"id": "legend-background", "x": "35", "y": f"{legend_y:.2f}", "width": str(width - 70), "height": str(legend_height - 15), "fill": "#ffffff", "stroke": "#b8c2ca"})
    add_text(legend_group, 55, legend_y + 26, "Legend / 图例", font_size=17, anchor="start", weight="bold", element_id="legend-title")
    for index, item in enumerate(legend["relation_types"]):
        x = 55.0 + (index % relation_columns) * 235
        y = legend_y + 54 + (index // relation_columns) * 32
        item_group = ET.SubElement(legend_group, svg_tag("g"), {"id": f"legend-relation-{item['value']}", "class": "legend-relation", "data-value": item["value"]})
        line_attrs = {"x1": f"{x:.2f}", "y1": f"{y:.2f}", "x2": f"{x + 55:.2f}", "y2": f"{y:.2f}", "stroke": item["color"], "stroke-width": "2.4"}
        if item["value"] == "binding":
            line_attrs["marker-start"] = "url(#marker-circle)"
            line_attrs["marker-end"] = "url(#marker-circle)"
        else:
            line_attrs["marker-end"] = f"url(#marker-{item['marker']})"
        ET.SubElement(item_group, svg_tag("line"), line_attrs)
        add_text(item_group, x + 68, y + 5, item["label"], font_size=13, anchor="start")
    for offset, item in enumerate(legend["evidence_variants"]):
        index = len(legend["relation_types"]) + offset
        x = 55.0 + (index % relation_columns) * 235
        y = legend_y + 54 + (index // relation_columns) * 32
        item_group = ET.SubElement(legend_group, svg_tag("g"), {"id": f"legend-{item['value']}", "class": "legend-evidence", "data-value": item["value"]})
        ET.SubElement(item_group, svg_tag("line"), {"x1": f"{x:.2f}", "y1": f"{y:.2f}", "x2": f"{x + 55:.2f}", "y2": f"{y:.2f}", "stroke": "#666666", "stroke-width": "2.4", "stroke-dasharray": item["dash"]})
        add_text(item_group, x + 68, y + 5, item["label"], font_size=12, anchor="start")
    add_text(legend_group, width * 0.54, legend_y + 28, legend["entity_fill_note"], font_size=12, fill="#555555", anchor="start", weight="bold")
    entity_x = width * 0.54
    entity_y = legend_y + 54
    for item in legend["entity_types"]:
        item_group = ET.SubElement(legend_group, svg_tag("g"), {"id": f"legend-entity-{item['value']}", "class": "legend-entity", "data-value": item["value"]})
        swatch_attrs = {"fill": item["fill"], "stroke": "#34495e", "stroke-width": "1.4"}
        if item["dashed"]:
            swatch_attrs["stroke-dasharray"] = "5 3"
        if item["shape"] == "ellipse":
            ET.SubElement(item_group, svg_tag("ellipse"), {**swatch_attrs, "cx": f"{entity_x + 13:.2f}", "cy": f"{entity_y - 3:.2f}", "rx": "13", "ry": "10"})
        else:
            ET.SubElement(item_group, svg_tag("rect"), {**swatch_attrs, "x": f"{entity_x:.2f}", "y": f"{entity_y - 13:.2f}", "width": "26", "height": "20", "rx": "4"})
            if item["double_border"]:
                ET.SubElement(item_group, svg_tag("rect"), {"x": f"{entity_x + 3:.2f}", "y": f"{entity_y - 10:.2f}", "width": "20", "height": "14", "rx": "2", "fill": "none", "stroke": "#6c5b7b", "stroke-width": "1"})
        add_text(item_group, entity_x + 36, entity_y + 3, item["value"], font_size=13, anchor="start", style=item["font_style"])
        entity_y += 27
    if color_encoding:
        gradient_group = ET.SubElement(legend_group, svg_tag("g"), {"id": "legend-node-color", "class": "legend-data-color", "data-field": color_encoding["field"]})
        base_x = 55
        base_y = height - 55
        add_text(gradient_group, base_x, base_y - 29, color_encoding["label"], font_size=12, anchor="start", weight="bold")
        ET.SubElement(gradient_group, svg_tag("rect"), {"x": f"{base_x:.2f}", "y": f"{base_y - 20:.2f}", "width": "190", "height": "13", "fill": "url(#legend-data-gradient)", "stroke": "#888888"})
        add_text(gradient_group, base_x, base_y + 8, str(color_encoding["domain"][0]), font_size=11, anchor="start")
        add_text(gradient_group, base_x + 190, base_y + 8, str(color_encoding["domain"][1]), font_size=11, anchor="end")
        ET.SubElement(gradient_group, svg_tag("rect"), {"x": f"{base_x + 215:.2f}", "y": f"{base_y - 20:.2f}", "width": "20", "height": "13", "fill": color_encoding["missing"], "stroke": "#888888"})
        add_text(gradient_group, base_x + 242, base_y - 8, "missing", font_size=11, anchor="start")
    size_encoding = legend["node_size"]
    if size_encoding:
        size_group = ET.SubElement(legend_group, svg_tag("g"), {"id": "legend-node-size", "class": "legend-data-size", "data-field": size_encoding["field"]})
        base_x = width - 250
        base_y = height - 58
        add_text(size_group, base_x, base_y - 28, size_encoding["label"], font_size=12, anchor="start", weight="bold")
        add_text(size_group, base_x, base_y, f"{size_encoding['domain'][0]}–{size_encoding['domain'][1]}; missing={size_encoding['missing']} units", font_size=11, anchor="start")
    ET.indent(root, space="  ")
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(target, encoding="utf-8", xml_declaration=True, short_empty_elements=True)


def inspect_svg(svg_path, model=None):
    errors, warnings = [], []
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
    except (ET.ParseError, FileNotFoundError) as exc:
        return {"valid": False, "errors": [{"code": "SVG_PARSE", "message": str(exc)}], "warnings": []}
    ids = [element.get("id") for element in root.iter() if element.get("id")]
    if len(ids) != len(set(ids)):
        errors.append({"code": "SVG_DUPLICATE_IDS", "message": "SVG contains duplicate element IDs."})
    images = list(root.iter(svg_tag("image")))
    if images:
        errors.append({"code": "SVG_BITMAP", "message": "Embedded bitmap image found; editable vector-only output is required."})
    texts = list(root.iter(svg_tag("text")))
    if not texts:
        errors.append({"code": "SVG_NO_TEXT", "message": "No editable SVG text elements found."})
    if model:
        for entity in model.get("entities", []):
            if not any(element.get("id") == f"node-{entity['id']}" for element in root.iter()):
                errors.append({"code": "SVG_MISSING_ENTITY", "message": f"Missing node-{entity['id']}."})
        for relation in model.get("relations", []):
            if not any(element.get("id") == f"edge-{relation['id']}" for element in root.iter()):
                errors.append({"code": "SVG_MISSING_RELATION", "message": f"Missing edge-{relation['id']}."})
        if model.get("layout", {}).get("font_family") and "sans-serif" not in model["layout"]["font_family"]:
            warnings.append({"code": "SVG_FONT_REVIEW", "message": "Custom font requires visual export inspection."})
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "counts": {"ids": len(ids), "text_elements": len(texts), "embedded_images": len(images)},
        "editable_vector": not images and bool(texts),
    }


def render_command(args):
    model = load_json(args.model)
    report = validate_model(model)
    report["model_sha256"] = sha256_file(args.model)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    dump_json(out / "validation.json", report)
    if not report["valid"]:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2
    svg_path = out / "pathway.svg"
    render_model_svg(model, svg_path)
    svg_report = inspect_svg(svg_path, model)
    report["svg_checks"] = svg_report
    report["svg_sha256"] = sha256_file(svg_path)
    report["valid"] = report["valid"] and svg_report["valid"]
    dump_json(out / "model.json", model)
    dump_json(out / "entities.json", model.get("entities", []))
    dump_json(out / "relations.json", model.get("relations", []))
    dump_json(out / "sources.json", model.get("sources", []))
    dump_json(out / "legend.json", legend_data(model))
    dump_json(out / "validation.json", report)
    print(json.dumps({"status": "rendered" if report["valid"] else "invalid_svg", "svg": str(svg_path), "validation": report}, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 3


def detect_exporters(requested_browser=None):
    exporters = []
    if importlib.util.find_spec("cairosvg"):
        exporters.append(("cairosvg", "python-cairosvg"))
    for name in ("rsvg-convert", "inkscape"):
        executable = shutil.which(name)
        if executable:
            exporters.append((name, executable))
    browser = requested_browser or os.environ.get("PATHWAY_BROWSER")
    if not browser:
        for name in ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge", "microsoft-edge"):
            browser = shutil.which(name)
            if browser:
                break
    if browser:
        exporters.append(("browser", browser))
    if importlib.util.find_spec("matplotlib"):
        exporters.append(("matplotlib", "python-matplotlib"))
    return exporters


def png_dimensions(path):
    with open(path, "rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ToolError("PNG signature or IHDR is invalid.")
    return struct.unpack(">II", header[16:24])


def verify_export(path, fmt):
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise ToolError(f"{fmt.upper()} was not created or is empty.")
    if fmt == "png":
        width, height = png_dimensions(path)
        return {"bytes": path.stat().st_size, "width": width, "height": height, "sha256": sha256_file(path)}
    with open(path, "rb") as handle:
        header = handle.read(5)
        handle.seek(max(0, path.stat().st_size - 2048))
        tail = handle.read()
    if header != b"%PDF-":
        raise ToolError("PDF header is invalid.")
    if b"%%EOF" not in tail:
        raise ToolError("PDF EOF marker was not found.")
    return {"bytes": path.stat().st_size, "sha256": sha256_file(path)}


def export_one(svg_path, out_path, fmt, exporter, executable, width, height, timeout=45):
    if exporter == "matplotlib":
        from svg_matplotlib_export import assert_supported_svg
        assert_supported_svg(svg_path)
        # Keep Matplotlib's font cache inside the authorized output area and
        # remove it after export; it is not a deliverable artifact.
        config_dir = Path(out_path).resolve().parent / f".mplconfig-{uuid.uuid4().hex}"
        config_dir.mkdir()
        previous_config = os.environ.get("MPLCONFIGDIR")
        os.environ["MPLCONFIGDIR"] = str(config_dir)
        try:
            from svg_matplotlib_export import render_svg
            render_svg(svg_path, out_path, fmt, width, height)
        finally:
            if previous_config is None:
                os.environ.pop("MPLCONFIGDIR", None)
            else:
                os.environ["MPLCONFIGDIR"] = previous_config
            shutil.rmtree(config_dir, ignore_errors=True)
        return
    if exporter == "cairosvg":
        import cairosvg
        if fmt == "png":
            cairosvg.svg2png(url=str(svg_path), write_to=str(out_path), output_width=width, output_height=height)
        else:
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(out_path), output_width=width, output_height=height)
        return
    svg_path = Path(svg_path).resolve()
    out_path = Path(out_path).resolve()
    if exporter == "rsvg-convert":
        command = [executable, "-f", fmt, "-o", str(out_path), str(svg_path)]
    elif exporter == "inkscape":
        command = [executable, str(svg_path), f"--export-type={fmt}", f"--export-filename={out_path}"]
        if fmt == "png":
            command.extend([f"--export-width={width}", f"--export-height={height}"])
    elif exporter == "browser":
        uri = svg_path.as_uri()
        # A default-mode directory under the requested output tree works both in
        # ordinary runtimes and sandboxes where tempfile's 0700 mode is denied.
        profile = out_path.parent / f".pathway-browser-{uuid.uuid4().hex}"
        profile.mkdir()
        try:
            common = [executable, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={profile}"]
            if fmt == "png":
                command = common + [f"--screenshot={out_path}", f"--window-size={width},{height}", "--force-device-scale-factor=1", "--hide-scrollbars", uri]
            else:
                command = common + ["--no-pdf-header-footer", f"--print-to-pdf={out_path}", uri]
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
            if result.returncode != 0:
                raise ToolError(f"Browser exited {result.returncode}: {(result.stderr or result.stdout)[-1200:]}")
            return
        finally:
            shutil.rmtree(profile, ignore_errors=True)
    else:
        raise ToolError(f"Unsupported exporter: {exporter}")
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    if result.returncode != 0:
        raise ToolError(f"{exporter} exited {result.returncode}: {(result.stderr or result.stdout)[-1200:]}")


def svg_dimensions(svg_path):
    root = ET.parse(svg_path).getroot()
    view_box = root.get("viewBox", "").replace(",", " ").split()
    if len(view_box) == 4:
        return max(1, round(float(view_box[2]))), max(1, round(float(view_box[3])))
    return int(float(root.get("width", "1600"))), int(float(root.get("height", "1000")))


def export_command(args):
    formats = [item.strip().lower() for item in args.formats.split(",") if item.strip()]
    if not formats or any(fmt not in ("png", "pdf") for fmt in formats):
        raise ToolError("--formats must contain png and/or pdf.")
    if not 5 <= args.timeout <= 120:
        raise ToolError("--timeout must be between 5 and 120 seconds.")
    width, height = svg_dimensions(args.svg)
    available = detect_exporters(args.browser)
    report = {"schema_version": "bio-pathway-export/v1", "svg": str(args.svg), "svg_sha256": sha256_file(args.svg), "requested_formats": formats, "exports": {}, "errors": []}
    for fmt in formats:
        output = Path(args.out_dir) / f"pathway.{fmt}"
        output.parent.mkdir(parents=True, exist_ok=True)
        candidates = available if args.exporter == "auto" else [item for item in available if item[0] == args.exporter]
        if args.exporter == "none":
            candidates = []
        if output.exists():
            output.unlink()  # Never let a stale artifact pass as this run's output.
        temporary_output = output.parent / f".pathway-{uuid.uuid4().hex}.{fmt}"
        success = False
        attempts = []
        for exporter, executable in candidates:
            if exporter not in ("cairosvg", "matplotlib") and not executable:
                attempts.append({"exporter": exporter, "status": "unavailable"})
                continue
            try:
                if temporary_output.exists():
                    temporary_output.unlink()
                export_one(args.svg, temporary_output, fmt, exporter, executable, width, height, timeout=args.timeout)
                checks = verify_export(temporary_output, fmt)
                os.replace(temporary_output, output)
                report["exports"][fmt] = {"status": "exported", "path": str(output), "exporter": exporter, "checks": checks, "attempts": attempts}
                success = True
                break
            except Exception as exc:
                attempts.append({"exporter": exporter, "status": "failed", "error": str(exc)})
                if temporary_output.exists():
                    temporary_output.unlink()
        if not success:
            message = f"No exporter produced a valid {fmt.upper()}."
            report["errors"].append({"format": fmt, "message": message, "attempts": attempts})
            report["exports"][fmt] = {"status": "failed", "path": str(output), "attempts": attempts}
    report["valid"] = not report["errors"]
    dump_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 4


def element_snapshots(root):
    """Snapshot each ID without recursively including identified descendants.

    Direct children without IDs are included because they otherwise could change
    without appearing in the ID diff. Ancestor groups therefore do not look
    modified merely because a targeted descendant changed.
    """
    snapshots = {}
    for element in root.iter():
        element_id = element.get("id")
        if not element_id:
            continue
        anonymous_children = []
        for child in list(element):
            if child.get("id"):
                continue
            anonymous_children.append({
                "tag": str(child.tag), "attrib": sorted(child.attrib.items()),
                "text": child.text, "tail": child.tail,
            })
        snapshots[element_id] = json.dumps({
            "tag": str(element.tag), "attrib": sorted(element.attrib.items()),
            "text": element.text, "tail": element.tail,
            "anonymous_children": anonymous_children,
        }, ensure_ascii=False, sort_keys=True)
    return snapshots


def descendant_ids(element):
    return {item.get("id") for item in element.iter() if item.get("id")}


def edit_command(args):
    source = Path(args.source).resolve()
    output = Path(args.out).resolve()
    if source == output:
        raise ToolError("Source and output must differ; preserve the original SVG.")
    model = load_json(args.model)
    model_report = validate_model(model)
    if not model_report["valid"]:
        raise ToolError("The evidence model is invalid; fix it before applying source-preserving edits.")
    operations_doc = load_json(args.operations)
    operations = operations_doc.get("operations") if isinstance(operations_doc, dict) else None
    if not isinstance(operations, list) or not operations:
        raise ToolError("Edit operations must be a non-empty list under 'operations'.")
    if operations_doc.get("case_id") != model.get("case_id"):
        raise ToolError("Edit operations case_id must match the evidence model case_id.")
    if args.case:
        case = load_json(args.case)
        case_identity = case.get("case_id") or case.get("id")
        if not case_identity or case_identity != model.get("case_id"):
            raise ToolError("Edit model and operation case_id must match the formal case identity.")
    known_sources = {source_item.get("id") for source_item in model.get("sources", [])}
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(source, parser=parser)
    root = tree.getroot()
    before_hash = sha256_file(source)
    before = element_snapshots(root)
    applied = []
    allowed_ids = set()
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise ToolError(f"Operation {index} must be an object.")
        target_id = operation.get("target_id")
        matches = [element for element in root.iter() if element.get("id") == target_id]
        if len(matches) != 1:
            raise ToolError(f"Operation {index}: target_id {target_id!r} must resolve exactly once.")
        target = matches[0]
        allowed_ids.update(descendant_ids(target))
        op = operation.get("op")
        if op == "replace_text":
            old, new = operation.get("old"), operation.get("new")
            if not isinstance(old, str) or not old or not isinstance(new, str) or not new:
                raise ToolError(f"Operation {index}: replace_text needs non-empty old/new strings.")
            text_matches = [element for element in target.iter() if element.tag in (svg_tag("text"), svg_tag("tspan")) and element.text == old]
            if len(text_matches) != 1:
                raise ToolError(f"Operation {index}: expected exactly one text node containing old text, found {len(text_matches)}.")
            text_matches[0].text = new
        elif op == "update_attribute":
            attribute, value = operation.get("attribute"), operation.get("value")
            allowed = attribute in {"fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "font-size", "font-style", "font-weight", "transform", "class"} or (isinstance(attribute, str) and attribute.startswith("data-"))
            if not isinstance(attribute, str) or not allowed or attribute.lower().startswith("on"):
                raise ToolError(f"Operation {index}: attribute {attribute!r} is not in the safe presentation allowlist.")
            if not isinstance(value, (str, int, float)):
                raise ToolError(f"Operation {index}: attribute value must be scalar.")
            target.set(attribute, str(value))
        else:
            raise ToolError(f"Operation {index}: unsupported op {op!r}.")
        if not isinstance(operation.get("reason"), str) or not operation.get("reason", "").strip():
            raise ToolError(f"Operation {index}: a reason is required.")
        refs = operation.get("source_refs")
        if not isinstance(refs, list) or not refs:
            raise ToolError(f"Operation {index}: source_refs are required.")
        for ref in refs:
            if not isinstance(ref, dict) or ref.get("source_id") not in known_sources or not isinstance(ref.get("locator"), str) or not ref.get("locator", "").strip():
                raise ToolError(f"Operation {index}: each source_ref must name a declared source and precise locator.")
        applied.append(operation)
    in_memory_after = element_snapshots(root)
    unexpected = sorted({element_id for element_id in set(before) | set(in_memory_after) if before.get(element_id) != in_memory_after.get(element_id)} - allowed_ids)
    if unexpected:
        raise ToolError(f"Edit would change untargeted IDs: {unexpected}")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output.with_name(f".{output.name}.{uuid.uuid4().hex}.tmp")
    try:
        # Do not reindent: source-preserving edits must not rewrite mixed text whitespace.
        tree.write(temporary_output, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
        reparsed = ET.parse(temporary_output).getroot()
        final_snapshots = element_snapshots(reparsed)
        changed_ids = {element_id for element_id in set(before) | set(final_snapshots) if before.get(element_id) != final_snapshots.get(element_id)}
        unexpected = sorted(changed_ids - allowed_ids)
        if unexpected:
            raise ToolError(f"Serialized edit changes untargeted IDs: {unexpected}")
        svg_checks = inspect_svg(temporary_output)
        if not svg_checks["valid"]:
            raise ToolError(f"Edited SVG failed structural inspection: {svg_checks['errors']}")
        os.replace(temporary_output, output)
    finally:
        if temporary_output.exists():
            temporary_output.unlink()
    report = {
        "schema_version": "bio-pathway-edit/v1",
        "case_id": operations_doc.get("case_id"),
        "model_sha256": sha256_file(args.model),
        "source": str(source), "output": str(output),
        "before_sha256": before_hash, "after_sha256": sha256_file(output),
        "operations": applied, "changed_ids": sorted(changed_ids), "unexpected_changed_ids": unexpected,
        "source_preservation": {"passed": True, "unchanged_id_count": len((set(before) & set(final_snapshots)) - changed_ids)},
        "svg_checks": svg_checks,
    }
    dump_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def find_output_contract(value):
    if isinstance(value, dict):
        if "output_contract" in value:
            return value["output_contract"]
        for nested in value.values():
            found = find_output_contract(nested)
            if found is not None:
                return found
    elif isinstance(value, list):
        for nested in value:
            found = find_output_contract(nested)
            if found is not None:
                return found
    return None


def contract_fields(contract):
    if contract is None:
        return []
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("key") or item.get("id")
                if isinstance(name, str):
                    fields.append(name)
        return list(dict.fromkeys(fields))
    if not isinstance(contract, dict):
        return []
    fields = contract.get("fields")
    if isinstance(fields, dict):
        return list(fields)
    if isinstance(fields, list):
        return contract_fields(fields)
    properties = contract.get("properties")
    if isinstance(properties, dict):
        return list(properties)
    # A direct field mapping may legitimately use names such as title, type,
    # required, or version. Only treat the object as schema metadata when it
    # declares an object schema without a properties/fields wrapper.
    if contract.get("type") == "object" or "$schema" in contract:
        return []
    return list(contract)


def optional_contract_fields(contract, fields):
    optional = set()
    if isinstance(contract, dict):
        declared = contract.get("fields") if isinstance(contract.get("fields"), (dict, list)) else contract.get("properties")
        if isinstance(declared, dict):
            for name, spec in declared.items():
                if isinstance(spec, dict) and (spec.get("required") is False or spec.get("optional") is True):
                    optional.add(name)
        if isinstance(contract.get("required"), list):
            optional.update(set(fields) - set(contract["required"]))
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict) and (item.get("required") is False or item.get("optional") is True):
                name = item.get("name") or item.get("key") or item.get("id")
                if name:
                    optional.add(name)
    return optional


def contract_path_problems(values, out_dir):
    problems = []
    path_keys = ("path", "file", "source", "export", "svg", "png", "pdf", "artifact", "editable", "record")
    suffixes = {".svg", ".png", ".pdf", ".json", ".csv", ".md", ".txt", ".pptx", ".drawio"}

    def visit(value, key):
        if isinstance(value, dict):
            for child_key, child in value.items():
                visit(child, str(child_key))
            return
        if isinstance(value, list):
            for child in value:
                visit(child, key)
            return
        if not isinstance(value, str) or not any(token in key.casefold() for token in path_keys):
            return
        if not value.strip():
            problems.append({"field": key, "path": value, "problem": "path is empty"})
            return
        if Path(value).suffix.casefold() not in suffixes:
            return
        candidate = Path(value)
        resolved = (out_dir / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
        try:
            resolved.relative_to(out_dir.resolve())
        except ValueError:
            problems.append({"field": key, "path": value, "problem": "path escapes the output directory"})
            return
        if not resolved.is_file():
            problems.append({"field": key, "path": value, "problem": "file does not exist"})
    visit(values, "")
    return problems


def artifact_records(out_dir):
    records = []
    for path in sorted(out_dir.rglob("*")):
        if not path.is_file() or path.name == "result.json" or path.name.endswith(".tmp"):
            continue
        records.append({"path": path.relative_to(out_dir).as_posix(), "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    return records


def finalize_command(args):
    model = load_json(args.model)
    case = load_json(args.case)
    values = load_json(args.contract_values)
    if not isinstance(values, dict):
        raise ToolError("contract_values.json must contain a JSON object.")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # Edit-only workflows may not have called render; retain the same evidence
    # ledgers without regenerating or altering the edited SVG.
    for filename, key in (("model.json", None), ("sources.json", "sources"), ("entities.json", "entities"), ("relations.json", "relations")):
        target = out / filename
        if not target.is_file():
            dump_json(target, model if key is None else model.get(key, []))
    if not (out / "legend.json").is_file():
        dump_json(out / "legend.json", legend_data(model))
    contract = find_output_contract(case)
    fields = contract_fields(contract)
    optional = optional_contract_fields(contract, fields)
    case_identity = case.get("case_id") or case.get("id")
    issues = []

    def issue(code, message, subject="case:finalization"):
        issues.append({"code": code, "message": message, "subject_id": subject})

    current_model_report = validate_model(model)
    current_model_hash = sha256_file(args.model)
    if not current_model_report["valid"]:
        issue("MODEL_INVALID", f"Current model validation failed: {current_model_report['errors']}")
    if contract is None:
        issue("CONTRACT_MISSING", "The formal case has no discoverable output_contract.")
    elif not fields:
        issue("CONTRACT_UNREADABLE", "The output_contract has no fields in a supported structure.")
    if not case_identity:
        issue("CASE_ID_MISSING", "The formal case itself has no non-empty case_id or id; the model identity is not used as a fallback.", "case:identity")
    elif model.get("case_id") != case_identity:
        issue("CASE_ID_MISMATCH", f"Model case_id {model.get('case_id')!r} differs from formal case identity {case_identity!r}.", "case:identity")

    missing = [field for field in fields if field not in values or ((values[field] is None or (isinstance(values[field], str) and not values[field].strip())) and field not in optional)]
    contract_results = {field: values.get(field) for field in fields}
    for key, value in values.items():
        if key not in contract_results:
            contract_results[key] = value
    for field in missing:
        issue("CONTRACT_FIELD_MISSING", f"Required contract field {field!r} is absent or null.", f"contract:{field}")
    for problem in contract_path_problems(contract_results, out):
        issue("CONTRACT_PATH_INVALID", f"Contract path {problem['path']!r}: {problem['problem']}.", f"contract:{problem['field']}")

    edit_report = load_json(args.edit_report) if args.edit_report else None
    validation_path = out / "validation.json"
    validation = load_json(validation_path) if validation_path.is_file() else None
    if edit_report and validation is None:
        validation = {
            "valid": bool(edit_report.get("svg_checks", {}).get("valid") and edit_report.get("source_preservation", {}).get("passed")),
            "model_sha256": edit_report.get("model_sha256"),
            "svg_sha256": edit_report.get("after_sha256"),
            "errors": edit_report.get("svg_checks", {}).get("errors", []),
            "warnings": edit_report.get("svg_checks", {}).get("warnings", []),
            "svg_checks": edit_report.get("svg_checks"),
            "source_preservation": edit_report.get("source_preservation"),
        }
        dump_json(validation_path, validation)
    if validation is None:
        issue("VALIDATION_MISSING", "validation.json is required; an edit report may supply it through --edit-report.")
    elif not validation.get("valid"):
        issue("VALIDATION_INVALID", "The model/SVG validation report is not valid.")

    svg_path = out / "pathway.svg"
    current_svg_hash = None
    if not svg_path.is_file():
        issue("PRIMARY_SVG_MISSING", "The primary editable pathway.svg is missing.")
    else:
        current_svg_hash = sha256_file(svg_path)
        svg_report = inspect_svg(svg_path, None if edit_report else model)
        if not svg_report["valid"]:
            issue("PRIMARY_SVG_INVALID", f"Primary SVG inspection failed: {svg_report['errors']}.")
    if validation is not None:
        if validation.get("model_sha256") != current_model_hash:
            issue("VALIDATION_MODEL_MISMATCH", "validation.json does not bind to the current model file.")
        if current_svg_hash is not None and validation.get("svg_sha256") != current_svg_hash:
            issue("VALIDATION_SVG_MISMATCH", "validation.json does not bind to the current pathway.svg.")
    if edit_report and current_svg_hash is not None and edit_report.get("after_sha256") != current_svg_hash:
        issue("EDIT_REPORT_SVG_MISMATCH", "The edit report after_sha256 does not match the current pathway.svg.")

    export_path = out / "export_report.json"
    export_report = load_json(export_path) if export_path.is_file() else None
    required_formats = [item.strip().lower() for item in args.require_formats.split(",") if item.strip()]
    if export_report is None:
        issue("EXPORT_REPORT_MISSING", "export_report.json is required for honest export status.")
    elif not export_report.get("valid"):
        issue("EXPORT_REPORT_INVALID", "The export report records a failed export.")
    if export_report is not None and current_svg_hash is not None and export_report.get("svg_sha256") != current_svg_hash:
        issue("EXPORT_SVG_MISMATCH", "export_report.json does not bind to the current pathway.svg.")
    if export_report is not None:
        for fmt in required_formats:
            exported = export_report.get("exports", {}).get(fmt, {})
            artifact = out / f"pathway.{fmt}"
            if exported.get("status") != "exported" or not artifact.is_file():
                issue("EXPORT_MISSING", f"Required {fmt.upper()} export is absent or not marked exported.")
                continue
            try:
                verify_export(artifact, fmt)
                if exported.get("checks", {}).get("sha256") != sha256_file(artifact):
                    issue("EXPORT_HASH_MISMATCH", f"Current {fmt.upper()} hash differs from export_report.json.")
            except ToolError as exc:
                issue("EXPORT_INVALID", f"Required {fmt.upper()} export is invalid: {exc}")

    uncertainties = list(model.get("uncertainties", []))
    for item in uncertainties:
        if item.get("category") in {"execution_failure", "missing_material", "export_limitation"} and item.get("status") != "resolved":
            issue("UNRESOLVED_LIMITATION", f"Unresolved {item.get('category')}: {item.get('issue')}", item.get("subject_id", "case:uncertainty"))

    change_records = list(model.get("change_records", []))
    edit_provenance = None
    if edit_report:
        if edit_report.get("case_id") != case_identity:
            issue("EDIT_CASE_MISMATCH", "Edit report case_id differs from the formal case identity.")
        if not edit_report.get("source_preservation", {}).get("passed"):
            issue("EDIT_PRESERVATION_FAILED", "The edit report does not confirm source preservation.")
        for index, operation in enumerate(edit_report.get("operations", []), start=1):
            change_records.append({"id": f"edit_{index}", "target_id": operation.get("target_id"), "action": operation.get("op"), "reason": operation.get("reason"), "source_refs": operation.get("source_refs", [])})
        edit_provenance = {key: edit_report.get(key) for key in ("before_sha256", "after_sha256", "changed_ids", "source_preservation")}

    computed_diagnostics = {
        "case_id": case_identity,
        "status": "complete",  # replaced below after all checks
        "primary_result": "pathway.svg" if svg_path.is_file() else None,
        "contract_results": contract_results,
        "output_contract": contract,
        "missing_contract_fields": missing,
        "sources": model.get("sources", []),
        "uncertainties": uncertainties,
        "change_records": change_records,
        "validation": validation,
        "export_checks": export_report,
        "edit_provenance": edit_provenance,
        "artifacts": [],
    }
    reserved_diagnostic_keys = set(computed_diagnostics) | {"contract_value_conflicts", "finalization_issues"}
    conflicts = sorted(reserved_diagnostic_keys & set(contract_results))
    if conflicts:
        issue("CONTRACT_FIELD_COLLISION", f"Contract fields collide with diagnostic keys; original values are retained in contract_results and computed values are explicit at top level: {conflicts}.")
    for item in issues:
        uncertainties.append({"id": f"final_{len(uncertainties) + 1}", "category": "execution_failure", "subject_id": item["subject_id"], "issue": f"{item['code']}: {item['message']}", "status": "unresolved"})
    status = model.get("status", "partial")
    if issues and status != "failed":
        status = "partial"
    computed_diagnostics["status"] = status
    computed_diagnostics["uncertainties"] = uncertainties
    computed_diagnostics["contract_value_conflicts"] = conflicts
    result = dict(contract_results)
    result.update(computed_diagnostics)
    result["finalization_issues"] = issues
    result["artifacts"] = artifact_records(out)
    dump_json(out / "result.json", result)
    print(json.dumps({"result": str(out / "result.json"), "status": status, "missing_contract_fields": missing, "contract_fields": fields, "issues": [item["code"] for item in issues]}, ensure_ascii=False, indent=2))
    return 3 if status != "complete" and not args.allow_partial else 0


def hash_command(args):
    records = []
    for item in args.paths:
        path = Path(item)
        if not path.is_file():
            raise ToolError(f"Not a file: {item}")
        records.append({"path": str(path), "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    print(json.dumps(records, ensure_ascii=False, indent=2))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Evidence-bound biological pathway SVG toolkit")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Validate an evidence model")
    check.add_argument("--model", required=True)
    check.add_argument("--report")
    render = sub.add_parser("render", help="Validate and render editable SVG and ledgers")
    render.add_argument("--model", required=True)
    render.add_argument("--out", required=True)
    export = sub.add_parser("export", help="Render real PNG/PDF using available tools")
    export.add_argument("--svg", required=True)
    export.add_argument("--out-dir", required=True)
    export.add_argument("--formats", default="png,pdf")
    export.add_argument("--report", required=True)
    export.add_argument("--exporter", choices=["auto", "cairosvg", "rsvg-convert", "inkscape", "browser", "matplotlib", "none"], default="auto")
    export.add_argument("--browser", help="Explicit browser executable or PATHWAY_BROWSER environment variable")
    export.add_argument("--timeout", type=int, default=45, help="Per-exporter timeout in seconds (5-120, default 45)")
    edit = sub.add_parser("edit", help="Apply narrowly scoped source-preserving SVG edits")
    edit.add_argument("--source", required=True)
    edit.add_argument("--model", required=True, help="Evidence model used to validate case identity and source references")
    edit.add_argument("--case", help="Optional formal case.json for an additional identity check")
    edit.add_argument("--operations", required=True)
    edit.add_argument("--out", required=True)
    edit.add_argument("--report", required=True)
    finalize = sub.add_parser("finalize", help="Preserve original output contract and write result.json")
    finalize.add_argument("--model", required=True)
    finalize.add_argument("--case", required=True)
    finalize.add_argument("--contract-values", required=True)
    finalize.add_argument("--out", required=True)
    finalize.add_argument("--edit-report", help="Optional source-preserving edit report to merge into validation and change records")
    finalize.add_argument("--require-formats", default="png,pdf", help="Comma-separated required exports; default png,pdf")
    finalize.add_argument("--allow-partial", action="store_true")
    hash_parser = sub.add_parser("hash", help="Compute source-file hashes")
    hash_parser.add_argument("--paths", nargs="+", required=True)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            report = validate_model(load_json(args.model))
            if args.report:
                dump_json(args.report, report)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["valid"] else 2
        if args.command == "render":
            return render_command(args)
        if args.command == "export":
            return export_command(args)
        if args.command == "edit":
            return edit_command(args)
        if args.command == "finalize":
            return finalize_command(args)
        if args.command == "hash":
            return hash_command(args)
        parser.error("Unknown command")
    except ToolError as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError, ET.ParseError) as exc:
        print(json.dumps({"status": "error", "message": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
