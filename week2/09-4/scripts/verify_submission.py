#!/usr/bin/env python3
"""Check the submission package against the contest's hard format rules.

Usage:
  python3 verify_submission.py --dir SUBMISSION_DIR [--json]

Rules: text files only (no pdf/docx/pptx/images); <= 50 files; <= 500 KB per file;
<= 2 MB total; no symlinks; SKILL.md with YAML frontmatter (name, description);
SUBMISSION.md with 好任务 / 好作品 / 好效果; GITHUB_URL.txt line 1 is a github.com URL
(placeholder = warning); no credentials or API keys anywhere.
Exit 0 = pass, 1 = fail.
"""
import argparse
import json
import os
import re
import sys

TEXT_EXT = {".md", ".txt", ".py", ".json", ".yaml", ".yml", ".toml", ".csv", ".tsv", ".sh", ".xml", ".html", ".css", ".js"}
SECRETS = [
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
            ext, size = os.path.splitext(n)[1].lower(), os.path.getsize(p)
            files.append({"path": rel, "bytes": size})
            try:
                text = open(p, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError) as exc:
                errors.append(f"not UTF-8 text: {rel} ({exc})")
                continue
            if ext not in TEXT_EXT or "\x00" in text:
                errors.append(f"binary or non-text file not allowed: {rel}")
            if size > 500 * 1024:
                errors.append(f"file over 500 KB: {rel}")
            for pat in SECRETS:
                if pat.search(text):
                    errors.append(f"possible credential in {rel}: {pat.pattern[:20]}")
    if len(files) > 50:
        errors.append(f"more than 50 files: {len(files)}")
    total = sum(f["bytes"] for f in files)
    if total > 2 * 1024 * 1024:
        errors.append(f"total over 2 MB: {total}")
    skill = os.path.join(d, "SKILL.md")
    if not os.path.exists(skill):
        errors.append("SKILL.md missing at package root")
    else:
        m = re.match(r"^---\n(.*?)\n---\n", open(skill, encoding="utf-8").read(), re.S)
        if not m:
            errors.append("SKILL.md has no YAML frontmatter")
        else:
            for key in ("name", "description"):
                if not re.search(rf"^{key}:\s*\S+", m.group(1), re.M):
                    errors.append(f"SKILL.md frontmatter lacks {key}")
    sub = os.path.join(d, "SUBMISSION.md")
    if not os.path.exists(sub):
        errors.append("SUBMISSION.md missing")
    else:
        text = open(sub, encoding="utf-8").read()
        errors += [f"SUBMISSION.md lacks section '{sec}'" for sec in ("好任务", "好作品", "好效果") if sec not in text]
    gu = os.path.join(d, "GITHUB_URL.txt")
    github_ok = False
    if not os.path.exists(gu):
        errors.append("GITHUB_URL.txt missing")
    else:
        lines = open(gu, encoding="utf-8").read().splitlines()
        first = lines[0].strip() if lines else ""
        if re.match(r"^https?://(www\.)?github\.com/\S+", first):
            github_ok = True
        elif first == "" or "<" in first or "GITHUB" in first.upper():
            warnings.append("GITHUB_URL.txt is still a placeholder; fill it in before submitting")
        else:
            errors.append(f"GITHUB_URL.txt line 1 is not a github.com URL: {first}")
    rep = {"dir": d, "files": len(files), "total_bytes": total, "errors": errors, "warnings": warnings, "github_url_set": github_ok, "ok": not errors}
    print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else
          "\n".join([f"ERROR {e}" for e in errors] + [f"WARN  {w}" for w in warnings] +
                    [f"{'PASS' if not errors else 'FAIL'}: {len(files)} files, {total} bytes, {len(errors)} errors, {len(warnings)} warnings"]))
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
