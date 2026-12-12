#!/usr/bin/env python3
"""Run the built-in synthetic examples end-to-end and report pass/fail.

This is a self-contained regression check for the Skill's own capabilities. It
never runs or claims official platform cases. Exit code is non-zero when any
built-in example fails.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS.parent
ASSETS = SKILL_DIR / "assets"


def run(name: str, script: str, args: list[str]) -> dict:
    command = [sys.executable, str(SCRIPTS / script), *args]
    completed = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return {"name": name, "script": script, "exit": completed.returncode,
            "stdout": completed.stdout.strip()[-500:], "stderr": completed.stderr.strip()[-500:]}


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="weekly-skill-selfcheck-"))
    out = work / "out"
    out.mkdir(parents=True)
    tests = [
        run("inspect-inputs", "inspect_inputs.py",
            ["--input-dir", str(ASSETS), "--work-dir", str(work / "inspect"),
             "--report", str(work / "inspect" / "inventory.json")]),
        run("relation-generate", "spec_to_svg.py",
            ["--spec", str(ASSETS / "synthetic_relation_spec.json"), "--out", str(out / "relation.svg"),
             "--validation-report", str(work / "relation.json"), "--force"]),
        run("grouped-generate", "spec_to_svg.py",
            ["--spec", str(ASSETS / "synthetic_grouped_spec.json"), "--out", str(out / "grouped.svg"),
             "--validation-report", str(work / "grouped.json"), "--force"]),
        run("directed-layout", "spec_to_svg.py",
            ["--spec", str(ASSETS / "synthetic_directed_spec.json"), "--out", str(out / "directed.svg"),
             "--validation-report", str(work / "directed.json"), "--force"]),
        run("size-proportional", "spec_to_svg.py",
            ["--spec", str(ASSETS / "synthetic_size_spec.json"), "--out", str(out / "size.svg"),
             "--validation-report", str(work / "size.json"), "--force"]),
        run("audit-size", "audit_figure.py",
            ["--svg", str(out / "size.svg"), "--source", str(ASSETS / "synthetic_size_spec.json"),
             "--report", str(work / "audit-size.json")]),
        run("chart-generate", "plot_chart.py",
            ["--data", str(ASSETS / "synthetic_chart.csv"), "--config", str(ASSETS / "synthetic_chart_config.json"),
             "--presets", str(ASSETS / "presets.json"), "--out", str(out / "chart.svg"),
             "--report", str(work / "chart.json"), "--force"]),
        run("edit-preserve", "edit_svg.py",
            ["--input", str(ASSETS / "synthetic_edit_input.svg"), "--operations", str(ASSETS / "synthetic_edit_operations.json"),
             "--out", str(out / "edited.svg"), "--report", str(work / "edit.json"), "--force"]),
        run("render", "render_and_verify.py",
            ["--svg", str(out / "relation.svg"), "--out-dir", str(out), "--name", "relation",
             "--formats", "png,pdf", "--png-width", "1200", "--renderer", "auto",
             "--report", str(work / "render.json"), "--force"]),
        run("pipeline", "run_pipeline.py",
            ["--case", str(ASSETS / "synthetic_case.json"), "--spec", str(ASSETS / "synthetic_relation_spec.json"),
             "--output-dir", str(work / "pipeline-out"), "--work-dir", str(work / "pipeline-work"),
             "--formats", "png,pdf", "--png-width", "1200", "--renderer", "auto",
             "--report", str(work / "pipeline.json")]),
        run("chart-pipeline", "run_pipeline.py",
            ["--case", str(ASSETS / "synthetic_case.json"), "--chart-data", str(ASSETS / "synthetic_chart.csv"),
             "--chart-config", str(ASSETS / "synthetic_chart_config.json"),
             "--output-dir", str(work / "chart-pipeline-out"), "--work-dir", str(work / "chart-pipeline-work"),
             "--formats", "png,pdf", "--png-width", "1200", "--renderer", "auto",
             "--report", str(work / "chart-pipeline.json")]),
        run("compose-panels", "compose_panels.py",
            ["--inputs", f"{out / 'relation.svg'},{out / 'chart.svg'}", "--out", str(out / "composed.svg"),
             "--title", "Synthetic composed figure", "--report", str(work / "compose.json"), "--force"]),
        run("audit-relation", "audit_figure.py",
            ["--svg", str(out / "relation.svg"), "--source", str(ASSETS / "synthetic_relation_spec.json"),
             "--report", str(work / "audit-relation.json")]),
        run("audit-chart", "audit_figure.py",
            ["--svg", str(out / "chart.svg"), "--source", str(ASSETS / "synthetic_chart_config.json"),
             "--data", str(ASSETS / "synthetic_chart.csv"), "--report", str(work / "audit-chart.json")]),
        run("caption-generate", "generate_caption.py",
            ["--manifest", str(ASSETS / "synthetic_caption_manifest.json"), "--out", str(out / "caption.md"),
             "--report", str(work / "caption.json"), "--force"]),
        run("compare-deterministic", "compare_outputs.py",
            ["--baseline-svg", str(work / "pipeline-out" / "figure.svg"),
             "--candidate-svg", str(work / "pipeline-out" / "figure.svg"),
             "--source", str(ASSETS / "synthetic_relation_spec.json"),
             "--baseline-result", str(work / "pipeline-out" / "result.json"),
             "--candidate-result", str(work / "pipeline-out" / "result.json"),
             "--baseline-output-root", str(work / "pipeline-out"),
             "--candidate-output-root", str(work / "pipeline-out"),
             "--report", str(work / "comparison.json")]),
    ]
    comparison_report = work / "comparison.json"
    if comparison_report.exists():
        comparison = json.loads(comparison_report.read_text(encoding="utf-8"))
        if comparison.get("score_delta_candidate_minus_baseline") != 0:
            for test in tests:
                if test["name"] == "compare-deterministic":
                    test["exit"] = 1
                    test["stderr"] += " identical inputs did not produce zero delta"
    failures = [t for t in tests if t["exit"] != 0]
    summary = {"status": "success" if not failures else "failed",
               "tests": len(tests), "passed": len(tests) - len(failures), "failed": len(failures),
               "results": tests}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for failure in failures:
        print(f"FAIL {failure['name']}: exit={failure['exit']}\n{failure['stdout']}\n{failure['stderr']}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
