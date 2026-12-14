#!/usr/bin/env python3
"""Run text-package, evidence-rule and native-chart synthetic self-checks."""
from __future__ import annotations

import argparse
import ast
import copy
import json
import re
import sys
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches

from auditlib import _audit_supported_text
from chartlib import add_native_chart, validate_binding, verify_native_chart
from decklib import normalize_text, plan_fingerprint, write_json

ALLOWED_SUFFIXES = {".py", ".json", ".md", ".txt"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--output")
    args = parser.parse_args()
    root = Path(args.skill_dir).resolve()
    checks = []

    def check(name, condition, detail):
        checks.append({"name": name, "status": "pass" if condition else "fail", "detail": detail})

    files = [path for path in root.rglob("*") if path.is_file()]
    check("package_file_count", len(files) <= 50, f"files={len(files)}; limit=50")
    check("package_no_symlinks", not any(path.is_symlink() for path in root.rglob("*")), "no symbolic links")
    check("package_text_only", all(path.suffix.casefold() in ALLOWED_SUFFIXES for path in files), "only .py/.json/.md/.txt")
    check("package_individual_size", all(path.stat().st_size <= 500 * 1024 for path in files), "each file <=500 KB")
    check("package_total_size", sum(path.stat().st_size for path in files) <= 2 * 1024 * 1024, f"bytes={sum(path.stat().st_size for path in files)}")
    utf8_errors = []
    texts = {}
    for path in files:
        try:
            texts[path] = path.read_text(encoding="utf-8")
        except Exception as exc:
            utf8_errors.append(f"{path.name}: {exc}")
    check("package_utf8_readback", not utf8_errors, "; ".join(utf8_errors) or f"read back {len(texts)} UTF-8 files")
    skill_text = (root / "SKILL.md").read_text(encoding="utf-8")
    frontmatter_keys = []
    if skill_text.startswith("---\n") and "\n---\n" in skill_text[4:]:
        frontmatter = skill_text.split("\n---\n", 1)[0].splitlines()[1:]
        frontmatter_keys = [line.split(":", 1)[0].strip() for line in frontmatter if ":" in line]
    check("skill_frontmatter", set(frontmatter_keys) == {"name", "description"} and len(frontmatter_keys) == 2, f"keys={frontmatter_keys}")
    check("skill_directory_name", root.name == "academic-ppt-evidence" and len(root.name) < 64 and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", root.name) is not None, root.name)
    missing_references = []
    for path, text in texts.items():
        if path.suffix.casefold() == ".md":
            for relative in re.findall(r"(?:references|scripts)/[A-Za-z0-9][A-Za-z0-9_.-]*", text):
                if not (root / relative).is_file():
                    missing_references.append(f"{path.name}: {relative}")
    check("relative_resource_references", not missing_references, "; ".join(missing_references) or "all Markdown script/reference targets exist")
    machine_tokens = ("C:\\Users\\lijing", "D:\\AAApersonalfile")
    embedded = [f"{path.name}: {token}" for path, text in texts.items() for token in machine_tokens if token in text]
    check("no_machine_specific_paths", not embedded, "; ".join(embedded) or "no local user or smoke-test absolute paths embedded")
    syntax_errors = []
    for path in root.rglob("*.py"):
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except Exception as exc:
            syntax_errors.append(f"{path.name}: {exc}")
    check("python_ast", not syntax_errors, "; ".join(syntax_errors) or f"parsed {len(list(root.rglob('*.py')))} Python files")
    json_errors = []
    json_count = 0
    for path in root.rglob("*.json"):
        try:
            json.loads(path.read_text(encoding="utf-8-sig"))
            json_count += 1
        except Exception as exc:
            json_errors.append(f"{path.name}: {exc}")
    check("json_parse", not json_errors, "; ".join(json_errors) or f"parsed {json_count} JSON files")

    task_set = json.loads((root / "evaluation" / "task_set.json").read_text(encoding="utf-8"))
    positives = task_set["positive_tasks"]
    check("task_set_modes", {item["task_type"] for item in positives} == {"generate", "edit", "adapt", "rewrite"}, "all four task modes present")
    check("task_set_paper_types", {item["paper_type"] for item in positives} >= {"experimental", "review", "theory"}, "experimental/review/theory present")
    check("task_set_negative", len(task_set["negative_tasks"]) >= 10, f"negative tasks={len(task_set['negative_tasks'])}")

    source = "合成结果的时间为 1.50 s。"
    good = {"source_ref": "Section 1", "quote": source, "supporting_spans": []}
    bad = {"source_ref": "Section 1", "quote": "数值 1.50 与单位 s 分离。", "supporting_spans": []}
    good_problems = _audit_supported_text("合成结果的时间为 1.50 s", "claim", good, normalize_text(source, compact=True))
    bad_source = source + bad["quote"]
    bad_problems = _audit_supported_text("合成结果的时间为 1.50 s", "claim", bad, normalize_text(bad_source, compact=True))
    check("adjacent_number_unit", not good_problems, f"problems={good_problems}")
    check("split_number_unit_rejected", any("number-unit pair" in item for item in bad_problems), f"problems={bad_problems}")

    base_plan = {
        "case_id": "selfcheck", "task_type": "generate", "paper_type": "other", "version": 1,
        "base": {"template_path": "unused", "start_deck_path": None}, "constraints": {"max_slides": 1},
        "layout_policy": {}, "main_line": {"limitations": [], "conclusion": {"text": "synthetic"}},
        "final_slide_count": 1, "final_page_roles": {"1": "result"}, "coverage": {"title": [1]},
        "slides": [{"page_index": 1, "role": "result", "claim": "synthetic", "bullets": [], "layout_name": "Blank", "visual": None, "evidence": [], "notes": {"transition": "a", "emphasis": "b", "qa_evidence": "c"}}],
    }
    changed_notes = copy.deepcopy(base_plan)
    changed_notes["slides"][0]["notes"]["emphasis"] = "changed"
    check("fingerprint_includes_notes", plan_fingerprint(base_plan)["deck_plan_hash"] != plan_fingerprint(changed_notes)["deck_plan_hash"], "notes changes alter full plan hash")

    chart_results = []
    with tempfile.TemporaryDirectory(prefix="academic-ppt-selfcheck-") as temporary:
        temp = Path(temporary)
        csv_path = temp / "values.csv"
        csv_path.write_text("condition,A,B\ncontrol,1.00,1.25\nhigh,1.25,1.50\n", encoding="utf-8")
        for chart_type in ("line", "column", "bar"):
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            binding = {
                "source_ref": "synthetic selfcheck", "values_path": str(csv_path), "redraw_script": str(root / "scripts" / "redraw_chart.py"),
                "chart_type": chart_type, "x_field": "condition", "series": [{"name": "A", "field": "A"}, {"name": "B", "field": "B"}],
                "x_axis_title": "condition", "y_axis_title": "value", "title": "Synthetic selfcheck", "font_family": "Calibri",
            }
            binding_errors = validate_binding(binding)
            shape, _ = add_native_chart(slide, binding, (Inches(0.5), Inches(0.5), Inches(8), Inches(5)))
            verification = verify_native_chart(shape, binding)
            chart_results.append({"chart_type": chart_type, "binding_errors": binding_errors, "verification": verification})
        mutated = copy.deepcopy(binding)
        csv_path.write_text("condition,A,B\ncontrol,1.00,1.25\nhigh,9.99,1.50\n", encoding="utf-8")
        mutation = verify_native_chart(shape, mutated)
    check("native_chart_types", all(not item["binding_errors"] and item["verification"]["status"] == "pass" and item["verification"]["workbook_cells_verified"] for item in chart_results), "line/column/bar chart caches and workbooks verified")
    check("chart_mutation_rejected", mutation["status"] == "fail", f"problems={len(mutation['problems'])}")

    report = {"overall_status": "pass" if all(item["status"] == "pass" for item in checks) else "fail", "scope": "synthetic software behavior; no scientific or benchmark claim", "checks": checks, "native_charts": chart_results}
    if args.output:
        write_json(args.output, report)
    print(json.dumps({"overall_status": report["overall_status"], "checks": len(checks), "failures": [item for item in checks if item["status"] == "fail"]}, ensure_ascii=False, indent=2))
    return 0 if report["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
