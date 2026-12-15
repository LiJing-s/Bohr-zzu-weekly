#!/usr/bin/env python3
"""Run the synthetic example end-to-end and deliberate failure-injection tests.

All generated outputs are written outside the Skill package.  A successful run
is evidence for this executable example only, never a benchmark-score claim.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SVG = "http://www.w3.org/2000/svg"


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    root = args.root.resolve()
    work = args.work_dir.resolve()
    if work == root or root in work.parents:
        print(json.dumps({"status": "failed", "error": "--work-dir must be outside the Skill package"}, ensure_ascii=False))
        return 2
    if work.exists() and any(work.iterdir()):
        print(json.dumps({"status": "failed", "error": "--work-dir must be absent or empty"}, ensure_ascii=False))
        return 2
    work.mkdir(parents=True, exist_ok=True)
    scripts = root / "scripts"
    example = root / "examples" / "task_set_example"
    case_id = "synthetic-task-set"
    run1, run2 = work / "run1", work / "run2"
    commands: list[dict[str, Any]] = []
    outcomes: dict[str, Any] = {}

    def execute(name: str, command: list[str], expected: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        proc = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, env=env)
        record = {"name": name, "command": command, "returncode": proc.returncode, "expected": list(expected), "stdout": proc.stdout[-6000:], "stderr": proc.stderr[-6000:]}
        commands.append(record)
        outcomes[name] = proc.returncode in expected
        return proc

    execute("static_skill_check", [sys.executable, str(scripts / "check_skill.py"), "--root", str(root), "--out", str(work / "static_check.json")])
    for name, output in (("generation_run_1", run1), ("generation_run_2", run2)):
        execute(name, [sys.executable, str(scripts / "generator_template.py"), "--spec", str(example / "spec.json"), "--output-dir", str(output)])
    repro = run1 / "reproducibility.json"
    execute("repeat_generation_comparison", [
        sys.executable, str(scripts / "compare_reproducibility.py"),
        "--first-spec", str(run1 / "spec.json"), "--second-spec", str(run2 / "spec.json"),
        "--first-layout", str(run1 / "layout.json"), "--second-layout", str(run2 / "layout.json"),
        "--first-svg", str(run1 / f"{case_id}.svg"), "--second-svg", str(run2 / f"{case_id}.svg"),
        "--comparison-kind", "repeat_generation", "--out", str(repro),
    ])
    execute("real_export", [
        sys.executable, str(scripts / "export_preview.py"), "--svg", str(run1 / f"{case_id}.svg"),
        "--output-dir", str(run1), "--dpi", str(args.dpi), "--spec", str(run1 / "spec.json"), "--source-map", str(run1 / "source_map.json"),
    ])
    execute("output_audit", [
        sys.executable, str(scripts / "audit_outputs.py"), "--svg", str(run1 / f"{case_id}.svg"),
        "--source-map", str(run1 / "source_map.json"), "--export-check", str(run1 / "export_check.json"),
        "--reproducibility", str(repro), "--spec", str(run1 / "spec.json"), "--out", str(run1 / "self_check.json"),
    ])
    write_json(work / "efficiency.json", {
        "generation_runs": 2, "rework_rounds": 0, "redraw_rounds": 0, "export_runs": 1,
        "notes": ["Observed self-test workflow: two clean generations and one export_preview invocation; no corrective or manual redraw round."],
    })
    execute("finalize_result", [
        sys.executable, str(scripts / "finalize_result.py"), "--case", str(example / "case.json"), "--output-dir", str(run1),
        "--efficiency", str(work / "efficiency.json"), "--allow-partial",
    ])

    edit = work / "edit"
    write_json(edit / "operations.json", {
        "operations": [{"op": "add_text", "parent": "annotation", "id": "editorial-note", "x": 80, "y": 120, "text": "合成示例", "font_size": 14}],
        "source_map_additions": [],
    })
    execute("edit_mode_preservation", [
        sys.executable, str(scripts / "svg_edit.py"), "--input", str(run1 / f"{case_id}.svg"),
        "--operations", str(edit / "operations.json"), "--output", str(edit / f"{case_id}.svg"),
        "--source-map-in", str(run1 / "source_map.json"), "--source-map-out", str(edit / "source_map.json"),
        "--change-log-out", str(edit / "change_log.json"), "--case-id", case_id,
    ])
    execute("edit_mode_quality", [
        sys.executable, str(scripts / "quality_checks.py"), "--svg", str(edit / f"{case_id}.svg"), "--spec", str(run1 / "spec.json"),
        "--source-map", str(edit / "source_map.json"), "--out", str(edit / "quality.json"),
    ])
    edit_log = read_json(edit / "change_log.json") if (edit / "change_log.json").exists() else {}
    outcomes["edit_mode_preservation"] = outcomes["edit_mode_preservation"] and not edit_log.get("preservation", {}).get("unexpected_changes")

    negative = work / "negative"
    negative.mkdir()
    ET.register_namespace("", SVG)
    svg_tree = ET.parse(run1 / f"{case_id}.svg")
    changed = False
    for group in svg_tree.getroot().iter(f"{{{SVG}}}g"):
        if group.get("id", "").startswith("legend-group-"):
            rect = next((e for e in group if e.tag == f"{{{SVG}}}rect"), None)
            if rect is not None:
                rect.set("fill", "#D55E00" if rect.get("fill") != "#D55E00" else "#0072B2")
                changed = True
                break
    if not changed:
        raise RuntimeError("Could not inject legend mismatch")
    mismatch_svg = negative / "legend-mismatch.svg"
    svg_tree.write(mismatch_svg, encoding="utf-8", xml_declaration=True)
    legend_proc = execute("negative_legend_mismatch", [
        sys.executable, str(scripts / "quality_checks.py"), "--svg", str(mismatch_svg), "--spec", str(run1 / "spec.json"),
        "--source-map", str(run1 / "source_map.json"), "--out", str(negative / "legend_check.json"),
    ], expected=(1,))
    legend_detail = read_json(negative / "legend_check.json") if (negative / "legend_check.json").exists() else {}
    outcomes["negative_legend_mismatch"] = legend_proc.returncode == 1 and legend_detail.get("legend_consistency", {}).get("status") == "fail"

    broken_map = copy.deepcopy(read_json(run1 / "source_map.json"))
    broken_map["records"] = broken_map["records"][:-1]
    write_json(negative / "source-map-missing-record.json", broken_map)
    coverage_proc = execute("negative_source_coverage", [
        sys.executable, str(scripts / "quality_checks.py"), "--svg", str(run1 / f"{case_id}.svg"), "--spec", str(run1 / "spec.json"),
        "--source-map", str(negative / "source-map-missing-record.json"), "--out", str(negative / "coverage_check.json"),
    ], expected=(1,))
    coverage_detail = read_json(negative / "coverage_check.json") if (negative / "coverage_check.json").exists() else {}
    outcomes["negative_source_coverage"] = coverage_proc.returncode == 1 and coverage_detail.get("coverage_report", {}).get("status") == "fail"

    broken_spec = copy.deepcopy(read_json(run1 / "spec.json"))
    broken_spec["data"][0]["verbatim"]["value"] = "9.99"
    write_json(negative / "wrong-verbatim-spec.json", broken_spec)
    execute("negative_verbatim_mismatch", [
        sys.executable, str(scripts / "generator_template.py"), "--spec", str(negative / "wrong-verbatim-spec.json"), "--output-dir", str(negative / "wrong-verbatim-output"),
    ], expected=(2,))

    result = read_json(run1 / "result.json") if (run1 / "result.json").exists() else {}
    outcomes["result_delivery_success"] = result.get("status") == "success"
    write_json(work / "self_test_commands.json", commands)
    report = {
        "schema_version": "1.0.0",
        "status": "pass" if all(outcomes.values()) else "fail",
        "root": str(root), "work_dir": str(work),
        "synthetic_example_only": True,
        "outcomes": outcomes,
        "result_status": result.get("status"),
        "reproducibility_status": read_json(repro).get("status") if repro.exists() else None,
        "command_log": str(work / "self_test_commands.json"),
        "note": "Pass covers this executable example and failure injection only; it is not a platform score or scientific-correctness proof.",
    }
    write_json(work / "self_test_report.json", report)
    print(json.dumps({"status": report["status"], "outcomes": outcomes, "report": str(work / "self_test_report.json")}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, ET.ParseError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2)
