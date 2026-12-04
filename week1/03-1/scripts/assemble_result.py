#!/usr/bin/env python3
"""Assemble an honest result skeleton or final result from actual case fields."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from check_result import ALLOWED_STATUSES, SUCCESS_STATUSES, contract_fields, read_json, write_json

KNOWN_ARTIFACTS = {
    "bilingual.md",
    "bilingual.json",
    "glossary.csv",
    "validation_report.json",
    "result_validation.json",
}
RUNTIME_FIELDS = {
    "case_id",
    "status",
    "status_reason",
    "sources",
    "uncertainty",
    "change_records",
    "warning_resolutions",
    "artifacts",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fill every actual contract field; missing values remain null and force partial status."
    )
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument(
        "--values",
        default="",
        help="Optional JSON object containing real answers and runtime evidence",
    )
    parser.add_argument("--output", default="/app/output/result.json")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        case = read_json(Path(args.case))
        if not isinstance(case, dict):
            raise ValueError("case.json must contain an object")
        values: dict[str, object] = {}
        if args.values:
            loaded_values = read_json(Path(args.values))
            if not isinstance(loaded_values, dict):
                raise ValueError("--values must contain a JSON object")
            values = loaded_values
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: cannot read assembly inputs: {exc}", file=sys.stderr)
        return 2

    case_id = case.get("case_id", case.get("id"))
    if case_id is None:
        print("error: case.json has neither case_id nor id", file=sys.stderr)
        return 2
    if "case_id" in values and values["case_id"] != case_id:
        print("error: values.case_id does not match case.json", file=sys.stderr)
        return 2

    fields, contract_warnings = contract_fields(case.get("output_contract"))
    result = dict(values)
    result["case_id"] = case_id
    missing_fields = [
        name for name in fields if name not in result and name not in RUNTIME_FIELDS
    ]
    for name in missing_fields:
        result[name] = None

    status = result.get("status", "partial")
    if not isinstance(status, str) or status not in ALLOWED_STATUSES:
        print(f"error: unsupported status {status!r}", file=sys.stderr)
        return 2
    uncertainty = result.get("uncertainty", [])
    if not isinstance(uncertainty, list) or not all(isinstance(item, str) for item in uncertainty):
        print("error: uncertainty must be an array of strings", file=sys.stderr)
        return 2
    uncertainty = list(uncertainty)
    if missing_fields:
        uncertainty.append(
            "Output contract fields not yet supplied: " + ", ".join(missing_fields)
        )
        if status in SUCCESS_STATUSES:
            status = "partial"
    result["status"] = status
    result["uncertainty"] = uncertainty
    result.setdefault("status_reason", "Incomplete contract fields remain" if missing_fields else "")
    result.setdefault("sources", [])
    result.setdefault("change_records", [])
    result.setdefault("warning_resolutions", [])

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if "artifacts" not in result:
        result["artifacts"] = sorted(
            path.name
            for path in output_path.parent.iterdir()
            if path.is_file() and path.name in KNOWN_ARTIFACTS
        )
    write_json(output_path, result)
    summary = {
        "status": status,
        "case_id": case_id,
        "contract_fields": fields,
        "missing_contract_fields_filled_with_null": missing_fields,
        "contract_warnings": contract_warnings,
        "output": str(output_path.resolve()),
        "note": "Null fields are explicit incomplete placeholders, not answers.",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
