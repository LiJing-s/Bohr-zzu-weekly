#!/usr/bin/env python3
"""Prepare a hash-bound review record from real PPTX/PDF/PNG output; never marks review as passed."""
from __future__ import annotations

import argparse
from pathlib import Path

from common import load_json, sha256_file, write_json

PAGE_CHECKS = [
    "scientific_claims_to_sources",
    "numeric_units_and_attribution",
    "figure_number_panel_crop",
    "conclusion_scope_and_limitations",
    "notes_and_transition",
    "no_overflow_or_occlusion",
    "template_and_safety_region",
]
NARRATIVE_CHECKS = ["research_question", "central_contribution", "method", "result", "conclusion", "limitation"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-check", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--deck-check", help="Only prefix-matchable heuristic warnings may be copied here for later explicit resolution")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    export = load_json(args.export_check)
    if not Path(export.get("source_pptx", "")).is_file():
        raise FileNotFoundError("Export report does not point to a current PPTX")
    if sha256_file(export["source_pptx"]) != export.get("source_pptx_sha256"):
        raise ValueError("PPTX changed after rendering; rerender before preparing review")
    pages = []
    for index, value in enumerate(export.get("png_pages", []), 1):
        path = Path(value)
        if not path.is_file():
            raise FileNotFoundError(f"Rendered preview missing: {path}")
        pages.append({
            "page_index": index,
            "png_path": str(path.resolve()),
            "png_sha256": sha256_file(path),
            "checks": {name: "not-run" for name in PAGE_CHECKS},
            "review_note": "",
        })
    if not pages or len(pages) != export.get("slide_count"):
        raise ValueError("Review preparation requires one real rendered PNG per PPTX slide")
    warnings = []
    if args.deck_check:
        deck = load_json(args.deck_check)
        if deck.get("sha256") != export.get("source_pptx_sha256"):
            raise ValueError("Deck check refers to a different PPTX")
        warnings = [item for item in deck.get("warnings", []) if "possible text overflow" in item or "possible generated-text/visual overlap" in item]
    review = {
        "schema_version": "1.0",
        "case_id": export.get("case_id"),
        "status": "not-run",
        "plan_sha256": sha256_file(args.plan),
        "pptx_sha256": export["source_pptx_sha256"],
        "reviewed_pages": [],
        "pages": pages,
        "narrative_review": {name: {"status": "not-run", "basis": ""} for name in NARRATIVE_CHECKS},
        "resolved_deck_warnings": warnings,
        "issues": ["Prepared from current real PPTX/PNG; no scientific or visual review has occurred."],
        "reviewer_record": "unfilled",
        "reviewed_utc": None,
    }
    write_json(args.out, review)
    print(f"not-run review prepared: {Path(args.out).resolve()} ({len(pages)} pages; replace every status only after actual inspection)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
