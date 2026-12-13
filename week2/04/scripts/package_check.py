#!/usr/bin/env python3
"""Offline preflight for the UTF-8 text Skill package; never submits anything."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
TEXT_SUFFIXES = {".md", ".py", ".json", ".yaml", ".yml", ".txt", ".svg", ".csv", ".toml", ".sh"}
SECRET_PATTERNS = {
    "playground_api_token": re.compile(r"asp_[A-Za-z0-9]{20,}"),
    "agent_key": re.compile(r"hht_[A-Za-z0-9]{20,}"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
}
PERSONAL_PATH = re.compile("(?:" + "/" + "home" + r"/[^/\s]+/|" + "/" + "Users" + r"/[^/\s]+/|" + "/" + "root" + r"/|[A-Za-z]:\\Users\\[^\\\s]+\\)")
SKIP_PARTS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".pytest_cache"}


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def frontmatter(text: str) -> tuple[dict[str, str], list[str]]:
    errors: list[str] = []
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, ["SKILL.md must begin with YAML frontmatter"]
    try:
        end = next(index for index, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration:
        return {}, ["SKILL.md YAML frontmatter is not closed"]
    values: dict[str, str] = {}
    current: str | None = None
    for line in lines[1:end]:
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s*(.*))?$", line)
        if match:
            current = match.group(1)
            values[current] = (match.group(2) or "").strip().strip("'\"")
        elif current and (line.startswith(" ") or line.startswith("\t")):
            values[current] += " " + line.strip()
        elif line.strip() and not line.lstrip().startswith("#"):
            errors.append(f"unsupported frontmatter line: {line}")
    for key in ("name", "description"):
        if not values.get(key):
            errors.append(f"frontmatter missing non-empty {key}")
    if values.get("name") and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", values["name"]):
        errors.append("frontmatter name must use lowercase hyphenated form")
    return values, errors


def markdown_targets(root: Path, path: Path, text: str) -> list[str]:
    errors: list[str] = []
    for target in re.findall(r"(?<!!)\[[^\]]*\]\(([^)]+)\)", text):
        target = target.strip().split("#", 1)[0]
        if not target or re.match(r"^[a-z]+://", target) or target.startswith(("mailto:", "/")):
            continue
        target = target.strip("<>").split(":", 1)[0] if re.match(r"^[^:]+:\d+$", target) else target.strip("<>")
        resolved = (path.parent / target).resolve()
        try:
            resolved.relative_to(root.resolve())
        except ValueError:
            errors.append(f"{path.relative_to(root)} link escapes package: {target}")
            continue
        if not resolved.exists():
            errors.append(f"{path.relative_to(root)} has missing relative link: {target}")
    return errors


def run(root: Path, stage: str) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    records: list[dict[str, Any]] = []
    if not root.is_dir():
        return {"status": "invalid", "errors": [f"not a directory: {root}"], "warnings": []}
    paths = sorted(path for path in root.rglob("*") if not any(part in SKIP_PARTS for part in path.parts))
    files = [path for path in paths if path.is_file() or path.is_symlink()]
    github = root / "GITHUB_URL.txt"
    if stage == "main" and github.exists():
        errors.append("main-stage package must not contain GITHUB_URL.txt")
    if stage == "final":
        if not github.is_file():
            errors.append("final package is missing GITHUB_URL.txt")
        else:
            lines = github.read_text(encoding="utf-8").splitlines()
            if not lines or not re.fullmatch(r"https://github\.com/[^\s]+", lines[0]):
                errors.append("GITHUB_URL.txt first line must be an HTTPS GitHub URL")
            if len(lines) > 2 or any(not line.strip() for line in lines):
                errors.append("GITHUB_URL.txt accepts one URL line and at most one non-empty relative path")
            if len(lines) == 2:
                relative = Path(lines[1])
                if relative.is_absolute() or ".." in relative.parts or not (root / relative).exists():
                    errors.append("GITHUB_URL.txt second line must name an existing relative file or directory inside the package")
    if not (root / "SKILL.md").is_file():
        errors.append("missing SKILL.md")
    if not (root / "SUBMISSION.md").is_file():
        errors.append("missing SUBMISSION.md required by the contestant's delivery plan")
    if len(files) > MAX_FILES:
        errors.append(f"file count {len(files)} exceeds {MAX_FILES}")
    total = 0
    for path in files:
        relative = str(path.relative_to(root))
        record: dict[str, Any] = {"path": relative}
        if path.is_symlink():
            errors.append(f"symbolic link forbidden: {relative}")
            record["error"] = "symlink"
            records.append(record)
            continue
        size = path.stat().st_size
        total += size
        record.update({"bytes": size, "sha256": digest(path)})
        if size > MAX_FILE_BYTES:
            errors.append(f"file exceeds 500 KB: {relative}")
        if path.suffix.lower() not in TEXT_SUFFIXES:
            errors.append(f"extension is not approved UTF-8 text: {relative}")
        try:
            data = path.read_bytes()
            if b"\x00" in data:
                raise UnicodeError("NUL byte indicates binary content")
            text = data.decode("utf-8")
        except (UnicodeError, OSError) as exc:
            errors.append(f"not valid UTF-8 text: {relative}: {exc}")
            records.append(record)
            continue
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                errors.append(f"possible credential ({label}) in {relative}")
        if PERSONAL_PATH.search(text):
            errors.append(f"personal absolute path in {relative}")
        if path.suffix.lower() == ".py":
            try:
                compile(text, relative, "exec")
            except SyntaxError as exc:
                errors.append(f"Python syntax error in {relative}: {exc}")
        if path.suffix.lower() == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"JSON syntax error in {relative}: {exc}")
        if path.suffix.lower() == ".md":
            errors.extend(markdown_targets(root, path, text))
        records.append(record)
    if total > MAX_TOTAL_BYTES:
        errors.append(f"total size {total} exceeds 2 MB")
    skill = root / "SKILL.md"
    metadata: dict[str, str] = {}
    if skill.is_file() and not skill.is_symlink():
        metadata, metadata_errors = frontmatter(skill.read_text(encoding="utf-8"))
        errors.extend(metadata_errors)
    if not any(record["path"].startswith("examples/") for record in records):
        errors.append("missing clearly labelled synthetic example under examples/")
    return {
        "status": "valid" if not errors else "invalid",
        "stage": stage,
        "root": str(root),
        "frontmatter": metadata,
        "file_count": len(files),
        "total_bytes": total,
        "limits": {"files": MAX_FILES, "single_file_bytes": MAX_FILE_BYTES, "total_bytes": MAX_TOTAL_BYTES},
        "files": records,
        "errors": errors,
        "warnings": warnings,
        "github_url_status": "pending" if stage == "main" else "checked_format_only",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--stage", choices=("main", "final"), default="main")
    parser.add_argument("--report", type=Path, help="write JSON report outside the package")
    args = parser.parse_args()
    report = run(args.root, args.stage)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        if args.report.resolve().is_relative_to(args.root.resolve()):
            parser.error("--report must be outside the package")
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if report["status"] == "valid" else 2


if __name__ == "__main__":
    raise SystemExit(main())
