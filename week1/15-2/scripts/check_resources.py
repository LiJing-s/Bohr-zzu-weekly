#!/usr/bin/env python3
"""Preflight bundled Skill resources before packaging or submission.

Only conservative, already-used text resource types are accepted:
.md, .json, .py and .txt. Runtime JSONL files under /app/work are not bundled
Skill resources and are therefore outside this check.

Python 3.8+; standard library only. Exit 0 on success, 1 on any violation.
"""

import argparse
import json
import sys
from pathlib import Path

ALLOWED_SUFFIXES = {".md", ".json", ".py", ".txt"}
MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    errors = []
    files = []

    if root.is_symlink() or not root.is_dir():
        print(json.dumps({"status": "error", "errors": [f"invalid Skill root: {root}"]}, ensure_ascii=False))
        return 1

    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"symlink is not allowed: {relative}")
            continue
        if path.is_dir():
            if path.name == "__pycache__":
                errors.append(f"cache directory is not allowed: {relative}/")
            continue
        if not path.is_file():
            errors.append(f"non-regular resource is not allowed: {relative}")
            continue
        files.append(path)
        suffix = path.suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            errors.append(f"unsupported Skill resource type: {relative}")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"resource exceeds 500 KB: {relative} ({size} bytes)")
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append(f"resource is not valid UTF-8: {relative}: {exc}")
            continue
        if suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"invalid JSON resource: {relative}: {exc}")
        elif suffix == ".py":
            try:
                compile(text, relative, "exec")
            except SyntaxError as exc:
                errors.append(f"invalid Python resource: {relative}: {exc}")

    if len(files) > MAX_FILES:
        errors.append(f"too many Skill resources: {len(files)} > {MAX_FILES}")
    total_bytes = sum(path.stat().st_size for path in files)
    if total_bytes > MAX_TOTAL_BYTES:
        errors.append(f"Skill resources exceed 2 MB: {total_bytes} bytes")

    skill = root / "SKILL.md"
    if not skill.is_file():
        errors.append("SKILL.md is missing")
    else:
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---\n") or "\nname:" not in text or "\ndescription:" not in text:
            errors.append("SKILL.md must start with YAML frontmatter containing name and description")

    github_url = root / "GITHUB_URL.txt"
    if github_url.is_file():
        first_line = github_url.read_text(encoding="utf-8").splitlines()[0:1]
        if not first_line or not first_line[0].startswith("https://github.com/"):
            errors.append("GITHUB_URL.txt first line must be an https://github.com/ URL")

    report = {
        "status": "success" if not errors else "error",
        "root": str(root),
        "files": len(files),
        "bytes": total_bytes,
        "allowed_suffixes": sorted(ALLOWED_SUFFIXES),
        "errors": errors,
    }
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
