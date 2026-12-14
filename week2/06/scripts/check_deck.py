#!/usr/bin/env python3
"""Inspect an actual PPTX for structure, editability, preservation and layout risks."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

from common import load_json, normalize_text, sha256_file, write_json

try:
    from pptx import Presentation
    from pptx.enum.shapes import PP_PLACEHOLDER, MSO_SHAPE_TYPE
except ImportError as error:
    raise SystemExit("python-pptx>=1.0 is required") from error


def visible_text(slide) -> str:
    return "\n".join(shape.text for shape in slide.shapes if getattr(shape, "has_text_frame", False))


def slide_notes(slide) -> str:
    if not slide.has_notes_slide:
        return ""
    try:
        return slide.notes_slide.notes_text_frame.text
    except (AttributeError, ValueError):
        return ""


def weighted_length(text: str) -> float:
    return sum(1.0 if unicodedata.east_asian_width(char) in {"W", "F"} else (1.0 if char.isspace() else 0.55) for char in text)


def overflow_estimate(shape) -> dict | None:
    if not getattr(shape, "has_text_frame", False) or not shape.text.strip() or shape.width <= 0 or shape.height <= 0:
        return None
    lines = 0.0
    largest_size = 0.0
    is_title = bool(shape.is_placeholder and shape.placeholder_format.type in {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE})
    for paragraph in shape.text_frame.paragraphs:
        sizes = [run.font.size.pt for run in paragraph.runs if run.font.size]
        size = max(sizes) if sizes else (30.0 if is_title else 18.0)
        largest_size = max(largest_size, size)
        width_pt = max(1.0, shape.width / 12700 - shape.text_frame.margin_left / 12700 - shape.text_frame.margin_right / 12700)
        capacity = max(1.0, width_pt / size)
        lines += max(1.0, math.ceil(weighted_length(paragraph.text) / capacity))
    height_pt = max(1.0, shape.height / 12700 - shape.text_frame.margin_top / 12700 - shape.text_frame.margin_bottom / 12700)
    required = lines * largest_size * 1.18 + max(0, len(shape.text_frame.paragraphs) - 1) * 4
    ratio = required / height_pt
    if ratio > 1.0:
        return {"shape": shape.name, "estimated_required_to_available": round(ratio, 3), "text_characters": len(shape.text)}
    return None


def layout_partnames(path: str) -> set[str]:
    prs = Presentation(path)
    return {str(layout.part.partname) for master in prs.slide_masters for layout in master.slide_layouts}


def resolve_layout_partname(path, selector):
    prs = Presentation(path)
    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    if isinstance(selector, int):
        return str(layouts[selector].part.partname)
    text = str(selector).replace("\\", "/")
    if "slidelayout" in text.lower() and text.lower().endswith(".xml"):
        matches = [layout for layout in layouts if str(layout.part.partname) == "/" + text.lstrip("/")]
    else:
        matches = [layout for layout in layouts if layout.name == str(selector)]
    if len(matches) != 1:
        raise ValueError(f"Layout selector {selector!r} does not resolve uniquely")
    return str(matches[0].part.partname)


def part_manifest(part, depth=4, visited=None):
    """Hash a slide and its related media/notes/layout parts, following no cycles."""
    import hashlib
    visited = visited if visited is not None else set()
    partname = str(part.partname)
    if partname in visited or depth < 0:
        return []
    visited.add(partname)
    records = [{"partname": partname, "sha256": hashlib.sha256(part.blob).hexdigest()}]
    for rel in sorted(part.rels.values(), key=lambda item: item.rId):
        if rel.is_external:
            records.append({"rel": rel.rId, "reltype": rel.reltype, "external_target": rel.target_ref})
        else:
            records.extend(part_manifest(rel.target_part, depth - 1, visited))
    return sorted(records, key=lambda item: (item.get("partname", ""), item.get("rel", "")))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--evidence-map")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    path = Path(args.pptx).resolve()
    plan = load_json(args.plan)
    errors: list[str] = []
    warnings: list[str] = []
    page_records = []
    if not path.is_file():
        raise FileNotFoundError(path)
    with zipfile.ZipFile(path) as archive:
        corrupt_member = archive.testzip()
        if corrupt_member:
            errors.append(f"Corrupt PPTX ZIP member: {corrupt_member}")
        embedded_fonts = any(name.startswith("ppt/fonts/") for name in archive.namelist())
    prs = Presentation(str(path))
    template_path = plan.get("template_path")
    allowed_layouts = layout_partnames(template_path)
    if plan.get("mode") == "edit-adapt" and plan.get("starting_deck_path"):
        allowed_layouts |= layout_partnames(plan["starting_deck_path"])
    slides = list(prs.slides)
    if len(slides) > int(plan["max_slides"]):
        errors.append(f"Slide count {len(slides)} exceeds limit {plan['max_slides']}")
    if len(slides) != len(plan.get("slides", [])):
        errors.append(f"Generated slide count {len(slides)} does not match plan {len(plan.get('slides', []))}")
    overflow = []
    fonts = set()
    original_slides = None
    if plan.get("mode") == "edit-adapt":
        original_slides = list(Presentation(plan["starting_deck_path"]).slides)
    keep_preservation = []
    for index, slide in enumerate(slides, 1):
        slide_plan = plan["slides"][index - 1] if index <= len(plan.get("slides", [])) else {}
        text = visible_text(slide)
        if str(slide.slide_layout.part.partname) not in allowed_layouts:
            errors.append(f"Page {index}: layout is not present in the supplied template/starting deck")
        if slide_plan.get("origin", {}).get("action") == "new":
            try:
                expected_layout = resolve_layout_partname(template_path, slide_plan.get("layout"))
                if str(slide.slide_layout.part.partname) != expected_layout:
                    errors.append(f"Page {index}: actual layout {slide.slide_layout.part.partname} differs from planned {expected_layout}")
            except (ValueError, IndexError) as error:
                errors.append(f"Page {index}: cannot resolve planned layout: {error}")
        title_expected = str(slide_plan.get("title", ""))
        if title_expected and normalize_text(title_expected) not in normalize_text(text):
            errors.append(f"Page {index}: planned title not present as editable slide text")
        for bullet in slide_plan.get("bullets", []):
            expected = bullet.get("text", "") if isinstance(bullet, dict) else str(bullet)
            if expected and normalize_text(expected) not in normalize_text(text):
                errors.append(f"Page {index}: planned bullet is missing or not editable: {expected[:80]}")
        notes = slide_notes(slide)
        if not notes.strip():
            errors.append(f"Page {index}: no speaker notes")
        elif normalize_text(notes) == normalize_text(text):
            errors.append(f"Page {index}: notes exactly duplicate visible text")
        action = slide_plan.get("origin", {}).get("action")
        if action == "new" or (action == "update" and "visuals" in slide_plan.get("origin", {}).get("update_fields", [])):
            expected_visuals = len(slide_plan.get("visuals", []))
            picture_count = sum(1 for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and shape.name.startswith("PAP_VISUAL_"))
            if picture_count != expected_visuals:
                errors.append(f"Page {index}: expected {expected_visuals} generated pictures, found {picture_count}")
        if action == "new" or (action == "update" and "table" in slide_plan.get("origin", {}).get("update_fields", [])):
            if slide_plan.get("table") and not any(getattr(shape, "has_table", False) and shape.name == "PAP_TABLE" for shape in slide.shapes):
                errors.append(f"Page {index}: planned editable table is missing")
        if action == "keep" and original_slides is not None:
            original_page = int(slide_plan["origin"]["original_page"])
            before = original_slides[original_page - 1]._element.xml
            after = slide._element.xml
            preserved = before == after
            related_parts_preserved = part_manifest(original_slides[original_page - 1].part) == part_manifest(slide.part)
            keep_preservation.append({"final_page": index, "original_page": original_page, "slide_xml_unchanged": preserved, "related_parts_unchanged": related_parts_preserved})
            if not preserved:
                errors.append(f"Page {index}: keep page differs from original slide XML")
            if not related_parts_preserved:
                errors.append(f"Page {index}: keep page related notes/media/layout parts differ from original")
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False):
                estimate = overflow_estimate(shape)
                if estimate:
                    overflow.append({"page_index": index, **estimate})
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.name:
                            fonts.add(run.font.name)
            if shape.left < 0 or shape.top < 0 or shape.left + shape.width > prs.slide_width or shape.top + shape.height > prs.slide_height:
                if getattr(shape, "has_text_frame", False) and shape.text.strip():
                    warnings.append(f"Page {index}: text shape extends outside slide bounds: {shape.name}")
        page_records.append({"page_index": index, "layout": slide.slide_layout.name, "title": slide.shapes.title.text if slide.shapes.title else None, "editable_text_characters": len(text), "notes_characters": len(notes), "shape_count": len(slide.shapes)})
    if overflow:
        warnings.extend(f"Page {item['page_index']}: possible text overflow in {item['shape']} (ratio={item['estimated_required_to_available']})" for item in overflow)
    evidence_summary = {"status": "not-run", "covered_pages": []}
    if args.evidence_map:
        evidence = load_json(args.evidence_map)
        covered = sorted({int(entry["page_index"]) for entry in evidence.get("entries", [])})
        evidence_summary = {"status": "pass" if covered == list(range(1, len(slides) + 1)) else "fail", "covered_pages": covered}
        if covered != list(range(1, len(slides) + 1)):
            errors.append("Evidence map does not cover every final slide")
        entries = evidence.get("entries", [])
        for slide_plan in plan.get("slides", []):
            for source in slide_plan.get("sources", []):
                expected = {
                    "page_index": slide_plan["page_index"],
                    "claim": slide_plan["claim"],
                    "role": slide_plan["role"],
                    "source_type": source.get("source_type"),
                    "source_id": source.get("source_id"),
                    "source_ref": source.get("source_ref"),
                    "pdf_page": source.get("pdf_page"),
                    "quote": source.get("quote", ""),
                    "attribution": source.get("attribution"),
                    "checked_text": source.get("checked_text", ""),
                }
                if not any(all(entry.get(key) == value for key, value in expected.items()) for entry in entries):
                    errors.append(f"Page {slide_plan['page_index']}: exact claim/source/quote/attribution tuple absent from evidence map: {source.get('source_ref')}")
    checks = [
        {"name": "pptx-open-and-zip-integrity", "status": "fail" if errors and any("ZIP" in item for item in errors) else "pass", "details": "Opened with python-pptx and tested ZIP members"},
        {"name": "slide-limit", "status": "pass" if len(slides) <= int(plan["max_slides"]) else "fail", "details": f"{len(slides)} <= {plan['max_slides']}"},
        {"name": "master-layout-inheritance", "status": "pass" if all(str(slide.slide_layout.part.partname) in allowed_layouts for slide in slides) else "fail", "details": "All final pages reference layouts from the supplied presentation"},
        {"name": "editable-content", "status": "fail" if any("editable" in item for item in errors) else "pass", "details": "Planned titles/bullets checked in real text shapes; planned tables checked as table objects"},
        {"name": "speaker-notes", "status": "fail" if any("notes" in item for item in errors) else "pass", "details": "Notes exist and are not an exact copy of visible text"},
        {"name": "text-overflow-heuristic", "status": "warn" if overflow else "pass", "details": f"{len(overflow)} shape(s) flagged; inspect rendered PNGs"},
        {"name": "keep-slide-preservation", "status": "not-applicable" if original_slides is None else ("pass" if all(item["slide_xml_unchanged"] for item in keep_preservation) else "fail"), "details": f"{len(keep_preservation)} unchanged page(s) compared"},
        {"name": "scientific-correctness", "status": "manual-review-required", "details": "Technical checks do not certify scientific claims; inspect evidence_map and source originals"},
    ]
    report = {
        "schema_version": "1.0",
        "case_id": plan.get("case_id"),
        "status": "fail" if errors else ("warn" if warnings else "pass"),
        "pptx": str(path),
        "sha256": sha256_file(path),
        "slide_count": len(slides),
        "page_records": page_records,
        "errors": errors,
        "warnings": warnings,
        "overflow_estimates": overflow,
        "explicit_fonts": sorted(fonts),
        "pptx_embedded_font_parts": embedded_fonts,
        "keep_preservation": keep_preservation,
        "evidence_coverage": evidence_summary,
        "technical_checks": checks,
    }
    write_json(args.out, report)
    print(json.dumps({"status": report["status"], "slides": len(slides), "errors": len(errors), "warnings": len(warnings), "output": str(Path(args.out).resolve())}, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
