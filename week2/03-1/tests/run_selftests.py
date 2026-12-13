#!/usr/bin/env python3
"""Run synthetic, reversible tests for the pathway Skill; no official case data used."""
from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "scripts" / "pathway_tool.py"
EXAMPLES = ROOT / "examples"
FIXTURES = ROOT / "tests" / "fixtures"
SVG_NS = "http://www.w3.org/2000/svg"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Optional real browser executable for PNG/PDF export tests")
    parser.add_argument("--exporter", choices=["auto", "cairosvg", "rsvg-convert", "inkscape", "browser", "matplotlib"], default="auto", help="Exporter used for the real PNG/PDF test")
    parser.add_argument("--report", help="Optional path for the JSON test report")
    parser.add_argument("--work-dir", help="Optional existing writable directory; useful under restrictive sandboxes")
    args = parser.parse_args()
    if args.work_dir and not Path(args.work_dir).is_dir():
        parser.error("--work-dir must name an existing directory")
    tests = []

    def record(name, passed, details=""):
        status = "skipped" if passed is None else ("passed" if passed else "failed")
        tests.append({"name": name, "passed": passed, "status": status, "details": details})

    def run(command, expected=0):
        result = subprocess.run([sys.executable, str(TOOL), *map(str, command)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=180, check=False)
        if isinstance(expected, int):
            expected = {expected}
        if result.returncode not in expected:
            raise AssertionError(f"Command {command} exited {result.returncode}, expected {expected}: {result.stdout[-1500:]} {result.stderr[-1500:]}")
        return result

    temporary_context = contextlib.nullcontext(args.work_dir) if args.work_dir else tempfile.TemporaryDirectory(prefix="pathway-synthetic-selftest-")
    with temporary_context as temporary:
        temp = Path(temporary)
        minimal = load(EXAMPLES / "minimal_model.json")
        minimal_path = temp / "minimal.json"
        write(minimal_path, minimal)

        try:
            result = run(["check", "--model", minimal_path])
            report = json.loads(result.stdout)
            record("minimal_model_validation", report["valid"] and report["counts"]["entities"] == 3)
        except Exception as exc:
            record("minimal_model_validation", False, str(exc))

        svg_a = temp / "render-a" / "pathway.svg"
        try:
            run(["render", "--model", minimal_path, "--out", temp / "render-a"])
            run(["render", "--model", minimal_path, "--out", temp / "render-b"])
            svg_b = temp / "render-b" / "pathway.svg"
            root = ET.parse(svg_a).getroot()
            ids = [element.get("id") for element in root.iter() if element.get("id")]
            record("deterministic_repeat_render", digest(svg_a) == digest(svg_b))
            record("editable_svg_structure", not list(root.iter(f"{{{SVG_NS}}}image")) and len(ids) == len(set(ids)) and "node-E1" in ids and "edge-R2" in ids)
        except Exception as exc:
            record("deterministic_repeat_render", False, str(exc))
            record("editable_svg_structure", False, str(exc))

        try:
            branch_path = FIXTURES / "branch_feedback.json"
            run(["render", "--model", branch_path, "--out", temp / "branch"])
            text = (temp / "branch" / "pathway.svg").read_text(encoding="utf-8")
            record("branch_and_feedback_semantics", "edge-R5" in text and "marker-bar" in text and "feedback inhibition" in text and "C " in text)
        except Exception as exc:
            record("branch_and_feedback_semantics", False, str(exc))

        try:
            compartment_path = FIXTURES / "compartments_encoding.json"
            run(["render", "--model", compartment_path, "--out", temp / "compartments"])
            text = (temp / "compartments" / "pathway.svg").read_text(encoding="utf-8")
            root = ET.parse(temp / "compartments" / "pathway.svg").getroot()
            gene = next(element for element in root.iter() if element.get("id") == "text-E5")
            record("compartments_and_gene_typography", all(f"compartment-C_{name}" in text for name in ("OUT", "MEM", "CYTO", "NUC")) and gene.get("font-style") == "italic")
            record("numeric_encoding_and_legend", "legend-data-gradient" in text and "legend-node-size" in text and "data-value-expression=\"-1.5\"" in text and "data-field=\"confidence\"" in text)
            factor = next(element for element in root.iter() if element.get("id") == "text-E4")
            receptor = next(element for element in root.iter() if element.get("id") == "text-E2")
            shape = next(element for element in root.iter() if element.get("id") == "shape-E4")
            factor_lines = [child.text for child in list(factor)]
            receptor_lines = [child.text for child in list(receptor)]
            font_size = float(factor.get("font-size"))
            baseline = float(factor.get("y"))
            within_vertical_bounds = baseline - font_size >= float(shape.get("y")) and baseline + 2 * font_size * 1.2 + font_size * 0.25 <= float(shape.get("y")) + float(shape.get("height"))
            record("whole_word_labels_within_nodes", factor_lines == ["Example", "transcription", "factor"] and receptor_lines == ["Example", "receptor"] and within_vertical_bounds)
        except Exception as exc:
            record("compartments_and_gene_typography", False, str(exc))
            record("numeric_encoding_and_legend", False, str(exc))
            record("whole_word_labels_within_nodes", False, str(exc))

        try:
            ambiguous = copy.deepcopy(minimal)
            extra = copy.deepcopy(ambiguous["entities"][1])
            extra["id"] = "E4"
            extra["entity_type"] = "gene"
            ambiguous["entities"].append(extra)
            path = temp / "ambiguous.json"
            write(path, ambiguous)
            report = json.loads(run(["check", "--model", path]).stdout)
            record("gene_protein_ambiguity_warning", report["valid"] and any(item["code"] == "AMBIGUOUS_LABEL" for item in report["warnings"]))
        except Exception as exc:
            record("gene_protein_ambiguity_warning", False, str(exc))

        try:
            unknown = copy.deepcopy(minimal)
            unknown["relations"][1]["direction"] = "unknown"
            path = temp / "unknown-invalid.json"
            write(path, unknown)
            result = run(["check", "--model", path], expected=2)
            record("unknown_direction_requires_record", any(item["code"] == "UNCERTAINTY_REQUIRED" for item in json.loads(result.stdout)["errors"]))
            unknown["uncertainties"].append({"id": "U1", "category": "unresolved_judgement", "subject_id": "R2", "issue": "Synthetic unknown direction.", "status": "unresolved"})
            write(path, unknown)
            run(["render", "--model", path, "--out", temp / "unknown"])
            text = (temp / "unknown" / "pathway.svg").read_text(encoding="utf-8")
            record("unknown_direction_visual_semantics", "stroke-dasharray=\"8 5\"" in text and "activates ?" in text)
        except Exception as exc:
            record("unknown_direction_requires_record", False, str(exc))
            record("unknown_direction_visual_semantics", False, str(exc))

        try:
            unsourced = copy.deepcopy(minimal)
            unsourced["entities"][0]["source_refs"] = []
            path = temp / "unsourced.json"
            write(path, unsourced)
            result = run(["check", "--model", path], expected=2)
            record("unsourced_entity_rejected", any(item["code"] == "SOURCE_REFS_REQUIRED" for item in json.loads(result.stdout)["errors"]))
        except Exception as exc:
            record("unsourced_entity_rejected", False, str(exc))

        try:
            conflict = load(FIXTURES / "compartments_encoding.json")
            conflict["entities"][0]["data"]["expression"] = 9
            path = temp / "encoding-conflict.json"
            write(path, conflict)
            result = run(["check", "--model", path], expected=2)
            record("data_domain_conflict_rejected", any(item["code"] == "ENCODING_RANGE" for item in json.loads(result.stdout)["errors"]))
        except Exception as exc:
            record("data_domain_conflict_rejected", False, str(exc))

        try:
            font = copy.deepcopy(minimal)
            font["layout"]["font_family"] = "DefinitelyMissingSyntheticFont"
            path = temp / "font.json"
            write(path, font)
            report = json.loads(run(["check", "--model", path]).stdout)
            record("unverified_font_warning", any(item["code"] == "FONT_NOT_VERIFIED" for item in report["warnings"]))
        except Exception as exc:
            record("unverified_font_warning", False, str(exc))

        try:
            operations = {
                "case_id": "synthetic-minimal-001",
                "operations": [{
                    "op": "replace_text", "target_id": "node-E1", "old": "Synthetic", "new": "Edited",
                    "reason": "Synthetic source-preserving edit test",
                    "source_refs": [{"source_id": "S1", "locator": "synthetic sentence 1"}]
                }]
            }
            operations_path = temp / "edits.json"
            write(operations_path, operations)
            run(["edit", "--source", svg_a, "--model", minimal_path, "--operations", operations_path, "--out", temp / "edited.svg", "--report", temp / "edit-report.json"])
            edit_report = load(temp / "edit-report.json")
            edited_text = (temp / "edited.svg").read_text(encoding="utf-8")
            record("source_preserving_edit", edit_report["source_preservation"]["passed"] and "Edited" in edited_text and "Example effector" in edited_text and not edit_report["unexpected_changed_ids"])
            bad = copy.deepcopy(operations)
            bad["operations"][0]["old"] = "Text that does not exist"
            write(temp / "bad-edit.json", bad)
            run(["edit", "--source", svg_a, "--model", minimal_path, "--operations", temp / "bad-edit.json", "--out", temp / "should-not-exist.svg", "--report", temp / "bad-edit-report.json"], expected=1)
            record("failed_edit_does_not_broaden_scope", not (temp / "should-not-exist.svg").exists())
        except Exception as exc:
            record("source_preserving_edit", False, str(exc))
            record("failed_edit_does_not_broaden_scope", False, str(exc))

        try:
            values = {"editable_source": "pathway.svg", "exports": {"png": None, "pdf": None}, "source_records": "sources.json", "modification_records": []}
            write(temp / "contract-values.json", values)
            run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", temp / "contract-values.json", "--out", temp / "render-a"], expected=3)
            result = load(temp / "render-a" / "result.json")
            record("empty_exports_cannot_be_complete", result["status"] == "partial" and "EXPORT_REPORT_MISSING" in {item["code"] for item in result["finalization_issues"]})
        except Exception as exc:
            record("empty_exports_cannot_be_complete", False, str(exc))

        try:
            run(["render", "--model", minimal_path, "--out", temp / "partial"])
            write(temp / "partial-values.json", {"editable_source": "pathway.svg"})
            run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", temp / "partial-values.json", "--out", temp / "partial", "--allow-partial"])
            result = load(temp / "partial" / "result.json")
            record("missing_contract_fields_honest_partial", result["status"] == "partial" and result["exports"] is None and set(result["missing_contract_fields"]) == {"exports", "source_records", "modification_records"})
        except Exception as exc:
            record("missing_contract_fields_honest_partial", False, str(exc))

        try:
            run(["export", "--svg", svg_a, "--out-dir", temp / "export-failure", "--formats", "png", "--exporter", "none", "--report", temp / "export-failure.json"], expected=4)
            report = load(temp / "export-failure.json")
            record("export_failure_is_explicit", not report["valid"] and report["exports"]["png"]["status"] == "failed" and not (temp / "export-failure" / "pathway.png").exists())
        except Exception as exc:
            record("export_failure_is_explicit", False, str(exc))

        try:
            export_options = ["--exporter", args.exporter]
            if args.browser:
                export_options += ["--browser", args.browser]
            detect = subprocess.run([sys.executable, str(TOOL), "export", "--svg", svg_a, "--out-dir", temp / "real-export", "--formats", "png,pdf", "--report", temp / "real-export.json", *export_options], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=240, check=False)
            if detect.returncode == 4 and not args.browser and args.exporter == "auto":
                record("real_png_pdf_export", None, "SKIPPED: no working exporter detected; failure-path test still executed")
            else:
                if detect.returncode != 0:
                    raise AssertionError(f"Export exited {detect.returncode}: {detect.stdout[-1800:]} {detect.stderr[-1000:]}")
                report = load(temp / "real-export.json")
                png = temp / "real-export" / "pathway.png"
                pdf = temp / "real-export" / "pathway.pdf"
                passed = report["exports"]["png"]["checks"]["width"] == 1400 and report["exports"]["png"]["checks"]["height"] == 800 and png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" and pdf.read_bytes()[:5] == b"%PDF-"
                record("real_png_pdf_export", passed, json.dumps({key: value["exporter"] for key, value in report["exports"].items()}))
        except Exception as exc:
            record("real_png_pdf_export", False, str(exc))

    summary = {"synthetic_only": True, "total": len(tests), "passed": sum(test["status"] == "passed" for test in tests), "failed": sum(test["status"] == "failed" for test in tests), "skipped": sum(test["status"] == "skipped" for test in tests), "tests": tests, "note": "These are engineering self-tests, not platform scores or official-case results."}
    if args.report:
        write(args.report, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
