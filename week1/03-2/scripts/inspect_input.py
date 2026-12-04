#!/usr/bin/env python3
"""Inspect a Harbor input directory and optionally save a partial result skeleton.

Reads case.json and task.md, recursively lists source materials, and writes
case_manifest.json under --work. With --output, writes result.json once without
overwriting an existing result. No network access or answer generation.
"""
import argparse
import json
import os
import sys


def read_text(path):
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as handle:
                return handle.read()
        except UnicodeDecodeError:
            continue
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", errors="replace")


def is_pdf(path):
    if path.lower().endswith(".pdf"):
        return True
    try:
        with open(path, "rb") as handle:
            return handle.read(5) == b"%PDF-"
    except OSError:
        return False


def contract_fields(contract):
    """Return declared field names without assuming one contract schema."""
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


def write_skeleton(path, case_id, contract, reason):
    if os.path.exists(path):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fields = contract_fields(contract)
    result = {
        "case_id": case_id,
        "status": "partial",
        "status_reason": reason,
        "sources": [],
        "evidence": [],
        "uncertainty": [],
        "change_records": [],
        "artifacts": [],
        "translation": {"segments": []},
        "output_contract": {field: None for field in fields},
    }
    for field in fields:
        result.setdefault(field, None)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", help="optional output directory for an early result.json skeleton")
    args = parser.parse_args()

    if not os.path.isdir(args.input):
        print(f"ERROR: input dir not found: {args.input}", file=sys.stderr)
        return 2
    os.makedirs(args.work, exist_ok=True)

    case_path = os.path.join(args.input, "case.json")
    task_path = os.path.join(args.input, "task.md")
    case = {}
    warnings = []
    if not os.path.isfile(case_path):
        warnings.append("case.json missing")
    else:
        try:
            case = json.loads(read_text(case_path))
            if not isinstance(case, dict):
                raise ValueError("case.json root must be an object")
        except (json.JSONDecodeError, ValueError) as exc:
            warnings.append(f"could not parse case.json: {exc}")
            case = {}
    if not os.path.isfile(task_path):
        warnings.append("task.md missing")

    case_id = case.get("case_id") or case.get("id")
    contract = case.get("output_contract") or {}
    task_md = read_text(task_path) if os.path.isfile(task_path) else ""
    files = []
    for directory, subdirs, names in os.walk(args.input):
        subdirs[:] = sorted(d for d in subdirs if not d.startswith("."))
        for name in sorted(names):
            path = os.path.join(directory, name)
            if not os.path.isfile(path):
                continue
            rel = os.path.relpath(path, args.input)
            if rel in ("case.json", "task.md"):
                continue
            files.append({
                "name": rel,
                "path": path,
                "type": "pdf" if is_pdf(path) else "other",
                "size": os.path.getsize(path),
            })

    language_direction = case.get("language_direction")
    if not language_direction:
        source = case.get("source_language") or case.get("source")
        target = case.get("target_language") or case.get("target")
        if isinstance(source, str) and isinstance(target, str) and source and target:
            language_direction = f"{source}2{target}"
    manifest = {
        "case_id": case_id,
        "output_contract": contract,
        "output_contract_fields": contract_fields(contract),
        "language_direction": language_direction,
        "scope": case.get("scope"),
        "input_dir": args.input,
        "task_md_path": task_path,
        "task_md_preview": task_md[:4000],
        "files": files,
        "pdf_files": [item["path"] for item in files if item["type"] == "pdf"],
        "non_pdf_files": [item["path"] for item in files if item["type"] != "pdf"],
        "warnings": warnings,
    }
    manifest_path = os.path.join(args.work, "case_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)

    skeleton_created = False
    result_path = None
    if args.output:
        result_path = os.path.join(args.output, "result.json")
        skeleton_created = write_skeleton(
            result_path, case_id, contract,
            "输入已检查，翻译尚未完成；保留此部分结果以便人工接管。",
        )

    print(json.dumps({
        "case_id": case_id,
        "output_contract_fields": manifest["output_contract_fields"],
        "pdf_files": manifest["pdf_files"],
        "non_pdf_files": manifest["non_pdf_files"],
        "warnings": warnings,
        "manifest": manifest_path,
        "result_skeleton": result_path if skeleton_created else None,
        "existing_result_preserved": bool(result_path and not skeleton_created and os.path.exists(result_path)),
    }, ensure_ascii=False, indent=2))
    return 1 if warnings else 0


if __name__ == "__main__":
    sys.exit(main())
