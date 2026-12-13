#!/usr/bin/env python3
"""Initialize an honest partial result early, then finalize/audit case output."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from diagram_tool import TOOL_VERSION, apply_output_contract, dump_json, load_json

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
            if not (output / rel).is_file():
                errors.append({"code": "artifact_missing", "message": f"Declared artifact does not exist: {artifact['path']}."})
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
        if isinstance(coverage, dict) and coverage.get("initially_missing_fields"):
            errors.append({"code": "contract_fields_unpopulated", "message": "Populate every original output_contract field in result content before marking completed."})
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
        errors = audit_result(case, output, result)
        if errors:
            dump_json(output / "finalization_errors.json", {"status": "rejected", "errors": errors})
            print(json.dumps({"status": "rejected", "errors": errors, "note": "Existing result.json was left unchanged."}, ensure_ascii=False), file=sys.stderr)
            return 2
        dump_json(output / "result.json", result)
        print(json.dumps({"status": result["status"], "case_id": result["case_id"], "artifacts": len(result.get("artifacts", [])), "result": str(output / "result.json")}, ensure_ascii=False))
        return 0

    try:
        result = load_json(output / "result.json")
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    errors = audit_result(case, output, result)
    report = {"tool": "case_tool", "tool_version": TOOL_VERSION, "case_id": case["case_id"], "status": "passed" if not errors else "failed", "errors": errors}
    dump_json(output / "result_audit.json", report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
