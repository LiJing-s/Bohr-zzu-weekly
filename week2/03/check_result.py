#!/usr/bin/env python3
"""Validate result.json against the case's discovered output_contract.

Supported contracts: JSON Schema object subsets (properties/required/items),
field lists, and {fields: [...]} records. Unsupported forms fail explicitly.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def find_contract(value: Any, path: str = "$") -> tuple[str, Any] | None:
    if isinstance(value, dict):
        for key, item in value.items():
            current = f"{path}.{key}"
            if key == "output_contract":
                return current, item
            found = find_contract(item, current)
            if found:
                return found
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found = find_contract(item, f"{path}[{index}]")
            if found:
                return found
    return None


def schema_errors(value: Any, schema: Any, path: str = "$") -> list[str]:
    if not isinstance(schema, dict):
        return []
    errors: list[str] = []
    expected = schema.get("type")
    types = expected if isinstance(expected, list) else [expected] if expected else []
    type_map = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    matched = True
    if types:
        matched = False
        for kind in types:
            if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
                matched = True
            elif kind == "integer" and isinstance(value, int) and not isinstance(value, bool):
                matched = True
            elif kind in type_map and isinstance(value, type_map[kind]) and not (kind == "object" and value is None):
                matched = True
        if not matched:
            return [f"{path}: expected type {expected}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value is not in enum")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required field {key!r}")
        for key, child in value.items():
            if key in properties:
                errors.extend(schema_errors(child, properties[key], f"{path}.{key}"))
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            errors.extend(schema_errors(item, schema["items"], f"{path}[{index}]"))
    return errors


def field_contract_schema(contract: Any) -> dict[str, Any] | None:
    if isinstance(contract, list):
        fields = contract
    elif isinstance(contract, dict) and isinstance(contract.get("fields"), list):
        fields = contract["fields"]
    else:
        return None
    properties: dict[str, Any] = {}
    required = []
    for entry in fields:
        if isinstance(entry, str):
            name, child, needed = entry, {}, True
        elif isinstance(entry, dict):
            name = entry.get("name", entry.get("key"))
            child = entry.get("schema", {key: value for key, value in entry.items()
                                         if key in {"type", "properties", "required", "items", "enum"}})
            needed = entry.get("required", True)
        else:
            return None
        if not isinstance(name, str) or not name:
            return None
        properties[name] = child
        if needed:
            required.append(name)
    return {"type": "object", "properties": properties, "required": required}


def normalize_contract(contract: Any) -> dict[str, Any]:
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        contract = contract["schema"]
    if isinstance(contract, dict) and ("properties" in contract or "required" in contract or contract.get("type") == "object"):
        return contract
    converted = field_contract_schema(contract)
    if converted is None:
        raise ValueError("Unsupported output_contract; convert it to explicit JSON Schema before validation")
    return converted


def artifact_path_errors(value: Any, root: Path, path: str = "$", inside_artifacts: bool = False) -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            current = f"{path}.{key}"
            artifact_context = inside_artifacts or key in {
                "artifacts", "outputs", "primary_outputs", "editable_source", "export_artifact"
            }
            direct_artifact = key in {"editable_source", "export_artifact"}
            if artifact_context and (key in {"path", "file_path"} or direct_artifact) and isinstance(item, str) and item:
                candidate = Path(item)
                if candidate.is_absolute() or ".." in candidate.parts:
                    errors.append(f"{current}: artifact paths must be relative and remain under the output directory")
                elif not (root / candidate).is_file():
                    errors.append(f"{current}: referenced artifact does not exist: {item}")
            else:
                errors.extend(artifact_path_errors(item, root, current, artifact_context))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            errors.extend(artifact_path_errors(item, root, f"{path}[{index}]", inside_artifacts))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    errors: list[str] = []
    warnings: list[str] = []
    contract_path = None
    try:
        case = json.loads(args.case.read_text(encoding="utf-8"))
        result = json.loads(args.result.read_text(encoding="utf-8"))
        if not isinstance(result, dict):
            raise ValueError("result.json must contain an object")
        found = find_contract(case)
        if not found:
            raise ValueError("output_contract was not found in case.json")
        contract_path, contract = found
        errors.extend(schema_errors(result, normalize_contract(contract)))
        if "case_id" not in result:
            errors.append("$: missing required runtime field 'case_id'")
        expected_id = case.get("case_id", case.get("id")) if isinstance(case, dict) else None
        if expected_id is not None and result.get("case_id") != expected_id:
            errors.append(f"$.case_id: expected {expected_id!r}, got {result.get('case_id')!r}")
        if not result.get("status"):
            errors.append("$: status must be present and non-empty")
        if not any(key in result for key in ("sources", "source", "evidence")):
            errors.append("$: sources/source/evidence is required")
        if not any(key in result for key in ("uncertainties", "uncertainty")):
            errors.append("$: uncertainties/uncertainty is required (use an empty array when none)")
        if not any(key in result for key in ("change_records", "changes")):
            errors.append("$: change_records/changes is required (use an empty array when none)")
        errors.extend(artifact_path_errors(result, args.output_dir))
        if result.get("status") == "complete" and (result.get("uncertainties") or result.get("uncertainty")):
            warnings.append("complete result contains uncertainties; confirm that they are disclosed rather than unresolved blockers")
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
    report = {"status": "passed" if not errors else "failed", "output_contract_path": contract_path,
              "errors": errors, "warnings": warnings,
              "visual_review": "not performed by this validator"}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
