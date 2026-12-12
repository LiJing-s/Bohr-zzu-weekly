#!/usr/bin/env python3
"""Generate an editable, source-data-driven chart SVG with legend/data consistency checks.

Reads real tabular data (CSV or a JSON array of records). The legend is built only
from the categories actually present in the data, never from labels or templates.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")
CHART_TYPES = {"bar", "dot", "line"}
MARKER_SHAPES = {"circle", "square", "diamond", "triangle-up"}
DEFAULT_PALETTE = ["#2878b5", "#d64545", "#2a9d8f", "#8a5aa5", "#e89b3c", "#5b6570"]
DEFAULT_MARKERS = ["circle", "square", "diamond", "triangle-up"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_presets(path: Path | None) -> dict:
    if path is None or not path.exists():
        return {"palette": DEFAULT_PALETTE, "markers": DEFAULT_MARKERS}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("presets file root must be an object")
    palette = payload.get("palette", DEFAULT_PALETTE)
    markers = payload.get("markers", DEFAULT_MARKERS)
    if not isinstance(palette, list) or not palette or not all(re.match(r"^#[0-9A-Fa-f]{6}$", c) for c in palette):
        raise ValueError("presets.palette must be a non-empty list of #RRGGBB colors")
    if not isinstance(markers, list) or not markers or any(m not in MARKER_SHAPES for m in markers):
        raise ValueError("presets.markers must be a non-empty list of supported shapes")
    return {"palette": list(palette), "markers": list(markers)}


def load_data(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise ValueError("CSV has no header row")
            return [dict(row) for row in reader]
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise ValueError("JSON data must be an array of objects")
    return [dict(row) for row in payload]


def numeric(value: object) -> float:
    if isinstance(value, bool) or value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"not a number: {value!r}")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"not a number: {value!r}") from None
    if not math.isfinite(result):
        raise ValueError(f"not a finite number: {value!r}")
    return result


def esc(value: object) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def marker_points(shape: str, cx: float, cy: float, size: float) -> str:
    if shape == "circle":
        return f'<circle cx="{cx:g}" cy="{cy:g}" r="{size:g}"/>'
    if shape == "square":
        return f'<rect x="{cx - size:g}" y="{cy - size:g}" width="{2 * size:g}" height="{2 * size:g}"/>'
    if shape == "diamond":
        return f'<polygon points="{cx:g},{cy - size:g} {cx + size:g},{cy:g} {cx:g},{cy + size:g} {cx - size:g},{cy:g}"/>'
    return f'<polygon points="{cx:g},{cy - size:g} {cx + size:g},{cy + size:g} {cx - size:g},{cy + size:g}"/>'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path, help="CSV or JSON array of records")
    parser.add_argument("--config", required=True, type=Path, help="chart mapping and style config")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--presets", type=Path, help="palette/marker presets (defaults to built-in)")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--force", action="store_true", help="replace generated output and report only")
    args = parser.parse_args()
    report = {"status": "failed", "errors": [], "warnings": []}
    try:
        for path in (args.out, args.report):
            if path.resolve() in {args.data.resolve(), args.config.resolve()}:
                raise ValueError("refusing to overwrite the source data or config")
            if path.exists() and not args.force:
                raise FileExistsError(f"refusing to overwrite {path}; use --force")
        if args.out.resolve() == args.report.resolve():
            raise ValueError("output and report must differ")
        config = json.loads(args.config.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("config root must be an object")
        case_id = config.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("config.case_id is required")
        chart_type = config.get("chart_type", "bar")
        if chart_type not in CHART_TYPES:
            raise ValueError(f"chart_type must be one of {sorted(CHART_TYPES)}")
        x_field, y_field = config.get("x_field"), config.get("y_field")
        if not isinstance(x_field, str) or not x_field or not isinstance(y_field, str) or not y_field:
            raise ValueError("x_field and y_field are required strings")
        category_field = config.get("category_field")
        if category_field is not None and (not isinstance(category_field, str) or not category_field):
            raise ValueError("category_field must be a non-empty string or omitted")
        source = config.get("source")
        if not isinstance(source, dict) or not all(isinstance(source.get(k), str) and source[k].strip() for k in ("file", "locator")):
            raise ValueError("config.source requires file and locator")
        presets = load_presets(args.presets)
        rows = load_data(args.data)
        if not rows:
            raise ValueError("data contains no rows")
        for index, row in enumerate(rows):
            if x_field not in row or y_field not in row:
                raise ValueError(f"row {index} is missing {x_field!r} or {y_field!r}")
            row["_y"] = numeric(row[y_field])
        x_values = [row[x_field] for row in rows]
        x_categories = sorted({str(v) for v in x_values}, key=lambda v: str(v))
        series_values = [str(row[category_field]) if category_field else "__all__" for row in rows]
        series = sorted(set(series_values))
        color_map = config.get("color_map")
        marker_map = config.get("marker_map")
        if color_map is not None and not isinstance(color_map, dict):
            raise ValueError("color_map must be an object")
        if marker_map is not None and not isinstance(marker_map, dict):
            raise ValueError("marker_map must be an object")
        colors, markers = {}, {}
        for index, name in enumerate(series):
            if color_map is None:
                color = presets["palette"][index % len(presets["palette"])]
            else:
                if name not in color_map:
                    raise ValueError(f"color_map is missing a color for data category {name!r}; it must cover every category present in the data")
                color = color_map[name]
                if not re.match(r"^#[0-9A-Fa-f]{6}$", str(color)):
                    raise ValueError(f"color_map[{name!r}] must be #RRGGBB")
                color = str(color)
            marker = None if marker_map is None else marker_map.get(name)
            if marker is None:
                marker = presets["markers"][index % len(presets["markers"])]
            elif marker not in MARKER_SHAPES:
                raise ValueError(f"marker_map[{name!r}] is not supported")
            colors[name], markers[name] = color, marker
        if color_map is not None:
            for key in color_map:
                if key not in series:
                    report["warnings"].append(f"color_map key not present in data: {key}")
        if marker_map is not None:
            for key in marker_map:
                if key not in series:
                    report["warnings"].append(f"marker_map key not present in data: {key}")
        canvas = config.get("canvas", {})
        width, height = canvas.get("width", 1200), canvas.get("height", 700)
        if not isinstance(width, int) or not 320 <= width <= 5000 or not isinstance(height, int) or not 240 <= height <= 5000:
            raise ValueError("canvas width/height must be integers in range")
        font = str(config.get("font_family", "DejaVu Sans"))
        title = str(config.get("title", "Source-data chart"))
        x_label = str(config.get("x_label", x_field))
        y_label = str(config.get("y_label", y_field))
        y_unit = config.get("y_unit")
        if y_unit is not None:
            y_label = f"{y_label} ({y_unit})"
        error_field = config.get("error_field")
        ci_low_field, ci_high_field = config.get("ci_low_field"), config.get("ci_high_field")
        if error_field is not None and (not isinstance(error_field, str) or not error_field):
            raise ValueError("error_field must be a non-empty string")
        if (ci_low_field is None) != (ci_high_field is None):
            raise ValueError("ci_low_field and ci_high_field must be provided together")
        for index, row in enumerate(rows):
            elow = ehigh = 0.0
            if error_field is not None:
                if error_field not in row:
                    raise ValueError(f"row {index} is missing error field {error_field!r}")
                magnitude = numeric(row[error_field])
                if magnitude < 0:
                    raise ValueError(f"row {index} error must be non-negative")
                elow = ehigh = magnitude
            if ci_low_field is not None:
                low, high = numeric(row[ci_low_field]), numeric(row[ci_high_field])
                if low > high:
                    raise ValueError(f"row {index} ci_low must not exceed ci_high")
                if row["_y"] < low or row["_y"] > high:
                    raise ValueError(f"row {index} CI bounds must contain the value")
                elow, ehigh = row["_y"] - low, high - row["_y"]
            row["_elow"], row["_ehigh"] = elow, ehigh
        has_error = any(r["_elow"] or r["_ehigh"] for r in rows)
        significance = config.get("significance", [])
        if not isinstance(significance, list):
            raise ValueError("significance must be an array")
        signif_levels = {"ns", "*", "**", "***"}
        prepared_significance = []
        for index, item in enumerate(significance):
            if not isinstance(item, dict):
                raise ValueError(f"significance[{index}] must be an object")
            pair = item.get("pair")
            if not isinstance(pair, list) or len(pair) != 2 or any(p not in x_categories for p in pair):
                raise ValueError(f"significance[{index}].pair must be two existing x categories")
            if item.get("level") not in signif_levels:
                raise ValueError(f"significance[{index}].level must be one of {sorted(signif_levels)}")
            src = item.get("source")
            if not isinstance(src, dict) or not all(isinstance(src.get(k), str) and src[k].strip() for k in ("file", "locator")):
                raise ValueError(f"significance[{index}].source requires file and locator")
            prepared_significance.append(dict(item, pair=list(pair)))
        y_values = [row["_y"] for row in rows]
        baseline = config.get("baseline")
        baseline = numeric(baseline) if baseline is not None else (0.0 if chart_type == "bar" else None)
        lows = [row["_y"] - row["_elow"] for row in rows]
        highs = [row["_y"] + row["_ehigh"] for row in rows]
        y_min = min(lows) if baseline is None else min(baseline, min(lows))
        y_max = max(highs) if baseline is None else max(baseline, max(highs))
        if y_min == y_max:
            y_max = y_min + 1.0
        pad = (y_max - y_min) * 0.06
        y_min, y_max = y_min - pad, y_max + pad
        margin_l, margin_r, margin_t, margin_b = 110, 40, 90 + 30 * len(prepared_significance), 110
        plot_w, plot_h = width - margin_l - margin_r, height - margin_t - margin_b
        if plot_w < 120 or plot_h < 120:
            raise ValueError("canvas is too small for the plot and significance annotations")
        y_scale = plot_h / (y_max - y_min)
        x_step = plot_w / max(1, len(x_categories))
        group_offsets = {name: (i - (len(series) - 1) / 2) for i, name in enumerate(series)}
        bar_width = max(6.0, min(60.0, (x_step * 0.7) / max(1, len(series))))
        chunks = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="chart-title">',
                  f'<title id="chart-title">{esc(title)}</title>',
                  f'<rect id="canvas-background" x="0" y="0" width="{width}" height="{height}" fill="white"/>',
                  f'<text id="figure-title" x="{width / 2:g}" y="34" text-anchor="middle" font-family="{esc(font)}" font-size="20" font-weight="600" fill="#17232d">{esc(title)}</text>',
                  '<g id="plot-area" data-source-file="' + esc(source["file"]) + '" data-source-locator="' + esc(source["locator"]) + '">']
        def plot_x(xv: str) -> float:
            return margin_l + x_step / 2 + x_categories.index(xv) * x_step
        def plot_y(value: float) -> float:
            return margin_t + plot_h - (value - y_min) * y_scale
        chunks.append(f'<rect id="axis-frame" x="{margin_l:g}" y="{margin_t:g}" width="{plot_w:g}" height="{plot_h:g}" fill="#ffffff" stroke="#5b6570" stroke-width="1.2"/>')
        tick_count = 5
        for index in range(tick_count + 1):
            frac = index / tick_count
            value = y_min + frac * (y_max - y_min)
            py = plot_y(value)
            chunks.append(f'<line id="gridline-y-{index}" x1="{margin_l:g}" y1="{py:g}" x2="{width - margin_r:g}" y2="{py:g}" stroke="#dde4ea" stroke-width="1"/>')
            label = f"{value:.6g}"
            chunks.append(f'<text id="tick-y-{index}" x="{margin_l - 8:g}" y="{py + 4:g}" text-anchor="end" font-family="{esc(font)}" font-size="12" fill="#263640">{esc(label)}</text>')
        chunks.append(f'<text id="axis-y-label" x="{margin_l - 68:g}" y="{margin_t + plot_h / 2:g}" text-anchor="middle" font-family="{esc(font)}" font-size="14" fill="#17232d" transform="rotate(-90 {margin_l - 68:g} {margin_t + plot_h / 2:g})">{esc(y_label)}</text>')
        chunks.append(f'<text id="axis-x-label" x="{margin_l + plot_w / 2:g}" y="{height - margin_b + 74:g}" text-anchor="middle" font-family="{esc(font)}" font-size="14" fill="#17232d">{esc(x_label)}</text>')
        for index, xv in enumerate(x_categories):
            px = plot_x(xv)
            chunks.append(f'<line id="tick-x-{index}" x1="{px:g}" y1="{margin_t + plot_h:g}" x2="{px:g}" y2="{margin_t + plot_h + 6:g}" stroke="#5b6570" stroke-width="1.2"/>')
            chunks.append(f'<text id="tick-label-x-{index}" x="{px:g}" y="{margin_t + plot_h + 22:g}" text-anchor="middle" font-family="{esc(font)}" font-size="12" fill="#263640">{esc(xv)}</text>')
        chunks.append('<g id="data">')
        series_points = {name: [] for name in series}
        for row_index, row in enumerate(rows):
            xv, value, name = str(row[x_field]), row["_y"], str(row[category_field]) if category_field else "__all__"
            px, py = plot_x(xv), plot_y(value)
            series_points[name].append((x_categories.index(xv), px, py))
            color = colors[name]
            marker_x = px
            group = f'<g id="data-point-{row_index}" data-series="{esc(name)}" data-x="{esc(xv)}" data-value="{value:g}" data-source-file="{esc(source["file"])}" data-source-locator="{esc(source["locator"])}">'
            if chart_type == "bar":
                bx = px + group_offsets[name] * (bar_width + 4)
                marker_x = bx + bar_width / 2
                base_y = plot_y(baseline if baseline is not None else y_min)
                by = min(py, base_y)
                bh = abs(base_y - py)
                group += f'<rect id="bar-{row_index}" x="{bx:g}" y="{by:g}" width="{bar_width:g}" height="{bh:g}" fill="{color}" fill-opacity="0.85" stroke="{color}" stroke-width="1"/>'
            elif chart_type == "dot":
                group += f'<g fill="{color}" stroke="{color}">' + marker_points(markers[name], px, py, 5) + '</g>'
            else:
                group += f'<g fill="{color}" stroke="{color}">' + marker_points(markers[name], px, py, 4) + '</g>'
            if row["_elow"] or row["_ehigh"]:
                top_y = plot_y(value + row["_ehigh"])
                bot_y = plot_y(value - row["_elow"])
                cap = 6
                group += f'<line id="error-{row_index}" x1="{marker_x:g}" y1="{top_y:g}" x2="{marker_x:g}" y2="{bot_y:g}" stroke="{color}" stroke-width="1.2"/>'
                group += f'<line id="error-cap-top-{row_index}" x1="{marker_x - cap:g}" y1="{top_y:g}" x2="{marker_x + cap:g}" y2="{top_y:g}" stroke="{color}" stroke-width="1.2"/>'
                group += f'<line id="error-cap-bottom-{row_index}" x1="{marker_x - cap:g}" y1="{bot_y:g}" x2="{marker_x + cap:g}" y2="{bot_y:g}" stroke="{color}" stroke-width="1.2"/>'
            chunks.append(group + '</g>')
        if chart_type == "line":
            for name in series:
                pts = series_points[name]
                if len(pts) >= 2:
                    d = " ".join(f"{x:g},{y:g}" for _, x, y in pts)
                    chunks.append(f'<polyline id="line-{esc(name)}" points="{d}" fill="none" stroke="{colors[name]}" stroke-width="2"/>')
        chunks.append('</g></g>')
        if prepared_significance:
            if len(prepared_significance) > 3:
                report["warnings"].append("more than 3 significance annotations may crowd the title area")
            chunks.append('<g id="significance">')
            for index, item in enumerate(prepared_significance):
                x1, x2 = plot_x(str(item["pair"][0])), plot_x(str(item["pair"][1]))
                y = margin_t - 18 - 20 * index
                level = item["level"]
                chunks.append(f'<g id="significance-{index}" data-pair="{esc(item["pair"][0])}|{esc(item["pair"][1])}" data-level="{esc(level)}" data-source-file="{esc(item["source"]["file"])}" data-source-locator="{esc(item["source"]["locator"])}">')
                chunks.append(f'<line id="significance-line-{index}" x1="{x1:g}" y1="{y:g}" x2="{x2:g}" y2="{y:g}" stroke="#263640" stroke-width="1.2"/>')
                chunks.append(f'<line id="significance-tick-{index}-l" x1="{x1:g}" y1="{y:g}" x2="{x1:g}" y2="{y + 6:g}" stroke="#263640" stroke-width="1.2"/>')
                chunks.append(f'<line id="significance-tick-{index}-r" x1="{x2:g}" y1="{y:g}" x2="{x2:g}" y2="{y + 6:g}" stroke="#263640" stroke-width="1.2"/>')
                chunks.append(f'<text id="significance-label-{index}" x="{(x1 + x2) / 2:g}" y="{y - 5:g}" text-anchor="middle" font-family="{esc(font)}" font-size="14" fill="#17232d">{esc(level)}</text>')
                chunks.append('</g>')
            chunks.append('</g>')
        entries = [(name, colors[name], markers[name]) for name in series]
        legend_rows = max(1, math.ceil(len(entries) / 6))
        ly0 = height - 28 * legend_rows - 6
        chunks.append('<g id="legend">')
        for index, (name, color, marker) in enumerate(entries):
            col, row = index % 6, index // 6
            x, y = 24 + col * ((width - 48) / 6), ly0 + row * 28
            chunks.append(f'<g id="legend-{esc(name)}" data-legend-series="{esc(name)}">')
            if chart_type == "line":
                chunks.append(f'<path d="M {x:g} {y:g} L {x + 28:g} {y:g}" stroke="{color}" stroke-width="2" fill="none"/>')
            chunks.append(f'<g fill="{color}" stroke="{color}">' + marker_points(marker, x + 14, y, 5) + '</g>')
            chunks.append(f'<text x="{x + 32:g}" y="{y + 4:g}" font-family="{esc(font)}" font-size="12" fill="#263640">{esc(name)}</text></g>')
        chunks.append('</g></svg>')
        svg = '<?xml version="1.0" encoding="UTF-8"?>\n' + "\n".join(chunks) + "\n"
        root = ET.fromstring(svg)
        ids = [e.get("id") for e in root.iter() if e.get("id")]
        if len(ids) != len(set(ids)):
            raise ValueError("internal error: duplicate SVG IDs")
        if not root.findall(".//{http://www.w3.org/2000/svg}text"):
            raise ValueError("generated chart has no editable text")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(svg, encoding="utf-8")
        report.update(status="success", case_id=case_id, chart_type=chart_type,
                      data_sha256=sha256(args.data), config_sha256=sha256(args.config),
                      svg_sha256=sha256(args.out), svg_bytes=args.out.stat().st_size,
                      rows=len(rows), x_categories=x_categories, series=series,
                      legend_matches_data=True,
                      color_map=colors, marker_map=markers, rendered_points=len(rows),
                      error_bars=sum(1 for r in rows if r["_elow"] or r["_ehigh"]),
                      significance=len(prepared_significance), baseline=baseline,
                      editable_text_elements=len(root.findall(".//{http://www.w3.org/2000/svg}text")))
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}")
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
