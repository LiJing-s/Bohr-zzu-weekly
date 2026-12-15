#!/usr/bin/env python3
"""Validate the contest's text-only Skill package and delivery-root contract."""

import argparse
import json
from pathlib import Path
import re


MAX_FILES = 50
MAX_FILE_BYTES = 500_000
MAX_TOTAL_BYTES = 2_000_000
BINARY_SUFFIXES = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odp",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".ico",
    ".zip", ".gz", ".tar", ".7z", ".rar", ".pyc", ".pyo", ".so", ".dll",
    ".dylib", ".exe", ".bin", ".woff", ".woff2", ".ttf", ".otf", ".pickle"
}
SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)(?:api[_ -]?key|access[_ -]?key|password|token)\s*[:=]\s*['\"]?[A-Za-z0-9_+/=-]{16,}"),
]
GITHUB_RE = re.compile(r"^https://github\.com/[^/\s]+/[^/\s]+(?:[/?#]\S*)?$")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--allow-pending-github", action="store_true")
    return parser.parse_args()


def add(items, code, message, **details):
    items.append({"code": code, "message": message, **details})


def check_frontmatter(text, errors, warnings):
    if not text.startswith("---\n"):
        add(errors, "frontmatter_missing", "SKILL.md must start with YAML frontmatter.")
        return
    parts = text.split("---", 2)
    if len(parts) < 3:
        add(errors, "frontmatter_unclosed", "SKILL.md YAML frontmatter is not closed.")
        return
    frontmatter = parts[1]
    try:
        import yaml
        data = yaml.safe_load(frontmatter)
    except ImportError:
        add(warnings, "yaml_parser_unavailable", "Only name/description presence was checked.")
        data = {key: "present" for key in ("name", "description") if re.search(rf"(?m)^{key}\s*:", frontmatter)}
    except Exception as exc:
        add(errors, "yaml_invalid", f"YAML parser rejected frontmatter: {exc}")
        return
    if not isinstance(data, dict):
        add(errors, "frontmatter_type", "Frontmatter must be a YAML mapping.")
        return
    for key in ("name", "description"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            add(errors, "frontmatter_field", f"Frontmatter requires a nonempty string {key!r}.")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", data.get("name", "")):
        add(warnings, "skill_name", "Use a lowercase hyphenated Skill name for broad loader compatibility.")


def main():
    args = parse_args()
    errors, warnings = [], []
    root = args.root.resolve()
    if not root.is_dir():
        add(errors, "root_missing", f"Submission root is not a directory: {root}")
        files = []
    else:
        files = sorted(path for path in root.rglob("*") if path.is_file() or path.is_symlink())
    if len(files) > MAX_FILES:
        add(errors, "file_count", f"{len(files)} files exceed the {MAX_FILES}-file limit.")
    total_bytes = 0
    records = []
    for path in files:
        relative = str(path.relative_to(root))
        if path.is_symlink():
            add(errors, "symlink", "Symbolic links are forbidden.", file=relative)
            continue
        size = path.stat().st_size
        total_bytes += size
        records.append({"file": relative, "size_bytes": size})
        if size > MAX_FILE_BYTES:
            add(errors, "file_too_large", f"File exceeds {MAX_FILE_BYTES} bytes.", file=relative)
        if path.suffix.lower() in BINARY_SUFFIXES:
            add(errors, "binary_suffix", "Binary/document/resource suffix is forbidden in the submission package.", file=relative)
        if any(part in (".git", "__pycache__") for part in path.parts) or path.name == ".DS_Store":
            add(errors, "cache_file", "Version-control metadata and cache files must not be packaged.", file=relative)
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
            if b"\x00" in raw:
                add(errors, "nul_byte", "NUL byte suggests a non-text file.", file=relative)
            for pattern in SECRET_PATTERNS:
                if pattern.search(text):
                    add(errors, "possible_secret", "Potential credential detected; inspect and remove it.", file=relative)
        except (OSError, UnicodeDecodeError) as exc:
            add(errors, "not_utf8_text", f"Every resource must be valid UTF-8 text: {exc}", file=relative)
            continue
        if relative == "SKILL.md":
            check_frontmatter(text, errors, warnings)
        if relative == "SUBMISSION.md":
            for heading in ("好任务", "好作品", "好效果"):
                if heading not in text:
                    add(errors, "submission_section", f"SUBMISSION.md lacks section text: {heading}")

    if total_bytes > MAX_TOTAL_BYTES:
        add(errors, "total_size", f"Total size {total_bytes} exceeds {MAX_TOTAL_BYTES} bytes.")
    for required in ("SKILL.md", "SUBMISSION.md", "GITHUB_URL.txt"):
        if not (root / required).is_file():
            add(errors, "required_root_file", f"Required root file missing: {required}")
    github_path = root / "GITHUB_URL.txt"
    pending = False
    if github_path.is_file() and not github_path.is_symlink():
        lines = github_path.read_text(encoding="utf-8").splitlines()
        first = lines[0].strip() if lines else ""
        pending = first == "PENDING_GITHUB_URL"
        if pending and not args.allow_pending_github:
            add(errors, "github_pending", "Final submission requires a real public GitHub URL.")
        elif not pending and not GITHUB_RE.fullmatch(first):
            add(errors, "github_url", "First line must be an https://github.com/owner/repository... URL without spaces.")
        if pending:
            add(warnings, "pending_package", "This is explicitly a pre-GitHub staging package, not a final submission.")
        if len(lines) > 1 and lines[1].strip():
            relative = Path(lines[1].strip())
            if relative.is_absolute() or ".." in relative.parts:
                add(errors, "github_relative_path", "Optional second line must be a safe relative file path.")
            elif not (root / relative).is_file():
                add(errors, "github_relative_path", f"Second-line path does not identify a submitted file: {relative}")
    if not pending and args.allow_pending_github:
        add(warnings, "github_access_not_tested", "URL syntax is checked; logged-out public access still requires separate verification.")

    report = {
        "schema_version": "1.0",
        "root": str(root),
        "mode": "pre_github_staging" if pending else "candidate_final",
        "status": "failed" if errors else "passed_with_warnings" if warnings else "passed",
        "file_count": len(files),
        "total_bytes": total_bytes,
        "limits": {"max_files": MAX_FILES, "max_file_bytes": MAX_FILE_BYTES, "max_total_bytes": MAX_TOTAL_BYTES},
        "files": records,
        "errors": errors,
        "warnings": warnings,
        "scope": "Package legality checks only; external URL accessibility and scientific quality are separate."
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "mode": report["mode"], "files": len(files),
                      "bytes": total_bytes, "errors": len(errors), "warnings": len(warnings),
                      "report": str(args.report)}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
