#!/usr/bin/env python3
"""Compose several editable SVGs into one multi-panel figure with panel labels.

Each panel is flattened into a <g transform="translate(...) scale(...)"> so its
content keeps its original coordinates but is scaled and placed on one canvas.
Panel-local IDs are prefixed to keep the document valid.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "http://www.w3.org/2000/svg"
TAG = f"{{{NS}}}"
LABELS = [chr(ord("A") + i) for i in range(26)]
ET.register_namespace("", NS)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def esc(value: object) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def viewbox(root: ET.Element) -> tuple[float, float]:
    value = root.get("viewBox")
    if value:
        parts = value.split()
        if len(parts) == 4:
            try:
                return float(parts[2]), float(parts[3])
            except ValueError:
                pass
    width, height = root.get("width"), root.get("height")
    try:
        return float(width), float(height)
    except (TypeError, ValueError):
        return 800.0, 600.0


def prefix_ids(element: ET.Element, prefix: str) -> None:
    eid = element.get("id")
    if eid:
        element.set("id", f"{prefix}-{eid}")
    for child in element:
        prefix_ids(child, prefix)


def add_text(parent: ET.Element, attributes: dict, text: str) -> None:
    element = ET.SubElement(parent, f"{TAG}text", attributes)
    element.text = text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, help="comma-separated SVG paths")
    parser.add_argument("--labels", help="comma-separated panel labels; defaults to A,B,C,...")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--title", help="overall figure title")
    parser.add_argument("--canvas", help="WIDTHxHEIGHT for the composed canvas")
    parser.add_argument("--columns", type=int, default=2, help="panels per row")
    parser.add_argument("--font", default="DejaVu Sans")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    report = {"status": "failed", "errors": []}
    try:
        for path in (args.out, args.report):
            if path.exists() and not args.force:
                raise FileExistsError(f"refusing to overwrite {path}; use --force")
        if args.out.resolve() == args.report.resolve():
            raise ValueError("output and report must differ")
        inputs = [Path(p) for p in args.inputs.split(",") if p.strip()]
        if not inputs:
            raise ValueError("--inputs requires at least one SVG path")
        for path in inputs:
            if path.resolve() == args.out.resolve():
                raise ValueError("refusing to overwrite an input SVG")
        labels = [p for p in (args.labels.split(",") if args.labels else []) if p.strip()]
        if len(labels) > len(inputs):
            raise ValueError("more labels than panels")
        while len(labels) < len(inputs):
            labels.append(LABELS[len(labels)] if len(labels) < len(LABELS) else f"P{len(labels) + 1}")
        if len(set(labels)) != len(labels):
            raise ValueError("panel labels must be unique")
        parsed = []
        for path in inputs:
            root = ET.parse(path).getroot()
            if root.tag.rsplit("}", 1)[-1] != "svg":
                raise ValueError(f"not an SVG root: {path}")
            parsed.append((path, root))
        if args.columns < 1:
            raise ValueError("--columns must be a positive integer")
        columns = min(args.columns, len(inputs))
        rows = math.ceil(len(inputs) / columns)
        if args.canvas:
            match = re.match(r"^(\d+)x(\d+)$", args.canvas)
            if not match:
                raise ValueError("--canvas must be WIDTHxHEIGHT")
            width, height = int(match.group(1)), int(match.group(2))
        else:
            width, height = columns * 620, rows * 480 + 60
        title_margin = 56 if args.title else 20
        cell_w = width / columns
        cell_h = (height - title_margin) / rows
        root = ET.Element(f"{TAG}svg", {"width": str(width), "height": str(height),
                                          "viewBox": f"0 0 {width} {height}", "role": "img",
                                          "aria-labelledby": "composed-title"})
        ET.SubElement(root, f"{TAG}rect", {"id": "composed-background", "x": "0", "y": "0",
                                           "width": str(width), "height": str(height), "fill": "white"})
        if args.title:
            add_text(root, {"id": "composed-title", "x": f"{width / 2:g}", "y": "34",
                            "text-anchor": "middle", "font-family": args.font, "font-size": "20",
                            "font-weight": "600", "fill": "#17232d"}, args.title)
        panels_g = ET.SubElement(root, f"{TAG}g", {"id": "panels"})
        for index, (path, source) in enumerate(parsed):
            col, row = index % columns, index // columns
            x, y = col * cell_w, title_margin + row * cell_h
            sw, sh = viewbox(source)
            scale = min((cell_w - 14) / sw, (cell_h - 14) / sh)
            tx = x + ((cell_w - 14) - sw * scale) / 2 + 7
            ty = y + ((cell_h - 14) - sh * scale) / 2 + 7
            prefix = str(index)
            panel = ET.SubElement(panels_g, f"{TAG}g", {
                "id": f"panel-{index}", "data-panel-label": labels[index],
                "data-source-file": str(path),
                "transform": f"translate({tx:g},{ty:g}) scale({scale:g})"})
            for child in list(source):
                clone = copy.deepcopy(child)
                prefix_ids(clone, prefix)
                panel.append(clone)
        for index, label in enumerate(labels):
            col, row = index % columns, index // columns
            add_text(panels_g, {"id": f"panel-label-{index}", "x": f"{col * cell_w + 7:g}",
                                "y": f"{title_margin + row * cell_h + 22:g}", "font-family": args.font,
                                "font-size": "20", "font-weight": "700", "fill": "#17232d"}, label)
        ids = [e.get("id") for e in root.iter() if e.get("id")]
        if len(ids) != len(set(ids)):
            raise ValueError("internal error: duplicate composed SVG IDs")
        text_count = len(root.findall(f".//{TAG}text"))
        if text_count < 1:
            raise ValueError("composed figure has no editable text")
        svg = ET.tostring(root, encoding="unicode")
        svg = '<?xml version="1.0" encoding="UTF-8"?>\n' + svg + "\n"
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(svg, encoding="utf-8")
        report.update(status="success", svg_sha256=sha256(args.out), svg_bytes=args.out.stat().st_size,
                      canvas={"width": width, "height": height}, columns=columns, rows=rows,
                      panels=[{"index": i, "label": labels[i], "input": str(inputs[i]),
                               "input_sha256": sha256(inputs[i]), "scale": min((cell_w - 14) / viewbox(parsed[i][1])[0],
                                                                               (cell_h - 14) / viewbox(parsed[i][1])[1])}
                              for i in range(len(inputs))],
                      editable_text_elements=text_count)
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
