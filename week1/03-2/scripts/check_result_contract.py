#!/usr/bin/env python3
"""Independently validate result.json against case.json and delivered artifacts.

Exit 0: structurally valid (warnings allowed). Exit 2: contract violation.
Exit 3: unreadable or invalid input. This checks structure, not translation quality.
"""
import argparse
import json
import os
import sys


def contract_fields(contract):
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if name:
                    fields.append(str(name))
        return fields
    if not isinstance(contract, dict):
        return []
    for key in ("properties", "fields"):
        value = contract.get(key)
        if isinstance(value, dict):
            return [str(name) for name in value]
        if isinstance(value, list):
            return contract_fields(value)
    required = contract.get("required")
    if isinstance(required, list) and all(isinstance(item, str) for item in required):
        return list(required)
    metadata = {"description", "title", "type", "additionalProperties", "$schema"}
    return [str(key) for key in contract if key not in metadata]


def artifact_paths(artifacts):
    if isinstance(artifacts, list):
        return [item for item in artifacts if isinstance(item, str)]
    if isinstance(artifacts, dict):
        return [item for item in artifacts.values() if isinstance(item, str)]
    return []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--check-files", action="store_true")
    args = parser.parse_args()
    try:
        with open(args.case, encoding="utf-8") as handle:
            case = json.load(handle)
        with open(args.result, encoding="utf-8") as handle:
            result = json.load(handle)
        if not isinstance(case, dict) or not isinstance(result, dict):
            raise ValueError("case.json and result.json roots must be objects")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: cannot read inputs: {exc}", file=sys.stderr)
        return 3

    errors, warnings = [], []
    expected_case_id = case.get("case_id") or case.get("id")
    if expected_case_id and result.get("case_id") != expected_case_id:
        errors.append(f"case_id mismatch: expected {expected_case_id!r}, got {result.get('case_id')!r}")
    status = result.get("status")
    if status not in {"success", "success_with_warnings", "partial", "failed", "unable", "refused"}:
        errors.append(f"invalid or missing status: {status!r}")
    for field in ("sources", "evidence", "uncertainty", "change_records", "artifacts"):
        if field not in result:
            errors.append(f"missing common field: {field}")

    fields = contract_fields(case.get("output_contract") or {})
    mirror = result.get("output_contract")
    for field in fields:
        if field not in result:
            errors.append(f"output_contract field absent at top level: {field}")
        elif result[field] is None and field != "status_reason":
            errors.append(f"output_contract field is null: {field}")
        if isinstance(mirror, dict) and field in mirror and field in result and mirror[field] != result[field]:
            errors.append(f"top-level and nested output_contract values differ: {field}")

    translation = result.get("translation")
    if not isinstance(translation, dict) or not isinstance(translation.get("segments"), list):
        errors.append("translation.segments must be an array")
        segments = []
    else:
        segments = translation["segments"]
    if status == "success" and not segments:
        errors.append("success result has no translated segments")
    seen_unit_ids = set()
    seen_source_ids = set()
    for index, segment in enumerate(segments):
        if not isinstance(segment, dict):
            errors.append(f"segment {index} is not an object")
            continue
        sid = segment.get("seg_id")
        if not sid:
            errors.append(f"segment {index} lacks seg_id")
        elif sid in seen_unit_ids:
            errors.append(f"duplicate translation seg_id: {sid}")
        seen_unit_ids.add(sid)
        source_ids = segment.get("source_ids") or ([sid] if sid else [])
        for source_id in source_ids:
            if source_id in seen_source_ids:
                errors.append(f"duplicate source alignment: {source_id}")
            seen_source_ids.add(source_id)
        if not segment.get("src"):
            errors.append(f"segment {sid or index} has empty src")
        if status == "success" and not segment.get("tgt"):
            errors.append(f"success result contains untranslated segment: {sid or index}")
        verification = segment.get("verification")
        if not isinstance(verification, dict):
            warnings.append(f"segment {sid or index} has no verification map")
        elif status == "success" and any(value not in ("ok", "na", None) for value in verification.values()):
            errors.append(f"success result contains verification warning: {sid or index}")

    report = result.get("verification_report") or {}
    review = report.get("needs_human_review") or []
    if status == "success" and review:
        errors.append(f"success result has {len(review)} unresolved human-review items")
    summary = report.get("summary") or {}
    if "segments_translated" in summary and summary["segments_translated"] > summary.get("segments_total", 0):
        errors.append("segments_translated exceeds segments_total")

    if args.check_files:
        result_dir = os.path.dirname(os.path.abspath(args.result))
        for path in artifact_paths(result.get("artifacts")):
            candidate = path if os.path.isabs(path) else os.path.join(result_dir, path)
            if not os.path.isfile(candidate):
                errors.append(f"artifact missing: {path}")
        if not artifact_paths(result.get("artifacts")):
            warnings.append("no artifact paths declared")

    print(json.dumps({
        "valid": not errors, "case_id": result.get("case_id"), "status": status,
        "contract_fields": fields, "segments": len(segments),
        "errors": errors, "warnings": warnings,
        "note": "Structural validation only; it does not prove translation quality.",
    }, ensure_ascii=False, indent=2))
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
