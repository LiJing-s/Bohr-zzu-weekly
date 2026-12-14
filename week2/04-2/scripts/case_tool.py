#!/usr/bin/env python3
"""Initialize an honest partial result early, then finalize/audit case output."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from diagram_tool import TOOL_VERSION, apply_output_contract, dump_json, load_json, validate_output_contract

ALLOWED_STATUS = {"completed", "partial", "failed"}


def inventory(input_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not input_root.exists():
        return rows
    for path in sorted((p for p in input_root.rglob("*") if p.is_file() and not p.is_symlink()), key=lambda p: str(p)):
        try:
            size = path.stat().st_size
            row: dict[str, Any] = {"path": str(path.relative_to(input_root)), "bytes": size, "suffix": path.suffix.lower()}
            if size <= 50 * 1024 * 1024:
                row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                row["sha256"] = "not_computed_for_file_over_50MB"
            rows.append(row)
        except OSError as exc:
            rows.append({"path": str(path.relative_to(input_root)), "error": str(exc)})
    return rows


def base_result(case: dict[str, Any]) -> dict[str, Any]:
    result = {
        "case_id": case.get("case_id"),
        "status": "partial",
        "primary_result": None,
        "artifacts": [],
        "sources": [],
        "uncertainties": [{"code": "processing_incomplete", "message": "Initial partial result saved before source analysis and rendering."}],
        "change_records": [],
        "reproducibility": {"status": "pending"},
        "page_review": {"status": "pending"},
        "errors": [],
    }
    apply_output_contract(case, result)
    return result


def audit_result(case: dict[str, Any], output: Path, result: Any) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    if not isinstance(result, dict):
        return [{"code": "result_type", "message": "result.json must contain an object."}]
    if result.get("case_id") != case.get("case_id"):
        errors.append({"code": "case_id", "message": "result case_id must exactly match case.json."})
    if result.get("status") not in ALLOWED_STATUS:
        errors.append({"code": "status", "message": f"status must be one of {sorted(ALLOWED_STATUS)}."})
    for field in ("artifacts", "sources", "uncertainties", "change_records"):
        if not isinstance(result.get(field), list):
            errors.append({"code": "field_type", "message": f"{field} must be an array."})
    if isinstance(result.get("sources"), list) and (output / "ir.validated.json").is_file():
        try:
            current_sources = load_json(output / "ir.validated.json").get("source_register", [])
            if result["sources"] != current_sources:
                errors.append({"code": "sources_binding", "message": "result.sources must exactly match the current validated IR source_register."})
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append({"code": "sources_binding", "message": f"Cannot verify current source register: {exc}"})
    artifacts = result.get("artifacts", [])
    kinds = set()
    if isinstance(artifacts, list):
        for index, artifact in enumerate(artifacts):
            if not isinstance(artifact, dict) or not isinstance(artifact.get("path"), str):
                errors.append({"code": "artifact_shape", "message": f"Artifact {index} needs kind and relative path."})
                continue
            rel = Path(artifact["path"])
            if rel.is_absolute() or ".." in rel.parts:
                errors.append({"code": "artifact_path", "message": f"Artifact path must stay inside output: {artifact['path']}."})
                continue
            artifact_path = output / rel
            if not artifact_path.is_file():
                errors.append({"code": "artifact_missing", "message": f"Declared artifact does not exist: {artifact['path']}."})
            else:
                if artifact.get("sha256") and hashlib.sha256(artifact_path.read_bytes()).hexdigest() != artifact["sha256"]:
                    errors.append({"code": "artifact_hash", "message": f"Artifact hash differs from manifest: {artifact['path']}."})
                kind = str(artifact.get("kind", ""))
                if kind in {"export", "preview", "png", "pdf", "rendered_preview"} and rel.suffix.lower() not in {".png", ".pdf"}:
                    errors.append({"code": "false_export", "message": f"Rendered export/preview must be a real PNG/PDF, not {rel.suffix}."})
                if ("editable" in kind or kind in {"edited_source", "diagram_source", "source_file", "svg"}) and rel.suffix.lower() not in {".svg", ".pptx", ".docx", ".xlsx", ".odp"}:
                    errors.append({"code": "false_editable", "message": f"Editable source declaration has an incompatible format: {rel.suffix}."})
            kinds.add(str(artifact.get("kind", "")))
    if result.get("status") == "completed":
        if result.get("primary_result") in (None, "", [], {}):
            errors.append({"code": "primary_result", "message": "Completed output needs a primary result."})
        editable_kinds = {"editable_source", "edited_source", "editable_svg", "diagram_source", "office_source", "source_file", "svg"}
        if not any("editable" in kind or kind in editable_kinds for kind in kinds):
            errors.append({"code": "editable_missing", "message": "Completed output needs an explicitly declared editable source artifact; source_map/provenance files do not count as editable masters."})
        if not any(kind in {"export", "preview", "png", "pdf", "rendered_preview"} for kind in kinds):
            errors.append({"code": "export_missing", "message": "Completed output needs a real export or rendered preview; otherwise use partial and disclose the limitation."})
        coverage = result.get("contract_coverage", {})
        if isinstance(coverage, dict):
            required = set(coverage.get("schema_required_fields", coverage.get("required_fields_observed", [])))
            missing = set(coverage.get("initially_missing_fields", []))
            if required & missing:
                errors.append({"code": "contract_fields_unpopulated", "message": f"Populate required original output_contract fields: {sorted(required & missing)}."})
        errors.extend(validate_output_contract(case, result))
        declared_paths = {a.get("path") for a in artifacts if isinstance(a, dict)}
        required_evidence = {"source_map.json", "export_check.json", "page_review.json", "deviation_log.json", "reproducibility.json", "changes.json", "quality_audit.json"}
        if not required_evidence.issubset(declared_paths):
            errors.append({"code": "evidence_artifacts", "message": f"Completed result must declare evidence files: {sorted(required_evidence - declared_paths)}."})
        if result.get("reproducibility", {}).get("status") != "passed":
            errors.append({"code": "reproducibility", "message": "Completed result needs passed two-run reproducibility evidence."})
        if result.get("errors"):
            errors.append({"code": "completed_with_errors", "message": "Completed status cannot retain unresolved errors."})
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Save a partial result and input inventory before analysis")
    init.add_argument("--case", required=True)
    init.add_argument("--output", required=True)
    init.add_argument("--input-root")
    collect = sub.add_parser("collect", help="Collect existing hash-bound artifacts and review records into result content")
    collect.add_argument("--case", required=True)
    collect.add_argument("--output", required=True)
    collect.add_argument("--content-output", required=True)
    collect.add_argument("--status", choices=sorted(ALLOWED_STATUS), default="partial")
    collect.add_argument("--overrides", help="Optional JSON object for case-specific output_contract fields")
    final = sub.add_parser("finalize", help="Merge reviewed result content and audit declared artifacts")
    final.add_argument("--case", required=True)
    final.add_argument("--output", required=True)
    final.add_argument("--content", required=True, help="JSON object with case-specific result fields")
    audit = sub.add_parser("audit", help="Audit an existing result.json without modifying it")
    audit.add_argument("--case", required=True)
    audit.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output).resolve()

    try:
        case = load_json(args.case)
        if not isinstance(case, dict) or not isinstance(case.get("case_id"), str) or not case["case_id"].strip():
            raise ValueError("Actual case.json must contain a non-empty case_id string.")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    if args.command == "init":
        output.mkdir(parents=True, exist_ok=True)
        result = base_result(case)
        dump_json(output / "result.json", result)
        brief = {"case_id": case["case_id"], "output_contract": case.get("output_contract", {}), "contract_fields_observed": result.get("contract_coverage", {}).get("required_fields_observed", [])}
        if args.input_root:
            brief["input_files"] = inventory(Path(args.input_root).resolve())
        dump_json(output / "case_brief.json", brief)
        print(json.dumps({"status": "partial_saved", "result": str(output / "result.json"), "case_id": case["case_id"]}, ensure_ascii=False))
        return 0

    if args.command == "collect":
        try:
            result = load_json(output / "result.json")
            if not isinstance(result, dict):
                raise ValueError("Existing partial result must be an object")
            if args.overrides:
                overrides = load_json(args.overrides)
                if not isinstance(overrides, dict):
                    raise ValueError("Overrides must be a JSON object")
                result.update(overrides)
            ir = load_json(output / "ir.validated.json")
            export = load_json(output / "export_check.json") if (output / "export_check.json").exists() else {}
            repro = load_json(output / "reproducibility.json") if (output / "reproducibility.json").exists() else {}
            review = load_json(output / "page_review.json") if (output / "page_review.json").exists() else {}
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        result["case_id"], result["status"] = case["case_id"], args.status
        result["sources"] = ir.get("source_register", [])
        result["reproducibility"] = {"status": repro.get("status", "pending"), "path": "reproducibility.json", "comparisons": len(repro.get("comparisons", []))}
        result["page_review"] = {"status": review.get("overall_status", "pending"), "path": "page_review.json", "reviewer": review.get("reviewer")}
        if review.get("scientific_judgment"):
            result["scientific_judgment"] = {"assessment": review["scientific_judgment"], "review_record": "page_review.json"}
        if export.get("status") == "success":
            result["uncertainties"] = [u for u in result.get("uncertainties", []) if not (isinstance(u, dict) and u.get("code") == "exports_pending")]
        merged: dict[str, dict[str, Any]] = {a["path"]: dict(a) for a in result.get("artifacts", []) if isinstance(a, dict) and isinstance(a.get("path"), str)}
        master = result.get("primary_result", {}).get("editable_svg")
        kinds = {
            "ir.validated.json": "validated_ir", "ir.input.json": "raw_input_ir", "source_map.json": "source_map", "validation.json": "validation",
            "render_report.json": "render_report", "changes.json": "change_records", "export_check.json": "export_check",
            "gold_standard.json": "review_target", "page_review.json": "page_review", "deviation_log.json": "deviation_log",
            "reproducibility.json": "reproducibility", "quality_audit.json": "quality_audit",
        }
        if master:
            kinds[master] = "editable_source"
        for item in export.get("exports", []):
            if item.get("path"):
                kinds[item["path"]] = "export"
        for rel, kind in kinds.items():
            path = output / rel
            if path.is_file():
                merged[rel] = {"kind": kind, "path": rel, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        result["artifacts"] = [merged[key] for key in sorted(merged)]
        apply_output_contract(case, result)
        dump_json(args.content_output, result)
        print(json.dumps({"status": "content_collected", "requested_status": args.status, "artifacts": len(result["artifacts"]), "content": str(Path(args.content_output).resolve())}, ensure_ascii=False))
        return 0

    if args.command == "finalize":
        try:
            content = load_json(args.content)
            if not isinstance(content, dict):
                raise ValueError("Result content must be a JSON object.")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 2
        result = dict(content)
        result.setdefault("errors", [])
        initially_missing = apply_output_contract(case, result)
        # Recompute coverage against the submitted content, not against an earlier skeleton.
        result["contract_coverage"]["initially_missing_fields"] = initially_missing
        quality = None
        if result.get("status") == "completed":
            from quality_audit import audit as quality_audit
            quality = quality_audit(case, output, result_override=result, case_path=Path(args.case).resolve())
            dump_json(output / "quality_audit.json", quality)
            for artifact in result.get("artifacts", []):
                if isinstance(artifact, dict) and artifact.get("path") == "quality_audit.json":
                    artifact["sha256"] = hashlib.sha256((output / "quality_audit.json").read_bytes()).hexdigest()
        errors = audit_result(case, output, result)
        if quality is not None and quality["status"] != "passed":
            errors.extend({"code": "quality_" + item.get("code", "audit"), "message": item.get("message", "Quality audit did not pass")} for group in ("errors", "pending") for item in quality.get(group, []))
        if errors:
            dump_json(output / "finalization_errors.json", {"status": "rejected", "errors": errors})
            print(json.dumps({"status": "rejected", "errors": errors, "note": "Existing result.json was left unchanged."}, ensure_ascii=False), file=sys.stderr)
            return 2
        dump_json(output / "result.json", result)
        print(json.dumps({"status": result["status"], "case_id": result["case_id"], "artifacts": len(result.get("artifacts", [])), "result": str(output / "result.json")}, ensure_ascii=False))
        return 0

    try:
        result = load_json(output / "result.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    quality = None
    if isinstance(result, dict) and result.get("status") == "completed":
        from quality_audit import audit as quality_audit
        quality = quality_audit(case, output, result_override=result, case_path=Path(args.case).resolve())
        dump_json(output / "quality_audit.json", quality)
    errors = audit_result(case, output, result)
    if quality is not None and quality["status"] != "passed":
        errors.extend({"code": "quality_" + item.get("code", "audit"), "message": item.get("message", "Quality audit did not pass")} for group in ("errors", "pending") for item in quality.get(group, []))
    report = {"tool": "case_tool", "tool_version": TOOL_VERSION, "case_id": case["case_id"], "status": "passed" if not errors else "failed", "errors": errors}
    dump_json(output / "result_audit.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
