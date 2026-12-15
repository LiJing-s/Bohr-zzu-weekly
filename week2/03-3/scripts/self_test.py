#!/usr/bin/env python3
"""Positive and negative executable checks; no official case data."""
import base64
import copy
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from diagram_lib import audit_bundle, build_render, file_sha256, finalize_result, inspect_exports, render_package, reproduce_bundle, write_json  # noqa: E402
from edit_lib import edit_svg, reproduce_edit  # noqa: E402
from input_lib import build_input_manifest  # noqa: E402


FIXTURE = ROOT / "examples" / "minimal"


def read(name):
    return json.loads((FIXTURE / name).read_text(encoding="utf-8"))


class DiagramTests(unittest.TestCase):
    def setUp(self):
        self.case = read("case.json")
        self.entities = read("entities.json")
        self.relations = read("relations.json")
        self.source_map = read("source_map.json")
        self.layout = read("layout.json")
        self.temp = tempfile.TemporaryDirectory(prefix="sourcebound-tests-")

    def tearDown(self):
        self.temp.cleanup()

    def inputs(self):
        return self.case, self.entities, self.relations, self.source_map, self.layout

    def configure_network(self, names, edges):
        self.entities["entities"] = [
            {"id": name, "name": name, "source_name": name, "entity_type": "protein", "species": "synthetic", "compartment": "cytoplasm", "aliases": [], "external_ids": [], "membrane_spanning": False, "measurements": []}
            for name in names
        ]
        self.relations["relations"] = [
            {"id": f"R_{left}_{right}", "source": left, "target": right, "type": "activation", "direction": "directed", "evidence": "direct", "confidence": "high", "feedback": False, "source_ids": ["DEMO_SOURCE"]}
            for left, right in edges
        ]
        self.source_map["elements"] = [
            *[{"element_id": name, "kind": "entity", "source_ids": ["DEMO_SOURCE"], "check": "pass", "confidence": "high", "note": "synthetic topology test"} for name in names],
            *[{"element_id": relation["id"], "kind": "relation", "source_ids": ["DEMO_SOURCE"], "check": "pass", "confidence": "high", "note": "synthetic topology test"} for relation in self.relations["relations"]],
        ]
        self.layout["compartments"] = [{"id": "cytoplasm", "label": "Cytoplasm", "kind": "cytoplasm"}]
        self.layout["nodes"] = []
        self.layout["visual_encodings"] = []

    def finalizer_hash_fixture(self):
        """Hash-only finalizer fixture, not an export-format validation test."""
        output = Path(self.temp.name) / "binding"
        rendered = render_package(*self.inputs(), output)
        self.assertIsNotNone(rendered["svg"], rendered["audit"])
        for name in ("entities.json", "relations.json", "source_map.json"):
            write_json(output / name, getattr(self, "source_map" if name == "source_map.json" else name[:-5]))
        repro = reproduce_bundle(*self.inputs(), output / "reproducibility.json")
        png, pdf = output / "hash-only.png", output / "hash-only.pdf"
        png.write_bytes(b"hash-only-png")
        pdf.write_bytes(b"hash-only-pdf")
        svg = output / "synthetic-minimal-001.svg"
        export = {"case_id": "synthetic-minimal-001", "status": "pass", "files": {
            "svg": {"path": str(svg), "sha256": file_sha256(svg)},
            "png": {"path": str(png), "sha256": file_sha256(png)},
            "pdf": {"path": str(pdf), "sha256": file_sha256(pdf)},
        }}
        write_json(output / "export_check.json", export)
        draft = {"case_id": "synthetic-minimal-001", "editable_source": svg.name, "exports": {"svg": svg.name, "png": png.name, "pdf": pdf.name}, "entities": "entities.json", "relations": "relations.json", "source_map": "source_map.json", "audit_report": "audit_report.json", "export_check": "export_check.json", "sources": ["source_map.json"], "status": "pending", "uncertainty": [], "change_log": [], "reproducibility": "reproducibility.json"}
        return output, draft, rendered["audit"], export, repro

    def failures(self):
        return {issue["code"] for issue in audit_bundle(*self.inputs())["issues"] if issue["severity"] == "fail"}

    def test_fixture_has_no_audit_failure(self):
        report = audit_bundle(*self.inputs())
        self.assertEqual(report["summary"]["fail"], 0, report["issues"])
        self.assertEqual(report["summary"]["source_coverage_actual"], 5)

    def test_svg_is_layered_editable_and_semantic(self):
        rendered = build_render(*self.inputs())
        self.assertIsNotNone(rendered["svg"], rendered["audit"])
        svg = rendered["svg"]
        self.assertIn('<g id="entities"', svg)
        self.assertIn('<g id="relations"', svg)
        self.assertIn('<g id="legend"', svg)
        self.assertIn('<g id="entity-RECEPTOR_DEMO"', svg)
        self.assertIn('<g id="relation-R_DEMO_ACTIVATION"', svg)
        self.assertIn('<text', svg)
        self.assertNotIn('<image', svg)
        self.assertIn('class="relation-terminal activation"', svg)
        self.assertIn('data-case-id="synthetic-minimal-001"', svg)

    def test_membrane_placement_is_a_hard_gate(self):
        self.entities["entities"][1]["compartment"] = "cytoplasm"
        self.assertIn("MEMBRANE_ENTITY_MISPLACED", self.failures())
        self.assertIsNone(build_render(*self.inputs())["svg"])

    def test_binding_cannot_be_a_directed_activation(self):
        self.relations["relations"][0]["type"] = "binding"
        self.assertIn("BINDING_DIRECTION", self.failures())

    def test_unknown_direction_cannot_keep_specific_type(self):
        self.relations["relations"][0]["direction"] = "uncertain"
        self.assertIn("DIRECTION_SEMANTICS", self.failures())
        self.assertIn("UNCERTAIN_TYPED_EDGE", self.failures())

    def test_missing_relation_source_map_is_a_hard_gate(self):
        self.source_map["elements"] = self.source_map["elements"][:-1]
        self.assertIn("SOURCE_MAP_COVERAGE", self.failures())

    def test_unsourced_number_is_rejected(self):
        self.entities["entities"][2]["measurements"].append({"field": "expression", "value": 2.5, "source_ids": []})
        self.assertIn("UNSOURCED_MEASUREMENT", self.failures())

    def test_unmarked_feedback_cycle_is_rejected(self):
        relation = {"id": "R_UNMARKED_CYCLE", "source": "EFFECTOR_DEMO", "target": "LIGAND_DEMO", "type": "activation", "direction": "directed", "evidence": "direct", "confidence": "high", "feedback": False, "source_ids": ["DEMO_SOURCE"]}
        self.relations["relations"].append(relation)
        self.source_map["elements"].append({"element_id": relation["id"], "kind": "relation", "source_ids": ["DEMO_SOURCE"], "check": "pass", "confidence": "high", "note": "negative test fixture"})
        self.assertIn("FEEDBACK_UNMARKED", self.failures())

    def test_binding_cannot_be_labelled_directed_feedback(self):
        self.relations["relations"][0].update({"type": "binding", "direction": "undirected", "feedback": True})
        self.assertIn("FEEDBACK_NOT_DIRECTED", self.failures())

    def test_inhibition_bar_and_binding_circles_are_distinct(self):
        self.relations["relations"][0].update({"type": "binding", "direction": "undirected"})
        self.relations["relations"][1].update({"type": "inhibition"})
        svg = build_render(*self.inputs())["svg"]
        self.assertIn('class="relation-terminal binding"', svg)
        self.assertIn('<line class="relation-terminal inhibition"', svg)
        self.assertNotIn('class="relation-terminal activation"', svg)

    def test_marked_feedback_cycle_is_retained(self):
        relation = {"id": "R_MARKED_FEEDBACK", "source": "EFFECTOR_DEMO", "target": "LIGAND_DEMO", "type": "inhibition", "direction": "directed", "evidence": "direct", "confidence": "high", "feedback": True, "source_ids": ["DEMO_SOURCE"]}
        self.relations["relations"].append(relation)
        self.source_map["elements"].append({"element_id": relation["id"], "kind": "relation", "source_ids": ["DEMO_SOURCE"], "check": "pass", "confidence": "high", "note": "synthetic feedback fixture"})
        rendered = build_render(*self.inputs())
        self.assertIsNotNone(rendered["svg"], rendered["audit"])
        edge = next(e for e in rendered["layout"]["edges"] if e["id"] == relation["id"])
        self.assertTrue(edge["feedback"])
        self.assertIn(" C ", edge["path"])
        self.assertIn("feedback", edge["label"])

    def test_transport_requires_matching_state_compartments(self):
        self.relations["relations"][0].update({"type": "transport", "from_compartment": "extracellular", "to_compartment": "cytoplasm"})
        failures = self.failures()
        self.assertIn("TRANSPORT_TARGET_MISMATCH", failures)

    def test_gene_typography_is_not_protein_typography(self):
        self.entities["entities"][2]["entity_type"] = "gene"
        self.relations["relations"][1]["type"] = "expression"
        svg = build_render(*self.inputs())["svg"]
        group = svg.split('id="entity-EFFECTOR_DEMO"', 1)[1].split('</g>', 1)[0]
        self.assertIn('font-style="italic"', group)

    def test_custom_position_cannot_escape_compartment(self):
        self.layout["nodes"] = [{"entity_id": "EFFECTOR_DEMO", "x": 100, "y": 100}]
        self.assertIn("CUSTOM_POSITION_COMPARTMENT", self.failures())

    def test_source_backed_data_encoding_has_matching_legend(self):
        self.entities["entities"][2]["measurements"].append({"field": "expression", "value": 2.5, "unit": "demo-unit", "source_ids": ["DEMO_SOURCE"]})
        encoding = {"id": "ENC_DEMO", "channel": "fill", "measurement_field": "expression", "scale": "linear", "domain": [0, 5], "range": ["#FFFFFF", "#2166AC"], "source_ids": ["DEMO_SOURCE"]}
        self.layout["visual_encodings"] = [encoding]
        self.source_map["elements"].append({"element_id": "ENC_DEMO", "kind": "legend", "source_ids": ["DEMO_SOURCE"], "check": "pass", "confidence": "high", "note": "synthetic scale rule"})
        rendered = build_render(*self.inputs())
        self.assertIsNotNone(rendered["svg"], rendered["audit"])
        node = next(n for n in rendered["layout"]["nodes"] if n["entity_id"] == "EFFECTOR_DEMO")
        data_entry = next(e for e in rendered["legend"]["entries"] if e["key"] == "ENC_DEMO")
        self.assertEqual(node["encodings"][0]["mapped"], node["fill"])
        self.assertEqual(len(data_entry["stops"]), 3)

    def test_two_render_reproducibility_is_real(self):
        report_path = Path(self.temp.name) / "repro.json"
        report = reproduce_bundle(*self.inputs(), report_path)
        self.assertTrue(report["passed"], report)
        self.assertTrue(report_path.is_file())
        self.assertEqual(report["runs"][0]["svg_sha256"], report["runs"][1]["svg_sha256"])

    def test_render_writes_contract_files(self):
        output = Path(self.temp.name) / "out"
        rendered = render_package(*self.inputs(), output)
        self.assertIsNotNone(rendered["svg"])
        for name in ("synthetic-minimal-001.svg", "layout_resolved.json", "legend.json", "audit_report.json", "semantic_hashes.json"):
            self.assertTrue((output / name).is_file(), name)

    def test_source_preserving_svg_text_edit_and_reproduction(self):
        source = Path(self.temp.name) / "source" / "synthetic-minimal-001.svg"
        render_package(*self.inputs(), source.parent)
        edits = {"case_id": "synthetic-minimal-001", "operations": [{"operation_id": "EDIT_DEMO_LABEL", "target_id": "entity-EFFECTOR_DEMO", "match_text": "Effector-DEMO", "new_text": "Effector-DEMO-EDIT", "reason": "unit-test label correction", "source_ids": ["DEMO_SOURCE"]}]}
        svg, report = edit_svg(source, edits, self.source_map)
        self.assertIn("Effector-DEMO-EDIT", svg)
        self.assertIn('id="entity-LIGAND_DEMO"', svg)
        self.assertIn('id="relation-R_DEMO_ACTIVATION"', svg)
        self.assertTrue(report["source_preservation"]["passed"])
        repro = reproduce_edit(source, edits, self.source_map, Path(self.temp.name) / "edit-repro.json")
        self.assertTrue(repro["passed"])

    def test_edit_requires_registered_evidence(self):
        source = Path(self.temp.name) / "source" / "synthetic-minimal-001.svg"
        render_package(*self.inputs(), source.parent)
        edits = {"case_id": "synthetic-minimal-001", "operations": [{"operation_id": "UNSOURCED_EDIT", "match_text": "Effector-DEMO", "new_text": "Unsourced", "source_ids": []}]}
        with self.assertRaises(ValueError):
            edit_svg(source, edits, self.source_map)

    def test_failed_export_cannot_finalize_result(self):
        audit = audit_bundle(*self.inputs())
        repro = reproduce_bundle(*self.inputs(), Path(self.temp.name) / "repro-finalize.json")
        draft = {"case_id": "synthetic-minimal-001", "editable_source": "missing.svg", "exports": {}, "sources": ["source_map.json"], "status": "pending", "uncertainty": [], "change_log": [], "reproducibility": "reproducibility.json"}
        failed_export = {"case_id": "synthetic-minimal-001", "status": "fail"}
        with self.assertRaises(ValueError):
            finalize_result(self.case, draft, audit, failed_export, repro, Path(self.temp.name))
        self.assertFalse((Path(self.temp.name) / "result.json").exists())

    def test_svg_and_pdf_font_reports_do_not_overwrite_each_other(self):
        output = Path(self.temp.name) / "fonts"
        rendered = render_package(*self.inputs(), output)
        svg = output / "synthetic-minimal-001.svg"
        png = output / "tiny.png"
        png.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
        pdf = output / "minimal.pdf"
        pdf.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
        report = inspect_exports(svg, png, pdf, renderer="unit-font-regression")
        self.assertIn("requested", report["checks"]["svg_fonts"])
        self.assertNotIn("all_embedded", report["checks"]["svg_fonts"])
        self.assertIn("all_embedded", report["checks"]["pdf"]["fonts"])

    def test_node_size_legend_has_distinct_actual_glyph_sizes(self):
        self.entities["entities"][2]["measurements"].append({"field": "expression", "value": 5, "unit": "demo-unit", "source_ids": ["DEMO_SOURCE"]})
        encoding = {"id": "ENC_SIZE", "channel": "node_size", "measurement_field": "expression", "scale": "linear", "domain": [0, 5], "range": [0.5, 1.5], "source_ids": ["DEMO_SOURCE"]}
        self.layout["visual_encodings"] = [encoding]
        self.source_map["elements"].append({"element_id": "ENC_SIZE", "kind": "legend", "source_ids": ["DEMO_SOURCE"], "check": "pass", "confidence": "high", "note": "synthetic size rule"})
        rendered = build_render(*self.inputs())
        self.assertIsNotNone(rendered["svg"], rendered["audit"])
        scales = [float(x) for x in re.findall(r'class="legend-node-size-stop" data-scale="([0-9.]+)"', rendered["svg"])]
        self.assertEqual(scales, [0.5, 1.0, 1.5])
        effector = next(n for n in rendered["layout"]["nodes"] if n["entity_id"] == "EFFECTOR_DEMO")
        self.assertEqual(effector["width"], 255)

    def test_same_compartment_branch_uses_topological_rows(self):
        self.configure_network(["A", "B", "C"], [("A", "B"), ("A", "C")])
        rendered = build_render(*self.inputs())
        self.assertIsNotNone(rendered["svg"], rendered["audit"])
        nodes = {n["entity_id"]: n for n in rendered["layout"]["nodes"]}
        self.assertEqual(nodes["A"]["topology_rank"], 0)
        self.assertEqual(nodes["B"]["topology_rank"], 1)
        self.assertEqual(nodes["C"]["topology_rank"], 1)
        self.assertGreater(nodes["B"]["y"], nodes["A"]["y"])
        self.assertEqual(nodes["B"]["y"], nodes["C"]["y"])

    def test_dense_topological_chain_is_rejected_with_height_guidance(self):
        names = [f"N{i}" for i in range(8)]
        self.configure_network(names, list(zip(names, names[1:])))
        report = audit_bundle(*self.inputs())
        issue = next(i for i in report["issues"] if i["code"] == "LAYOUT_DENSE")
        self.assertIn("Increase canvas height", issue["message"])

    def test_scaled_or_custom_nodes_cannot_overlap(self):
        self.configure_network(["A", "B"], [])
        self.layout["nodes"] = [{"entity_id": "A", "x": 500, "y": 400}, {"entity_id": "B", "x": 510, "y": 410}]
        rendered = build_render(*self.inputs())
        self.assertIsNone(rendered["svg"])
        self.assertIn("NODE_OVERLAP", {i["code"] for i in rendered["audit"]["issues"]})

    def test_modification_cannot_target_gene(self):
        self.entities["entities"][2]["entity_type"] = "gene"
        self.assertIn("RELATION_ENTITY_INCOMPATIBLE", self.failures())

    def test_state_requires_parent_identity(self):
        self.entities["entities"][2]["state"] = "phosphorylated demo"
        self.assertIn("STATE_PARENT_MISSING", self.failures())

    def test_input_inventory_hashes_actual_declared_files(self):
        report = build_input_manifest(FIXTURE / "case.json", FIXTURE)
        self.assertTrue(report["summary"]["complete"], report)
        source = next(r for r in report["files"] if r["requested_path"] == "source.txt")
        self.assertEqual(source["bytes"], 185)
        self.assertEqual(source["sha256"], "2a1e55b56255a616a989eda808a80860b9f947d98694f6aa1343130c2ac7abb6")

    def test_missing_primary_source_hash_is_visible_warning(self):
        del self.source_map["sources"][0]["sha256"]
        report = audit_bundle(*self.inputs())
        self.assertEqual(report["summary"]["fail"], 0)
        self.assertIn("SOURCE_HASH_MISSING", {i["code"] for i in report["issues"] if i["severity"] == "warn"})

    def test_finalizer_accepts_matching_hash_bindings(self):
        output, draft, audit, export, repro = self.finalizer_hash_fixture()
        result = finalize_result(self.case, draft, audit, export, repro, output)
        self.assertEqual(result["status"], "complete")

    def test_finalizer_rejects_post_export_file_replacement(self):
        output, draft, audit, export, repro = self.finalizer_hash_fixture()
        (output / "synthetic-minimal-001.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "output binding failed"):
            finalize_result(self.case, draft, audit, export, repro, output)
        self.assertFalse((output / "result.json").exists())

    def test_finalizer_rejects_stale_semantic_json_copy(self):
        output, draft, audit, export, repro = self.finalizer_hash_fixture()
        changed = copy.deepcopy(self.entities)
        changed["entities"][0]["name"] = "POST_AUDIT_REPLACEMENT"
        write_json(output / "entities.json", changed)
        with self.assertRaisesRegex(ValueError, "output binding failed"):
            finalize_result(self.case, draft, audit, export, repro, output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
