#!/usr/bin/env python3
"""Source-bound scientific SVG chart/diagram generation, editing and verification.

Standard library only. Rendering uses explicitly discovered external tools.
All commands are non-interactive and return nonzero on failure.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

VERSION = "1.1.0"
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)
MISSING = object()


class CommandError(Exception):
    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def load_json(path: Path):
    try:
        with path.open(encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        raise CommandError(f"JSON file not found: {path}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CommandError(f"Invalid UTF-8 JSON in {path}: {exc}")


def dump_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    os.replace(temporary, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CommandError(message)


def number(value, context: str) -> float:
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        raise CommandError(f"Missing numeric value at {context}")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise CommandError(f"Non-numeric value {value!r} at {context}")
    if not math.isfinite(result):
        raise CommandError(f"Non-finite numeric value at {context}")
    return result


def safe_id(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value))
    text = re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-.")
    if not text:
        text = hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:12]
    if text[0].isdigit():
        text = "s-" + text
    return text


def qname(tag: str) -> str:
    return f"{{{SVG_NS}}}{tag}"


def add(parent: ET.Element, tag: str, **attrs) -> ET.Element:
    clean = {}
    for key, value in attrs.items():
        if value is None:
            continue
        key = key.rstrip("_").replace("__", ":").replace("_", "-")
        if isinstance(value, float):
            value = f"{value:.6f}".rstrip("0").rstrip(".")
        clean[key] = str(value)
    return ET.SubElement(parent, qname(tag), clean)


def add_text(parent: ET.Element, text: object, **attrs) -> ET.Element:
    node = add(parent, "text", **attrs)
    node.text = str(text)
    return node


def write_svg(root: ET.Element, path: Path, overwrite: bool) -> None:
    if path.exists() and not overwrite:
        raise CommandError(f"Refusing to overwrite existing generated SVG without --overwrite: {path}")
    text_issues = text_canvas_issues(root)
    if text_issues:
        raise CommandError(f"Generated text geometry is not usable: {text_issues[0]}")
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def new_svg(width: float, height: float, title: str, case_id: str, spec_hash: str) -> ET.Element:
    root = ET.Element(qname("svg"), {
        "width": str(width), "height": str(height),
        "viewBox": f"0 0 {width} {height}", "role": "img",
        "aria-labelledby": "figure-title figure-description"
    })
    add(root, "title", id="figure-title").text = title
    add(root, "desc", id="figure-description").text = (
        "Editable source-bound scientific figure. Text remains text; stable IDs link marks to mapping.json."
    )
    metadata = add(root, "metadata", id="provenance-metadata")
    metadata.text = json.dumps({"case_id": case_id, "spec_sha256": spec_hash, "generator": VERSION}, ensure_ascii=False)
    return root


def merge_style(spec: dict) -> dict:
    default_path = Path(__file__).resolve().parent.parent / "assets" / "default_style.json"
    style = load_json(default_path)
    override = spec.get("style", {})
    require(isinstance(override, dict), "style must be an object")
    for key, value in override.items():
        if key == "margin":
            require(isinstance(value, dict), "style.margin must be an object")
            style["margin"].update(value)
        else:
            style[key] = value
    return style


def resolve_source(spec_path: Path, spec: dict) -> tuple[Path, str]:
    source = spec.get("source")
    require(isinstance(source, dict), "source must be an object with a path")
    raw = source.get("path")
    require(isinstance(raw, str) and bool(raw), "source.path is required")
    path = Path(raw)
    if not path.is_absolute():
        path = spec_path.parent / path
    path = path.resolve()
    require(path.is_file(), f"Source data file not found: {path}")
    digest = sha256(path)
    expected = source.get("sha256")
    if expected is not None:
        require(expected == digest, f"Source SHA-256 mismatch for {path}")
    return path, digest


def read_rows(path: Path) -> tuple[list[dict], list[str]]:
    if path.suffix.lower() == ".csv":
        try:
            with path.open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                fields = reader.fieldnames or []
                require(fields, "CSV has no header")
                require(len(fields) == len(set(fields)), "CSV contains duplicate column names")
                rows = list(reader)
        except UnicodeDecodeError as exc:
            raise CommandError(f"CSV is not UTF-8: {exc}")
    elif path.suffix.lower() == ".json":
        payload = load_json(path)
        rows = payload.get("data") if isinstance(payload, dict) else payload
        require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows),
                "JSON source must be an array of objects or an object with a data array")
        fields = list(dict.fromkeys(key for row in rows for key in row))
    else:
        raise CommandError("Only CSV and JSON row data are supported by the deterministic CLI")
    require(rows, "Source data contains no rows")
    for index, row in enumerate(rows, start=2 if path.suffix.lower() == ".csv" else 0):
        require(None not in row, f"Extra unnamed CSV values at source row {index}")
    return rows, fields


def source_locator(path: Path, digest: str, row_index: int, csv_source: bool) -> dict:
    return {
        "file": str(path), "sha256": digest,
        "row_number": row_index + 2 if csv_source else None,
        "array_index": None if csv_source else row_index
    }


def font_report(family: str) -> dict:
    executable = shutil.which("fc-match")
    if not executable:
        return {"requested": family, "tool": None, "resolved": None, "status": "not_verifiable"}
    try:
        result = subprocess.run([executable, "-f", "%{family}\n", family], capture_output=True,
                                text=True, timeout=15, check=True)
        resolved = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
        choices = [part.strip().lower() for part in re.split(r"[,;]", resolved)]
        exact = family.strip().lower() in choices
        return {"requested": family, "tool": executable, "resolved": resolved,
                "status": "available" if exact else "fallback_detected"}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"requested": family, "tool": executable, "resolved": None,
                "status": "check_failed", "error": str(exc)}


def nice_ticks(low: float, high: float, count: int = 5) -> list[float]:
    if low == high:
        delta = abs(low) if low else 1.0
        low, high = low - delta / 2, high + delta / 2
    raw = (high - low) / max(1, count)
    power = 10 ** math.floor(math.log10(raw))
    step = min((1, 2, 5, 10), key=lambda item: abs(item * power - raw)) * power
    first = math.ceil(low / step) * step
    values = []
    value = first
    while value <= high + step * 1e-8:
        values.append(0.0 if abs(value) < step * 1e-10 else value)
        value += step
    return values


def tick_text(value: float) -> str:
    if value == 0:
        return "0"
    magnitude = abs(value)
    if magnitude >= 10000 or magnitude < 0.001:
        return f"{value:.2e}"
    return f"{value:.6f}".rstrip("0").rstrip(".")


def axis_label(config: dict) -> str:
    label = str(config.get("label") or config.get("field") or "")
    unit = str(config.get("unit") or "").strip()
    return f"{label} ({unit})" if unit and not label.endswith(f"({unit})") else label


def display_width(text: object, size: float) -> float:
    total = 0.0
    for char in str(text):
        total += size * (1.0 if unicodedata.east_asian_width(char) in "WFA" else 0.56)
    return total


def text_canvas_issues(root: ET.Element, width: float | None = None, height: float | None = None) -> list[str]:
    """Conservative bounds for single-line SVG text, including generated rotations."""
    try:
        width = float(root.attrib["width"]) if width is None else width
        height = float(root.attrib["height"]) if height is None else height
    except (KeyError, TypeError, ValueError):
        return []
    issues = []
    for node in root.iter():
        if local_name(node.tag) != "text" or any(local_name(child.tag) == "tspan" for child in node):
            continue
        content = "".join(node.itertext())
        if not content.strip() or "x" not in node.attrib or "y" not in node.attrib:
            continue
        try:
            x, y = float(node.attrib["x"]), float(node.attrib["y"])
            size_match = re.fullmatch(r"\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)\s*(px|pt|em|rem|%)?\s*", node.attrib.get("font-size", "16"))
            if not size_match:
                continue
            size = float(size_match.group(1))
            unit = size_match.group(2) or "px"
            if unit == "pt":
                size *= 96 / 72
            elif unit in {"em", "rem"}:
                size *= 16
            elif unit == "%":
                size *= 16 / 100
            if size <= 0:
                continue
            text_width = display_width(content, size)
            anchor = node.attrib.get("text-anchor", "start")
            x0 = x - text_width / 2 if anchor == "middle" else x - text_width if anchor == "end" else x
            corners = [(x0, y - size), (x0 + text_width, y - size),
                       (x0 + text_width, y + size * 0.25), (x0, y + size * 0.25)]
            transform = node.attrib.get("transform", "").strip()
            if transform:
                match = re.fullmatch(r"rotate\(\s*([-+\d.eE]+)(?:[,\s]+([-+\d.eE]+)[,\s]+([-+\d.eE]+))?\s*\)", transform)
                if not match:
                    continue
                angle = math.radians(float(match.group(1)))
                cx = float(match.group(2)) if match.group(2) is not None else 0.0
                cy = float(match.group(3)) if match.group(3) is not None else 0.0
                cosine, sine = math.cos(angle), math.sin(angle)
                corners = [(cx + (px - cx) * cosine - (py - cy) * sine,
                            cy + (px - cx) * sine + (py - cy) * cosine) for px, py in corners]
            x_low, x_high = min(point[0] for point in corners), max(point[0] for point in corners)
            y_low, y_high = min(point[1] for point in corners), max(point[1] for point in corners)
            if x_low < -1 or y_low < -1 or x_high > width + 1 or y_high > height + 1:
                issues.append(f"Text outside canvas: {node.attrib.get('id', content[:30])}")
        except (TypeError, ValueError):
            issues.append(f"Non-numeric text geometry: {node.attrib.get('id', '(no id)')}")
    return issues


def chart_scales(chart: dict, rows: list[dict], style: dict):
    kind = chart.get("type")
    require(kind in {"bar", "line", "scatter"}, "chart.type must be bar, line or scatter")
    xcfg, ycfg = chart.get("x"), chart.get("y")
    require(isinstance(xcfg, dict) and isinstance(ycfg, dict), "chart.x and chart.y are required objects")
    require(xcfg.get("field") and ycfg.get("field"), "chart.x.field and chart.y.field are required")
    series_cfg = chart.get("series", {})
    require(isinstance(series_cfg, dict), "chart.series must be an object")
    series_field = series_cfg.get("field")
    series_values = list(dict.fromkeys(str(row.get(series_field, "series")) for row in rows)) if series_field else ["series"]
    requested_order = series_cfg.get("order")
    require(len({safe_id(series) for series in series_values}) == len(series_values),
            "Series labels produce colliding safe SVG IDs; rename labels explicitly in a source-supported mapping")
    if requested_order is not None:
        require(isinstance(requested_order, list) and set(map(str, requested_order)) == set(series_values),
                "series.order must contain every observed series exactly once")
        series_values = list(map(str, requested_order))
    x_values = [row.get(xcfg["field"]) for row in rows]
    if kind == "bar":
        x_categories = list(dict.fromkeys(map(str, x_values)))
        requested_x = xcfg.get("order")
        if requested_x is not None:
            require(set(map(str, requested_x)) == set(x_categories),
                    "x.order must contain every observed category exactly once")
            x_categories = list(map(str, requested_x))
    else:
        x_categories = []
        for index, value in enumerate(x_values):
            number(value, f"x field {xcfg['field']} at data index {index}")
    error_cfg = chart.get("error", {})
    require(isinstance(error_cfg, dict), "chart.error must be an object")
    if error_cfg:
        require(error_cfg.get("field") and error_cfg.get("meaning"),
                "error.field and error.meaning are required when error bars are used")
    y_values, y_low, y_high = [], [], []
    for index, row in enumerate(rows):
        value = number(row.get(ycfg["field"]), f"y field {ycfg['field']} at data index {index}")
        y_values.append(value)
        error = number(row.get(error_cfg["field"]), f"error at data index {index}") if error_cfg else 0.0
        require(error >= 0, f"Negative error bar magnitude at data index {index}")
        y_low.append(value - error)
        y_high.append(value + error)
    low, high = min(y_low), max(y_high)
    if kind == "bar":
        low, high = min(0.0, low), max(0.0, high)
    if low == high:
        padding = abs(low) * 0.1 or 1.0
        low, high = low - padding, high + padding
    else:
        padding = (high - low) * 0.08
        if kind != "bar" or low > 0:
            low -= padding
        if kind != "bar" or high < 0:
            high += padding
    ycfg = dict(ycfg)
    if "min" in ycfg:
        low = number(ycfg["min"], "chart.y.min")
    if "max" in ycfg:
        high = number(ycfg["max"], "chart.y.max")
    require(low < high, "Y scale min must be smaller than max")
    require(min(y_low) >= low and max(y_high) <= high, "Configured Y scale clips a value or error bar")
    if kind == "bar":
        require(low <= 0 <= high, "Bar charts require a zero baseline; configured Y scale must include zero")
    if kind == "bar":
        seen_bars = set()
        for row in rows:
            key = (str(row.get(xcfg["field"])), str(row.get(series_field, "series")) if series_field else "series")
            require(key not in seen_bars, f"Duplicate category+series bar would overlap: {key}")
            seen_bars.add(key)
    return kind, xcfg, ycfg, series_cfg, series_field, series_values, x_categories, low, high


def build_cartesian(spec_path: Path, spec: dict, output_dir: Path, work_dir: Path,
                    overwrite: bool, strict_font: bool) -> dict:
    case_id = spec.get("case_id")
    require(isinstance(case_id, str) and case_id, "case_id is required")
    chart = spec.get("chart")
    require(isinstance(chart, dict), "chart object is required")
    style = merge_style(spec)
    source_path, source_hash = resolve_source(spec_path, spec)
    rows, fields = read_rows(source_path)
    chart_x, chart_y = chart.get("x", {}), chart.get("y", {})
    for cfg in [chart_x, chart_y, chart.get("series", {}), chart.get("error", {}),
                chart.get("sample_size", {}), chart.get("significance", {})]:
        if isinstance(cfg, dict) and cfg.get("field"):
            require(cfg["field"] in fields, f"Required source column is absent: {cfg['field']}")
    kind, xcfg, ycfg, series_cfg, series_field, series_values, categories, y_min, y_max = chart_scales(chart, rows, style)
    for required_field in [xcfg["field"], ycfg["field"]]:
        require(required_field in fields, f"Required source column is absent: {required_field}")
    for cfg in [chart.get("error", {}), chart.get("sample_size", {}), chart.get("significance", {})]:
        if cfg:
            require(cfg.get("field") in fields, f"Required source column is absent: {cfg.get('field')}")
    if series_field:
        require(series_field in fields, f"Required source column is absent: {series_field}")
    width, height = number(style["width"], "style.width"), number(style["height"], "style.height")
    margin = style["margin"]
    left, right = number(margin["left"], "margin.left"), number(margin["right"], "margin.right")
    top, bottom = number(margin["top"], "margin.top"), number(margin["bottom"], "margin.bottom")
    plot_w, plot_h = width - left - right, height - top - bottom
    require(plot_w > 100 and plot_h > 100, "Margins leave insufficient plotting area")
    title = str(chart.get("title") or "Scientific figure")
    spec_hash = hashlib.sha256(json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    root = new_svg(width, height, title, case_id, spec_hash)
    add(root, "rect", id="canvas-background", x=0, y=0, width=width, height=height, fill=style["background"])
    font = style["font_family"]
    common = {"font_family": font, "font_size": style["font_size"], "fill": style["text_color"]}
    add_text(root, title, id="chart-title", x=width / 2, y=38, text_anchor="middle",
             font_family=font, font_size=style["title_size"], font_weight="600", fill=style["text_color"])
    plot = add(root, "g", id="plot-area")
    add(plot, "rect", id="plot-background", x=left, y=top, width=plot_w, height=plot_h,
        fill="#FFFFFF", stroke="#CCCCCC", stroke_width=0.8)

    def sy(value: float) -> float:
        return top + (y_max - value) / (y_max - y_min) * plot_h

    if kind == "bar":
        def sx(value: object) -> float:
            return left + (categories.index(str(value)) + 0.5) / len(categories) * plot_w
        x_numeric = None
    else:
        numeric_x = [number(row[xcfg["field"]], "x value") for row in rows]
        x_min, x_max = min(numeric_x), max(numeric_x)
        if x_min == x_max:
            x_min, x_max = x_min - 0.5, x_max + 0.5
        xcfg = dict(xcfg)
        if "min" in xcfg:
            x_min = number(xcfg["min"], "chart.x.min")
        if "max" in xcfg:
            x_max = number(xcfg["max"], "chart.x.max")
        require(x_min < x_max, "X scale min must be smaller than max")
        require(min(numeric_x) >= x_min and max(numeric_x) <= x_max, "Configured X scale clips a point")
        def sx(value: object) -> float:
            return left + (number(value, "x value") - x_min) / (x_max - x_min) * plot_w
        x_numeric = (x_min, x_max)

    axes = add(root, "g", id="axes-and-ticks")
    for tick_index, tick in enumerate(nice_ticks(y_min, y_max)):
        y = sy(tick)
        add(axes, "line", id=f"y-grid-{tick_index:02d}-{safe_id(tick_text(tick))}", x1=left, x2=left + plot_w,
            y1=y, y2=y, stroke=style["grid_color"], stroke_width=0.7)
        add(axes, "line", x1=left - 6, x2=left, y1=y, y2=y, stroke=style["axis_color"])
        add_text(axes, tick_text(tick), x=left - 10, y=y + 5, text_anchor="end", **common)
    add(axes, "line", id="y-axis", x1=left, x2=left, y1=top, y2=top + plot_h,
        stroke=style["axis_color"], stroke_width=style["line_width"])
    add(axes, "line", id="x-axis", x1=left, x2=left + plot_w, y1=top + plot_h, y2=top + plot_h,
        stroke=style["axis_color"], stroke_width=style["line_width"])
    x_tick_values = categories if kind == "bar" else nice_ticks(*x_numeric)
    rotate = kind == "bar" and max(map(len, categories), default=0) > 12
    for tick in x_tick_values:
        x = sx(tick)
        add(axes, "line", x1=x, x2=x, y1=top + plot_h, y2=top + plot_h + 6, stroke=style["axis_color"])
        attrs = dict(common)
        if rotate:
            add_text(axes, tick, x=x, y=top + plot_h + 24, text_anchor="end",
                     transform=f"rotate(-35 {x} {top + plot_h + 24})", **attrs)
        else:
            add_text(axes, tick_text(tick) if kind != "bar" else tick,
                     x=x, y=top + plot_h + 24, text_anchor="middle", **attrs)
    # Horizontal Y title avoids renderer-specific rotated-text clipping.
    add_text(axes, axis_label(ycfg), id="y-axis-title", x=left, y=top - 18,
             text_anchor="start", font_family=font, font_size=style["axis_title_size"], fill=style["text_color"])
    add_text(axes, axis_label(xcfg), id="x-axis-title", x=left + plot_w / 2, y=height - 20,
             text_anchor="middle", font_family=font, font_size=style["axis_title_size"], fill=style["text_color"])

    legend = add(root, "g", id="legend")
    legend_x = left
    for series_index, series in enumerate(series_values):
        color = style["colors"][series_index % len(style["colors"])]
        item = add(legend, "g", id=f"legend-{safe_id(series)}", data_series=series)
        add(item, "rect", x=legend_x, y=65, width=16, height=10, fill=color)
        add_text(item, series, x=legend_x + 23, y=76, **common)
        legend_x += 45 + display_width(series, number(style["font_size"], "font_size"))
    require(legend_x <= width - right + 45, "Legend exceeds canvas; shorten labels or increase width/right margin")

    marks_group = add(root, "g", id="data-marks")
    annotations = add(root, "g", id="provided-annotations")
    mappings = []
    csv_source = source_path.suffix.lower() == ".csv"
    series_groups = {
        series: add(marks_group, "g", id=f"series-{safe_id(series)}", data_series=series)
        for series in series_values
    }
    error_cfg = chart.get("error", {})
    n_cfg = chart.get("sample_size", {})
    sig_cfg = chart.get("significance", {})
    if sig_cfg:
        require(sig_cfg.get("meaning"), "significance.meaning is required; do not imply recomputation")
    for row_index, row in enumerate(rows):
        series = str(row.get(series_field, "series")) if series_field else "series"
        series_index = series_values.index(series)
        color = style["colors"][series_index % len(style["colors"])]
        mark_id = f"mark-r{row_index + 1:05d}"
        x_value, y_value = row[xcfg["field"]], number(row[ycfg["field"]], "y value")
        x, y = sx(x_value), sy(y_value)
        mark_x = x
        group = series_groups[series]
        geometry = {}
        if kind == "bar":
            group_width = plot_w / len(categories) * 0.72
            bar_width = group_width / len(series_values)
            baseline = sy(0.0)
            rect_x = x - group_width / 2 + series_index * bar_width
            mark_x = rect_x + bar_width / 2
            rect_y = min(y, baseline)
            rect_h = abs(baseline - y)
            add(group, "rect", id=mark_id, x=rect_x, y=rect_y, width=bar_width, height=rect_h,
                fill=color, data_source_row=row_index + 2 if csv_source else row_index,
                data_field=ycfg["field"], data_value=y_value)
            geometry = {"x": rect_x, "y": rect_y, "width": bar_width, "height": rect_h}
        else:
            add(group, "circle", id=mark_id, cx=x, cy=y, r=style["marker_size"], fill=color,
                data_source_row=row_index + 2 if csv_source else row_index,
                data_field=ycfg["field"], data_value=y_value)
            geometry = {"cx": x, "cy": y, "r": number(style["marker_size"], "marker_size")}
        if error_cfg:
            error = number(row[error_cfg["field"]], "error value")
            ey1, ey2 = sy(y_value - error), sy(y_value + error)
            add(group, "line", id=f"{mark_id}-error", x1=mark_x, x2=mark_x, y1=ey1, y2=ey2,
                stroke=color, stroke_width=1.2)
            add(group, "line", id=f"{mark_id}-error-low-cap", x1=mark_x - 4, x2=mark_x + 4, y1=ey1, y2=ey1, stroke=color)
            add(group, "line", id=f"{mark_id}-error-high-cap", x1=mark_x - 4, x2=mark_x + 4, y1=ey2, y2=ey2, stroke=color)
            geometry["error_y1"], geometry["error_y2"], geometry["error_x"] = ey1, ey2, mark_x
        if sig_cfg:
            add_text(annotations, row.get(sig_cfg["field"], ""), id=f"{mark_id}-significance",
                     x=mark_x, y=y - 12, text_anchor="middle", **common)
        field_map = {"x": {"field": xcfg["field"], "value": x_value},
                     "y": {"field": ycfg["field"], "value": y_value}}
        if series_field:
            field_map["series"] = {"field": series_field, "value": series}
        for name, cfg in [("error", error_cfg), ("sample_size", n_cfg), ("significance", sig_cfg)]:
            if cfg:
                field_map[name] = {"field": cfg["field"], "value": row.get(cfg["field"])}
        mappings.append({"id": mark_id, "series": series, "type": kind,
                         "source": source_locator(source_path, source_hash, row_index, csv_source),
                         "fields": field_map, "geometry": geometry})
    if kind == "line":
        # Connecting lines are separate from point marks and retain series identity.
        for series in series_values:
            points = [(index, row) for index, row in enumerate(rows)
                      if (str(row.get(series_field, "series")) if series_field else "series") == series]
            points.sort(key=lambda pair: number(pair[1][xcfg["field"]], "x value"))
            coords = " ".join(f"{sx(row[xcfg['field']])},{sy(number(row[ycfg['field']], 'y value'))}" for _, row in points)
            series_group = series_groups[series]
            line = ET.Element(qname("polyline"), {"id": f"connector-{safe_id(series)}", "points": coords,
                                                  "fill": "none", "stroke": style["colors"][series_values.index(series) % len(style["colors"])],
                                                  "stroke-width": str(style["line_width"])})
            series_group.insert(0, line)

    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_id(spec.get("output_stem", "figure"))
    svg_path = output_dir / f"{stem}.svg"
    mapping_path = output_dir / f"{stem}.mapping.json"
    font = font_report(style["font_family"])
    mapping = {"schema_version": "source-bound-figure-mapping/v1", "case_id": case_id,
               "generator_version": VERSION, "chart_type": kind, "source": {"path": str(source_path), "sha256": source_hash},
               "spec_sha256": spec_hash, "scales": {"x": axis_label(xcfg), "y": axis_label(ycfg),
               "y_min": y_min, "y_max": y_max, "series": series_values,
               "x_categories": categories, "x_min": x_numeric[0] if x_numeric else None,
               "x_max": x_numeric[1] if x_numeric else None},
               "error_meaning": error_cfg.get("meaning"), "significance_meaning": sig_cfg.get("meaning"),
               "sample_size_field": n_cfg.get("field"), "font": font, "marks": mappings,
               "scientific_review": "Required: automated geometry checks do not establish scientific correctness."}
    write_svg(root, svg_path, overwrite)
    mapping["svg"] = {"path": str(svg_path), "sha256": sha256(svg_path)}
    if mapping_path.exists() and not overwrite:
        raise CommandError(f"Refusing to overwrite mapping without --overwrite: {mapping_path}")
    dump_json(mapping_path, mapping)
    if strict_font and font["status"] != "available":
        raise CommandError(f"Requested font is not confirmed available: {font['status']}; editable SVG and mapping were saved", 3)
    export = spec.get("export", {})
    require(isinstance(export, dict), "export must be an object")
    formats = export.get("formats", [])
    require(isinstance(formats, list) and set(formats) <= {"png", "pdf"}, "export.formats may contain png and pdf only")
    export_report = None
    if formats:
        export_report = render_svg(svg_path, output_dir, stem, formats,
                                   int(export.get("png_width", style["png_width"])), overwrite)
    return {"status": "complete" if export_report is None or export_report["ok"] else "partial",
            "svg": str(svg_path), "mapping": str(mapping_path), "font": font,
            "export": str(output_dir / f"{stem}.export.json") if export_report else None}


def hex_rgb(color: str) -> tuple[int, int, int]:
    require(isinstance(color, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", color), f"Expected #RRGGBB color, got {color!r}")
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def blend(low: str, high: str, fraction: float) -> str:
    a, b = hex_rgb(low), hex_rgb(high)
    return "#" + "".join(f"{round(a[i] + (b[i] - a[i]) * fraction):02X}" for i in range(3))


def build_heatmap(spec_path: Path, spec: dict, output_dir: Path, work_dir: Path,
                  overwrite: bool, strict_font: bool) -> dict:
    case_id = spec.get("case_id")
    require(isinstance(case_id, str) and case_id, "case_id is required")
    chart = spec.get("chart")
    require(isinstance(chart, dict) and chart.get("type") == "heatmap", "chart.type must be heatmap")
    for key in ["row", "column", "value"]:
        require(isinstance(chart.get(key), dict) and chart[key].get("field"), f"chart.{key}.field is required")
    style = merge_style(spec)
    source_path, source_hash = resolve_source(spec_path, spec)
    rows, fields = read_rows(source_path)
    for key in ["row", "column", "value"]:
        require(chart[key]["field"] in fields, f"Required source column is absent: {chart[key]['field']}")
    row_values = list(dict.fromkeys(str(row[chart["row"]["field"]]) for row in rows))
    col_values = list(dict.fromkeys(str(row[chart["column"]["field"]]) for row in rows))
    seen, values = set(), []
    for index, row in enumerate(rows):
        key = (str(row[chart["row"]["field"]]), str(row[chart["column"]["field"]]))
        require(key not in seen, f"Duplicate heatmap cell {key} at data index {index}")
        seen.add(key)
        values.append(number(row[chart["value"]["field"]], f"heatmap value at data index {index}"))
    require(len(seen) == len(row_values) * len(col_values), "Heatmap has missing row/column cells")
    low, high = min(values), max(values)
    require(low < high, "Heatmap requires at least two distinct values")
    width, height = number(style["width"], "width"), number(style["height"], "height")
    margin = style["margin"]
    left, top = number(margin["left"], "left") + 40, number(margin["top"], "top")
    right, bottom = number(margin["right"], "right"), number(margin["bottom"], "bottom")
    plot_w, plot_h = width - left - right, height - top - bottom
    cell_w, cell_h = plot_w / len(col_values), plot_h / len(row_values)
    title = str(chart.get("title") or "Heatmap")
    spec_hash = hashlib.sha256(json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    root = new_svg(width, height, title, case_id, spec_hash)
    add(root, "rect", id="canvas-background", width=width, height=height, fill=style["background"])
    font = style["font_family"]
    common = {"font_family": font, "font_size": style["font_size"], "fill": style["text_color"]}
    add_text(root, title, id="chart-title", x=width / 2, y=38, text_anchor="middle",
             font_family=font, font_size=style["title_size"], font_weight="600")
    cells_group, labels = add(root, "g", id="heatmap-cells"), add(root, "g", id="axes-and-legend")
    mappings, csv_source = [], source_path.suffix.lower() == ".csv"
    for index, row in enumerate(rows):
        row_name, col_name = str(row[chart["row"]["field"]]), str(row[chart["column"]["field"]])
        value = number(row[chart["value"]["field"]], "heatmap value")
        x = left + col_values.index(col_name) * cell_w
        y = top + row_values.index(row_name) * cell_h
        color = blend(style["heatmap_low"], style["heatmap_high"], (value - low) / (high - low))
        mark_id = f"mark-r{index + 1:05d}"
        add(cells_group, "rect", id=mark_id, x=x, y=y, width=cell_w, height=cell_h, fill=color,
            stroke="#FFFFFF", stroke_width=1, data_value=value,
            data_source_row=index + 2 if csv_source else index)
        if chart.get("show_values", True):
            add_text(cells_group, tick_text(value), id=f"{mark_id}-label", x=x + cell_w / 2, y=y + cell_h / 2 + 5,
                     text_anchor="middle", font_family=font, font_size=style["font_size"],
                     fill="#FFFFFF" if (value - low) / (high - low) > 0.58 else "#111111")
        mappings.append({"id": mark_id, "type": "heatmap_cell", "source": source_locator(source_path, source_hash, index, csv_source),
                         "fields": {"row": {"field": chart["row"]["field"], "value": row_name},
                                    "column": {"field": chart["column"]["field"], "value": col_name},
                                    "value": {"field": chart["value"]["field"], "value": value}},
                         "geometry": {"x": x, "y": y, "width": cell_w, "height": cell_h}, "fill": color})
    for index, name in enumerate(row_values):
        add_text(labels, name, x=left - 10, y=top + (index + 0.5) * cell_h + 5, text_anchor="end", **common)
    for index, name in enumerate(col_values):
        add_text(labels, name, x=left + (index + 0.5) * cell_w, y=top - 12, text_anchor="middle", **common)
    add_text(labels, axis_label(chart["value"]), id="color-scale-title", x=left, y=height - 48, **common)
    for index in range(6):
        fraction = index / 5
        add(labels, "rect", id=f"color-scale-{index}", x=left + 220 + index * 32, y=height - 64,
            width=32, height=16, fill=blend(style["heatmap_low"], style["heatmap_high"], fraction))
    add_text(labels, tick_text(low), x=left + 220, y=height - 26, text_anchor="middle", **common)
    add_text(labels, tick_text(high), x=left + 380, y=height - 26, text_anchor="middle", **common)
    stem = safe_id(spec.get("output_stem", "heatmap"))
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    svg_path, mapping_path = output_dir / f"{stem}.svg", output_dir / f"{stem}.mapping.json"
    font_info = font_report(font)
    mapping = {"schema_version": "source-bound-figure-mapping/v1", "case_id": case_id, "generator_version": VERSION,
               "chart_type": "heatmap", "source": {"path": str(source_path), "sha256": source_hash}, "spec_sha256": spec_hash,
               "scales": {"rows": row_values, "columns": col_values, "value_min": low, "value_max": high,
                          "low_color": style["heatmap_low"], "high_color": style["heatmap_high"]},
               "font": font_info, "marks": mappings,
               "scientific_review": "Required: automated geometry checks do not establish scientific correctness."}
    write_svg(root, svg_path, overwrite)
    mapping["svg"] = {"path": str(svg_path), "sha256": sha256(svg_path)}
    dump_json(mapping_path, mapping)
    if strict_font and font_info["status"] != "available":
        raise CommandError("Requested font is not confirmed available; editable SVG and mapping were saved", 3)
    export = spec.get("export", {})
    formats = export.get("formats", [])
    export_report = None
    if formats:
        export_report = render_svg(svg_path, output_dir, stem, formats,
                                   int(export.get("png_width", style["png_width"])), overwrite)
    return {"status": "complete" if export_report is None or export_report["ok"] else "partial",
            "svg": str(svg_path), "mapping": str(mapping_path), "font": font_info,
            "export": str(output_dir / f"{stem}.export.json") if export_report else None}


def boundary_point(center: tuple[float, float], other: tuple[float, float], width: float, height: float):
    cx, cy = center
    ox, oy = other
    dx, dy = ox - cx, oy - cy
    if dx == 0 and dy == 0:
        return center
    scale = min((width / 2) / abs(dx) if dx else float("inf"),
                (height / 2) / abs(dy) if dy else float("inf"))
    return cx + dx * scale, cy + dy * scale


def relation_style(relation: str) -> dict:
    styles = {
        "activation": {"stroke": "#2471A3", "stroke_width": 2},
        "inhibition": {"stroke": "#C0392B", "stroke_width": 2},
        "correlation": {"stroke": "#7D3C98", "stroke_width": 1.7, "stroke_dasharray": "6 4"},
        "contains": {"stroke": "#555555", "stroke_width": 1.6},
        "parallel": {"stroke": "#666666", "stroke_width": 1.5},
        "temporal": {"stroke": "#333333", "stroke_width": 1.7, "stroke_dasharray": "8 4"},
        "causal": {"stroke": "#333333", "stroke_width": 1.7}
    }
    return dict(styles[relation])


def draw_relation_end(parent: ET.Element, edge_id: str, start, end, relation: str) -> None:
    """Draw explicit vector end symbols; unlike SVG markers, these survive simple renderers."""
    if relation == "parallel":
        return
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    require(length > 0, f"Zero-length relationship: {edge_id}")
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    style = relation_style(relation)
    color = style["stroke"]
    if relation == "inhibition":
        add(parent, "line", id=f"{edge_id}-inhibition-bar",
            x1=end[0] + px * 9, y1=end[1] + py * 9,
            x2=end[0] - px * 9, y2=end[1] - py * 9,
            stroke=color, stroke_width=3, data_symbol="inhibition")
        return
    base = (end[0] - ux * 13, end[1] - uy * 13)
    left = (base[0] + px * 5.5, base[1] + py * 5.5)
    right = (base[0] - px * 5.5, base[1] - py * 5.5)
    points = f"{end[0]},{end[1]} {left[0]},{left[1]} {right[0]},{right[1]}"
    if relation == "contains":
        add(parent, "polyline", id=f"{edge_id}-open-arrow", points=points,
            fill="none", stroke=color, stroke_width=1.6, data_symbol="contains")
    else:
        add(parent, "polygon", id=f"{edge_id}-arrowhead", points=points,
            fill=color, stroke=color, stroke_width=0.6, data_symbol=relation)


def build_diagram(spec_path: Path, spec: dict, output_dir: Path, work_dir: Path,
                  overwrite: bool, strict_font: bool) -> dict:
    case_id = spec.get("case_id")
    require(isinstance(case_id, str) and case_id, "case_id is required")
    diagram = spec.get("diagram")
    require(isinstance(diagram, dict), "diagram object is required")
    nodes, edges = diagram.get("nodes"), diagram.get("edges")
    require(isinstance(nodes, list) and nodes, "diagram.nodes must be a nonempty array")
    require(isinstance(edges, list), "diagram.edges must be an array")
    style = merge_style(spec)
    width, height = number(diagram.get("width", style["width"]), "diagram.width"), number(diagram.get("height", style["height"]), "diagram.height")
    title = str(diagram.get("title") or "Scientific relationship diagram")
    spec_hash = hashlib.sha256(json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    root = new_svg(width, height, title, case_id, spec_hash)
    add(root, "rect", id="canvas-background", width=width, height=height, fill=style["background"])
    font = style["font_family"]
    add_text(root, title, id="diagram-title", x=width / 2, y=38, text_anchor="middle",
             font_family=font, font_size=style["title_size"], font_weight="600")
    node_map = {}
    node_ids = set()
    for node in nodes:
        require(isinstance(node, dict) and node.get("id") and node.get("label"), "Every node needs id and label")
        node_id = str(node["id"])
        require(node_id not in node_ids and safe_id(node_id) == node_id, f"Node ID must be unique and safe: {node_id}")
        node_ids.add(node_id)
        for key in ["x", "y"]:
            require(key in node, f"Node {node_id} requires center coordinate {key}")
        nw, nh = number(node.get("width", 160), "node width"), number(node.get("height", 62), "node height")
        nx, ny = number(node["x"], "node x"), number(node["y"], "node y")
        require(nx - nw / 2 >= 0 and nx + nw / 2 <= width and ny - nh / 2 >= 55 and ny + nh / 2 <= height,
                f"Node {node_id} exceeds canvas or title area")
        require(display_width(node["label"], number(style["font_size"], "font size")) <= nw - 16,
                f"Node label exceeds node width: {node_id}; split lines manually or enlarge the node")
        node_map[node_id] = {**node, "x": nx, "y": ny, "width": nw, "height": nh}
    edge_layer, node_layer = add(root, "g", id="relationships"), add(root, "g", id="entities")
    relation_types = {"activation", "inhibition", "causal", "correlation", "contains", "parallel", "temporal"}
    edge_records = []
    edge_ids = set()
    for index, edge in enumerate(edges):
        require(isinstance(edge, dict), f"Edge {index} must be an object")
        source, target, relation = edge.get("source"), edge.get("target"), edge.get("type")
        require(source in node_map and target in node_map, f"Edge {index} references an unknown source or target")
        require(source != target, f"Self-edge is not supported without explicit routing: {source}")
        require(relation in relation_types, f"Unsupported relationship type: {relation}")
        edge_id = str(edge.get("id", f"edge-{index + 1}"))
        require(safe_id(edge_id) == edge_id, f"Unsafe edge ID: {edge_id}")
        require(edge_id not in edge_ids, f"Duplicate edge ID: {edge_id}")
        edge_ids.add(edge_id)
        s, t = node_map[source], node_map[target]
        start = boundary_point((s["x"], s["y"]), (t["x"], t["y"]), s["width"], s["height"])
        end = boundary_point((t["x"], t["y"]), (s["x"], s["y"]), t["width"], t["height"])
        attrs = {"id": edge_id, "x1": start[0], "y1": start[1], "x2": end[0], "y2": end[1],
                 "data_source": source, "data_target": target, "data_relation": relation,
                 **relation_style(relation)}
        add(edge_layer, "line", **attrs)
        draw_relation_end(edge_layer, edge_id, start, end, relation)
        if edge.get("label"):
            add_text(edge_layer, edge["label"], id=f"{edge_id}-label", x=(start[0] + end[0]) / 2,
                     y=(start[1] + end[1]) / 2 - 8, text_anchor="middle", font_family=font,
                     font_size=style["font_size"], fill=style["text_color"])
        edge_records.append({"id": edge_id, "source": source, "target": target, "type": relation,
                             "evidence": edge.get("evidence"), "uncertainty": edge.get("uncertainty")})
    for node_id, node in node_map.items():
        group = add(node_layer, "g", id=f"entity-{node_id}", data_entity=node_id, data_group=node.get("group"))
        add(group, "rect", id=f"node-{node_id}", x=node["x"] - node["width"] / 2, y=node["y"] - node["height"] / 2,
            width=node["width"], height=node["height"], rx=8, fill=node.get("fill", "#F4F7FB"),
            stroke=node.get("stroke", "#34515E"), stroke_width=1.4)
        add_text(group, node["label"], id=f"label-{node_id}", x=node["x"], y=node["y"] + 5,
                 text_anchor="middle", font_family=font, font_size=style["font_size"], fill=style["text_color"])
    legend = add(root, "g", id="relationship-legend")
    used = list(dict.fromkeys(edge["type"] for edge in edges))
    lx, ly = 30, height - 28
    for relation in used:
        start, end = (lx, ly), (lx + 38, ly)
        add(legend, "line", id=f"legend-line-{relation}", x1=start[0], y1=start[1], x2=end[0], y2=end[1],
            **relation_style(relation))
        draw_relation_end(legend, f"legend-{relation}", start, end, relation)
        add_text(legend, relation, x=lx + 48, y=ly + 4, font_family=font, font_size=12, fill=style["text_color"])
        lx += 48 + display_width(relation, 12) + 24
    require(lx <= width + 20, "Relationship legend exceeds canvas; increase diagram width")
    stem = safe_id(spec.get("output_stem", "diagram"))
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    svg_path, mapping_path = output_dir / f"{stem}.svg", output_dir / f"{stem}.mapping.json"
    font_info = font_report(font)
    mapping = {"schema_version": "source-bound-relationship-mapping/v1", "case_id": case_id,
               "generator_version": VERSION, "source_materials": spec.get("source_materials", []),
               "spec_sha256": spec_hash, "font": font_info,
               "nodes": [{"id": node_id, "label": node["label"], "group": node.get("group"),
                          "evidence": node.get("evidence"), "uncertainty": node.get("uncertainty")} for node_id, node in node_map.items()],
               "edges": edge_records,
               "scientific_review": "Required: relation labels and directions must be checked against the actual sources."}
    write_svg(root, svg_path, overwrite)
    mapping["svg"] = {"path": str(svg_path), "sha256": sha256(svg_path)}
    dump_json(mapping_path, mapping)
    if strict_font and font_info["status"] != "available":
        raise CommandError("Requested font is not confirmed available; editable SVG and mapping were saved", 3)
    export = spec.get("export", {})
    formats = export.get("formats", [])
    export_report = None
    if formats:
        export_report = render_svg(svg_path, output_dir, stem, formats,
                                   int(export.get("png_width", style["png_width"])), overwrite)
    return {"status": "complete" if export_report is None or export_report["ok"] else "partial",
            "svg": str(svg_path), "mapping": str(mapping_path), "font": font_info,
            "export": str(output_dir / f"{stem}.export.json") if export_report else None}


def svg_dimensions(svg_path: Path) -> tuple[int, int]:
    root = ET.parse(svg_path).getroot()
    match = re.match(r"([0-9.]+)", root.attrib.get("width", ""))
    width = float(match.group(1)) if match else 960.0
    match = re.match(r"([0-9.]+)", root.attrib.get("height", ""))
    height = float(match.group(1)) if match else 600.0
    return round(width), round(height)


def run_command(command: list[str], timeout: int = 120) -> dict:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        return {"command": command, "returncode": result.returncode,
                "stdout": result.stdout[-4000:], "stderr": result.stderr[-4000:]}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"command": command, "returncode": 127, "stdout": "", "stderr": str(exc)}


def png_dimensions(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        header = handle.read(24)
    require(len(header) >= 24 and header.startswith(b"\x89PNG\r\n\x1a\n"), f"Invalid PNG signature: {path}")
    return struct.unpack(">II", header[16:24])


def pdf_info(path: Path) -> dict:
    with path.open("rb") as handle:
        start = handle.read(8)
    require(start.startswith(b"%PDF-"), f"Invalid PDF signature: {path}")
    data = path.read_bytes()
    require(b"%%EOF" in data[-2048:], f"PDF has no nearby EOF marker: {path}")
    executable = shutil.which("pdfinfo")
    if executable:
        result = run_command([executable, str(path)], timeout=30)
        require(result["returncode"] == 0, f"pdfinfo could not open {path}: {result['stderr']}")
        pages = None
        for line in result["stdout"].splitlines():
            if line.startswith("Pages:"):
                pages = int(line.split(":", 1)[1].strip())
        require(pages is not None and pages > 0, "PDF page count was not confirmed")
        return {"signature": True, "openable": True, "pages": pages, "checker": "pdfinfo"}
    return {"signature": True, "openable": None, "pages": None,
            "checker": None, "limitation": "pdfinfo unavailable; only signature and EOF were checked"}


def render_svg(svg_path: Path, output_dir: Path, stem: str, formats: list[str],
               png_width: int, overwrite: bool) -> dict:
    require(svg_path.is_file(), f"SVG not found: {svg_path}")
    try:
        ET.parse(svg_path)
    except ET.ParseError as exc:
        raise CommandError(f"Cannot render invalid SVG: {exc}", 3)
    require(set(formats) <= {"png", "pdf"}, "Only png and pdf exports are supported")
    require(png_width > 0, "png_width must be positive")
    report = {"schema_version": "source-bound-export/v1", "created_at": now(), "generator_version": VERSION,
              "svg": {"path": str(svg_path.resolve()), "sha256": sha256(svg_path)}, "requested_formats": formats,
              "exports": [], "ok": True}
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / f"{stem}.export.json"
    svg_width, svg_height = svg_dimensions(svg_path)
    for fmt in formats:
        target = output_dir / f"{stem}.{fmt}"
        if target.exists() and not overwrite:
            raise CommandError(f"Refusing to overwrite export without --overwrite: {target}")
        attempts = []
        selected = None
        item = {"format": fmt, "path": str(target.absolute()), "renderer": None, "attempts": attempts, "ok": False}
        # Always render to a new file on the output filesystem. A stale target can never satisfy success.
        with tempfile.TemporaryDirectory(prefix=".render-", dir=output_dir) as temporary:
            produced = Path(temporary) / target.name
            candidates = (["cairosvg", "rsvg-convert", "inkscape", "imagemagick"] if fmt == "png" else
                          ["cairosvg", "rsvg-convert", "inkscape", "libreoffice", "imagemagick"])
            for candidate in candidates:
                if candidate == "cairosvg" and shutil.which("cairosvg"):
                    command = ["cairosvg", str(svg_path), "-f", fmt, "-o", str(produced)]
                    if fmt == "png":
                        command += ["-W", str(png_width), "-H", str(round(png_width * svg_height / svg_width))]
                elif candidate == "rsvg-convert" and shutil.which("rsvg-convert"):
                    command = ["rsvg-convert", str(svg_path), "-f", fmt, "-o", str(produced)]
                    if fmt == "png":
                        command += ["-w", str(png_width), "-h", str(round(png_width * svg_height / svg_width))]
                elif candidate == "inkscape" and shutil.which("inkscape"):
                    command = ["inkscape", str(svg_path), f"--export-type={fmt}", f"--export-filename={produced}"]
                    if fmt == "png":
                        command += [f"--export-width={png_width}"]
                elif candidate == "libreoffice" and fmt == "pdf" and shutil.which("soffice"):
                    lo_dir = Path(temporary) / "libreoffice"
                    lo_dir.mkdir()
                    profile = lo_dir / "profile"
                    command = ["soffice", "--headless", f"-env:UserInstallation={profile.as_uri()}",
                               "--convert-to", "pdf", "--outdir", str(lo_dir), str(svg_path)]
                    attempt = run_command(command)
                    attempts.append({"tool": candidate, **attempt})
                    lo_produced = lo_dir / f"{svg_path.stem}.pdf"
                    if attempt["returncode"] == 0 and lo_produced.is_file():
                        os.replace(lo_produced, produced)
                        selected = candidate
                        break
                    continue
                elif candidate == "imagemagick" and shutil.which("convert"):
                    command = ["convert", "-background", "white"]
                    if fmt == "png":
                        density = 96 * png_width / svg_width
                        command += ["-density", f"{density:.6f}"]
                    command += [str(svg_path), str(produced)]
                else:
                    continue
                attempt = run_command(command)
                attempts.append({"tool": candidate, **attempt})
                if attempt["returncode"] == 0 and produced.is_file():
                    selected = candidate
                    break
            item["renderer"] = selected
            if selected and produced.is_file():
                try:
                    if fmt == "png":
                        actual_width, actual_height = png_dimensions(produced)
                        expected_height = round(png_width * svg_height / svg_width)
                        item["dimensions"] = {"width": actual_width, "height": actual_height}
                        item["dimension_match"] = abs(actual_width - png_width) <= 2 and abs(actual_height - expected_height) <= 2
                        require(item["dimension_match"], f"Rendered PNG dimensions {actual_width}x{actual_height} do not match requested aspect/size")
                    else:
                        item["pdf"] = pdf_info(produced)
                    os.replace(produced, target)
                    item["bytes"] = target.stat().st_size
                    item["sha256"] = sha256(target)
                    item["ok"] = item["bytes"] > 0 and (fmt == "png" or item["pdf"].get("openable") is True)
                    if fmt == "pdf" and item["pdf"].get("openable") is not True:
                        item["error"] = "PDF was written, but page count/openability could not be confirmed with pdfinfo"
                except (CommandError, OSError, ValueError) as exc:
                    item["error"] = str(exc)
            else:
                item["error"] = "No available renderer produced a new requested file"
        item["stale_target_preserved"] = bool(target.exists() and not item["ok"])
        report["exports"].append(item)
        report["ok"] = report["ok"] and item["ok"]
        dump_json(report_path, report)
    if not report["ok"]:
        raise CommandError(f"One or more exports failed or remain unverified; see {report_path}", 3)
    return report


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def semantic_snapshot(root: ET.Element, excluded_ids: set[str]) -> str:
    records = []
    def visit(node: ET.Element, excluded: bool):
        node_id = node.attrib.get("id")
        excluded_here = excluded or node_id in excluded_ids
        if not excluded_here:
            records.append((local_name(node.tag), tuple(sorted(node.attrib.items())), node.text or "", len(node)))
        for child in list(node):
            visit(child, excluded_here)
    visit(root, False)
    return hashlib.sha256(json.dumps(records, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def effective_font_family(root: ET.Element, target: ET.Element) -> str | None:
    parents = {child: parent for parent in root.iter() for child in parent}
    node = target
    while node is not None:
        family = node.attrib.get("font-family")
        if not family:
            style = node.attrib.get("style", "")
            match = re.search(r"(?:^|;)\s*font-family\s*:\s*([^;]+)", style)
            family = match.group(1).strip().strip("'\"") if match else None
        if family:
            return family.split(",", 1)[0].strip().strip("'\"")
        node = parents.get(node)
    return None


def edit_svg(spec_path: Path, spec: dict, output_dir: Path, work_dir: Path,
             overwrite: bool, strict_font: bool = False) -> dict:
    case_id = spec.get("case_id")
    require(isinstance(case_id, str) and case_id, "case_id is required")
    raw_input = spec.get("input_svg")
    require(isinstance(raw_input, str) and raw_input, "input_svg is required")
    input_path = Path(raw_input)
    if not input_path.is_absolute():
        input_path = spec_path.parent / input_path
    input_path = input_path.resolve()
    require(input_path.is_file(), f"Input SVG not found: {input_path}")
    changes = spec.get("changes")
    require(isinstance(changes, list) and changes, "changes must be a nonempty array")
    require(all(isinstance(change, dict) and isinstance(change.get("id"), str) and change["id"] for change in changes),
            "Every change requires a nonempty target id")
    try:
        tree = ET.parse(input_path)
    except ET.ParseError as exc:
        raise CommandError(f"Input SVG is invalid: {exc}")
    root = tree.getroot()
    require(local_name(root.tag) == "svg", "Input root is not SVG")
    before_hash = sha256(input_path)
    target_ids = {str(change.get("id")) for change in changes}
    before_non_target = semantic_snapshot(root, target_ids)
    records = []
    for change in changes:
        target_id = str(change.get("id"))
        matches = [node for node in root.iter() if node.attrib.get("id") == target_id]
        require(len(matches) == 1, f"Target id must occur exactly once: {target_id}")
        node = matches[0]
        action = change.get("action")
        record = {"id": target_id, "action": action, "evidence": change.get("evidence"),
                  "uncertainty": change.get("uncertainty")}
        if action == "set_text":
            require(local_name(node.tag) in {"text", "tspan", "title", "desc"}, f"Target is not editable text: {target_id}")
            require(isinstance(change.get("value"), str), "set_text requires a string value")
            record["before"], record["after"] = "".join(node.itertext()), change["value"]
            record["removed_child_elements"] = len(node)
            node.text = change["value"]
            for child in list(node):
                node.remove(child)
        elif action == "set_attribute":
            name = change.get("name")
            require(local_name(node.tag) not in {"g", "svg", "defs", "marker"},
                    f"Container editing could alter non-target descendants; target a leaf element: {target_id}")
            require(isinstance(name, str) and re.fullmatch(r"[A-Za-z_:][-A-Za-z0-9_:.]*", name), "Invalid attribute name")
            geometry_attributes = {"id", "width", "height", "viewBox", "x", "y", "x1", "x2", "y1", "y2",
                                   "cx", "cy", "r", "rx", "ry", "points", "d", "transform"}
            require(name not in geometry_attributes or change.get("allow_geometry", False),
                    f"Geometry/root attribute {name} requires allow_geometry=true")
            if name == "style":
                css_value = re.sub(r"/\*.*?\*/", "", change.get("value", ""), flags=re.DOTALL)
                css_properties = {match.group(1).lower() for match in re.finditer(r"(?:^|;)\s*([-A-Za-z]+)\s*:", css_value)}
                css_geometry = {"transform", "translate", "scale", "rotate", "matrix", "x", "y", "width", "height", "cx", "cy", "r"}
                require(not (css_properties & css_geometry) or change.get("allow_geometry", False),
                        "CSS geometry/transform changes require allow_geometry=true")
            require(not name.lower().startswith("on"), "Event handler attributes are not allowed")
            require(isinstance(change.get("value"), str), "set_attribute requires a string value")
            record["name"], record["before"], record["after"] = name, node.attrib.get(name), change["value"]
            node.set(name, change["value"])
        else:
            raise CommandError(f"Unsupported edit action: {action}; use set_text or set_attribute")
        records.append(record)
    after_non_target = semantic_snapshot(root, target_ids)
    require(before_non_target == after_non_target, "Non-target semantic content changed unexpectedly")
    stem = safe_id(spec.get("output_stem", "edited-figure"))
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    svg_path = output_dir / f"{stem}.svg"
    write_svg(root, svg_path, overwrite)
    change_path = output_dir / f"{stem}.changes.json"
    change_record = {"schema_version": "source-preserving-edit/v1", "case_id": case_id,
                     "input": {"path": str(input_path), "sha256": before_hash},
                     "output": {"path": str(svg_path), "sha256": sha256(svg_path)},
                     "target_ids": sorted(target_ids), "changes": records,
                     "non_target_semantic_sha256_before": before_non_target,
                     "non_target_semantic_sha256_after": after_non_target,
                     "non_target_semantic_unchanged": True,
                     "scope_note": "XML serialization may change formatting; semantic non-target structure, attributes and text were compared."}
    font_checks = []
    for target_id in sorted(target_ids):
        target = next(node for node in root.iter() if node.attrib.get("id") == target_id)
        if local_name(target.tag) in {"text", "tspan"}:
            family = effective_font_family(root, target)
            font_checks.append({"id": target_id, **(font_report(family) if family else
                                {"requested": None, "resolved": None, "status": "font_not_specified"})})
    change_record["font_checks"] = font_checks
    dump_json(change_path, change_record)
    if strict_font and any(check["status"] != "available" for check in font_checks):
        raise CommandError("Edited text font is not confirmed available; edited SVG and change record were saved", 3)
    formats = spec.get("export", {}).get("formats", [])
    if formats:
        render_svg(svg_path, output_dir, stem, formats,
                   int(spec.get("export", {}).get("png_width", 1920)), overwrite)
    return {"status": "complete", "svg": str(svg_path), "changes": str(change_path)}


def verify_svg(svg_path: Path, mapping_path: Path | None, png_path: Path | None,
               pdf_path: Path | None, report_path: Path, export_path: Path | None = None,
               case_id: str | None = None, changes_path: Path | None = None) -> dict:
    issues, warnings = [], []
    mapping_case_id = None
    mapping_required = False
    change_binding = changes_path
    change_checks = {"required": bool(changes_path), "provided": False, "validated": False}
    try:
        tree = ET.parse(svg_path)
        root = tree.getroot()
        require(local_name(root.tag) == "svg", "Root element is not svg")
        nodes = list(root.iter())
        ids = [node.attrib["id"] for node in nodes if "id" in node.attrib]
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        if duplicates:
            issues.append(f"Duplicate SVG IDs: {duplicates}")
        id_set = set(ids)
        images = [node for node in nodes if local_name(node.tag) == "image"]
        if images:
            issues.append("Embedded raster image elements found; editable vector output is not confirmed")
        texts = [node for node in nodes if local_name(node.tag) in {"text", "tspan"}]
        if not texts:
            warnings.append("No editable text elements found")
        for node in nodes:
            for attr, value in node.attrib.items():
                for ref in re.findall(r"url\(#([^\)]+)\)", value):
                    if ref not in id_set:
                        issues.append(f"Unresolved SVG reference #{ref}")
        width, height = svg_dimensions(svg_path)
        for node in nodes:
            if local_name(node.tag) == "rect" and "x" in node.attrib and "y" in node.attrib:
                try:
                    x, y = float(node.attrib["x"]), float(node.attrib["y"])
                    w, h = float(node.attrib.get("width", 0)), float(node.attrib.get("height", 0))
                    if x < -0.01 or y < -0.01 or x + w > width + 0.01 or y + h > height + 0.01:
                        issues.append(f"Rectangle outside canvas: {node.attrib.get('id', '(no id)')}")
                except ValueError:
                    issues.append(f"Non-numeric rectangle geometry: {node.attrib.get('id', '(no id)')}")
        issues.extend(text_canvas_issues(root, width, height))
        mapping_required = any("data-source-row" in node.attrib or "data-relation" in node.attrib for node in nodes)
        mapping_checks = {"provided": bool(mapping_path), "required": mapping_required, "marks_checked": 0}
        if mapping_required and not mapping_path:
            issues.append("Source-bound data/relationship marks require --mapping; only unrelated existing SVG edits may omit it")
        if mapping_path:
            mapping = load_json(mapping_path)
            require(mapping.get("case_id"), "Mapping has no case_id")
            mapping_case_id = mapping["case_id"]
            if case_id and mapping_case_id != case_id:
                issues.append(f"Mapping case_id mismatch: {mapping_case_id!r} != {case_id!r}")
            if mapping.get("chart_type") in {"bar", "line", "scatter", "heatmap"} and not mapping.get("marks"):
                issues.append("Data mapping contains no marks; source traceability is not demonstrated")
            svg_record = mapping.get("svg", {})
            if svg_record.get("sha256") and svg_record["sha256"] != sha256(svg_path):
                issues.append("Mapping SVG SHA-256 does not match the verified SVG")
            source = mapping.get("source")
            source_rows = None
            if isinstance(source, dict) and source.get("path"):
                source_path = Path(source["path"])
                if source_path.is_file():
                    if source.get("sha256") != sha256(source_path):
                        issues.append("Source data SHA-256 differs from mapping record")
                    else:
                        source_rows, _ = read_rows(source_path)
                else:
                    warnings.append("Original source path is unavailable; source hash and row values could not be rechecked")
            for mark in mapping.get("marks", []):
                if source_rows is not None:
                    locator = mark.get("source", {})
                    row_index = locator.get("row_number") - 2 if locator.get("row_number") is not None else locator.get("array_index")
                    if not isinstance(row_index, int) or row_index < 0 or row_index >= len(source_rows):
                        issues.append(f"Invalid source row locator for {mark.get('id')}")
                    else:
                        source_row = source_rows[row_index]
                        for role, field_record in mark.get("fields", {}).items():
                            if not isinstance(field_record, dict) or not field_record.get("field"):
                                continue
                            field_name = field_record["field"]
                            if field_name not in source_row:
                                issues.append(f"Source field {field_name} absent for {mark.get('id')}")
                                continue
                            expected_value, actual_value = field_record.get("value"), source_row.get(field_name)
                            try:
                                same = math.isclose(number(expected_value, "mapped value"), number(actual_value, "source value"),
                                                    rel_tol=1e-9, abs_tol=1e-12)
                            except CommandError:
                                same = str(expected_value) == str(actual_value)
                            if not same:
                                issues.append(f"Source value mismatch for {mark.get('id')} role {role}")
                matches = [node for node in nodes if node.attrib.get("id") == mark.get("id")]
                if len(matches) != 1:
                    issues.append(f"Mapped mark does not occur exactly once: {mark.get('id')}")
                    continue
                node = matches[0]
                geometry = mark.get("geometry", {})
                for key, expected in geometry.items():
                    if key.startswith("error_"):
                        continue
                    actual = node.attrib.get(key)
                    if actual is None:
                        issues.append(f"Mapped geometry {key} absent on {mark.get('id')}")
                    elif not math.isclose(float(actual), float(expected), rel_tol=1e-6, abs_tol=1e-4):
                        issues.append(f"Mapped geometry {key} differs on {mark.get('id')}")
                chart_type = mapping.get("chart_type")
                scales = mapping.get("scales", {})
                plot_nodes = [item for item in nodes if item.attrib.get("id") == "plot-background"]
                if chart_type in {"bar", "line", "scatter"} and len(plot_nodes) == 1:
                    plot_top = float(plot_nodes[0].attrib["y"])
                    plot_height = float(plot_nodes[0].attrib["height"])
                    y_min, y_max = float(scales["y_min"]), float(scales["y_max"])
                    y_value = number(mark["fields"]["y"]["value"], "mapped y")
                    expected_cy = plot_top + (y_max - y_value) / (y_max - y_min) * plot_height
                    if chart_type == "bar":
                        baseline = plot_top + (y_max - 0.0) / (y_max - y_min) * plot_height
                        expected_y, expected_height = min(expected_cy, baseline), abs(baseline - expected_cy)
                        if not math.isclose(float(node.attrib["y"]), expected_y, abs_tol=1e-4):
                            issues.append(f"Independent Y mapping mismatch for {mark.get('id')}")
                        if not math.isclose(float(node.attrib["height"]), expected_height, abs_tol=1e-4):
                            issues.append(f"Independent bar-height mismatch for {mark.get('id')}")
                    elif not math.isclose(float(node.attrib["cy"]), expected_cy, abs_tol=1e-4):
                        issues.append(f"Independent Y mapping mismatch for {mark.get('id')}")
                if chart_type == "heatmap":
                    value = number(mark["fields"]["value"]["value"], "mapped heatmap value")
                    low, high = float(scales["value_min"]), float(scales["value_max"])
                    expected_fill = blend(scales["low_color"], scales["high_color"], (value - low) / (high - low))
                    if node.attrib.get("fill", "").upper() != expected_fill.upper():
                        issues.append(f"Independent color-scale mismatch for {mark.get('id')}")
                if "error_y1" in geometry or "error_y2" in geometry:
                    error_nodes = [item for item in nodes if item.attrib.get("id") == f"{mark.get('id')}-error"]
                    if len(error_nodes) != 1:
                        issues.append(f"Error line absent for {mark.get('id')}")
                    else:
                        error_node = error_nodes[0]
                        if not math.isclose(float(error_node.attrib["y1"]), float(geometry["error_y1"]), abs_tol=1e-4) or not math.isclose(float(error_node.attrib["y2"]), float(geometry["error_y2"]), abs_tol=1e-4):
                            issues.append(f"Error-line endpoints differ for {mark.get('id')}")
                        expected_x = float(node.attrib.get("x", 0)) + float(node.attrib.get("width", 0)) / 2 if chart_type == "bar" else float(node.attrib.get("cx", 0))
                        if not math.isclose(float(error_node.attrib["x1"]), expected_x, abs_tol=1e-4) or not math.isclose(float(error_node.attrib["x2"]), expected_x, abs_tol=1e-4):
                            issues.append(f"Error-line X does not match the series mark for {mark.get('id')}")
                        for suffix, y_key in [("low-cap", "error_y1"), ("high-cap", "error_y2")]:
                            caps = [item for item in nodes if item.attrib.get("id") == f"{mark.get('id')}-error-{suffix}"]
                            if len(caps) != 1:
                                issues.append(f"Error cap {suffix} absent for {mark.get('id')}")
                                continue
                            cap = caps[0].attrib
                            cap_center = (float(cap["x1"]) + float(cap["x2"])) / 2
                            if not math.isclose(cap_center, expected_x, abs_tol=1e-4):
                                issues.append(f"Error cap X mismatch for {mark.get('id')} {suffix}")
                            if not math.isclose(float(cap["y1"]), float(geometry[y_key]), abs_tol=1e-4) or not math.isclose(float(cap["y2"]), float(geometry[y_key]), abs_tol=1e-4):
                                issues.append(f"Error cap Y mismatch for {mark.get('id')} {suffix}")
                significance_nodes = [item for item in nodes if item.attrib.get("id") == f"{mark.get('id')}-significance"]
                if significance_nodes:
                    expected_x = float(node.attrib.get("x", 0)) + float(node.attrib.get("width", 0)) / 2 if chart_type == "bar" else float(node.attrib.get("cx", 0))
                    if not math.isclose(float(significance_nodes[0].attrib["x"]), expected_x, abs_tol=1e-4):
                        issues.append(f"Significance label X does not match the series mark for {mark.get('id')}")
                mapping_checks["marks_checked"] += 1
            mapped_mark_ids = {mark.get("id") for mark in mapping.get("marks", [])}
            actual_mark_ids = {node.attrib.get("id") for node in nodes if "data-source-row" in node.attrib}
            for unmapped in sorted(actual_mark_ids - mapped_mark_ids):
                issues.append(f"SVG data mark is absent from mapping: {unmapped}")
            for edge in mapping.get("edges", []):
                matches = [node for node in nodes if node.attrib.get("id") == edge.get("id")]
                if len(matches) != 1:
                    issues.append(f"Mapped edge absent: {edge.get('id')}")
                    continue
                attrs = matches[0].attrib
                if attrs.get("data-source") != edge.get("source") or attrs.get("data-target") != edge.get("target"):
                    issues.append(f"Edge direction differs from mapping: {edge.get('id')}")
                if attrs.get("data-relation") != edge.get("type"):
                    issues.append(f"Edge relation differs from mapping: {edge.get('id')}")
                relation = edge.get("type")
                if relation == "inhibition":
                    symbol_id, symbol_name = f"{edge.get('id')}-inhibition-bar", "inhibition"
                elif relation == "contains":
                    symbol_id, symbol_name = f"{edge.get('id')}-open-arrow", "contains"
                elif relation == "parallel":
                    symbol_id = symbol_name = None
                else:
                    symbol_id, symbol_name = f"{edge.get('id')}-arrowhead", relation
                if symbol_id:
                    symbols = [node for node in nodes if node.attrib.get("id") == symbol_id]
                    if len(symbols) != 1 or symbols[0].attrib.get("data-symbol") != symbol_name:
                        issues.append(f"Explicit relationship symbol mismatch: {edge.get('id')}")
                    elif relation == "inhibition":
                        symbol = symbols[0].attrib
                        center_x = (float(symbol["x1"]) + float(symbol["x2"])) / 2
                        center_y = (float(symbol["y1"]) + float(symbol["y2"])) / 2
                        if not math.isclose(center_x, float(attrs["x2"]), abs_tol=1e-4) or not math.isclose(center_y, float(attrs["y2"]), abs_tol=1e-4):
                            issues.append(f"Inhibition symbol is not at target endpoint: {edge.get('id')}")
                    else:
                        points = symbols[0].attrib.get("points", "").split()
                        if not points:
                            issues.append(f"Relationship arrow has no points: {edge.get('id')}")
                        else:
                            tip_x, tip_y = map(float, points[0].split(","))
                            if not math.isclose(tip_x, float(attrs["x2"]), abs_tol=1e-4) or not math.isclose(tip_y, float(attrs["y2"]), abs_tol=1e-4):
                                issues.append(f"Arrow tip is not at target endpoint: {edge.get('id')}")
                            if len(points) == 3:
                                base_points = [tuple(map(float, point.split(","))) for point in points[1:]]
                                base_x = sum(point[0] for point in base_points) / 2
                                base_y = sum(point[1] for point in base_points) / 2
                                line_x, line_y = float(attrs["x2"]) - float(attrs["x1"]), float(attrs["y2"]) - float(attrs["y1"])
                                line_length = math.hypot(line_x, line_y)
                                if line_length == 0:
                                    issues.append(f"Zero-length edge: {edge.get('id')}")
                                else:
                                    expected_base_x = float(attrs["x2"]) - 13 * line_x / line_length
                                    expected_base_y = float(attrs["y2"]) - 13 * line_y / line_length
                                    if not math.isclose(base_x, expected_base_x, abs_tol=1e-3) or not math.isclose(base_y, expected_base_y, abs_tol=1e-3):
                                        issues.append(f"Arrow base does not point from source to target: {edge.get('id')}")
            mapped_edge_ids = {edge.get("id") for edge in mapping.get("edges", [])}
            actual_edge_ids = {node.attrib.get("id") for node in nodes if "data-relation" in node.attrib}
            for unmapped in sorted(actual_edge_ids - mapped_edge_ids):
                issues.append(f"SVG relationship is absent from mapping: {unmapped}")
        if not mapping_required or changes_path:
            change_binding = changes_path or svg_path.with_suffix(".changes.json")
            change_checks["required"] = True
            change_checks["provided"] = change_binding.is_file()
            try:
                require(change_binding.is_file(),
                        "SVG editing requires --changes or a sibling .changes.json; detached output is not source-preserving evidence")
                change_record = load_json(change_binding)
                require(change_record.get("schema_version") == "source-preserving-edit/v1",
                        "Change record has an unsupported schema")
                require(isinstance(change_record.get("changes"), list) and bool(change_record["changes"]),
                        "Change record contains no changes")
                require(change_record.get("non_target_semantic_unchanged") is True,
                        "Change record does not establish non-target semantic preservation")
                require(Path(change_record.get("output", {}).get("path", "")).resolve() == svg_path.resolve(),
                        "Change record output path does not match verified SVG")
                require(change_record.get("output", {}).get("sha256") == sha256(svg_path),
                        "Change record output SHA-256 does not match verified SVG")
                if case_id:
                    require(change_record.get("case_id") == case_id,
                            "Change record case_id does not match expected case_id")
                change_checks["validated"] = True
            except (CommandError, OSError, ValueError) as exc:
                issues.append(str(exc))
    except (ET.ParseError, CommandError, ValueError) as exc:
        issues.append(str(exc))
        mapping_checks = {"provided": bool(mapping_path), "required": mapping_required, "marks_checked": 0}
    exports = {}
    export_binding = None
    if png_path or pdf_path:
        export_binding = export_path or svg_path.with_suffix(".export.json")
        try:
            export_record = load_json(export_binding)
            require(export_record.get("svg", {}).get("sha256") == sha256(svg_path),
                    "Export report SVG SHA-256 does not match current SVG")
            require(Path(export_record.get("svg", {}).get("path", "")).resolve() == svg_path.resolve(),
                    "Export report SVG path does not match current SVG")
            by_format = {item.get("format"): item for item in export_record.get("exports", [])}
            for label, path in [("png", png_path), ("pdf", pdf_path)]:
                if path:
                    item = by_format.get(label)
                    require(item and item.get("ok") is True, f"Export report has no successful {label} record")
                    require(Path(item.get("path", "")).resolve() == path.resolve(),
                            f"Export report {label} path does not match supplied file")
                    require(item.get("sha256") == sha256(path),
                            f"Export report {label} SHA-256 does not match supplied file")
        except (CommandError, OSError, ValueError) as exc:
            issues.append(str(exc))
    for label, path in [("png", png_path), ("pdf", pdf_path)]:
        if not path:
            continue
        try:
            require(path.is_file() and path.stat().st_size > 0, f"Missing or empty {label.upper()}: {path}")
            exports[label] = ({"dimensions": png_dimensions(path), "ok": True} if label == "png" else pdf_info(path))
            if label == "pdf" and exports[label].get("openable") is not True:
                issues.append("PDF openability and page count were not confirmed")
            exports[label].update(path=str(path.absolute()), bytes=path.stat().st_size, sha256=sha256(path))
        except (CommandError, OSError, ValueError) as exc:
            issues.append(str(exc))
            exports[label] = {"ok": False, "error": str(exc)}
    effective_case_id = case_id or mapping_case_id
    report = {"schema_version": "source-bound-verification/v1", "created_at": now(),
              "case_id": effective_case_id, "svg": str(svg_path.resolve()), "svg_sha256": sha256(svg_path),
              "mapping": str(mapping_path.absolute()) if mapping_path else None,
              "mapping_sha256": sha256(mapping_path) if mapping_path and mapping_path.is_file() else None,
              "change_record": str(change_binding.absolute()) if change_binding else None,
              "change_record_sha256": sha256(change_binding) if change_binding and change_binding.is_file() else None,
              "change_checks": change_checks,
              "export_report": str(export_binding.absolute()) if export_binding else None,
              "export_report_sha256": sha256(export_binding) if export_binding and export_binding.is_file() else None,
              "automated_ok": not issues, "issues": issues, "warnings": warnings,
              "mapping_checks": mapping_checks, "exports": exports,
              "visual_review": {"status": "not_performed", "notes": "Inspect the actual rendered PNG/PDF for clipping, overlap, font substitution and scientific labels."},
              "complete": False,
              "scientific_correctness": "Not established by automated checks; source-based scientific review remains required."}
    dump_json(report_path, report)
    if issues:
        raise CommandError(f"Verification failed; see {report_path}", 4)
    return report


def contract_fields(contract) -> list[str]:
    if isinstance(contract, list):
        return [item if isinstance(item, str) else item.get("name") for item in contract]
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"])
    if isinstance(contract.get("fields"), dict):
        return list(contract["fields"])
    if isinstance(contract.get("fields"), list):
        return contract_fields(contract["fields"])
    if isinstance(contract.get("required"), list):
        return list(contract["required"])
    return []


def neutral_value(schema) -> object:
    if not isinstance(schema, dict):
        return None
    kind = schema.get("type")
    if kind == "array":
        return []
    if kind == "object":
        return {}
    if kind == "string":
        return ""
    return None


def init_result(case_path: Path, output_path: Path, overwrite: bool) -> dict:
    case = load_json(case_path)
    require(isinstance(case, dict) and isinstance(case.get("case_id"), str) and case["case_id"],
            "case.json must contain a nonempty case_id; do not guess it")
    if output_path.exists() and not overwrite:
        raise CommandError(f"Refusing to overwrite result without --overwrite: {output_path}")
    contract = case.get("output_contract")
    fields = contract_fields(contract)
    require(fields, "No supported output_contract fields found; create an honest partial result manually from the actual contract")
    require(all(isinstance(field, str) and field for field in fields), "Invalid field in output_contract")
    result = {}
    properties = contract.get("properties", {}) if isinstance(contract, dict) else {}
    if not properties and isinstance(contract, dict) and isinstance(contract.get("fields"), dict):
        properties = contract["fields"]
    allow_additional = not (isinstance(contract, dict) and contract.get("additionalProperties") is False)
    for field in fields:
        result[field] = neutral_value(properties.get(field))
    if not allow_additional and ("case_id" not in fields or "status" not in fields):
        raise CommandError("Closed output_contract must include case_id and status required by the runtime")
    result["case_id"] = case["case_id"]
    result["status"] = "partial"
    if allow_additional:
        for field, value in [("sources", []), ("uncertainty", ["Processing incomplete; outputs are not yet complete."]),
                             ("change_records", []), ("artifacts", {})]:
            if field not in result:
                result[field] = value
    for field in ["uncertainty", "uncertainties", "limitations"]:
        if field in result and not result[field]:
            field_schema = properties.get(field, {})
            field_type = field_schema.get("type") if isinstance(field_schema, dict) else None
            if field_type == "string" or isinstance(field_type, list) and "string" in field_type and "array" not in field_type:
                result[field] = "Processing incomplete; outputs are not yet complete."
            elif field_type in {None, "array"} or isinstance(field_type, list) and "array" in field_type:
                result[field] = ["Processing incomplete; outputs are not yet complete."]
    dump_json(output_path, result)
    return result


def iter_output_paths(value, key: str = ""):
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield from iter_output_paths(child, child_key)
    elif isinstance(value, list):
        for child in value:
            yield from iter_output_paths(child, key)
    elif isinstance(value, str) and value:
        normalized = key.lower().replace("-", "_")
        if normalized in {"path", "file", "filename", "svg", "png", "pdf", "preview", "editable_source", "export", "mapping", "verification", "changes", "change_record"}:
            yield key, value


def schema_validation_issues(value, schema, path: str = "$") -> list[str]:
    """Validate the JSON Schema subset used by output contracts without third-party packages."""
    if not isinstance(schema, dict):
        return []
    issues = []
    kind = schema.get("type")
    type_checks = {
        "object": lambda item: isinstance(item, dict), "array": lambda item: isinstance(item, list),
        "string": lambda item: isinstance(item, str), "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(item),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool), "null": lambda item: item is None
    }
    kinds = kind if isinstance(kind, list) else [kind] if kind else []
    if kinds and not any(type_checks.get(item, lambda unused: False)(value) for item in kinds):
        issues.append(f"{path}: expected type {kind}")
        return issues
    if "enum" in schema and value not in schema["enum"]:
        issues.append(f"{path}: value is not in enum {schema['enum']}")
    if isinstance(value, dict):
        for required in schema.get("required", []):
            if required not in value:
                issues.append(f"{path}: missing required field {required}")
        properties = schema.get("properties", {})
        for key, child in value.items():
            if key in properties:
                issues.extend(schema_validation_issues(child, properties[key], f"{path}.{key}"))
            elif schema.get("additionalProperties") is False:
                issues.append(f"{path}: additional property is forbidden: {key}")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, child in enumerate(value):
            issues.extend(schema_validation_issues(child, schema["items"], f"{path}[{index}]"))
    return issues


def meaningful_content(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return any(meaningful_content(item) for item in value)
    if isinstance(value, dict):
        return any(meaningful_content(item) for item in value.values())
    return value is not None and value is not False


def validate_result(case_path: Path, result_path: Path, output_root: Path,
                    verification_path: Path | None) -> dict:
    case, result = load_json(case_path), load_json(result_path)
    require(isinstance(case, dict) and isinstance(result, dict), "case and result must be JSON objects")
    case_id = case.get("case_id")
    require(isinstance(case_id, str) and case_id, "case.json has no usable case_id")
    issues = []
    if result.get("case_id") != case_id:
        issues.append(f"case_id mismatch: expected {case_id!r}")
    contract = case.get("output_contract")
    fields = contract_fields(contract)
    if not fields:
        issues.append("Could not extract output_contract fields; manual contract validation is required")
    for field in fields:
        if field not in result:
            issues.append(f"Missing output_contract field: {field}")
    if isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        issues.extend(schema_validation_issues(result, contract))
    status = result.get("status")
    if status not in {"complete", "partial", "failed"}:
        issues.append("status must be complete, partial or failed")
    limitations = [result.get(key) for key in ["uncertainty", "uncertainties", "limitations", "errors", "error", "reason"]]
    if status in {"partial", "failed"} and not any(meaningful_content(item) for item in limitations):
        issues.append(f"{status} result requires a nonempty uncertainty/limitation/error explanation")
    missing_paths, outside_paths, declared = [], [], []
    root = output_root.resolve()
    candidates = []
    for container in ["artifacts", "outputs", "deliverables", "files"]:
        if isinstance(result.get(container), (dict, list)):
            candidates.extend(iter_output_paths(result[container]))
    for key in ["svg", "png", "pdf", "preview", "editable_source", "export", "mapping", "verification", "changes", "change_record"]:
        if key in result:
            candidates.extend(iter_output_paths({key: result[key]}))
    for key, raw in candidates:
        path = Path(raw)
        if not path.is_absolute():
            path = root / path
        resolved = path.resolve()
        declared.append({"field": key, "raw": raw, "resolved": resolved})
        if not resolved.is_relative_to(root):
            outside_paths.append({"field": key, "path": raw})
        if not resolved.is_file():
            missing_paths.append({"field": key, "path": raw})
    if missing_paths:
        issues.append(f"Declared output paths are missing: {missing_paths}")
    if outside_paths:
        issues.append(f"Declared artifacts must remain under output_root: {outside_paths}")
    if status == "complete":
        if not (result.get("sources") or result.get("evidence") or result.get("source")):
            issues.append("A complete result requires nonempty sources/evidence")
        if not verification_path:
            issues.append("A complete result requires --verification with automated and visual checks")
        else:
            verification = load_json(verification_path)
            if not verification.get("automated_ok") or verification.get("visual_review", {}).get("status") != "pass":
                issues.append("Complete result requires automated_ok=true and visual_review.status=pass")
            if verification.get("case_id") != case_id:
                issues.append("Verification case_id does not match result case_id")
            mapping_evidence = verification.get("mapping_checks", {})
            # v1.0 records predate `required`; provided=true still proves a source-bound mapping was used.
            mapping_required = mapping_evidence.get("required", mapping_evidence.get("provided", False))
            if mapping_required:
                if not mapping_evidence.get("provided"):
                    issues.append("Complete source-bound figure requires verified mapping evidence")
                else:
                    mapping_declared = [item for item in declared if item["field"] == "mapping" or item["raw"].endswith(".mapping.json")]
                    verified_mapping = Path(verification.get("mapping", "")).absolute()
                    if not mapping_declared:
                        issues.append("Complete source-bound figure does not declare its mapping artifact")
                    elif not any(item["resolved"] == verified_mapping.resolve() for item in mapping_declared):
                        issues.append("Result mapping differs from verification mapping")
                    elif not verified_mapping.is_file() or verification.get("mapping_sha256") != sha256(verified_mapping):
                        issues.append("Mapping SHA-256 differs from verification record")
            change_evidence = verification.get("change_checks", {})
            change_required = change_evidence.get("required", not mapping_required)
            if change_required:
                if not change_evidence.get("validated"):
                    issues.append("Complete SVG editing requires a verified change record; reverify legacy records")
                changes_declared = [item for item in declared if item["field"] in {"changes", "change_record"} or item["raw"].endswith(".changes.json")]
                verified_changes = Path(verification.get("change_record", "")).absolute()
                if not changes_declared:
                    issues.append("Complete SVG editing does not declare its change record")
                elif not any(item["resolved"] == verified_changes.resolve() for item in changes_declared):
                    issues.append("Result change record differs from verification change record")
                elif not verified_changes.is_file() or verification.get("change_record_sha256") != sha256(verified_changes):
                    issues.append("Change record SHA-256 differs from verification record")
            verified_svg = Path(verification.get("svg", "")).resolve()
            matching = [item for item in declared if item["resolved"] == verified_svg]
            if not matching:
                issues.append("Verification SVG is not declared as this result's editable artifact")
            elif not verified_svg.is_file() or verification.get("svg_sha256") != sha256(verified_svg):
                issues.append("Verification SVG SHA-256 does not match the current artifact")
            verified_exports = verification.get("exports", {})
            for label, suffix in [("png", ".png"), ("pdf", ".pdf")]:
                format_declared = [item for item in declared if item["resolved"].suffix.lower() == suffix]
                if not format_declared:
                    issues.append(f"Complete result does not declare a {label.upper()} export")
                    continue
                if label not in verified_exports:
                    issues.append(f"Verification did not check the declared {label.upper()} export")
                    continue
                export_evidence = verified_exports[label]
                evidence_path = Path(export_evidence.get("path", "")).resolve()
                matching_export = [item for item in format_declared if item["resolved"] == evidence_path]
                if not matching_export:
                    issues.append(f"Result {label.upper()} is not the export checked by verification")
                elif not evidence_path.is_file() or export_evidence.get("sha256") != sha256(evidence_path):
                    issues.append(f"Result {label.upper()} SHA-256 differs from verification")
            report_declared = [item for item in declared if item["field"] == "export" or item["raw"].endswith(".export.json")]
            if not report_declared:
                issues.append("Complete result does not declare its export report")
            else:
                verified_report = Path(verification.get("export_report", "")).absolute()
                if not any(item["resolved"] == verified_report.resolve() for item in report_declared):
                    issues.append("Result export report differs from verification export report")
                elif not verified_report.is_file() or verification.get("export_report_sha256") != sha256(verified_report):
                    issues.append("Export report SHA-256 differs from verification record")
    report = {"schema_version": "result-contract-check/v1", "case_id": case_id, "status": status,
              "contract_fields": fields, "missing_paths": missing_paths, "outside_paths": outside_paths,
              "ok": not issues, "issues": issues}
    return report


def record_review(verification_path: Path, status: str, notes: str) -> dict:
    require(status in {"pass", "partial", "fail"}, "Review status must be pass, partial or fail")
    require(notes.strip(), "Visual review notes are required")
    report = load_json(verification_path)
    report["visual_review"] = {"status": status, "notes": notes, "recorded_at": now(), "reviewer": "agent-after-render-inspection"}
    report["complete"] = bool(report.get("automated_ok")) and status == "pass"
    dump_json(verification_path, report)
    return report


def inspect_case(case_path: Path, input_root: Path, output_path: Path) -> dict:
    case = load_json(case_path)
    require(isinstance(case, dict), "case.json must be an object")
    require(input_root.is_dir(), f"Input root not found: {input_root}")
    files = []
    for path in sorted(item for item in input_root.rglob("*") if item.is_file()):
        files.append({"path": str(path), "relative_path": str(path.relative_to(input_root)),
                      "bytes": path.stat().st_size, "sha256": sha256(path)})
    report = {"schema_version": "scientific-figure-input-inventory/v1", "case_id": case.get("case_id"),
              "output_contract": case.get("output_contract", MISSING), "files": files,
              "note": "Inventory only. Source meaning must be established by reading actual content, not filenames."}
    if report["output_contract"] is MISSING:
        report["output_contract"] = None
        report["warning"] = "output_contract was not present in case.json"
    dump_json(output_path, report)
    return report


def failure_status(args, exc: Exception) -> None:
    output = getattr(args, "output", None)
    if not output:
        return
    try:
        target = Path(output)
        if getattr(args, "command", None) in {"verify", "validate-result", "inspect", "init-result"}:
            target = target.parent
        target.mkdir(parents=True, exist_ok=True)
        dump_json(target / "script-status.json", {"status": "failed", "command": getattr(args, "command", None),
                  "error": str(exc), "recorded_at": now(), "note": "Existing editable or partial artifacts were not removed."})
    except OSError:
        pass


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [("chart", "Generate an editable source-bound chart"),
                            ("diagram", "Generate an editable relationship diagram"),
                            ("edit", "Apply source-preserving edits to an existing SVG")]:
        item = sub.add_parser(name, help=help_text)
        item.add_argument("--spec", type=Path, required=True)
        item.add_argument("--output", type=Path, required=True)
        item.add_argument("--work", type=Path, required=True)
        item.add_argument("--overwrite", action="store_true")
        item.add_argument("--strict-font", action="store_true")
    item = sub.add_parser("render", help="Actually render SVG to PNG/PDF")
    item.add_argument("--svg", type=Path, required=True)
    item.add_argument("--output", type=Path, required=True)
    item.add_argument("--stem", default="figure")
    item.add_argument("--format", dest="formats", action="append", choices=["png", "pdf"], required=True)
    item.add_argument("--png-width", type=int, default=1920)
    item.add_argument("--overwrite", action="store_true")
    item = sub.add_parser("verify", help="Verify SVG, mapping and actual exports")
    item.add_argument("--svg", type=Path, required=True)
    item.add_argument("--mapping", type=Path)
    item.add_argument("--changes", type=Path, help="Source-preserving edit record; required when no source mapping applies")
    item.add_argument("--png", type=Path)
    item.add_argument("--pdf", type=Path)
    item.add_argument("--export", type=Path, help="Export report binding PNG/PDF to this exact SVG")
    item.add_argument("--case-id", help="Expected case ID; derived from mapping when omitted")
    item.add_argument("--output", type=Path, required=True)
    item = sub.add_parser("review", help="Record a real post-render visual review")
    item.add_argument("--verification", type=Path, required=True)
    item.add_argument("--status", choices=["pass", "partial", "fail"], required=True)
    item.add_argument("--notes", required=True)
    item = sub.add_parser("init-result", help="Initialize an honest partial result from case output_contract")
    item.add_argument("--case", type=Path, required=True)
    item.add_argument("--output", type=Path, required=True)
    item.add_argument("--overwrite", action="store_true")
    item = sub.add_parser("validate-result", help="Validate result fields, case_id, paths and completion evidence")
    item.add_argument("--case", type=Path, required=True)
    item.add_argument("--result", type=Path, required=True)
    item.add_argument("--output-root", type=Path, required=True)
    item.add_argument("--verification", type=Path)
    item.add_argument("--output", type=Path, required=True)
    item = sub.add_parser("inspect", help="Inventory actual case files and source hashes")
    item.add_argument("--case", type=Path, required=True)
    item.add_argument("--input-root", type=Path, required=True)
    item.add_argument("--output", type=Path, required=True)
    return parser


def main(argv=None) -> int:
    parser = make_parser()
    args = parser.parse_args(argv)
    try:
        if args.command in {"chart", "diagram", "edit"}:
            spec_path = args.spec.resolve()
            spec = load_json(spec_path)
            require(isinstance(spec, dict), "Specification must be a JSON object")
            if args.command == "chart":
                chart_type = spec.get("chart", {}).get("type") if isinstance(spec.get("chart"), dict) else None
                if chart_type == "heatmap":
                    result = build_heatmap(spec_path, spec, args.output, args.work, args.overwrite, args.strict_font)
                else:
                    result = build_cartesian(spec_path, spec, args.output, args.work, args.overwrite, args.strict_font)
            elif args.command == "diagram":
                result = build_diagram(spec_path, spec, args.output, args.work, args.overwrite, args.strict_font)
            else:
                result = edit_svg(spec_path, spec, args.output, args.work, args.overwrite, args.strict_font)
            dump_json(args.output / "script-status.json", {"status": result["status"], "command": args.command,
                      "recorded_at": now(), "result": result})
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "render":
            result = render_svg(args.svg, args.output, safe_id(args.stem), args.formats, args.png_width, args.overwrite)
            print(json.dumps({"status": "complete", "export": str(args.output / f"{safe_id(args.stem)}.export.json")}, indent=2))
        elif args.command == "verify":
            result = verify_svg(args.svg, args.mapping, args.png, args.pdf, args.output, args.export, args.case_id, args.changes)
            print(json.dumps({"automated_ok": result["automated_ok"], "complete": result["complete"], "output": str(args.output)}, indent=2))
        elif args.command == "review":
            result = record_review(args.verification, args.status, args.notes)
            print(json.dumps({"complete": result["complete"], "visual_review": result["visual_review"]}, ensure_ascii=False, indent=2))
        elif args.command == "init-result":
            result = init_result(args.case, args.output, args.overwrite)
            print(json.dumps({"status": result["status"], "result": str(args.output)}, indent=2))
        elif args.command == "validate-result":
            result = validate_result(args.case, args.result, args.output_root, args.verification)
            dump_json(args.output, result)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if not result["ok"]:
                raise CommandError(f"Result validation failed; see {args.output}", 4)
        elif args.command == "inspect":
            result = inspect_case(args.case, args.input_root, args.output)
            print(json.dumps({"case_id": result["case_id"], "files": len(result["files"]), "output": str(args.output)}, indent=2))
        return 0
    except CommandError as exc:
        failure_status(args, exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.code
    except (OSError, KeyError, TypeError, ValueError) as exc:
        failure_status(args, exc)
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
