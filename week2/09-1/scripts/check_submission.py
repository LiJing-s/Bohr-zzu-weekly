#!/usr/bin/env python3
"""Validate the text-only skill directory or ZIP without third-party packages."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import urllib.request
import zipfile

ALLOWED_SUFFIXES = {"", ".md", ".py", ".json", ".txt", ".yaml", ".yml", ".toml", ".cfg", ".ini", ".csv", ".sh"}
MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES = 50, 500 * 1024, 2 * 1024 * 1024


def credential_patterns():
    # Split names so this validator does not flag its own source text.
    return [
        re.compile("asp_" + "[0-9a-fA-F]{24,}"),
        re.compile("sk-" + "[A-Za-z0-9_-]{20,}"),
        re.compile("AKIA" + "[0-9A-Z]{16}"),
        re.compile("-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        re.compile("(?im)^\\s*(?:export\\s+)?" + "PLAYGROUND_" + "TOKEN" + "\\s*=\\s*[\\\"']?(?!<|REPLACE|EXAMPLE|YOUR_)[^\\s\\\"']{12,}"),
        re.compile("(?i)[\\\"']?(?:api[_-]?key|access[_-]?token|secret[_-]?key)[\\\"']?\\s*[:=]\\s*[\\\"'](?!<|REPLACE|EXAMPLE|YOUR_)[^\\\"']{12,}[\\\"']"),
    ]


def directory_entries(root: Path):
    if not root.is_dir():
        raise ValueError(f"Not a directory: {root}")
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError(f"Symlink is forbidden: {relative}")
        if path.is_file():
            yield relative, path.read_bytes(), path.stat().st_size
        elif not path.is_dir():
            raise ValueError(f"Non-regular file is forbidden: {relative}")


def zip_entries(root: Path):
    with zipfile.ZipFile(root) as archive:
        for info in archive.infolist():
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"Unsafe ZIP path: {info.filename}")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f"Symlink is forbidden: {info.filename}")
            if info.is_dir():
                continue
            yield info.filename, archive.read(info), info.file_size


def check_public_url(url: str):
    parsed = re.match(r"^https://github\.com/[^/]+/[^/]+(?:/.*)?$", url)
    if not parsed or re.search(r"REPLACE|YOUR_|PENDING|EXAMPLE", url, re.I):
        raise ValueError("GITHUB_URL.txt needs a concrete public GitHub repository URL")
    request = urllib.request.Request(url, headers={"User-Agent": "text-skill-link-check"}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            final_url = response.geturl()
            if response.status >= 400 or "github.com/login" in final_url:
                raise ValueError(f"URL is not anonymously accessible: HTTP {response.status}, {final_url}")
            return {"anonymous_http_status": response.status, "final_url": final_url}
    except Exception as exc:
        raise ValueError(f"Anonymous URL check failed: {exc}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--phase", choices=["A", "B"], default="A")
    parser.add_argument("--check-url", action="store_true", help="Perform an unauthenticated GitHub GET; opt-in only")
    args = parser.parse_args()
    root = args.path.resolve()
    entries = list(zip_entries(root) if root.is_file() and root.suffix.lower() == ".zip" else directory_entries(root))
    errors, warnings = [], []
    names = [name for name, _, _ in entries]
    if len(entries) > MAX_FILES:
        errors.append(f"Too many files: {len(entries)} > {MAX_FILES}")
    total = sum(size for _, _, size in entries)
    if total > MAX_TOTAL_BYTES:
        errors.append(f"Total bytes {total} > {MAX_TOTAL_BYTES}")
    decoded = {}
    for name, raw, size in entries:
        suffix = PurePosixPath(name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            errors.append(f"Disallowed non-text suffix: {name}")
        if size > MAX_FILE_BYTES:
            errors.append(f"File too large: {name} ({size} bytes)")
        try:
            decoded[name] = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            errors.append(f"Not strict UTF-8: {name}: {exc}")
            continue
        if "\x00" in decoded[name]:
            errors.append(f"NUL byte suggests binary content: {name}")
        for pattern in credential_patterns():
            match = pattern.search(decoded[name])
            if match:
                errors.append(f"Potential credential in {name}; redact before delivery: {match.group(0)[:24]}…")
    for required in ("SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt"):
        if required not in names:
            errors.append(f"Missing root file: {required}")
    skill = decoded.get("SKILL.md", "")
    frontmatter = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", skill, re.S)
    if not frontmatter:
        errors.append("SKILL.md lacks YAML frontmatter")
    else:
        fields = dict(re.findall(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*?)\s*$", frontmatter.group(1), re.M))
        name = fields.get("name", "").strip("\"'")
        description = fields.get("description", "").strip("\"'")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) > 64:
            errors.append("Invalid skill name")
        if len(description) < 40:
            errors.append("description is missing or too short to support reliable triggering")
        for trigger in ("PPT", "模板", "版式"):
            if trigger not in frontmatter.group(1) + skill:
                warnings.append(f"Suggested trigger not found: {trigger}")
    submission = decoded.get("SUBMISSION.md", "")
    for heading in ("好任务", "好作品", "好效果"):
        if not re.search(rf"^##\s+{heading}(?:\s|$)", submission, re.M):
            errors.append(f"SUBMISSION.md missing section: {heading}")
    github_lines = decoded.get("GITHUB_URL.txt", "").splitlines()
    url = github_lines[0].strip() if github_lines else ""
    url_check = None
    if args.phase == "B":
        try:
            url_check = check_public_url(url) if args.check_url else {"syntax_only": re.match(r"^https://github\.com/[^/]+/[^/]+", url) is not None and not re.search(r"REPLACE|YOUR_|PENDING", url, re.I)}
            if args.check_url is False and not url_check["syntax_only"]:
                raise ValueError("Invalid or placeholder GitHub URL")
        except ValueError as exc:
            errors.append(str(exc))
    elif not url:
        errors.append("GITHUB_URL.txt is empty; use an explicit pending marker in phase A")
    report = {"ok": not errors, "phase": args.phase, "path": str(root), "file_count": len(entries), "total_bytes": total, "max_file_bytes": max((size for _, _, size in entries), default=0), "utf8_text_only": not any("UTF-8" in x or "non-text" in x or "binary" in x for x in errors), "errors": errors, "warnings": warnings, "github_url_check": url_check}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not errors else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        raise SystemExit(2) from exc
