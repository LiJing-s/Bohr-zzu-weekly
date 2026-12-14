#!/usr/bin/env python3
"""Close result.json against the actual case.json output_contract.

Success requires non-empty values, real artifacts, matching deck/PDF/plan hashes,
complete previews, a passing export/reproducibility report and a hash-bound
visual review. Partial/failed results may contain explained null contract fields.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

from decklib import read_json, sha256_file, write_json

REQUIRED_RESULT_FIELDS = (
    "case_id", "status", "artifacts", "outline", "deck_plan", "evidence_map", "build_report",
    "export_check", "change_log", "version", "uncertainty", "reproducibility", "sources",
    "run_log", "visual_review", "gold_standard",
)
PATH_FIELDS = ("outline", "deck_plan", "evidence_map", "build_report", "export_check", "change_log", "reproducibility", "run_log", "visual_review", "gold_standard")


def contract_entries(contract):
    if isinstance(contract, list):
        entries = []
        for item in contract:
            if isinstance(item, str):
                entries.append((item, {}))
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                entries.append((item["name"], item))
        return entries
    if not isinstance(contract, dict):
        return []
    if isinstance(contract.get("properties"), dict):
        return list(contract["properties"].items())
    fields = contract.get("fields")
    if isinstance(fields, dict):
        return [(name, spec if isinstance(spec, dict) else {}) for name, spec in fields.items()]
    if isinstance(fields, list):
        return contract_entries(fields)
    metadata = {"$schema", "title", "description", "type", "required", "additionalProperties"}
    return [(key, value if isinstance(value, dict) else {}) for key, value in contract.items() if key not in metadata]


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


def _type_matches(expected, value):
    if isinstance(expected, list):
        return any(_type_matches(item, value) for item in expected)
    mapping = {
        "string": str, "object": dict, "array": list, "number": (int, float),
        "integer": int, "boolean": bool, "path": str, "file": str, "artifact": str,
    }
    if expected == "null":
        return value is None
    python_type = mapping.get(expected)
    if python_type is None:
        return True
    if expected in {"number", "integer"} and isinstance(value, bool):
        return False
    return isinstance(value, python_type)


def validate_contract_value(spec, value, path, success, errors):
    if value is None:
        if success:
            errors.append(f"success cannot leave contract field {path!r} null")
        return
    expected = spec.get("type")
    if expected and not _type_matches(expected, value):
        errors.append(f"contract field {path} has wrong type; expected {expected}")
        return
    if isinstance(value, str) and not value.strip():
        errors.append(f"contract field {path} cannot be empty")
    if isinstance(value, (list, dict)) and not value:
        errors.append(f"contract field {path} cannot be an empty {type(value).__name__}")
    if isinstance(value, str) and spec.get("minLength") and len(value) < spec["minLength"]:
        errors.append(f"contract field {path} is shorter than minLength={spec['minLength']}")
    if isinstance(value, list) and spec.get("minItems") and len(value) < spec["minItems"]:
        errors.append(f"contract field {path} has fewer than minItems={spec['minItems']}")
    if isinstance(value, str) and expected in {"path", "file", "artifact"} and success and not Path(value).is_file():
        errors.append(f"contract path {path} does not exist: {value}")
    if isinstance(value, dict):
        for required in spec.get("required", []):
            if required not in value:
                errors.append(f"contract object {path} misses required key {required!r}")
        properties = spec.get("properties", {})
        if isinstance(properties, dict):
            for key, child in properties.items():
                if key in value and isinstance(child, dict):
                    validate_contract_value(child, value[key], f"{path}.{key}", success, errors)


def _same_path(left, right):
    try:
        return Path(left).resolve() == Path(right).resolve()
    except (TypeError, ValueError):
        return False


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
    success = status == "success"
    entries = contract_entries(case.get("output_contract", {}))
    if not entries and case.get("output_contract") not in (None, {}, []):
        errors.append("could not interpret output_contract; inspect it rather than guessing")
    names = [name for name, _ in entries]
    for name, spec in entries:
        if name not in payload:
            errors.append(f"missing original output_contract field: {name}")
        else:
            validate_contract_value(spec, payload[name], name, success, errors)
    uncertainty = payload.get("uncertainty")
    if not isinstance(uncertainty, list):
        errors.append("uncertainty must be an array (use [] only when justified)")
        uncertainty = []
    if success:
        if export.get("overall_status") != "pass":
            errors.append("success requires export_check.overall_status=pass")
        if export.get("reproducibility", {}).get("status") != "pass":
            errors.append("success requires independent plan and semantic-deck reproducibility=pass")
        for field in ("artifacts", "sources", "outline", "deck_plan", "evidence_map", "build_report", "export_check", "change_log", "reproducibility", "run_log", "visual_review", "gold_standard"):
            if payload.get(field) in (None, "", [], {}):
                errors.append(f"success requires non-empty {field}")
        if not isinstance(payload.get("version"), int) or payload.get("version") < 1:
            errors.append("success version must be a positive integer")
    else:
        null_fields = [name for name in names if payload.get(name) is None]
        if null_fields and not uncertainty:
            errors.append(f"null contract fields need an uncertainty explanation: {null_fields}")
    artifacts = payload.get("artifacts")
    if success and not isinstance(artifacts, dict):
        errors.append("success artifacts must be an object")
    artifact_paths = collect_artifact_paths(artifacts)
    resolved_artifacts = set()
    for label, path in artifact_paths:
        if not path.strip():
            errors.append(f"artifact path is empty: {label}")
            continue
        file_path = Path(path)
        if not file_path.is_file():
            errors.append(f"artifact does not exist: {label}={path}")
        else:
            resolved_artifacts.add(str(file_path.resolve()))
    if success and not artifact_paths:
        errors.append("success artifacts must contain actual file paths")
    for field in PATH_FIELDS:
        value = payload.get(field)
        if success and not isinstance(value, str):
            errors.append(f"success {field} must be a file path")
        elif isinstance(value, str) and value and not Path(value).is_file():
            errors.append(f"{field} path does not exist: {value}")
    sources = payload.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("sources must be a non-empty array of actual input/source files")
    elif success:
        for source in sources:
            if isinstance(source, str) and not Path(source).is_file():
                errors.append(f"source file does not exist: {source}")
    if export.get("case_id") != case_id:
        errors.append("export_check.case_id does not match case.json")
    if payload.get("version") != export.get("version"):
        errors.append("result version differs from export_check version")
    if success:
        deck = export.get("deck")
        pdf = export.get("pdf")
        if not deck or str(Path(deck).resolve()) not in resolved_artifacts:
            errors.append("export deck is not present in artifacts")
        if not pdf or str(Path(pdf).resolve()) not in resolved_artifacts:
            errors.append("export PDF is not present in artifacts")
        if deck:
            try:
                with zipfile.ZipFile(deck) as archive:
                    if "ppt/presentation.xml" not in archive.namelist():
                        errors.append("deck is not a real PPTX package")
            except Exception as exc:
                errors.append(f"deck cannot be opened as PPTX: {exc}")
        if pdf:
            try:
                if Path(pdf).read_bytes()[:5] != b"%PDF-":
                    errors.append("PDF artifact lacks %PDF- header")
            except OSError as exc:
                errors.append(f"PDF cannot be read: {exc}")
        previews = export.get("preview_pages", [])
        if len(previews) != export.get("page_count"):
            errors.append("preview count differs from export page_count")
        for preview in previews:
            if str(Path(preview).resolve()) not in resolved_artifacts:
                errors.append(f"preview is not listed in artifacts: {preview}")
        if isinstance(payload.get("export_check"), str):
            same_export = _same_path(payload["export_check"], args.export_check)
            if not same_export and Path(payload["export_check"]).is_file():
                same_export = sha256_file(payload["export_check"]) == sha256_file(args.export_check)
            if not same_export:
                errors.append("result export_check is not the validated report supplied by --export-check")
        for field, export_key in (
            ("deck_plan", "deck_plan_sha256"), ("evidence_map", "evidence_map_sha256"),
            ("build_report", "build_report_sha256"), ("change_log", "change_log_sha256"),
            ("reproducibility", "reproducibility_sha256"), ("visual_review", "visual_review_sha256"),
            ("gold_standard", "gold_standard_sha256"),
        ):
            value = payload.get(field)
            if not export.get(export_key):
                errors.append(f"export report lacks required {export_key}")
            elif isinstance(value, str) and Path(value).is_file() and sha256_file(value) != export[export_key]:
                errors.append(f"{field} hash differs from {export_key}")
        run_log = payload.get("run_log")
        if isinstance(run_log, str) and Path(run_log).is_file():
            if Path(run_log).stat().st_size == 0:
                errors.append("run_log is empty")
            else:
                log_records = []
                for line_number, line in enumerate(Path(run_log).read_text(encoding="utf-8").splitlines(), 1):
                    if not line.strip():
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError as exc:
                        errors.append(f"run_log line {line_number} is not JSON: {exc}")
                        continue
                    if not isinstance(entry, dict) or not isinstance(entry.get("returncode"), int):
                        errors.append(f"run_log line {line_number} lacks an integer returncode")
                    else:
                        log_records.append(entry)
                if not any(entry.get("case_id") == case_id and entry.get("version") == payload.get("version") and entry.get("returncode") == 0 for entry in log_records):
                    errors.append("run_log has no successful command record for the delivered case/version")
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 2
    result = dict(payload)
    result.setdefault("output_contract_snapshot", case.get("output_contract", {}))
    result.setdefault("change_records", result.get("change_log"))
    write_json(args.output, result)
    print(f"wrote {args.output} with {len(names)} original output_contract fields; status={status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
