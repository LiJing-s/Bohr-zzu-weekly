#!/usr/bin/env python3
"""Check result.json against the actual case output_contract and declared artifact paths."""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

CONTRACT_RESERVED = {
    "type",
    "title",
    "description",
    "required",
    "additionalProperties",
    "properties",
    "$schema",
    "$id",
    "definitions",
    "$defs",
}
LIMIT_FIELDS = ("limitations", "limitation", "uncertainties", "uncertainty", "issues", "errors", "remaining_issues", "notes")
SKIP_PATH_CONTEXTS = {"source", "sources", "provenance", "input", "inputs", "input_files", "source_files", "evidence"}
ARTIFACT_EXTENSIONS = {".svg", ".png", ".pdf"}


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fields_from_sequence(sequence: list[Any]) -> list[str]:
    fields: list[str] = []
    for item in sequence:
        if isinstance(item, str):
            fields.append(item)
        elif isinstance(item, dict):
            name = next((item[key] for key in ("name", "key", "field", "id") if isinstance(item.get(key), str)), None)
            if not name:
                raise ValueError("A contract field object lacks name/key/field/id.")
            fields.append(name)
        else:
            raise ValueError("Contract field lists must contain strings or field objects.")
    return fields


def contract_fields(contract: Any) -> list[str]:
    if isinstance(contract, list):
        fields = fields_from_sequence(contract)
    elif isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            fields = list(contract["properties"].keys())
        elif isinstance(contract.get("fields"), dict):
            fields = list(contract["fields"].keys())
        elif isinstance(contract.get("fields"), list):
            fields = fields_from_sequence(contract["fields"])
        elif isinstance(contract.get("required_fields"), list):
            fields = fields_from_sequence(contract["required_fields"])
        elif isinstance(contract.get("required"), list) and all(isinstance(item, str) for item in contract["required"]):
            fields = list(contract["required"])
        else:
            fields = [key for key in contract if key not in CONTRACT_RESERVED]
            if not fields:
                raise ValueError("No fields could be read from output_contract.")
    else:
        raise ValueError("output_contract must be an object or field list.")
    fields = list(dict.fromkeys(fields))
    if not fields or any(not isinstance(field, str) or not field for field in fields):
        raise ValueError("output_contract contains an empty or invalid field name.")
    return fields


def find_case_id(case: Any) -> str:
    if isinstance(case, dict) and isinstance(case.get("case_id"), str) and case["case_id"].strip():
        return case["case_id"]
    nested = case.get("case") if isinstance(case, dict) else None
    if isinstance(nested, dict) and isinstance(nested.get("case_id"), str) and nested["case_id"].strip():
        return nested["case_id"]
    raise ValueError("case.json does not expose a non-empty case_id; do not substitute a filename or label.")


def collect_artifact_paths(value: Any, contexts: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            lowered = key.lower()
            if lowered in SKIP_PATH_CONTEXTS:
                continue
            next_contexts = contexts + (lowered,)
            if isinstance(child, str) and Path(child).suffix.lower() in ARTIFACT_EXTENSIONS:
                found.append((".".join(next_contexts), child))
            else:
                found.extend(collect_artifact_paths(child, next_contexts))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(collect_artifact_paths(child, contexts + (str(index),)))
    return found


def resolve_output(root: Path, value: str) -> Path:
    path = Path(value)
    resolved = path.resolve() if path.is_absolute() else (root / path).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"Artifact path escapes output root: {value}") from exc
    return resolved


def check_artifact(root: Path, logical_path: str, value: str) -> dict[str, Any]:
    path = resolve_output(root, value)
    result: dict[str, Any] = {"field": logical_path, "declared_path": value, "resolved_path": str(path)}
    if not path.is_file():
        raise ValueError(f"Declared artifact is missing or not a file: {value}")
    size = path.stat().st_size
    if size <= 0:
        raise ValueError(f"Declared artifact is empty: {value}")
    extension = path.suffix.lower()
    if extension == ".png":
        with path.open("rb") as handle:
            if handle.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError(f"PNG magic check failed: {value}")
    elif extension == ".pdf":
        with path.open("rb") as handle:
            if handle.read(5) != b"%PDF-":
                raise ValueError(f"PDF magic check failed: {value}")
    elif extension == ".svg":
        parsed = ET.parse(path)
        if parsed.getroot().tag.rsplit("}", 1)[-1] != "svg":
            raise ValueError(f"SVG root check failed: {value}")
    result.update({"status": "verified", "bytes": size, "format_check": extension or "none"})
    return result


def validate_result(case: Any, result: Any, output_root: Path) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    artifacts: list[dict[str, Any]] = []
    if not isinstance(result, dict):
        raise ValueError("result.json must contain a JSON object.")
    fields = contract_fields(case.get("output_contract") if isinstance(case, dict) else None)
    case_id = find_case_id(case)
    if result.get("case_id") != case_id:
        errors.append({"code": "case_id_mismatch", "message": f"Expected case_id={case_id!r}, got {result.get('case_id')!r}."})
    missing = [field for field in fields if field not in result]
    if missing:
        errors.append({"code": "missing_contract_fields", "message": f"Missing fields: {missing}"})
    extras = sorted(set(result) - set(fields) - {"case_id"})
    if extras:
        warnings.append({"code": "extra_fields", "message": f"Fields not present in contract: {extras}"})
    status = result.get("status")
    if "status" in fields and not isinstance(status, str):
        errors.append({"code": "invalid_status", "message": "status must be text when required by the contract."})
    if status == "partial":
        limits = {field: result.get(field) for field in LIMIT_FIELDS if field in result and result.get(field) not in (None, "", [], {})}
        if not limits:
            errors.append({"code": "partial_without_limits", "message": "A partial result must state its limitations or unresolved issues."})
    for logical_path, value in collect_artifact_paths(result):
        try:
            artifacts.append(check_artifact(output_root, logical_path, value))
        except (OSError, ValueError, ET.ParseError) as exc:
            errors.append({"code": "invalid_artifact", "message": str(exc)})
            artifacts.append({"field": logical_path, "declared_path": value, "status": "failed", "error": str(exc)})
    return {
        "status": "valid" if not errors else "invalid",
        "case_id": case_id,
        "contract_fields": fields,
        "missing_fields": missing,
        "extra_fields": extras,
        "run_status": status,
        "artifacts": artifacts,
        "errors": errors,
        "warnings": warnings,
        "scope": "Contract, path, and file-format checks only; scientific correctness requires source review.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report and args.report.resolve() in {args.case.resolve(), args.result.resolve()}:
        parser.error("--report must not overwrite case or result")
    try:
        case = load_json(args.case)
        result = load_json(args.result)
        report = validate_result(case, result, args.output_root)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        report = {"status": "invalid", "errors": [{"code": "contract_check_failed", "message": str(exc)}], "warnings": []}
    if args.report:
        try:
            write_json(args.report, report)
        except OSError as exc:
            print(f"Cannot write contract report: {exc}", file=sys.stderr)
            return 1
    print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stdout if report["status"] == "valid" else sys.stderr)
    return 0 if report["status"] == "valid" else 2


if __name__ == "__main__":
    raise SystemExit(main())
