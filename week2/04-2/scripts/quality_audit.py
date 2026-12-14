#!/usr/bin/env python3
"""Audit six delivery elements, scientific geometry, exports and native review."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from diagram_tool import TOOL_VERSION, build_source_map, check_source_files, dump_json, load_json, validate_ir
from export_svg import pdf_record, png_record


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def on_boundary(point: list[float], box: dict[str, float], tolerance: float = 3.0) -> bool:
    x, y = point
    left, right, top, bottom = box["x"], box["x"] + box["w"], box["y"], box["y"] + box["h"]
    vertical = min(abs(x - left), abs(x - right)) <= tolerance and top - tolerance <= y <= bottom + tolerance
    horizontal = min(abs(y - top), abs(y - bottom)) <= tolerance and left - tolerance <= x <= right + tolerance
    return vertical or horizontal


def audit(case: dict[str, Any], output: Path, result_override: dict[str, Any] | None = None, case_path: Path | None = None) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    pending: list[dict[str, str]] = []
    def error(code: str, message: str) -> None:
        errors.append({"code": code, "message": message})
    def warn(code: str, message: str) -> None:
        warnings.append({"code": code, "message": message})
    def wait(code: str, message: str) -> None:
        pending.append({"code": code, "message": message})
    try:
        ir = load_json(output / "ir.validated.json")
        result = result_override if result_override is not None else load_json(output / "result.json")
        render = load_json(output / "render_report.json")
        source_map = load_json(output / "source_map.json")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"status": "failed", "errors": [{"code": "missing_evidence", "message": str(exc)}], "warnings": [], "pending": []}
    validation = validate_ir(ir)
    if validation["status"] != "passed":
        error("ir_validation", "Validated IR no longer passes current mechanical checks")
    master_name = result.get("primary_result", {}).get("editable_svg", "") if isinstance(result, dict) else ""
    master = output / master_name
    if not master_name or not master.is_file():
        error("editable_source", "Case-named editable SVG master is missing")
        svg_root = None
    else:
        try:
            svg_root = ET.parse(master).getroot()
            texts = [e for e in svg_root.iter() if e.tag.rsplit("}", 1)[-1] in {"text", "tspan"}]
            if not texts:
                error("editable_text", "SVG contains no editable text elements")
        except (OSError, ET.ParseError) as exc:
            error("editable_svg_parse", str(exc))
            svg_root = None
    entities, connections = ir.get("entities", []), ir.get("connections", [])
    series = ir.get("data_series", [])
    six = {
        "scientific_entities": bool(entities or series),
        "spatial_relations": bool(render.get("boxes") or series),
        "data_encoding": bool(connections or series or entities),
        "legend_annotations": bool(ir.get("panels") or connections or series or ir.get("annotations")),
        "editable_source": svg_root is not None,
        "export_formats": False,
    }
    for name, present in six.items():
        if not present and name != "export_formats":
            error("six_element_" + name, f"Six-element audit failed: {name}")

    expected_map = build_source_map(ir)
    expected = expected_map["coverage"]["total_elements"]
    coverage = source_map.get("coverage", {})
    if source_map.get("case_id") != ir.get("case_id") or source_map.get("source_register") != ir.get("source_register"):
        error("source_map_binding", "Source map case/source register differs from current IR")
    actual_rows = {(row.get("element_type"), row.get("element_id")): row for row in source_map.get("elements", [])}
    if len(actual_rows) != len(source_map.get("elements", [])):
        error("source_map_duplicate", "Source map contains duplicate semantic element keys")
    for expected_row in expected_map["elements"]:
        key = (expected_row["element_type"], expected_row["element_id"])
        actual = actual_rows.get(key)
        if not actual:
            error("source_map_missing_row", f"Missing source-map row for {key}")
            continue
        for field in ("source_refs", "sources", "source_versions", "status"):
            if actual.get(field) != expected_row.get(field):
                error("source_map_row_mismatch", f"Stale or unbound {field} for {key}")
    if coverage.get("total_elements") != expected or coverage.get("covered_elements") != expected or coverage.get("missing_elements") != 0 or coverage.get("coverage_ratio") != 1.0:
        error("source_map_coverage", f"Source map must cover all {expected} semantic elements")
    if coverage.get("fail"):
        error("source_map_fail", "Source map contains fail rows")
    if case_path is not None:
        source_errors, _ = check_source_files(ir, case_path.resolve().parent)
        for item in source_errors:
            error(item["code"], item["message"])

    boxes = render.get("boxes", {})
    box_ids = list(boxes)
    for i, first in enumerate(box_ids):
        for second in box_ids[i + 1:]:
            a, b = boxes[first], boxes[second]
            overlap_w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            overlap_h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if overlap_w > 1 and overlap_h > 1:
                error("node_overlap", f"Entities {first} and {second} overlap")
    routes = {r.get("connection_id"): r for r in render.get("routes", [])}
    paths = {}
    for conn in connections:
        cid = conn["id"]
        route = routes.get(cid)
        if not route:
            error("missing_route", f"Connection {cid} has no rendered route")
            continue
        expected_start, expected_end = (conn["to"], conn["from"]) if conn["direction"] == "reverse" else (conn["from"], conn["to"])
        if (route.get("start_entity"), route.get("end_entity")) != (expected_start, expected_end):
            error("arrow_reversed", f"Connection {cid} rendered endpoints contradict IR direction")
        if route.get("unrelated_node_collisions"):
            error("edge_node_collision", f"Connection {cid} crosses {route['unrelated_node_collisions']}")
        direction = conn["direction"]
        if direction in {"forward", "reverse"} and not route.get("marker_end"):
            error("arrowhead_missing", f"Directed connection {cid} lacks an end marker")
        if direction == "bidirectional" and (not route.get("marker_start") or not route.get("marker_end")):
            error("bidirectional_marker_missing", f"Bidirectional connection {cid} lacks markers")
        if direction in {"none", "unknown"} and route.get("marker_end"):
            error("unsupported_arrow", f"Connection {cid} has an arrow despite {direction} direction")
        points = route.get("points", [])
        if points:
            if len(points) < 2 or points[0] == points[-1]:
                error("broken_edge", f"Connection {cid} has a zero-length or open route")
            if not on_boundary(points[0], boxes[expected_start]) or not on_boundary(points[-1], boxes[expected_end]):
                error("edge_endpoint_detached", f"Connection {cid} does not terminate at its endpoint entities")
            width, height = render.get("canvas", {}).get("width", 0), render.get("canvas", {}).get("height", 0)
            if any(x < 0 or y < 0 or x > width or y > height for x, y in points):
                error("route_outside_canvas", f"Connection {cid} extends outside canvas")
            key = json.dumps(points, sort_keys=False)
            paths.setdefault(key, []).append(cid)
    for duplicates in paths.values():
        if len(duplicates) > 1:
            error("coincident_edges", f"Parallel/reciprocal connections share one path: {duplicates}")
    for item in render.get("warnings", []):
        code = item.get("code", "")
        if "truncated" in code or "collision" in code:
            error(code, item.get("message", "Render warning requires correction"))
        else:
            warnings.append(item)

    export_path = output / "export_check.json"
    export = load_json(export_path) if export_path.exists() else {}
    if export.get("status") != "success" or export.get("source_sha256") != (digest(master) if master.is_file() else None):
        wait("export_pending", "Current master needs a successful hash-bound PNG/PDF export")
    exports = {item.get("format"): item for item in export.get("exports", [])}
    for fmt in ("png", "pdf"):
        item = exports.get(fmt)
        if not item:
            wait("missing_" + fmt, f"Required {fmt.upper()} export/review is pending")
            continue
        path = output / item.get("path", "")
        if not path.is_file() or digest(path) != item.get("sha256"):
            error("export_hash", f"{fmt} export is missing or differs from export_check")
            continue
        try:
            measured = png_record(path) if fmt == "png" else pdf_record(path, (render["canvas"]["width"], render["canvas"]["height"]))
            if fmt == "png" and measured.get("pixel_width", 0) / (render["canvas"]["width"] / 96) < 299.9:
                error("png_dpi", "PNG effective resolution is below 300 dpi")
        except (OSError, ValueError) as exc:
            error("invalid_export", f"{fmt}: {exc}")
    six["export_formats"] = all(fmt in exports for fmt in ("png", "pdf")) and not any(e["code"] in {"invalid_export", "export_hash", "png_dpi"} for e in errors)

    repro_path = output / "reproducibility.json"
    repro = load_json(repro_path) if repro_path.exists() else {}
    expected_repro_names = {"ir.validated.json", "diagram.svg", "source_map.json", "validation.json", "render_report.json", "result.json"}
    comparisons = repro.get("comparisons", [])
    runs = repro.get("runs", [])
    if repro.get("status") != "passed":
        wait("reproducibility_pending", "Two-run reproducibility evidence is absent or failed")
    else:
        current_ir_hash = hashlib.sha256(json.dumps(ir, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        if repro.get("ir_canonical_sha256") != current_ir_hash:
            error("reproducibility_stale", "Reproducibility evidence does not bind the current validated IR")
        if not (output / "ir.input.json").is_file() or repro.get("ir_sha256") != digest(output / "ir.input.json"):
            error("reproducibility_raw_ir", "Reproducibility evidence does not bind the retained raw input IR")
        if case_path is not None and repro.get("case_sha256") != digest(case_path):
            error("reproducibility_case", "Reproducibility evidence does not bind the current case.json")
        if repro.get("generator_sha256") != digest(Path(__file__).with_name("diagram_tool.py")):
            error("reproducibility_generator", "Reproducibility evidence does not bind the current generator")
        if len(runs) != 2 or {c.get("artifact") for c in comparisons} != expected_repro_names or len(comparisons) != 6:
            error("reproducibility_shape", "Need exactly two runs and six specified artifact comparisons")
        else:
            run_ids = [run.get("run_id", run.get("run")) for run in runs]
            if run_ids.count(1) != 1 or run_ids.count(2) != 1:
                error("reproducibility_run_identity", "Two-run evidence must contain distinct run/run_id values 1 and 2")
            for item in comparisons:
                name = item.get("artifact")
                first, second = item.get("first_sha256"), item.get("second_sha256")
                if not first or first != second or not item.get("byte_identical") or item.get("diff"):
                    error("reproducibility_diff", f"Repeated-run comparison failed for {name}")
                for index, run in enumerate(runs):
                    expected_hash = first if index == 0 else second
                    if run.get("artifacts", {}).get(name) != expected_hash:
                        error("reproducibility_run_binding", f"Comparison/run hash mismatch for {name}")
                if name != "result.json" and (output / name).is_file() and digest(output / name) != first:
                    error("reproducibility_current_artifact", f"Current {name} differs from repeated-run evidence")

    review_path = output / "page_review.json"
    review = load_json(review_path) if review_path.exists() else {}
    review_ok = True
    if not review:
        wait("native_page_review_pending", "Native scientific and SVG/PNG/PDF page review is absent")
        review_ok = False
    else:
        if review.get("case_id") != case.get("case_id"):
            error("review_case_binding", "Page review case_id differs from current case")
            review_ok = False
        if not review.get("reviewer") or review.get("overall_status") != "passed" or not str(review.get("scientific_judgment", "")).strip():
            wait("native_page_review_pending", "Reviewer, passed status, and scientific judgment are required")
            review_ok = False
        pages = {page.get("page_id"): page for page in review.get("pages", [])}
        svg_checks = {"entities_names_counts", "ports_interfaces", "step_order", "flow_direction_and_termini", "numeric_values_units", "legend_mapping", "editable_text_layers"}
        render_checks = {"entities_names_counts", "ports_interfaces", "step_order", "flow_direction_and_termini", "numeric_values_units", "legend_mapping", "glyphs_fonts", "clipping_overlap", "svg_png_pdf_consistency"}
        expected_pages = {
            "editable-svg": (master_name, digest(master) if master.is_file() else None, svg_checks),
            "png-1": (exports.get("png", {}).get("path"), exports.get("png", {}).get("sha256"), render_checks),
            "pdf-1": (exports.get("pdf", {}).get("path"), exports.get("pdf", {}).get("sha256"), render_checks),
        }
        for page_id, (artifact, expected_hash, required_checks) in expected_pages.items():
            page = pages.get(page_id)
            if not page:
                wait("native_page_missing", f"Native review page {page_id} is missing")
                review_ok = False
                continue
            if page.get("artifact") != artifact or page.get("sha256") != expected_hash:
                error("review_artifact_binding", f"Review page {page_id} is not bound to the current artifact/hash")
                review_ok = False
            checks = page.get("checks", {})
            if set(checks) != required_checks or not checks or any(value is not True for value in checks.values()):
                if review.get("overall_status") == "passed":
                    error("review_checklist", f"Review page {page_id} must contain the exact applicable checks, all true")
                else:
                    wait("native_page_review_pending", f"Review page {page_id} checks are incomplete")
                review_ok = False
            if not page.get("render_inspected") or not str(page.get("observed", "")).strip():
                review_ok = False
                if review.get("overall_status") == "passed":
                    error("review_observation", f"Review page {page_id} lacks actual inspected observation")
    deviation_path = output / "deviation_log.json"
    deviation_log = load_json(deviation_path) if deviation_path.exists() else {}
    if deviation_log.get("case_id") != case.get("case_id"):
        error("deviation_case_binding", "Deviation log is missing or has a different case_id")
        review_ok = False
    deviations = deviation_log.get("deviations", [])
    deviation_ids = [d.get("id") for d in deviations]
    if len(deviation_ids) != len(set(deviation_ids)) or any(not d for d in deviation_ids):
        error("deviation_ids", "Deviation entries require unique non-empty ids")
        review_ok = False
    unresolved = [d for d in deviations if not d.get("resolved")]
    if unresolved:
        wait("unresolved_deviations", f"{len(unresolved)} page-level deviations remain unresolved")
        review_ok = False
    known_deviations = set(deviation_ids)
    for page in review.get("pages", []):
        if any(d not in known_deviations for d in page.get("deviation_ids", [])):
            error("deviation_reference", "Page review references an unknown deviation id")
            review_ok = False
    status = "failed" if errors else ("pending" if pending else "passed")
    return {
        "schema_version": "quality-audit/v2", "tool_version": TOOL_VERSION, "case_id": case.get("case_id"), "status": status,
        "six_elements": six, "source_map_coverage": coverage,
        "rigor": {"entities": len(entities), "connections": len(connections), "steps": len(ir.get("steps", [])), "flows": len(ir.get("flows", [])), "routes_checked": len(routes), "scientific_semantics": "native_page_review" if review_ok else "pending"},
        "errors": errors, "warnings": warnings, "pending": pending,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--report", help="Default: OUTPUT/quality_audit.json")
    args = p.parse_args()
    output = Path(args.output).resolve()
    case = load_json(args.case)
    report = audit(case, output, case_path=Path(args.case).resolve())
    path = Path(args.report).resolve() if args.report else output / "quality_audit.json"
    dump_json(path, report)
    print(json.dumps({"status": report["status"], "errors": len(report.get("errors", [])), "pending": len(report.get("pending", [])), "report": str(path)}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
