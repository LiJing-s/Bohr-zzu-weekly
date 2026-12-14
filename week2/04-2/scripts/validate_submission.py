#!/usr/bin/env python3
"""Validate this Skill package against structural and contest resource limits."""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

MAX_FILES = 50
MAX_FILE_BYTES = 500_000
MAX_TOTAL_BYTES = 2_000_000


def parse_frontmatter(text: str) -> tuple[dict[str, str], list[str]]:
    errors: list[str] = []
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, ["SKILL.md must start with YAML frontmatter."]
    try:
        end = next(index for index in range(1, len(lines)) if lines[index].strip() == "---")
    except StopIteration:
        return {}, ["SKILL.md frontmatter is not closed."]
    fields: dict[str, str] = {}
    current: str | None = None
    for line in lines[1:end]:
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s*(.*))?$", line)
        if match:
            current = match.group(1)
            value = match.group(2) or ""
            fields[current] = "" if value in {">", ">-", "|", "|-"} else value.strip().strip('"\'')
        elif current and (line.startswith("  ") or not line.strip()):
            fields[current] = (fields[current] + " " + line.strip()).strip()
        else:
            errors.append(f"Unsupported frontmatter line: {line}")
    if set(fields) != {"name", "description"}:
        errors.append(f"Frontmatter must contain only name and description; found {sorted(fields)}.")
    name = fields.get("name", "")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) >= 64:
        errors.append("Skill name must be lowercase kebab-case and under 64 characters.")
    if len(fields.get("description", "")) < 40:
        errors.append("Description must state concrete trigger contexts and capability.")
    return fields, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--report")
    parser.add_argument("--require-github-url", action="store_true")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    def error(code: str, message: str) -> None:
        errors.append({"code": code, "message": message})

    if not root.is_dir():
        error("root", f"Not a directory: {root}")
    files = sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: str(p)) if root.is_dir() else []
    symlinks = [p for p in root.rglob("*") if p.is_symlink()] if root.is_dir() else []
    for path in symlinks:
        error("symlink", f"Symlinks are prohibited: {path.relative_to(root)}")
    if len(files) > MAX_FILES:
        error("file_count", f"{len(files)} files exceeds {MAX_FILES}.")
    total = 0
    personal_path_pattern = re.compile(r"(?:[A-Za-z]:[\\/]Users[\\/])|" + "|".join(re.escape(value) for value in ("/" + "Users/", "/" + "home/", "/" + "run/csi/", "/" + "bohr-workspace/")))
    for path in files:
        rel = str(path.relative_to(root))
        size = path.stat().st_size
        total += size
        if size > MAX_FILE_BYTES:
            error("file_size", f"{rel} exceeds {MAX_FILE_BYTES} bytes.")
        if any(part in {"__pycache__", ".git", ".pytest_cache", "node_modules"} for part in path.parts) or path.suffix in {".pyc", ".zip"}:
            error("excluded_file", f"Cache, VCS internals, bytecode, or nested archive must not be submitted: {rel}")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            error("encoding", f"Not valid UTF-8 text: {rel}")
            continue
        if re.search(r"asp_[A-Za-z0-9]{20,}|hht_[A-Za-z0-9]{20,}|PLAYGROUND_TOKEN\s*=\s*[^\s<]|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", text):
            error("secret", f"Potential credential material in {rel}")
        if personal_path_pattern.search(text):
            error("personal_path", f"Machine-specific personal path in {rel}")
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=rel)
            except SyntaxError as exc:
                error("python_syntax", f"{rel}: {exc}")
        elif path.suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                error("json_syntax", f"{rel}: {exc}")
        elif path.suffix == ".svg":
            try:
                ET.fromstring(text)
            except ET.ParseError as exc:
                error("svg_syntax", f"{rel}: {exc}")
    if total > MAX_TOTAL_BYTES:
        error("total_size", f"Total {total} bytes exceeds {MAX_TOTAL_BYTES}.")

    skill_path = root / "SKILL.md"
    fields: dict[str, str] = {}
    if not skill_path.is_file():
        error("skill_missing", "SKILL.md is missing from the submission root.")
    else:
        fields, fm_errors = parse_frontmatter(skill_path.read_text(encoding="utf-8"))
        for message in fm_errors:
            error("frontmatter", message)
        if root.name != "submission" and fields.get("name") and root.name != fields["name"]:
            error("directory_name", f"Working-copy directory {root.name} does not match Skill name {fields['name']}.")

    for doc_name in ("SKILL.md", "README.md"):
        path = root / doc_name
        if not path.is_file():
            if doc_name == "README.md":
                error("documentation", "README.md is required for usage, methods, limits, and maintenance.")
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"(?<![A-Za-z0-9_])((?:scripts|references|examples|assets)/[A-Za-z0-9_.\-/]+)", text):
            ref = match.group(1).rstrip(".,:)")
            if Path(ref).suffix and not (root / ref).exists():
                error("missing_reference", f"{doc_name} references missing resource {ref}")

    example = root / "examples" / "minimal" / "README.md"
    if not example.is_file():
        error("example", "A minimal invocation example is required.")
    elif not re.search(r"SYNTHETIC|合成|非正式", example.read_text(encoding="utf-8"), re.IGNORECASE):
        error("example_label", "Minimal example must be explicitly labelled synthetic and not an official case result.")

    required_resources = {
        "references/ir-schema.json", "references/source-map-schema.json", "references/export-check-schema.json", "references/page-review-schema.json",
        "assets/glyph_library.json", "assets/layout_templates.json", "assets/efficiency_record_template.json",
        "scripts/diagram_tool.py", "scripts/edit_svg.py", "scripts/export_svg.py", "scripts/repro_check.py", "scripts/review_template.py", "scripts/quality_audit.py", "scripts/case_tool.py",
    }
    for rel in sorted(required_resources):
        if not (root / rel).is_file():
            error("required_resource", f"Required reusable resource is missing: {rel}")

    github = root / "GITHUB_URL.txt"
    if args.require_github_url:
        if not github.is_file():
            error("github_url", "GITHUB_URL.txt is required at the final submission stage.")
        else:
            first = github.read_text(encoding="utf-8").splitlines()[0].strip()
            if not re.fullmatch(r"https://github\.com/[^\s]+", first) or "example" in first.lower() or "your-" in first.lower():
                error("github_url", "GITHUB_URL.txt first line must be a real public GitHub URL.")
    elif github.exists():
        warnings.append({"code": "github_present_early", "message": "Verify this is a real user-provided URL, not a placeholder."})

    report: dict[str, Any] = {
        "status": "failed" if errors else "passed",
        "root": str(root), "skill_name": fields.get("name"),
        "file_count": len(files), "total_bytes": total,
        "limits": {"files": MAX_FILES, "single_file_bytes": MAX_FILE_BYTES, "total_bytes": MAX_TOTAL_BYTES, "utf8_text_only": True, "symlinks": len(symlinks)},
        "errors": errors, "warnings": warnings,
        "official_harness": "not_executed_by_this_validator",
    }
    output = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.report:
        Path(args.report).write_text(output, encoding="utf-8")
    print(output, end="")
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
