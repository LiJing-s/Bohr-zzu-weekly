#!/usr/bin/env python3
"""Initialize an honest partial result.json and validate it against output_contract."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

BASE_FIELDS = {
    "status": "partial", "artifacts": [], "sources": [], "uncertainties": [],
    "change_records": [], "export_checks": {}, "input_checksums": [], "errors": [],
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def case_id(case: dict) -> str:
    value = case.get("case_id", case.get("id"))
    if not isinstance(value, (str, int)) or not str(value).strip():
        raise ValueError("case.json must contain a non-empty case_id or id")
    return str(value)


def field_schemas(contract: object) -> dict[str, dict]:
    if isinstance(contract, list):
        result = {}
        for item in contract:
            if isinstance(item, str) and item:
                result[item] = {}
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                result[item["name"]] = item
        return result
    if not isinstance(contract, dict):
        return {}
    if isinstance(contract.get("properties"), dict):
        return {str(k): (v if isinstance(v, dict) else {}) for k, v in contract["properties"].items()}
    fields = contract.get("fields")
    if fields is not None:
        return field_schemas(fields)
    if contract and all(isinstance(v, (str, dict)) for v in contract.values()):
        return {str(k): (v if isinstance(v, dict) else {"type": v}) for k, v in contract.items()}
    return {}


def initial_value(schema: dict) -> object:
    if "const" in schema:
        return schema["const"]
    if "default" in schema:
        return schema["default"]
    if isinstance(schema.get("properties"), dict):
        return {key: initial_value(value if isinstance(value, dict) else {})
                for key, value in schema["properties"].items()}
    kind = schema.get("type")
    if kind == "array" or schema.get("items") is not None:
        return []
    if kind == "object":
        return {}
    return None


def merge_contract(result: dict, contract: object, identifier: str) -> None:
    for key, schema in field_schemas(contract).items():
        result[key] = initial_value(schema) if key not in result else result[key]
    result["case_id"] = identifier
    result["status"] = "partial"


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_artifact(item: object, output_root: Path, errors: list[str]) -> str | None:
    if isinstance(item, str):
        relative, expected_hash = item, None
    elif isinstance(item, dict):
        relative, expected_hash = item.get("path"), item.get("sha256")
    else:
        errors.append("artifact entries must be paths or objects with path")
        return None
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        errors.append(f"invalid output-relative artifact path: {relative!r}")
        return None
    target = (output_root / relative).resolve()
    try:
        target.relative_to(output_root.resolve())
    except ValueError:
        errors.append(f"artifact escapes output root: {relative}")
        return None
    if not target.is_file() or target.stat().st_size == 0:
        errors.append(f"artifact missing or empty: {relative}")
        return relative
    if expected_hash is not None:
        if not isinstance(expected_hash, str) or not re.match(r"^[0-9a-f]{64}$", expected_hash):
            errors.append(f"artifact sha256 must be lowercase SHA-256: {relative}")
        elif sha256(target) != expected_hash:
            errors.append(f"artifact sha256 mismatch: {relative}")
    suffix = target.suffix.lower()
    try:
        if suffix == ".svg":
            root = ET.parse(target).getroot()
            if root.tag.rsplit("}", 1)[-1] != "svg":
                errors.append(f"invalid SVG root: {relative}")
        elif suffix == ".png" and target.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            errors.append(f"invalid PNG magic: {relative}")
        elif suffix == ".pdf" and not target.read_bytes().startswith(b"%PDF-"):
            errors.append(f"invalid PDF magic: {relative}")
    except Exception as exc:
        errors.append(f"artifact cannot be parsed {relative}: {exc}")
    return relative


def validate_result(result: dict, case: dict, contract: object, output_root: Path) -> list[str]:
    errors = []
    identifier = case_id(case)
    if result.get("case_id") != identifier:
        errors.append(f"case_id must equal {identifier!r}")
    for key in field_schemas(contract):
        if key not in result:
            errors.append(f"output_contract field missing: {key}")
    for key in BASE_FIELDS:
        if key not in result:
            errors.append(f"required provenance field missing: {key}")
    status = result.get("status")
    if status not in {"partial", "failed", "complete", "success"}:
        errors.append("status must be partial, failed, complete, or success")
    artifacts = result.get("artifacts")
    paths = []
    if not isinstance(artifacts, list):
        errors.append("artifacts must be an array")
    else:
        for item in artifacts:
            path = validate_artifact(item, output_root, errors)
            if path:
                paths.append(path.lower())
    sources = result.get("sources")
    if not isinstance(sources, list):
        errors.append("sources must be an array")
    else:
        for index, source in enumerate(sources):
            if not isinstance(source, dict) or not all(isinstance(source.get(k), str) and source[k].strip() for k in ("file", "locator")):
                errors.append(f"sources[{index}] requires non-empty file and locator")
    if status in {"complete", "success"}:
        if not sources:
            errors.append("complete result requires source records")
        for suffix in (".svg", ".png", ".pdf"):
            if not any(path.endswith(suffix) for path in paths):
                errors.append(f"complete result requires a verified {suffix} artifact")
        if result.get("uncertainties"):
            errors.append("complete result still declares uncertainties; resolve them or use partial")
        if result.get("errors"):
            errors.append("complete result still declares errors; resolve them or use partial")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    init = subparsers.add_parser("init", help="write a partial result before generation")
    init.add_argument("--case", required=True, type=Path)
    init.add_argument("--contract", type=Path, help="JSON output_contract; defaults to case.output_contract")
    init.add_argument("--out", required=True, type=Path)
    init.add_argument("--force", action="store_true")
    check = subparsers.add_parser("validate", help="validate fields, case_id, status, paths and hashes")
    check.add_argument("--case", required=True, type=Path)
    check.add_argument("--contract", type=Path)
    check.add_argument("--result", required=True, type=Path)
    check.add_argument("--output-root", required=True, type=Path)
    check.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        case = load_json(args.case)
        if not isinstance(case, dict):
            raise ValueError("case.json root must be an object")
        contract = load_json(args.contract) if args.contract else case.get("output_contract")
        protected = {args.case.resolve()}
        if args.contract:
            protected.add(args.contract.resolve())
        if args.command == "init":
            if args.out.resolve() in protected:
                raise ValueError("refusing to overwrite case or contract input")
            if args.out.exists() and not args.force:
                raise FileExistsError(f"refusing to overwrite {args.out}; use --force")
            result = dict(BASE_FIELDS)
            result["case_id"] = case_id(case)
            if contract is None:
                result["uncertainties"] = ["output_contract was not found; original contract fields could not be initialized"]
                result["errors"] = ["output_contract_missing"]
                write_json(args.out, result)
                print(json.dumps({"status": "partial", "error": "output_contract_missing", "result": str(args.out)}, ensure_ascii=False), file=sys.stderr)
                return 2
            merge_contract(result, contract, case_id(case))
            write_json(args.out, result)
            print(json.dumps({"status": "partial", "result": str(args.out), "contract_fields": sorted(field_schemas(contract))}, ensure_ascii=False))
            return 0
        result = load_json(args.result)
        if args.report and args.report.resolve() in protected | {args.result.resolve()}:
            raise ValueError("refusing to overwrite case, contract, or result with validation report")
        if not isinstance(result, dict):
            raise ValueError("result.json root must be an object")
        errors = validate_result(result, case, contract, args.output_root)
        if contract is None:
            errors.append("output_contract is unavailable; contract completeness cannot be verified")
        report = {"status": "failed" if errors else "success", "case_id": case_id(case),
                  "result_status": result.get("status"), "errors": errors,
                  "contract_fields_checked": sorted(field_schemas(contract))}
        if args.report:
            write_json(args.report, report)
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr if errors else sys.stdout)
        return 1 if errors else 0
    except Exception as exc:
        report = {"status": "failed", "errors": [f"{type(exc).__name__}: {exc}"]}
        if args.command == "validate" and args.report:
            write_json(args.report, report)
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
