#!/usr/bin/env python3
"""Check final result.json against the real case output_contract.

Recognized forms: JSON-Schema-like required/properties, fields lists/maps,
required/required_fields lists, and dot-separated nested field paths.
Unknown contract syntax exits 2 for manual review instead of claiming success.
"""
import argparse
import json
import sys
from pathlib import Path

CONTRACT_KEYS = {"output_contract", "outputContract", "required_fields", "requiredFields"}


def find_contracts(obj, path="$"):
    out = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            here = path + "." + str(key)
            if key in CONTRACT_KEYS:
                out.append((here, value))
            out.extend(find_contracts(value, here))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            out.extend(find_contracts(value, path + "[%d]" % i))
    return out


def required_from(contract):
    if isinstance(contract, list):
        return [x if isinstance(x, str) else x.get("name") or x.get("key") or x.get("field") for x in contract]
    if not isinstance(contract, dict):
        return None
    for key in ("required", "required_fields", "requiredFields"):
        value = contract.get(key)
        if isinstance(value, list):
            return value
    fields = contract.get("fields") or contract.get("output_fields")
    if isinstance(fields, list):
        out = []
        for field in fields:
            if isinstance(field, str):
                out.append(field)
            elif isinstance(field, dict) and field.get("required", True):
                out.append(field.get("name") or field.get("key") or field.get("field") or field.get("path"))
        return out
    if isinstance(fields, dict):
        return [name for name, spec in fields.items() if not isinstance(spec, dict) or spec.get("required", True)]
    if isinstance(contract.get("properties"), dict):
        return list(contract.get("required", []))
    return None


def present_path(obj, dotted):
    cur = obj
    for part in str(dotted).split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json", type=Path)
    ap.add_argument("--result", default="/app/output/result.json", type=Path)
    args = ap.parse_args()
    try:
        case = json.loads(args.case.read_text(encoding="utf-8"))
        result = json.loads(args.result.read_text(encoding="utf-8"))
    except Exception as exc:
        print("ERROR: cannot read case/result: %s" % exc, file=sys.stderr)
        return 2
    errors = []
    warnings = []
    expected_case = case.get("case_id") or case.get("caseId") or case.get("id")
    if expected_case and result.get("case_id") != expected_case:
        errors.append("case_id differs from case.json")
    if "case_id" not in result:
        errors.append("missing Harbor-required top-level case_id")
    contracts = find_contracts(case)
    if not contracts:
        warnings.append("no output_contract key; manual comparison with task.md remains required")
    for path, contract in contracts:
        required = required_from(contract)
        if required is None or any(not isinstance(x, str) or not x for x in required):
            errors.append("unrecognized output_contract syntax at %s; manual mapping required" % path)
            continue
        for field in required:
            if not present_path(result, field):
                errors.append("missing required output field: %s (contract %s)" % (field, path))
    report = {"contract_occurrences": len(contracts), "errors": errors, "warnings": warnings}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
