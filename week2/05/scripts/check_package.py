#!/usr/bin/env python3
"""Validate this challenge's UTF-8 text Skill package without network access."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
BINARY_SUFFIXES = {".pdf", ".docx", ".pptx", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".gz", ".tgz", ".pyc"}
CACHE_NAMES = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".pytest_cache"}
SENSITIVE_NAMES = re.compile(r"(?:^|/)(?:\.env(?:\.|$)|credentials(?:\.|$)|secrets?(?:\.|$)|id_rsa|\.npmrc$|\.ssh/)", re.I)
SECRET_VALUES = [
    re.compile(r"\basp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\b(?:api[_-]?key|access[_-]?key|password|token)\s*[:=]\s*['\"]?[A-Za-z0-9_./+\-]{16,}", re.I),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]
PERSONAL_PATHS = re.compile(r"(?:/home/[A-Za-z0-9_.-]+/|/Users/[A-Za-z0-9_.-]+/|/r(?:oo)t/|/bohr[-]workspace/|[A-Za-z]:\\Users\\)")
REFERENCE = re.compile(r"(?<![\w/])((?:scripts|references|assets)/[A-Za-z0-9_.@+=%/-]+)")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def frontmatter(text: str) -> tuple[dict[str, str], list[str]]:
    lines = text.splitlines()
    errors: list[str] = []
    if not lines or lines[0] != "---":
        return {}, ["SKILL.md must begin with YAML frontmatter"]
    end = next((index for index, line in enumerate(lines[1:], 1) if line == "---"), None)
    if end is None:
        return {}, ["SKILL.md frontmatter has no closing ---"]
    fields: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        match = re.fullmatch(r"([A-Za-z_-]+):\s*(.*)", line)
        if not match:
            errors.append(f"Unsupported frontmatter line: {line}")
            continue
        key, value = match.groups()
        if key in fields:
            errors.append(f"Duplicate frontmatter key: {key}")
        fields[key] = value.strip().strip("'\"")
    return fields, errors


def run(root: Path, final: bool) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    files: list[dict[str, Any]] = []
    if not root.is_dir():
        return {"status": "fail", "errors": [f"Not a directory: {root}"]}
    all_paths = sorted(root.rglob("*"))
    for path in all_paths:
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            errors.append(f"Symlink forbidden: {relative}")
        if any(part in CACHE_NAMES for part in path.relative_to(root).parts):
            errors.append(f"Cache/VCS directory forbidden: {relative}")
        if not path.is_file() or path.is_symlink():
            continue
        size = path.stat().st_size
        files.append({"path": relative, "bytes": size, "sha256": sha256(path)})
        if path.suffix.lower() in BINARY_SUFFIXES:
            errors.append(f"Binary file forbidden in text package: {relative}")
        if size > MAX_FILE_BYTES:
            errors.append(f"File exceeds 500 KiB: {relative}")
        if SENSITIVE_NAMES.search(relative):
            errors.append(f"Potential credential file: {relative}")
        data = path.read_bytes()
        if b"\x00" in data:
            errors.append(f"NUL byte/non-text content: {relative}")
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"Not UTF-8: {relative}")
            continue
        if text.startswith("\ufeff"):
            errors.append(f"UTF-8 BOM is not accepted: {relative}")
        for pattern in SECRET_VALUES:
            if pattern.search(text):
                errors.append(f"Potential embedded secret: {relative}")
        if PERSONAL_PATHS.search(text):
            errors.append(f"Personal absolute path found: {relative}")
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=relative)
            except SyntaxError as exc:
                errors.append(f"Python syntax error in {relative}: {exc}")
        if path.suffix in {".md", ".py", ".json"}:
            for match in REFERENCE.finditer(text):
                reference = match.group(1).rstrip(".,;:)")
                if not (root / reference).is_file():
                    errors.append(f"Unresolved relative reference in {relative}: {reference}")
    if len(files) > MAX_FILES:
        errors.append(f"Too many files: {len(files)} > {MAX_FILES}")
    total = sum(item["bytes"] for item in files)
    if total > MAX_TOTAL_BYTES:
        errors.append(f"Package exceeds 2 MiB: {total}")
    for required in ("SKILL.md", "SUBMISSION.md"):
        if not (root / required).is_file():
            errors.append(f"Missing required root file: {required}")
    skill = root / "SKILL.md"
    if skill.is_file():
        try:
            fields, fm_errors = frontmatter(skill.read_text(encoding="utf-8"))
            errors.extend(fm_errors)
            if set(fields) != {"name", "description"}:
                errors.append("SKILL.md frontmatter must contain only name and description")
            if not KEBAB.fullmatch(fields.get("name", "")) or len(fields.get("name", "")) > 64:
                errors.append("Skill name must be lowercase kebab-case, at most 64 characters")
            if fields.get("name") != root.name:
                errors.append("Skill name must equal the submission directory name")
            if len(fields.get("description", "")) < 40:
                errors.append("Skill description is too short to define triggers and a nearby non-trigger")
        except UnicodeDecodeError:
            pass
    github = root / "GITHUB_URL.txt"
    if github.is_file():
        text = github.read_text(encoding="utf-8")
        lines = text.splitlines()
        if not 1 <= len(lines) <= 2:
            errors.append("GITHUB_URL.txt must contain one URL line and at most one relative-path line")
        elif not re.fullmatch(r"https://github\.com/[^\s]+", lines[0]):
            errors.append("GITHUB_URL.txt first line must be a concrete HTTPS GitHub URL")
        if len(lines) == 2 and (Path(lines[1]).is_absolute() or ".." in Path(lines[1]).parts):
            errors.append("GITHUB_URL.txt second line must be a safe relative path")
        if any(re.search(r"placeholder|example\.com|your[-_ ]?(?:name|repo)|TODO", line, re.I) for line in lines):
            errors.append("GITHUB_URL.txt contains a placeholder")
    elif final:
        errors.append("Final package requires GITHUB_URL.txt")
    else:
        warnings.append("GITHUB_URL.txt is intentionally absent: this is not a final complete package")
    return {"status": "pass" if not errors else "fail", "mode": "final" if final else "main-package",
            "file_count": len(files), "total_bytes": total, "files": files,
            "github_url_present": github.is_file(), "final_package_ready": not errors and github.is_file(),
            "errors": errors, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root")
    parser.add_argument("--final", action="store_true", help="require a real GITHUB_URL.txt")
    parser.add_argument("--report")
    args = parser.parse_args()
    report = run(Path(args.root), args.final)
    if args.report:
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
