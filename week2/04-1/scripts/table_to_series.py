#!/usr/bin/env python3
"""Extract numeric chart series from an actual CSV/JSON table without altering values."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any


def parse_number(value: Any, context: str) -> float | int:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{context}: expected a finite number, found {value!r}.")
    if isinstance(value, (int, float)):
        number = value
    elif isinstance(value, str) and value.strip():
        try:
            number = float(value.strip())
        except ValueError as exc:
            raise ValueError(f"{context}: nonnumeric value {value!r}.") from exc
    else:
        raise ValueError(f"{context}: missing or unsupported value {value!r}.")
    if not math.isfinite(number):
        raise ValueError(f"{context}: NaN/infinity is not accepted as source data.")
    return number


def rows_from_json(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict) and isinstance(data.get("rows"), list):
        data = data["rows"]
    if isinstance(data, list) and all(isinstance(row, dict) for row in data):
        return data
    if isinstance(data, dict) and data and all(isinstance(value, list) for value in data.values()):
        lengths = {len(value) for value in data.values()}
        if len(lengths) != 1:
            raise ValueError("JSON column arrays have different lengths.")
        return [{key: value[index] for key, value in data.items()} for index in range(lengths.pop())]
    raise ValueError("JSON table must be an array of row objects, {'rows': [...]}, or equal-length column arrays.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--x", required=True, help="Source column/field for x")
    parser.add_argument("--series", action="append", required=True, help="series_id=y_column; repeat for multiple series")
    parser.add_argument("--label", action="append", default=[], help="series_id=display label; repeat as needed")
    parser.add_argument("--x-label", required=True)
    parser.add_argument("--y-label", required=True)
    parser.add_argument("--chart-type", choices=["line", "scatter", "bar"], default="line")
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--locator", required=True, help="Actual sheet/table/field locator")
    parser.add_argument("--version", default=None)
    parser.add_argument("--transform", default="none", help="Describe upstream transformation; this script does not apply it")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    source = Path(args.input)
    try:
        if source.suffix.lower() in {".json", ".js"}:
            rows = rows_from_json(json.loads(source.read_text(encoding="utf-8-sig")))
        else:
            with source.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
        if not rows:
            raise ValueError("Input table contains no data rows.")
        specs = []
        for raw in args.series:
            series_id, separator, column = raw.partition("=")
            if not separator or not series_id.strip() or not column.strip():
                raise ValueError(f"Invalid --series {raw!r}; expected series_id=y_column.")
            specs.append((series_id.strip(), column.strip()))
        labels = {}
        for raw in args.label:
            series_id, separator, label = raw.partition("=")
            if not separator or not series_id.strip() or not label.strip():
                raise ValueError(f"Invalid --label {raw!r}; expected series_id=display label.")
            labels[series_id.strip()] = label.strip()
        columns = set(rows[0])
        required = {args.x} | {column for _, column in specs}
        missing = required - columns
        if missing:
            raise ValueError(f"Required source columns are absent: {sorted(missing)}; available: {sorted(columns)}")
        series = []
        for series_id, column in specs:
            xs, ys = [], []
            for index, row in enumerate(rows, start=2):
                xs.append(parse_number(row.get(args.x), f"row {index}, column {args.x}"))
                ys.append(parse_number(row.get(column), f"row {index}, column {column}"))
            series.append({
                "id": series_id, "label": labels.get(series_id, series_id),
                "x": xs, "y": ys, "x_label": args.x_label, "y_label": args.y_label,
                "chart_type": args.chart_type, "transform": args.transform,
                "source_refs": [args.source_id],
                "source_fields": {"x": args.x, "y": column},
            })
        fragment = {
            "source": {"id": args.source_id, "file": str(source), "locator": args.locator, "version": args.version},
            "data_series": series,
            "row_count": len(rows),
            "values_modified": False,
        }
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(fragment, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": "success", "rows": len(rows), "series": [item["id"] for item in series], "output": str(target), "values_modified": False}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, json.JSONDecodeError, csv.Error) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
