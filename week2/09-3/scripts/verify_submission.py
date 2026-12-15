#!/usr/bin/env python3
"""Self-check of the submission package against the contest's hard format rules.

Usage:
  python3 verify_submission.py --dir SUBMISSION_DIR [--json]

Checks: text files only; <= 50 files; <= 500 KB per file; <= 2 MB total; no symlinks;
SKILL.md has YAML frontmatter with name/description; SUBMISSION.md has the three
required sections; GITHUB_URL.txt exists with a URL in line 1 (warning only if placeholder);
no credentials/API keys anywhere.
Exit code 0 = pass, 1 = fail, 2 = warnings only.
"""
import argparse
import json
import os
import re
import sys

TEXT_EXT = {".md", ".txt", ".py", ".json", ".yaml", ".yml", ".toml", ".csv", ".sh", ".tsv", ".xml", ".html", ".css", ".js"}
SECRET_PATTERNS = [
    re.compile(r"asp_[0-9a-f]{16,}"),
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"(?i)api[_-]?key\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.]{16,}"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    d = os.path.abspath(args.dir)
    errors, warnings, files = [], [], []
    for root, _, names in os.walk(d):
        for n in names:
            p = os.path.join(root, n)
            rel = os.path.relpath(p, d)
            if os.path.islink(p):
                errors.append(f"symlink not allowed: {rel}")
                continue
            if rel.startswith(".git/") or "__pycache__" in rel:
                continue
            ext = os.path.splitext(n)[1].lower()
            size = os.path.getsize(p)
            files.append({"path": rel, "bytes": size, "ext": ext})
            if ext not in TEXT_EXT:
                try:
                    with open(p, "rb") as fh:
                        chunk = fh.read(2048)
                    if b"\x00" in chunk:
                        errors.append(f"binary file not allowed: {rel}")
                except OSError as exc:
                    errors.append(f"cannot read {rel}: {exc}")
            if size > 500 * 1024:
                errors.append(f"file over 500 KB: {rel} ({size} bytes)")
            try:
                text = open(p, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError) as exc:
                errors.append(f"not UTF-8 text: {rel} ({exc})")
                continue
            for pat in SECRET_PATTERNS:
                if pat.search(text):
                    errors.append(f"possible credential in {rel}: {pat.pattern[:24]}")
    if len(files) > 50:
        errors.append(f"more than 50 files: {len(files)}")
    total = sum(f["bytes"] for f in files)
    if total > 2 * 1024 * 1024:
        errors.append(f"total over 2 MB: {total} bytes")

    skill = os.path.join(d, "SKILL.md")
    if not os.path.exists(skill):
        errors.append("SKILL.md missing at package root")
    else:
        text = open(skill, encoding="utf-8").read()
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        if not m:
            errors.append("SKILL.md has no YAML frontmatter")
        else:
            fm = m.group(1)
            if not re.search(r"^name:\s*\S+", fm, re.M):
                errors.append("SKILL.md frontmatter lacks name")
            if not re.search(r"^description:\s*\S+", fm, re.M):
                errors.append("SKILL.md frontmatter lacks description")
    sub = os.path.join(d, "SUBMISSION.md")
    if not os.path.exists(sub):
        errors.append("SUBMISSION.md missing")
    else:
        text = open(sub, encoding="utf-8").read()
        for sec in ("好任务", "好作品", "好效果"):
            if sec not in text:
                errors.append(f"SUBMISSION.md lacks section '{sec}'")
    gu = os.path.join(d, "GITHUB_URL.txt")
    github_ok = False
    if not os.path.exists(gu):
        errors.append("GITHUB_URL.txt missing")
    else:
        first = open(gu, encoding="utf-8").read().splitlines()
        first = first[0].strip() if first else ""
        if re.match(r"^https?://(www\.)?github\.com/\S+", first):
            github_ok = True
        elif first == "" or "GITHUB" in first.upper() or "<" in first:
            warnings.append("GITHUB_URL.txt still holds a placeholder; fill it before submitting")
        else:
            errors.append(f"GITHUB_URL.txt line 1 is not a github.com URL: {first}")

    report = {"dir": d, "files": len(files), "total_bytes": total, "errors": errors, "warnings": warnings,
              "github_url_set": github_ok, "ok": not errors}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for e in errors:
            print("ERROR", e)
        for w in warnings:
            print("WARN ", w)
        print(f"{'PASS' if not errors else 'FAIL'}: {len(files)} files, {total} bytes, {len(errors)} errors, {len(warnings)} warnings")
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
