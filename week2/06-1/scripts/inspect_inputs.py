#!/usr/bin/env python3
"""Inventory the actual task inputs and preserve the raw output contract."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from common import first_value, load_json, safe_case_id, sha256_file, walk_values, write_json


def resolve_candidate(raw: str, input_dir: Path) -> Path | None:
    expanded = os.path.expandvars(os.path.expanduser(raw))
    candidate = Path(expanded)
    options = [candidate] if candidate.is_absolute() else [input_dir / candidate, Path("/input") / candidate, candidate]
    for option in options:
        try:
            if option.is_file():
                return option.resolve()
        except OSError:
            continue
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--resources", action="append", default=[], help="Optional environment/resources.yaml path; repeatable")
    args = parser.parse_args()
    input_dir = Path(args.input_dir).resolve()
    work_dir = Path(args.work_dir).resolve()
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    if not case_path.is_file():
        raise FileNotFoundError(f"Required input is missing: {case_path}")
    case = load_json(case_path)
    case_id = first_value(case, ["case_id", "id"])
    if not isinstance(case_id, (str, int)) or not str(case_id).strip():
        raise ValueError("case.json must contain a non-empty case_id")
    safe_case_id(case_id)
    task_text = task_path.read_text(encoding="utf-8-sig") if task_path.is_file() else ""
    if not task_text:
        print("WARNING: /input/task.md is missing or empty", file=sys.stderr)

    work_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(case_path, work_dir / "case.json")
    if task_path.is_file():
        shutil.copy2(task_path, work_dir / "task.md")

    referenced: dict[str, dict] = {}
    for key_path, value in walk_values(case):
        if not isinstance(value, str) or not value.strip():
            continue
        resolved = resolve_candidate(value, input_dir)
        if resolved is None:
            continue
        lowered = key_path.lower()
        extension = resolved.suffix.lower()
        role = "referenced-input"
        if extension in {".pptx", ".potx"}:
            if "template" in lowered:
                role = "template"
            elif any(term in lowered for term in ("start", "existing", "source_deck", "input_deck", "deck_path")):
                role = "starting-deck"
            else:
                role = "unresolved-presentation"
        elif extension == ".pdf":
            role = "paper-or-reference-pdf"
        elif extension in {".csv", ".tsv", ".xlsx", ".xls", ".json", ".jsonl"}:
            role = "research-data"
        referenced[str(resolved)] = {"path": str(resolved), "case_field": key_path, "role": role}

    inventory = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        resolved = str(path.resolve())
        record = referenced.get(resolved, {"path": resolved, "case_field": None, "role": "discovered-input"})
        record.update({
            "relative_path": str(path.relative_to(input_dir)),
            "extension": path.suffix.lower(),
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })
        inventory.append(record)
    for resolved, record in referenced.items():
        if not any(item["path"] == resolved for item in inventory):
            path = Path(resolved)
            extra = dict(record)
            extra.update({
                "relative_path": None,
                "extension": path.suffix.lower(),
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            })
            inventory.append(extra)

    resource_paths = [Path(item) for item in args.resources]
    resource_paths += [input_dir.parent / "environment" / "resources.yaml", Path("/app/environment/resources.yaml"), Path("/app/work/environment/resources.yaml")]
    found_resources = []
    for path in resource_paths:
        if path.is_file() and str(path.resolve()) not in {str(item["path"]) for item in found_resources}:
            resource_record = {"path": str(path.resolve()), "sha256": sha256_file(path)}
            found_resources.append(resource_record)
            shutil.copy2(path, work_dir / "resources.yaml")

    mode_value = str(first_value(case, ["task_type", "mode", "operation"], "")).lower()
    if "edit" in mode_value or "adapt" in mode_value:
        mode = "edit-adapt"
    elif "build" in mode_value or "scratch" in mode_value:
        mode = "build-from-scratch"
    else:
        mode = "unresolved"
    raw_limit = first_value(case, ["max_slides", "slide_limit", "max_pages", "page_limit", "slide_count"])
    count_mode_hint = "maximum"
    if isinstance(raw_limit, dict):
        explicit_mode = raw_limit.get("mode", raw_limit.get("type"))
        count_mode_hint = "exact" if explicit_mode == "exact" or "exact" in raw_limit or raw_limit.get("min") == raw_limit.get("max") else "maximum"
        limit = raw_limit.get("exact", raw_limit.get("max", raw_limit.get("maximum", raw_limit.get("value"))))
    else:
        limit = raw_limit
        count_mode_hint = "exact" if isinstance(case, dict) and "slide_count" in case else "maximum"
    output_contract = case.get("output_contract", {}) if isinstance(case, dict) else {}
    snapshot = {
        "schema_version": "1.1",
        "case_id": str(case_id),
        "safe_case_id": safe_case_id(case_id),
        "input_dir": str(input_dir),
        "task_path": str(task_path),
        "task_text_sha256": sha256_file(task_path) if task_path.is_file() else None,
        "mode_hint": mode,
        "slide_limit_hint": limit if isinstance(limit, int) else None,
        "slide_count_rule_hint": {"mode": count_mode_hint, "value": limit, "hint_only": True} if isinstance(limit, int) else None,
        "output_contract_original": output_contract,
        "referenced_and_discovered_files": inventory,
        "resource_manifests": found_resources,
        "resolution_required": [
            "Read task.md and the complete case.json; do not rely on these heuristic hints when they conflict.",
            "Open every unresolved presentation to distinguish its role from actual structure and task instructions.",
            "Read the available resources.yaml before selecting parser, OCR, renderer, or font commands."
        ],
    }
    write_json(work_dir / "input_inventory.json", snapshot)
    print(json.dumps({"status": "success", "case_id": str(case_id), "files": len(inventory), "mode_hint": mode, "output": str(work_dir / "input_inventory.json")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
