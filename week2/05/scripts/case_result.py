#!/usr/bin/env python3
"""Initialize and validate result.json against the case's actual output_contract.

The contract parser accepts common explicit field-list mappings but deliberately
fails on unknown shapes instead of inventing official fields. Synthetic contracts
must be identified as such in their case JSON and never treated as platform truth.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Any


class ContractError(RuntimeError):
    pass


COMPLETE = {"complete", "completed", "success", "ok"}
PARTIAL = {"partial", "failed", "failure", "error"}


def load(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ContractError(f"File not found: {path}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"Expected UTF-8 JSON object: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError(f"Top-level JSON must be an object: {path}")
    return value


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False, mode="w", encoding="utf-8") as handle:
        temporary = Path(handle.name)
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def case_id(case: dict[str, Any]) -> str:
    for key in ("case_id", "id"):
        value = case.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value)
    raise ContractError("case.json contains no non-empty case_id or id; do not invent one")


def fields_from_list(items: list[Any], context: str) -> dict[str, dict[str, Any]]:
    fields: dict[str, dict[str, Any]] = {}
    for index, item in enumerate(items):
        if isinstance(item, str) and item.strip():
            fields[item] = {}
        elif isinstance(item, dict):
            name = item.get("name", item.get("key", item.get("field")))
            if not isinstance(name, str) or not name.strip():
                raise ContractError(f"{context}[{index}] lacks a field name")
            fields[name] = dict(item)
        else:
            raise ContractError(f"Unsupported {context}[{index}] shape")
    return fields


def explicit_fields(contract: Any, context: str = "output_contract") -> dict[str, dict[str, Any]]:
    """Read only explicit field declarations; arbitrary mappings are ambiguous."""
    if isinstance(contract, list):
        return fields_from_list(contract, context)
    if not isinstance(contract, dict):
        raise ContractError(f"{context} must be an object or an array")
    for key in ("fields", "required_fields", "result_fields"):
        if key in contract:
            value = contract[key]
            if isinstance(value, list):
                return fields_from_list(value, f"{context}.{key}")
            if isinstance(value, dict) and all(isinstance(name, str) for name in value):
                return {name: dict(descriptor) if isinstance(descriptor, dict) else {"type": descriptor}
                        for name, descriptor in value.items()}
            raise ContractError(f"Unsupported {context}.{key} shape")
    for key in ("result.json", "result_json", "result"):
        if key in contract:
            return explicit_fields(contract[key], f"{context}.{key}")
    # A JSON-Schema-like object with explicit properties is unambiguous.
    if isinstance(contract.get("properties"), dict):
        properties = contract["properties"]
        required = set(contract.get("required", properties.keys()))
        return {name: {**(dict(descriptor) if isinstance(descriptor, dict) else {"type": descriptor}),
                       "contract_required": name in required}
                for name, descriptor in properties.items()}
    raise ContractError(
        f"{context} has no explicit fields/properties declaration. Inspect the original case contract and extend the parser only for that evidenced shape; no fields were guessed."
    )


def output_contract(case: dict[str, Any]) -> Any:
    if "output_contract" not in case:
        raise ContractError("case.json has no output_contract; the instance contract is unavailable")
    return case["output_contract"]


def default_value(descriptor: dict[str, Any]) -> Any:
    # Only a contract-provided default is evidence. Everything else remains null.
    return descriptor.get("default")


def command_init(args: argparse.Namespace) -> int:
    case_path, result_path = Path(args.case), Path(args.result)
    if result_path.exists() and not args.overwrite:
        raise ContractError(f"Refusing to overwrite an existing result without --overwrite: {result_path}")
    case = load(case_path)
    identifier = case_id(case)
    result: dict[str, Any] = {
        "case_id": identifier,
        "status": "partial",
        "sources": [],
        "uncertainties": ["Initialization precedes figure generation; required evidence and artifacts have not yet been recorded."],
        "change_records": [],
    }
    report: dict[str, Any] = {"case_id": identifier, "status": "partial", "synthetic_case": bool(case.get("synthetic", False))}
    try:
        fields = explicit_fields(output_contract(case))
    except ContractError as exc:
        if args.require_contract:
            raise
        report["contract_warning"] = str(exc)
        report["initialized_fields"] = list(result)
    else:
        for name, descriptor in fields.items():
            result[name] = default_value(descriptor)
        result["case_id"] = identifier
        if "status" in fields:
            result["status"] = "partial"
        if "sources" in fields:
            result["sources"] = []
        if any(name in fields for name in ("uncertainty", "uncertainties")):
            key = "uncertainties" if "uncertainties" in fields else "uncertainty"
            result[key] = ["Initialization precedes figure generation; required evidence and artifacts have not yet been recorded."]
        if "change_records" in fields:
            result["change_records"] = []
        report["initialized_fields"] = list(result)
    atomic_json(result_path, result)
    print(json.dumps({"status": "partial", "result": str(result_path), **report}, ensure_ascii=False))
    return 0


def path_values(value: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Collect values only under path/file/artifact-like keys."""
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            name = f"{prefix}.{key}" if prefix else key
            if key.lower() in {"source", "sources", "evidence", "provenance"}:
                # Source file locators denote inputs, not generated output artifacts.
                continue
            if isinstance(child, str) and re.search(r"(?:^|_)(?:path|paths|file|files|artifact|artifacts|svg|png|pdf)(?:$|_)", key, re.I):
                found.append((name, child))
            else:
                found.extend(path_values(child, name))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(path_values(child, f"{prefix}[{index}]"))
    return found


def validate_result(case: dict[str, Any], result: dict[str, Any], output_root: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    identifier = case_id(case)
    if result.get("case_id") != identifier:
        errors.append(f"case_id must equal {identifier!r}")
    fields = explicit_fields(output_contract(case))
    missing = [name for name in fields if name not in result]
    if missing:
        errors.append(f"Missing original output_contract fields: {missing}")
    status = result.get("status")
    if not isinstance(status, str) or status.lower() not in COMPLETE | PARTIAL:
        errors.append("status must be an honest partial/failed or complete/success value")
        status_text = "unknown"
    else:
        status_text = status.lower()
    for name, descriptor in fields.items():
        if name not in result:
            continue
        value = result[name]
        declared_type = descriptor.get("type")
        if declared_type and value is not None:
            type_map = {"string": str, "number": (int, float), "integer": int, "boolean": bool,
                        "object": dict, "array": list}
            expected = type_map.get(declared_type)
            if expected and not isinstance(value, expected):
                errors.append(f"Field {name} does not match contract type {declared_type}")
        if status_text in COMPLETE and "default" not in descriptor and value is None:
            errors.append(f"Complete result leaves field {name} null")
    root = output_root.resolve()
    checked_paths: list[dict[str, Any]] = []
    for name, text in path_values(result):
        candidate = Path(text)
        resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
        exists = resolved.is_file()
        try:
            resolved.relative_to(root)
            inside = True
        except ValueError:
            inside = False
        checked_paths.append({"field": name, "value": text, "inside_output_root": inside, "exists_file": exists})
        if not inside:
            errors.append(f"Path field {name} points outside output root")
        if status_text in COMPLETE and not exists:
            errors.append(f"Complete result path field {name} does not identify an existing file")
        elif not exists:
            warnings.append(f"Partial result path field {name} is not an existing file")
    if status_text in PARTIAL:
        uncertainty = result.get("uncertainties", result.get("uncertainty"))
        if not uncertainty:
            errors.append("Partial/failed result must state its uncertainties or unfinished verification")
    return {"status": "pass" if not errors else "fail", "case_id": identifier,
            "synthetic_case": bool(case.get("synthetic", False)), "result_status": status,
            "original_contract_fields": sorted(fields), "missing_fields": missing,
            "checked_paths": checked_paths, "errors": errors, "warnings": warnings,
            "scope": "Contract shape, case_id, declared primitive types and referenced paths; not scientific correctness"}


def command_check(args: argparse.Namespace) -> int:
    report = validate_result(load(Path(args.case)), load(Path(args.result)), Path(args.output_root))
    if args.report:
        report_path = Path(args.report)
        if report_path.exists() and not args.overwrite:
            raise ContractError(f"Refusing to overwrite report without --overwrite: {report_path}")
        atomic_json(report_path, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(description=__doc__)
    commands = main.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="write an early honest partial result before figure work")
    init.add_argument("--case", required=True)
    init.add_argument("--result", required=True)
    init.add_argument("--overwrite", action="store_true")
    init.add_argument("--require-contract", action="store_true", help="fail instead of initializing when the contract shape is unsupported")
    init.set_defaults(func=command_init)
    check = commands.add_parser("check", help="validate all explicitly declared contract fields and output paths")
    check.add_argument("--case", required=True)
    check.add_argument("--result", required=True)
    check.add_argument("--output-root", required=True)
    check.add_argument("--report")
    check.add_argument("--overwrite", action="store_true")
    check.set_defaults(func=command_check)
    return main


def main() -> int:
    args = parser().parse_args()
    try:
        return args.func(args)
    except (ContractError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
