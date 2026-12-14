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


CONTRACT_ALIASES = {
    "pptx": "presentation", "deck": "presentation", "presentation": "presentation",
    "pptx_path": "presentation", "deck_path": "presentation", "presentation_path": "presentation",
    "pptx_file": "presentation", "deck_file": "presentation", "presentation_file": "presentation",
    "editable_deck": "presentation", "pdf": "pdf", "pdf_path": "pdf", "pdf_file": "pdf",
    "previews": "previews", "png_pages": "previews", "png_paths": "previews",
    "outline_path": "outline", "deck_plan_path": "deck_plan", "evidence_map_path": "evidence_map",
    "deck_check_path": "deck_check", "export_check_path": "export_check", "generation_report_path": "generation_report",
}


def pointer_parts(pointer):
    """RFC 6901 decoding for dictionary paths; ''=root, '/'=one empty-string key."""
    text = str(pointer)
    if text == "":
        return []
    if not text.startswith("/"):
        raise ValueError("JSON Pointer must be empty or start with '/'")
    parts = []
    for raw in text[1:].split("/"):
        if re.search(r"~(?![01])", raw):
            raise ValueError(f"Invalid JSON Pointer escape in {raw!r}")
        parts.append(raw.replace("~1", "/").replace("~0", "~"))
    return parts


def pointer_text(parts):
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in parts) if parts else ""


def contract_leaves(document, prefix=None):
    prefix = prefix or []
    if isinstance(document, dict):
        for key, value in document.items():
            parts = prefix + [key]
            if isinstance(value, dict) and value:
                yield from contract_leaves(value, parts)
            else:
                yield parts, prefix, key, value
    elif isinstance(document, list) and all(isinstance(key, str) for key in document):
        for key in document:
            yield [key], [], key, None


def get_pointer(document, parts):
    current = document
    for part in parts:
        current = current[part]
    return current


def fill_contract_aliases(result, artifacts):
    """Recursively fill only well-known empty aliases, returning JSON pointers actually derived from artifacts."""
    filled = set()
    for parts, _, key, value in contract_leaves(result):
        if (value in (None, "", []) or value == {}) and str(key).lower() in CONTRACT_ALIASES:
            actual = artifacts.get(CONTRACT_ALIASES[str(key).lower()])
            parent = get_pointer(result, parts[:-1]) if parts[:-1] else result
            parent[key] = actual
            if actual not in (None, "", []):
                filled.add(pointer_text(parts))
    return filled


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
    review = (export_check or {}).get("visual_review", {})
    review_passed = isinstance(review, dict) and review.get("status") == "pass"
    resolved_deck_warnings = set(review.get("resolved_deck_warnings", [])) if review_passed else set()
    unresolved_deck_warnings = []
    if deck_check:
        unresolved_deck_warnings = [warning for warning in deck_check.get("warnings", []) if warning not in resolved_deck_warnings or not ("possible text overflow" in warning or "possible generated-text/visual overlap" in warning)]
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
        if args.outline and Path(args.outline).is_file() and plan_validation.get("outline_sha256") != sha256_file(args.outline):
            critical_failures.append("Plan validation hash differs from delivered outline")
        if str(plan_validation.get("case_id")) != str(case_id):
            critical_failures.append("Plan validation case_id differs from case.json")
    if generation is None:
        critical_failures.append("Generation report is missing")
    else:
        if str(generation.get("case_id")) != str(case_id):
            critical_failures.append("Generation report case_id differs from case.json")
        if args.deck_plan and Path(args.deck_plan).is_file() and generation.get("plan_sha256") != sha256_file(args.deck_plan):
            critical_failures.append("Generation report does not bind the current plan")
        if args.plan_validation and Path(args.plan_validation).is_file() and generation.get("validation_sha256") != sha256_file(args.plan_validation):
            critical_failures.append("Generation report does not bind the current plan-validation report")
        if presentation and generation.get("output_sha256") != sha256_file(output_dir / presentation):
            critical_failures.append("Generation report does not bind the final PPTX")
        if presentation and Path(str(generation.get("output") or "")).resolve() != (output_dir / presentation).resolve():
            critical_failures.append("Generation report source path differs from delivered PPTX")
    if not presentation:
        critical_failures.append("Editable PPTX is missing")
    if deck_check is None:
        critical_failures.append("Deck inspection was not completed")
    elif deck_check.get("status") == "fail" or unresolved_deck_warnings:
        critical_failures.append("Deck inspection has errors or warnings not resolved by current rendered-page review")
    if deck_check and args.deck_plan and Path(args.deck_plan).is_file() and deck_check.get("plan_sha256") != sha256_file(args.deck_plan):
        critical_failures.append("Deck inspection does not bind the current plan")
    if export_check is None:
        critical_failures.append("Real render inspection is missing")
    elif export_check.get("status") != "pass" or not review_passed:
        critical_failures.append("Real render/font/current-page scientific visual inspection has not passed")
    if export_check and args.deck_plan and Path(args.deck_plan).is_file() and export_check.get("plan_sha256") != sha256_file(args.deck_plan):
        critical_failures.append("Render inspection does not bind the current plan")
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
    png_delivery_records = []
    if previews and review_passed and export_check:
        expected_count = len(deck_plan.get("slides", [])) if deck_plan else len(previews)
        export_paths = export_check.get("png_pages", [])
        review_pages = review.get("pages", [])
        if len(previews) != expected_count or len(export_paths) != expected_count or len(review_pages) != expected_count:
            critical_failures.append("Final PNG count does not match plan, export and reviewed pages")
        for index, filename in enumerate(previews, 1):
            final_png = output_dir / filename
            expected_name = f"{stem}_page_{index:03d}.png"
            if filename != expected_name:
                critical_failures.append(f"Unexpected or missing sequential preview name: {filename}; expected {expected_name}")
                continue
            actual_hash = sha256_file(final_png)
            if index > len(export_paths) or Path(export_paths[index - 1]).resolve() != final_png.resolve():
                critical_failures.append(f"Export PNG path does not match delivered preview: {expected_name}")
            if index > len(review_pages):
                critical_failures.append(f"Review has no current image record for {expected_name}")
                continue
            record = review_pages[index - 1]
            if record.get("page_index") != index or Path(record.get("png_path", "")).resolve() != final_png.resolve():
                critical_failures.append(f"Review page/path mismatch for {expected_name}")
            if not record.get("png_sha256") or record.get("png_sha256") != actual_hash:
                critical_failures.append(f"Final PNG differs from reviewed image: {expected_name}")
                continue
            png_delivery_records.append({"page_index": index, "path": filename, "sha256": actual_hash, "review_hash_match": True})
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
    alias_pointers = fill_contract_aliases(result, artifacts)
    contract_issues = []
    explicit_pointers = set()
    if not isinstance(explicit_contract_values, dict):
        contract_issues.append("contract-values must be a JSON object")
        explicit_contract_values = {}
    original_fields = {pointer_text(parts): (parent, key, value) for parts, parent, key, value in contract_leaves(contract)}
    for pointer, actual in explicit_contract_values.items():
        reference = str(pointer) if str(pointer) == "" or str(pointer).startswith("/") else "/" + str(pointer)
        try:
            parts = pointer_parts(reference)
        except ValueError as error:
            contract_issues.append(f"Invalid contract JSON Pointer {pointer}: {error}")
            continue
        normalized = pointer_text(parts)
        if not parts or normalized not in original_fields:
            contract_issues.append(f"Explicit contract value supplied for unknown JSON Pointer: {pointer}")
            continue
        _, original_key, original_literal = original_fields[normalized]
        if original_literal not in (None, "", [], {}) and actual != original_literal:
            contract_issues.append(f"Fixed output_contract literal {normalized} cannot be changed by explicit values")
            continue
        try:
            parent = get_pointer(result, parts[:-1]) if parts[:-1] else result
            parent[original_key] = actual
            explicit_pointers.add(normalized)
        except (KeyError, TypeError, IndexError) as error:
            contract_issues.append(f"Cannot adapt contract field {pointer}: {error}")
    compliance = []
    for pointer, (_, key, original_value) in original_fields.items():
        parts = pointer_parts(pointer)
        try:
            actual_value = get_pointer(result, parts)
            present = True
        except (KeyError, TypeError):
            actual_value = None
            present = False
        issue = None
        if not present:
            issue = "missing original field"
        elif original_value not in (None, "", [], {}) and type(actual_value) is not type(original_value):
            issue = f"type {type(original_value).__name__} -> {type(actual_value).__name__}; supply an explicit case-appropriate value"
        elif original_value not in (None, "", [], {}) and actual_value != original_value:
            issue = "fixed output_contract literal differs from the preserved input value"
        elif isinstance(actual_value, str) and (re.fullmatch(r"<[^>]+>", actual_value.strip()) or "{" in actual_value):
            issue = "unresolved placeholder"
        elif actual_value in (None, "", []) or actual_value == {}:
            issue = "empty field requires a real artifact, actual value or explicit documented non-applicability"
        is_path = str(key).lower() in CONTRACT_ALIASES or re.search(r"(?:^|_)(?:path|file)$", str(key).lower())
        if present and issue is None and is_path:
            values = actual_value if isinstance(actual_value, list) else [actual_value]
            for value in values:
                candidate = Path(str(value))
                if not candidate.is_absolute():
                    candidate = output_dir / candidate
                try:
                    candidate.resolve().relative_to(output_dir.resolve())
                except ValueError:
                    issue = "artifact path must resolve within the declared output directory"
                if not candidate.is_file():
                    issue = "artifact path does not identify an actual file"
        if issue:
            contract_issues.append(f"Contract field {pointer}: {issue}")
        value_source = "explicit" if pointer in explicit_pointers else ("artifact-alias" if pointer in alias_pointers else ("preserved-literal" if original_value not in (None, "", [], {}) else "canonical-or-explicit-canonical-value"))
        compliance.append({"key": pointer, "present": present, "value_source": value_source, "original_type": type(original_value).__name__, "actual_type": type(actual_value).__name__, "issue": issue})
    if contract_issues:
        status = "partial" if presentation or args.status == "partial" else "failed"
        result["status"] = status
        result["uncertainty"] = list(dict.fromkeys(result.get("uncertainty", []) + contract_issues))
    result["contract_compliance"] = {"status": "fail" if contract_issues else "pass", "issues": contract_issues, "fields": compliance}
    result["critical_failures"] = list(dict.fromkeys(critical_failures + contract_issues))
    result["delivery_snapshot"] = {"reviewed_pngs_verified": png_delivery_records}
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
