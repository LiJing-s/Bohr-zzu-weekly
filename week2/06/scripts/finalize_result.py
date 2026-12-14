#!/usr/bin/env python3
"""Assemble result.json without losing any original output_contract field."""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

from common import canonical_hash, deep_diff, first_value, load_json, reproducibility_view, safe_case_id, sha256_file, write_json


def read_optional(path):
    return load_json(path) if path and Path(path).is_file() else None


def relative_artifact(path, output_dir):
    if not path:
        return None
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = output_dir / candidate
    if not candidate.is_file():
        return None
    try:
        return str(candidate.resolve().relative_to(output_dir.resolve())).replace("\\", "/")
    except ValueError:
        return str(candidate.resolve())


def fill_contract_aliases(result, artifacts):
    """Fill only explicit, well-known empty contract aliases; never guess substrings."""
    aliases = {
        "pptx": artifacts.get("presentation"),
        "deck": artifacts.get("presentation"),
        "presentation": artifacts.get("presentation"),
        "pptx_path": artifacts.get("presentation"),
        "deck_path": artifacts.get("presentation"),
        "presentation_path": artifacts.get("presentation"),
        "pptx_file": artifacts.get("presentation"),
        "deck_file": artifacts.get("presentation"),
        "presentation_file": artifacts.get("presentation"),
        "editable_deck": artifacts.get("presentation"),
        "pdf": artifacts.get("pdf"),
        "pdf_path": artifacts.get("pdf"),
        "pdf_file": artifacts.get("pdf"),
        "previews": artifacts.get("previews"),
        "png_pages": artifacts.get("previews"),
        "png_paths": artifacts.get("previews"),
        "outline_path": artifacts.get("outline"),
        "deck_plan_path": artifacts.get("deck_plan"),
        "evidence_map_path": artifacts.get("evidence_map"),
        "export_check_path": artifacts.get("export_check"),
    }
    for key, value in list(result.items()):
        if value in (None, "", []) and key.lower() in aliases:
            result[key] = aliases[key.lower()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--input-inventory")
    parser.add_argument("--outline")
    parser.add_argument("--deck-plan")
    parser.add_argument("--plan-validation")
    parser.add_argument("--repeat-deck-plan")
    parser.add_argument("--contract-values", help="Optional JSON object of explicit actual values for original output_contract keys")
    parser.add_argument("--evidence-map")
    parser.add_argument("--deck-check")
    parser.add_argument("--export-check")
    parser.add_argument("--generation-report")
    parser.add_argument("--status", choices=["auto", "success", "partial", "failed"], default="auto")
    parser.add_argument("--failed-reason")
    args = parser.parse_args()
    case = load_json(args.case)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    case_id = first_value(case, ["case_id", "id"])
    if case_id in (None, ""):
        raise ValueError("case.json has no case_id")
    stem = safe_case_id(case_id)
    outline = read_optional(args.outline)
    deck_plan = read_optional(args.deck_plan)
    plan_validation = read_optional(args.plan_validation)
    explicit_contract_values = read_optional(args.contract_values) or {}
    evidence_map = read_optional(args.evidence_map)
    deck_check = read_optional(args.deck_check)
    export_check = read_optional(args.export_check)
    generation = read_optional(args.generation_report)
    inventory = read_optional(args.input_inventory)
    contract = copy.deepcopy(case.get("output_contract", {})) if isinstance(case, dict) else {}
    if isinstance(contract, dict):
        result = copy.deepcopy(contract)
    elif isinstance(contract, list) and all(isinstance(key, str) for key in contract):
        result = {key: None for key in contract}
    else:
        result = {}

    presentation = relative_artifact(output_dir / f"{stem}.pptx", output_dir)
    pdf = relative_artifact(output_dir / f"{stem}.pdf", output_dir)
    previews = sorted(path.name for path in output_dir.glob(f"{stem}_page_*.png") if path.is_file())
    artifacts = {
        "presentation": presentation,
        "pdf": pdf,
        "previews": previews,
        "outline": relative_artifact(output_dir / "outline.json", output_dir),
        "deck_plan": relative_artifact(output_dir / "deck_plan.json", output_dir),
        "evidence_map": relative_artifact(output_dir / "evidence_map.json", output_dir),
        "deck_check": relative_artifact(output_dir / "deck_check.json", output_dir),
        "export_check": relative_artifact(output_dir / "export_check.json", output_dir),
        "generation_report": relative_artifact(output_dir / "generation_report.json", output_dir),
        "result": "result.json",
    }
    uncertainty = []
    change_log = []
    if deck_plan:
        uncertainty.extend(str(item) for item in deck_plan.get("uncertainties", []))
        change_log.extend(str(item) for item in deck_plan.get("change_log", []))
    if export_check:
        uncertainty.extend(str(item) for item in export_check.get("uncertainties", []))
    if deck_check:
        uncertainty.extend(str(item) for item in deck_check.get("warnings", []))
    if generation:
        for record in generation.get("slides", []):
            for deviation in record.get("deviations", []):
                change_log.append(f"Page {record.get('page_index')}: {deviation}")
                uncertainty.append(f"Page {record.get('page_index')}: {deviation}")
    if args.failed_reason:
        uncertainty.append(args.failed_reason)
        change_log.append("Stopped or partially completed: " + args.failed_reason)
    uncertainty = list(dict.fromkeys(item for item in uncertainty if item))
    change_log = list(dict.fromkeys(item for item in change_log if item))

    critical_failures = []
    if not outline:
        critical_failures.append("Narrative outline is missing")
    if not deck_plan:
        critical_failures.append("Deck plan is missing")
    if not inventory or not inventory.get("referenced_and_discovered_files"):
        critical_failures.append("Source input inventory is missing")
    if not plan_validation:
        critical_failures.append("Plan validation report is missing")
    else:
        if plan_validation.get("status") != "pass":
            critical_failures.append("Plan/schema/source validation has not passed without unresolved warnings")
        if args.deck_plan and Path(args.deck_plan).is_file() and plan_validation.get("plan_sha256") != sha256_file(args.deck_plan):
            critical_failures.append("Plan validation hash differs from delivered deck plan")
    if not presentation:
        critical_failures.append("Editable PPTX is missing")
    if deck_check is None:
        critical_failures.append("Deck inspection was not completed")
    elif deck_check.get("status") != "pass":
        critical_failures.append("Deck inspection has not passed without unresolved warnings")
    if export_check is None:
        critical_failures.append("Real render inspection is missing")
    elif export_check.get("status") != "pass":
        critical_failures.append("Real render/font/visual inspection has not passed")
    if presentation and deck_check and deck_check.get("sha256") != sha256_file(output_dir / presentation):
        critical_failures.append("Deck inspection SHA-256 differs from final PPTX")
    if presentation and export_check and export_check.get("source_pptx_sha256") != sha256_file(output_dir / presentation):
        critical_failures.append("Rendered PDF provenance differs from final PPTX")
    if export_check and pdf and export_check.get("pdf") and Path(export_check["pdf"]).resolve() != (output_dir / pdf).resolve():
        critical_failures.append("Export report PDF path differs from delivered PDF")
    if export_check and pdf and export_check.get("pdf_sha256") != sha256_file(output_dir / pdf):
        critical_failures.append("Export report PDF SHA-256 differs from delivered PDF")
    if not pdf:
        critical_failures.append("Rendered PDF is missing")
    if not previews:
        critical_failures.append("PNG previews are missing")
    if evidence_map:
        summary = evidence_map.get("verification_summary", {})
        if summary.get("covered_pages") != summary.get("total_pages"):
            critical_failures.append("Evidence coverage is incomplete")
        if any(entry.get("check") != "pass" for entry in evidence_map.get("entries", [])):
            critical_failures.append("At least one evidence entry is unresolved or failed")
        for field in ["quote_check", "numeric_check", "cross_reference_check"]:
            if summary.get(field) != "pass":
                critical_failures.append(f"Evidence verification {field} has not passed")
    else:
        critical_failures.append("Evidence map is missing")
    for label, document in [("outline", outline), ("deck plan", deck_plan), ("evidence map", evidence_map), ("export check", export_check)]:
        if document and str(document.get("case_id")) != str(case_id):
            critical_failures.append(f"{label} case_id differs from case.json")
    if not isinstance(contract, (dict, list)):
        critical_failures.append("Unsupported output_contract shape; construct an explicit case-specific adapter")

    if args.status == "failed":
        status = "failed"
    elif args.status == "partial":
        status = "partial"
    elif critical_failures:
        status = "failed" if not presentation else "partial"
    else:
        status = "success"
    uncertainty.extend(critical_failures)

    repeat_view = read_optional(args.repeat_deck_plan)
    if deck_plan:
        current_view = reproducibility_view(deck_plan)
        current_hash = canonical_hash(current_view)
        if repeat_view is not None:
            comparison_view = reproducibility_view(repeat_view)
            differences = deep_diff(current_view, comparison_view)
            reproducibility = {
                "algorithm": "SHA-256 over canonical UTF-8 JSON of page order, claims, evidence locators, bullets, origins and layout selectors",
                "key_fields_sha256": current_hash,
                "repeat_key_fields_sha256": canonical_hash(comparison_view),
                "repeat_status": "run",
                "identical_key_fields": not differences,
                "differences": differences,
            }
        else:
            reproducibility = {
                "algorithm": "SHA-256 over canonical UTF-8 JSON of page order, claims, evidence locators, bullets, origins and layout selectors",
                "key_fields_sha256": current_hash,
                "repeat_status": "not-run",
                "identical_key_fields": None,
                "differences": [],
                "note": "A hash is not evidence of a repeated run. Platform repetitions can compare this stable key-field hash across actual runs.",
            }
    else:
        reproducibility = {"repeat_status": "not-run", "identical_key_fields": None, "differences": [], "note": "No deck plan available"}

    result.update({
        "case_id": str(case_id),
        "status": status,
        "artifacts": artifacts,
        "sources": inventory.get("referenced_and_discovered_files", []) if inventory else [],
        "outline": outline,
        "deck_plan": deck_plan,
        "evidence_map": evidence_map,
        "deck_check": deck_check,
        "export_check": export_check,
        "uncertainty": list(dict.fromkeys(uncertainty)),
        "change_log": change_log,
        "reproducibility": reproducibility,
        "output_contract": contract,
        "output_contract_original": copy.deepcopy(contract),
        "analysis_records": {
            "outline": outline,
            "deck_plan": deck_plan,
            "evidence_map": evidence_map,
            "export_check": export_check,
        },
    })
    fill_contract_aliases(result, artifacts)
    contract_keys = list(contract) if isinstance(contract, dict) else (contract if isinstance(contract, list) else [])
    contract_issues = []
    if not isinstance(explicit_contract_values, dict):
        contract_issues.append("contract-values must be a JSON object")
        explicit_contract_values = {}
    for key in explicit_contract_values:
        if key not in contract_keys:
            contract_issues.append(f"Explicit contract value supplied for unknown key: {key}")
        else:
            result[key] = explicit_contract_values[key]
    compliance = []
    for key in contract_keys:
        present = key in result
        original_value = contract.get(key) if isinstance(contract, dict) else None
        actual_value = result.get(key)
        issue = None
        if not present:
            issue = "missing original field"
            contract_issues.append(f"Missing original output_contract field: {key}")
        elif original_value not in (None, "", [], {}) and type(actual_value) is not type(original_value):
            issue = f"type {type(original_value).__name__} -> {type(actual_value).__name__}; supply an explicit case-appropriate value"
            contract_issues.append(f"Contract field {key}: {issue}")
        elif isinstance(actual_value, str) and (re.fullmatch(r"<[^>]+>", actual_value.strip()) or "{" in actual_value):
            issue = "unresolved placeholder"
            contract_issues.append(f"Contract field {key} contains an unresolved placeholder")
        compliance.append({"key": key, "present": present, "original_type": type(original_value).__name__, "actual_type": type(actual_value).__name__, "issue": issue})
    if contract_issues:
        status = "partial" if presentation else "failed"
        result["status"] = status
        result["uncertainty"] = list(dict.fromkeys(result.get("uncertainty", []) + contract_issues))
    result["contract_compliance"] = {"status": "fail" if contract_issues else "pass", "issues": contract_issues, "fields": compliance}
    result_path = output_dir / "result.json"
    write_json(result_path, result)
    print(json.dumps({"status": status, "case_id": str(case_id), "critical_failures": critical_failures, "output": str(result_path)}, ensure_ascii=False))
    return 0 if status in {"success", "partial"} else 3


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
