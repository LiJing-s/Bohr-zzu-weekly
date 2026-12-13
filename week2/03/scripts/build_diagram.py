#!/usr/bin/env python3
"""Build an editable, source-bound biological mechanism diagram from JSON.

Requires Python 3 and Matplotlib. The JSON specification, not domain guesses,
controls all scientific content. See references/specification.md.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import struct
import sys
import textwrap
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any

RELATION_STYLES = {
    "activation": {"color": "#2463A7", "linestyle": "-", "arrow": "-|>", "label": "Activation"},
    "inhibition": {"color": "#B83232", "linestyle": "-", "arrow": "-[", "label": "Inhibition"},
    "binding": {"color": "#4A5568", "linestyle": "-", "arrow": "-", "label": "Binding"},
    "phosphorylation": {"color": "#6B46C1", "linestyle": "-", "arrow": "-|>", "label": "Phosphorylation"},
    "ubiquitination": {"color": "#805AD5", "linestyle": (0, (5, 2)), "arrow": "-|>", "label": "Ubiquitination"},
    "recruitment": {"color": "#247A52", "linestyle": "-", "arrow": "->", "label": "Recruitment"},
    "transport": {"color": "#C05621", "linestyle": (0, (4, 2)), "arrow": "-|>", "label": "Transport"},
    "modification": {"color": "#7B341E", "linestyle": (0, (2, 2)), "arrow": "-|>", "label": "Other modification"},
    "unknown": {"color": "#687385", "linestyle": (0, (2, 2)), "arrow": "-", "label": "Unspecified relation"},
}
ENTITY_COLORS = {
    "gene": "#E7F0FB",
    "protein": "#E8F5E9",
    "receptor": "#FFF0D9",
    "complex": "#F0E7FA",
    "metabolite": "#FFF7CC",
    "cell_type": "#E6FFFA",
    "other": "#F1F3F5",
}
ENTITY_TYPES = set(ENTITY_COLORS)
DIRECTIONS = {"source_to_target", "bidirectional", "undirected", "unknown"}
CERTAINTIES = {"certain", "inferred", "uncertain"}


class SpecError(ValueError):
    """A scientific specification or export contract is invalid."""


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def evidence_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, dict):
        return ""
    parts = [str(value.get(key, "")).strip() for key in ("citation", "locator", "version")]
    return " | ".join(part for part in parts if part)


def validate_spec(spec: dict[str, Any]) -> list[str]:
    """Raise on unsafe scientific mappings; return non-fatal quality warnings."""
    problems: list[str] = []
    notices: list[str] = []
    if not isinstance(spec, dict):
        raise SpecError("The diagram specification must be a JSON object.")
    if not str(spec.get("case_id", "")).strip():
        problems.append("case_id is required")
    if not str(spec.get("title", "")).strip():
        problems.append("title is required")

    compartments = spec.get("compartments", [])
    entities = spec.get("entities", [])
    relations = spec.get("relations", [])
    if not isinstance(compartments, list) or not isinstance(entities, list) or not isinstance(relations, list):
        raise SpecError("compartments, entities and relations must be arrays.")
    if not entities:
        problems.append("at least one entity is required")

    compartment_ids: set[str] = set()
    for item in compartments:
        cid = str(item.get("id", "")).strip()
        if not cid:
            problems.append("compartment with missing id")
            continue
        if cid in compartment_ids:
            problems.append(f"duplicate compartment id: {cid}")
        compartment_ids.add(cid)
        bounds = item.get("bounds")
        valid = isinstance(bounds, list) and len(bounds) == 4
        if valid:
            valid = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in bounds)
        if not valid:
            problems.append(f"compartment {cid}: bounds must contain four numbers")
            continue
        x, y, width, height = bounds
        if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > 1 or y + height > 1:
            problems.append(f"compartment {cid}: bounds must lie inside the normalized canvas")
        if not evidence_text(item.get("evidence")):
            notices.append(f"compartment {cid}: no direct evidence locator; layout may be presentational")

    entity_ids: set[str] = set()
    labels: dict[str, list[str]] = defaultdict(list)
    for item in entities:
        eid = str(item.get("id", "")).strip()
        if not eid:
            problems.append("entity with missing id")
            continue
        if eid in entity_ids:
            problems.append(f"duplicate entity id: {eid}")
        entity_ids.add(eid)
        label = str(item.get("label", "")).strip()
        if not label:
            problems.append(f"entity {eid}: label is required")
        labels[label].append(eid)
        entity_type = item.get("entity_type", "other")
        if entity_type not in ENTITY_TYPES:
            notices.append(f"entity {eid}: unrecognized entity_type {entity_type!r}; rendered as other")
        compartment = item.get("compartment")
        if compartment and compartment not in compartment_ids:
            problems.append(f"entity {eid}: unknown compartment {compartment}")
        position = item.get("position")
        if position is not None:
            if not isinstance(position, list) or len(position) != 2 or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in position
            ):
                problems.append(f"entity {eid}: position must contain two normalized numbers")
        if not evidence_text(item.get("evidence")):
            problems.append(f"entity {eid}: evidence with citation/locator is required")
    for label, ids in labels.items():
        if label and len(ids) > 1:
            notices.append(f"ambiguous label {label!r} is intentionally retained for distinct IDs: {', '.join(ids)}")

    relation_ids: set[str] = set()
    for item in relations:
        rid = str(item.get("id", "")).strip()
        if not rid:
            problems.append("relation with missing id")
            continue
        if rid in relation_ids:
            problems.append(f"duplicate relation id: {rid}")
        relation_ids.add(rid)
        source, target = item.get("source"), item.get("target")
        if source not in entity_ids:
            problems.append(f"relation {rid}: unknown source entity {source}")
        if target not in entity_ids:
            problems.append(f"relation {rid}: unknown target entity {target}")
        if source == target and not item.get("allow_self_loop", False):
            problems.append(f"relation {rid}: self-loop requires allow_self_loop=true")
        relation_type = item.get("type", "unknown")
        if relation_type not in RELATION_STYLES:
            problems.append(f"relation {rid}: unsupported type {relation_type}")
        direction = item.get("direction")
        if direction not in DIRECTIONS:
            problems.append(f"relation {rid}: direction must be one of {sorted(DIRECTIONS)}; use unknown when absent")
        label_position = item.get("label_position")
        if label_position is not None and (not isinstance(label_position, list) or len(label_position) != 2 or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in label_position
        )):
            problems.append(f"relation {rid}: label_position must contain two normalized numbers")
        certainty = item.get("certainty", "certain")
        if certainty not in CERTAINTIES:
            problems.append(f"relation {rid}: certainty must be one of {sorted(CERTAINTIES)}")
        if relation_type == "unknown" and direction != "unknown":
            notices.append(f"relation {rid}: unspecified relation type is shown with a known endpoint direction")
        if not evidence_text(item.get("evidence")):
            problems.append(f"relation {rid}: evidence with citation/locator is required")
        if direction == "unknown" and certainty == "certain":
            problems.append(f"relation {rid}: unknown direction cannot have certain certainty")

    mapping = spec.get("data_mapping", {})
    if not isinstance(mapping, dict):
        problems.append("data_mapping must be an object")
        mapping = {}
    for channel in ("node_color", "node_size"):
        rule = mapping.get(channel)
        if rule is None:
            continue
        if not isinstance(rule, dict):
            problems.append(f"data_mapping.{channel} must be an object")
            continue
        field = rule.get("field")
        if not field:
            problems.append(f"data_mapping.{channel}.field is required")
            continue
        low, high = rule.get("vmin"), rule.get("vmax")
        if not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or low >= high:
            problems.append(f"data_mapping.{channel} requires numeric vmin < vmax")
        for item in entities:
            eid = item.get("id", "<missing>")
            if field not in item:
                notices.append(f"entity {eid}: no {field!r} value; default {channel} is used")
                continue
            value = item[field]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                problems.append(f"entity {eid}: mapped field {field!r} must be a finite number")
            elif isinstance(low, (int, float)) and isinstance(high, (int, float)) and not low <= value <= high:
                problems.append(f"entity {eid}: {field}={value} lies outside declared scale [{low}, {high}]")
        if channel == "node_color":
            for item in entities:
                if item.get("color") and item.get(field) is not None:
                    problems.append(f"entity {item.get('id')}: explicit color conflicts with node_color data mapping")

    if problems:
        raise SpecError("Invalid diagram specification:\n- " + "\n- ".join(problems))
    return notices


def relation_ranks(spec: dict[str, Any]) -> dict[str, int]:
    ranks = {item["id"]: int(item.get("layout_rank", 0)) for item in spec["entities"]}
    directed = [
        item for item in spec["relations"]
        if item.get("direction") == "source_to_target" and item["source"] in ranks and item["target"] in ranks
    ]
    for _ in range(max(0, len(ranks) - 1)):
        changed = False
        for edge in directed:
            if edge.get("feedback"):
                continue
            candidate = ranks[edge["source"]] + 1
            if candidate > ranks[edge["target"]]:
                ranks[edge["target"]] = candidate
                changed = True
        if not changed:
            break
    return ranks


def assign_positions(spec: dict[str, Any], notices: list[str]) -> dict[str, Any]:
    result = copy.deepcopy(spec)
    ranks = relation_ranks(result)
    compartment_bounds = {item["id"]: item["bounds"] for item in result.get("compartments", [])}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in result["entities"]:
        if item.get("position") is None:
            groups[item.get("compartment", "__canvas__")].append(item)
    for compartment, items in groups.items():
        bounds = compartment_bounds.get(compartment, [0.08, 0.18, 0.84, 0.70])
        if compartment == "__canvas__" and result.get("compartments"):
            notices.append("entities without a compartment use canvas auto-layout; inspect possible compartment overlap")
        by_rank: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for item in items:
            by_rank[ranks[item["id"]]].append(item)
        ordered_ranks = sorted(by_rank)
        x, y, width, height = bounds
        for rank_index, rank in enumerate(ordered_ranks):
            row = sorted(by_rank[rank], key=lambda entry: entry["id"])
            for row_index, item in enumerate(row):
                px = x + width * (rank_index + 1) / (len(ordered_ranks) + 1)
                py = y + height * (row_index + 1) / (len(row) + 1)
                item["position"] = [round(px, 6), round(py, 6)]
    for item in result["entities"]:
        compartment = item.get("compartment")
        if compartment in compartment_bounds and item.get("position"):
            x, y, width, height = compartment_bounds[compartment]
            px, py = item["position"]
            if not (x <= px <= x + width and y <= py <= y + height):
                notices.append(f"entity {item['id']}: position lies outside declared compartment {compartment}")
    return result


def node_geometry(item: dict[str, Any], spec: dict[str, Any]) -> tuple[float, float]:
    label = str(item["label"])
    width = max(0.105, min(0.22, 0.0095 * max(len(line) for line in label.splitlines())))
    height = 0.065 + 0.022 * max(0, len(label.splitlines()) - 1)
    rule = spec.get("data_mapping", {}).get("node_size")
    if rule and isinstance(item.get(rule["field"]), (int, float)):
        fraction = (item[rule["field"]] - rule["vmin"]) / (rule["vmax"] - rule["vmin"])
        factor = 0.85 + 0.35 * fraction
        width, height = width * factor, height * factor
    return width, height


def layout_issues(spec: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    boxes = []
    for item in spec["entities"]:
        width, height = node_geometry(item, spec)
        x, y = item["position"]
        boxes.append((item["id"], x - width / 2, y - height / 2, x + width / 2, y + height / 2))
        if max(len(line) for line in str(item["label"]).splitlines()) > 24:
            issues.append(f"entity {item['id']}: long label requires manual inspection")
    for index, first in enumerate(boxes):
        for second in boxes[index + 1:]:
            if first[1] < second[3] and first[3] > second[1] and first[2] < second[4] and first[4] > second[2]:
                issues.append(f"node overlap: {first[0]} and {second[0]}")
    return issues


def choose_font(spec: dict[str, Any], notices: list[str]) -> tuple[str, str, list[str]]:
    from matplotlib import font_manager, ft2font

    canvas = spec.get("canvas", {})
    requested = canvas.get("font_candidates", [
        "Arial", "Helvetica", "Noto Sans CJK SC", "Source Han Sans SC",
        "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "DejaVu Sans",
    ])
    if isinstance(requested, str):
        requested = [requested]
    installed: dict[str, str] = {}
    for entry in font_manager.fontManager.ttflist:
        if entry.name not in installed or entry.style == "normal":
            installed[entry.name] = entry.fname
    texts = [str(spec.get("title", ""))]
    texts += [str(item.get("label", "")) for item in spec.get("compartments", [])]
    texts += [str(item.get("label", "")) for item in spec["entities"]]
    texts += [str(item.get("label", "")) for item in spec["relations"]]
    characters = sorted({char for text in texts for char in text if not char.isspace()})
    candidates = requested + [name for name in installed if name not in requested]
    best: tuple[int, int, str, str, list[str]] | None = None
    for priority, name in enumerate(candidates):
        path = installed.get(name)
        if not path:
            continue
        try:
            face = ft2font.FT2Font(path)
            missing = [char for char in characters if face.get_char_index(ord(char)) == 0]
        except Exception:
            continue
        score = -len(missing)
        candidate = (score, -priority, name, path, missing)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
        if not missing and priority < len(requested):
            break
    if best is None:
        raise SpecError("No usable TrueType font was found by Matplotlib.")
    _, _, name, path, missing = best
    if missing:
        notices.append(f"font {name!r} lacks glyphs for: {' '.join(missing[:30])}")
    return name, path, missing


def render_diagram(spec: dict[str, Any], output: Path, notices: list[str]) -> dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib import lines as mlines
    from matplotlib import patches as mpatches
    from matplotlib import colors as mcolors

    font_name, font_path, missing_glyphs = choose_font(spec, notices)
    matplotlib.rcParams.update({
        "font.family": font_name,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.hashsalt": "bio-mechanism-pathway",
    })
    canvas = spec.get("canvas", {})
    width_px, height_px = int(canvas.get("width_px", 1400)), int(canvas.get("height_px", 900))
    dpi = int(canvas.get("dpi", 160))
    if min(width_px, height_px, dpi) <= 0:
        raise SpecError("canvas width_px, height_px and dpi must be positive")
    background = canvas.get("background", "#FFFFFF")
    figure = plt.figure(figsize=(width_px / dpi, height_px / dpi), dpi=dpi, facecolor=background)
    axis = figure.add_axes([0.035, 0.075, 0.715, 0.835])
    axis.set(xlim=(0, 1), ylim=(0, 1))
    axis.axis("off")
    legend_axis = figure.add_axes([0.775, 0.075, 0.205, 0.835])
    legend_axis.set(xlim=(0, 1), ylim=(0, 1))
    legend_axis.axis("off")
    figure.text(0.035, 0.955, spec["title"], ha="left", va="top", fontsize=18, fontweight="bold", gid="figure:title")

    compartment_order = sorted(spec.get("compartments", []), key=lambda item: item["bounds"][2] * item["bounds"][3], reverse=True)
    for index, item in enumerate(compartment_order):
        x, y, width, height = item["bounds"]
        color = item.get("color", "#A0AEC0")
        patch = mpatches.Rectangle(
            (x, y), width, height, facecolor=color, edgecolor=color,
            alpha=0.12, linewidth=1.2, linestyle="--", zorder=0,
        )
        patch.set_gid(f"compartment:{item['id']}:shape")
        axis.add_patch(patch)
        text = axis.text(x + 0.008, y + height - 0.012, item.get("label", item["id"]),
                         ha="left", va="top", fontsize=9, color="#4A5568", zorder=1)
        text.set_gid(f"compartment:{item['id']}:label")

    positions = {item["id"]: item["position"] for item in spec["entities"]}
    ranks = relation_ranks(spec)
    for item in spec["relations"]:
        source, target = item["source"], item["target"]
        style = RELATION_STYLES[item.get("type", "unknown")]
        direction = item["direction"]
        arrow = style["arrow"]
        if direction == "source_to_target" and arrow == "-":
            arrow = "-|>"
        if direction == "bidirectional":
            arrow = "<->" if style["arrow"] != "-" else "<->"
        elif direction in {"undirected", "unknown"}:
            arrow = "-"
        certainty = item.get("certainty", "certain")
        linestyle = (0, (2, 2)) if certainty == "uncertain" else style["linestyle"]
        curvature = float(item.get("curvature", 0.22 if item.get("feedback") or ranks[source] >= ranks[target] else 0.0))
        patch = mpatches.FancyArrowPatch(
            positions[source], positions[target], arrowstyle=arrow,
            mutation_scale=17, linewidth=1.8, color=style["color"], linestyle=linestyle,
            connectionstyle=f"arc3,rad={curvature}", shrinkA=18, shrinkB=18,
            zorder=2, transform=axis.transData,
        )
        patch.set_gid(f"relation:{item['id']}:edge")
        axis.add_patch(patch)
        sx, sy = positions[source]
        tx, ty = positions[target]
        label = item.get("label", {"phosphorylation": "P", "ubiquitination": "Ub"}.get(item.get("type"), ""))
        if direction == "unknown":
            label = (label + " " if label else "") + "direction ?"
        elif certainty != "certain":
            label = (label + " " if label else "") + ("?" if certainty == "uncertain" else "inferred")
        if label:
            lx, ly = item.get("label_position", [(sx + tx) / 2, (sy + ty) / 2 + (0.04 if curvature == 0 else 0.07)])
            text = axis.text(lx, ly, label, ha="center", va="center", fontsize=8, color=style["color"], zorder=5,
                             bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.88, "pad": 1.0})
            text.set_gid(f"relation:{item['id']}:label")

    color_rule = spec.get("data_mapping", {}).get("node_color")
    color_map = matplotlib.colormaps[color_rule.get("cmap", "viridis")] if color_rule else None
    normalizer = mcolors.Normalize(color_rule["vmin"], color_rule["vmax"]) if color_rule else None
    for item in spec["entities"]:
        x, y = item["position"]
        width, height = node_geometry(item, spec)
        entity_type = item.get("entity_type", "other")
        facecolor = ENTITY_COLORS.get(entity_type, ENTITY_COLORS["other"])
        if color_rule and isinstance(item.get(color_rule["field"]), (int, float)):
            facecolor = color_map(normalizer(item[color_rule["field"]]))
        elif item.get("color"):
            facecolor = item["color"]
        edgecolor = item.get("border_color", "#2D3748")
        if entity_type in {"complex", "metabolite"}:
            shape = mpatches.Ellipse((x, y), width, height, facecolor=facecolor, edgecolor=edgecolor, linewidth=1.3, zorder=3)
        else:
            shape = mpatches.FancyBboxPatch(
                (x - width / 2, y - height / 2), width, height,
                boxstyle="round,pad=0.008,rounding_size=0.015",
                facecolor=facecolor, edgecolor=edgecolor, linewidth=1.3, zorder=3,
            )
        shape.set_gid(f"entity:{item['id']}:shape")
        axis.add_patch(shape)
        label = "\n".join(textwrap.fill(line, width=20) for line in str(item["label"]).splitlines())
        red, green, blue = mcolors.to_rgb(facecolor)
        luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        label_color = "#FFFFFF" if luminance < 0.45 else "#17202A"
        text = axis.text(x, y, label, ha="center", va="center", fontsize=9, color=label_color, zorder=4)
        text.set_gid(f"entity:{item['id']}:label")

    legend_axis.text(0.0, 0.99, spec.get("legend_title", "Legend"), ha="left", va="top", fontsize=12, fontweight="bold")
    y = 0.94
    present_types = []
    for relation in spec["relations"]:
        relation_type = relation.get("type", "unknown")
        if relation_type not in present_types:
            present_types.append(relation_type)
    for relation_type in present_types:
        style = RELATION_STYLES[relation_type]
        line = mlines.Line2D([0.02, 0.25], [y, y], color=style["color"], linewidth=1.8,
                             linestyle=style["linestyle"], transform=legend_axis.transAxes)
        legend_axis.add_line(line)
        if style["arrow"] == "-|>":
            legend_axis.text(0.25, y, "▶", ha="left", va="center", fontsize=8, color=style["color"])
        elif style["arrow"] == "-[":
            legend_axis.text(0.25, y, "⊣", ha="left", va="center", fontsize=11, color=style["color"])
        legend_axis.text(0.36, y, style["label"], ha="left", va="center", fontsize=8)
        y -= 0.055
    if any(item.get("certainty") == "uncertain" or item.get("direction") == "unknown" for item in spec["relations"]):
        legend_axis.add_line(mlines.Line2D([0.02, 0.25], [y, y], color="#687385", linewidth=1.5,
                                           linestyle=(0, (2, 2)), transform=legend_axis.transAxes))
        legend_axis.text(0.36, y, "Dashed + ?: uncertain", ha="left", va="center", fontsize=8)
        y -= 0.065
    present_entities = []
    for entity in spec["entities"]:
        entity_type = entity.get("entity_type", "other")
        if entity_type not in present_entities:
            present_entities.append(entity_type)
    if present_entities and not color_rule:
        legend_axis.text(0.0, y, "Entity types", ha="left", va="center", fontsize=9, fontweight="bold")
        y -= 0.045
        for entity_type in present_entities:
            legend_axis.add_patch(mpatches.Rectangle((0.03, y - 0.015), 0.18, 0.03,
                                                     facecolor=ENTITY_COLORS.get(entity_type, ENTITY_COLORS["other"]),
                                                     edgecolor="#2D3748", transform=legend_axis.transAxes))
            legend_axis.text(0.36, y, entity_type.replace("_", " "), ha="left", va="center", fontsize=8)
            y -= 0.045
    if color_rule:
        legend_axis.text(0.0, y, color_rule.get("label", color_rule["field"]), ha="left", va="top", fontsize=9, fontweight="bold")
        y -= 0.06
        for index in range(6):
            fraction = index / 5
            legend_axis.add_patch(mpatches.Rectangle((0.02 + index * 0.10, y - 0.018), 0.10, 0.035,
                                                     facecolor=color_map(normalizer(color_rule["vmin"] + fraction * (color_rule["vmax"] - color_rule["vmin"]))),
                                                     edgecolor="none", transform=legend_axis.transAxes))
        legend_axis.text(0.02, y - 0.035, str(color_rule["vmin"]), ha="left", va="top", fontsize=7)
        legend_axis.text(0.52, y - 0.035, str(color_rule["vmax"]), ha="right", va="top", fontsize=7)
        y -= 0.10
    size_rule = spec.get("data_mapping", {}).get("node_size")
    if size_rule:
        legend_axis.text(0.0, y, size_rule.get("label", size_rule["field"]) + ": node area increases with value",
                         ha="left", va="top", fontsize=8, wrap=True)
        y -= 0.12
    notes = spec.get("legend_notes", [])
    for note in notes:
        legend_axis.text(0.0, y, str(note), ha="left", va="top", fontsize=7, color="#4A5568", wrap=True)
        y -= 0.06
    figure.text(0.035, 0.022, "Evidence locators, uncertainties and export checks: manifest.json",
                ha="left", va="bottom", fontsize=7, color="#4A5568", gid="figure:provenance-note")

    export_records: dict[str, Any] = {}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        targets = [
            ("mechanism.svg", "svg", {"metadata": {"Date": None}}),
            ("mechanism.png", "png", {"metadata": {"Software": "bio-mechanism-pathway"}}),
            ("mechanism.pdf", "pdf", {"metadata": {"CreationDate": None, "ModDate": None, "Creator": "bio-mechanism-pathway"}}),
        ]
        for filename, fmt, kwargs in targets:
            figure.savefig(output / filename, format=fmt, dpi=dpi, facecolor=background, **kwargs)
            export_records[fmt] = {"path": filename, "bytes": (output / filename).stat().st_size}
    plt.close(figure)
    for warning in caught:
        message = str(warning.message)
        if message not in notices:
            notices.append(f"renderer warning: {message}")
    return {
        "exports": export_records,
        "canvas": {"width_px": width_px, "height_px": height_px, "dpi": dpi},
        "font": {"family": font_name, "path": font_path, "missing_glyphs": missing_glyphs},
    }


def png_dimensions(path: Path) -> list[int]:
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise SpecError("PNG signature or IHDR is invalid")
    return list(struct.unpack(">II", header[16:24]))


def check_exports(spec: dict[str, Any], output: Path, render_info: dict[str, Any]) -> dict[str, Any]:
    import xml.etree.ElementTree as ET

    svg_path = output / "mechanism.svg"
    root = ET.parse(svg_path).getroot()
    ids = {element.attrib["id"] for element in root.iter() if "id" in element.attrib}
    missing = []
    for item in spec["entities"]:
        for suffix in ("shape", "label"):
            expected = f"entity:{item['id']}:{suffix}"
            if expected not in ids:
                missing.append(expected)
    for item in spec["relations"]:
        if f"relation:{item['id']}:edge" not in ids:
            missing.append(f"relation:{item['id']}:edge")
    if missing:
        raise SpecError("Editable SVG is missing semantic element IDs: " + ", ".join(missing))
    dimensions = png_dimensions(output / "mechanism.png")
    expected = [render_info["canvas"]["width_px"], render_info["canvas"]["height_px"]]
    if dimensions != expected:
        raise SpecError(f"PNG dimensions {dimensions} do not match declared canvas {expected}")
    pdf_bytes = (output / "mechanism.pdf").read_bytes()
    if not pdf_bytes.startswith(b"%PDF-") or b"%%EOF" not in pdf_bytes[-2048:]:
        raise SpecError("PDF header or EOF marker is invalid")
    for fmt in ("svg", "png", "pdf"):
        path = output / f"mechanism.{fmt}"
        render_info["exports"][fmt].update({"sha256": sha256(path), "check": "passed"})
    render_info["exports"]["png"]["pixel_dimensions"] = dimensions
    return {
        "svg_xml_parse": "passed",
        "semantic_element_ids": "passed",
        "editable_text": "passed (Matplotlib svg.fonttype=none)",
        "png_dimensions": "passed",
        "pdf_structure": "passed (header and EOF)",
        "visual_review": "required by the executing Agent; not inferred from file validity",
    }


def initial_manifest(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "case_id": spec.get("case_id", "unknown"),
        "status": "partial",
        "primary_outputs": {
            "editable_source": "mechanism.svg",
            "png_preview": "mechanism.png",
            "pdf_preview": "mechanism.pdf",
            "machine_readable_spec": "diagram_spec.json",
        },
        "sources": [],
        "uncertainties": spec.get("uncertainties", []) if isinstance(spec, dict) else [],
        "change_records": spec.get("change_records", []) if isinstance(spec, dict) else [],
        "warnings": [],
        "errors": [],
        "checks": {},
    }


def collect_sources(spec: dict[str, Any]) -> list[str]:
    values = []
    for group in ("compartments", "entities", "relations"):
        for item in spec.get(group, []):
            evidence = evidence_text(item.get("evidence"))
            if evidence and evidence not in values:
                values.append(evidence)
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, type=Path, help="UTF-8 diagram specification JSON")
    parser.add_argument("--out", required=True, type=Path, help="Output directory")
    parser.add_argument("--strict", action="store_true", help="Exit 2 when glyph or node-overlap quality issues remain")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    spec: dict[str, Any] = {}
    manifest = initial_manifest(spec)
    try:
        spec = read_json(args.spec)
        manifest = initial_manifest(spec)
        write_json(args.out / "manifest.json", manifest)
        notices = validate_spec(spec)
        prepared = assign_positions(spec, notices)
        issues = layout_issues(prepared)
        notices.extend(issues)
        write_json(args.out / "diagram_spec.json", prepared)
        manifest.update({
            "entities": prepared["entities"],
            "relations": prepared["relations"],
            "data_mapping": prepared.get("data_mapping", {}),
            "legend": {
                "relation_types": sorted({item.get("type", "unknown") for item in prepared["relations"]}),
                "entity_types": sorted({item.get("entity_type", "other") for item in prepared["entities"]}),
                "generated_from_spec": True,
            },
            "sources": collect_sources(prepared),
            "input_spec_sha256": sha256(args.spec),
            "warnings": notices,
        })
        write_json(args.out / "manifest.json", manifest)
        render_info = render_diagram(prepared, args.out, notices)
        manifest["checks"] = check_exports(prepared, args.out, render_info)
        manifest["exports"] = render_info["exports"]
        manifest["canvas"] = render_info["canvas"]
        manifest["font"] = render_info["font"]
        manifest["diagram_spec_sha256"] = sha256(args.out / "diagram_spec.json")
        manifest["warnings"] = notices
        degraded = bool(render_info["font"]["missing_glyphs"] or any(
            item.startswith("node overlap:") for item in notices
        ))
        manifest["status"] = "partial" if degraded else "complete"
        write_json(args.out / "manifest.json", manifest)
        if args.strict and degraded:
            print(f"PARTIAL: outputs exist but quality issues remain; see {args.out / 'manifest.json'}", file=sys.stderr)
            return 2
        print(json.dumps({"status": manifest["status"], "output": str(args.out), "warnings": len(notices)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        manifest["status"] = "failed" if not manifest.get("exports") else "partial"
        manifest["errors"] = manifest.get("errors", []) + [f"{type(exc).__name__}: {exc}"]
        try:
            write_json(args.out / "manifest.json", manifest)
        finally:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
