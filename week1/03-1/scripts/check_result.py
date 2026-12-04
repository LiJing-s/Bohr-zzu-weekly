#!/usr/bin/env python3
"""Check result.json against the actual runtime case contract."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REQUIRED_RUNTIME_FIELDS = ("case_id", "status", "sources", "uncertainty", "change_records")
ALLOWED_STATUSES = {
    "success",
    "complete",
    "success_with_warnings",
    "partial",
    "unable_to_judge",
    "unable",
    "refused",
    "failed",
}
SUCCESS_STATUSES = {"success", "complete", "success_with_warnings"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate required case fields and honest runtime status without scoring."
    )
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--result", default="/app/output/result.json")
    parser.add_argument("--translation-report", default="/app/work/translation_check.json")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report", default="/app/work/result_check.json")
    return parser.parse_args()


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def field_name(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("name", "key", "id", "path"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate:
                return candidate
    return None


def contract_fields(contract: object) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    if contract is None:
        return [], ["case.json has no output_contract; only runtime fields were checked"]
    raw_fields: list[object] = []
    if isinstance(contract, list):
        raw_fields = contract
    elif isinstance(contract, dict):
        container = next(
            (contract[key] for key in ("fields", "output_fields", "outputs") if key in contract),
            None,
        )
        if isinstance(container, list):
            raw_fields = container
        elif isinstance(container, dict):
            raw_fields = list(container)
        elif isinstance(contract.get("properties"), dict):
            raw_fields = list(contract["properties"])
        elif isinstance(contract.get("required"), list):
            raw_fields = contract["required"]
            warnings.append("Only fields explicitly marked required were available in the contract")
        else:
            metadata = {"title", "description", "type", "version", "schema_version"}
            candidate_keys = [key for key in contract if key not in metadata]
            if candidate_keys:
                raw_fields = candidate_keys
            else:
                warnings.append("Unrecognized output_contract shape; inspect it manually")
    else:
        warnings.append("Unrecognized output_contract type; inspect it manually")
    fields: list[str] = []
    for item in raw_fields:
        name = field_name(item)
        if name and name not in fields:
            fields.append(name)
        elif name is None:
            warnings.append(f"Could not determine contract field name from {item!r}")
    return fields, warnings


def main() -> int:
    args = parse_args()
    errors: list[str] = []
    warnings: list[str] = []
    try:
        case = read_json(Path(args.case))
        result = read_json(Path(args.result))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot read case or result: {exc}", file=sys.stderr)
        return 2
    if not isinstance(case, dict) or not isinstance(result, dict):
        print("error: case.json and result.json must contain JSON objects", file=sys.stderr)
        return 2

    expected_case_id = case.get("case_id", case.get("id"))
    if expected_case_id is None:
        errors.append("case.json has neither case_id nor id")
    elif result.get("case_id") != expected_case_id:
        errors.append("result.case_id does not match the actual case identifier")

    fields, contract_warnings = contract_fields(case.get("output_contract"))
    warnings.extend(contract_warnings)
    for name in fields:
        if name not in result:
            errors.append(f"Missing original output_contract field: {name}")
    for name in REQUIRED_RUNTIME_FIELDS:
        if name not in result:
            errors.append(f"Missing runtime field: {name}")

    status = result.get("status")
    if not isinstance(status, str) or status not in ALLOWED_STATUSES:
        errors.append(f"status must be one of {sorted(ALLOWED_STATUSES)}")
        status = None
    sources = result.get("sources")
    if not isinstance(sources, list):
        errors.append("sources must be an array")
    elif status in SUCCESS_STATUSES | {"partial"} and not sources:
        errors.append("successful or partial results must identify their sources")
    uncertainty = result.get("uncertainty")
    if not isinstance(uncertainty, list) or not all(
        isinstance(item, str) for item in uncertainty
    ):
        errors.append("uncertainty must be an array of strings")
    if status in {"partial", "unable_to_judge", "unable", "refused", "failed"} and not uncertainty:
        errors.append(f"status {status!r} requires a stated reason in uncertainty")
    changes = result.get("change_records")
    if not isinstance(changes, list):
        errors.append("change_records must be an array")
    elif not changes:
        warnings.append("change_records is empty")

    translation_report_path = Path(args.translation_report)
    translation_warnings: list[str] = []
    try:
        translation_report = read_json(translation_report_path)
        translation_status = translation_report.get("status")
        raw_translation_warnings = translation_report.get("warnings", [])
        if not isinstance(raw_translation_warnings, list) or not all(
            isinstance(item, str) for item in raw_translation_warnings
        ):
            errors.append("Translation report warnings must be an array of strings")
        else:
            translation_warnings = raw_translation_warnings
        if status in SUCCESS_STATUSES and translation_status not in {"passed", "passed_with_warnings"}:
            errors.append("success is inconsistent with a failed translation validation report")
        if status in SUCCESS_STATUSES and translation_report.get("status_counts", {}).get("missing", 0):
            errors.append("success is inconsistent with missing translation units")
    except (OSError, json.JSONDecodeError, AttributeError) as exc:
        errors.append(f"Cannot read a valid translation report: {exc}")

    warning_resolutions = result.get("warning_resolutions", [])
    if not isinstance(warning_resolutions, list) or not all(
        isinstance(item, str) for item in warning_resolutions
    ):
        errors.append("warning_resolutions must be an array of strings when supplied")
        warning_resolutions = []
    if status in SUCCESS_STATUSES and translation_warnings and not warning_resolutions:
        errors.append("success with translation warnings requires warning_resolutions")

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    for artifact_name in ("bilingual.json", "bilingual.md", "validation_report.json"):
        if not (output_dir / artifact_name).is_file():
            errors.append(f"Missing required output artifact: {artifact_name}")
    artifacts = result.get("artifacts")
    if artifacts is not None:
        if not isinstance(artifacts, list):
            errors.append("artifacts must be an array when supplied")
        else:
            for item in artifacts:
                candidate = item.get("path") if isinstance(item, dict) else item
                if not isinstance(candidate, str):
                    errors.append(f"Invalid artifact entry: {item!r}")
                    continue
                resolved = (output_dir / candidate).resolve()
                if output_dir not in resolved.parents and resolved != output_dir:
                    errors.append(f"Artifact path escapes output directory: {candidate}")
                elif not resolved.is_file():
                    errors.append(f"Declared artifact does not exist: {candidate}")

    report = {
        "schema_version": "result-check/v2",
        "status": "failed" if errors else ("passed_with_warnings" if warnings else "passed"),
        "case_id": expected_case_id,
        "contract_fields_checked": fields,
        "runtime_fields_checked": list(REQUIRED_RUNTIME_FIELDS),
        "translation_warning_count": len(translation_warnings),
        "warning_resolution_count": len(warning_resolutions),
        "errors": errors,
        "warnings": warnings,
        "scope_note": "Schema and status checks do not establish translation quality or scientific correctness.",
    }
    write_json(Path(args.report), report)
    write_json(output_dir / "result_validation.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
