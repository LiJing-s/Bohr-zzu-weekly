#!/usr/bin/env python3
"""Check result.json against original case identity, contract fields and artifacts."""

import argparse
import json
from pathlib import Path


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--artifact", action="append", default=[], type=Path)
    parser.add_argument("--report", required=True, type=Path)
    return parser.parse_args()


def field_names(contract):
    """Extract only explicit field declarations; ambiguous contracts remain a warning."""
    if isinstance(contract, list) and all(isinstance(item, str) for item in contract):
        return sorted(set(contract)), False
    if isinstance(contract, dict):
        names = set()
        if isinstance(contract.get("required"), list):
            names.update(item for item in contract["required"] if isinstance(item, str))
        for key in ("properties", "fields"):
            value = contract.get(key)
            if isinstance(value, dict):
                names.update(str(name) for name in value)
            elif isinstance(value, list):
                names.update(item if isinstance(item, str) else item.get("name") for item in value
                             if isinstance(item, str) or isinstance(item, dict) and isinstance(item.get("name"), str))
        if names:
            return sorted(names), False
        metadata_keys = {"description", "version", "title", "type", "additionalProperties", "$schema"}
        candidate_keys = set(contract) - metadata_keys
        if candidate_keys and all(isinstance(contract[key], (str, dict)) for key in candidate_keys):
            return sorted(candidate_keys), False
    return [], True


def main():
    args = parse_args()
    errors, warnings = [], []
    try:
        case = json.loads(args.case.read_text(encoding="utf-8"))
        result = json.loads(args.result.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = {"status": "failed", "errors": [{"code": "unreadable", "message": str(exc)}]}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 1
    if not isinstance(case, dict) or not isinstance(result, dict):
        errors.append({"code": "root_type", "message": "Case and result must both be JSON objects."})
        case, result = {}, {}
    expected_id = case.get("case_id")
    if expected_id is None:
        errors.append({"code": "case_id_missing", "message": "Original case has no case_id."})
    if result.get("case_id") != expected_id:
        errors.append({"code": "case_id_mismatch", "message": f"Expected {expected_id!r}, found {result.get('case_id')!r}."})
    fields, ambiguous = field_names(case.get("output_contract"))
    if ambiguous:
        warnings.append({"code": "contract_ambiguous", "message": "Could not infer contract fields automatically; manual contract verification is required."})
    for field in fields:
        if field not in result:
            errors.append({"code": "contract_field_missing", "field": field})
        elif result[field] is None:
            warnings.append({"code": "contract_field_null", "field": field})
    for key in ("status", "sources", "uncertainties"):
        if key not in result and key not in fields:
            warnings.append({"code": "traceability_field_not_detected", "field": key,
                             "message": "Ensure this information is represented in the original contract fields or supplements."})
    status = result.get("status")
    if isinstance(status, str) and status.lower() in ("failed", "material_missing", "indeterminate", "partial", "in_progress"):
        warnings.append({"code": "not_complete", "message": f"Result status is {status!r}; verify limitations are explicit."})
    artifact_records = []
    for path in args.artifact:
        exists = path.is_file() and path.stat().st_size > 0
        artifact_records.append({"path": str(path), "nonempty_file": exists})
        if not exists:
            errors.append({"code": "artifact_missing", "path": str(path)})
    report = {
        "schema_version": "1.0",
        "case_id": expected_id,
        "result_case_id": result.get("case_id"),
        "contract_fields": fields,
        "status": "failed" if errors else "passed_with_warnings" if warnings else "passed",
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifact_records,
        "scope": "Identity/schema/reference checks only; not a scientific, rendering or scoring certification."
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "errors": len(errors), "warnings": len(warnings),
                      "report": str(args.report)}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

