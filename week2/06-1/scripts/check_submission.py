#!/usr/bin/env python3
"""Offline validation of the text-only Skill submission package."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from common import write_json

MAX_FILES = 50
MAX_FILE_BYTES = 500_000
MAX_TOTAL_BYTES = 2_000_000
REQUIRED = [
    "SKILL.md",
    "SUBMISSION.md",
    "USAGE.md",
    "VALIDATION.md",
    "assets/outline_template.json",
    "assets/deck_plan_schema.json",
    "assets/evidence_map_schema.json",
    "assets/export_check_schema.json",
    "references/speaker_notes_guide.md",
    "references/template_handling.md",
    "references/minimal_example.md",
    "references/scientific_evidence.md",
    "scripts/common.py",
    "scripts/simple_json_schema.py",
    "scripts/inspect_inputs.py",
    "scripts/extract_pdf.py",
    "scripts/inspect_template.py",
    "scripts/validate_plan.py",
    "scripts/generate_deck.py",
    "scripts/generator_template.py",
    "scripts/check_deck.py",
    "scripts/render_export.py",
    "scripts/finalize_result.py",
    "scripts/check_submission.py",
    "scripts/preflight_runtime.py",
    "scripts/prepare_review_template.py",
]
FORBIDDEN_SUFFIXES = {".pptx", ".ppt", ".potx", ".pdf", ".docx", ".doc", ".png", ".jpg", ".jpeg", ".gif", ".zip", ".7z", ".exe", ".dll", ".pyc"}
SECRET_PATTERNS = {
    "playground-token": re.compile(r"\basp_[0-9A-Za-z]{16,}\b"),
    "agent-key": re.compile(r"\bhht_[0-9A-Za-z]{12,}\b"),
    "generic-api-key-assignment": re.compile(r"(?i)(?:api[_-]?key|playground_token)\s*[:=]\s*['\"]?[A-Za-z0-9_-]{20,}"),
}


def frontmatter(text):
    if not text.startswith("---\n"):
        return None, "SKILL.md must start with YAML frontmatter"
    end = text.find("\n---", 4)
    if end < 0:
        return None, "Unclosed YAML frontmatter"
    block = text[4:end]
    keys = re.findall(r"^([A-Za-z_][A-Za-z0-9_-]*):", block, re.MULTILINE)
    if set(keys) != {"name", "description"} or len(keys) != 2:
        return None, f"Frontmatter must contain only name and description; found {keys}"
    name_match = re.search(r"^name:\s*['\"]?([^'\"\n]+)", block, re.MULTILINE)
    description_match = re.search(r"^description:\s*(.*)$", block, re.MULTILINE)
    name = name_match.group(1).strip() if name_match else ""
    description = description_match.group(1).strip() if description_match else ""
    if description in {">", ">-", "|", "|-", ">+", "|+"}:
        lines = block.splitlines()
        start = next(index for index, line in enumerate(lines) if line.startswith("description:")) + 1
        description = " ".join(line.strip() for line in lines[start:] if line.strip())
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or len(name) >= 64:
        return None, "Skill name must be lowercase kebab-case and shorter than 64 characters"
    if not description:
        return None, "Description is empty"
    return {"name": name, "description": description}, ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", required=True)
    parser.add_argument("--require-github", action="store_true")
    parser.add_argument("--out")
    args = parser.parse_args()
    root = Path(args.skill_dir).resolve()
    errors = []
    warnings = []
    if not root.is_dir():
        raise FileNotFoundError(root)
    files = sorted(path for path in root.rglob("*") if path.is_file())
    for path in root.rglob("*"):
        if path.is_symlink():
            errors.append(f"Symlink forbidden: {path.relative_to(root)}")
    if len(files) > MAX_FILES:
        errors.append(f"File count {len(files)} > {MAX_FILES}")
    total_bytes = sum(path.stat().st_size for path in files)
    if total_bytes > MAX_TOTAL_BYTES:
        errors.append(f"Total bytes {total_bytes} > {MAX_TOTAL_BYTES}")
    text_by_file = {}
    for path in files:
        relative = str(path.relative_to(root)).replace("\\", "/")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"{relative}: {size} bytes > {MAX_FILE_BYTES}")
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            errors.append(f"{relative}: binary/runtime artifact is forbidden in submission")
        try:
            raw = path.read_bytes()
            if b"\x00" in raw:
                raise UnicodeDecodeError("utf-8", raw, 0, 1, "NUL byte")
            text_by_file[relative] = raw.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"{relative}: not valid UTF-8 text")
    for required in REQUIRED:
        if required not in text_by_file:
            errors.append(f"Missing required resource: {required}")
    if "SKILL.md" in text_by_file:
        metadata, error = frontmatter(text_by_file["SKILL.md"])
        if error:
            errors.append(error)
        else:
            if metadata["name"] != root.name:
                warnings.append(f"Directory name {root.name!r} differs from Skill name {metadata['name']!r}")
            triggers = ["论文", "PPT", "学术汇报", "幻灯片", "演示文稿", "生成", "编辑"]
            absent = [term for term in triggers if term not in metadata["description"]]
            if absent:
                errors.append(f"Description lacks trigger terms: {absent}")
            if "不" not in metadata["description"] and "仅" not in metadata["description"]:
                warnings.append("Description should state a nearby non-trigger or scope boundary")
        for relative in text_by_file:
            for match in re.findall(r"`((?:scripts|assets|references)/[^`]+)`", text_by_file[relative]):
                if not (root / match).exists():
                    errors.append(f"{relative}: referenced resource missing: {match}")
    if "SUBMISSION.md" in text_by_file:
        for heading in ["好任务", "好作品", "好效果"]:
            if heading not in text_by_file["SUBMISSION.md"]:
                errors.append(f"SUBMISSION.md lacks section: {heading}")
    if "references/minimal_example.md" in text_by_file and "示例" not in text_by_file["references/minimal_example.md"]:
        errors.append("Minimal example must be explicitly labeled 示例")
    for relative, text in text_by_file.items():
        for name, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                errors.append(f"{relative}: possible credential ({name})")
    github_path = root / "GITHUB_URL.txt"
    if args.require_github:
        if not github_path.is_file():
            errors.append("GITHUB_URL.txt is required for stage B")
        else:
            lines = github_path.read_text(encoding="utf-8-sig").splitlines()
            if not lines or not re.match(r"^https://github\.com/[^\s]+", lines[0].strip()):
                errors.append("GITHUB_URL.txt first line must be a public GitHub URL")
            if lines and "PENDING" in lines[0].upper():
                errors.append("GITHUB_URL.txt still contains a placeholder")
            warnings.append("Public, logged-out accessibility must be verified separately; this script only validates URL form")
    elif not github_path.is_file():
        warnings.append("GITHUB_URL.txt not yet present; add the user-supplied public URL in stage B")
    report = {
        "status": "fail" if errors else ("warn" if warnings else "pass"),
        "skill_dir": str(root),
        "file_count": len(files),
        "total_bytes": total_bytes,
        "max_files": MAX_FILES,
        "max_file_bytes": MAX_FILE_BYTES,
        "max_total_bytes": MAX_TOTAL_BYTES,
        "stage_b_github_format_required": args.require_github,
        "errors": sorted(set(errors)),
        "warnings": sorted(set(warnings)),
    }
    if args.out:
        write_json(args.out, report)
    print(json.dumps(report, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
