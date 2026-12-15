#!/usr/bin/env python3
"""Merge actual artifacts with every original output_contract field."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

VERSION = "editable-graphical-abstract/2.0.0"


def read_json(path: Path | None, default: Any = None) -> Any:
    if path is None:
        return default
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--contract-values", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--png", type=Path)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--source-map", type=Path)
    parser.add_argument("--export-check", type=Path)
    parser.add_argument("--self-check", type=Path)
    parser.add_argument("--reproducibility", type=Path)
    parser.add_argument("--extraction-reproducibility", type=Path)
    parser.add_argument("--efficiency", type=Path, help="Actual generation/rework/redraw/export counts (JSON)")
    parser.add_argument("--uncertainty", type=Path, help="Optional JSON array of strings")
    parser.add_argument("--change-log", type=Path, help="Optional JSON array")
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--status", choices=("auto", "partial", "failed"), default="auto")
    args = parser.parse_args()

    case = read_json(args.case)
    if not isinstance(case, dict) or not case.get("case_id"):
        raise ValueError("case.json must contain case_id")
    case_id = str(case["case_id"])
    contract = case.get("output_contract", {})
    if not isinstance(contract, dict):
        raise ValueError("output_contract must be an object so all original fields can be preserved")
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    source = args.source or out / f"{case_id}.svg"
    png = args.png or out / f"{case_id}.png"
    pdf = args.pdf or out / f"{case_id}.pdf"
    spec_path = args.spec or out / "spec.json"
    map_path = args.source_map or out / "source_map.json"
    export_path = args.export_check or out / "export_check.json"
    self_path = args.self_check or out / "self_check.json"
    repro_path = args.reproducibility or out / "reproducibility.json"

    supplied = read_json(args.contract_values, {})
    if not isinstance(supplied, dict):
        raise ValueError("contract_values must be a JSON object")
    aliases = {
        "source": source, "editable_source": source, "svg": source,
        "render_png": png, "preview_png": png, "png": png,
        "render_pdf": pdf, "preview_pdf": pdf, "pdf": pdf,
        "spec": spec_path, "source_map": map_path, "export_check": export_path,
        "reproducibility": repro_path,
    }
    contract_values: dict[str, Any] = {}
    missing_fields: list[str] = []
    for key in contract:
        value = supplied.get(key, str(aliases[key]) if key in aliases else None)
        contract_values[key] = value
        if value is None or value == "":
            missing_fields.append(key)

    spec = read_json(spec_path, {})
    source_map = read_json(map_path, {})
    export = read_json(export_path, {})
    self_check = read_json(self_path, {})
    repeat = read_json(repro_path, {})
    if not isinstance(repeat, dict):
        repeat = {}
    extraction = read_json(args.extraction_reproducibility, None)
    efficiency = read_json(args.efficiency, None)
    reproducibility = dict(repeat) if isinstance(repeat, dict) else {}
    if extraction is not None:
        reproducibility["independent_extraction"] = extraction
    uncertainty = list(spec.get("uncertainty", [])) if isinstance(spec, dict) else []
    extra_uncertainty = read_json(args.uncertainty, [])
    if isinstance(extra_uncertainty, list):
        uncertainty.extend(str(v) for v in extra_uncertainty)
    if isinstance(export, dict):
        uncertainty.extend(str(v) for v in export.get("uncertainty", []))
    if missing_fields:
        uncertainty.append("Unfulfilled original output_contract fields: " + ", ".join(missing_fields))
    change_log = list(spec.get("change_log", [])) if isinstance(spec, dict) else []
    extra_changes = read_json(args.change_log, [])
    if isinstance(extra_changes, list):
        change_log.extend(extra_changes)
    elif isinstance(extra_changes, dict):
        change_log.append(extra_changes)

    def real(path: Path) -> bool:
        return path.is_file() and path.stat().st_size > 0

    blockers: list[str] = []
    if not real(source):
        blockers.append("editable source missing")
    for label, path in (("PNG", png), ("PDF", pdf)):
        if not real(path):
            blockers.append(f"{label} preview missing")
    if export.get("status") != "success":
        blockers.append("export_check is not success")
    if self_check.get("status") not in ("pass", "warn"):
        blockers.append("self_check is absent or has failures")
    if not repeat or repeat.get("status") != "pass":
        blockers.append("repeat-generation comparison missing or differs")
    elif not {"specification", "svg_structure"}.issubset({c.get("name") for c in repeat.get("comparisons", [])}):
        blockers.append("repeat-generation comparison lacks specification or SVG structure hashes")
    if not isinstance(efficiency, dict):
        blockers.append("actual efficiency record missing")
        efficiency = {}
    efficiency_issues = []
    for key, minimum in (("generation_runs", 2), ("rework_rounds", 0), ("redraw_rounds", 0), ("export_runs", 1)):
        value = efficiency.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
            efficiency_issues.append({"field": key, "minimum": minimum, "actual": value})
    if efficiency_issues:
        blockers.append("efficiency record has missing or implausible counts")
    export_attempts = export.get("attempts", []) if isinstance(export, dict) else []
    efficiency_record = {
        **efficiency,
        "observed": {
            "repeat_generation_runs": 2 if repeat.get("input_files", {}).get("second_svg") else 0,
            "export_backend_attempts": len(export_attempts),
            "successful_export_backend_attempts": sum(bool(a.get("success")) for a in export_attempts if isinstance(a, dict)),
        },
        "evidence": str(args.efficiency) if args.efficiency else None,
        "counting_rules": "rework_rounds=corrective revisions after an audited draft; redraw_rounds=full scientific-layout rebuilds; export_runs=export_preview invocations, not renderer fallback attempts.",
    }
    export_quality = export.get("checks", {}) if isinstance(export, dict) else {}
    legend = export_quality.get("legend_consistency", {})
    coverage = export_quality.get("coverage_report", {})
    semantics = export_quality.get("evidence_semantics", {})
    if legend.get("status") != "pass":
        blockers.append("legend consistency is absent or failed")
    if coverage.get("status") == "fail":
        blockers.append("source coverage report failed")
    elif coverage.get("status") == "warn":
        blockers.append("source evidence has low-confidence or missing items requiring review")
    if semantics.get("status") == "fail":
        blockers.append("verbatim/figure/schematic evidence semantics failed")
    if efficiency_issues:
        uncertainty.append("Efficiency record issues: " + json.dumps(efficiency_issues, ensure_ascii=False, sort_keys=True))
    if extraction and extraction.get("status") != "pass":
        uncertainty.append("Independent extraction differed; adjudication and residual differences must be reviewed.")
    if missing_fields:
        blockers.append("original output_contract fields lack values")

    if args.status == "failed" or not real(source):
        status = "failed"
    elif args.status == "partial" or blockers:
        status = "partial"
    else:
        status = "success"
    if blockers:
        uncertainty.extend("Delivery blocker: " + b for b in blockers)

    sources = sorted({str(r.get("source_file")) for r in source_map.get("records", []) if r.get("source_file")}) if isinstance(source_map, dict) else []
    result: dict[str, Any] = dict(contract_values)
    result.update({
        "case_id": case_id,
        "status": status,
        "output_contract": contract,
        "artifacts": {"source": str(source), "render_png": str(png), "render_pdf": str(pdf)},
        "spec": str(spec_path),
        "source_map": str(map_path),
        "export_check": str(export_path),
        "self_check": str(self_path),
        "reproducibility": reproducibility or str(repro_path),
        "efficiency": efficiency_record,
        "sources": sources,
        "uncertainty": list(dict.fromkeys(uncertainty)),
        "change_log": change_log,
        "generator_version": VERSION,
    })
    result_path = out / "result.json"
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "result": str(result_path), "missing_contract_fields": missing_fields, "blockers": blockers}, ensure_ascii=False))
    if status == "success" or (status == "partial" and args.allow_partial) or (status == "failed" and args.allow_partial):
        return 0
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2)
