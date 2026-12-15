#!/usr/bin/env python3
"""check_package.py — self-check of the Skill package against the task's limits.

Usage: python3 check_package.py --root . [--max-files 50] [--max-file-kb 500] [--max-total-kb 2048]
Checks: UTF-8 decodability, file count / per-file size / total size, symlinks,
SKILL.md frontmatter (name, description), GITHUB_URL.txt presence and format,
no binary files, no credential-like strings, every path referenced in SKILL.md
and README.md (scripts/..., references/..., templates/...) exists.
Exit 0 = pass, 2 = fail.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

CRED = re.compile(r"(asp_[A-Za-z0-9]{16,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--max-files", type=int, default=50)
    ap.add_argument("--max-file-kb", type=float, default=500)
    ap.add_argument("--max-total-kb", type=float, default=2048)
    a = ap.parse_args()
    root = Path(a.root).resolve()
    E, W, info = [], [], {}
    files = [p for p in root.rglob("*") if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts]
    for p in root.rglob("*"):
        if p.is_symlink():
            E.append({"code": "symlink", "detail": str(p.relative_to(root))})
    info["files"] = len(files)
    if len(files) > a.max_files:
        E.append({"code": "too_many_files", "detail": f"{len(files)} > {a.max_files}"})
    total = 0
    for p in files:
        size = p.stat().st_size / 1024
        total += size
        if size > a.max_file_kb:
            E.append({"code": "file_too_large", "detail": f"{p.relative_to(root)} {size:.0f}KB"})
        data = p.read_bytes()
        if b"\0" in data[:4096]:
            E.append({"code": "binary_file_in_package", "detail": str(p.relative_to(root))})
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            E.append({"code": "not_utf8", "detail": str(p.relative_to(root))})
            continue
        m = CRED.search(text)
        if m:
            E.append({"code": "credential_like_string", "detail": f"{p.relative_to(root)}: {m.group(0)[:6]}…"})
    info["total_kb"] = round(total, 1)
    if total > a.max_total_kb:
        E.append({"code": "total_too_large", "detail": f"{total:.0f}KB > {a.max_total_kb}KB"})

    skill = root / "SKILL.md"
    if not skill.exists():
        E.append({"code": "missing_skill_md", "detail": "SKILL.md not at package root"})
    else:
        t = skill.read_text(encoding="utf-8")
        m = re.match(r"---\n(.*?)\n---", t, re.S)
        if not m:
            E.append({"code": "frontmatter_missing", "detail": "SKILL.md"})
        else:
            fm = m.group(1)
            for key in ("name", "description"):
                if not re.search(rf"^{key}:\s*\S", fm, re.M):
                    E.append({"code": "frontmatter_key_missing", "detail": key})
            nm = re.search(r"^name:\s*(\S+)", fm, re.M)
            if nm and not re.fullmatch(r"[a-z0-9-]+", nm.group(1)):
                W.append({"code": "skill_name_not_lowercase_hyphen", "detail": nm.group(1)})
            info["skill_name"] = nm.group(1) if nm else None
        for ref in re.findall(r"`?((?:scripts|references|templates|examples)/[\w./-]+)`?", t):
            if not (root / ref).exists() and not any((root / ref).parent.glob(Path(ref).name)) :
                W.append({"code": "dangling_path_reference", "detail": f"SKILL.md -> {ref}"})
    gu = root / "GITHUB_URL.txt"
    if not gu.exists():
        E.append({"code": "missing_github_url", "detail": "GITHUB_URL.txt"})
    else:
        lines = [l.strip() for l in gu.read_text(encoding="utf-8").splitlines() if l.strip()]
        if not lines:
            E.append({"code": "github_url_empty", "detail": "GITHUB_URL.txt"})
        elif lines[0] != "PENDING" and not re.match(r"https?://github\.com/", lines[0]):
            E.append({"code": "github_url_format", "detail": lines[0]})
        elif lines[0] == "PENDING":
            W.append({"code": "github_url_pending", "detail": "GITHUB_URL.txt still says PENDING"})
        if len(lines) > 1 and not (root / lines[1]).exists():
            E.append({"code": "github_url_file_path_missing", "detail": lines[1]})
    for md in ("README.md",):
        p = root / md
        if p.exists():
            for ref in re.findall(r"`?((?:scripts|references|templates|examples)/[\w./-]+)`?", p.read_text(encoding="utf-8")):
                if "*" in ref:
                    continue
                if not (root / ref).exists() and not list((root / Path(ref).parent).glob(Path(ref).name)):
                    W.append({"code": "dangling_path_reference", "detail": f"{md} -> {ref}"})
    report = {"root": str(root), "status": "fail" if E else ("pass_with_warnings" if W else "pass"),
              "errors": E, "warnings": W, "info": info}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    sys.exit(2 if E else 0)


if __name__ == "__main__":
    main()
