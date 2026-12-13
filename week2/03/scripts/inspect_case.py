#!/usr/bin/env python3
"""Inventory actual case inputs and preserve the discovered output_contract."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    case = json.loads(args.case.read_text(encoding="utf-8"))
    files = []
    for path in sorted(args.input_root.rglob("*")):
        if path.is_symlink():
            files.append({"path": str(path.relative_to(args.input_root)), "status": "symlink_not_followed"})
        elif path.is_file():
            files.append({"path": str(path.relative_to(args.input_root)), "bytes": path.stat().st_size,
                          "sha256": digest(path)})
    contract = find_contract(case)
    inventory = {
        "case_id": case.get("case_id", case.get("id")) if isinstance(case, dict) else None,
        "input_files": files,
        "output_contract_path": contract[0] if contract else None,
        "output_contract": contract[1] if contract else None,
        "status": "complete" if contract else "partial",
        "warnings": [] if contract else ["output_contract was not found; inspect case.json manually before writing result.json"],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(inventory, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": inventory["status"], "files": len(files), "output": str(args.out)}, ensure_ascii=False))
    return 0 if contract else 2


if __name__ == "__main__":
    raise SystemExit(main())
