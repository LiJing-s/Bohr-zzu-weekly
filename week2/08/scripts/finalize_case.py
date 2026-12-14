#!/usr/bin/env python3
"""Freeze actual artifacts and preserve every original output_contract field."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from reproducibility import semantic_projection

WORK_TO_OUTPUT = {
    "goal": "goal.json",
    "audience": "audience_profile.json",
    "outline": "outline.json",
    "deck_plan": "deck_plan.json",
    "evidence_map": "evidence_map.json",
    "qa_prep": "qa_prep.json",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path, default: Any = None) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def semantic_hash(plan: dict[str, Any]) -> str:
    projected = semantic_projection(plan)
    return hashlib.sha256(json.dumps(projected, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def write_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def contract_fields(contract: Any) -> list[str]:
    if isinstance(contract, dict):
        return [str(key) for key in contract]
    if isinstance(contract, list):
        result = []
        for item in contract:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, dict):
                for key in ("field", "name", "key", "path"):
                    if isinstance(item.get(key), str):
                        result.append(item[key])
                        break
        return result
    return []


def descriptor_path(descriptor: Any) -> str | None:
    if isinstance(descriptor, str):
        return descriptor
    if isinstance(descriptor, dict):
        for key in ("path", "filename", "file", "output"):
            if isinstance(descriptor.get(key), str):
                return descriptor[key]
    return None


def artifact_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    return {".pptx": "editable_deck", ".pdf": "rendered_pdf", ".png": "rendered_preview", ".json": "structured_record", ".jsonl": "source_index", ".md": "documentation"}.get(suffix, "artifact")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--reproducibility", type=Path)
    args = parser.parse_args()
    case = load_json(args.case)
    work = args.work.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    case_id = str(case.get("case_id") or case.get("id") or "unknown-case")
    result_path = output / "result.json"
    previous = load_json(result_path, {})
    work_uncertainties = load_json(work / "uncertainty.json", None)
    if isinstance(work_uncertainties, list):
        uncertainties = work_uncertainties
    else:
        uncertainties = [item for item in previous.get("uncertainty", []) if item.get("persistent") is True or str(item.get("code", "")).startswith(("input_", "source_", "material_"))] if isinstance(previous.get("uncertainty"), list) else []

    for filename in WORK_TO_OUTPUT.values():
        source = work / filename
        if source.is_file():
            shutil.copy2(source, output / filename)
    repro_source = args.reproducibility or (work / "reproducibility.json")
    if repro_source.is_file():
        shutil.copy2(repro_source, output / "reproducibility.json")
    generation_log = output / f"{case_id}.generation.json"
    render_manifest_path = output / "render_manifest.json"
    export_check_path = output / "export_check.json"
    export_check = load_json(export_check_path, {})
    reproducibility = load_json(output / "reproducibility.json", {})

    deck = output / f"{case_id}.pptx"
    pdf = output / f"{case_id}.pdf"
    png_dir = output / f"{case_id}_pages"
    pngs = sorted(png_dir.glob("page-*.png")) if png_dir.is_dir() else []
    render_manifest = load_json(render_manifest_path, {})
    current_deck_hash = sha256_file(deck) if deck.is_file() else None
    current_pdf_hash = sha256_file(pdf) if pdf.is_file() else None
    actual_png_hashes = {path.name: sha256_file(path) for path in pngs}
    manifest_png_hashes = {Path(record.get("path", "")).name: record.get("sha256") for record in render_manifest.get("png_records", [])}
    preview_current = bool(
        current_deck_hash
        and current_pdf_hash
        and render_manifest.get("status") == "success"
        and export_check.get("deck_sha256") == current_deck_hash
        and render_manifest.get("deck_sha256") == current_deck_hash
        and render_manifest.get("pdf_sha256") == current_pdf_hash
        and actual_png_hashes
        and actual_png_hashes == manifest_png_hashes
        and export_check.get("rendering", {}).get("render_set_sha256") == render_manifest.get("render_set_sha256")
        and export_check.get("rendering", {}).get("page_count_match") is True
    )
    planning_lineage_current = bool(
        export_check
        and all((work / filename).is_file() for filename in ("deck_plan.json", "evidence_map.json", "qa_prep.json", "source_index.jsonl"))
        and export_check.get("plan_sha256") == sha256_file(work / "deck_plan.json")
        and export_check.get("evidence_sha256") == sha256_file(work / "evidence_map.json")
        and export_check.get("qa_sha256") == sha256_file(work / "qa_prep.json")
        and export_check.get("source_index_sha256") == sha256_file(work / "source_index.jsonl")
    )
    if not preview_current:
        uncertainties.append({"code": "render_lineage_not_current", "message": "Current deck/PDF/PNG/export-check hashes do not form one verified render set; stale previews are excluded from contract values."})
    if not planning_lineage_current:
        uncertainties.append({"code": "planning_lineage_not_current", "message": "Export check does not match the current plan/evidence/QA/source-index hashes."})

    artifacts: list[dict[str, Any]] = []
    for path in sorted(output.rglob("*"), key=lambda item: str(item.relative_to(output)).lower()):
        if path.is_symlink() or not path.is_file() or path == result_path or path.suffix == ".tmp":
            continue
        if not preview_current and (path == pdf or png_dir in path.parents or path == output / f"{case_id}_contact_sheet.png"):
            continue
        artifacts.append({"path": str(path), "relative_path": str(path.relative_to(output)), "bytes": path.stat().st_size, "sha256": sha256_file(path), "kind": artifact_kind(path)})

    standard_paths: dict[str, Any] = {key: (filename if (output / filename).is_file() else None) for key, filename in WORK_TO_OUTPUT.items()}
    standard_paths.update({
        "export_check": "export_check.json" if export_check_path.is_file() else None,
        "reproducibility_record": "reproducibility.json" if (output / "reproducibility.json").is_file() else None,
        "render_manifest": "render_manifest.json" if render_manifest_path.is_file() else None,
        "result_json": "result.json",
        "result": "result.json",
        "editable_deck": deck.name if deck.is_file() else None,
        "deck": deck.name if deck.is_file() else None,
        "deck_path": deck.name if deck.is_file() else None,
        "presentation": deck.name if deck.is_file() else None,
        "presentation_path": deck.name if deck.is_file() else None,
        "pptx": deck.name if deck.is_file() else None,
        "pptx_path": deck.name if deck.is_file() else None,
        "slides": deck.name if deck.is_file() else None,
        "rendered_pdf": pdf.name if preview_current else None,
        "pdf": pdf.name if preview_current else None,
        "pdf_path": pdf.name if preview_current else None,
        "preview_pdf": pdf.name if preview_current else None,
        "rendered_pngs": [str(path.relative_to(output)) for path in pngs] if preview_current else None,
        "png_previews": [str(path.relative_to(output)) for path in pngs] if preview_current else None,
        "preview_images": [str(path.relative_to(output)) for path in pngs] if preview_current else None,
        "preview_pngs": [str(path.relative_to(output)) for path in pngs] if preview_current else None,
        "slide_previews": [str(path.relative_to(output)) for path in pngs] if preview_current else None,
        "png_dir": str(png_dir.relative_to(output)) if preview_current else None,
        "evidence": standard_paths["evidence_map"],
        "qa": standard_paths["qa_prep"],
        "audience_profile": standard_paths["audience"],
    })

    contract = case.get("output_contract", {})
    fields = contract_fields(contract)
    resolved_contract: dict[str, Any] = {}
    structural_fields = {"case_id", "status", "output_contract", "artifacts", "sources", "uncertainty", "change_log", "reproducibility", "success_gates"}
    for field in fields:
        descriptor = contract.get(field) if isinstance(contract, dict) else None
        value = f"result.json#{field}" if field in structural_fields else standard_paths.get(field)
        if value is None:
            candidate = descriptor_path(descriptor)
            if candidate:
                candidate_path = (output / candidate).resolve()
                if (candidate_path == output or output in candidate_path.parents) and candidate_path.is_file():
                    value = str(candidate_path.relative_to(output))
                elif field.lower().endswith((".pptx", ".pdf", ".json", ".jsonl", ".md")):
                    field_path = (output / field).resolve()
                    if (output in field_path.parents) and field_path.is_file():
                        value = str(field_path.relative_to(output))
        if value is None:
            field_path = (output / field).resolve()
            if output in field_path.parents and field_path.is_file():
                value = str(field_path.relative_to(output))
        resolved_contract[field] = value
        if value is None:
            uncertainties.append({"code": "output_contract_unresolved", "field": field, "message": "No actual artifact could be assigned to this required output field."})

    for issue in export_check.get("issues", []):
        if issue.get("severity") in {"warning", "error"}:
            uncertainties.append({"code": issue.get("code", "export_check_issue"), "message": issue.get("message", ""), "page_index": issue.get("page_index")})
    unique_uncertainties: list[dict[str, Any]] = []
    seen = set()
    for item in uncertainties:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            unique_uncertainties.append(item)

    source_manifest = load_json(work / "source_manifest.json", [])
    generation = load_json(generation_log, {})
    change_log: list[dict[str, Any]] = []
    if isinstance(previous.get("change_log"), list):
        change_log.extend(item for item in previous["change_log"] if item.get("action") not in {"bootstrap", "presentation_generation"})
    if generation:
        change_log.append({"action": "presentation_generation", "mode": generation.get("mode"), "template_path": generation.get("template_path"), "changes": generation.get("changes", []), "warnings": generation.get("warnings", [])})
    else:
        change_log.append({"action": "presentation_generation", "status": "not_recorded", "detail": "No generation log available; do not infer unchanged pages or template compliance."})

    required_json_present = all((output / filename).is_file() for filename in WORK_TO_OUTPUT.values()) and export_check_path.is_file()
    visual_pass = export_check.get("agent_visual_review", {}).get("status") == "pass"
    source_pass = export_check.get("agent_source_review", {}).get("status") == "pass"
    current_plan = load_json(work / "deck_plan.json", {})
    current_plan_semantic_hash = semantic_hash(current_plan) if current_plan else None
    reported_plan_hashes = {reproducibility.get("first", {}).get("semantic_sha256"), reproducibility.get("second", {}).get("semantic_sha256")}
    reproducibility_current = bool(
        reproducibility.get("match") is True
        and reproducibility.get("method") in {"in-session-replan", "independent-agent-restart"}
        and current_plan_semantic_hash in reported_plan_hashes
        and export_check.get("plan_semantic_sha256") == current_plan_semantic_hash
    )
    gates = {
        "required_json_present": required_json_present,
        "editable_deck_present": deck.is_file(),
        "current_render_lineage": preview_current,
        "current_planning_lineage": planning_lineage_current,
        "real_pdf_present": preview_current,
        "png_for_every_slide": preview_current,
        "technical_status_pass": export_check.get("technical_status") == "pass",
        "scientific_content_reviewed": export_check.get("scientific_content_status") == "reviewed" and source_pass,
        "all_pages_visually_reviewed": visual_pass,
        "planning_reproducibility_match": reproducibility_current,
        "all_output_contract_fields_resolved": all(value is not None for value in resolved_contract.values()),
    }
    success = all(gates.values())
    any_delivery = deck.is_file() or any((output / filename).is_file() for filename in WORK_TO_OUTPUT.values())
    status = "success" if success else ("partial" if any_delivery else "failed")
    if not success:
        for gate, passed in gates.items():
            if not passed:
                unique_uncertainties.append({"code": "success_gate_unmet", "gate": gate, "message": "Final success requires this gate; current delivery remains partial/failed."})

    deduplicated: list[dict[str, Any]] = []
    seen_final = set()
    for item in unique_uncertainties:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if key not in seen_final:
            seen_final.add(key)
            deduplicated.append(item)
    unique_uncertainties = deduplicated

    result: dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "output_contract": contract,
        "artifacts": artifacts,
        "sources": [{"source_id": item.get("source_id"), "path": item.get("path"), "sha256": item.get("sha256"), "status": item.get("status"), "error": item.get("error")} for item in source_manifest],
        "goal": standard_paths["goal"],
        "audience": standard_paths["audience"],
        "outline": standard_paths["outline"],
        "deck_plan": standard_paths["deck_plan"],
        "evidence_map": standard_paths["evidence_map"],
        "qa_prep": standard_paths["qa_prep"],
        "export_check": standard_paths["export_check"],
        "uncertainty": unique_uncertainties,
        "change_log": change_log,
        "reproducibility": {
            "path": "reproducibility.json" if reproducibility else None,
            "match": reproducibility.get("match"),
            "method": reproducibility.get("method"),
            "scope": reproducibility.get("scope"),
            "first_sha256": reproducibility.get("first", {}).get("semantic_sha256"),
            "second_sha256": reproducibility.get("second", {}).get("semantic_sha256"),
        },
        "success_gates": gates,
    }
    for field, value in resolved_contract.items():
        if field in structural_fields:
            continue
        result[field] = value
    write_json(result_path, result)
    print(json.dumps({"case_id": case_id, "status": status, "success_gates": gates, "result": str(result_path)}, ensure_ascii=False, indent=2))
    return 0 if success else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"finalize_case failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
