#!/usr/bin/env python3
"""Inventory supplied case files without interpreting their scientific content."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="/input", type=Path)
    parser.add_argument("--work-dir", default="/app/work", type=Path)
    parser.add_argument("--task", type=Path, help="Defaults to INPUT/task.md or ./task.md")
    return parser.parse_args()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path):
    if not path.is_file():
        return None, f"material_missing: {path}"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"failed: cannot read JSON {path}: {exc}"


def main():
    args = parse_args()
    args.work_dir.mkdir(parents=True, exist_ok=True)
    case_path = args.input_dir / "case.json"
    case, case_error = load_json(case_path)
    task_path = args.task
    if task_path is None:
        candidate = args.input_dir / "task.md"
        task_path = candidate if candidate.is_file() else Path("task.md")

    records = []
    if args.input_dir.exists():
        for path in sorted(p for p in args.input_dir.rglob("*") if p.is_file()):
            try:
                stat = path.stat()
                records.append({
                    "path": str(path),
                    "relative_path": str(path.relative_to(args.input_dir)),
                    "suffix": path.suffix.lower(),
                    "size_bytes": stat.st_size,
                    "sha256": sha256(path),
                })
            except OSError as exc:
                records.append({"path": str(path), "error": str(exc)})
    else:
        case_error = case_error or f"material_missing: {args.input_dir}"

    resource_candidates = [
        args.input_dir / "environment/resources.yaml",
        Path("/app/environment/resources.yaml"),
        Path("/environment/resources.yaml"),
        Path.cwd() / "environment/resources.yaml",
    ]
    resources = next((str(p) for p in resource_candidates if p.is_file()), None)
    output_contract = case.get("output_contract") if isinstance(case, dict) else None
    inventory = {
        "schema_version": "1.0",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "input_dir": str(args.input_dir),
        "case_path": str(case_path),
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "case_error": case_error,
        "task_path": str(task_path),
        "task_exists": task_path.is_file(),
        "output_contract": output_contract,
        "resources_yaml": resources,
        "files": records,
        "interpretation_status": "not_run",
        "note": "Inventory only; scientific correctness and PDF parseability are not certified.",
    }
    destination = args.work_dir / "input_inventory.json"
    destination.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(destination), "case_id": inventory["case_id"],
                      "file_count": len(records), "resources_yaml": resources,
                      "case_error": case_error}, ensure_ascii=False))
    return 1 if case_error else 0


if __name__ == "__main__":
    raise SystemExit(main())

