#!/usr/bin/env python3
"""Close result.json against the actual case.json output_contract.

The caller supplies a payload containing real values and paths. This script does
not invent values: missing contract fields, missing artifacts, or an unsupported
success status cause a nonzero exit. Explicit nulls are allowed only for partial
or failed deliveries and must be explained in uncertainty.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from decklib import read_json, write_json

REQUIRED_RESULT_FIELDS = (
    "case_id", "status", "artifacts", "outline", "deck_plan", "evidence_map",
    "export_check", "change_log", "version", "uncertainty", "reproducibility", "sources",
)


def contract_fields(contract):
    """Return ordered original field names for common contract representations."""
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                names.append(item["name"])
        return names
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"].keys())
    fields = contract.get("fields")
    if isinstance(fields, dict):
        return list(fields.keys())
    if isinstance(fields, list):
        return contract_fields(fields)
    metadata = {"$schema", "title", "description", "type", "required", "additionalProperties"}
    return [key for key in contract if key not in metadata]


def collect_artifact_paths(value, prefix="artifacts"):
    found = []
    if isinstance(value, str):
        found.append((prefix, value))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(collect_artifact_paths(item, f"{prefix}[{index}]"))
    elif isinstance(value, dict):
        for key, item in value.items():
            found.extend(collect_artifact_paths(item, f"{prefix}.{key}"))
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--payload", required=True)
    parser.add_argument("--export-check", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    case = read_json(args.case)
    payload = read_json(args.payload)
    export = read_json(args.export_check)
    errors = []
    if not isinstance(payload, dict):
        errors.append("payload must be a JSON object")
        payload = {}
    case_id = case.get("case_id") or case.get("id")
    if not case_id:
        errors.append("case.json has no case_id/id")
    if payload.get("case_id") != case_id:
        errors.append(f"payload.case_id must equal {case_id!r}")
    for field in REQUIRED_RESULT_FIELDS:
        if field not in payload:
            errors.append(f"missing mandatory result field: {field}")
    status = payload.get("status")
    if status not in {"success", "partial", "failed"}:
        errors.append("status must be success/partial/failed")
    names = contract_fields(case.get("output_contract", {}))
    if not names and case.get("output_contract") not in (None, {}, []):
        errors.append("could not interpret output_contract; inspect it rather than guessing")
    for name in names:
        if name not in payload:
            errors.append(f"missing original output_contract field: {name}")
    uncertainty = payload.get("uncertainty")
    if not isinstance(uncertainty, list):
        errors.append("uncertainty must be an array (use [] only when justified)")
        uncertainty = []
    if status == "success":
        if export.get("overall_status") != "pass":
            errors.append("success requires export_check.overall_status=pass")
        for name in names:
            if payload.get(name) is None:
                errors.append(f"success cannot leave contract field {name!r} null")
    else:
        null_fields = [name for name in names if payload.get(name) is None]
        if null_fields and not uncertainty:
            errors.append(f"null contract fields need an uncertainty explanation: {null_fields}")
    for label, path in collect_artifact_paths(payload.get("artifacts")):
        if not Path(path).is_file():
            errors.append(f"artifact does not exist: {label}={path}")
    for field in ("outline", "deck_plan", "evidence_map", "export_check", "change_log", "reproducibility"):
        value = payload.get(field)
        if isinstance(value, str) and value and not Path(value).is_file():
            errors.append(f"{field} path does not exist: {value}")
    sources = payload.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty array of actual input/source files")
    elif status == "success":
        for source in sources:
            if isinstance(source, str) and not Path(source).is_file():
                errors.append(f"source file does not exist: {source}")
    if export.get("case_id") != case_id:
        errors.append("export_check.case_id does not match case.json")
    if payload.get("version") != export.get("version"):
        errors.append("result version differs from export_check version")
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 2
    result = dict(payload)
    # Keep the exact contract available for audit without replacing its top-level fields.
    result["output_contract_snapshot"] = case.get("output_contract", {})
    result["change_records"] = result.get("change_records", result.get("change_log"))
    write_json(args.output, result)
    print(f"wrote {args.output} with {len(names)} original output_contract fields; status={status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
