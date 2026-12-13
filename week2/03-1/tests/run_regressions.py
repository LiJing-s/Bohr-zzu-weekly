#!/usr/bin/env python3
"""Regression tests for review-identified semantic and finalization failure paths."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", required=True, help="Existing writable directory for synthetic outputs")
    parser.add_argument("--exporter", default="matplotlib", choices=["auto", "cairosvg", "rsvg-convert", "inkscape", "browser", "matplotlib"])
    parser.add_argument("--browser")
    parser.add_argument("--report")
    args = parser.parse_args()
    work = Path(args.work_dir)
    if not work.is_dir():
        parser.error("--work-dir must exist")
    minimal = load(EXAMPLES / "minimal_model.json")
    minimal_path = work / "model.json"
    write(minimal_path, minimal)
    tests = []

    def record(name, passed, details=""):
        tests.append({"name": name, "passed": bool(passed), "details": details})

    def run(command, expected=0):
        result = subprocess.run([sys.executable, str(TOOL), *map(str, command)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=240, check=False)
        if isinstance(expected, int):
            expected = {expected}
        if result.returncode not in expected:
            raise AssertionError(f"{command} exited {result.returncode}, expected {expected}: {result.stdout[-1600:]} {result.stderr[-1000:]}")
        return result

    def export(svg, out_dir, report, expected=0, exporter=None):
        options = ["--exporter", exporter or args.exporter]
        if args.browser:
            options += ["--browser", args.browser]
        return run(["export", "--svg", svg, "--out-dir", out_dir, "--formats", "png,pdf", "--report", report, *options], expected=expected)

    values = {"editable_source": "pathway.svg", "exports": {"png": "pathway.png", "pdf": "pathway.pdf"}, "source_records": "sources.json", "modification_records": []}
    values_path = work / "values.json"
    write(values_path, values)

    try:
        run(["render", "--model", minimal_path, "--out", work / "complete"])
        export(work / "complete" / "pathway.svg", work / "complete", work / "complete" / "export_report.json")
        run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", values_path, "--out", work / "complete"])
        result = load(work / "complete" / "result.json")
        record("strict_full_pipeline_complete", result["status"] == "complete" and not result["finalization_issues"] and result["primary_result"] == "pathway.svg")
    except Exception as exc:
        record("strict_full_pipeline_complete", False, str(exc))

    try:
        null_values = {key: None for key in values}
        write(work / "null-values.json", null_values)
        run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", work / "null-values.json", "--out", work / "empty"], expected=3)
        result = load(work / "empty" / "result.json")
        codes = {item["code"] for item in result["finalization_issues"]}
        record("null_empty_result_rejected", result["status"] == "partial" and {"CONTRACT_FIELD_MISSING", "PRIMARY_SVG_MISSING", "VALIDATION_MISSING", "EXPORT_REPORT_MISSING"} <= codes)
    except Exception as exc:
        record("null_empty_result_rejected", False, str(exc))

    try:
        case = load(EXAMPLES / "minimal_case.json")
        case.pop("case_id")
        write(work / "no-identity-case.json", case)
        run(["finalize", "--model", minimal_path, "--case", work / "no-identity-case.json", "--contract-values", values_path, "--out", work / "complete"], expected=3)
        result = load(work / "complete" / "result.json")
        record("case_identity_never_falls_back_to_model", result["case_id"] is None and "CASE_ID_MISSING" in {item["code"] for item in result["finalization_issues"]})
    except Exception as exc:
        record("case_identity_never_falls_back_to_model", False, str(exc))

    try:
        collision_case = {"case_id": "synthetic-minimal-001", "output_contract": {"status": {"type": "string"}, "title": {"type": "string"}}}
        write(work / "collision-case.json", collision_case)
        write(work / "collision-values.json", {"status": "complete", "title": "Contract title retained"})
        run(["finalize", "--model", minimal_path, "--case", work / "collision-case.json", "--contract-values", work / "collision-values.json", "--out", work / "complete"], expected=3)
        result = load(work / "complete" / "result.json")
        record("contract_collision_is_explicit", result["title"] == "Contract title retained" and result["contract_results"]["status"] == "complete" and result["status"] == "partial" and "status" in result["contract_value_conflicts"])
    except Exception as exc:
        record("contract_collision_is_explicit", False, str(exc))

    try:
        model = load(FIXTURES / "compartments_encoding.json")
        extra = copy.deepcopy(model["entities"][1])
        extra.update({"id": "E6", "label": "Unassigned", "compartment": None})
        model["entities"].append(extra)
        path = work / "unknown-compartment.json"
        write(path, model)
        result = run(["check", "--model", path], expected=2)
        record("unknown_compartment_requires_uncertainty", "COMPARTMENT_UNCERTAINTY_REQUIRED" in {item["code"] for item in json.loads(result.stdout)["errors"]})
        model["uncertainties"].append({"id": "U6", "category": "unresolved_judgement", "subject_id": "E6", "issue": "Synthetic compartment is unspecified.", "status": "unresolved"})
        write(path, model)
        run(["render", "--model", path, "--out", work / "unknown-compartment"])
        text = (work / "unknown-compartment" / "pathway.svg").read_text(encoding="utf-8")
        record("unknown_compartment_has_separate_region", "compartment-__unspecified__" in text and "Unspecified compartment" in text and 'id="node-E6"' in text)
    except Exception as exc:
        record("unknown_compartment_requires_uncertainty", False, str(exc))
        record("unknown_compartment_has_separate_region", False, str(exc))

    try:
        model = copy.deepcopy(minimal)
        model["relations"][1]["direction"] = "unknown"
        model["uncertainties"].append({"id": "U1", "category": "unresolved_judgement", "subject_id": "R2", "issue": "Synthetic unknown direction.", "status": "unresolved"})
        write(work / "unknown-direction.json", model)
        run(["render", "--model", work / "unknown-direction.json", "--out", work / "unknown-direction"])
        root = ET.parse(work / "unknown-direction" / "pathway.svg").getroot()
        path = next(element for element in root.iter() if element.get("id") == "path-R2")
        text = (work / "unknown-direction" / "pathway.svg").read_text(encoding="utf-8")
        record("unknown_direction_has_no_target_marker", "marker-end" not in path.attrib and "marker-start" not in path.attrib and path.get("stroke-dasharray") == "8 5" and "legend-unknown_direction" in text)
    except Exception as exc:
        record("unknown_direction_has_no_target_marker", False, str(exc))

    try:
        model = copy.deepcopy(minimal)
        model["relations"][0]["direction"] = "directed"
        write(work / "directed-binding.json", model)
        result = run(["check", "--model", work / "directed-binding.json"], expected=2)
        record("directed_binding_rejected", "DIRECTION_RELATION_COMPATIBILITY" in {item["code"] for item in json.loads(result.stdout)["errors"]})
    except Exception as exc:
        record("directed_binding_rejected", False, str(exc))

    try:
        operations = {"case_id": "synthetic-minimal-001", "operations": [{"op": "replace_text", "target_id": "node-E1", "old": "Synthetic", "new": "Edited", "reason": "Synthetic regression edit", "source_refs": [{"source_id": "S1", "locator": "synthetic sentence 1"}]}]}
        write(work / "edit-ops.json", operations)
        run(["edit", "--source", work / "complete" / "pathway.svg", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--operations", work / "edit-ops.json", "--out", work / "edited" / "pathway.svg", "--report", work / "edited" / "change_records.json"])
        export(work / "edited" / "pathway.svg", work / "edited", work / "edited" / "export_report.json")
        edit_values = dict(values)
        edit_values["modification_records"] = ["change_records.json"]
        write(work / "edit-values.json", edit_values)
        run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", work / "edit-values.json", "--out", work / "edited", "--edit-report", work / "edited" / "change_records.json"])
        result = load(work / "edited" / "result.json")
        record("edit_report_enters_final_result", result["status"] == "complete" and any(item.get("id") == "edit_1" for item in result["change_records"]) and result["edit_provenance"]["source_preservation"]["passed"] and result["validation"]["source_preservation"]["passed"])
    except Exception as exc:
        record("edit_report_enters_final_result", False, str(exc))

    try:
        bad = {"case_id": "synthetic-minimal-001", "operations": [{"op": "replace_text", "target_id": "node-E1", "old": "Synthetic", "new": "Bad", "reason": "Invalid source test", "source_refs": [{"source_id": "S999", "locator": "unknown"}]}]}
        write(work / "bad-source-edit.json", bad)
        run(["edit", "--source", work / "complete" / "pathway.svg", "--model", minimal_path, "--operations", work / "bad-source-edit.json", "--out", work / "bad-source.svg", "--report", work / "bad-source-report.json"], expected=1)
        record("edit_source_reference_validated", not (work / "bad-source.svg").exists())
    except Exception as exc:
        record("edit_source_reference_validated", False, str(exc))

    try:
        transform = {"case_id": "synthetic-minimal-001", "operations": [{"op": "update_attribute", "target_id": "node-E1", "attribute": "transform", "value": "translate(20 20)", "reason": "Synthetic unsupported-feature test", "source_refs": [{"source_id": "S1", "locator": "synthetic sentence 1"}]}]}
        write(work / "transform-ops.json", transform)
        run(["edit", "--source", work / "complete" / "pathway.svg", "--model", minimal_path, "--operations", work / "transform-ops.json", "--out", work / "transformed.svg", "--report", work / "transform-report.json"])
        result = export(work / "transformed.svg", work / "transform-export", work / "transform-export.json", expected=4, exporter="matplotlib")
        report = load(work / "transform-export.json")
        details = json.dumps(report)
        record("unsupported_matplotlib_feature_fails", "transform" in details and not (work / "transform-export" / "pathway.png").exists())
    except Exception as exc:
        record("unsupported_matplotlib_feature_fails", False, str(exc))

    try:
        stale_dir = work / "stale"
        stale_dir.mkdir(exist_ok=True)
        (stale_dir / "pathway.png").write_bytes(b"stale output")
        run(["export", "--svg", work / "complete" / "pathway.svg", "--out-dir", stale_dir, "--formats", "png", "--exporter", "none", "--report", work / "stale-export.json"], expected=4)
        record("stale_export_never_survives_failure", not (stale_dir / "pathway.png").exists())
    except Exception as exc:
        record("stale_export_never_survives_failure", False, str(exc))

    try:
        model = copy.deepcopy(minimal)
        model["entities"][0]["label"] = "Extremely long synthetic entity name " + "segment " * 20
        write(work / "long-label.json", model)
        result = run(["check", "--model", work / "long-label.json"], expected=2)
        record("silent_label_truncation_rejected", "LABEL_TRUNCATION" in {item["code"] for item in json.loads(result.stdout)["errors"]})
    except Exception as exc:
        record("silent_label_truncation_rejected", False, str(exc))

    try:
        run(["render", "--model", FIXTURES / "compartments_encoding.json", "--out", work / "legend"])
        root = ET.parse(work / "legend" / "pathway.svg").getroot()
        protein_legend = next(element for element in root.iter() if element.get("id") == "legend-entity-protein")
        protein_rect = next(element for element in protein_legend.iter() if element.tag == f"{{{SVG_NS}}}rect")
        small_legend = next(element for element in root.iter() if element.get("id") == "legend-entity-small_molecule")
        record("legend_matches_data_and_shapes", protein_rect.get("fill") == "#f7f7f7" and any(element.tag == f"{{{SVG_NS}}}ellipse" for element in small_legend.iter()) and "Node fill is data-encoded" in (work / "legend" / "pathway.svg").read_text(encoding="utf-8"))
    except Exception as exc:
        record("legend_matches_data_and_shapes", False, str(exc))

    try:
        stale_model = copy.deepcopy(minimal)
        stale_model["title"] = "Changed after validation"
        write(work / "stale-model.json", stale_model)
        run(["finalize", "--model", work / "stale-model.json", "--case", EXAMPLES / "minimal_case.json", "--contract-values", values_path, "--out", work / "complete"], expected=3)
        result = load(work / "complete" / "result.json")
        record("stale_model_report_rejected", "VALIDATION_MODEL_MISMATCH" in {item["code"] for item in result["finalization_issues"]})
    except Exception as exc:
        record("stale_model_report_rejected", False, str(exc))

    try:
        shutil.copytree(work / "complete", work / "stale-artifacts", dirs_exist_ok=True)
        report = load(work / "stale-artifacts" / "export_report.json")
        report["svg_sha256"] = "0" * 64
        write(work / "stale-artifacts" / "export_report.json", report)
        run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", values_path, "--out", work / "stale-artifacts"], expected=3)
        result = load(work / "stale-artifacts" / "result.json")
        record("stale_export_binding_rejected", "EXPORT_SVG_MISMATCH" in {item["code"] for item in result["finalization_issues"]})
    except Exception as exc:
        record("stale_export_binding_rejected", False, str(exc))

    try:
        empty_model = {"schema_version": "bio-pathway/v1", "case_id": "synthetic-empty", "title": "SYNTHETIC EMPTY", "status": "complete", "sources": [], "entities": [], "relations": []}
        write(work / "empty-model.json", empty_model)
        result = run(["check", "--model", work / "empty-model.json"], expected=2)
        record("empty_complete_model_rejected", "EMPTY_COMPLETE_MODEL" in {item["code"] for item in json.loads(result.stdout)["errors"]})
    except Exception as exc:
        record("empty_complete_model_rejected", False, str(exc))

    try:
        empty_path_values = dict(values)
        empty_path_values["editable_source"] = ""
        write(work / "empty-path-values.json", empty_path_values)
        run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", work / "empty-path-values.json", "--out", work / "complete"], expected=3)
        result = load(work / "complete" / "result.json")
        record("empty_contract_path_rejected", "editable_source" in result["missing_contract_fields"] and "CONTRACT_PATH_INVALID" in {item["code"] for item in result["finalization_issues"]})
    except Exception as exc:
        record("empty_contract_path_rejected", False, str(exc))

    try:
        late_case = {"case_id": "synthetic-minimal-001", "output_contract": {"finalization_issues": {"type": "array"}, "contract_value_conflicts": {"type": "array"}}}
        write(work / "late-conflict-case.json", late_case)
        write(work / "late-conflict-values.json", {"finalization_issues": [], "contract_value_conflicts": []})
        run(["finalize", "--model", minimal_path, "--case", work / "late-conflict-case.json", "--contract-values", work / "late-conflict-values.json", "--out", work / "complete"], expected=3)
        result = load(work / "complete" / "result.json")
        record("late_diagnostic_keys_cannot_collide_silently", {"finalization_issues", "contract_value_conflicts"} <= set(result["contract_value_conflicts"]) and result["status"] == "partial")
    except Exception as exc:
        record("late_diagnostic_keys_cannot_collide_silently", False, str(exc))

    try:
        svg_variants = {
            "nested": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text x="5" y="20">ok</text><svg><text x="5" y="40">nested</text></svg></svg>',
            "mixed": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text x="5" y="20">before<tspan>inside</tspan>after</text></svg>',
            "marker": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><marker id="marker-custom"><path d="M0 0L5 5"/></marker></defs><line x1="5" y1="5" x2="90" y2="90" stroke="black" marker-end="url(#marker-custom)"/><text x="5" y="20">custom</text></svg>',
        }
        failures = []
        for name, content in svg_variants.items():
            svg_path = work / f"unsupported-{name}.svg"
            svg_path.write_text(content, encoding="utf-8")
            run(["export", "--svg", svg_path, "--out-dir", work / f"unsupported-{name}", "--formats", "png", "--exporter", "matplotlib", "--report", work / f"unsupported-{name}.json"], expected=4)
            if (work / f"unsupported-{name}" / "pathway.png").exists():
                failures.append(name)
        record("strict_svg_feature_rejections", not failures, ",".join(failures))
    except Exception as exc:
        record("strict_svg_feature_rejections", False, str(exc))

    try:
        model = copy.deepcopy(minimal)
        model["relations"][1].update({"relation_type": "other", "direction": "undirected", "label": "synthetic association"})
        write(work / "undirected-other.json", model)
        result = run(["check", "--model", work / "undirected-other.json"], expected=2)
        record("undirected_other_rejected", "DIRECTION_RELATION_COMPATIBILITY" in {item["code"] for item in json.loads(result.stdout)["errors"]})
    except Exception as exc:
        record("undirected_other_rejected", False, str(exc))

    try:
        stale_edit = load(work / "edited" / "change_records.json")
        stale_edit["after_sha256"] = "0" * 64
        write(work / "stale-edit-report.json", stale_edit)
        run(["finalize", "--model", minimal_path, "--case", EXAMPLES / "minimal_case.json", "--contract-values", work / "edit-values.json", "--out", work / "edited", "--edit-report", work / "stale-edit-report.json"], expected=3)
        result = load(work / "edited" / "result.json")
        record("stale_edit_report_rejected", "EDIT_REPORT_SVG_MISMATCH" in {item["code"] for item in result["finalization_issues"]})
    except Exception as exc:
        record("stale_edit_report_rejected", False, str(exc))

    summary = {"synthetic_only": True, "total": len(tests), "passed": sum(item["passed"] for item in tests), "failed": sum(not item["passed"] for item in tests), "tests": tests, "note": "Regression tests only; not official cases or scores."}
    if args.report:
        write(args.report, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
