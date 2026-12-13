#!/usr/bin/env python3
"""Run synthetic machine checks for the Skill; no official cases are used."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
ASSETS = ROOT / "assets"


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="bio-skill-test-", dir=args.work))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    records = []

    def execute(name: str, script: str, arguments: list[str], expected: int = 0) -> subprocess.CompletedProcess:
        command = [sys.executable, str(SCRIPTS / script)] + arguments
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, env=env, check=False)
        records.append({"test": name, "expected_exit": expected, "actual_exit": result.returncode,
                        "passed": result.returncode == expected,
                        "stdout": result.stdout[-1000:], "stderr": result.stderr[-2000:]})
        return result

    base_spec = load(ASSETS / "example_spec.json")
    spec_path = run_dir / "spec.json"
    save(spec_path, base_spec)
    first, second = run_dir / "first", run_dir / "second"
    execute("linear_branch_feedback_multicompartment_unknown", "build_diagram.py",
            ["--spec", str(spec_path), "--out", str(first), "--strict"])
    execute("repeatability", "build_diagram.py", ["--spec", str(spec_path), "--out", str(second), "--strict"])
    deterministic = all((first / name).is_file() and file_hash(first / name) == file_hash(second / name)
                        for name in ("diagram_spec.json", "mechanism.svg", "mechanism.png", "mechanism.pdf"))
    records.append({"test": "deterministic_core_artifacts", "passed": deterministic})
    first_manifest = load(first / "manifest.json") if (first / "manifest.json").is_file() else {}
    records.append({"test": "complete_machine_status", "passed": first_manifest.get("status") == "complete",
                    "observed": first_manifest.get("status")})
    records.append({"test": "unknown_direction_retained", "passed": any(
        item.get("id") == "r_unknown" and item.get("direction") == "unknown" and item.get("certainty") == "uncertain"
        for item in first_manifest.get("relations", []))})

    mapped = copy.deepcopy(base_spec)
    for index, entity in enumerate(mapped["entities"]):
        entity["expression"] = index
        entity["confidence"] = index / (len(mapped["entities"]) - 1)
    mapped["data_mapping"] = {
        "node_color": {"field": "expression", "label": "Synthetic expression", "vmin": 0, "vmax": len(mapped["entities"]) - 1, "cmap": "viridis"},
        "node_size": {"field": "confidence", "label": "Synthetic confidence", "vmin": 0, "vmax": 1}
    }
    mapped_path = run_dir / "mapped.json"
    save(mapped_path, mapped)
    execute("valid_color_and_size_mapping", "build_diagram.py",
            ["--spec", str(mapped_path), "--out", str(run_dir / "mapped"), "--strict"])

    ambiguous = copy.deepcopy(base_spec)
    ambiguous["entities"][0]["label"] = "TARGET"
    ambiguous["entities"][5]["label"] = "TARGET"
    ambiguous_path = run_dir / "ambiguous.json"
    save(ambiguous_path, ambiguous)
    execute("ambiguous_gene_protein_labels", "build_diagram.py",
            ["--spec", str(ambiguous_path), "--out", str(run_dir / "ambiguous"), "--strict"])
    ambiguous_manifest = load(run_dir / "ambiguous" / "manifest.json")
    records.append({"test": "ambiguity_warning", "passed": any("ambiguous label" in item for item in ambiguous_manifest["warnings"])})

    invalid_direction = copy.deepcopy(base_spec)
    del invalid_direction["relations"][0]["direction"]
    invalid_direction_path = run_dir / "invalid-direction.json"
    save(invalid_direction_path, invalid_direction)
    execute("missing_direction_rejected", "build_diagram.py",
            ["--spec", str(invalid_direction_path), "--out", str(run_dir / "invalid-direction")], expected=1)

    conflict = copy.deepcopy(base_spec)
    conflict["entities"][0]["expression"] = 0.5
    conflict["entities"][0]["color"] = "#FF0000"
    conflict["data_mapping"] = {"node_color": {"field": "expression", "vmin": 0, "vmax": 1}}
    conflict_path = run_dir / "legend-conflict.json"
    save(conflict_path, conflict)
    execute("legend_mapping_conflict_rejected", "build_diagram.py",
            ["--spec", str(conflict_path), "--out", str(run_dir / "legend-conflict")], expected=1)

    broken = copy.deepcopy(base_spec)
    broken["relations"][0]["target"] = "not-an-entity"
    broken_path = run_dir / "broken-relation.json"
    save(broken_path, broken)
    execute("unknown_relation_target_rejected", "build_diagram.py",
            ["--spec", str(broken_path), "--out", str(run_dir / "broken-relation")], expected=1)

    original_hash = file_hash(first / "mechanism.svg")
    edited = run_dir / "edited" / "mechanism.svg"
    execute("source_preserving_label_edit", "edit_svg.py", [
        "--input", str(first / "mechanism.svg"), "--output", str(edited),
        "--element-id", "entity:receptor:label", "--new-label", "R1",
        "--reason", "Synthetic edit test only", "--evidence", "Synthetic self-test specification",
        "--case-id", base_spec["case_id"], "--change-log", str(run_dir / "edited" / "change.json")])
    edit_preserved = file_hash(first / "mechanism.svg") == original_hash and edited.is_file()
    records.append({"test": "original_svg_unchanged", "passed": edit_preserved})
    execute("edited_svg_reexport", "export_svg.py", [
        "--svg", str(edited), "--out-prefix", str(run_dir / "edited" / "mechanism"),
        "--report", str(run_dir / "edited" / "export-checks.json")])

    result = {
        "case_id": base_spec["case_id"],
        "status": "complete",
        "editable_source": {"path": "mechanism.svg"},
        "export_artifact": [{"path": "mechanism.png"}, {"path": "mechanism.pdf"}],
        "content_map": {"entities": first_manifest.get("entities", []), "relations": first_manifest.get("relations", [])},
        "compliance_checks": {"builder": first_manifest.get("status"), "visual_review": "synthetic self-test; reviewed separately"},
        "exceptions": [],
        "sources": first_manifest.get("sources", []),
        "uncertainties": first_manifest.get("uncertainties", []),
        "change_records": []
    }
    save(first / "result.json", result)
    case_input = run_dir / "input"
    case_input.mkdir(exist_ok=True)
    shutil.copy2(ASSETS / "example_case.json", case_input / "case.json")
    shutil.copy2(spec_path, case_input / "example_spec.json")
    execute("inspect_actual_case_contract", "inspect_case.py", [
        "--case", str(case_input / "case.json"), "--input-root", str(case_input),
        "--out", str(run_dir / "case-inventory.json")])
    execute("valid_result_contract", "check_result.py", [
        "--case", str(case_input / "case.json"), "--result", str(first / "result.json"),
        "--output-dir", str(first), "--report", str(run_dir / "result-check.json")])
    bad_result = copy.deepcopy(result)
    del bad_result["change_records"]
    save(first / "bad-result.json", bad_result)
    execute("incomplete_result_rejected", "check_result.py", [
        "--case", str(case_input / "case.json"), "--result", str(first / "bad-result.json"),
        "--output-dir", str(first), "--report", str(run_dir / "bad-result-check.json")], expected=1)
    missing_field = copy.deepcopy(result)
    del missing_field["content_map"]
    save(first / "missing-field-result.json", missing_field)
    execute("missing_public_contract_field_rejected", "check_result.py", [
        "--case", str(case_input / "case.json"), "--result", str(first / "missing-field-result.json"),
        "--output-dir", str(first), "--report", str(run_dir / "missing-field-check.json")], expected=1)
    missing_artifact = copy.deepcopy(result)
    missing_artifact["editable_source"] = {"path": "not-present.svg"}
    save(first / "missing-artifact-result.json", missing_artifact)
    execute("missing_declared_artifact_rejected", "check_result.py", [
        "--case", str(case_input / "case.json"), "--result", str(first / "missing-artifact-result.json"),
        "--output-dir", str(first), "--report", str(run_dir / "missing-artifact-check.json")], expected=1)

    report = {
        "scope": "Synthetic machine checks only; no official cases, baseline comparison, score, or visual review",
        "status": "passed" if all(item["passed"] for item in records) else "failed",
        "tests": records,
        "artifacts": str(run_dir)
    }
    save(args.work / "self_test_report.json", report)
    print(json.dumps({"status": report["status"], "passed": sum(item["passed"] for item in records),
                      "total": len(records), "report": str(args.work / "self_test_report.json")}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
