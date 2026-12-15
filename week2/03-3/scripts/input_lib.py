#!/usr/bin/env python3
"""Hash actual declared inputs without interpreting their scientific content."""
from pathlib import Path

from diagram_lib import case_id, file_sha256, load_json


def _declared_paths(case):
    paths = []

    def add(value, role):
        if isinstance(value, str) and value.strip():
            paths.append((value, role))

    add(case.get("task_path") or "task.md", "task")
    for key in ("materials", "inputs", "files", "sources"):
        value = case.get(key, [])
        if isinstance(value, dict):
            value = [value]
        if not isinstance(value, list):
            continue
        for item in value:
            if isinstance(item, str):
                add(item, key)
            elif isinstance(item, dict):
                for field in ("path", "file", "relative_path"):
                    add(item.get(field), key)
    return paths


def build_input_manifest(case_path, base_dir=None):
    case_path = Path(case_path).resolve()
    case = load_json(case_path)
    base = Path(base_dir).resolve() if base_dir else case_path.parent
    requested = [("__case__", "case")] + _declared_paths(case)
    seen = set()
    records = []
    for raw, role in requested:
        if raw == "__case__":
            target = case_path
            display = case_path.name
        else:
            candidate = Path(raw)
            target = candidate if candidate.is_absolute() else base / candidate
            alternate = base.parent / candidate
            if not candidate.is_absolute() and not target.exists() and alternate.exists():
                target = alternate
            display = raw
        key = (str(target), role)
        if key in seen:
            continue
        seen.add(key)
        record = {"requested_path": display, "role": role, "status": "pending"}
        try:
            resolved = target.resolve()
            resolved.relative_to(base)
            record["path"] = str(resolved.relative_to(base))
            if not resolved.is_file():
                record["status"] = "missing"
                record["error"] = "Declared input is not a regular readable file"
            else:
                record.update({"status": "present", "bytes": resolved.stat().st_size, "sha256": file_sha256(resolved)})
        except (OSError, ValueError) as exc:
            record["status"] = "outside_base" if isinstance(exc, ValueError) else "error"
            record["error"] = str(exc)
        records.append(record)
    counts = {status: sum(r["status"] == status for r in records) for status in ("present", "missing", "outside_base", "error")}
    return {
        "schema_version": "sourcebound-input-manifest/v1",
        "case_id": case_id(case), "base_dir": str(base), "files": records,
        "summary": {"total": len(records), **counts, "complete": counts["present"] == len(records)},
    }
