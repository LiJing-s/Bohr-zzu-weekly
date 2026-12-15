#!/usr/bin/env python3
"""Audit editable SVG, fixed palette, source coverage, and real export records."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
from quality_checks import coverage_report, evidence_semantics, legend_consistency

SVG_NS = "http://www.w3.org/2000/svg"
ALLOWED_COLORS = {
    "#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9",
    "#FFFFFF", "#1A1A1A", "#333333", "#666666", "#B3B3B3", "#E6E6E6",
    "#F5F5F5", "#E5F1F7", "#FBF1DC", "#E2F2EC", "#F5E8F0",
}
REQUIRED_GROUPS = {"bg", "title", "panel-problem", "panel-method", "panel-result", "panel-conclusion", "legend", "scalebar", "annotation", "source-note"}
COLOR_ATTRIBUTES = ("fill", "stroke", "color", "stop-color", "flood-color", "lighting-color")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", type=Path, required=True)
    parser.add_argument("--source-map", type=Path, required=True)
    parser.add_argument("--export-check", type=Path)
    parser.add_argument("--reproducibility", type=Path)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    checks: list[dict[str, Any]] = []

    def add(name: str, status: str, detail: Any) -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    source_map: dict[str, Any] = {}
    spec: dict[str, Any] | None = None
    export: dict[str, Any] = {}
    quality_coverage = {"status": "fail", "issues": ["source map not read"]}
    quality_legend = {"status": "fail", "issues": ["spec not read"]}
    quality_semantics = {"status": "fail", "issues": ["spec not read"]}
    try:
        root = ET.parse(args.svg).getroot()
    except (OSError, ET.ParseError) as exc:
        add("svg_parse", "fail", str(exc))
        report = {"status": "fail", "checks": checks}
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 1

    elements = list(root.iter())
    groups = [e for e in elements if local(e.tag) == "g"]
    group_ids = [g.get("id", "") for g in groups]
    empty_groups = [g for g in group_ids if not g]
    duplicates = sorted({g for g in group_ids if group_ids.count(g) > 1})
    add("semantic_group_ids", "fail" if empty_groups or duplicates else "pass", {"groups": len(groups), "empty": empty_groups, "duplicate": duplicates})
    missing_groups = sorted(REQUIRED_GROUPS - set(group_ids))
    add("required_layers", "fail" if missing_groups else "pass", {"missing": missing_groups})

    texts = [e for e in elements if local(e.tag) == "text"]
    images = [e for e in elements if local(e.tag) in ("image", "foreignObject")]
    add("editable_text_not_rasterized", "fail" if images else "pass", {"text_elements": len(texts), "forbidden_elements": len(images)})
    font_issues, small_text = [], []
    for index, element in enumerate(texts):
        label = element.get("id") or f"text[{index}]"
        if not element.get("font-family") or not element.get("font-size"):
            font_issues.append({"element": label, "issue": "explicit font-family and font-size required"})
            continue
        size_match = re.match(r"([0-9.]+)(px|pt)?", element.get("font-size", ""))
        if not size_match:
            font_issues.append({"element": label, "issue": "unparseable font-size"})
            continue
        size = float(size_match.group(1))
        px = size * 96 / 72 if size_match.group(2) == "pt" else size
        if px < 10.6667:
            small_text.append({"element": label, "font_size_px": px})
    add("explicit_embeddable_font_style", "fail" if font_issues else "pass", font_issues)
    add("minimum_text_size_8pt", "fail" if small_text else "pass", small_text)

    bad_colors, colors_used = [], set()
    for element in elements:
        eid = element.get("id") or local(element.tag)
        for name in COLOR_ATTRIBUTES:
            value = element.get(name)
            if not value:
                continue
            for color in re.findall(r"#[0-9A-Fa-f]{6}\b", value):
                colors_used.add(color.upper())
                if color.upper() not in ALLOWED_COLORS:
                    bad_colors.append({"element": eid, "attribute": name, "value": color})
            if value not in ("none", "currentColor") and not value.startswith("url(") and value.startswith("#") and value.upper() not in ALLOWED_COLORS:
                bad_colors.append({"element": eid, "attribute": name, "value": value})
        style = element.get("style", "")
        for color in re.findall(r"#[0-9A-Fa-f]{6}\b", style):
            colors_used.add(color.upper())
            if color.upper() not in ALLOWED_COLORS:
                bad_colors.append({"element": eid, "style": style, "value": color})
    add("fixed_palette", "fail" if bad_colors else "pass", {"out_of_palette": bad_colors, "colors_used": sorted(colors_used)})

    required_scientific_ids = sorted(
        g for g in group_ids
        if g.startswith(("node-", "edge-", "data-", "legend-"))
    )
    scientific_content = [g for g in required_scientific_ids if g.startswith(("node-", "edge-", "data-"))]
    add("scientific_content_present", "pass" if scientific_content else "fail", {"scientific_node_edge_data_groups": len(scientific_content)})
    try:
        loaded_source_map = load_json(args.source_map)
        source_map = loaded_source_map if isinstance(loaded_source_map, dict) else {}
        records = source_map.get("records", []) if isinstance(source_map, dict) else []
        record_ids = [r.get("element_id") for r in records]
        missing = sorted(set(required_scientific_ids) - set(record_ids))
        extra = sorted(set(record_ids) - set(required_scientific_ids) - {"scalebar"})
        duplicate_records = sorted({r for r in record_ids if record_ids.count(r) > 1})
        add("source_map_complete", "fail" if missing or duplicate_records else "pass", {"required": len(required_scientific_ids), "records": len(records), "missing": missing, "duplicate": duplicate_records, "non_scientific_extra": extra})
        malformed, low_confidence, missing_evidence, failed_records = [], [], [], []
        required_fields = ("element_id", "role", "label", "source_file", "source_ref", "quote", "confidence", "check")
        for record in records:
            absent = [f for f in required_fields if f not in record]
            if absent or not str(record.get("source_file", "")).strip() or not str(record.get("quote", "")).strip():
                malformed.append({"element_id": record.get("element_id"), "missing_fields": absent})
            if not record.get("page") and not record.get("line"):
                malformed.append({"element_id": record.get("element_id"), "issue": "page or line/locator required"})
            if record.get("evidence_status") == "low_confidence" or float(record.get("confidence", 0)) < 0.8:
                low_confidence.append(record.get("element_id"))
            if record.get("evidence_status") == "missing":
                missing_evidence.append(record.get("element_id"))
            if record.get("check") == "fail":
                failed_records.append(record.get("element_id"))
        add("source_record_fields", "fail" if malformed or failed_records else "pass", {"malformed": malformed, "failed": failed_records})
        add("source_uncertainty", "warn" if low_confidence or missing_evidence else "pass", {"low_confidence": low_confidence, "missing": missing_evidence})
        quality_coverage = coverage_report(source_map)
        add("source_coverage_counts", "pass" if quality_coverage["declared_counts_match"] else "fail", quality_coverage)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        source_map = {}
        add("source_map_parse", "fail", str(exc))

    if args.spec:
        try:
            loaded_spec = load_json(args.spec)
            if not isinstance(loaded_spec, dict):
                raise ValueError("spec must be a JSON object")
            spec = loaded_spec
            same_case = spec.get("case_id") == source_map.get("case_id")
            add("case_id_consistency", "pass" if same_case else "fail", {"spec": spec.get("case_id"), "source_map": source_map.get("case_id")})
            quality_legend = legend_consistency(args.svg, spec)
            quality_semantics = evidence_semantics(spec)
            add("legend_consistency", quality_legend["status"], quality_legend)
            add("evidence_semantics", quality_semantics["status"], quality_semantics)
        except (OSError, json.JSONDecodeError) as exc:
            add("spec_parse", "fail", str(exc))
        except (ValueError, KeyError, ET.ParseError) as exc:
            add("quality_checks", "fail", str(exc))
    else:
        add("spec_for_quality_checks", "fail", "--spec is required for legend and evidence checks")

    if args.export_check:
        try:
            loaded_export = load_json(args.export_check)
            export = loaded_export if isinstance(loaded_export, dict) else {}
            add("export_status", "pass" if export.get("status") == "success" else "fail", {"declared": export.get("status")})
            actual_svg_hash = file_sha256(args.svg)
            add("export_matches_final_svg", "pass" if export.get("source_sha256") == actual_svg_hash else "fail", {"export_source_sha256": export.get("source_sha256"), "final_svg_sha256": actual_svg_hash})
            for name in ("png", "pdf"):
                item = export.get("artifacts", {}).get(name, {})
                path = Path(item.get("path") or "")
                actual = bool(item.get("exists")) and path.is_file() and path.stat().st_size > 0
                actual_hash = file_sha256(path) if actual else None
                hash_matches = actual and item.get("sha256") == actual_hash
                add(f"export_{name}_exists", "pass" if actual and hash_matches else "fail", {"path": str(path), "declared_bytes": item.get("bytes"), "actual_bytes": path.stat().st_size if path.is_file() else 0, "declared_sha256": item.get("sha256"), "actual_sha256": actual_hash})
            for name, check in export.get("checks", {}).items():
                status = check.get("status", "not_checked")
                mapped = "warn" if status in ("warn", "not_checked") else ("fail" if status == "fail" else "pass")
                add(f"export_{name}", mapped, check)
        except (OSError, json.JSONDecodeError) as exc:
            add("export_check_parse", "fail", str(exc))
    else:
        add("export_check", "fail", "No export_check supplied; PNG/PDF delivery not verified")

    if args.reproducibility:
        try:
            repro = load_json(args.reproducibility)
            add("reproducibility", "pass" if repro.get("status") == "pass" else "fail", {"status": repro.get("status"), "comparison_kind": repro.get("comparison_kind")})
        except (OSError, json.JSONDecodeError) as exc:
            add("reproducibility_parse", "fail", str(exc))
    else:
        add("reproducibility", "fail", "--reproducibility is required before completion")

    six_elements: dict[str, dict[str, Any]] = {}
    if spec:
        expected_nodes = {f"node-{item['id']}" for item in spec.get("entities", [])}
        expected_data = {f"data-{item['id']}" for item in spec.get("data", [])}
        expected_edges = {f"edge-{item['id']}" for item in spec.get("relations", [])}
        declared_scientific = expected_nodes | expected_data
        present_scientific = declared_scientific & set(group_ids)
        six_elements["scientific_entities"] = {
            "status": "pass" if declared_scientific and present_scientific == declared_scientific else "fail",
            "required": sorted(declared_scientific), "present": sorted(present_scientific),
        }
        edge_types_match = all(groups_edge.get("data-relation-type") == relation.get("type")
                               for relation in spec.get("relations", [])
                               if (groups_edge := next((g for g in groups if g.get("id") == f"edge-{relation['id']}"), None)) is not None)
        spatial_ok = not missing_groups and expected_edges <= set(group_ids) and edge_types_match
        six_elements["spatial_relations"] = {
            "status": "pass" if spatial_ok else "fail",
            "panels": sorted(f"panel-{p}" for p in ("problem", "method", "result", "conclusion")),
            "relations_expected": sorted(expected_edges), "relations_present": sorted(expected_edges & set(group_ids)),
            "relation_types_match": edge_types_match,
            "note": "With no declared edges, the four-panel spatial grouping is still checked.",
        }
        data_issues = [issue for item in quality_legend.get("items", []) if item.get("kind") == "data_group" for issue in item.get("mismatches", [])]
        six_elements["data_encoding"] = {
            "status": ("pass" if not data_issues else "fail") if spec.get("data") else "not_applicable",
            "data_elements": len(expected_data), "issues": data_issues,
            "note": "Schematics without numeric data are explicitly not_applicable; numeric length is checked against chart scales.",
        }
        encodings_present = bool(spec.get("data") or spec.get("relations") or spec.get("legend"))
        six_elements["legend_annotation"] = {
            "status": (quality_legend.get("status", "fail") if encodings_present else "pass"),
            "issue_count": quality_legend.get("issue_count"),
            "note": "An explicit no-additional-encoding note is accepted when no visual encoding is declared.",
        }
    else:
        for name in ("scientific_entities", "spatial_relations", "data_encoding", "legend_annotation"):
            six_elements[name] = {"status": "fail", "detail": "spec unavailable"}
    six_elements["editable_source"] = {
        "status": "pass" if texts and not images and not missing_groups else "fail",
        "svg": str(args.svg), "text_elements": len(texts), "forbidden_raster_or_foreign_objects": len(images),
        "source_records": len(source_map.get("records", [])),
    }
    export_artifacts = export.get("artifacts", {}) if export else {}
    format_details = {}
    for name in ("png", "pdf"):
        item = export_artifacts.get(name, {})
        path = Path(item.get("path") or "")
        exists = bool(item.get("exists")) and path.is_file() and path.stat().st_size > 0
        format_details[name] = {"path": str(path), "exists": exists, "sha256_matches": exists and item.get("sha256") == file_sha256(path)}
    six_elements["export_formats"] = {
        "status": "pass" if export.get("status") == "success" and all(v["exists"] and v["sha256_matches"] for v in format_details.values()) else "fail",
        "formats": format_details,
    }
    six_failures = [name for name, item in six_elements.items() if item["status"] == "fail"]
    add("six_element_coverage", "fail" if six_failures else "pass", {"failed": six_failures, "elements": six_elements})

    fail_count = sum(c["status"] == "fail" for c in checks)
    warn_count = sum(c["status"] == "warn" for c in checks)
    status = "fail" if fail_count else ("warn" if warn_count else "pass")
    report = {
        "schema_version": "1.0.0",
        "status": status,
        "svg": str(args.svg),
        "metrics": {
            "text_elements": len(texts),
            "semantic_groups": len(groups),
            "scientific_elements_requiring_source": len(required_scientific_ids),
            "source_records": len(source_map.get("records", [])) if isinstance(source_map, dict) else 0,
            "source_coverage": source_map.get("coverage") if isinstance(source_map, dict) else None,
            "colors_used": sorted(colors_used),
            "six_elements": {name: item["status"] for name, item in six_elements.items()},
        },
        "coverage_report": quality_coverage,
        "legend_consistency": quality_legend,
        "evidence_semantics": quality_semantics,
        "six_elements": six_elements,
        "checks": checks,
        "fail_count": fail_count,
        "warn_count": warn_count,
        "note": "Structural and export checks do not independently establish scientific correctness.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "fail_count": fail_count, "warn_count": warn_count, "out": str(args.out)}, ensure_ascii=False))
    return 1 if fail_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
