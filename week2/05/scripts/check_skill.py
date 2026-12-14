#!/usr/bin/env python3
"""Validate the portable Skill package; optionally verify a public GitHub URL."""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

TRIGGERS = ("图形摘要", "示意图", "机制图", "流程图", "图表", "科研绘图", "生成或编辑")
BANNED_SUFFIXES = {".png", ".pdf", ".zip", ".pptx", ".docx", ".pyc"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--require-github", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: object) -> None:
        checks.append({"name": name, "status": "pass" if ok else "fail", "detail": detail})

    check("directory_name", bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", root.name)) and len(root.name) < 64, root.name)
    skill_path = root / "SKILL.md"
    try:
        skill = skill_path.read_text(encoding="utf-8")
        match = re.match(r"\A---\n(.*?)\n---\n", skill, flags=re.DOTALL)
        check("frontmatter_present", match is not None, "SKILL.md must start with YAML frontmatter")
        metadata: dict[str, str] = {}
        if match:
            for line in match.group(1).splitlines():
                if re.match(r"^[A-Za-z_][A-Za-z0-9_-]*:", line):
                    key, value = line.split(":", 1)
                    metadata[key.strip()] = value.strip().strip('"\'')
            check("frontmatter_only_name_description", set(metadata) == {"name", "description"}, sorted(metadata))
            check("name_matches_directory", metadata.get("name") == root.name, metadata.get("name"))
            missing = [word for word in TRIGGERS if word not in metadata.get("description", "")]
            check("description_triggers", not missing, {"missing": missing})
        else:
            check("frontmatter_fields", False, "No parseable frontmatter")
        check("non_trigger_boundary", "不用于" in metadata.get("description", ""), "Description should identify a nearby non-trigger")
    except OSError as exc:
        skill = ""
        check("skill_read", False, str(exc))

    files = [p for p in root.rglob("*") if p.is_file() or p.is_symlink()]
    symlinks = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_symlink()]
    check("no_symlinks", not symlinks, symlinks)
    check("file_count", len(files) <= 50, len(files))
    oversized, non_utf8, banned, total_bytes = [], [], [], 0
    for path in files:
        relative = str(path.relative_to(root))
        size = path.stat().st_size
        total_bytes += size
        if size > 500 * 1024:
            oversized.append({"file": relative, "bytes": size})
        if path.suffix.lower() in BANNED_SUFFIXES:
            banned.append(relative)
        if path.name == "result.json" or "__pycache__" in path.parts:
            banned.append(relative)
        try:
            path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError) as exc:
            non_utf8.append({"file": relative, "error": str(exc)})
    check("single_file_limit", not oversized, oversized)
    check("total_size_limit", total_bytes <= 2 * 1024 * 1024, total_bytes)
    check("utf8_text_only", not non_utf8, non_utf8)
    check("no_binary_or_formal_outputs", not banned, banned)

    missing_refs: list[str] = []
    for doc in [root / "SKILL.md"] + list((root / "references").glob("*.md")):
        text = doc.read_text(encoding="utf-8")
        for ref in re.findall(r"(?:references|assets|scripts)/[A-Za-z0-9_.-]+", text):
            if not (root / ref).exists():
                missing_refs.append(f"{doc.name}: {ref}")
    check("referenced_resources_exist", not missing_refs, sorted(set(missing_refs)))

    json_errors = []
    for path in (root / "assets").glob("*.json"):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            json_errors.append(f"{path.name}: {exc}")
    check("json_resources_parse", not json_errors, json_errors)
    syntax_errors = []
    for path in (root / "scripts").glob("*.py"):
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except SyntaxError as exc:
            syntax_errors.append(f"{path.name}: {exc}")
    check("python_syntax", not syntax_errors, syntax_errors)

    github_path = root / "GITHUB_URL.txt"
    if args.require_github:
        if not github_path.exists():
            check("github_url", False, "GITHUB_URL.txt is required for stage B")
        else:
            url = github_path.read_text(encoding="utf-8").splitlines()[0].strip()
            valid = bool(re.match(r"^https://github\.com/[^/]+/[^/]+", url))
            if valid:
                try:
                    request = urllib.request.Request(url, headers={"User-Agent": "Skill-Public-Link-Check/1.0"})
                    with urllib.request.urlopen(request, timeout=20) as response:
                        check("github_url_public", 200 <= response.status < 300, {"url": url, "http_status": response.status})
                except Exception as exc:
                    check("github_url_public", False, {"url": url, "error": str(exc)})
            else:
                check("github_url_format", False, url)

    failed = [c for c in checks if c["status"] == "fail"]
    report = {"status": "pass" if not failed else "fail", "root": str(root), "file_count": len(files), "total_bytes": total_bytes, "checks": checks}
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload, encoding="utf-8")
    print(json.dumps({"status": report["status"], "failed_checks": [c["name"] for c in failed], "file_count": len(files), "total_bytes": total_bytes}, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
