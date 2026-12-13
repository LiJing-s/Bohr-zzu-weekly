#!/usr/bin/env python3
"""Check the competition Skill resource contract using only the standard library."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
SECRET_PATTERNS = [
    ("playground_token", re.compile(r"asp_[A-Za-z0-9]{20,}")),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("assigned_token", re.compile(r"(?i)(?:PLAYGROUND_TOKEN|API_KEY|SECRET_KEY)\s*=\s*[\"'][^\"'\n]{8,}[\"']")),
]


def check_skill(root: Path):
    errors, warnings = [], []
    files = []
    if not root.is_dir():
        return {"valid": False, "errors": [{"code": "ROOT_MISSING", "message": str(root)}], "warnings": []}
    for path in root.rglob("*"):
        if path.is_symlink():
            errors.append({"code": "SYMLINK", "message": path.relative_to(root).as_posix()})
            continue
        if path.is_file():
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                errors.append({"code": "CACHE_FILE", "message": f"Remove generated cache: {path.relative_to(root).as_posix()}"})
                continue
            files.append(path)
    total_bytes = 0
    text_files = []
    for path in sorted(files):
        relative = path.relative_to(root).as_posix()
        size = path.stat().st_size
        total_bytes += size
        if size > MAX_FILE_BYTES:
            errors.append({"code": "FILE_TOO_LARGE", "message": f"{relative}: {size} bytes"})
        data = path.read_bytes()
        if b"\x00" in data:
            errors.append({"code": "BINARY_RESOURCE", "message": f"{relative}: submission resources must be UTF-8 text"})
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            errors.append({"code": "NOT_UTF8", "message": f"{relative}: {exc}"})
            continue
        text_files.append(relative)
        for name, pattern in SECRET_PATTERNS:
            match = pattern.search(text)
            if match:
                errors.append({"code": "CREDENTIAL_LITERAL", "message": f"{relative}: possible {name}; rotate/remove any real credential"})
        personal_path = re.compile(r"[A-Za-z]:\\Users\\|" + r"\b" + chr(47) + r"home/[^\s/]+/")
        if personal_path.search(text):
            warnings.append({"code": "PERSONAL_PATH", "message": f"{relative}: inspect possible machine-specific personal path"})
    if len(files) > MAX_FILES:
        errors.append({"code": "TOO_MANY_FILES", "message": f"{len(files)} files; maximum is {MAX_FILES}"})
    if total_bytes > MAX_TOTAL_BYTES:
        errors.append({"code": "TOTAL_TOO_LARGE", "message": f"{total_bytes} bytes; maximum is {MAX_TOTAL_BYTES}"})

    skill_path = root / "SKILL.md"
    frontmatter = {}
    if not skill_path.is_file():
        errors.append({"code": "SKILL_MISSING", "message": "SKILL.md is required at the submission root"})
    else:
        text = skill_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if not lines or lines[0].strip() != "---":
            errors.append({"code": "FRONTMATTER_MISSING", "message": "SKILL.md must start with YAML frontmatter"})
        else:
            try:
                end = lines.index("---", 1)
            except ValueError:
                end = -1
                errors.append({"code": "FRONTMATTER_UNCLOSED", "message": "Closing --- is missing"})
            if end > 0:
                for line in lines[1:end]:
                    if not line.strip():
                        continue
                    match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$", line)
                    if not match:
                        errors.append({"code": "FRONTMATTER_LINE", "message": f"Unsupported frontmatter line: {line}"})
                        continue
                    frontmatter[match.group(1)] = match.group(2).strip().strip("\"'")
                extra = sorted(set(frontmatter) - {"name", "description"})
                missing = sorted({"name", "description"} - set(frontmatter))
                if extra:
                    errors.append({"code": "FRONTMATTER_EXTRA", "message": f"Only name/description are allowed; found {extra}"})
                if missing:
                    errors.append({"code": "FRONTMATTER_REQUIRED", "message": f"Missing keys: {missing}"})
                name = frontmatter.get("name", "")
                if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) >= 64:
                    errors.append({"code": "SKILL_NAME", "message": "name must be lowercase kebab-case and under 64 characters"})
                if name and name != root.name:
                    warnings.append({"code": "DIRECTORY_NAME", "message": f"Directory {root.name!r} differs from Skill name {name!r}"})
                if len(frontmatter.get("description", "")) < 40:
                    errors.append({"code": "DESCRIPTION_SHORT", "message": "description must contain concrete trigger contexts"})
    github = root / "GITHUB_URL.txt"
    if github.is_file():
        first = github.read_text(encoding="utf-8").splitlines()[0] if github.stat().st_size else ""
        if not re.fullmatch(r"https://github\.com/[^\s]+", first):
            errors.append({"code": "GITHUB_URL", "message": "GITHUB_URL.txt first line must be an https://github.com/ link"})
    return {
        "valid": not errors,
        "root": str(root),
        "file_count": len(files),
        "utf8_text_file_count": len(text_files),
        "total_bytes": total_bytes,
        "limits": {"max_files": MAX_FILES, "max_file_bytes": MAX_FILE_BYTES, "max_total_bytes": MAX_TOTAL_BYTES, "symlinks_allowed": False},
        "frontmatter": frontmatter,
        "github_url_present": github.is_file(),
        "errors": errors,
        "warnings": warnings,
        "files": [path.relative_to(root).as_posix() for path in sorted(files)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--report")
    args = parser.parse_args()
    report = check_skill(Path(args.root).resolve())
    if args.report:
        target = Path(args.report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
