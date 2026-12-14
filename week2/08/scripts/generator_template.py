#!/usr/bin/env python3
"""Generate or selectively edit an evidence-linked PPTX using an actual template."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.util import Inches, Pt

PLAN_REQUIRED = ["schema_version", "case_id", "mode", "title", "goal_ref", "audience_ref", "goal_summary", "audience_summary", "slide_limit", "total_duration_seconds", "slides", "selection_log", "template", "deterministic_policy"]
SLIDE_REQUIRED = ["page_index", "action", "role", "claim", "bullets", "evidence_ids", "visual", "notes", "duration_seconds", "layout_name", "evidence_strength", "on_slide_source"]
EVIDENCE_REQUIRED = ["evidence_id", "page_index", "claim", "role", "evidence_strength", "source_type", "source_ref", "quote", "confidence", "check"]


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_input_path(path: Path | None, case_path: Path) -> Path | None:
    if path is None:
        return None
    if path.is_absolute():
        return path.resolve()
    candidate = case_path.resolve().parent / path
    return candidate.resolve() if candidate.exists() else path.resolve()


def records_of(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("records"), list):
        return value["records"]
    raise ValueError("Evidence map must be a list or an object with records")


def validate(plan: dict[str, Any], evidence_records: list[dict[str, Any]], case: dict[str, Any]) -> tuple[list[str], dict[str, dict[str, Any]]]:
    errors: list[str] = []
    for key in PLAN_REQUIRED:
        if key not in plan:
            errors.append(f"plan missing {key}")
    expected_case = str(case.get("case_id") or case.get("id") or "")
    if expected_case and plan.get("case_id") != expected_case:
        errors.append(f"plan case_id {plan.get('case_id')!r} != case {expected_case!r}")
    slides = plan.get("slides", [])
    if not isinstance(slides, list) or not slides:
        errors.append("plan.slides must be a nonempty list")
        slides = []
    evidence_by_id: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(evidence_records):
        for key in EVIDENCE_REQUIRED:
            if key not in record:
                errors.append(f"evidence[{index}] missing {key}")
        evidence_id = record.get("evidence_id")
        if not isinstance(evidence_id, str) or not evidence_id:
            errors.append(f"evidence[{index}] has invalid evidence_id")
        elif evidence_id in evidence_by_id:
            errors.append(f"duplicate evidence_id {evidence_id}")
        else:
            evidence_by_id[evidence_id] = record
        if record.get("evidence_strength") not in {"strong", "medium", "weak"}:
            errors.append(f"{evidence_id}: invalid evidence_strength")
        if record.get("role") not in {"question", "method", "result", "limitation"}:
            errors.append(f"{evidence_id}: invalid role")
        if record.get("check") not in {"pass", "warn", "fail"}:
            errors.append(f"{evidence_id}: invalid check")
    active_create = [slide for slide in slides if slide.get("action") != "delete"]
    if plan.get("mode") == "create":
        expected_pages = list(range(1, len(active_create) + 1))
        if [slide.get("page_index") for slide in active_create] != expected_pages:
            errors.append("create mode slides must be ordered with consecutive page_index values starting at 1")
        if len(active_create) > int(plan.get("slide_limit", 0)):
            errors.append("active slide count exceeds slide_limit")
    total_duration = 0
    for index, slide in enumerate(slides):
        for key in SLIDE_REQUIRED:
            if key not in slide:
                errors.append(f"slides[{index}] missing {key}")
        page_index = slide.get("page_index")
        if not isinstance(page_index, int) or page_index < 1:
            errors.append(f"slides[{index}] invalid page_index")
        if slide.get("action") not in {"new", "update", "keep", "delete"}:
            errors.append(f"slides[{index}] invalid action")
        if plan.get("mode") == "create" and slide.get("action") != "new":
            errors.append(f"create mode requires new action at slides[{index}]")
        bullets = slide.get("bullets", [])
        if not isinstance(bullets, list) or len(bullets) > 5:
            errors.append(f"slides[{index}] bullets must be a list of at most five")
            bullets = []
        page_evidence = set(slide.get("evidence_ids", []))
        for bullet in bullets:
            if not isinstance(bullet, dict) or not bullet.get("text"):
                errors.append(f"slides[{index}] contains invalid bullet")
                continue
            if slide.get("action") != "delete" and not bullet.get("evidence_ids"):
                errors.append(f"slide {page_index}: every visible bullet must link at least one evidence_id")
            for evidence_id in bullet.get("evidence_ids", []):
                page_evidence.add(evidence_id)
        for evidence_id in sorted(page_evidence):
            record = evidence_by_id.get(evidence_id)
            if record is None:
                errors.append(f"slide {page_index}: unknown evidence_id {evidence_id}")
            elif record.get("page_index") != page_index:
                errors.append(f"slide {page_index}: {evidence_id} points to page {record.get('page_index')}")
        duration = slide.get("duration_seconds")
        if not isinstance(duration, int) or duration < 1:
            errors.append(f"slide {page_index}: invalid duration_seconds")
        elif slide.get("action") != "delete":
            total_duration += duration
        notes = slide.get("notes", {})
        visible = {re.sub(r"\s+", " ", str(slide.get("claim", ""))).strip().casefold()}
        visible.update(re.sub(r"\s+", " ", str(item.get("text", ""))).strip().casefold() for item in bullets if isinstance(item, dict))
        for field in ("transition", "emphasis", "backup_evidence"):
            note = notes.get(field) if isinstance(notes, dict) else None
            if not isinstance(note, str) or not note.strip():
                errors.append(f"slide {page_index}: notes.{field} is empty")
            elif re.sub(r"\s+", " ", note).strip().casefold() in visible:
                errors.append(f"slide {page_index}: notes.{field} duplicates visible text")
        visual = slide.get("visual", {})
        if not isinstance(visual, dict) or visual.get("status") not in {"available", "missing", "low_resolution", "bitmap_values_unavailable", "not_needed"}:
            errors.append(f"slide {page_index}: invalid visual.status")
        elif visual.get("status") in {"available", "low_resolution", "bitmap_values_unavailable"} and not visual.get("asset_path"):
            errors.append(f"slide {page_index}: visual status requires asset_path")
    if total_duration > int(plan.get("total_duration_seconds", 0)):
        errors.append(f"slide durations total {total_duration}s > budget {plan.get('total_duration_seconds')}s")
    if not plan.get("selection_log"):
        errors.append("selection_log must document at least one traceable selection decision")
    deterministic = plan.get("deterministic_policy", {})
    if deterministic.get("randomization") is not False or deterministic.get("numeric_rounding") != "preserve-source":
        errors.append("deterministic_policy must disable randomization and preserve source numbers")
    return errors, evidence_by_id


def remove_slide(prs: Presentation, index: int) -> None:
    slide_id = prs.slides._sldIdLst[index]
    relationship_id = slide_id.rId
    prs.slides._sldIdLst.remove(slide_id)
    prs.part.drop_rel(relationship_id)


def move_last_slide(prs: Presentation, target_index: int) -> None:
    slide_ids = prs.slides._sldIdLst
    slide_id = slide_ids[-1]
    slide_ids.remove(slide_id)
    slide_ids.insert(max(0, min(target_index, len(slide_ids))), slide_id)


def layout_for(prs: Presentation, requested: str | None, role: str, changes: list[dict[str, Any]], page_index: int) -> Any:
    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    if not layouts:
        raise ValueError("Template has no slide layouts")
    if requested:
        for layout in layouts:
            if layout.name == requested:
                return layout
        for layout in layouts:
            if layout.name.casefold() == requested.casefold():
                return layout
    candidates = []
    for layout in layouts:
        types = {placeholder.placeholder_format.type for placeholder in layout.placeholders}
        has_title = bool(types & {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE})
        has_body = bool(types & {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE})
        score = (2 if has_title else 0) + (2 if has_body else 0)
        if role == "title" and "title" in layout.name.casefold():
            score += 2
        if "blank" in layout.name.casefold():
            score -= 3
        candidates.append((score, -len(layout.placeholders), layout))
    selected = max(candidates, key=lambda item: (item[0], item[1]))[2]
    changes.append({"page_index": page_index, "action": "layout_fallback", "requested": requested, "selected": selected.name, "reason": "Requested layout unavailable; selected an existing template layout with title/content support."})
    return selected


def set_font(paragraph: Any, font_name: str | None, size: int | None = None) -> None:
    if font_name:
        paragraph.font.name = font_name
    if size:
        paragraph.font.size = Pt(size)


def title_shape(slide: Any) -> Any | None:
    if slide.shapes.title is not None:
        return slide.shapes.title
    for shape in slide.placeholders:
        if shape.placeholder_format.type in {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}:
            return shape
    return None


def body_shapes(slide: Any, title: Any | None) -> list[Any]:
    excluded = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.PICTURE}
    result = []
    for shape in slide.placeholders:
        if title is not None and shape.shape_id == title.shape_id:
            continue
        if shape.placeholder_format.type not in excluded and getattr(shape, "has_text_frame", False):
            result.append(shape)
    return sorted(result, key=lambda shape: shape.placeholder_format.idx)


def remove_named_shapes(slide: Any, names: list[str]) -> None:
    for shape in list(slide.shapes):
        if shape.name in names or shape.name.startswith("APO_"):
            shape._element.getparent().remove(shape._element)


def clear_update_content(slide: Any, preserve_names: list[str]) -> None:
    """Replace target-page content while retaining title/body, template furniture and explicit preserves."""
    title = title_shape(slide)
    bodies = body_shapes(slide, title)
    primary_body = bodies[0] if bodies else None
    retained_ids = {shape.shape_id for shape in (title, primary_body) if shape is not None}
    furniture = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.SLIDE_NUMBER}
    for shape in list(slide.shapes):
        if shape.shape_id in retained_ids or shape.name in preserve_names:
            continue
        if shape.is_placeholder and shape.placeholder_format.type in furniture:
            continue
        shape._element.getparent().remove(shape._element)


def add_textbox(slide: Any, prs: Presentation, left: int, top: int, width: int, height: int, name: str) -> Any:
    shape = slide.shapes.add_textbox(left, top, width, height)
    shape.name = name
    return shape


def add_source_strip(slide: Any, prs: Presentation, text: str, font_name: str | None) -> None:
    height = Inches(0.24)
    top = prs.slide_height - Inches(0.36)
    for shape in slide.placeholders:
        if shape.placeholder_format.type == PP_PLACEHOLDER.FOOTER:
            top = min(top, shape.top - height - Inches(0.03))
    box = add_textbox(slide, prs, Inches(0.45), top, prs.slide_width - Inches(0.9), height, "APO_Source")
    frame = box.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    paragraph = frame.paragraphs[0]
    paragraph.text = f"Source: {text}"
    set_font(paragraph, font_name, 9)


def resolve_asset(asset: str, asset_root: Path) -> Path:
    path = Path(asset)
    return path.resolve() if path.is_absolute() else (asset_root / path).resolve()


def add_visual(slide: Any, prs: Presentation, visual: dict[str, Any], body: Any | None, asset_root: Path, font_name: str | None, changes: list[dict[str, Any]], page_index: int) -> None:
    if visual.get("status") == "not_needed":
        return
    if visual.get("status") == "missing":
        changes.append({"page_index": page_index, "action": "visual_missing", "source_ref": visual.get("source_ref"), "detail": "No placeholder image inserted; source marked as missing."})
        return
    asset = resolve_asset(str(visual.get("asset_path")), asset_root)
    if not asset.is_file():
        raise FileNotFoundError(f"Visual asset does not exist: {asset}")
    picture_placeholder = None
    for placeholder in slide.placeholders:
        if placeholder.placeholder_format.type == PP_PLACEHOLDER.PICTURE:
            picture_placeholder = placeholder
            break
    if picture_placeholder is not None:
        picture = picture_placeholder.insert_picture(str(asset))
        picture.name = "APO_Visual"
    else:
        if body is not None:
            original_width = body.width
            body.width = int(original_width * 0.45)
            left = body.left + body.width + Inches(0.18)
            top = body.top
            width = max(Inches(1), prs.slide_width - left - Inches(0.45))
            height = body.height
        else:
            left, top = Inches(0.5), Inches(1.4)
            width, height = prs.slide_width - Inches(1), prs.slide_height - Inches(2.1)
        from PIL import Image
        with Image.open(asset) as image:
            pixel_width, pixel_height = image.size
        scale = min(width / pixel_width, height / pixel_height)
        display_width = max(1, int(pixel_width * scale))
        display_height = max(1, int(pixel_height * scale))
        picture = slide.shapes.add_picture(str(asset), left + int((width - display_width) / 2), top + int((height - display_height) / 2), width=display_width, height=display_height)
        picture.name = "APO_Visual"
        dpi = pixel_width / (display_width / 914400) if display_width else math.inf
        if dpi < 120 or visual.get("status") == "low_resolution":
            changes.append({"page_index": page_index, "action": "low_resolution_warning", "asset": str(asset), "estimated_effective_dpi": round(dpi, 1), "detail": "Original aspect ratio retained; no synthetic upscaling or data redraw."})
    caption = visual.get("caption", "").strip()
    if caption:
        caption_box = add_textbox(slide, prs, picture.left, min(picture.top + picture.height + Inches(0.03), prs.slide_height - Inches(0.65)), picture.width, Inches(0.32), "APO_Caption")
        frame = caption_box.text_frame
        frame.clear()
        frame.word_wrap = True
        paragraph = frame.paragraphs[0]
        paragraph.text = caption
        set_font(paragraph, font_name, 10)


def populate_slide(slide: Any, prs: Presentation, spec: dict[str, Any], asset_root: Path, font_name: str | None, changes: list[dict[str, Any]]) -> None:
    page_index = spec["page_index"]
    if spec.get("action") == "update" and spec.get("clear_content", True):
        clear_update_content(slide, list(spec.get("preserve_shape_names", [])))
        changes.append({"page_index": page_index, "action": "clear_target_content", "preserve_shape_names": spec.get("preserve_shape_names", []), "detail": "Removed stale target-page content; retained title/primary body placeholders, template furniture and explicitly preserved shapes."})
    else:
        remove_named_shapes(slide, list(spec.get("remove_shape_names", [])))
    title = title_shape(slide)
    if title is None:
        title = add_textbox(slide, prs, Inches(0.45), Inches(0.25), prs.slide_width - Inches(0.9), Inches(0.65), "APO_Title")
        changes.append({"page_index": page_index, "action": "title_textbox_added", "reason": "Selected template layout had no title placeholder."})
    title.text_frame.clear()
    title.text_frame.word_wrap = True
    title_paragraph = title.text_frame.paragraphs[0]
    title_paragraph.text = spec["claim"]
    set_font(title_paragraph, font_name)
    bodies = body_shapes(slide, title)
    body = bodies[0] if bodies else None
    if body is None:
        body = add_textbox(slide, prs, Inches(0.5), Inches(1.25), prs.slide_width - Inches(1), prs.slide_height - Inches(1.85), "APO_Body")
        changes.append({"page_index": page_index, "action": "body_textbox_added", "reason": "Selected template layout had no body placeholder."})
    frame = body.text_frame
    frame.clear()
    frame.word_wrap = True
    bullets = spec.get("bullets", [])
    longest = max([len(str(item.get("text", ""))) for item in bullets] + [0])
    font_size = 18 if longest > 100 or len(bullets) >= 5 else 20
    for index, item in enumerate(bullets):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = item["text"]
        paragraph.level = 0
        paragraph.space_after = Pt(7)
        set_font(paragraph, font_name, font_size)
    add_visual(slide, prs, spec.get("visual", {}), body, asset_root, font_name, changes, page_index)
    add_source_strip(slide, prs, spec["on_slide_source"] + f" | evidence: {spec['evidence_strength']}", font_name)
    notes = spec["notes"]
    notes_text = f"Transition\n{notes['transition']}\n\nEmphasis\n{notes['emphasis']}\n\nBackup evidence\n{notes['backup_evidence']}"
    slide.notes_slide.notes_text_frame.text = notes_text
    changes.append({"page_index": page_index, "action": spec["action"], "layout": slide.slide_layout.name, "evidence_ids": spec.get("evidence_ids", []), "visual_status": spec.get("visual", {}).get("status")})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--start-deck", type=Path)
    parser.add_argument("--asset-root", type=Path, default=Path.cwd())
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()

    case = load_json(args.case)
    plan = load_json(args.plan)
    evidence_records = records_of(load_json(args.evidence))
    errors, _ = validate(plan, evidence_records, case)
    if errors:
        for error in errors:
            print(f"PLAN ERROR: {error}", file=sys.stderr)
        return 2

    mode = plan["mode"]
    raw_template_path = args.template or (Path(plan["template"]["path"]) if plan.get("template", {}).get("path") else None)
    template_path = resolve_input_path(raw_template_path, args.case)
    start_deck = resolve_input_path(args.start_deck, args.case)
    warnings: list[str] = []
    changes: list[dict[str, Any]] = []
    if mode in {"edit", "adapt"}:
        if start_deck is None:
            print("edit/adapt requires --start-deck", file=sys.stderr)
            return 2
        base_path = start_deck
    elif template_path is not None:
        base_path = template_path
    else:
        base_path = None
        warnings.append("No template was supplied; used the python-pptx default template. Final delivery cannot claim template compliance.")
    if base_path is not None and not base_path.is_file():
        raise FileNotFoundError(f"Presentation base not found: {base_path}")
    prs = Presentation(str(base_path)) if base_path else Presentation()
    original_masters = len(prs.slide_masters)
    all_original_layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    original_layouts = [layout.name for layout in all_original_layouts]
    if mode == "create":
        for index in range(len(prs.slides) - 1, -1, -1):
            remove_slide(prs, index)
        for spec in plan["slides"]:
            layout = layout_for(prs, spec.get("layout_name"), spec["role"], changes, spec["page_index"])
            slide = prs.slides.add_slide(layout)
            populate_slide(slide, prs, spec, args.asset_root.resolve(), plan["template"].get("font_name"), changes)
    else:
        original_slides = list(prs.slides)
        original_by_index = {index: slide for index, slide in enumerate(original_slides, start=1)}
        edit_errors: list[str] = []
        referenced_originals: dict[int, str] = {}
        for spec in plan["slides"]:
            action = spec["action"]
            if action == "new":
                continue
            source_index = spec.get("source_slide_index")
            if not isinstance(source_index, int) or source_index not in original_by_index:
                edit_errors.append(f"{action} page {spec['page_index']} requires a valid original source_slide_index")
            elif source_index in referenced_originals:
                edit_errors.append(f"original slide {source_index} is referenced by both {referenced_originals[source_index]} and {action}")
            else:
                referenced_originals[source_index] = action
        missing_originals = sorted(set(original_by_index) - set(referenced_originals))
        if missing_originals:
            edit_errors.append(f"edit/adapt plan must explicitly keep/update/delete every original slide; missing {missing_originals}")
        active = sorted((spec for spec in plan["slides"] if spec["action"] != "delete"), key=lambda spec: spec["page_index"])
        if [spec["page_index"] for spec in active] != list(range(1, len(active) + 1)):
            edit_errors.append("final active pages must have consecutive page_index values starting at 1")
        if len(active) > int(plan["slide_limit"]):
            edit_errors.append("final edited deck exceeds slide_limit")
        if edit_errors:
            for error in edit_errors:
                print(f"EDIT PLAN ERROR: {error}", file=sys.stderr)
            return 2

        final_slide_ids: dict[int, int] = {}
        for spec in active:
            action = spec["action"]
            if action == "new":
                layout = layout_for(prs, spec.get("layout_name"), spec["role"], changes, spec["page_index"])
                slide = prs.slides.add_slide(layout)
                populate_slide(slide, prs, spec, args.asset_root.resolve(), plan["template"].get("font_name"), changes)
            else:
                source_index = int(spec["source_slide_index"])
                slide = original_by_index[source_index]
                if action == "update":
                    populate_slide(slide, prs, spec, args.asset_root.resolve(), plan["template"].get("font_name"), changes)
                else:
                    changes.append({"page_index": spec["page_index"], "source_slide_index": source_index, "source_slide_id": slide.slide_id, "action": "keep", "detail": "No slide content changed."})
            final_slide_ids[spec["page_index"]] = slide.slide_id
        for spec in sorted((item for item in plan["slides"] if item["action"] == "delete"), key=lambda item: item["source_slide_index"], reverse=True):
            source_index = int(spec["source_slide_index"])
            slide_id = original_by_index[source_index].slide_id
            current_index = next(index for index, slide in enumerate(prs.slides) if slide.slide_id == slide_id)
            remove_slide(prs, current_index)
            changes.append({"page_index": spec["page_index"], "action": "delete", "source_slide_index": source_index, "source_slide_id": slide_id})
        id_elements = {int(element.id): element for element in prs.slides._sldIdLst}
        for element in list(prs.slides._sldIdLst):
            prs.slides._sldIdLst.remove(element)
        for page_index in sorted(final_slide_ids):
            prs.slides._sldIdLst.append(id_elements[final_slide_ids[page_index]])
    if len(prs.slides) > int(plan["slide_limit"]):
        raise ValueError("Generated deck exceeds slide limit")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(args.output)
    log = {
        "schema_version": "1.0",
        "case_id": plan["case_id"],
        "mode": mode,
        "output": str(args.output.resolve()),
        "deck_sha256": sha256_file(args.output),
        "template_path": str(base_path) if base_path else None,
        "starting_deck": str(start_deck) if start_deck else None,
        "slide_width": prs.slide_width,
        "slide_height": prs.slide_height,
        "master_count_before": original_masters,
        "master_count_after": len(prs.slide_masters),
        "available_layouts": original_layouts,
        "slide_count": len(prs.slides),
        "font_name": plan["template"].get("font_name"),
        "font_substitutions": plan["template"].get("font_substitutions", []),
        "warnings": warnings,
        "changes": changes,
        "scientific_content_check": "Not certified by generation; use evidence/source checks and rendered visual review.",
    }
    log_path = args.log or args.output.with_suffix(".generation.json")
    log_path.write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"pptx": str(args.output), "slides": len(prs.slides), "warnings": warnings, "log": str(log_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"generator failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
