#!/usr/bin/env python3
"""Create source-derived review targets and blank per-page native review records."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from typing import Any
from diagram_tool import TOOL_VERSION, dump_json, load_json


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", required=True)
    p.add_argument("--ir", required=True)
    p.add_argument("--output", required=True, help="Output directory")
    args = p.parse_args()
    case, ir = load_json(args.case), load_json(args.ir)
    if ir.get("case_id") != case.get("case_id"):
        raise SystemExit("IR/case id mismatch")
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    gold = {
        "schema_version": "source-derived-review-target/v2", "case_id": case["case_id"],
        "provenance": "Derived from the validated case IR; not an organizer whiteboard or hidden answer.",
        "entities": [{"id": e["id"], "label": e["label"], "quantity": e.get("quantity", 1), "kind": e["kind"], "source_refs": e["source_refs"]} for e in ir.get("entities", [])],
        "connections": [{"id": c["id"], "from": c["from"], "to": c["to"], "direction": c["direction"], "kind": c["kind"], "role": c.get("role", "normal"), "source_refs": c["source_refs"]} for c in ir.get("connections", [])],
        "steps": [{"id": s["id"], "entity_id": s["entity_id"], "order": s["order"], "branch": s.get("branch", "main"), "label": s.get("label"), "source_refs": s["source_refs"]} for s in ir.get("steps", [])],
        "flows": ir.get("flows", []), "data_series": ir.get("data_series", []),
    }
    dump_json(out / "gold_standard.json", gold)
    result_path = out / "result.json"
    result = load_json(result_path) if result_path.exists() else {}
    master = result.get("primary_result", {}).get("editable_svg", "diagram.svg") if isinstance(result, dict) else "diagram.svg"
    export_path = out / "export_check.json"
    export = load_json(export_path) if export_path.exists() else {"exports": []}
    master_path = out / master
    master_hash = hashlib.sha256(master_path.read_bytes()).hexdigest() if master_path.is_file() else None
    pages = [{"page_id": "editable-svg", "artifact": master, "artifact_type": "svg", "sha256": master_hash, "render_inspected": False, "checks": {key: None for key in ("entities_names_counts", "ports_interfaces", "step_order", "flow_direction_and_termini", "numeric_values_units", "legend_mapping", "editable_text_layers")}, "observed": "", "deviation_ids": []}]
    for item in export.get("exports", []):
        kind = item.get("format")
        pages.append({"page_id": f"{kind}-1", "artifact": item.get("path"), "artifact_type": kind, "sha256": item.get("sha256"), "render_inspected": False, "checks": {key: None for key in ("entities_names_counts", "ports_interfaces", "step_order", "flow_direction_and_termini", "numeric_values_units", "legend_mapping", "glyphs_fonts", "clipping_overlap", "svg_png_pdf_consistency")}, "observed": "", "deviation_ids": []})
    review = {"schema_version": "page-review/v2", "case_id": case["case_id"], "tool_version": TOOL_VERSION, "reviewer": None, "overall_status": "pending", "scientific_judgment": "", "pages": pages, "note": "Native reviewer must inspect actual artifacts and replace nulls/false with evidence-supported observations. Mechanical export does not complete this record."}
    dump_json(out / "page_review.json", review)
    dump_json(out / "deviation_log.json", {"schema_version": "deviation-log/v2", "case_id": case["case_id"], "deviations": [], "note": "Add every observed page-specific deviation with severity, artifact/page, element_id, expected, observed, resolution and resolved status."})
    print(json.dumps({"status": "review_templates_written", "pages": len(pages), "native_review": "pending"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
