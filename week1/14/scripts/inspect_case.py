#!/usr/bin/env python3
"""Inventory the real runtime case without guessing its schema.

Usage: python3 inspect_case.py --input /input --work /app/work
Writes case-plan.json and prints a short summary. Standard library only.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

CONTRACT_KEYS = {"output_contract", "outputContract", "required_fields", "requiredFields"}


def walk_key(obj, names, path="$"):
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            here = path + "." + str(key)
            if key in names:
                found.append({"path": here, "value": value})
            found.extend(walk_key(value, names, here))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            found.extend(walk_key(value, names, path + "[%d]" % i))
    return found


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input", type=Path)
    ap.add_argument("--work", default="/app/work", type=Path)
    args = ap.parse_args()
    root = args.input.resolve()
    case_path = root / "case.json"
    task_path = root / "task.md"
    if not case_path.is_file():
        print("ERROR: missing real input: %s" % case_path, file=sys.stderr)
        return 2
    try:
        case = json.loads(case_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print("ERROR: invalid case.json: %s" % exc, file=sys.stderr)
        return 2

    case_id = case.get("case_id") or case.get("caseId") or case.get("id")
    contracts = walk_key(case, CONTRACT_KEYS)
    materials = []
    if root.is_dir():
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            if path in (case_path, task_path):
                continue
            try:
                materials.append({
                    "path": str(path),
                    "suffix": path.suffix.lower(),
                    "bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })
            except OSError as exc:
                materials.append({"path": str(path), "error": str(exc)})

    plan = {
        "case_id": case_id,
        "case_path": str(case_path),
        "task_path": str(task_path) if task_path.is_file() else None,
        "task_text": task_path.read_text(encoding="utf-8") if task_path.is_file() else None,
        "output_contract_occurrences": contracts,
        "materials": materials,
        "warnings": [],
    }
    if not case_id:
        plan["warnings"].append("case_id not found; inspect case.json manually")
    if not task_path.is_file():
        plan["warnings"].append("task.md is missing")
    if not contracts:
        plan["warnings"].append("no output_contract key found; read task.md and case.json manually")
    if not materials:
        plan["warnings"].append("no material files found under /input")

    args.work.mkdir(parents=True, exist_ok=True)
    out = args.work / "case-plan.json"
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "case_id": case_id,
        "materials": len(materials),
        "output_contract_occurrences": len(contracts),
        "warnings": plan["warnings"],
        "plan": str(out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
