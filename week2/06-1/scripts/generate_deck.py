#!/usr/bin/env python3
"""Generate an editable PPTX from a validated plan and a real master/layout."""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from common import canonical_hash, load_json, sha256_file, write_json

try:
    from PIL import Image
    from pptx import Presentation
    from pptx import __version__ as pptx_version
    from pptx.enum.shapes import PP_PLACEHOLDER, MSO_SHAPE_TYPE
    from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
    from pptx.util import Inches, Pt
except ImportError as error:
    raise SystemExit("Requires python-pptx>=1.0 and Pillow") from error

GENERATED_FOOTER = "PAP_SOURCE_FOOTER"
GENERATED_PREFIX = "PAP_"


def bullet_text(item) -> str:
    return item.get("text", "") if isinstance(item, dict) else str(item)


def bullet_level(item) -> int:
    return int(item.get("level", 0)) if isinstance(item, dict) else 0


def all_layouts(prs):
    return [(master_index, layout_index, layout) for master_index, master in enumerate(prs.slide_masters) for layout_index, layout in enumerate(master.slide_layouts)]


def resolve_layout(prs, selector):
    layouts = all_layouts(prs)
    if isinstance(selector, int):
        if 0 <= selector < len(layouts):
            return layouts[selector][2], f"global-layout-{selector}"
        raise ValueError(f"Layout index {selector} outside 0..{len(layouts)-1}")
    selector_text = str(selector).replace("\\", "/")
    if "slidelayout" in selector_text.lower() and selector_text.lower().endswith(".xml"):
        normalized = "/" + selector_text.lstrip("/")
        matches = [entry for entry in layouts if str(entry[2].part.partname) == normalized]
    else:
        matches = [entry for entry in layouts if entry[2].name == str(selector)]
    if not matches:
        available = [f"{entry[2].name} ({entry[2].part.partname})" for entry in layouts]
        raise ValueError(f"Layout {selector!r} not found; available: {available}")
    if len(matches) > 1:
        partnames = [str(entry[2].part.partname) for entry in matches]
        raise ValueError(f"Layout name {selector!r} is ambiguous; use layout partname from {partnames}")
    return matches[0][2], str(matches[0][2].part.partname)


def delete_shape(shape) -> None:
    element = shape._element
    element.getparent().remove(element)


def find_placeholder(slide, idx=None, title=False):
    if idx is not None:
        for shape in slide.placeholders:
            if int(shape.placeholder_format.idx) == int(idx):
                return shape
        raise ValueError(f"Placeholder idx={idx} not found on slide")
    if title:
        return slide.shapes.title
    excluded = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.SUBTITLE, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER}
    candidates = [shape for shape in slide.placeholders if shape.placeholder_format.type not in excluded and getattr(shape, "has_text_frame", False)]
    candidates.sort(key=lambda shape: (shape.top, shape.left))
    return candidates[0] if candidates else None


def set_run_size(paragraph, size_pt) -> None:
    if size_pt:
        for run in paragraph.runs:
            run.font.size = Pt(float(size_pt))


def set_title(slide, text, slide_plan, deviations) -> None:
    shape = find_placeholder(slide, slide_plan.get("title_placeholder_idx"), title=True)
    if shape is None:
        shape = slide.shapes.add_textbox(Inches(0.5), Inches(0.25), slide.part.package.presentation_part.presentation.slide_width - Inches(1), Inches(0.7))
        shape.name = GENERATED_PREFIX + "TITLE"
        deviations.append("Title placeholder unavailable; added a text box in template coordinates")
    shape.text_frame.clear()
    shape.text_frame.word_wrap = True
    shape.text_frame.auto_size = MSO_AUTO_SIZE.NONE
    paragraph = shape.text_frame.paragraphs[0]
    paragraph.text = str(text)
    set_run_size(paragraph, slide_plan.get("title_font_size_pt"))


def set_bullets(slide, bullets, slide_plan, region=None, deviations=None):
    deviations = deviations if deviations is not None else []
    shape = find_placeholder(slide, slide_plan.get("body_placeholder_idx"), title=False)
    if shape is None:
        box = region or (Inches(0.6), Inches(1.4), slide.part.package.presentation_part.presentation.slide_width - Inches(1.2), Inches(4.8))
        shape = slide.shapes.add_textbox(*box)
        shape.name = GENERATED_PREFIX + "BODY"
        deviations.append("Body placeholder unavailable; added an editable text box")
        prefix_bullets = True
    else:
        prefix_bullets = False
    if region is not None:
        shape.left, shape.top, shape.width, shape.height = region
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    if not bullets:
        frame.paragraphs[0].text = ""
        return shape
    for index, item in enumerate(bullets):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = ("• " if prefix_bullets and bullet_level(item) == 0 else "") + bullet_text(item)
        paragraph.level = bullet_level(item)
        paragraph.space_after = Pt(6)
        set_run_size(paragraph, slide_plan.get("body_font_size_pt") or (20 if prefix_bullets else None))
    return shape


def content_region(prs, slide, slide_plan):
    body = find_placeholder(slide, slide_plan.get("body_placeholder_idx"), title=False)
    if body is not None:
        return body.left, body.top, body.width, body.height
    return Inches(0.65), Inches(1.45), prs.slide_width - Inches(1.3), prs.slide_height - Inches(2.1)


def fit_dimensions(image_path, cell_width, cell_height, crop=None):
    with Image.open(image_path) as image:
        width_px, height_px = image.size
    crop = crop or {}
    visible_width = max(0.01, 1 - (float(crop.get("left", 0)) + float(crop.get("right", 0))) / 100)
    visible_height = max(0.01, 1 - (float(crop.get("top", 0)) + float(crop.get("bottom", 0))) / 100)
    ratio = (width_px * visible_width) / max(1, height_px * visible_height)
    width = cell_width
    height = int(width / ratio)
    if height > cell_height:
        height = cell_height
        width = int(height * ratio)
    return max(1, width), max(1, height)


def add_caption(slide, text, left, top, width, height, name):
    shape = slide.shapes.add_textbox(left, top, width, height)
    shape.name = name
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.margin_top = 0
    frame.margin_bottom = 0
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    paragraph.alignment = PP_ALIGN.CENTER
    set_run_size(paragraph, 9)
    return shape


def add_visuals(slide, visuals, region, prs, deviations):
    left, top, width, height = region
    count = len(visuals)
    if not count:
        return
    columns = 1 if count == 1 else 2
    rows = int(math.ceil(count / columns))
    gap = Inches(0.12)
    cell_width = int((width - gap * (columns - 1)) / columns)
    cell_height = int((height - gap * (rows - 1)) / rows)
    caption_height = Inches(0.44) if count <= 2 else Inches(0.34)
    for index, visual in enumerate(visuals):
        row, column = divmod(index, columns)
        cell_left = int(left + column * (cell_width + gap))
        cell_top = int(top + row * (cell_height + gap))
        path = Path(visual["path"])
        picture_height = max(1, cell_height - caption_height)
        picture_width, fitted_height = fit_dimensions(path, cell_width, picture_height, visual.get("crop"))
        picture_left = int(cell_left + (cell_width - picture_width) / 2)
        picture_top = int(cell_top + (picture_height - fitted_height) / 2)
        picture = slide.shapes.add_picture(str(path), picture_left, picture_top, width=picture_width, height=fitted_height)
        picture.name = f"{GENERATED_PREFIX}VISUAL_{index+1}"
        crop = visual.get("crop") or {}
        picture.crop_left = float(crop.get("left", 0)) / 100
        picture.crop_top = float(crop.get("top", 0)) / 100
        picture.crop_right = float(crop.get("right", 0)) / 100
        picture.crop_bottom = float(crop.get("bottom", 0)) / 100
        try:
            picture._element.nvPicPr.cNvPr.set("descr", visual.get("alt_text") or visual.get("caption") or visual["source_ref"])
        except AttributeError:
            pass
        caption = visual.get("caption") or visual["source_ref"]
        if visual.get("source_ref") not in caption:
            caption = f"{visual['source_ref']}. {caption}"
        add_caption(slide, caption, cell_left, int(cell_top + cell_height - caption_height), cell_width, caption_height, f"{GENERATED_PREFIX}CAPTION_{index+1}")


def add_table(slide, table_plan, region):
    headers = table_plan["headers"]
    rows = table_plan.get("rows", [])
    if any(len(row) != len(headers) for row in rows):
        raise ValueError("Every table row must have the same number of cells as headers")
    left, top, width, height = region
    table_shape = slide.shapes.add_table(len(rows) + 1, len(headers), left, top, width, height)
    table_shape.name = GENERATED_PREFIX + "TABLE"
    table = table_shape.table
    for column, header in enumerate(headers):
        table.cell(0, column).text = str(header)
    for row_index, row in enumerate(rows, 1):
        for column, value in enumerate(row):
            table.cell(row_index, column).text = "" if value is None else str(value)
    for row in table.rows:
        for cell in row.cells:
            cell.text_frame.word_wrap = True
            for paragraph in cell.text_frame.paragraphs:
                set_run_size(paragraph, 12 if len(rows) > 5 else 14)
    return table_shape


def add_source_footer(slide, sources, prs):
    for shape in list(slide.shapes):
        if shape.name == GENERATED_FOOTER:
            delete_shape(shape)
    parts = []
    for source in sources:
        item = str(source.get("source_ref", "")).strip()
        if source.get("pdf_page"):
            item += f", PDF p.{source['pdf_page']}"
        if item and item not in parts:
            parts.append(item)
    if not parts:
        return
    text = "Sources: " + " | ".join(parts)
    shape = slide.shapes.add_textbox(Inches(0.45), prs.slide_height - Inches(0.32), prs.slide_width - Inches(0.9), Inches(0.2))
    shape.name = GENERATED_FOOTER
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = False
    frame.margin_top = 0
    frame.margin_bottom = 0
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    set_run_size(paragraph, 8)


def set_notes(slide, notes) -> None:
    text = f"Transition: {notes.get('transition', '')}\nEmphasis: {notes.get('emphasis', '')}\nIf asked: {notes.get('question_answer', '')}"
    frame = slide.notes_slide.notes_text_frame
    if frame is None:
        raise ValueError("The notes master has no editable notes body; repair the template notes master or record partial delivery")
    frame.text = text


def split_content_regions(region, plan, has_text, has_second_object):
    """Return disjoint text and object regions; wide tables stack below text."""
    if not (has_text and has_second_object):
        return region, region
    left, top, width, height = region
    table = plan.get("table") or {}
    if table and len(table.get("headers", [])) >= 4:
        gap = int(height * 0.04)
        text_height = int(height * 0.34)
        return (left, top, width, text_height), (left, top + text_height + gap, width, height - text_height - gap)
    text_length = sum(len(bullet_text(item)) for item in plan.get("bullets", []))
    text_share = min(0.52, max(0.38, 0.38 + text_length / 1800))
    gap = int(width * 0.03)
    text_width = int(width * text_share)
    return (left, top, text_width, height), (left + text_width + gap, top, width - text_width - gap, height)


def update_slide(slide, plan, prs, deviations):
    origin = plan.get("origin", {})
    fields = set(origin.get("update_fields", []))
    if "layout" in fields:
        raise ValueError("Changing an existing slide layout is not lossless; create a new replacement and record deletion of the original")
    if "title" in fields:
        set_title(slide, plan["title"], plan, deviations)
    if "subtitle" in fields:
        subtitle = next((shape for shape in slide.placeholders if shape.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE), None)
        if subtitle is None:
            deviations.append("Subtitle placeholder unavailable; subtitle update skipped and recorded")
        else:
            subtitle.text = plan.get("subtitle", "")
    region = content_region(prs, slide, plan)
    has_visuals = bool(plan.get("visuals")) and "visuals" in fields
    has_table = bool(plan.get("table")) and "table" in fields
    has_existing_secondary = any(shape.shape_type == 13 or getattr(shape, "has_table", False) for shape in slide.shapes)
    has_text = bool(plan.get("bullets"))
    bullet_region, visual_region = split_content_regions(region, plan, has_text, has_visuals or has_table or has_existing_secondary)
    if "bullets" in fields:
        set_bullets(slide, plan.get("bullets", []), plan, bullet_region, deviations)
    if "visuals" in fields:
        if plan.get("visual_mode") not in {"add", "replace"}:
            raise ValueError("Updating visuals requires explicit visual_mode=add or replace")
        if plan.get("visual_mode") == "replace" and "replace_visual_shape_names" not in plan:
            raise ValueError("visual_mode=replace requires replace_visual_shape_names (an empty list is allowed only when no old visual is replaced)")
        for name in plan.get("replace_visual_shape_names", []):
            match = next((shape for shape in slide.shapes if shape.name == name), None)
            if match is None:
                deviations.append(f"Requested visual replacement target not found: {name}")
            else:
                delete_shape(match)
        add_visuals(slide, plan.get("visuals", []), visual_region, prs, deviations)
    if "table" in fields and plan.get("table"):
        if plan.get("table_mode") not in {"add", "replace"}:
            raise ValueError("Updating a table requires explicit table_mode=add or replace")
        if plan.get("table_mode") == "replace":
            if "replace_table_shape_names" not in plan:
                raise ValueError("table_mode=replace requires replace_table_shape_names")
            for name in plan.get("replace_table_shape_names", []):
                match = next((shape for shape in slide.shapes if shape.name == name), None)
                if match is None:
                    raise ValueError(f"Table replacement target not found: {name}")
                delete_shape(match)
        add_table(slide, plan["table"], visual_region)
    if "sources" in fields:
        add_source_footer(slide, plan.get("sources", []), prs)
    if "speaker_notes" in fields:
        set_notes(slide, plan["speaker_notes"])


def create_slide(prs, plan, deviations):
    layout, resolved = resolve_layout(prs, plan.get("layout"))
    slide = prs.slides.add_slide(layout)
    set_title(slide, plan["title"], plan, deviations)
    region = content_region(prs, slide, plan)
    has_second_object = bool(plan.get("visuals")) or bool(plan.get("table"))
    if plan.get("subtitle"):
        subtitle = next((shape for shape in slide.placeholders if shape.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE), None)
        if subtitle is not None:
            subtitle.text = plan["subtitle"]
    bullet_region, visual_region = split_content_regions(region, plan, bool(plan.get("bullets")), has_second_object)
    if plan.get("bullets"):
        set_bullets(slide, plan["bullets"], plan, bullet_region, deviations)
    else:
        body = find_placeholder(slide, plan.get("body_placeholder_idx"), title=False)
        if body is not None:
            body.text = ""
    if plan.get("table"):
        add_table(slide, plan["table"], visual_region)
    elif plan.get("visuals"):
        add_visuals(slide, plan["visuals"], visual_region, prs, deviations)
    if plan.get("source_footer", True):
        add_source_footer(slide, plan.get("sources", []), prs)
    set_notes(slide, plan["speaker_notes"])
    return slide, resolved


def remove_all_slides(prs):
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)


def preflight_partition(plan, original_count):
    seen = []
    for slide_plan in plan.get("slides", []):
        origin = slide_plan.get("origin", {})
        if origin.get("action") in {"keep", "update"}:
            page = origin.get("original_page")
            if not isinstance(page, int) or not 1 <= page <= original_count:
                raise ValueError(f"Invalid original_page {page!r}; expected 1..{original_count}")
            seen.append(page)
        elif origin.get("action") != "new":
            raise ValueError("Every final slide must declare origin.action=new, keep or update")
    deleted = plan.get("deleted_original_pages", [])
    if not isinstance(deleted, list) or any(not isinstance(page, int) or not 1 <= page <= original_count for page in deleted):
        raise ValueError("deleted_original_pages must contain valid unique original page numbers")
    if len(seen) != len(set(seen)) or len(deleted) != len(set(deleted)):
        raise ValueError("Duplicate original slide references or deletions")
    if set(seen) & set(deleted):
        raise ValueError("An original slide cannot be both retained and deleted")
    expected = set(range(1, original_count + 1))
    if set(seen) | set(deleted) != expected:
        raise ValueError("keep/update/delete must account for every original slide before any modification")


def evidence_document(plan, validation):
    entries = []
    for slide in plan.get("slides", []):
        for source in slide.get("sources", []):
            entries.append({
                "page_index": slide["page_index"],
                "claim": slide["claim"],
                "role": slide["role"],
                "source_type": source["source_type"],
                "source_ref": source["source_ref"],
                "source_id": source.get("source_id"),
                "pdf_page": source.get("pdf_page"),
                "section": source.get("section") or "",
                "quote": source.get("quote", ""),
                "attribution": source.get("attribution", "unknown"),
                "supports": list(source.get("supports", [])),
                "context": source.get("context", ""),
                  "visuals": [{key: visual.get(key) for key in ["path", "source_id", "pdf_page", "source_image_sha256", "source_ref", "kind", "evidence_nature", "panel", "crop"]} for visual in slide.get("visuals", []) if visual.get("source_ref") == source.get("source_ref") and visual.get("source_id") == source.get("source_id") and visual.get("pdf_page") == source.get("pdf_page")],
                "confidence": float(source["confidence"]),
                "check": source["check"],
            })
    return {
        "schema_version": "1.1",
        "case_id": plan["case_id"],
        "plan_sha256": validation.get("plan_sha256"),
        "outline_path": plan.get("outline_path"),
        "slide_count_rule": plan.get("slide_count_rule"),
        "coverage_notes": plan.get("coverage_notes"),
        "entries": entries,
        "verification_summary": {
            "covered_pages": len({entry["page_index"] for entry in entries}),
            "total_pages": len(plan.get("slides", [])),
            "quote_check": validation.get("checks", {}).get("quote_verification", "not-run"),
            "numeric_check": validation.get("checks", {}).get("numeric_verification", "not-run"),
            "cross_reference_check": validation.get("checks", {}).get("cross_reference_verification", "not-run"),
            "plan_validation_status": validation.get("status"),
            "plan_validation_sha256": validation.get("plan_sha256"),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--validation", required=True, help="plan_validation.json produced for this exact plan file")
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--evidence-out")
    args = parser.parse_args()
    plan = load_json(args.plan)
    validation = load_json(args.validation)
    failed_verifications = [key for key in ["quote_verification", "numeric_verification", "cross_reference_verification"] if validation.get("checks", {}).get(key) == "fail"]
    if validation.get("status") == "fail" or failed_verifications:
        raise ValueError(f"Plan validation failed; repair the earliest failing stage before generation: {failed_verifications}")
    if validation.get("plan_sha256") != sha256_file(args.plan):
        raise ValueError("Validation report does not match the exact current plan file")
    if validation.get("case_id") != plan.get("case_id"):
        raise ValueError("Validation report case_id differs from plan")
    if plan.get("mode") not in {"build-from-scratch", "edit-adapt"}:
        raise ValueError("Unsupported or unresolved mode")
    output = Path(args.output).resolve()
    template = Path(plan["template_path"]).resolve()
    if output == template or (plan.get("starting_deck_path") and output == Path(plan["starting_deck_path"]).resolve()):
        raise ValueError("Output must not overwrite the template or starting deck")
    if plan["mode"] == "edit-adapt":
        starting = Path(plan["starting_deck_path"]).resolve()
        if sha256_file(starting) != sha256_file(template):
            raise ValueError("This lossless editor requires the starting deck to contain the required target layouts. Apply a distinct template with a real Office template-application workflow first, inspect the result, then use that inspected deck as both starting_deck_path and template_path.")
    prs = Presentation(str(template if plan["mode"] == "build-from-scratch" else plan["starting_deck_path"]))
    if plan["mode"] == "edit-adapt":
        preflight_partition(plan, len(prs.slides))
    generation = []
    if plan["mode"] == "build-from-scratch":
        remove_all_slides(prs)
        for slide_plan in plan["slides"]:
            deviations = []
            slide, resolved = create_slide(prs, slide_plan, deviations)
            generation.append({"page_index": slide_plan["page_index"], "action": "new", "layout": resolved, "deviations": deviations})
    else:
        original_slides = list(prs.slides)
        original_elements = list(prs.slides._sldIdLst)
        original_count = len(original_slides)
        final_elements = []
        for slide_plan in plan["slides"]:
            origin = slide_plan.get("origin", {})
            action = origin.get("action")
            deviations = []
            if action == "new":
                slide, resolved = create_slide(prs, slide_plan, deviations)
                element = list(prs.slides._sldIdLst)[-1]
            else:
                original_page = int(origin["original_page"])
                if not 1 <= original_page <= original_count:
                    raise ValueError(f"original_page {original_page} outside 1..{original_count}")
                slide = original_slides[original_page - 1]
                element = original_elements[original_page - 1]
                resolved = str(slide.slide_layout.part.partname)
                if action == "update":
                    update_slide(slide, slide_plan, prs, deviations)
            final_elements.append(element)
            generation.append({"page_index": slide_plan["page_index"], "action": action, "original_page": origin.get("original_page"), "layout": resolved, "deviations": deviations})
        deleted = set(plan.get("deleted_original_pages", []))
        for page in sorted(deleted, reverse=True):
            if not 1 <= page <= original_count:
                raise ValueError(f"Deleted original page {page} outside 1..{original_count}")
            prs.part.drop_rel(original_elements[page - 1].rId)
        slide_id_list = prs.slides._sldIdLst
        for element in list(slide_id_list):
            slide_id_list.remove(element)
        for element in final_elements:
            slide_id_list.append(element)
    if len(prs.slides) > int(plan["max_slides"]):
        raise ValueError("Generated slide count exceeds max_slides")
    if plan.get("slide_count_rule", {}).get("mode") == "exact" and len(prs.slides) != int(plan["slide_count_rule"]["value"]):
        raise ValueError("Generated slide count violates the exact slide-count rule")
    try:
        prs.part.content_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
    except (AttributeError, TypeError):
        pass
    output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output))
    report = {
        "schema_version": "1.1",
        "case_id": plan["case_id"],
        "output": str(output),
        "output_sha256": sha256_file(output),
        "validation_sha256": sha256_file(args.validation),
        "slide_count": len(prs.slides),
        "python_pptx_version": pptx_version,
        "plan_sha256": sha256_file(args.plan),
        "plan_canonical_json_sha256": canonical_hash(plan),
        "slides": generation,
        "change_log": plan.get("change_log", []),
        "uncertainties": plan.get("uncertainties", []),
    }
    write_json(args.report, report)
    if args.evidence_out:
        write_json(args.evidence_out, evidence_document(plan, validation))
    print(json.dumps({"status": "success", "slides": len(prs.slides), "output": str(output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
