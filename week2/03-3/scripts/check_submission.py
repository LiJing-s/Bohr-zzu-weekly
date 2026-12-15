#!/usr/bin/env python3
"""Check official text-only Skill resource limits and stage A/B readiness."""
import argparse
import json
import re
import sys
from pathlib import Path

MAX_FILES = 50
MAX_FILE_BYTES = 500 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
TEXT_SUFFIXES = {".md", ".txt", ".json", ".py", ".svg", ".yaml", ".yml", ".csv"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--stage", choices=["A", "B"], default="A")
    parser.add_argument("--json-out")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    issues, files = [], []

    def issue(code, message):
        issues.append({"code": code, "message": message})

    if not root.is_dir():
        issue("ROOT_MISSING", str(root))
    all_paths = sorted(root.rglob("*")) if root.is_dir() else []
    for path in all_paths:
        relative = path.relative_to(root)
        if path.is_symlink():
            issue("SYMLINK", str(relative))
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            issue("NOT_REGULAR_FILE", str(relative))
            continue
        size = path.stat().st_size
        files.append({"path": str(relative), "bytes": size})
        if path.suffix.lower() not in TEXT_SUFFIXES:
            issue("NON_TEXT_SUFFIX", str(relative))
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeError, OSError) as exc:
            issue("NOT_UTF8", f"{relative}: {exc}")
            continue
        if "\x00" in text:
            issue("NUL_BYTE", str(relative))
        if re.search(r"asp_[A-Za-z0-9]{20,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", text):
            issue("SECRET_MATERIAL", str(relative))
        if size > MAX_FILE_BYTES:
            issue("FILE_TOO_LARGE", f"{relative}: {size} bytes")
    if len(files) > MAX_FILES:
        issue("TOO_MANY_FILES", f"{len(files)} > {MAX_FILES}")
    total = sum(x["bytes"] for x in files)
    if total > MAX_TOTAL_BYTES:
        issue("TOTAL_TOO_LARGE", f"{total} > {MAX_TOTAL_BYTES}")

    skill = root / "SKILL.md"
    if not skill.is_file():
        issue("SKILL_MISSING", "SKILL.md is required at submission root")
    else:
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---\n") or "\n---\n" not in text[4:]:
            issue("FRONTMATTER", "Valid opening/closing YAML frontmatter delimiters are required")
        frontmatter = text.split("---", 2)[1]
        if not re.search(r"(?m)^name:\s*[a-z0-9][a-z0-9-]*\s*$", frontmatter):
            issue("NAME", "Frontmatter needs a kebab-case name")
        description = re.search(r"(?ms)^description:\s*>-\s*\n(.*?)(?=^[A-Za-z_][\w-]*:|\Z)", frontmatter)
        if not description:
            issue("DESCRIPTION", "Frontmatter description is required")
        else:
            triggers = ("biological", "pathway", "机制图", "通路图", "SVG")
            if sum(word in description.group(1) for word in triggers) < 3:
                issue("TRIGGERS", "Description lacks sufficient biological/pathway/SVG trigger coverage")

    github = root / "GITHUB_URL.txt"
    if not github.is_file():
        issue("GITHUB_MISSING", "GITHUB_URL.txt is required at root")
    else:
        first = github.read_text(encoding="utf-8").splitlines()[0].strip()
        if args.stage == "B" and not re.match(r"^https://github\.com/[^/\s]+/[^/\s]+", first):
            issue("GITHUB_NOT_PUBLIC_URL", "Stage B needs the actual public GitHub URL; placeholders are forbidden")
        if args.stage == "A" and first != "PENDING_PUBLIC_GITHUB_URL" and not first.startswith("https://github.com/"):
            issue("GITHUB_PLACEHOLDER", "Stage A permits only PENDING_PUBLIC_GITHUB_URL or a real URL")

    for script in ("diagram_lib.py", "diagram_tool.py", "edit_lib.py", "input_lib.py", "self_test.py", "check_submission.py"):
        path = root / "scripts" / script
        if path.is_file():
            try:
                compile(path.read_text(encoding="utf-8"), str(path), "exec")
            except SyntaxError as exc:
                issue("PYTHON_SYNTAX", f"{script}: {exc}")
        else:
            issue("SCRIPT_MISSING", script)
    for path in root.rglob("*.json"):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issue("JSON_SYNTAX", f"{path.relative_to(root)}: {exc}")

    report = {"schema_version": "sourcebound-submission-check/v1", "stage": args.stage, "root": str(root), "status": "pass" if not issues else "fail", "file_count": len(files), "total_bytes": total, "max_files": MAX_FILES, "max_file_bytes": MAX_FILE_BYTES, "max_total_bytes": MAX_TOTAL_BYTES, "issues": issues, "files": files}
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "files"}, ensure_ascii=False, indent=2))
    return 0 if not issues else 2


if __name__ == "__main__":
    sys.exit(main())
