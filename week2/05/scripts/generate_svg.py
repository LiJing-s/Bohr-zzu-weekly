#!/usr/bin/env python3
"""Generate deterministic, text-editable SVG from a validated relationship specification."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from validate_spec import load_json, sha256_file, validate_spec, write_json

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

RELATION_STYLE = {
    "activation": {"color": "#238B45", "dash": None, "end": "marker-activation"},
    "inhibition": {"color": "#C43C39", "dash": None, "end": "marker-inhibition"},
    "causal": {"color": "#333333", "dash": None, "end": "marker-causal"},
    "correlation": {"color": "#7A5195", "dash": "7 5", "start": "marker-correlation", "end": "marker-correlation"},
    "contains": {"color": "#6B7280", "dash": "2 4", "start": "marker-contains"},
    "parallel": {"color": "#6B7280", "dash": None, "double": True},
    "upstream": {"color": "#D97706", "dash": None, "end": "marker-upstream"},
    "temporal": {"color": "#0072B2", "dash": "3 4", "end": "marker-temporal"},
}
GROUP_COLORS = ["#EAF2F8", "#FDF2E9", "#EAF6EC", "#F4ECF7", "#FEF9E7", "#E8F6F3"]
ID_SANITIZER = re.compile(r"[^A-Za-z0-9_.-]")


def svg_tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def add(parent: ET.Element, name: str, **attributes: Any) -> ET.Element:
    clean = {key.rstrip("_").replace("_", "-"): str(value) for key, value in attributes.items() if value is not None}
    return ET.SubElement(parent, svg_tag(name), clean)


def text_width(value: str, size: float) -> float:
    return sum(size * (0.58 if ord(char) < 128 else 1.0) for char in value)


def wrap_text(value: str, max_width: float, size: float) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9_./+\-]+\s*|\s+|.", value.strip(), flags=re.DOTALL)
    lines: list[str] = []
    current = ""
    for token in tokens:
        candidate = current + token
        if current and text_width(candidate.rstrip(), size) > max_width:
            lines.append(current.rstrip())
            current = token.lstrip()
        else:
            current = candidate
    if current.strip() or not lines:
        lines.append(current.strip())
    return lines


def add_text_lines(
    parent: ET.Element,
    element_id: str,
    lines: list[str],
    x: float,
    y: float,
    size: float,
    line_height: float,
    fill: str = "#17202A",
    weight: str = "400",
    anchor: str = "middle",
) -> ET.Element:
    text = add(
        parent,
        "text",
        id=element_id,
        x=f"{x:.2f}",
        y=f"{y:.2f}",
        fill=fill,
        font_size=f"{size:g}",
        font_family="Arial, Helvetica, sans-serif",
        font_weight=weight,
        text_anchor=anchor,
    )
    for index, line in enumerate(lines):
        tspan = add(text, "tspan", x=f"{x:.2f}", dy="0" if index == 0 else f"{line_height:g}")
        tspan.text = line
    return text


def compute_levels(spec: dict[str, Any]) -> tuple[dict[str, int], list[str]]:
    entities = spec["entities"]
    order = [entity["id"] for entity in entities]
    directed = {"activation", "inhibition", "causal", "upstream", "temporal"}
    outgoing: dict[str, list[str]] = defaultdict(list)
    indegree = {entity_id: 0 for entity_id in order}
    for relation in spec.get("relations", []):
        if relation["type"] not in directed or relation["from"] == relation["to"]:
            continue
        outgoing[relation["from"]].append(relation["to"])
        indegree[relation["to"]] += 1
    for targets in outgoing.values():
        targets.sort(key=order.index)
    queue = deque([entity_id for entity_id in order if indegree[entity_id] == 0])
    level = {entity_id: 0 for entity_id in order}
    processed: list[str] = []
    while queue:
        current = queue.popleft()
        processed.append(current)
        for target in outgoing[current]:
            level[target] = max(level[target], level[current] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                queue.append(target)
    warnings: list[str] = []
    if len(processed) != len(order):
        cyclic = [entity_id for entity_id in order if entity_id not in processed]
        final_level = max(level.values(), default=0) + 1
        for entity_id in cyclic:
            level[entity_id] = final_level
        warnings.append(
            "Directed cycle detected; cyclic entities were placed in the final layer. Inspect all edge directions manually."
        )
    return level, warnings


def marker_definitions(defs: ET.Element) -> None:
    marker_specs = {
        "marker-activation": ("#238B45", "M0,0 L10,5 L0,10 z", "filled"),
        "marker-inhibition": ("#C43C39", "M7,-1 L7,11", "line"),
        "marker-causal": ("#333333", "M0,0 L10,5 L0,10", "open"),
        "marker-correlation": ("#7A5195", "circle", "circle"),
        "marker-contains": ("#6B7280", "M0,5 L5,0 L10,5 L5,10 z", "filled"),
        "marker-upstream": ("#D97706", "M0,0 L8,5 L0,10 M5,0 L13,5 L5,10", "open"),
        "marker-temporal": ("#0072B2", "M0,0 L10,5 L0,10 M2,5 L8,5", "open"),
    }
    for marker_id, (color, geometry, kind) in marker_specs.items():
        marker = add(
            defs,
            "marker",
            id=marker_id,
            markerWidth="14",
            markerHeight="14",
            refX="10" if kind != "circle" else "5",
            refY="5",
            orient="auto-start-reverse",
            markerUnits="userSpaceOnUse",
            viewBox="-2 -2 16 14",
        )
        if kind == "circle":
            add(marker, "circle", cx="5", cy="5", r="3", fill="#FFFFFF", stroke=color, stroke_width="1.8")
        else:
            add(
                marker,
                "path",
                d=geometry,
                fill=color if kind == "filled" else "none",
                stroke=color,
                stroke_width="2" if kind != "filled" else "0.8",
                stroke_linecap="round",
                stroke_linejoin="round",
            )


def intersection(center: dict[str, float], toward_x: float, toward_y: float) -> tuple[float, float]:
    dx = toward_x - center["cx"]
    dy = toward_y - center["cy"]
    candidates = []
    if abs(dx) > 1e-9:
        candidates.append((center["w"] / 2) / abs(dx))
    if abs(dy) > 1e-9:
        candidates.append((center["h"] / 2) / abs(dy))
    factor = min(candidates) if candidates else 0
    return center["cx"] + dx * factor, center["cy"] + dy * factor


def segment_intersects_rect(x1: float, y1: float, x2: float, y2: float, rect: dict[str, float]) -> bool:
    """Liang-Barsky intersection against a slightly padded entity rectangle."""
    xmin, xmax = rect["x"] - 3, rect["x"] + rect["w"] + 3
    ymin, ymax = rect["y"] - 3, rect["y"] + rect["h"] + 3
    dx, dy = x2 - x1, y2 - y1
    lower, upper = 0.0, 1.0
    for p, q in ((-dx, x1 - xmin), (dx, xmax - x1), (-dy, y1 - ymin), (dy, ymax - y1)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
            continue
        ratio = q / p
        if p < 0:
            if ratio > upper:
                return False
            lower = max(lower, ratio)
        else:
            if ratio < lower:
                return False
            upper = min(upper, ratio)
    return True


def routed_edge_geometry(source: dict[str, float], target: dict[str, float], channel_y: float) -> tuple[list[str], float, float]:
    start_x, start_y = source["cx"], source["y"] + source["h"]
    end_x, end_y = target["cx"], target["y"] + target["h"]

    def path_at(channel: float) -> str:
        return (
            f"M {start_x:.2f} {start_y:.2f} L {start_x:.2f} {channel:.2f} "
            f"L {end_x:.2f} {channel:.2f} L {end_x:.2f} {end_y:.2f}"
        )

    return [path_at(channel_y), path_at(channel_y - 3), path_at(channel_y + 3)], (start_x + end_x) / 2, channel_y - 8


def edge_geometry(source: dict[str, float], target: dict[str, float], curved: bool) -> tuple[list[str], float, float]:
    if source["id"] == target["id"]:
        x = source["x"]
        y = source["y"]
        w = source["w"]
        cx = source["cx"]
        cy = source["cy"]
        path = f"M {cx:.2f} {y:.2f} C {cx + 70:.2f} {y - 75:.2f} {x + w + 85:.2f} {y + 20:.2f} {x + w:.2f} {cy:.2f}"
        return [path], x + w / 2 + 48, y - 62
    x1, y1 = intersection(source, target["cx"], target["cy"])
    x2, y2 = intersection(target, source["cx"], source["cy"])
    if curved:
        mx = (x1 + x2) / 2
        my = (y1 + y2) / 2
        dx = x2 - x1
        dy = y2 - y1
        length = max(math.hypot(dx, dy), 1)
        cx = mx - dy / length * 36
        cy = my + dx / length * 36
        return [f"M {x1:.2f} {y1:.2f} Q {cx:.2f} {cy:.2f} {x2:.2f} {y2:.2f}"], cx, cy - 8
    dx = x2 - x1
    dy = y2 - y1
    length = max(math.hypot(dx, dy), 1)
    nx = -dy / length
    ny = dx / length
    base = f"M {x1:.2f} {y1:.2f} L {x2:.2f} {y2:.2f}"
    offset1 = f"M {x1 + nx * 3:.2f} {y1 + ny * 3:.2f} L {x2 + nx * 3:.2f} {y2 + ny * 3:.2f}"
    offset2 = f"M {x1 - nx * 3:.2f} {y1 - ny * 3:.2f} L {x2 - nx * 3:.2f} {y2 - ny * 3:.2f}"
    return [base, offset1, offset2], (x1 + x2) / 2, (y1 + y2) / 2 - 8


def build_svg(spec: dict[str, Any], spec_sha256: str) -> tuple[ET.ElementTree, list[str]]:
    width = float(spec.get("canvas", {}).get("width", 1200))
    height = float(spec.get("canvas", {}).get("height", 700))
    title_lines = wrap_text(spec["title"], width - 80, 24)
    if len(title_lines) > 3:
        raise ValueError("Title exceeds three lines; shorten it or widen the canvas.")
    levels, warnings = compute_levels(spec)
    entities = spec["entities"]
    order = [entity["id"] for entity in entities]
    level_count = max(levels.values(), default=0) + 1
    margin = 55.0
    gap_x = 70.0
    node_width = min(220.0, (width - 2 * margin - (level_count - 1) * gap_x) / level_count)
    if node_width < 120:
        raise ValueError("Insufficient canvas width: each layered entity needs at least 120 SVG units.")
    relation_types = sorted({relation["type"] for relation in spec.get("relations", [])})
    data_mappings = spec.get("data_mappings", [])
    legend_count = len(relation_types) + sum(len(mapping["categories"]) for mapping in data_mappings)
    legend_rows = max(1, math.ceil(legend_count / 4)) if legend_count else 0
    bottom = 42 + legend_rows * 28 if legend_count else 42
    top = 55 + len(title_lines) * 30
    available_height = height - top - bottom
    if available_height < 100:
        raise ValueError("Insufficient canvas height after title and legend allocation.")
    positions: dict[str, dict[str, float]] = {}
    by_level: dict[int, list[str]] = defaultdict(list)
    for entity_id in order:
        by_level[levels[entity_id]].append(entity_id)
    for level_index in range(level_count):
        members = by_level[level_index]
        if level_count == 1:
            x = (width - node_width) / 2
        else:
            x = margin + level_index * (node_width + gap_x)
        node_specs = []
        for entity_id in members:
            entity = next(item for item in entities if item["id"] == entity_id)
            label_lines = wrap_text(entity["label"], node_width - 24, 16)
            attribute_lines: list[str] = []
            for attribute in entity.get("attributes", []):
                unit = f" {attribute['unit']}" if attribute.get("unit") else ""
                raw = f"{attribute['name']}: {attribute['value']}{unit}"
                attribute_lines.extend(wrap_text(raw, node_width - 24, 12))
            node_height = max(66, 22 + len(label_lines) * 20 + len(attribute_lines) * 16 + 14)
            node_specs.append((entity, label_lines, attribute_lines, node_height))
        needed = sum(item[3] for item in node_specs) + 28 * (len(node_specs) - 1)
        if needed > available_height:
            raise ValueError(
                f"Layer {level_index} needs {needed:.1f} vertical units but {available_height:.1f} are available; increase canvas height."
            )
        y = top + (available_height - needed) / 2
        for entity, label_lines, attribute_lines, node_height in node_specs:
            positions[entity["id"]] = {
                "id": entity["id"],
                "x": x,
                "y": y,
                "w": node_width,
                "h": node_height,
                "cx": x + node_width / 2,
                "cy": y + node_height / 2,
                "label_lines": label_lines,
                "attribute_lines": attribute_lines,
            }
            y += node_height + 28
    root = ET.Element(
        svg_tag("svg"),
        {
            "width": f"{width:g}",
            "height": f"{height:g}",
            "viewBox": f"0 0 {width:g} {height:g}",
            "role": "img",
            "data-case-id": spec["case_id"],
            "data-spec-sha256": spec_sha256,
        },
    )
    accessibility_title = add(root, "title", id="figure-accessibility-title")
    accessibility_title.text = spec["title"]
    description = add(root, "desc", id="figure-provenance")
    description.text = (
        f"case_id={spec['case_id']}; relationship specification SHA-256={spec_sha256}. "
        "Entity, relation, and group IDs resolve to source locators in the specification."
    )
    defs = add(root, "defs", id="relation-markers")
    marker_definitions(defs)
    add(root, "rect", id="canvas-background", x="0", y="0", width=f"{width:g}", height=f"{height:g}", fill="#FFFFFF")
    add_text_lines(root, "figure-title", title_lines, width / 2, 34, 24, 29, weight="600")
    groups_layer = add(root, "g", id="layer-groups")
    edges_layer = add(root, "g", id="layer-relations")
    nodes_layer = add(root, "g", id="layer-entities")
    legends_layer = add(root, "g", id="layer-legends")
    entity_group: dict[str, str] = {}
    for group in sorted(spec.get("groups", []), key=lambda item: len(item["members"]), reverse=True):
        member_positions = [positions[member] for member in group["members"]]
        min_x = min(item["x"] for item in member_positions) - 18
        min_y = min(item["y"] for item in member_positions) - 34
        max_x = max(item["x"] + item["w"] for item in member_positions) + 18
        max_y = max(item["y"] + item["h"] for item in member_positions) + 18
        group_element = add(groups_layer, "g", id=f"group-{group['id']}", data_group_id=group["id"], data_source_count=len(group["sources"]))
        color = GROUP_COLORS[len(entity_group) % len(GROUP_COLORS)]
        add(
            group_element,
            "rect",
            id=f"boundary-{group['id']}",
            x=f"{min_x:.2f}",
            y=f"{min_y:.2f}",
            width=f"{max_x - min_x:.2f}",
            height=f"{max_y - min_y:.2f}",
            rx="12",
            fill=color,
            stroke="#95A5A6",
            stroke_width="1.2",
        )
        add_text_lines(group_element, f"label-{group['id']}", [group["label"]], min_x + 12, min_y + 21, 13, 16, anchor="start", weight="600")
        for member in group["members"]:
            entity_group[member] = group["id"]
    pairs = {(relation["from"], relation["to"]) for relation in spec.get("relations", [])}
    routed_count = 0
    for relation in spec.get("relations", []):
        source = positions[relation["from"]]
        target = positions[relation["to"]]
        obstacles = [
            position["id"]
            for entity_id, position in positions.items()
            if entity_id not in {relation["from"], relation["to"]}
            and segment_intersects_rect(source["cx"], source["cy"], target["cx"], target["cy"], position)
        ]
        if obstacles and relation["from"] != relation["to"]:
            channel_y = max(position["y"] + position["h"] for position in positions.values()) + 30 + routed_count * 24
            if channel_y > height - bottom - 8:
                raise ValueError(f"No clear routing channel remains for relation {relation['id']}; increase canvas height.")
            paths, label_x, label_y = routed_edge_geometry(source, target, channel_y)
            routed_count += 1
            warnings.append(f"Relation {relation['id']} was routed around intervening entities: {obstacles}.")
        else:
            curved = (relation["to"], relation["from"]) in pairs and relation["from"] != relation["to"] and relation["type"] != "parallel"
            paths, label_x, label_y = edge_geometry(source, target, curved)
        style = RELATION_STYLE[relation["type"]]
        group = add(
            edges_layer,
            "g",
            id=f"edge-{relation['id']}",
            data_relation_id=relation["id"],
            data_relation_type=relation["type"],
            data_from=relation["from"],
            data_to=relation["to"],
            data_source_count=len(relation["sources"]),
        )
        if relation["type"] == "parallel":
            paths = paths[1:]
        else:
            paths = paths[:1]
        for index, path_data in enumerate(paths):
            add(
                group,
                "path",
                id=f"path-{relation['id']}" if index == 0 else f"path-{relation['id']}-{index + 1}",
                d=path_data,
                fill="none",
                stroke=style["color"],
                stroke_width="2",
                stroke_dasharray=style.get("dash"),
                marker_start=f"url(#{style['start']})" if style.get("start") else None,
                marker_end=f"url(#{style['end']})" if style.get("end") else None,
                stroke_linecap="round",
                stroke_linejoin="round",
            )
        if relation.get("label"):
            label_lines = wrap_text(relation["label"], 180, 12)
            add_text_lines(group, f"label-{relation['id']}", label_lines, label_x, label_y, 12, 14, fill=style["color"])
    for entity in entities:
        position = positions[entity["id"]]
        group = add(
            nodes_layer,
            "g",
            id=f"entity-{entity['id']}",
            data_entity_id=entity["id"],
            data_entity_kind=entity.get("kind", "concept"),
            data_group_id=entity_group.get(entity["id"]),
            data_source_count=len(entity["sources"]),
        )
        shape_name = "ellipse" if entity.get("kind") == "cell" else "rect"
        if shape_name == "ellipse":
            shape = add(
                group,
                "ellipse",
                id=f"shape-{entity['id']}",
                cx=f"{position['cx']:.2f}",
                cy=f"{position['cy']:.2f}",
                rx=f"{position['w'] / 2:.2f}",
                ry=f"{position['h'] / 2:.2f}",
            )
        else:
            shape = add(
                group,
                "rect",
                id=f"shape-{entity['id']}",
                x=f"{position['x']:.2f}",
                y=f"{position['y']:.2f}",
                width=f"{position['w']:.2f}",
                height=f"{position['h']:.2f}",
                rx="10" if entity.get("kind") == "molecule" else "4",
            )
        shape.attrib.update({"fill": "#FFFFFF", "stroke": "#34495E", "stroke-width": "1.6"})
        label_y = position["y"] + 22
        add_text_lines(group, f"text-{entity['id']}", position["label_lines"], position["cx"], label_y, 16, 20, weight="600")
        if position["attribute_lines"]:
            attributes_y = label_y + len(position["label_lines"]) * 20 + 2
            add_text_lines(group, f"attributes-{entity['id']}", position["attribute_lines"], position["cx"], attributes_y, 12, 16, fill="#4D5656")
    legend_entries: list[tuple[str, str, str | None]] = []
    for relation_type in relation_types:
        legend_entries.append(("relation", relation_type, relation_type))
    for mapping in data_mappings:
        for category in mapping["categories"]:
            legend_entries.append(("category", mapping["id"], category["value"]))
    relation_lookup = {relation_type: RELATION_STYLE[relation_type] for relation_type in relation_types}
    mapping_lookup = {mapping["id"]: mapping for mapping in data_mappings}
    for index, (kind, owner, value) in enumerate(legend_entries):
        column = index % 4
        row = index // 4
        cell_width = (width - 80) / 4
        x = 40 + column * cell_width
        y = height - bottom + 30 + row * 28
        safe_owner = ID_SANITIZER.sub("-", owner)
        safe_value = ID_SANITIZER.sub("-", str(value))
        legend = add(legends_layer, "g", id=f"legend-{kind}-{safe_owner}-{safe_value}", data_legend_kind=kind)
        if kind == "relation":
            style = relation_lookup[owner]
            legend_paths = [y - 2.5, y + 2.5] if owner == "parallel" else [y]
            for line_y in legend_paths:
                add(
                    legend,
                    "path",
                    d=f"M {x:.2f} {line_y:.2f} L {x + 34:.2f} {line_y:.2f}",
                    fill="none",
                    stroke=style["color"],
                    stroke_width="2",
                    stroke_dasharray=style.get("dash"),
                    marker_start=f"url(#{style['start']})" if style.get("start") else None,
                    marker_end=f"url(#{style['end']})" if style.get("end") else None,
                )
            label = owner
        else:
            mapping = mapping_lookup[owner]
            category = next(item for item in mapping["categories"] if str(item["value"]) == str(value))
            color = category["color"]
            marker = category["marker"]
            common = {"fill": "#FFFFFF", "stroke": color, "stroke-width": "2"}
            if marker == "circle":
                shape = add(legend, "circle", cx=f"{x + 10:.2f}", cy=f"{y:.2f}", r="6", **common)
            elif marker == "square":
                shape = add(legend, "rect", x=f"{x + 4:.2f}", y=f"{y - 6:.2f}", width="12", height="12", **common)
            elif marker == "triangle":
                shape = add(legend, "path", d=f"M {x + 10:.2f} {y - 7:.2f} L {x + 17:.2f} {y + 6:.2f} L {x + 3:.2f} {y + 6:.2f} z", **common)
            elif marker == "diamond":
                shape = add(legend, "path", d=f"M {x + 10:.2f} {y - 7:.2f} L {x + 17:.2f} {y:.2f} L {x + 10:.2f} {y + 7:.2f} L {x + 3:.2f} {y:.2f} z", **common)
            else:
                shape = add(legend, "path", d=f"M {x + 4:.2f} {y - 6:.2f} L {x + 16:.2f} {y + 6:.2f} M {x + 16:.2f} {y - 6:.2f} L {x + 4:.2f} {y + 6:.2f}", fill="none", stroke=color, stroke_width="2")
            shape.set("id", f"legend-symbol-{safe_owner}-{safe_value}")
            label = f"{category['label']} ({category['value']})"
        add_text_lines(legend, f"legend-text-{safe_owner}-{safe_value}", [label], x + 43, y + 4, 11, 13, anchor="start")
    ET.indent(root, space="  ")
    return ET.ElementTree(root), warnings


def structural_report(tree: ET.ElementTree) -> dict[str, Any]:
    root = tree.getroot()
    elements = list(root.iter())
    ids = [element.attrib["id"] for element in elements if "id" in element.attrib]
    duplicates = sorted({value for value in ids if ids.count(value) > 1})
    return {
        "element_count": len(elements),
        "editable_text_elements": sum(1 for element in elements if element.tag == svg_tag("text")),
        "group_elements": sum(1 for element in elements if element.tag == svg_tag("g")),
        "embedded_raster_images": sum(1 for element in elements if element.tag == svg_tag("image")),
        "unique_ids": len(set(ids)),
        "duplicate_ids": duplicates,
        "text_converted_to_paths": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--font-family", default="Arial, Helvetica, sans-serif", help="Discovered/authorized SVG font-family stack")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if args.output.resolve() == args.spec.resolve() or (args.report and args.report.resolve() == args.spec.resolve()):
        parser.error("Output/report must not overwrite the input specification")
    if args.report and args.report.resolve() == args.output.resolve():
        parser.error("--report must not overwrite --output")
    targets = [args.output] + ([args.report] if args.report else [])
    if not args.overwrite:
        existing = [str(path) for path in targets if path.exists()]
        if existing:
            print(f"Refusing to overwrite existing outputs without --overwrite: {existing}", file=sys.stderr)
            return 1
    try:
        spec = load_json(args.spec)
        validation = validate_spec(spec)
        if validation["status"] != "valid":
            print(json.dumps(validation, ensure_ascii=False, indent=2), file=sys.stderr)
            if args.report:
                write_json(args.report, validation)
            return 2
        spec_bytes = args.spec.read_bytes()
        digest = hashlib.sha256(spec_bytes).hexdigest()
        tree, warnings = build_svg(spec, digest)
        if not args.font_family.strip():
            raise ValueError("--font-family must not be empty.")
        for text_element in tree.getroot().iter(svg_tag("text")):
            text_element.attrib["font-family"] = args.font_family
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tree.write(args.output, encoding="utf-8", xml_declaration=True)
        parsed = ET.parse(args.output)
        report = {
            "status": "complete",
            "case_id": spec["case_id"],
            "output": str(args.output),
            "output_sha256": sha256_file(args.output),
            "spec_sha256": digest,
            "font_family": args.font_family,
            "counts": validation["counts"],
            "svg_checks": structural_report(parsed),
            "warnings": validation["warnings"] + warnings,
        }
        if report["svg_checks"]["duplicate_ids"]:
            raise ValueError("Generated SVG contains duplicate IDs.")
        if args.report:
            write_json(args.report, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (OSError, UnicodeError, json.JSONDecodeError, ET.ParseError, ValueError, KeyError) as exc:
        failure = {"status": "failed", "errors": [{"code": "generation_failed", "message": str(exc)}]}
        if args.report:
            try:
                write_json(args.report, failure)
            except OSError:
                pass
        print(json.dumps(failure, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
