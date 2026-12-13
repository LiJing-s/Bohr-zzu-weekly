#!/usr/bin/env python3
"""Synthetic local smoke tests; no official case, whiteboard, or Harness is used."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys
import unittest
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
MINIMAL = ROOT / "examples" / "minimal"
sys.path.insert(0, str(SCRIPTS))
from diagram_tool import load_json, nice_ticks, validate_ir  # noqa: E402


def run_script(name: str, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(SCRIPTS / name), *map(str, args)],
        cwd=str(cwd or ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", timeout=90, check=False,
    )


class SkillTests(unittest.TestCase):
    def setUp(self) -> None:
        # Ordinary unique directories avoid restrictive TemporaryDirectory ACLs on Windows.
        # Run artifacts remain available for inspection and are never part of the Skill package.
        self.work = ROOT.parent / "test-workspace" / f"{self._testMethodName}-{uuid.uuid4().hex}"
        self.work.mkdir(parents=True, exist_ok=False)

    def tearDown(self) -> None:
        pass

    def run_minimal(self, name: str = "out", cwd: Path | None = None) -> tuple[subprocess.CompletedProcess[str], Path]:
        output = self.work / name
        proc = run_script("diagram_tool.py", "run", "--case", MINIMAL / "case.json", "--ir", MINIMAL / "ir.json", "--output", output, cwd=cwd)
        return proc, output

    def test_minimal_generation_and_provenance(self) -> None:
        proc, output = self.run_minimal()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for name in ("diagram.svg", "ir.validated.json", "source_map.json", "validation.json", "render_report.json", "changes.json", "result.json"):
            self.assertTrue((output / name).is_file(), name)
        svg = (output / "diagram.svg").read_text(encoding="utf-8")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        for layer in ("layer-title", "layer-connections", "layer-entities", "layer-annotations", "layer-legend"):
            self.assertIn(f'id="{layer}"', svg)
        self.assertIn('data-element-id="F1"', svg)
        self.assertIn("SYNTHETIC EXAMPLE", svg)
        result = load_json(output / "result.json")
        self.assertEqual(result["case_id"], "synthetic-minimal-001")
        self.assertEqual(result["status"], "partial")
        self.assertIn("scientific_judgment", result)
        self.assertEqual(result["scientific_judgment"], {})
        source_map = load_json(output / "source_map.json")
        self.assertGreaterEqual(len(source_map["elements"]), 13)
        self.assertEqual(load_json(output / "validation.json")["scientific_semantics"], "not_determined_by_script")

    def test_repeatability_across_working_directories(self) -> None:
        first, out1 = self.run_minimal("first", cwd=self.work)
        second_cwd = self.work / "other-cwd"
        second_cwd.mkdir()
        second, out2 = self.run_minimal("second", cwd=second_cwd)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual((out1 / "diagram.svg").read_bytes(), (out2 / "diagram.svg").read_bytes())

    def test_missing_evidence_and_bad_endpoint_fail(self) -> None:
        ir = load_json(MINIMAL / "ir.json")
        ir["entities"][0]["source_refs"] = []
        ir["connections"][0]["to"] = "NOT-IN-SOURCE"
        report = validate_ir(ir)
        codes = {item["code"] for item in report["errors"]}
        self.assertEqual(report["status"], "failed")
        self.assertIn("missing_source_refs", codes)
        self.assertIn("connection_endpoint", codes)
        bad_path = self.work / "bad.json"
        bad_path.write_text(json.dumps(ir), encoding="utf-8")
        proc = run_script("diagram_tool.py", "validate", "--ir", bad_path, "--report", self.work / "bad-report.json")
        self.assertEqual(proc.returncode, 2)

    def test_case_id_mismatch_preserves_partial_result(self) -> None:
        ir = load_json(MINIMAL / "ir.json")
        ir["case_id"] = "wrong-case"
        path = self.work / "wrong.json"
        path.write_text(json.dumps(ir), encoding="utf-8")
        output = self.work / "wrong-out"
        proc = run_script("diagram_tool.py", "run", "--case", MINIMAL / "case.json", "--ir", path, "--output", output)
        self.assertEqual(proc.returncode, 2)
        result = load_json(output / "result.json")
        self.assertEqual(result["status"], "partial")
        self.assertFalse((output / "diagram.svg").exists())
        self.assertIn("case_id_mismatch", {e["code"] for e in result["errors"]})

    def test_port_ownership_and_direction_are_checked(self) -> None:
        ir = load_json(MINIMAL / "ir.json")
        ir["connections"][0]["from_port"] = "P1-in"
        report = validate_ir(ir)
        self.assertIn("port_owner", {e["code"] for e in report["errors"]})
        ir = load_json(MINIMAL / "ir.json")
        ir["connections"][0]["from_port"] = "P1-out"
        report = validate_ir(ir)
        self.assertIn("port_owner", {e["code"] for e in report["errors"]})
        ir["connections"][0]["from_port"] = "F1-out"
        ir["connections"][0]["to_port"] = "F1-out"
        report = validate_ir(ir)
        self.assertIn("port_owner", {e["code"] for e in report["errors"]})

    def test_cycle_edges_remain_visible(self) -> None:
        ir = {
            "schema_version": "source-bound-diagram/v1", "case_id": "synthetic-cycle", "title": "Synthetic recycle", "diagram_type": "workflow",
            "source_register": [{"id": "s", "file": "synthetic.md", "locator": "recycle sentence"}],
            "entities": [
                {"id": "A", "label": "Reactor A", "kind": "process", "source_refs": ["s"]},
                {"id": "B", "label": "Separator B", "kind": "process", "source_refs": ["s"]},
            ],
            "connections": [
                {"id": "AB", "from": "A", "to": "B", "kind": "material", "direction": "forward", "source_refs": ["s"], "evidence_status": "explicit"},
                {"id": "BA", "from": "B", "to": "A", "kind": "material", "direction": "forward", "label": "recycle", "source_refs": ["s"], "evidence_status": "explicit"},
            ],
        }
        path = self.work / "cycle.json"
        path.write_text(json.dumps(ir), encoding="utf-8")
        target, report = self.work / "cycle.svg", self.work / "cycle-report.json"
        proc = run_script("diagram_tool.py", "render", "--ir", path, "--output", target, "--report", report)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        svg = target.read_text(encoding="utf-8")
        self.assertIn('id="conn-AB"', svg)
        self.assertIn('id="conn-BA"', svg)

    def test_source_preserving_svg_edit(self) -> None:
        original = self.work / "original.svg"
        original.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="300" height="120"><g id="layer-entities"><rect id="box" x="10" y="10" width="280" height="80" fill="#FFFFFF"/><text id="label" x="150" y="55" font-size="18">Old valve</text></g></svg>\n', encoding="utf-8")
        before_hash = hashlib.sha256(original.read_bytes()).hexdigest()
        operations = self.work / "edits.json"
        operations.write_text(json.dumps({"operations": [
            {"op": "set_text", "target_id": "label", "value": "Valve V2", "source_refs": ["src-revision"], "rationale": "Synthetic revision note names V2."},
            {"op": "set_attribute", "target_id": "box", "name": "fill", "value": "#E3F2FD", "source_refs": ["src-revision"], "rationale": "Synthetic requested highlight."},
        ]}), encoding="utf-8")
        edited, report = self.work / "edited.svg", self.work / "changes.json"
        proc = run_script("edit_svg.py", "--input", original, "--operations", operations, "--output", edited, "--report", report)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), before_hash)
        text = edited.read_text(encoding="utf-8")
        self.assertIn("Valve V2", text)
        self.assertIn('font-size="18"', text)
        self.assertIn('fill="#E3F2FD"', text)
        record = load_json(report)
        self.assertEqual(record["status"], "success")
        self.assertTrue(record["source_preservation"]["input_unchanged"])

    def test_table_values_and_chart_render(self) -> None:
        table = self.work / "synthetic.csv"
        with table.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["time_s", "temp_A", "temp_B"])
            writer.writeheader()
            writer.writerows([
                {"time_s": "0", "temp_A": "300", "temp_B": "301"},
                {"time_s": "10", "temp_A": "310.5", "temp_B": "309"},
                {"time_s": "20", "temp_A": "322", "temp_B": "320"},
            ])
        fragment = self.work / "series.json"
        proc = run_script("table_to_series.py", "--input", table, "--x", "time_s", "--series", "A=temp_A", "--series", "B=temp_B", "--label", "A=Probe A", "--label", "B=Probe B", "--x-label", "Time (s)", "--y-label", "Temperature (K)", "--source-id", "src-csv", "--locator", "synthetic CSV columns time_s,temp_A,temp_B", "--output", fragment)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = load_json(fragment)
        self.assertEqual(data["data_series"][0]["y"], [300.0, 310.5, 322.0])
        self.assertFalse(data["values_modified"])
        ir = {
            "schema_version": "source-bound-diagram/v1", "case_id": "synthetic-chart", "title": "Synthetic probe temperatures", "diagram_type": "chart",
            "canvas": {"width": 1200, "height": 800}, "source_register": [data["source"]], "entities": [], "connections": [], "data_series": data["data_series"],
        }
        ir_path = self.work / "chart.json"
        ir_path.write_text(json.dumps(ir), encoding="utf-8")
        target = self.work / "chart.svg"
        proc = run_script("diagram_tool.py", "render", "--ir", ir_path, "--output", target, "--report", self.work / "chart-report.json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        svg = target.read_text(encoding="utf-8")
        self.assertIn('id="layer-chart"', svg)
        self.assertIn("Time (s)", svg)
        self.assertIn("Temperature (K)", svg)
        self.assertIn("310.5", svg)  # exact source value retained in point title

    def test_axis_ticks_are_readable_without_changing_data_domain(self) -> None:
        self.assertEqual(nice_ticks(-0.6, 20.6), [0, 5, 10, 15, 20])
        self.assertEqual(nice_ticks(298.24, 323.76), [300, 305, 310, 315, 320])

    def test_nonnumeric_table_fails_without_imputation(self) -> None:
        table = self.work / "missing.csv"
        table.write_text("time,value\n0,1\n1,not reported\n", encoding="utf-8")
        proc = run_script("table_to_series.py", "--input", table, "--x", "time", "--series", "v=value", "--x-label", "Time", "--y-label", "Value", "--source-id", "s", "--locator", "synthetic table", "--output", self.work / "bad-series.json")
        self.assertEqual(proc.returncode, 2)
        self.assertFalse((self.work / "bad-series.json").exists())

    def test_renderer_unavailable_is_honest_failure(self) -> None:
        proc, output = self.run_minimal("export-source")
        self.assertEqual(proc.returncode, 0)
        proc = run_script("export_svg.py", "--input", output / "diagram.svg", "--output-dir", output, "--formats", "png,pdf", "--renderer", "none", "--report", output / "export_report.json")
        self.assertEqual(proc.returncode, 2)
        report = load_json(output / "export_report.json")
        self.assertEqual(report["status"], "unavailable")
        self.assertFalse((output / "diagram.png").exists())
        self.assertFalse((output / "diagram.pdf").exists())

    def test_finalizer_rejects_false_completed_status(self) -> None:
        proc, output = self.run_minimal("finalize")
        self.assertEqual(proc.returncode, 0)
        result = load_json(output / "result.json")
        result["scientific_judgment"] = {"assessment": "Synthetic relations match the synthetic material; this is not native review of an official case.", "reviewed": True}
        result["status"] = "completed"
        content = self.work / "completed-content.json"
        content.write_text(json.dumps(result), encoding="utf-8")
        rejected = run_script("case_tool.py", "finalize", "--case", MINIMAL / "case.json", "--output", output, "--content", content)
        self.assertEqual(rejected.returncode, 2)
        self.assertEqual(load_json(output / "result.json")["status"], "partial")
        self.assertIn("export_missing", {e["code"] for e in load_json(output / "finalization_errors.json")["errors"]})
        # A provenance file named source_map is not an editable master.
        result["artifacts"] = [a for a in result["artifacts"] if a["kind"] != "editable_source"] + [{"kind": "export", "path": "diagram.svg"}]
        no_master = self.work / "no-master-content.json"
        no_master.write_text(json.dumps(result), encoding="utf-8")
        rejected_master = run_script("case_tool.py", "finalize", "--case", MINIMAL / "case.json", "--output", output, "--content", no_master)
        self.assertEqual(rejected_master.returncode, 2)
        self.assertIn("editable_missing", {e["code"] for e in load_json(output / "finalization_errors.json")["errors"]})
        result["artifacts"] = [a for a in result["artifacts"] if a["kind"] != "export"] + [{"kind": "editable_source", "path": "diagram.svg"}]
        result["status"] = "partial"
        partial = self.work / "partial-content.json"
        partial.write_text(json.dumps(result), encoding="utf-8")
        accepted = run_script("case_tool.py", "finalize", "--case", MINIMAL / "case.json", "--output", output, "--content", partial)
        self.assertEqual(accepted.returncode, 0, accepted.stdout + accepted.stderr)
        audit = run_script("case_tool.py", "audit", "--case", MINIMAL / "case.json", "--output", output)
        self.assertEqual(audit.returncode, 0, audit.stdout + audit.stderr)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SkillTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps({"suite": "synthetic_local_only", "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors), "official_harness": "not_run"}, ensure_ascii=False))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
