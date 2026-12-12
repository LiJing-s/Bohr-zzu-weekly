#!/usr/bin/env python3
"""Independently audit a produced SVG against its source specification or data.

This is the reviewable-consistency instrument: it re-derives what must be in the
figure from the source and compares it element by element, rather than trusting
the generator's own report. It can also check result.json artifact hashes.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"
DIRECTED = {"activation", "inhibition", "causation", "contains", "upstream", "temporal"}
SYMBOL = {"activation": "arrow", "causation": "arrow", "upstream": "arrow", "temporal": "arrow",
          "inhibition": "bar", "contains": "diamond"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_source(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def load_data(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("JSON data must be an array")
    return [dict(row) for row in payload]


def audit_relation(svg: ET.Element, spec: dict) -> tuple[list[str], dict]:
    errors, stats = [], {"nodes": 0, "relations": 0, "groups": 0}
    by_id = {e.get("id"): e for e in svg.iter() if e.get("id")}
    for node in spec.get("nodes", []):
        stats["nodes"] += 1
        group = by_id.get(f"node-{node['id']}")
        if group is None:
            errors.append(f"missing node element: node-{node['id']}")
            continue
        if group.get("data-entity-id") != node["id"]:
            errors.append(f"node id mismatch: node-{node['id']}")
        if not group.get("data-source-file") or not group.get("data-source-locator"):
            errors.append(f"node {node['id']} lacks source locator attributes")
    for node in spec.get("nodes", []):
        if not node.get("size_value"):
            continue
        size_elem = by_id.get(f"size-{node['id']}")
        if size_elem is None:
            errors.append(f"missing size text: size-{node['id']}")
            continue
        try:
            shown = float(size_elem.get("data-size-value"))
        except (TypeError, ValueError):
            errors.append(f"size-{node['id']} has invalid data-size-value")
            continue
        if abs(shown - float(node["size_value"])) > 1e-9:
            errors.append(f"size-{node['id']} value {shown} != spec {node['size_value']}")
    for relation in spec.get("relations", []):
        stats["relations"] += 1
        group = by_id.get(f"relation-{relation['id']}")
        if group is None:
            errors.append(f"missing relation element: relation-{relation['id']}")
            continue
        rtype = relation["type"]
        if group.get("data-relation-type") != rtype:
            errors.append(f"relation {relation['id']} type mismatch: {group.get('data-relation-type')} != {rtype}")
        if group.get("data-source") != relation["source"] or group.get("data-target") != relation["target"]:
            errors.append(f"relation {relation['id']} endpoints mismatch")
        symbol = next((e for e in group.iter() if e.get("data-symbol")), None)
        if rtype in DIRECTED:
            if symbol is None or symbol.get("data-symbol") != SYMBOL[rtype]:
                errors.append(f"relation {relation['id']} missing/incorrect {SYMBOL[rtype]} symbol")
        elif symbol is not None:
            errors.append(f"undirected relation {relation['id']} must not carry a direction symbol")
    for group_spec in spec.get("groups", []):
        stats["groups"] += 1
        if by_id.get(f"group-{group_spec['id']}") is None:
            errors.append(f"missing group element: group-{group_spec['id']}")
    return errors, stats


def audit_chart(svg: ET.Element, config: dict, rows: list[dict]) -> tuple[list[str], dict]:
    errors, stats = [], {"rows": len(rows)}
    x_field, y_field = config["x_field"], config["y_field"]
    category_field = config.get("category_field")
    data_series = sorted({str(r[category_field]) if category_field else "__all__" for r in rows})
    legend_series = sorted({e.get("data-legend-series") for e in svg.iter() if e.get("data-legend-series")})
    if legend_series != data_series:
        errors.append(f"legend series {legend_series} != data series {data_series}")
    points = [e for e in svg.iter() if e.get("id", "").startswith("data-point-")]
    stats["rendered_points"] = len(points)
    if len(points) != len(rows):
        errors.append(f"rendered points {len(points)} != data rows {len(rows)}")
    expected = {(str(r[x_field]), str(r[category_field]) if category_field else "__all__") for r in rows}
    for point in points:
        key = (point.get("data-x"), point.get("data-series"))
        if key not in expected:
            errors.append(f"point not present in data: {key}")
        value = point.get("data-value")
        if value is None:
            errors.append("point lacks data-value")
    for row in rows:
        if not row.get(y_field) or row[y_field] is None:
            continue
        key = (str(row[x_field]), str(row[category_field]) if category_field else "__all__")
        matching = [p for p in points if (p.get("data-x"), p.get("data-series")) == key]
        if not matching:
            errors.append(f"data row has no rendered point: {key}")
    error_field = config.get("error_field")
    ci_low = config.get("ci_low_field")
    if error_field:
        error_rows = sum(1 for r in rows if r.get(error_field) not in (None, "", "0"))
    elif ci_low:
        error_rows = sum(1 for r in rows if r.get(ci_low) not in (None, ""))
    else:
        error_rows = 0
    error_lines = [e for e in svg.iter() if re.match(r"^error-\d+$", e.get("id") or "")]
    stats["error_bars"] = len(error_lines)
    if len(error_lines) != error_rows:
        errors.append(f"error bars {len(error_lines)} != rows with error {error_rows}")
    sig_config = config.get("significance", [])
    sig_elems = [e for e in svg.iter() if re.match(r"^significance-\d+$", e.get("id") or "")]
    stats["significance"] = len(sig_elems)
    if len(sig_elems) != len(sig_config):
        errors.append(f"significance annotations {len(sig_elems)} != configured {len(sig_config)}")
    configured_levels = {s.get("level") for s in sig_config if isinstance(s, dict)}
    for element in sig_elems:
        if element.get("data-level") not in configured_levels:
            errors.append(f"significance level not in config: {element.get('data-level')}")
    return errors, stats


def audit_result(result: dict, output_root: Path, errors: list[str]) -> None:
    for item in result.get("artifacts", []):
        path = item.get("path") if isinstance(item, dict) else item
        expected = item.get("sha256") if isinstance(item, dict) else None
        if not isinstance(path, str) or not path or Path(path).is_absolute() or ".." in Path(path).parts:
            errors.append(f"invalid artifact path: {path!r}")
            continue
        target = output_root / path
        if not target.is_file():
            errors.append(f"artifact missing: {path}")
            continue
        if expected and isinstance(expected, str) and re.match(r"^[0-9a-f]{64}$", expected):
            if sha256(target) != expected:
                errors.append(f"artifact hash mismatch: {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path, help="relation spec or chart config")
    parser.add_argument("--data", type=Path, help="data file when --source is a chart config")
    parser.add_argument("--result", type=Path, help="result.json to hash-check")
    parser.add_argument("--output-root", type=Path, help="base dir for result.json artifact paths")
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    report = {"status": "failed", "errors": []}
    try:
        tree = ET.parse(args.svg)
        root = tree.getroot()
        if root.tag.rsplit("}", 1)[-1] != "svg":
            raise ValueError("not an SVG root")
        source = load_source(args.source)
        if not isinstance(source, dict):
            raise ValueError("source root must be an object")
        if "nodes" in source or "relations" in source:
            errors, stats = audit_relation(root, source)
            mode = "relation"
        elif "x_field" in source and "y_field" in source:
            if args.data is None:
                raise ValueError("--data is required for chart audit")
            rows = load_data(args.data)
            errors, stats = audit_chart(root, source, rows)
            mode = "chart"
        else:
            raise ValueError("cannot classify --source as relation spec or chart config")
        if args.result is not None:
            if args.output_root is None:
                raise ValueError("--output-root is required with --result")
            result = load_source(args.result)
            audit_result(result, args.output_root, errors)
        report.update(mode=mode, stats=stats, errors=errors,
                      status="success" if not errors else "failed",
                      svg_sha256=sha256(args.svg), source_sha256=sha256(args.source))
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False), file=sys.stdout if not errors else sys.stderr)
        return 0 if not errors else 1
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
