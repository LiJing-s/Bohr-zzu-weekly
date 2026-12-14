#!/usr/bin/env python3
"""Plan, build and locally edit template-based academic presentations.

Commands:
  inspect     Inspect a real template/deck, including placeholder and shape IDs.
  plan        Deterministically map a frozen outline to a page-limited deck plan.
  fingerprint Hash the normative page-order/claim/evidence/layout projection.
  build       Fill a template or edit only explicitly targeted slides.

No scientific text, numerical value, curve or citation is generated here.
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Emu, Inches, Pt

from chartlib import add_native_chart, binding_report
from decklib import (
    DeckInputError, ROLES, bullet_text, choose_layout, find_shape_by_id,
    inspect_presentation, notes_text, placeholder_kind, plan_fingerprint,
    presentation_snapshot, read_json, remove_shape, sha256_file,
    template_structure_snapshot, validate_plan, write_json,
)


def _font_style(style, key, default):
    value = style.get(key, default)
    return value


def _apply_fallback_font(paragraph, style, size_key, default_size):
    for run in paragraph.runs:
        family = _font_style(style, "font_family", None)
        if family:
            run.font.name = str(family)
        run.font.size = Pt(float(_font_style(style, size_key, default_size)))
        color = _font_style(style, "font_color", None)
        if color:
            run.font.color.rgb = RGBColor.from_string(str(color).lstrip("#"))


def _set_bullet(paragraph):
    props = paragraph._p.get_or_add_pPr()
    for child in list(props):
        if child.tag.endswith("}buNone") or child.tag.endswith("}buChar") or child.tag.endswith("}buAutoNum"):
            props.remove(child)
    bullet = OxmlElement("a:buChar")
    bullet.set("char", "•")
    props.append(bullet)


def _set_bullet_font(paragraph, family):
    props = paragraph._p.get_or_add_pPr()
    for child in list(props):
        if child.tag.endswith("}buFont") or child.tag.endswith("}buFontTx"):
            props.remove(child)
    font = OxmlElement("a:buFont")
    font.set("typeface", str(family))
    bullet = next((child for child in props if child.tag.endswith("}buChar") or child.tag.endswith("}buAutoNum")), None)
    if bullet is not None:
        bullet.addprevious(font)
    else:
        props.append(font)


def _write_text_frame(shape, lines, style=None, bullets=False, fallback=False):
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    for index, item in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        text = bullet_text(item) if bullets else str(item)
        paragraph.text = text
        if bullets and isinstance(item, dict):
            paragraph.level = max(0, min(2, int(item.get("level", 0))))
        if fallback:
            if bullets:
                _set_bullet(paragraph)
                paragraph.space_after = Pt(float(style.get("bullet_spacing_pt", 6)))
            _apply_fallback_font(
                paragraph, style,
                "body_font_pt" if bullets else "title_font_pt",
                18 if bullets else 28,
            )
        if bullets and style.get("bullet_font_family"):
            _set_bullet_font(paragraph, style["bullet_font_family"])


def _target_shape(slide, spec, kind):
    targets = spec.get("targets", {})
    shape_id = targets.get(f"{kind}_shape_id")
    if shape_id is not None:
        return find_shape_by_id(slide, shape_id), False
    placeholder_idx = targets.get(f"{kind}_placeholder_idx")
    candidates = []
    for shape in slide.placeholders:
        if placeholder_idx is not None and shape.placeholder_format.idx != int(placeholder_idx):
            continue
        if placeholder_kind(shape) == kind:
            candidates.append(shape)
    if candidates:
        return sorted(candidates, key=lambda shape: shape.placeholder_format.idx)[0], False
    return None, True


def _new_text_box(slide, prs, kind, has_visual):
    width, height = int(prs.slide_width), int(prs.slide_height)
    if kind == "title":
        box = (int(width * 0.05), int(height * 0.045), int(width * 0.90), int(height * 0.12))
    else:
        body_width = 0.45 if has_visual else 0.90
        box = (int(width * 0.05), int(height * 0.20), int(width * body_width), int(height * 0.66))
    return slide.shapes.add_textbox(*(Emu(value) for value in box))


def _set_title(slide, prs, spec, style):
    shape, fallback = _target_shape(slide, spec, "title")
    if shape is None:
        shape = _new_text_box(slide, prs, "title", bool(spec.get("visual")))
        shape.name = "EVIDENCE_TITLE"
    _write_text_frame(shape, [spec["claim"]], style=style, bullets=False, fallback=fallback)
    return {"fallback_textbox": fallback, "shape_id": shape.shape_id}


def _set_bullets(slide, prs, spec, style):
    shape, fallback = _target_shape(slide, spec, "body")
    has_visual = bool(spec.get("visual"))
    if shape is None:
        shape = _new_text_box(slide, prs, "body", has_visual)
        shape.name = "EVIDENCE_BODY"
    if has_visual and not fallback and shape.left is not None:
        # Split only this slide's body shape; never alter its layout or master.
        picture_slot = any(placeholder_kind(item) == "picture" for item in slide.placeholders)
        visual_box = isinstance(spec.get("visual"), dict) and spec["visual"].get("box_inches")
        if not picture_slot and not visual_box and shape.width > int(prs.slide_width * 0.60):
            # python-pptx can materialize an inherited placeholder xfrm with
            # cy=0 when only width is assigned. Write the complete geometry.
            left, top, _old_width, height = shape.left, shape.top, shape.width, shape.height
            shape.left = Emu(int(left))
            shape.top = Emu(int(top))
            shape.width = Emu(int(prs.slide_width * 0.45))
            shape.height = Emu(int(height))
    _write_text_frame(shape, spec.get("bullets", []), style=style, bullets=True, fallback=fallback)
    return {"fallback_textbox": fallback, "shape_id": shape.shape_id}


def _visual_box(slide, prs, spec):
    visual = spec["visual"]
    explicit = visual.get("box_inches")
    if explicit:
        try:
            x, y = Inches(float(explicit["x"])), Inches(float(explicit["y"]))
            w, h = Inches(float(explicit["w"])), Inches(float(explicit["h"]))
            return int(x), int(y), int(w), int(h), None
        except (KeyError, TypeError, ValueError) as exc:
            raise DeckInputError("visual.box_inches needs numeric x/y/w/h") from exc
    targets = spec.get("targets", {})
    picture_id = targets.get("picture_shape_id")
    picture_slot = find_shape_by_id(slide, picture_id) if picture_id is not None else None
    if picture_slot is None:
        for shape in slide.placeholders:
            if placeholder_kind(shape) == "picture":
                picture_slot = shape
                break
    if picture_slot is not None:
        box = (int(picture_slot.left), int(picture_slot.top), int(picture_slot.width), int(picture_slot.height))
        return (*box, picture_slot)
    width, height = int(prs.slide_width), int(prs.slide_height)
    return int(width * 0.54), int(height * 0.20), int(width * 0.40), int(height * 0.52), None


def _check_box(box, prs, context):
    x, y, w, h = box[:4]
    if min(w, h) <= 0 or x < 0 or y < 0 or x + w > prs.slide_width or y + h > prs.slide_height:
        raise DeckInputError(f"{context}: visual box is outside slide bounds or empty: {box[:4]}")


def _caption_box(slide, box, prs):
    x, y, w, h = box[:4]
    caption_height = int(Inches(0.55))
    gap = int(Inches(0.06))
    top = y + h + gap
    if top + caption_height > int(prs.slide_height * 0.94):
        # Reserve caption space by reducing image height, never by clipping the image.
        available = int(prs.slide_height * 0.94) - y - gap - caption_height
        if available < int(Inches(0.25)):
            raise DeckInputError("visual slot leaves fewer than 0.25 inches for the image plus caption; choose a higher/larger slot")
        h = min(h, available)
        top = y + h + gap
    return (x, top, w, caption_height), (x, y, w, h)


def _add_caption(slide, text, box, style):
    shape = slide.shapes.add_textbox(*(Emu(int(value)) for value in box))
    shape.name = "EVIDENCE_CAPTION"
    _write_text_frame(shape, [text], style=style, bullets=False, fallback=False)
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            family = style.get("font_family")
            if family:
                run.font.name = str(family)
            run.font.size = Pt(float(style.get("caption_font_pt", 11)))
            color = style.get("caption_color") or style.get("font_color")
            if color:
                run.font.color.rgb = RGBColor.from_string(str(color).lstrip("#"))
    return shape


def _add_visual(slide, prs, spec, style, edit_mode):
    visual = spec.get("visual")
    if not visual:
        return None
    mode = visual["mode"]
    box = _visual_box(slide, prs, spec)
    _check_box(box, prs, f"page {spec.get('page_index')}")
    picture_slot = box[4]
    if edit_mode:
        target_id = spec.get("targets", {}).get("picture_shape_id")
        if target_id is not None:
            target = find_shape_by_id(slide, target_id)
            remove_shape(target)
            picture_slot = None if target is picture_slot else picture_slot
        for shape in list(slide.shapes):
            if shape.name.startswith("EVIDENCE_VISUAL") or shape.name in {"EVIDENCE_CAPTION", "EVIDENCE_REFERENCE_ONLY"}:
                remove_shape(shape)
    if picture_slot is not None:
        remove_shape(picture_slot)
    caption_box, image_box = _caption_box(slide, box, prs)
    if mode in {"missing", "reference_only"}:
        text = f"{visual['ref']}：{visual['limitation']}\n来源：{visual['source_ref']}\n{visual['caption']}"
        shape = slide.shapes.add_textbox(*(Emu(int(value)) for value in image_box))
        shape.name = "EVIDENCE_REFERENCE_ONLY"
        _write_text_frame(shape, [text], style=style, bullets=False, fallback=False)
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(float(style.get("caption_font_pt", 11)))
        return {"mode": mode, "inserted": False, "limitation": visual["limitation"], "shape_id": shape.shape_id}

    x, y, w, h = image_box
    if mode == "redraw":
        chart_binding = copy.deepcopy(visual["data_binding"])
        if style.get("font_family"):
            chart_binding["font_family"] = style["font_family"]
        frame, normalized = add_native_chart(slide, chart_binding, (x, y, w, h))
        frame.name = f"EVIDENCE_VISUAL_{visual['ref']}"
        frame._element.nvGraphicFramePr.cNvPr.set("descr", f"{visual['ref']}; {visual['source_ref']}")
        _add_caption(slide, visual["caption"], caption_box, style)
        binding = binding_report(visual["data_binding"])
        return {
            "mode": mode,
            "inserted": True,
            "native_editable_chart": True,
            "shape_id": frame.shape_id,
            "source_ref": visual["source_ref"],
            "data_binding": binding,
            "box_emu": [x, y, w, h],
            "crop": [0, 0, 0, 0],
        }

    image_path = Path(visual["path"])
    try:
        with Image.open(image_path) as image:
            pixel_width, pixel_height = image.size
    except Exception as exc:
        raise DeckInputError(f"cannot read image dimensions: {image_path}: {exc}") from exc
    if pixel_width <= 0 or pixel_height <= 0:
        raise DeckInputError(f"invalid image dimensions: {image_path}")
    x, y, w, h = image_box
    scale = min(w / pixel_width, h / pixel_height)
    draw_width, draw_height = int(pixel_width * scale), int(pixel_height * scale)
    draw_x, draw_y = int(x + (w - draw_width) / 2), int(y + (h - draw_height) / 2)
    picture = slide.shapes.add_picture(
        str(image_path), Emu(draw_x), Emu(draw_y), width=Emu(draw_width), height=Emu(draw_height)
    )
    picture.name = f"EVIDENCE_VISUAL_{visual['ref']}"
    picture._element.nvPicPr.cNvPr.set("descr", f"{visual['ref']}; {visual['source_ref']}")
    _add_caption(slide, visual["caption"], caption_box, style)
    return {
        "mode": mode,
        "inserted": True,
        "source_ref": visual["source_ref"],
        "image_path": str(image_path.resolve()),
        "image_sha256": sha256_file(image_path),
        "aspect_ratio_preserved": True,
        "crop": [0, 0, 0, 0],
        "box_emu": [draw_x, draw_y, draw_width, draw_height],
    }


def _set_notes(slide, spec):
    slide.notes_slide.notes_text_frame.text = notes_text(spec["notes"])


def _apply_slide(slide, prs, spec, style, edit_mode):
    operations = {}
    operations["title"] = _set_title(slide, prs, spec, style)
    operations["body"] = _set_bullets(slide, prs, spec, style)
    operations["visual"] = _add_visual(slide, prs, spec, style, edit_mode)
    _set_notes(slide, spec)
    return operations


def _clear_template_slides(prs):
    slide_ids = prs.slides._sldIdLst
    removed = len(slide_ids)
    for slide_id in list(slide_ids):
        prs.part.drop_rel(slide_id.rId)
        slide_ids.remove(slide_id)
    return removed


def command_inspect(args):
    profile = inspect_presentation(args.input)
    write_json(args.output, profile)
    print(f"inspected {profile['slide_count']} slides and {len(profile['layouts'])} layouts -> {args.output}")
    return 0


def _ordered_candidates(outline):
    candidates = outline.get("slide_candidates")
    if not isinstance(candidates, list) or not candidates:
        raise DeckInputError("outline.slide_candidates must be a non-empty array")
    ordered = []
    for input_order, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            raise DeckInputError(f"slide_candidates[{input_order}] must be an object")
        item = copy.deepcopy(candidate)
        item["_input_order"] = input_order
        item["_sequence"] = float(item.get("sequence", input_order + 1))
        item["_candidate_id"] = str(item.get("candidate_id") or f"candidate-{input_order + 1:02d}")
        ordered.append(item)
    return sorted(ordered, key=lambda item: (item["_sequence"], item["_candidate_id"]))


def _derived_coverage(paper_type, final_roles):
    coverage = {}
    for page, role in final_roles.items():
        facets = []
        if role in {"title", "question", "method", "limitation", "conclusion", "scope", "gap", "assumption", "derivation"}:
            facets.append(role)
        if role in {"result", "discussion", "synthesis"}:
            facets.append("synthesis" if paper_type == "review" else "result")
            if paper_type == "theory":
                facets.append("derivation")
        if role == "validation" and paper_type == "theory":
            facets.append("derivation")
        for facet in facets:
            coverage.setdefault(facet, []).append(int(page))
    return {facet: sorted(set(pages)) for facet, pages in coverage.items()}


def command_plan(args):
    outline = read_json(args.outline)
    if not isinstance(outline, dict):
        raise DeckInputError("outline must be a JSON object")
    for field in ("base", "constraints", "layout_policy"):
        if not isinstance(outline.get(field), dict):
            raise DeckInputError(f"outline.{field} must be an object")
    task_type = outline.get("task_type")
    if task_type not in {"generate", "edit", "adapt", "rewrite"}:
        raise DeckInputError("outline.task_type must be generate/edit/adapt/rewrite")
    if outline.get("paper_type") not in {"experimental", "review", "theory", "other"}:
        raise DeckInputError("outline.paper_type must be experimental/review/theory/other")
    if not isinstance(outline.get("main_line"), dict):
        raise DeckInputError("outline.main_line must be an object with source-grounded question/method/results/limitations/conclusion")
    candidates = _ordered_candidates(outline)
    max_slides = outline.get("constraints", {}).get("max_slides")
    if max_slides is not None and (not isinstance(max_slides, int) or max_slides < 1):
        raise DeckInputError("outline.constraints.max_slides must be null or a positive integer")
    omitted = [
        {"candidate_id": item["_candidate_id"], "reason": "include=false"}
        for item in candidates if item.get("include", True) is False
    ]
    eligible = [item for item in candidates if item.get("include", True) is not False]
    selected = eligible
    if task_type == "generate" and max_slides is not None and len(eligible) > max_slides:
        ranked = sorted(
            eligible,
            key=lambda item: (
                0 if item.get("essential", False) else 1,
                -float(item.get("priority", 0)),
                item["_sequence"],
                item["_candidate_id"],
            ),
        )
        keep_ids = {id(item) for item in ranked[:max_slides]}
        selected = [item for item in eligible if id(item) in keep_ids]
        omitted.extend({
            "candidate_id": item["_candidate_id"],
            "claim": item.get("claim"),
            "reason": f"page_limit={max_slides}; lower priority than retained main-line pages",
        } for item in eligible if id(item) not in keep_ids)
    if not selected:
        raise DeckInputError("page selection removed every candidate")

    plan = {
        "case_id": outline.get("case_id"),
        "task_type": task_type,
        "paper_type": outline.get("paper_type"),
        "version": int(outline.get("version", 1)),
        "main_line": copy.deepcopy(outline.get("main_line")),
        "coverage_waivers": copy.deepcopy(outline.get("coverage_waivers", {})),
        "base": copy.deepcopy(outline.get("base", {})),
        "constraints": copy.deepcopy(outline.get("constraints", {})),
        "layout_policy": copy.deepcopy(outline.get("layout_policy", {})),
        "slides": [],
        "planning_record": {
            "algorithm": "stable-sequence-then-essential-priority-v1" if task_type == "generate" else "stable-target-page-mapping-v1",
            "omitted_candidates": omitted,
            "note": "Selection is deterministic from the frozen outline; scientific interpretation remains in that outline.",
        },
    }
    base_field = "template_path" if task_type == "generate" else "start_deck_path"
    base_path = plan["base"].get(base_field)
    if not base_path or not Path(base_path).is_file():
        raise DeckInputError(f"outline.base.{base_field} must point to the actual template/starting deck")
    prs = Presentation(str(base_path))
    policy = plan["layout_policy"]
    if task_type != "generate":
        for candidate in selected:
            page_index = candidate.get("page_index")
            if not isinstance(page_index, int) or not 1 <= page_index <= len(prs.slides):
                raise DeckInputError(f"{candidate['_candidate_id']}: target page_index must exist in starting deck")
        selected = sorted(selected, key=lambda item: item["page_index"])
    for generated_index, candidate in enumerate(selected, 1):
        slide = {key: copy.deepcopy(value) for key, value in candidate.items() if not key.startswith("_")}
        slide.pop("include", None)
        slide.pop("essential", None)
        slide.pop("priority", None)
        slide.pop("sequence", None)
        if task_type == "generate":
            slide["page_index"] = generated_index
            layout, choice = choose_layout(prs, slide, policy)
            slide["layout_name"] = layout.name
            slide["layout_choice"] = choice
        else:
            existing = prs.slides[slide["page_index"] - 1]
            slide["layout_name"] = existing.slide_layout.name
            slide["layout_choice"] = {"selected": existing.slide_layout.name, "rule": "preserved_starting_slide", "fallback": False}
        plan["slides"].append(slide)
    if task_type == "generate":
        final_roles = {str(slide["page_index"]): slide["role"] for slide in plan["slides"]}
        plan["final_slide_count"] = len(plan["slides"])
    else:
        preserved = outline.get("preserved_page_roles", {})
        if not isinstance(preserved, dict):
            raise DeckInputError("outline.preserved_page_roles must be an object for edit/adapt/rewrite")
        targets = {slide["page_index"]: slide["role"] for slide in plan["slides"]}
        final_roles = {}
        for page in range(1, len(prs.slides) + 1):
            role = targets.get(page) or preserved.get(str(page)) or preserved.get(page)
            if role not in ROLES:
                raise DeckInputError(f"final page {page} needs a valid preserved/target narrative role")
            final_roles[str(page)] = role
        plan["final_slide_count"] = len(prs.slides)
    plan["final_page_roles"] = final_roles
    explicit_coverage = outline.get("coverage")
    if explicit_coverage is not None and not isinstance(explicit_coverage, dict):
        raise DeckInputError("outline.coverage must be an object when supplied")
    plan["coverage"] = copy.deepcopy(explicit_coverage) if explicit_coverage is not None else _derived_coverage(plan["paper_type"], final_roles)
    errors, warnings = validate_plan(plan, require_files=True)
    if errors:
        raise DeckInputError("planned deck is incomplete:\n- " + "\n- ".join(errors))
    fingerprint = plan_fingerprint(plan)
    plan["reproducibility"] = {
        "deck_plan_hash": fingerprint["deck_plan_hash"],
        "projection_version": fingerprint["projection_version"],
        "scope": "deterministic planning from frozen outline and actual template/starting deck",
    }
    write_json(args.output, plan)
    if args.fingerprint:
        write_json(args.fingerprint, fingerprint)
    print(f"planned {len(plan['slides'])} slides; omitted {len(omitted)}; hash={fingerprint['deck_plan_hash']}")
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


def command_fingerprint(args):
    plan = read_json(args.plan)
    errors, _ = validate_plan(plan, require_files=False)
    if errors:
        raise DeckInputError("invalid deck plan:\n- " + "\n- ".join(errors))
    fingerprint = plan_fingerprint(plan)
    write_json(args.output, fingerprint)
    print(fingerprint["deck_plan_hash"])
    return 0


def command_build(args):
    plan = read_json(args.plan)
    errors, warnings = validate_plan(plan, require_files=True)
    if errors:
        raise DeckInputError("deck plan failed validation:\n- " + "\n- ".join(errors))
    task_type = plan["task_type"]
    base_field = "template_path" if task_type == "generate" else "start_deck_path"
    base_path = Path(plan["base"][base_field])
    prs = Presentation(str(base_path))
    before = presentation_snapshot(prs)
    policy = plan.get("layout_policy", {})
    style = policy.get("fallback_style", {})
    operations, layout_choices = [], []
    removed = 0
    if task_type == "generate":
        if plan["base"].get("remove_template_slides", False):
            removed = _clear_template_slides(prs)
        for spec in plan["slides"]:
            layout, choice = choose_layout(prs, spec, policy)
            slide = prs.slides.add_slide(layout)
            operations.append({"page_index": spec["page_index"], **_apply_slide(slide, prs, spec, style, False)})
            layout_choices.append({"page_index": spec["page_index"], **choice})
    else:
        target_indices = sorted(spec["page_index"] for spec in plan["slides"])
        if max(target_indices) > len(prs.slides):
            raise DeckInputError(f"target page {max(target_indices)} exceeds starting deck length {len(prs.slides)}")
        for spec in plan["slides"]:
            slide = prs.slides[spec["page_index"] - 1]
            operations.append({"page_index": spec["page_index"], **_apply_slide(slide, prs, spec, style, True)})
            layout_choices.append({"page_index": spec["page_index"], "selected": slide.slide_layout.name, "rule": "preserved_starting_slide"})

    max_slides = plan.get("constraints", {}).get("max_slides")
    if max_slides is not None and len(prs.slides) > max_slides:
        raise DeckInputError(
            f"built deck has {len(prs.slides)} slides, above max_slides={max_slides}. "
            "For a sample-filled template, set base.remove_template_slides=true only after inspection."
        )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output))
    reopened = Presentation(str(output))
    after = presentation_snapshot(reopened)
    structure_preserved = template_structure_snapshot(before) == template_structure_snapshot(after)
    non_target_changes = []
    if task_type != "generate":
        targets = {spec["page_index"] for spec in plan["slides"]}
        for page_index, (old, new) in enumerate(zip(before["slides"], after["slides"]), 1):
            if page_index not in targets and old != new:
                non_target_changes.append(page_index)
        if len(before["slides"]) != len(after["slides"]):
            non_target_changes.append("slide_count_changed")
    fingerprint = plan_fingerprint(plan)
    failed = (not structure_preserved) or bool(non_target_changes)
    report = {
        "case_id": plan["case_id"],
        "task_type": task_type,
        "version": plan["version"],
        "status": "fail" if failed else "pass",
        "base_deck": str(base_path.resolve()),
        "base_deck_sha256": sha256_file(base_path),
        "deck_plan_path": str(Path(args.plan).resolve()),
        "deck_plan_file_sha256": sha256_file(args.plan),
        "output_deck": str(output.resolve()),
        "output_sha256": sha256_file(output),
        "slide_count": len(reopened.slides),
        "removed_template_slides": removed,
        "target_pages": [spec["page_index"] for spec in plan["slides"]],
        "layout_choices": layout_choices,
        "operations": operations,
        "warnings": warnings,
        "template_structure_preserved": structure_preserved,
        "non_target_changes": non_target_changes,
        "rollback_source": str(base_path.resolve()) if task_type != "generate" else None,
        "deck_plan_hash": fingerprint["deck_plan_hash"],
        "note": "Build success is not a rendering or scientific-quality certificate; run check_deck.py next.",
    }
    write_json(args.report, report)
    if failed:
        print(f"BUILD SAFETY FAILURE; do not deliver {output}. See {args.report}", file=sys.stderr)
        return 3
    print(f"built {len(reopened.slides)} slides -> {output}; report={args.report}")
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0


def parser():
    result = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = result.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="inspect actual template/deck")
    inspect.add_argument("--input", required=True)
    inspect.add_argument("--output", required=True)
    inspect.set_defaults(func=command_inspect)
    plan = sub.add_parser("plan", help="map frozen outline to deterministic deck plan")
    plan.add_argument("--outline", required=True)
    plan.add_argument("--output", required=True)
    plan.add_argument("--fingerprint")
    plan.set_defaults(func=command_plan)
    fingerprint = sub.add_parser("fingerprint", help="hash normative plan projection")
    fingerprint.add_argument("--plan", required=True)
    fingerprint.add_argument("--output", required=True)
    fingerprint.set_defaults(func=command_fingerprint)
    build = sub.add_parser("build", help="build or locally edit a deck")
    build.add_argument("--plan", required=True)
    build.add_argument("--output", required=True)
    build.add_argument("--report", required=True)
    build.set_defaults(func=command_build)
    return result


def main():
    args = parser().parse_args()
    try:
        return args.func(args)
    except (DeckInputError, FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
