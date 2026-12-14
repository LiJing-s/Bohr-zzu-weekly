#!/usr/bin/env python3
"""Synthetic local regression tests; no official case, whiteboard, or Harness."""
from __future__ import annotations
import csv
import hashlib
import importlib.util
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
from diagram_tool import FLOW_COLORS, GLYPH_NAMES, load_json, nice_ticks, render_svg, validate_ir, validate_output_contract  # noqa: E402
from export_svg import png_record, set_png_dpi  # noqa: E402
from quality_audit import on_boundary  # noqa: E402


def run_script(name: str, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPTS / name), *map(str, args)], cwd=str(cwd or ROOT), env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=120, check=False)


def base_ir(case_id: str = "synthetic-bare") -> dict:
    return {
        "schema_version": "source-bound-diagram/v2", "case_id": case_id, "title": "Synthetic test", "diagram_type": "workflow",
        "source_register": [{"id": "s", "file": "synthetic.md", "locator": "synthetic sentence"}],
        "entities": [{"id": "A", "label": "A", "kind": "process", "source_refs": ["s"]}, {"id": "B", "label": "B", "kind": "process", "source_refs": ["s"]}],
        "connections": [], "steps": [], "flows": [], "data_series": [],
    }


def connection(cid: str = "AB", **kwargs) -> dict:
    item = {"id": cid, "from": "A", "to": "B", "kind": "material", "direction": "forward", "source_refs": ["s"], "evidence_status": "explicit"}
    item.update(kwargs)
    return item


class SkillTests(unittest.TestCase):
    def setUp(self) -> None:
        self.work = ROOT.parent / "test-workspace-v2" / f"{self._testMethodName}-{uuid.uuid4().hex}"
        self.work.mkdir(parents=True, exist_ok=False)

    def run_minimal(self, name: str = "out", cwd: Path | None = None):
        output = self.work / name
        proc = run_script("diagram_tool.py", "run", "--case", MINIMAL / "case.json", "--ir", MINIMAL / "ir.json", "--output", output, cwd=cwd)
        return proc, output

    def write_ir(self, ir: dict, name: str = "case-ir.json") -> Path:
        path = self.work / name
        path.write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")
        return path

    def test_01_minimal_generation_provenance_and_glyphs(self) -> None:
        proc, output = self.run_minimal()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = load_json(output / "result.json")
        master = output / result["primary_result"]["editable_svg"]
        self.assertEqual(master.name, "synthetic-minimal-001.svg")
        for name in (master, output / "ir.validated.json", output / "source_map.json", output / "validation.json", output / "render_report.json", output / "changes.json", output / "result.json"):
            self.assertTrue(name.is_file(), str(name))
        svg = master.read_text(encoding="utf-8")
        ET.fromstring(svg)
        for layer in ("layer-title", "layer-panels", "layer-connections", "layer-entities", "layer-annotations", "layer-legend"):
            self.assertIn(f'id="{layer}"', svg)
        self.assertIn('data-glyph="pump"', svg)
        self.assertIn('data-element-id="F1"', svg)
        source_map = load_json(output / "source_map.json")
        self.assertEqual(source_map["coverage"]["coverage_ratio"], 1.0)
        self.assertGreaterEqual(source_map["coverage"]["total_elements"], 19)
        self.assertIn("flow", {row["element_type"] for row in source_map["elements"]})
        self.assertIn("annotation", {row["element_type"] for row in source_map["elements"]})

    def test_02_repeatability_and_repro_report(self) -> None:
        first, out1 = self.run_minimal("first", cwd=self.work)
        other = self.work / "other-cwd"; other.mkdir()
        second, out2 = self.run_minimal("second", cwd=other)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual((out1 / "diagram.svg").read_bytes(), (out2 / "diagram.svg").read_bytes())
        report = self.work / "reproducibility.json"
        proc = run_script("repro_check.py", "--case", MINIMAL / "case.json", "--ir", MINIMAL / "ir.json", "--output", report)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = load_json(report)
        self.assertEqual(data["status"], "passed")
        self.assertEqual(len(data["comparisons"]), 6)
        self.assertTrue(all(x["byte_identical"] for x in data["comparisons"]))

    def test_03_missing_evidence_bad_endpoint_and_source_file_fail(self) -> None:
        ir = load_json(MINIMAL / "ir.json")
        ir["entities"][0]["source_refs"] = []
        ir["connections"][0]["to"] = "NOT-IN-SOURCE"
        report = validate_ir(ir)
        self.assertIn("missing_source_refs", {e["code"] for e in report["errors"]})
        self.assertIn("connection_endpoint", {e["code"] for e in report["errors"]})
        valid = load_json(MINIMAL / "ir.json")
        valid["source_register"][0]["file"] = "absent.md"
        proc = run_script("diagram_tool.py", "run", "--case", MINIMAL / "case.json", "--ir", self.write_ir(valid), "--output", self.work / "missing-source")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("source_file_missing", {e["code"] for e in load_json(self.work / "missing-source" / "validation.json")["errors"]})

    def test_04_source_excerpt_and_hash_are_checked(self) -> None:
        ir = load_json(MINIMAL / "ir.json")
        ir["source_register"][0]["excerpt"] = "This quotation is not present."
        proc = run_script("diagram_tool.py", "run", "--case", MINIMAL / "case.json", "--ir", self.write_ir(ir), "--output", self.work / "bad-quote")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("source_excerpt_mismatch", {e["code"] for e in load_json(self.work / "bad-quote" / "validation.json")["errors"]})

    def test_05_case_id_mismatch_cleans_stale_outputs(self) -> None:
        proc, output = self.run_minimal("stale")
        self.assertEqual(proc.returncode, 0)
        ir = load_json(MINIMAL / "ir.json"); ir["case_id"] = "wrong-case"
        proc = run_script("diagram_tool.py", "run", "--case", MINIMAL / "case.json", "--ir", self.write_ir(ir), "--output", output)
        self.assertEqual(proc.returncode, 2)
        self.assertFalse((output / "diagram.svg").exists())
        self.assertIn("case_id_mismatch", {e["code"] for e in load_json(output / "result.json")["errors"]})

    def test_06_forward_reverse_and_bidirectional_ports(self) -> None:
        ir = load_json(MINIMAL / "ir.json")
        forward = next(c for c in ir["connections"] if c["id"] == "feed-to-pump")
        forward["direction"] = "reverse"
        ir["ports"].append({"id": "F1-in", "entity_id": "F1", "label": "return inlet", "direction": "in", "source_refs": ["src-material-p1"]})
        forward["from_port"], forward["to_port"] = "F1-in", "P1-out"
        self.assertEqual(validate_ir(ir)["status"], "passed", validate_ir(ir)["errors"])
        svg, report = render_svg(ir)
        route = next(r for r in report["routes"] if r["connection_id"] == "feed-to-pump")
        self.assertEqual((route["start_entity"], route["end_entity"]), ("P1", "F1"))
        bare = base_ir()
        bare["entities"][0]["id"] = "A"; bare["entities"][1]["id"] = "B"
        bare["ports"] = [{"id": "pa", "entity_id": "A", "direction": "out", "source_refs": ["s"]}, {"id": "pb", "entity_id": "B", "direction": "in", "source_refs": ["s"]}]
        bare["connections"] = [connection(from_port="pa", to_port="pb", direction="bidirectional")]
        bare["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["AB"], "source_refs": ["s"]}]
        self.assertIn("port_direction_mismatch", {e["code"] for e in validate_ir(bare)["errors"]})

    def test_07_parallel_and_reciprocal_edges_have_distinct_routes(self) -> None:
        ir = base_ir()
        ir["connections"] = [connection("AB"), connection("AB2", label="second"), connection("BA", **{"from": "B", "to": "A"})]
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["AB", "AB2", "BA"], "source_refs": ["s"]}]
        self.assertEqual(validate_ir(ir)["status"], "passed", validate_ir(ir)["errors"])
        _, report = render_svg(ir)
        paths = [json.dumps(r["points"]) for r in report["routes"]]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertTrue(all(not r["unrelated_node_collisions"] for r in report["routes"]))

    def test_08_self_loop_stays_inside_canvas(self) -> None:
        ir = base_ir()
        ir["entities"] = [{"id": "A", "label": "Recycle A", "kind": "process", "position": {"x": 0, "y": 0}, "source_refs": ["s"]}]
        ir["connections"] = [connection("loop", to="A", role="recycle")]
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["loop"], "source_refs": ["s"]}]
        svg, _ = render_svg(ir)
        root = ET.fromstring(svg)
        path = next(e for e in root.iter() if e.tag.endswith("path") and e.attrib.get("d", "").startswith("M 220"))
        nums = [float(x) for x in __import__("re").findall(r"-?\d+(?:\.\d+)?", path.attrib["d"])]
        self.assertGreaterEqual(min(nums), 0)
        self.assertLessEqual(max(nums), float(root.attrib["width"]) + float(root.attrib["height"]))

    def test_09_unknown_direction_requires_element_specific_uncertainty(self) -> None:
        ir = base_ir(); ir["connections"] = [connection(direction="unknown")]
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["AB"], "source_refs": ["s"]}]
        self.assertIn("uncertainty_not_listed", {e["code"] for e in validate_ir(ir)["errors"]})
        ir["uncertainties"] = [{"code": "direction", "affected_elements": ["AB"], "message": "Synthetic unknown direction"}]
        self.assertEqual(validate_ir(ir)["status"], "passed")

    def test_10_flow_coverage_and_annotation_refs_are_mandatory(self) -> None:
        ir = base_ir(); ir["connections"] = [connection()]
        self.assertIn("unassigned_flow_connection", {e["code"] for e in validate_ir(ir)["errors"]})
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["AB"], "source_refs": ["s"]}]
        ir["annotations"] = [{"id": "a", "text": "note", "source_refs": ["unknown"]}]
        self.assertIn("unknown_source_ref", {e["code"] for e in validate_ir(ir)["errors"]})

    def test_11_malicious_ids_cannot_inject_svg_attributes(self) -> None:
        ir = base_ir(); malicious = 'x" onload="AUDIT_INJECTED'
        ir["connections"] = [connection(malicious)]
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": [malicious], "source_refs": ["s"]}]
        ir["data_series"] = [{"id": malicious, "label": "series", "x": [0, 1], "y": [1, 2], "source_refs": ["s"], "chart_type": "line"}]
        svg, _ = render_svg(ir)
        root = ET.fromstring(svg)
        self.assertFalse(any("onload" in e.attrib for e in root.iter()))

    def test_12_nonfinite_json_and_duplicate_keys_fail(self) -> None:
        path = self.work / "nonfinite.json"; path.write_text('{"x": 1e400}', encoding="utf-8")
        with self.assertRaises(ValueError): load_json(path)
        path.write_text('{"x": 1, "x": 2}', encoding="utf-8")
        with self.assertRaises(ValueError): load_json(path)

    def test_13_line_order_and_trajectory_semantics(self) -> None:
        ir = base_ir(); ir["entities"] = []
        ir["data_series"] = [{"id": "s1", "label": "trace", "x": [0, 2, 1], "y": [1, 2, 3], "source_refs": ["s"], "chart_type": "line"}]
        self.assertIn("line_x_order", {e["code"] for e in validate_ir(ir)["errors"]})
        ir["data_series"][0]["chart_type"] = "trajectory"
        self.assertEqual(validate_ir(ir)["status"], "passed")

    def test_14_bar_zero_and_outer_bounds(self) -> None:
        ir = base_ir(); ir["entities"] = []
        ir["data_series"] = [{"id": "bars", "label": "zero", "x": [0, 1], "y": [0, 0], "source_refs": ["s"], "chart_type": "bar"}]
        svg, _ = render_svg(ir)
        root = ET.fromstring(svg)
        group = next(e for e in root.iter() if e.attrib.get("data-series-id") == "bars")
        bars = [e for e in group.iter() if e.tag.endswith("rect")]
        self.assertTrue(all(float(e.attrib["height"]) == 0 for e in bars))
        self.assertTrue(all(float(e.attrib["x"]) >= 0 for e in bars))

    def test_15_grouped_bars_require_common_categories(self) -> None:
        ir = base_ir(); ir["entities"] = []
        ir["data_series"] = [
            {"id": "a", "label": "a", "x": [0, 1], "y": [1, 2], "source_refs": ["s"], "chart_type": "bar"},
            {"id": "b", "label": "b", "x": [0, 2], "y": [1, 2], "source_refs": ["s"], "chart_type": "bar"},
        ]
        self.assertIn("bar_categories", {e["code"] for e in validate_ir(ir)["errors"]})

    def test_16_table_values_and_chart_render(self) -> None:
        table = self.work / "synthetic.csv"
        with table.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["time_s", "temp_A", "temp_B"]); writer.writeheader()
            writer.writerows([{"time_s": "0", "temp_A": "300", "temp_B": "301"}, {"time_s": "10", "temp_A": "310.5", "temp_B": "309"}, {"time_s": "20", "temp_A": "322", "temp_B": "320"}])
        fragment = self.work / "series.json"
        proc = run_script("table_to_series.py", "--input", table, "--x", "time_s", "--series", "A=temp_A", "--series", "B=temp_B", "--x-label", "Time (s)", "--y-label", "Temperature (K)", "--source-id", "src-csv", "--locator", "CSV time_s,temp_A,temp_B", "--output", fragment)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = load_json(fragment)
        self.assertEqual(data["data_series"][0]["y"], [300.0, 310.5, 322.0])
        ir = base_ir("synthetic-chart"); ir["diagram_type"] = "chart"; ir["entities"] = []; ir["source_register"] = [data["source"]]; ir["data_series"] = data["data_series"]
        target = self.work / "chart.svg"
        proc = run_script("diagram_tool.py", "render", "--ir", self.write_ir(ir), "--output", target, "--report", self.work / "chart-report.json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("310.5", target.read_text(encoding="utf-8"))
        self.assertEqual(nice_ticks(298.24, 323.76), [300, 305, 310, 315, 320])

    def test_17_nonnumeric_table_fails_without_imputation(self) -> None:
        table = self.work / "missing.csv"; table.write_text("time,value\n0,1\n1,not reported\n", encoding="utf-8")
        proc = run_script("table_to_series.py", "--input", table, "--x", "time", "--series", "v=value", "--source-id", "s", "--locator", "synthetic table", "--output", self.work / "bad-series.json")
        self.assertEqual(proc.returncode, 2)
        self.assertFalse((self.work / "bad-series.json").exists())

    def test_18_source_preserving_tspan_edit(self) -> None:
        original = self.work / "original.svg"
        original.write_text('<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><!--keep--><g id="layer"><text id="label" font-size="18"><tspan id="line1">Old</tspan><tspan id="line2"> label</tspan></text><rect id="box" width="10" height="10"/></g></svg>', encoding="utf-8")
        before = hashlib.sha256(original.read_bytes()).hexdigest()
        operations = self.work / "edits.json"
        operations.write_text(json.dumps({"operations": [{"op": "set_text", "target_id": "label", "value": "Valve V2", "source_refs": ["src-revision"], "rationale": "Synthetic revision"}]}), encoding="utf-8")
        edited, report = self.work / "edited.svg", self.work / "changes.json"
        proc = run_script("edit_svg.py", "--input", original, "--operations", operations, "--output", edited, "--report", report)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        text = edited.read_text(encoding="utf-8")
        self.assertIn('id="line1"', text); self.assertIn('id="line2"', text); self.assertIn("<!--keep-->", text)
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), before)
        self.assertEqual(load_json(report)["non_target_semantic_changes"], [])

    def test_19_editor_rejects_drawing_replacement_and_detached_targets(self) -> None:
        original = self.work / "source.svg"; original.write_text('<svg xmlns="http://www.w3.org/2000/svg"><g id="group"><rect id="r" width="5" height="5"/></g></svg>', encoding="utf-8")
        ops = self.work / "ops.json"; ops.write_text(json.dumps([{"op": "set_text", "target_id": "group", "value": "bad", "source_refs": ["s"], "rationale": "test"}]), encoding="utf-8")
        proc = run_script("edit_svg.py", "--input", original, "--operations", ops, "--output", self.work / "out.svg", "--report", self.work / "report.json")
        self.assertEqual(proc.returncode, 2)
        self.assertFalse((self.work / "out.svg").exists())

    def test_20_editor_path_alias_preserves_original(self) -> None:
        original = self.work / "source.svg"; original.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text id="t">Original</text></svg>', encoding="utf-8")
        before = original.read_bytes()
        ops = self.work / "ops.json"; ops.write_text(json.dumps([{"op": "set_text", "target_id": "t", "value": "Changed", "source_refs": ["s"], "rationale": "test"}]), encoding="utf-8")
        proc = run_script("edit_svg.py", "--input", original, "--operations", ops, "--output", self.work / "out.svg", "--report", original)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(original.read_bytes(), before)

    def test_21_renderer_unavailable_is_honest_failure(self) -> None:
        proc, output = self.run_minimal("export-source"); self.assertEqual(proc.returncode, 0)
        proc = run_script("export_svg.py", "--input", output / "synthetic-minimal-001.svg", "--output-dir", output, "--renderer", "none", "--report", output / "export_check.json")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(load_json(output / "export_check.json")["status"], "unavailable")
        self.assertFalse((output / "synthetic-minimal-001.png").exists())

    def test_22_export_rejects_external_references(self) -> None:
        source = self.work / "external.svg"; source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><image href="file:///etc/passwd"/></svg>', encoding="utf-8")
        proc = run_script("export_svg.py", "--input", source, "--output-dir", self.work, "--report", self.work / "external-report.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("non-raster SVG reference", load_json(self.work / "external-report.json")["errors"][0]["message"])

    @unittest.skipUnless(importlib.util.find_spec("cairosvg"), "CairoSVG not installed in development environment")
    def test_23_real_export_is_300dpi_and_pdf_parseable(self) -> None:
        proc, output = self.run_minimal("real-export"); self.assertEqual(proc.returncode, 0)
        proc = run_script("export_svg.py", "--input", output / "synthetic-minimal-001.svg", "--output-dir", output, "--renderer", "cairosvg", "--report", output / "export_check.json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = load_json(output / "export_check.json")
        png = next(e for e in report["exports"] if e["format"] == "png")
        pdf = next(e for e in report["exports"] if e["format"] == "pdf")
        self.assertGreaterEqual(png["effective_dpi"], 300)
        self.assertEqual(pdf["page_count"], 1)
        self.assertTrue(pdf["fonts"]["all_fonts_embedded"])

    def test_24_quality_audit_and_finalizer_require_native_review(self) -> None:
        proc, output = self.run_minimal("quality"); self.assertEqual(proc.returncode, 0)
        proc = run_script("export_svg.py", "--input", output / "synthetic-minimal-001.svg", "--output-dir", output, "--report", output / "export_check.json")
        if proc.returncode != 0:
            self.skipTest("No local renderer")
        self.assertEqual(run_script("repro_check.py", "--case", MINIMAL / "case.json", "--ir", MINIMAL / "ir.json", "--output", output / "reproducibility.json").returncode, 0)
        self.assertEqual(run_script("review_template.py", "--case", MINIMAL / "case.json", "--ir", output / "ir.validated.json", "--output", output).returncode, 0)
        audit = run_script("quality_audit.py", "--case", MINIMAL / "case.json", "--output", output)
        self.assertEqual(audit.returncode, 2)
        report = load_json(output / "quality_audit.json")
        self.assertIn("native_page_review_pending", {x["code"] for x in report["pending"]})
        result = load_json(output / "result.json"); result["status"] = "completed"; result["scientific_judgment"] = {"assessment": "Synthetic test only"}
        content = self.work / "completed.json"; content.write_text(json.dumps(result), encoding="utf-8")
        final = run_script("case_tool.py", "finalize", "--case", MINIMAL / "case.json", "--output", output, "--content", content)
        self.assertEqual(final.returncode, 2)
        self.assertEqual(load_json(output / "result.json")["status"], "partial")

    def test_25_finalizer_rejects_svg_masquerading_as_export(self) -> None:
        proc, output = self.run_minimal("false-complete"); self.assertEqual(proc.returncode, 0)
        result = load_json(output / "result.json")
        result["status"] = "completed"; result["scientific_judgment"] = {"assessment": "test"}
        result["artifacts"].append({"kind": "preview", "path": "diagram.svg"})
        content = self.work / "false.json"; content.write_text(json.dumps(result), encoding="utf-8")
        final = run_script("case_tool.py", "finalize", "--case", MINIMAL / "case.json", "--output", output, "--content", content)
        self.assertEqual(final.returncode, 2)
        self.assertIn("false_export", {e["code"] for e in load_json(output / "finalization_errors.json")["errors"]})

    def test_26_output_contract_types_and_optional_null(self) -> None:
        case = {"output_contract": {"type": "object", "properties": {"case_id": {"type": "string"}, "optional_note": {"type": ["string", "null"]}}, "required": ["case_id"]}}
        self.assertEqual(validate_output_contract(case, {"case_id": "x", "optional_note": None}), [])
        self.assertTrue(validate_output_contract(case, {"case_id": None, "optional_note": None}))

    def test_27_glyph_library_and_generator_are_synchronized(self) -> None:
        library = load_json(ROOT / "assets" / "glyph_library.json")
        self.assertEqual(set(library["glyphs"]), GLYPH_NAMES)
        layouts = load_json(ROOT / "assets" / "layout_templates.json")
        self.assertIn("technical_route_stages", layouts["templates"])
        self.assertIn("mechanism_panels", layouts["templates"])

    def test_28_tampered_source_map_rows_and_register_fail(self) -> None:
        proc, output = self.run_minimal("tampered-map"); self.assertEqual(proc.returncode, 0)
        source_map = load_json(output / "source_map.json")
        source_map["case_id"] = "wrong"; source_map["source_register"] = []
        source_map["elements"][0]["source_refs"] = []; source_map["elements"][0]["sources"] = []
        (output / "source_map.json").write_text(json.dumps(source_map), encoding="utf-8")
        proc = run_script("quality_audit.py", "--case", MINIMAL / "case.json", "--output", output)
        self.assertEqual(proc.returncode, 2)
        codes = {e["code"] for e in load_json(output / "quality_audit.json")["errors"]}
        self.assertIn("source_map_binding", codes); self.assertIn("source_map_row_mismatch", codes)

    def test_29_empty_reproducibility_cannot_pass(self) -> None:
        proc, output = self.run_minimal("empty-repro"); self.assertEqual(proc.returncode, 0)
        ir = load_json(output / "ir.validated.json")
        canonical = hashlib.sha256(json.dumps(ir, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        (output / "reproducibility.json").write_text(json.dumps({"status": "passed", "ir_canonical_sha256": canonical, "runs": [], "comparisons": []}), encoding="utf-8")
        run_script("quality_audit.py", "--case", MINIMAL / "case.json", "--output", output)
        self.assertIn("reproducibility_shape", {e["code"] for e in load_json(output / "quality_audit.json")["errors"]})

    def test_30_empty_passed_review_is_rejected(self) -> None:
        proc, output = self.run_minimal("empty-review"); self.assertEqual(proc.returncode, 0)
        self.assertEqual(run_script("review_template.py", "--case", MINIMAL / "case.json", "--ir", output / "ir.validated.json", "--output", output).returncode, 0)
        review = load_json(output / "page_review.json")
        review["case_id"] = "wrong"; review["reviewer"] = "negative control"; review["overall_status"] = "passed"; review["scientific_judgment"] = "invalid fixture"
        for page in review["pages"]:
            page["artifact"] = "absent.file"; page["sha256"] = "0" * 64; page["checks"] = {}
        (output / "page_review.json").write_text(json.dumps(review), encoding="utf-8")
        run_script("quality_audit.py", "--case", MINIMAL / "case.json", "--output", output)
        codes = {e["code"] for e in load_json(output / "quality_audit.json")["errors"]}
        self.assertIn("review_case_binding", codes); self.assertIn("review_artifact_binding", codes); self.assertIn("review_checklist", codes)

    def test_31_obstacle_detour_remains_inside_canvas(self) -> None:
        ir = base_ir()
        ir["entities"] = [
            {"id": "A", "label": "A", "kind": "process", "position": {"x": 0, "y": 0}, "source_refs": ["s"]},
            {"id": "B", "label": "Obstacle", "kind": "process", "position": {"x": 0, "y": 200}, "source_refs": ["s"]},
            {"id": "C", "label": "C", "kind": "process", "position": {"x": 0, "y": 400}, "source_refs": ["s"]},
        ]
        ir["connections"] = [connection("AC", to="C")]
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["AC"], "source_refs": ["s"]}]
        _, report = render_svg(ir)
        points = report["routes"][0]["points"]
        self.assertTrue(all(0 <= x <= report["canvas"]["width"] and 0 <= y <= report["canvas"]["height"] for x, y in points))
        self.assertEqual(report["routes"][0]["unrelated_node_collisions"], [])

    def test_32_high_port_count_stays_attached(self) -> None:
        ir = base_ir()
        ir["ports"] = []
        for index in range(12):
            ir["ports"].extend([{"id": f"a{index}", "entity_id": "A", "direction": "out", "source_refs": ["s"]}, {"id": f"b{index}", "entity_id": "B", "direction": "in", "source_refs": ["s"]}])
        ir["connections"] = [connection(from_port="a11", to_port="b11")]
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["AB"], "source_refs": ["s"]}]
        _, report = render_svg(ir)
        route = report["routes"][0]
        self.assertTrue(on_boundary(route["points"][0], report["boxes"]["A"]))
        self.assertTrue(on_boundary(route["points"][-1], report["boxes"]["B"]))

    @unittest.skipUnless(importlib.util.find_spec("cairosvg"), "CairoSVG not installed")
    def test_33_png_phys_chunk_is_unique_and_replaced(self) -> None:
        proc, output = self.run_minimal("phys"); self.assertEqual(proc.returncode, 0)
        proc = run_script("export_svg.py", "--input", output / "synthetic-minimal-001.svg", "--output-dir", output, "--formats", "png", "--report", output / "export_check.json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        png = output / "synthetic-minimal-001.png"
        set_png_dpi(png, 72); set_png_dpi(png, 300)
        record = png_record(png)
        self.assertEqual(record["chunks"].count("pHYs"), 1)
        self.assertAlmostEqual(record["physical_dpi"], 300, places=2)

    def test_34_external_stylesheet_is_rejected(self) -> None:
        source = self.work / "style.svg"; source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><style>@import "https://example.invalid/x.css";</style></svg>', encoding="utf-8")
        proc = run_script("export_svg.py", "--input", source, "--output-dir", self.work, "--report", self.work / "style-report.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("stylesheet", load_json(self.work / "style-report.json")["errors"][0]["message"])

    def test_35_duplicate_bar_categories_fail(self) -> None:
        ir = base_ir(); ir["entities"] = []
        ir["data_series"] = [{"id": "bars", "label": "bars", "x": [0, 0, 1], "y": [1, 9, 2], "source_refs": ["s"], "chart_type": "bar"}]
        self.assertIn("duplicate_bar_category", {e["code"] for e in validate_ir(ir)["errors"]})

    def test_36_panel_membership_is_bidirectional(self) -> None:
        ir = load_json(MINIMAL / "ir.json")
        ir["panels"] = [{"id": "panel", "label": "Panel", "entity_ids": ["F1"], "source_refs": ["src-material-p1"]}]
        ir["entities"][1]["panel_id"] = "panel"
        self.assertIn("panel_membership_mismatch", {e["code"] for e in validate_ir(ir)["errors"]})

    def test_37_prolog_epilog_and_mixed_text_removal_are_preserved(self) -> None:
        original = self.work / "full-document.svg"
        original.write_text('<?xml version="1.0"?>\n<?xml-stylesheet href="#local"?>\n<!--before-->\n<svg xmlns="http://www.w3.org/2000/svg"><text id="label">Before<tspan id="drop">Drop</tspan>After</text></svg>\n<!--after-->\n', encoding="utf-8")
        ops = self.work / "remove.json"; ops.write_text(json.dumps([{"op": "remove_element", "target_id": "drop", "source_refs": ["s"], "rationale": "synthetic mixed-content removal"}]), encoding="utf-8")
        output = self.work / "edited.svg"
        proc = run_script("edit_svg.py", "--input", original, "--operations", ops, "--output", output, "--report", self.work / "remove-report.json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        text = output.read_text(encoding="utf-8")
        self.assertIn("BeforeAfter", text); self.assertIn("<!--before-->", text); self.assertIn("<!--after-->", text); self.assertIn("<?xml-stylesheet", text)

    def test_38_malformed_enum_types_return_diagnostics(self) -> None:
        ir = base_ir(); ir["entities"] = []
        ir["data_series"] = [{"id": "s1", "label": "bad", "x": [0], "y": [1], "source_refs": ["s"], "chart_type": []}]
        try:
            report = validate_ir(ir)
        except TypeError as exc:
            self.fail(f"validate_ir leaked TypeError: {exc}")
        self.assertIn("chart_type", {e["code"] for e in report["errors"]})

    def test_39_result_sources_must_match_current_ir(self) -> None:
        proc, output = self.run_minimal("source-result-binding"); self.assertEqual(proc.returncode, 0)
        result = load_json(output / "result.json"); result["sources"] = []
        (output / "result.json").write_text(json.dumps(result), encoding="utf-8")
        proc = run_script("case_tool.py", "audit", "--case", MINIMAL / "case.json", "--output", output)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("sources_binding", {e["code"] for e in load_json(output / "result_audit.json")["errors"]})

    def test_40_duplicate_run_identity_cannot_pass(self) -> None:
        proc, output = self.run_minimal("run-identity"); self.assertEqual(proc.returncode, 0)
        self.assertEqual(run_script("repro_check.py", "--case", MINIMAL / "case.json", "--ir", MINIMAL / "ir.json", "--output", output / "reproducibility.json").returncode, 0)
        repro = load_json(output / "reproducibility.json"); repro["runs"][1] = dict(repro["runs"][0])
        (output / "reproducibility.json").write_text(json.dumps(repro), encoding="utf-8")
        run_script("quality_audit.py", "--case", MINIMAL / "case.json", "--output", output)
        self.assertIn("reproducibility_run_identity", {e["code"] for e in load_json(output / "quality_audit.json")["errors"]})

    def test_41_self_loop_declared_ports_are_rendered_and_auditable(self) -> None:
        ir = base_ir()
        ir["entities"] = [{"id": "A", "label": "A", "kind": "process", "source_refs": ["s"]}]
        ir["ports"] = [{"id": "pout", "entity_id": "A", "direction": "out", "source_refs": ["s"]}, {"id": "pin", "entity_id": "A", "direction": "in", "source_refs": ["s"]}]
        ir["connections"] = [{"id": "loop", "from": "A", "to": "A", "from_port": "pout", "to_port": "pin", "kind": "material", "direction": "forward", "evidence_status": "explicit", "source_refs": ["s"]}]
        ir["flows"] = [{"id": "f", "kind": "material", "connection_refs": ["loop"], "source_refs": ["s"]}]
        svg, report = render_svg(ir); points = report["routes"][0]["points"]
        self.assertTrue(points); self.assertEqual(svg.count("data-port-id="), 2)
        self.assertTrue(on_boundary(points[0], report["boxes"]["A"])); self.assertTrue(on_boundary(points[-1], report["boxes"]["A"]))
        self.assertTrue(all(0 <= x <= report["canvas"]["width"] and 0 <= y <= report["canvas"]["height"] for x, y in points))

    def test_42_escaped_external_css_is_rejected(self) -> None:
        source = self.work / "escaped-style.svg"
        source.write_text(r'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><style>@\69 mport "//evil.example/x.css";</style></svg>', encoding="utf-8")
        proc = run_script("export_svg.py", "--input", source, "--output-dir", self.work, "--report", self.work / "escaped-style-report.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("stylesheet", load_json(self.work / "escaped-style-report.json")["errors"][0]["message"])


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SkillTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(json.dumps({"suite": "synthetic_local_only_v2", "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors), "official_harness": "not_run"}, ensure_ascii=False))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
