#!/usr/bin/env python3
"""Validate a slide plan's structure, evidence coverage and basic content gates."""

import argparse
import json
import re
from pathlib import Path


REQUIRED_TOP = ["schema_version", "case_id", "title", "source_documents", "audience",
                "duration_minutes", "slide_limit", "language", "rendering", "slides"]
REQUIRED_SLIDE = ["slide_id", "purpose", "title", "claim", "key_points", "evidence",
                  "visual", "notes", "verification"]
REQUIRED_EVIDENCE = ["source_id", "kind", "locator", "source_label", "supports",
                     "provenance", "excerpt"]
NUMBER_RE = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    return parser.parse_args()


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def add(items, code, path, message):
    items.append({"code": code, "path": path, "message": message})


def main():
    args = parse_args()
    errors, warnings = [], []
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = {"status": "failed", "errors": [{"code": "plan_unreadable", "message": str(exc)}],
                  "warnings": [], "slide_count": 0}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 1

    if not isinstance(plan, dict):
        add(errors, "plan_not_object", "$", "Plan root must be a JSON object.")
        plan = {}
    for key in REQUIRED_TOP:
        if key not in plan:
            add(errors, "missing_field", key, "Required top-level field is absent.")
    if plan.get("schema_version") != "1.0":
        add(errors, "schema_version", "schema_version", "Expected schema_version '1.0'.")

    sources = plan.get("source_documents", [])
    source_ids = set()
    if not isinstance(sources, list) or not sources:
        add(errors, "sources_missing", "source_documents", "At least one actual source is required.")
        sources = []
    for index, source in enumerate(sources):
        path = f"source_documents[{index}]"
        if not isinstance(source, dict):
            add(errors, "source_not_object", path, "Source must be an object.")
            continue
        source_id = source.get("source_id")
        if not nonempty(source_id):
            add(errors, "source_id", path + ".source_id", "Stable source_id is required.")
        elif source_id in source_ids:
            add(errors, "duplicate_source", path + ".source_id", "Source IDs must be unique.")
        source_ids.add(source_id)
        for key in ("path", "title", "kind"):
            if not nonempty(source.get(key)):
                add(errors, "source_field", path + "." + key, "Field must be a non-empty string.")

    slides = plan.get("slides", [])
    slide_ids = set()
    if not isinstance(slides, list) or not slides:
        add(errors, "slides_missing", "slides", "At least one slide is required.")
        slides = []
    limit = plan.get("slide_limit")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        add(errors, "slide_limit", "slide_limit", "slide_limit must be a positive integer.")
    elif len(slides) > limit:
        add(errors, "slide_limit_exceeded", "slides", f"{len(slides)} slides exceed the limit {limit}.")

    for index, slide in enumerate(slides):
        path = f"slides[{index}]"
        if not isinstance(slide, dict):
            add(errors, "slide_not_object", path, "Slide must be an object.")
            continue
        for key in REQUIRED_SLIDE:
            if key not in slide:
                add(errors, "missing_field", path + "." + key, "Required slide field is absent.")
        slide_id = slide.get("slide_id")
        if not nonempty(slide_id):
            add(errors, "slide_id", path + ".slide_id", "Slide ID must be a non-empty string.")
        elif slide_id in slide_ids:
            add(errors, "duplicate_slide", path + ".slide_id", "Slide IDs must be unique.")
        slide_ids.add(slide_id)
        purpose = slide.get("purpose", "other")
        for key in ("title", "claim"):
            if not nonempty(slide.get(key)):
                add(errors, "empty_text", path + "." + key, "Field must be a non-empty string.")
        if slide.get("title") == slide.get("claim"):
            add(warnings, "title_equals_claim", path, "Prefer an informative claim distinct from the section label.")

        points = slide.get("key_points", [])
        if not isinstance(points, list):
            add(errors, "key_points", path + ".key_points", "key_points must be an array.")
            points = []
        if len(points) > 4:
            add(errors, "too_many_points", path + ".key_points", "Use at most four key points per slide.")
        if purpose != "title" and not points and slide.get("visual", {}).get("kind") in (None, "none", "text_only"):
            add(errors, "empty_content", path + ".key_points", "A non-title text slide needs a key point or visual.")
        for point_index, point in enumerate(points):
            if not nonempty(point):
                add(errors, "empty_key_point", f"{path}.key_points[{point_index}]", "Key point must be non-empty.")
            elif len(point) > 240:
                add(warnings, "long_key_point", f"{path}.key_points[{point_index}]", "Long text needs layout review or rewriting.")

        evidence = slide.get("evidence", [])
        if not isinstance(evidence, list):
            add(errors, "evidence", path + ".evidence", "Evidence must be an array.")
            evidence = []
        if purpose not in ("title", "acknowledgement") and not evidence:
            add(errors, "evidence_missing", path + ".evidence", "Every substantive slide needs precise evidence.")
        combined_excerpt = ""
        for evidence_index, item in enumerate(evidence):
            epath = f"{path}.evidence[{evidence_index}]"
            if not isinstance(item, dict):
                add(errors, "evidence_not_object", epath, "Evidence item must be an object.")
                continue
            for key in REQUIRED_EVIDENCE:
                if not nonempty(item.get(key)):
                    add(errors, "evidence_field", epath + "." + key, "Field must be a non-empty string.")
            if item.get("source_id") not in source_ids:
                add(errors, "unknown_source", epath + ".source_id", "Reference a declared source document.")
            if nonempty(item.get("locator")) and len(item["locator"].strip()) < 3:
                add(errors, "vague_locator", epath + ".locator", "Locator is too vague.")
            if item.get("provenance") == "schematic" and purpose == "result":
                add(errors, "schematic_as_result", epath, "A schematic cannot support an experimental result claim.")
            if item.get("provenance") == "prior_work" and purpose == "result":
                add(warnings, "prior_work_result", epath, "Check that prior work is not presented as this paper's result.")
            combined_excerpt += " " + str(item.get("excerpt", ""))

        visible_text = " ".join([str(slide.get("claim", ""))] + [str(p) for p in points])
        for literal in NUMBER_RE.findall(visible_text):
            if literal not in combined_excerpt:
                add(warnings, "numeric_anchor", path, f"Numeric literal {literal!r} is not verbatim in an evidence excerpt; recheck it.")

        visual = slide.get("visual", {})
        if not isinstance(visual, dict):
            add(errors, "visual", path + ".visual", "Visual must be an object.")
            visual = {}
        kind = visual.get("kind")
        if kind not in ("none", "source_figure", "source_table", "editable_diagram", "text_only"):
            add(errors, "visual_kind", path + ".visual.kind", "Unknown visual kind.")
        if kind in ("source_figure", "source_table") and not nonempty(visual.get("path")):
            add(errors, "visual_path", path + ".visual.path", "Source visual requires an asset path.")
        if kind in ("source_figure", "source_table") and not nonempty(visual.get("source_label")):
            add(errors, "visual_label", path + ".visual.source_label", "Preserve the original figure/table identity.")
        if visual.get("path") and not Path(visual["path"]).is_absolute():
            candidate = args.plan.parent / visual["path"]
            if not candidate.is_file():
                add(errors, "visual_missing", path + ".visual.path", f"Visual asset not found relative to plan: {visual['path']}")

        notes = slide.get("notes", {})
        if not isinstance(notes, dict):
            add(errors, "notes", path + ".notes", "Notes must be an object.")
            notes = {}
        for key in ("transition", "emphasis", "backup"):
            if not nonempty(notes.get(key)):
                add(errors, "notes_field", path + ".notes." + key, "Speaker notes require this field.")
        if " ".join(points).strip() and notes.get("emphasis", "").strip() == " ".join(points).strip():
            add(warnings, "notes_repeat", path + ".notes.emphasis", "Notes should add value, not repeat page text.")

        verification = slide.get("verification", {})
        if not isinstance(verification, dict):
            verification = {}
        for key in ("claim_checked", "numbers_units_checked", "figure_identity_checked"):
            if verification.get(key) is not True:
                add(errors, "verification", path + ".verification." + key,
                    "Must be true only after direct source checking; otherwise deliver partial.")

    rendering = plan.get("rendering", {})
    if not isinstance(rendering, dict):
        rendering = {}
    for key in ("font_family",):
        if not nonempty(rendering.get(key)):
            add(errors, "rendering", "rendering." + key, "Specify the actual intended font family.")
    for key in ("minimum_body_font_pt", "minimum_source_font_pt"):
        value = rendering.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            add(errors, "rendering", "rendering." + key, "A positive numeric font threshold is required.")

    report = {
        "schema_version": "1.0",
        "plan": str(args.plan),
        "case_id": plan.get("case_id"),
        "slide_count": len(slides),
        "slide_limit": plan.get("slide_limit"),
        "status": "failed" if errors else "passed_with_warnings" if warnings else "passed",
        "errors": errors,
        "warnings": warnings,
        "scope": "Structural and traceability gates only; not a scientific or visual certification."
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "errors": len(errors), "warnings": len(warnings),
                      "report": str(args.report)}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

