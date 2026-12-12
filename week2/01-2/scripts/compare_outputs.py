#!/usr/bin/env python3
"""Compare two real figure outputs on one transparent machine-checkable scale.

The score measures source conformance, SVG editability, declared deliverables and
artifact-hash reproducibility. It is not a scientific-review or official contest
score. Both sides must use the same source/config/data and export contract.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from audit_figure import audit_chart, audit_relation, load_data, load_source, sha256

NS = "{http://www.w3.org/2000/svg}"
EFFICIENCY_KEYS = ("elapsed_seconds", "manual_edits", "model_requests", "render_attempts")


def load_metrics(path: Path | None) -> dict:
    if path is None:
        return {}
    payload = load_source(path)
    if not isinstance(payload, dict):
        raise ValueError("efficiency metrics must be a JSON object")
    result = {}
    for key in EFFICIENCY_KEYS:
        if key not in payload:
            continue
        value = payload[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise ValueError(f"efficiency metric {key} must be a non-negative number")
        result[key] = value
    return result


def read_result(path: Path | None, root: Path | None) -> tuple[dict, Path | None]:
    if path is None:
        return {}, None
    if root is None:
        raise ValueError("an output root is required with a result.json")
    payload = load_source(path)
    if not isinstance(payload, dict):
        raise ValueError("result.json root must be an object")
    return payload, root


def result_metrics(result: dict, root: Path | None) -> tuple[dict, list[str]]:
    artifacts = result.get("artifacts", []) if result else []
    if not isinstance(artifacts, list):
        return {"declared": 0, "existing": 0, "hash_valid": 0, "png": False, "pdf": False}, ["artifacts must be an array"]
    declared = existing = hash_valid = 0
    png = pdf = False
    errors = []
    for item in artifacts:
        if not isinstance(item, dict):
            errors.append("artifact entry must be an object")
            continue
        rel = item.get("path")
        if not isinstance(rel, str) or not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
            errors.append(f"invalid artifact path: {rel!r}")
            continue
        declared += 1
        target = root / rel
        if not target.is_file():
            continue
        existing += 1
        suffix = target.suffix.lower()
        png = png or suffix == ".png"
        pdf = pdf or suffix == ".pdf"
        expected = item.get("sha256")
        if isinstance(expected, str) and re.match(r"^[0-9a-f]{64}$", expected) and sha256(target) == expected:
            hash_valid += 1
    return {"declared": declared, "existing": existing, "hash_valid": hash_valid, "png": png, "pdf": pdf}, errors


def score_side(svg_path: Path, source: dict, data_path: Path | None,
               result_path: Path | None, output_root: Path | None) -> dict:
    root = ET.parse(svg_path).getroot()
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError(f"not an SVG root: {svg_path}")
    rows = None
    if "nodes" in source or "relations" in source:
        errors, stats = audit_relation(root, source)
        expected_checks = stats["nodes"] + stats["relations"] + stats["groups"]
        expected_checks += sum(1 for n in source.get("nodes", []) if n.get("size_value"))
        mode = "relation"
    elif "x_field" in source and "y_field" in source:
        if data_path is None:
            raise ValueError("chart comparison requires --data")
        rows = load_data(data_path)
        errors, stats = audit_chart(root, source, rows)
        category_field = source.get("category_field")
        series_count = len({str(r[category_field]) if category_field else "__all__" for r in rows})
        expected_checks = len(rows) + series_count + stats["error_bars"] + stats["significance"]
        mode = "chart"
    else:
        raise ValueError("source must be a relation spec or chart config")
    expected_checks = max(1, expected_checks)
    failed_checks = min(expected_checks, len(errors))
    consistency = round(50 * (expected_checks - failed_checks) / expected_checks, 3)
    ids = [e.get("id") for e in root.iter() if e.get("id")]
    texts = root.findall(f".//{NS}text")
    raster = root.findall(f".//{NS}image")
    editability = (10 if texts else 0) + (5 if len(ids) == len(set(ids)) else 0) + (5 if not raster else 0)
    result, root_dir = read_result(result_path, output_root)
    artifact_stats, artifact_errors = result_metrics(result, root_dir)
    errors.extend(artifact_errors)
    svg_declared = False
    if result:
        for item in result.get("artifacts", []):
            if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"].lower().endswith(".svg"):
                svg_declared = True
                break
    deliverables = (10 if svg_declared else 0) + (5 if artifact_stats["png"] else 0) + (5 if artifact_stats["pdf"] else 0)
    reproducibility = (round(10 * artifact_stats["hash_valid"] / artifact_stats["declared"], 3)
                       if artifact_stats["declared"] else 0)
    total = round(consistency + editability + deliverables + reproducibility, 3)
    return {
        "mode": mode, "svg_sha256": sha256(svg_path),
        "score": total,
        "dimensions": {"source_conformance": consistency, "svg_editability": editability,
                       "declared_deliverables": deliverables, "hash_reproducibility": reproducibility},
        "audit_errors": errors, "audit_stats": stats, "artifact_stats": artifact_stats,
        "editable_text_elements": len(texts), "embedded_raster_images": len(raster),
        "interpretation": "machine-checkable conformance only; not scientific review or official score"
    }


def efficiency_delta(baseline: dict, candidate: dict) -> dict:
    result = {}
    for key in EFFICIENCY_KEYS:
        if key in baseline and key in candidate:
            result[key] = {"baseline": baseline[key], "candidate": candidate[key],
                           "candidate_minus_baseline": candidate[key] - baseline[key]}
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-svg", required=True, type=Path)
    parser.add_argument("--candidate-svg", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--baseline-result", type=Path)
    parser.add_argument("--candidate-result", type=Path)
    parser.add_argument("--baseline-output-root", type=Path)
    parser.add_argument("--candidate-output-root", type=Path)
    parser.add_argument("--baseline-efficiency", type=Path)
    parser.add_argument("--candidate-efficiency", type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--require-improvement", action="store_true")
    args = parser.parse_args()
    report = {"status": "failed", "errors": []}
    try:
        source = load_source(args.source)
        if not isinstance(source, dict):
            raise ValueError("source root must be an object")
        baseline = score_side(args.baseline_svg, source, args.data, args.baseline_result, args.baseline_output_root)
        candidate = score_side(args.candidate_svg, source, args.data, args.candidate_result, args.candidate_output_root)
        if baseline["mode"] != candidate["mode"]:
            raise ValueError("comparison modes differ")
        delta = {key: round(candidate["dimensions"][key] - baseline["dimensions"][key], 3)
                 for key in baseline["dimensions"]}
        total_delta = round(candidate["score"] - baseline["score"], 3)
        efficiency = efficiency_delta(load_metrics(args.baseline_efficiency), load_metrics(args.candidate_efficiency))
        report = {
            "status": "success", "comparison_valid": True,
            "baseline": baseline, "candidate": candidate,
            "dimension_delta_candidate_minus_baseline": delta,
            "score_delta_candidate_minus_baseline": total_delta,
            "efficiency": efficiency,
            "candidate_improved": total_delta > 0,
            "limitations": [
                "equal or higher machine-checkable scores do not establish scientific correctness or visual quality",
                "efficiency differences are reported only for measured values supplied for both sides",
                "this is not the official contest score"
            ]
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "success", "baseline_score": baseline["score"],
                          "candidate_score": candidate["score"], "delta": total_delta,
                          "efficiency_metrics": len(efficiency)}, ensure_ascii=False))
        if args.require_improvement and total_delta <= 0:
            return 2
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
