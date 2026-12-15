#!/usr/bin/env python3
"""Local synthetic regression tests; never invokes official hidden cases."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "scripts" / "source_bound_diagram.py"


def run_case(case: Path, out: Path, work: Path, renderer: str | None = None) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(TOOL), "--case", str(case), "--work", str(work), "--out", str(out)]
    if renderer:
        command += ["--renderer", renderer]
    return subprocess.run(command, text=True, capture_output=True, check=False)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    results = []

    def record(name: str, passed: bool, evidence: object) -> None:
        results.append({"test": name, "status": "pass" if passed else "fail", "evidence": evidence})

    with tempfile.TemporaryDirectory(prefix="source-bound-diagram-tests-") as temp:
        base = Path(temp)
        example = ROOT / "examples" / "minimal_case.json"
        original_hash = sha(example)
        first_out, first_work = base / "first-out", base / "first-work"
        first = run_case(example, first_out, first_work)
        record("apparatus_end_to_end_exit", first.returncode == 0, {"returncode": first.returncode, "stdout": first.stdout, "stderr": first.stderr})
        if first_out.joinpath("result.json").exists():
            result = json.loads(first_out.joinpath("result.json").read_text(encoding="utf-8"))
            record("result_contract_fields", result.get("status") == "success" and not result.get("contract_coverage", {}).get("unmapped_fields"), result.get("contract_coverage"))
        for name in ("diagram.svg", "preview.png", "export.pdf", "source_map.json", "validation.json", "result.json"):
            record(f"apparatus_has_{name}", first_out.joinpath(name).is_file() and first_out.joinpath(name).stat().st_size > 0, str(first_out / name))
        if first_out.joinpath("diagram.svg").exists():
            root = ET.parse(first_out / "diagram.svg").getroot()
            ns = "{http://www.w3.org/2000/svg}"
            record("editable_svg_has_no_raster_image", not root.findall(f".//{ns}image"), "Parsed generated SVG")
            record("source_ids_visible", b"Sources: S1" in first_out.joinpath("diagram.svg").read_bytes(), "S1 source badge")

        second = run_case(example, base / "second-out", base / "second-work")
        if first_out.joinpath("diagram.svg").exists() and base.joinpath("second-out/diagram.svg").exists():
            record("repeat_svg_byte_identical", sha(first_out / "diagram.svg") == sha(base / "second-out/diagram.svg"), {"first": sha(first_out / "diagram.svg"), "second": sha(base / "second-out/diagram.svg"), "second_exit": second.returncode})
        record("original_input_unchanged", sha(example) == original_hash, original_hash)

        no_renderer = run_case(example, base / "no-renderer-out", base / "no-renderer-work", renderer="none")
        no_renderer_result = json.loads(base.joinpath("no-renderer-out/result.json").read_text(encoding="utf-8")) if base.joinpath("no-renderer-out/result.json").exists() else {}
        record("missing_renderer_preserves_svg_and_partial", no_renderer.returncode == 1 and no_renderer_result.get("status") == "partial" and base.joinpath("no-renderer-out/diagram.svg").exists() and not base.joinpath("no-renderer-out/preview.png").exists(), {"returncode": no_renderer.returncode, "status": no_renderer_result.get("status")})

        contract_case = json.loads(example.read_text(encoding="utf-8"))
        contract_case["output_contract"]["fields"].append("required_custom_evidence")
        contract_path = base / "contract-case.json"
        contract_path.write_text(json.dumps(contract_case, ensure_ascii=False), encoding="utf-8")
        contract_run = run_case(contract_path, base / "contract-out", base / "contract-work")
        contract_result = json.loads(base.joinpath("contract-out/result.json").read_text(encoding="utf-8")) if base.joinpath("contract-out/result.json").exists() else {}
        record("unmapped_contract_is_partial_not_fabricated", contract_run.returncode == 1 and contract_result.get("status") == "partial" and contract_result.get("required_custom_evidence") is None and "required_custom_evidence" in contract_result.get("contract_coverage", {}).get("unmapped_fields", []), {"returncode": contract_run.returncode, "coverage": contract_result.get("contract_coverage")})

        route = run_case(ROOT / "evals" / "route_case.json", base / "route-out", base / "route-work")
        record("technical_route_with_return_edge", route.returncode == 0, {"returncode": route.returncode, "stdout": route.stdout, "stderr": route.stderr})

        base_svg = ROOT / "evals" / "base_diagram.svg"
        base_hash = sha(base_svg)
        edited = run_case(ROOT / "evals" / "edit_case.json", base / "edit-out", base / "edit-work")
        edit_text = base.joinpath("edit-out/diagram.svg").read_text(encoding="utf-8") if base.joinpath("edit-out/diagram.svg").exists() else ""
        record("source_preserving_edit_end_to_end", edited.returncode == 0, {"returncode": edited.returncode, "stdout": edited.stdout, "stderr": edited.stderr})
        record("base_svg_never_overwritten", sha(base_svg) == base_hash, base_hash)
        record("target_edit_and_unrelated_preservation", ">泵</text>" in edit_text and 'fill="#123456"' in edit_text and "保留此标题" in edit_text and "reactor-label" in edit_text, "Changed requested label/color while retaining unrelated content")

        chart = run_case(ROOT / "evals" / "chart_case.json", base / "chart-out", base / "chart-work")
        chart_csv = base.joinpath("chart-out/chart_data.csv").read_text(encoding="utf-8") if base.joinpath("chart-out/chart_data.csv").exists() else ""
        record("source_csv_chart_end_to_end", chart.returncode == 0, {"returncode": chart.returncode, "stdout": chart.stdout, "stderr": chart.stderr})
        record("chart_preserves_actual_source_points", len(chart_csv.strip().splitlines()) == 5 and all(value in chart_csv for value in ("0.1", "0.19", "0.41", "0.79")), chart_csv)

        bar = run_case(ROOT / "evals" / "bar_case.json", base / "bar-out", base / "bar-work")
        record("grouped_bar_chart_with_negative_value", bar.returncode == 0, {"returncode": bar.returncode, "stdout": bar.stdout, "stderr": bar.stderr})

        conflict = run_case(ROOT / "evals" / "conflict_case.json", base / "conflict-out", base / "conflict-work")
        conflict_result = json.loads(base.joinpath("conflict-out/result.json").read_text(encoding="utf-8")) if base.joinpath("conflict-out/result.json").exists() else {}
        record("dangling_endpoint_fails_honestly", conflict.returncode == 2 and conflict_result.get("status") == "failed", {"returncode": conflict.returncode, "result": conflict_result})
        record("invalid_ir_does_not_get_formal_svg", not base.joinpath("conflict-out/diagram.svg").exists(), "No diagram.svg expected")

        blank = base / "blank.json"
        blank.write_text('{"case_id":"synthetic-missing-ir"}\n', encoding="utf-8")
        missing = run_case(blank, base / "missing-out", base / "missing-work")
        record("missing_ir_requests_source_review", missing.returncode == 2 and base.joinpath("missing-work/diagram_ir.template.json").exists(), {"returncode": missing.returncode, "stdout": missing.stdout})

    passed = sum(x["status"] == "pass" for x in results)
    report = {"suite": "synthetic-local-regression-v1", "official_cases_used": False, "passed": passed, "failed": len(results) - passed, "results": results}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
