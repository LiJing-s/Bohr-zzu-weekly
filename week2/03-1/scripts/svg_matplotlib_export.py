#!/usr/bin/env python3
"""Render the toolkit's SVG subset with an existing Matplotlib installation.

This optional exporter preserves source edits because it parses the final SVG,
not the original pathway model. It is not a general-purpose SVG browser.
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"


def local_name(tag):
    return str(tag).rsplit("}", 1)[-1]


def number(value, default=0.0):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def assert_supported_svg(svg_path):
    """Reject every SVG feature this backend would otherwise silently omit."""
    root = ET.parse(svg_path).getroot()
    parent_map = {child: parent for parent in root.iter() for child in list(parent)}
    gradient_ids = {element.get("id") for element in root.iter() if isinstance(element.tag, str) and local_name(element.tag) == "linearGradient"}
    unsupported = []
    visible_tags = {"g", "rect", "ellipse", "line", "path", "text", "tspan"}
    non_rendered_tags = {"svg", "defs", "metadata", "title", "desc", "linearGradient", "stop", "marker", "circle"}
    forbidden_tags = {"style", "script", "image", "foreignObject", "clipPath", "mask", "filter", "use", "pattern"}
    presentation = {"fill", "stroke", "stroke-width", "opacity", "font-family", "font-size", "font-style", "font-weight", "transform", "style"}
    allowed_markers = {"marker-arrow", "marker-open-arrow", "marker-transport", "marker-bar", "marker-circle"}
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        name = local_name(element.tag)
        ancestors = set()
        parent = parent_map.get(element)
        while parent is not None:
            ancestors.add(local_name(parent.tag))
            parent = parent_map.get(parent)
        element_id = element.get("id")
        if name in forbidden_tags:
            unsupported.append(f"unsupported element <{name}> id={element_id}")
        if name == "svg" and element is not root:
            unsupported.append(f"nested <svg> id={element_id}")
        if element.get("transform"):
            unsupported.append(f"transform on <{name}> id={element_id}")
        for attribute in ("clip-path", "mask", "filter"):
            if element.get(attribute):
                unsupported.append(f"{attribute} on <{name}> id={element_id}")
        if element.get("style") and element is not root:
            unsupported.append(f"inline style on <{name}> id={element_id}")
        if element.get("opacity") not in (None, "1", "1.0"):
            unsupported.append(f"opacity on <{name}> id={element_id}")
        for attribute in ("clip-path", "mask", "filter", "transform", "style"):
            if element is root and element.get(attribute):
                unsupported.append(f"root attribute {attribute}")
        for attribute in ("marker", "marker-mid"):
            if element.get(attribute):
                unsupported.append(f"unsupported {attribute} on <{name}> id={element_id}")
        for attribute in ("marker-start", "marker-end"):
            reference = element.get(attribute, "")
            if reference:
                match = re.fullmatch(r"url\(#([A-Za-z0-9_-]+)\)", reference)
                if not match or match.group(1) not in allowed_markers:
                    unsupported.append(f"unsupported marker {reference!r} on <{name}> id={element_id}")
        if ancestors & {"defs", "metadata", "title", "desc"} or name in {"defs", "metadata", "title", "desc"}:
            continue
        if name not in visible_tags | non_rendered_tags:
            unsupported.append(f"unsupported element <{name}> id={element_id}")
            continue
        if name in {"linearGradient", "stop", "marker", "circle"} and "defs" not in ancestors and name != "svg":
            unsupported.append(f"<{name}> outside <defs> is not implemented")
        if element is not root:
            if name == "g" and presentation & set(element.attrib):
                unsupported.append(f"inherited presentation attribute on <g> id={element_id}")
            if element.get("font-family") is not None:
                unsupported.append(f"element-level font-family on <{name}> id={element_id}")
        if name == "path":
            commands = set(re.findall(r"[A-Za-z]", element.get("d", "")))
            if commands - set("MmLlCcQqZz"):
                unsupported.append(f"unsupported path commands {sorted(commands - set('MmLlCcQqZz'))} on id={element_id}")
        if name == "text":
            tspans = [child for child in list(element) if isinstance(child.tag, str) and local_name(child.tag) == "tspan"]
            if tspans and (element.text or "").strip():
                unsupported.append(f"mixed text before tspan on id={element_id}")
            if any((child.tail or "").strip() for child in list(element)):
                unsupported.append(f"mixed text/tail content on id={element_id}")
        if name == "tspan" and list(element):
            unsupported.append(f"nested content in tspan on id={element_id}")
        for attribute in ("fill", "stroke"):
            value = element.get(attribute, "")
            match = re.fullmatch(r"url\(#([A-Za-z0-9_-]+)\)", value)
            if match and (attribute == "stroke" or match.group(1) not in gradient_ids):
                unsupported.append(f"unsupported paint reference {value!r} on <{name}> id={element_id}")
        if any(str(key).endswith("href") for key in element.attrib):
            unsupported.append(f"linked content on <{name}> id={element_id}")
    view_box = root.get("viewBox", "").replace(",", " ").split()
    if view_box and (len(view_box) != 4 or number(view_box[0]) != 0 or number(view_box[1]) != 0):
        unsupported.append("invalid or non-zero viewBox origin")
    if unsupported:
        unique = list(dict.fromkeys(unsupported))
        raise ValueError("SVG exceeds the Matplotlib subset: " + "; ".join(unique[:12]))
    return True


def parse_path_data(data):
    tokens = re.findall(r"[MmLlCcQqZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", data or "")
    index = 0
    command = None
    vertices, codes = [], []
    current = (0.0, 0.0)
    start = current
    first_control = current
    last_control = current

    def take(count):
        nonlocal index
        values = [float(token) for token in tokens[index:index + count]]
        if len(values) != count:
            raise ValueError("Incomplete SVG path command")
        index += count
        return values

    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
        if command is None:
            raise ValueError("SVG path does not start with a command")
        relative = command.islower()
        upper = command.upper()
        if upper == "Z":
            vertices.append(start)
            codes.append(4)  # CLOSEPOLY
            current = start
            last_control = current
            command = None
            continue
        if upper == "M":
            x, y = take(2)
            point = (current[0] + x, current[1] + y) if relative else (x, y)
            vertices.append(point)
            codes.append(1)  # MOVETO
            current = point
            start = point
            first_control = point
            last_control = point
            command = "l" if relative else "L"
            continue
        if upper == "L":
            x, y = take(2)
            point = (current[0] + x, current[1] + y) if relative else (x, y)
            vertices.append(point)
            codes.append(2)  # LINETO
            last_control = current
            current = point
            continue
        if upper == "C":
            values = take(6)
            points = []
            for offset in (0, 2, 4):
                x, y = values[offset:offset + 2]
                points.append((current[0] + x, current[1] + y) if relative else (x, y))
            vertices.extend(points)
            codes.extend([3, 3, 3])  # CURVE3 values are 2; CURVE4 is 3
            last_control = points[-2]
            current = points[-1]
            continue
        if upper == "Q":
            values = take(4)
            points = []
            for offset in (0, 2):
                x, y = values[offset:offset + 2]
                points.append((current[0] + x, current[1] + y) if relative else (x, y))
            vertices.extend(points)
            codes.extend([2, 2])  # replaced below with CURVE3=3? corrected after import
            last_control = points[-2]
            current = points[-1]
            continue
        raise ValueError(f"Unsupported SVG path command: {command}")
    if not vertices:
        raise ValueError("Empty SVG path")
    return vertices, codes, first_control, start, last_control, current


def render_svg(svg_path, out_path, fmt, width, height):
    try:
        import numpy as np
        import matplotlib.patheffects as path_effects
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.backends.backend_pdf import FigureCanvasPdf
        from matplotlib.colors import to_rgb
        from matplotlib import font_manager
        from matplotlib.figure import Figure
        from matplotlib.patches import Circle, Ellipse, FancyBboxPatch, PathPatch, Polygon, Rectangle
        from matplotlib.path import Path as MplPath
    except ImportError as exc:
        raise RuntimeError("Matplotlib and NumPy are required for the matplotlib exporter") from exc

    # Correct symbolic path codes after importing Matplotlib.
    def parsed_path(data):
        vertices, codes, first, start, previous, end = parse_path_data(data)
        rebuilt_vertices, rebuilt_codes = [], []
        source_index = 0
        for code in codes:
            if code == 1:
                rebuilt_vertices.append(vertices[source_index])
                rebuilt_codes.append(MplPath.MOVETO)
                source_index += 1
            elif code == 2:
                # Q segments temporarily use two code-2 entries; distinguish by
                # looking ahead at the original command is ambiguous. Reparse
                # below using the explicit command tokenizer instead.
                rebuilt_vertices.append(vertices[source_index])
                rebuilt_codes.append(MplPath.LINETO)
                source_index += 1
            elif code == 3:
                rebuilt_vertices.append(vertices[source_index])
                rebuilt_codes.append(MplPath.CURVE4)
                source_index += 1
            else:
                rebuilt_vertices.append(vertices[source_index])
                rebuilt_codes.append(MplPath.CLOSEPOLY)
                source_index += 1
        # Replace quadratic code pairs that were marked as two LINETO entries by
        # reparsing the path string for Q/q and matching their control/end points.
        if "Q" in (data or "") or "q" in (data or ""):
            return parse_path_with_matplotlib(data, MplPath)
        return MplPath(rebuilt_vertices, rebuilt_codes), first, start, previous, end

    def parse_path_with_matplotlib(data, path_class):
        tokens = re.findall(r"[MmLlCcQqZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", data or "")
        index = 0
        current = (0.0, 0.0)
        start = current
        first = current
        previous = current
        vertices, codes = [], []
        command = None
        while index < len(tokens):
            if tokens[index].isalpha():
                command = tokens[index]
                index += 1
            upper = command.upper()
            relative = command.islower()
            if upper == "Z":
                vertices.append(start); codes.append(path_class.CLOSEPOLY)
                current = start; previous = current; command = None
                continue
            count = {"M": 2, "L": 2, "C": 6, "Q": 4}[upper]
            values = [float(token) for token in tokens[index:index + count]]
            if len(values) != count:
                raise ValueError("Incomplete path")
            index += count
            points = []
            for offset in range(0, count, 2):
                x, y = values[offset:offset + 2]
                points.append((current[0] + x, current[1] + y) if relative else (x, y))
            if upper == "M":
                vertices.append(points[0]); codes.append(path_class.MOVETO)
                start = current = first = previous = points[0]
                command = "l" if relative else "L"
            elif upper == "L":
                vertices.append(points[0]); codes.append(path_class.LINETO)
                previous, current = current, points[0]
            elif upper == "C":
                vertices.extend(points); codes.extend([path_class.CURVE4] * 3)
                previous, current = points[-2], points[-1]
            elif upper == "Q":
                vertices.extend(points); codes.extend([path_class.CURVE3] * 2)
                previous, current = points[-2], points[-1]
        return path_class(vertices, codes), first, start, previous, current

    root = ET.parse(svg_path).getroot()
    declared_fonts = [item.strip() for item in root.get("font-family", "sans-serif").split(",") if item.strip()]
    available_fonts = {item.name for item in font_manager.fontManager.ttflist}
    candidates = declared_fonts + ["Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimHei", "WenQuanYi Zen Hei", "DejaVu Sans"]
    font_families = [item for item in candidates if item in available_fonts and item not in {"sans-serif", "serif"}]
    if "DejaVu Sans" not in font_families:
        font_families.append("DejaVu Sans")
    gradients = {}
    for element in root.iter():
        if local_name(element.tag) == "linearGradient" and element.get("id"):
            stops = []
            for stop in list(element):
                if local_name(stop.tag) == "stop":
                    stops.append((number(stop.get("offset", "0%").rstrip("%")) / (100 if "%" in stop.get("offset", "") else 1), stop.get("stop-color", "#000000")))
            gradients[element.get("id")] = sorted(stops)

    dpi = 100
    figure = Figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor="white")
    axes = figure.add_axes([0, 0, 1, 1])
    axes.set_xlim(0, width)
    axes.set_ylim(height, 0)
    axes.set_aspect("equal", adjustable="box")
    axes.axis("off")
    z_counter = 0

    def next_z():
        nonlocal z_counter
        z_counter += 1
        return z_counter

    def style(element):
        dash = element.get("stroke-dasharray")
        linestyle = "solid"
        if dash and dash.lower() != "none":
            values = [number(item) for item in re.split(r"[ ,]+", dash.strip()) if item]
            if values:
                linestyle = (0, tuple(values))
        return {
            "edgecolor": element.get("stroke", "none"),
            "facecolor": element.get("fill", "none"),
            "linewidth": number(element.get("stroke-width"), 1),
            "linestyle": linestyle,
            "zorder": next_z(),
        }

    def add_marker(kind, point, previous, color, start=False):
        if not kind or not point:
            return
        dx, dy = point[0] - previous[0], point[1] - previous[1]
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        z = next_z()
        if kind in ("arrow", "open-arrow", "transport"):
            offsets = [0] if kind != "transport" else [0, 7]
            for offset in offsets:
                tip = (point[0] - ux * offset, point[1] - uy * offset)
                left = (tip[0] - ux * 12 + px * 5, tip[1] - uy * 12 + py * 5)
                right = (tip[0] - ux * 12 - px * 5, tip[1] - uy * 12 - py * 5)
                if kind == "arrow":
                    axes.add_patch(Polygon([tip, left, right], closed=True, facecolor=color, edgecolor=color, linewidth=0.5, zorder=z))
                else:
                    axes.plot([left[0], tip[0], right[0]], [left[1], tip[1], right[1]], color=color, linewidth=1.5, zorder=z)
        elif kind == "bar":
            axes.plot([point[0] - px * 8, point[0] + px * 8], [point[1] - py * 8, point[1] + py * 8], color=color, linewidth=2.4, zorder=z)
        elif kind == "circle":
            axes.add_patch(Circle(point, radius=4, facecolor="white", edgecolor=color, linewidth=1.4, zorder=z))

    def marker_name(element, which):
        value = element.get(which, "")
        match = re.search(r"#marker-([A-Za-z0-9_-]+)", value)
        return match.group(1) if match else None

    def draw_gradient(element, x, y, w, h, gradient_id):
        stops = gradients.get(gradient_id)
        if not stops:
            return
        positions = np.array([item[0] for item in stops])
        colors = np.array([to_rgb(item[1]) for item in stops])
        sample = np.linspace(0, 1, 256)
        rgb = np.stack([np.interp(sample, positions, colors[:, channel]) for channel in range(3)], axis=1)
        image = np.ones((2, 256, 4))
        image[:, :, :3] = rgb[None, :, :]
        axes.imshow(image, extent=(x, x + w, y + h, y), origin="upper", aspect="auto", zorder=next_z())

    def draw_text(element):
        x = number(element.get("x"))
        y = number(element.get("y"))
        font_size = number(element.get("font-size"), 18)
        anchor = {"start": "left", "middle": "center", "end": "right"}.get(element.get("text-anchor"), "left")
        tspans = [child for child in list(element) if local_name(child.tag) == "tspan"]
        if tspans:
            lines = []
            current_y = y
            for tspan in tspans:
                x = number(tspan.get("x"), x)
                current_y += number(tspan.get("dy"), 0)
                lines.append((x, current_y, tspan.text or ""))
        else:
            lines = [(x, y, element.text or "")]
        for line_x, line_y, value in lines:
            effects = None
            if element.get("paint-order") == "stroke":
                effects = [path_effects.Stroke(linewidth=number(element.get("stroke-width"), 3) * 0.65, foreground=element.get("stroke", "white")), path_effects.Normal()]
            axes.text(line_x, line_y, value, fontsize=font_size, color=element.get("fill", "#000000"),
                      ha=anchor, va="baseline", fontweight=element.get("font-weight", "normal"),
                      fontstyle=element.get("font-style", "normal"), fontfamily=font_families,
                      zorder=next_z(), path_effects=effects)

    def walk(element):
        name = local_name(element.tag)
        if name in {"defs", "metadata", "title", "desc"}:
            return
        if name == "g":
            for child in list(element):
                walk(child)
            return
        if name == "rect":
            x, y = number(element.get("x")), number(element.get("y"))
            w, h = number(element.get("width")), number(element.get("height"))
            fill = element.get("fill", "none")
            gradient = re.fullmatch(r"url\(#([A-Za-z0-9_-]+)\)", fill or "")
            if gradient:
                draw_gradient(element, x, y, w, h, gradient.group(1))
                return
            options = style(element)
            radius = number(element.get("rx"), 0)
            patch = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={radius}", **options) if radius else Rectangle((x, y), w, h, **options)
            axes.add_patch(patch)
        elif name == "ellipse":
            options = style(element)
            axes.add_patch(Ellipse((number(element.get("cx")), number(element.get("cy"))), number(element.get("rx")) * 2, number(element.get("ry")) * 2, **options))
        elif name == "line":
            start = (number(element.get("x1")), number(element.get("y1")))
            end = (number(element.get("x2")), number(element.get("y2")))
            options = style(element)
            color = options.pop("edgecolor")
            options.pop("facecolor", None)
            axes.plot([start[0], end[0]], [start[1], end[1]], color=color, **options)
            add_marker(marker_name(element, "marker-start"), start, end, color, start=True)
            add_marker(marker_name(element, "marker-end"), end, start, color)
        elif name == "path":
            path, first, start, previous, end = parsed_path(element.get("d", ""))
            options = style(element)
            axes.add_patch(PathPatch(path, **options))
            color = element.get("stroke", "#000000")
            add_marker(marker_name(element, "marker-start"), start, end, color, start=True)
            add_marker(marker_name(element, "marker-end"), end, previous, color)
        elif name == "text":
            draw_text(element)

    for child in list(root):
        walk(child)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "png":
        canvas = FigureCanvasAgg(figure)
        canvas.print_png(out_path)
    elif fmt == "pdf":
        canvas = FigureCanvasPdf(figure)
        canvas.print_pdf(out_path)
    else:
        raise ValueError(f"Unsupported format: {fmt}")
