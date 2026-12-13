#!/usr/bin/env python3
"""Check the contest Skill package limits without creating cache files."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SECRET = re.compile(r"asp_[0-9a-fA-F]{20,}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--require-github", action="store_true")
    args = parser.parse_args()
    root = args.root
    problems = []
    files = []
    total = 0
    if not root.is_dir():
        print("ERROR: submission folder is missing", file=sys.stderr)
        return 1
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            problems.append(f"symlink is forbidden: {relative}")
        elif path.is_file():
            files.append(path)
            size = path.stat().st_size
            total += size
            if size > 500 * 1024:
                problems.append(f"file exceeds 500 KiB: {relative}")
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                problems.append(f"cache file is forbidden: {relative}")
            if path.name.startswith(".env") or path.suffix in {".pem", ".key"}:
                problems.append(f"credential/environment file is forbidden: {relative}")
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                problems.append(f"resource is not UTF-8 text: {relative}")
                continue
            if SECRET.search(content):
                problems.append(f"possible access token in resource: {relative}")
            if path.suffix == ".py":
                try:
                    ast.parse(content, filename=relative)
                except SyntaxError as exc:
                    problems.append(f"Python syntax error in {relative}: {exc}")
            if path.suffix == ".json":
                try:
                    json.loads(content)
                except json.JSONDecodeError as exc:
                    problems.append(f"JSON syntax error in {relative}: {exc}")
    if len(files) > 50:
        problems.append(f"resource count {len(files)} exceeds 50")
    if total > 2 * 1024 * 1024:
        problems.append(f"resource size {total} exceeds 2 MiB")
    skill = root / "SKILL.md"
    if not skill.is_file():
        problems.append("SKILL.md is missing")
    else:
        lines = skill.read_text(encoding="utf-8").splitlines()
        if not lines or lines[0] != "---":
            problems.append("SKILL.md must start with YAML frontmatter")
        else:
            try:
                end = lines[1:].index("---") + 1
                fields = {}
                for line in lines[1:end]:
                    if ":" in line:
                        key, value = line.split(":", 1)
                        fields[key.strip()] = value.strip()
                if set(fields) != {"name", "description"}:
                    problems.append("frontmatter must contain only name and description")
                if not NAME.match(fields.get("name", "")) or len(fields.get("name", "")) > 64:
                    problems.append("Skill name must be lowercase kebab-case, at most 64 characters")
                if not fields.get("description"):
                    problems.append("Skill description is missing")
            except ValueError:
                problems.append("YAML frontmatter is not closed")
    github = root / "GITHUB_URL.txt"
    if args.require_github:
        if not github.is_file():
            problems.append("GITHUB_URL.txt is required for final submission")
        else:
            lines = github.read_text(encoding="utf-8").splitlines()
            if not lines or not re.match(r"^https://github\.com/[^\s]+", lines[0]):
                problems.append("GITHUB_URL.txt first line must be a real public GitHub HTTPS URL")
            if len(lines) > 1 and lines[1].strip():
                target = root / lines[1].strip()
                if not target.is_file():
                    problems.append("GITHUB_URL.txt second line does not resolve to a submitted file")
    report = {"status": "passed" if not problems else "failed", "files": len(files), "bytes": total,
              "limits": {"files": 50, "bytes": 2 * 1024 * 1024, "single_file_bytes": 500 * 1024},
              "github_url_required": args.require_github, "problems": problems}
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
