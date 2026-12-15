#!/usr/bin/env python3
"""Validate the challenge's Skill resource limits and optional GitHub file."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--require-github", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    errors, warnings = [], []
    if not root.is_dir():
        errors.append(f"Not a directory: {root}")
        files = []
    else:
        files = sorted(x for x in root.rglob("*") if x.is_file() or x.is_symlink())
    symlinks = [str(x.relative_to(root)) for x in files if x.is_symlink()]
    if symlinks:
        errors.append(f"Symlinks are forbidden: {symlinks}")
    regular = [x for x in files if x.is_file() and not x.is_symlink()]
    if len(regular) > 50:
        errors.append(f"Too many files: {len(regular)} > 50")
    for path in regular:
        rel = path.relative_to(root)
        size = path.stat().st_size
        if size > 500_000:
            errors.append(f"File exceeds 500KB: {rel} ({size})")
        try:
            path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"Non-UTF-8 Skill resource: {rel}")
    total = sum(x.stat().st_size for x in regular)
    if total > 2_000_000:
        errors.append(f"Total resources exceed 2MB: {total}")
    skill = root / "SKILL.md"
    if not skill.is_file():
        errors.append("Missing root SKILL.md")
    else:
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---\n") or "\n---\n" not in text[4:]:
            errors.append("SKILL.md lacks YAML frontmatter delimiters")
        frontmatter = text.split("---", 2)[1] if text.startswith("---") else ""
        for key in ("name", "description"):
            if not re.search(rf"(?m)^{key}:\s*\S+", frontmatter):
                errors.append(f"Missing frontmatter key: {key}")
    github = root / "GITHUB_URL.txt"
    if args.require_github:
        if not github.is_file():
            errors.append("Final submission requires root GITHUB_URL.txt")
        else:
            lines = github.read_text(encoding="utf-8").splitlines()
            if not lines or not re.match(r"^https://github\.com/[^\s]+", lines[0]):
                errors.append("GITHUB_URL.txt first line must be a GitHub HTTPS URL")
            if len(lines) > 1 and lines[1] and (lines[1].startswith("/") or ".." in Path(lines[1]).parts):
                errors.append("GITHUB_URL.txt second line must be a safe relative path")
    elif not github.exists():
        warnings.append("Pre-GitHub package: GITHUB_URL.txt is intentionally not populated")
    report = {
        "schema_version": "skill-resource-validation/v1",
        "root": str(root),
        "mode": "final" if args.require_github else "pre_github",
        "file_count": len(regular),
        "total_bytes": total,
        "limits": {"max_files": 50, "max_bytes_per_file": 500_000, "max_total_bytes": 2_000_000, "symlinks_allowed": False},
        "status": "pass" if not errors else "fail",
        "errors": errors,
        "warnings": warnings,
        "files": [{"path": str(x.relative_to(root)), "bytes": x.stat().st_size} for x in regular],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else f"{report['status']}: {len(regular)} files, {total} bytes; errors={errors}; warnings={warnings}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

