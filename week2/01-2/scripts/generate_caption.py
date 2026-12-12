#!/usr/bin/env python3
"""Generate a draft scientific figure caption from a figure manifest.

The caption states only what is derivable from the manifest and its sources
(entity/relation counts, relation types, series, units, error bars, significance
levels, panel labels). It never invents interpretation, and it is explicitly
marked as a draft requiring author review.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path


def esc_md(value: object) -> str:
    text = str(value)
    for char in "\\`*_{}[]<>#":
        text = text.replace(char, "\\" + char)
    return text


def load_json(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"not a JSON object: {path}")
    return payload


def load_rows(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"data must be a JSON array or CSV: {path}")
    return [dict(row) for row in payload]


def summarize_relation(spec: dict) -> str:
    nodes = spec.get("nodes", [])
    relations = spec.get("relations", [])
    groups = spec.get("groups", [])
    counts = Counter(r.get("type") for r in relations if r.get("type"))
    type_text = ", ".join(f"{name} ({count})" for name, count in sorted(counts.items())) or "none declared"
    summary = (f"shows {len(nodes)} entities and {len(relations)} relations "
               f"(relation types: {type_text})")
    if groups:
        labels = ", ".join(str(g.get("label")) for g in groups if g.get("label"))
        summary += f", grouped into {len(groups)} compartments ({labels})"
    return summary + "."


def summarize_chart(config: dict, rows: list[dict]) -> str:
    chart_type = config.get("chart_type", "bar")
    x_field, y_field = config.get("x_field"), config.get("y_field")
    unit = config.get("y_unit")
    category_field = config.get("category_field")
    series = sorted({str(r[category_field]) if category_field else "__all__" for r in rows})
    unit_text = f" in {unit}" if unit else ""
    summary = (f"shows {y_field}{unit_text} ({chart_type} plot) by {x_field} for {len(rows)} observations "
               f"across series {', '.join(series)}")
    if config.get("error_field") or config.get("ci_low_field"):
        summary += ", with error bars"
    levels = [s.get("level") for s in config.get("significance", []) if isinstance(s, dict)]
    if levels:
        summary += f" and significance annotations ({', '.join(str(l) for l in levels)})"
    return summary + "."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    report = {"status": "failed", "errors": []}
    try:
        for path in (args.out, args.report):
            if path.exists() and not args.force:
                raise FileExistsError(f"refusing to overwrite {path}; use --force")
        if args.out.resolve() == args.report.resolve():
            raise ValueError("output and report must differ")
        manifest = load_json(args.manifest)
        base = args.manifest.resolve().parent
        title = manifest.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("manifest.title is required")
        panels = manifest.get("panels")
        if not isinstance(panels, list) or not panels:
            raise ValueError("manifest.panels must be a non-empty array")
        labels = []
        lines = [f"**{title}**（草稿，需作者核对）", ""]
        for index, panel in enumerate(panels):
            if not isinstance(panel, dict):
                raise ValueError(f"panels[{index}] must be an object")
            label = panel.get("label")
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"panels[{index}].label is required")
            if label in labels:
                raise ValueError(f"duplicate panel label: {label}")
            labels.append(label)
            spec_path = panel.get("spec")
            config_path = panel.get("config")
            if spec_path is not None and config_path is not None:
                raise ValueError(f"panel {label} must have spec or config+data, not both")
            if spec_path is not None:
                spec_file = Path(spec_path)
                if not spec_file.is_absolute():
                    spec_file = base / spec_file
                summary = summarize_relation(load_json(spec_file))
                source_ref = str(spec_path)
            elif config_path is not None:
                data_path = panel.get("data")
                if data_path is None:
                    raise ValueError(f"panel {label} with config requires data")
                config_file = Path(config_path)
                if not config_file.is_absolute():
                    config_file = base / config_file
                data_file = Path(data_path)
                if not data_file.is_absolute():
                    data_file = base / data_file
                rows = load_rows(data_file)
                summary = summarize_chart(load_json(config_file), rows)
                source_ref = f"{config_path}, {data_path}"
            else:
                raise ValueError(f"panel {label} requires spec or config")
            lines.append(f"**({label})** {summary} 来源：`{esc_md(source_ref)}`。")
        abbreviations = manifest.get("abbreviations", [])
        if not isinstance(abbreviations, list) or any(not isinstance(a, str) for a in abbreviations):
            raise ValueError("manifest.abbreviations must be an array of strings")
        if abbreviations:
            lines.append("")
            lines.append("缩写：")
            for entry in abbreviations:
                lines.append(f"- {esc_md(entry)}")
        caption_source = manifest.get("caption_source")
        if caption_source is not None:
            if not isinstance(caption_source, dict) or not all(isinstance(caption_source.get(k), str) for k in ("file", "locator")):
                raise ValueError("manifest.caption_source requires file and locator")
            lines.append("")
            lines.append(f"整图依据：`{esc_md(caption_source['file'])}`（定位：{esc_md(caption_source['locator'])}）。")
        lines.append("")
        lines.append("> 本图注由脚本从规格/数据推导结构生成，未做科学解释；发表前须由作者核对实体、方向、单位、误差与显著性。")
        text = "\n".join(lines) + "\n"
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        report.update(status="success", figure_title=title, panels=labels,
                      abbreviations=len(abbreviations), bytes=args.out.stat().st_size,
                      out=str(args.out))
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
