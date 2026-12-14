#!/usr/bin/env python3
"""Shared, deterministic helpers for academic slide planning, building and checks.

Only python-pptx and its normal dependencies are required. No function in this
module interprets scientific content or rewrites source values.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

PLAN_PROJECTION_VERSION = "deck-plan-projection-v2"
TASK_TYPES = {"generate", "edit", "adapt", "rewrite"}
PAPER_TYPES = {"experimental", "review", "theory", "other"}
VISUAL_MODES = {"original", "redraw", "missing", "reference_only"}
CHECK_VALUES = {"pass", "warn", "fail"}
CONFIDENCE_VALUES = {"high", "medium", "low"}
SOURCE_TYPES = {"figure", "table", "equation", "section", "data"}
ROLES = {
    "title", "background", "question", "method", "result", "discussion", "limitation",
    "conclusion", "scope", "synthesis", "gap", "assumption", "derivation", "validation", "other",
}
PAPER_COVERAGE = {
    "experimental": ("title", "question", "method", "result", "limitation", "conclusion"),
    "review": ("title", "scope", "synthesis", "gap", "limitation", "conclusion"),
    "theory": ("title", "question", "assumption", "derivation", "limitation", "conclusion"),
    "other": ("title", "question", "result", "limitation", "conclusion"),
}
EVIDENCE_FIELDS = ("source_type", "source_ref", "quote", "confidence", "check", "supports")
CHANGE_FIELDS = ("version", "page_index", "change_type", "what_changed", "why", "rollback")


class DeckInputError(ValueError):
    """A plan or outline is incomplete or unsafe to execute."""


def read_json(path):
    path = Path(path)
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_hash(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_bytes(payload.encode("utf-8"))


def normalize_text(value, compact=False):
    """Normalize only for comparison; emitted slide text is never normalized."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"\s+", "" if compact else " ", text)
    return text.strip().casefold()


def bullet_text(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get("text", "")
    return ""


def notes_text(notes):
    if not isinstance(notes, dict):
        return ""
    return "\n".join(
        f"{label}：{notes.get(key, '')}".rstrip()
        for key, label in (("transition", "过渡"), ("emphasis", "强调"), ("qa_evidence", "追问证据"))
    )


def _file_binding(path):
    value = {"path": str(path) if path else None, "sha256": None}
    if path and Path(path).is_file():
        value["sha256"] = sha256_file(path)
    return value


def plan_projection(plan):
    """Full normative plan, including notes, visuals and redraw input identities."""
    slides = []
    for slide in plan.get("slides", []):
        visual = slide.get("visual")
        visual_projection = None
        if isinstance(visual, dict):
            visual_projection = {key: copy_value for key, copy_value in visual.items() if key != "data_binding"}
            if visual.get("path"):
                visual_projection["path_binding"] = _file_binding(visual.get("path"))
            binding = visual.get("data_binding")
            if isinstance(binding, dict):
                visual_projection["data_binding"] = dict(binding)
                visual_projection["data_binding"]["values_binding"] = _file_binding(binding.get("values_path"))
                visual_projection["data_binding"]["script_binding"] = _file_binding(binding.get("redraw_script"))
        slides.append({
            "page_index": slide.get("page_index"),
            "candidate_id": slide.get("candidate_id"),
            "role": slide.get("role"),
            "claim": slide.get("claim"),
            "bullets": [bullet_text(item) for item in slide.get("bullets", [])],
            "layout_name": slide.get("layout_name"),
            "layout_choice": slide.get("layout_choice"),
            "targets": slide.get("targets"),
            "notes": slide.get("notes"),
            "visual": visual_projection,
            "evidence": [
                {key: item.get(key) for key in (*EVIDENCE_FIELDS, "supporting_spans", "derivation")}
                for item in slide.get("evidence", [])
                if isinstance(item, dict)
            ],
        })
    base = dict(plan.get("base", {}))
    for field in ("template_path", "start_deck_path"):
        if base.get(field):
            base[f"{field}_binding"] = _file_binding(base[field])
    return {
        "projection_version": PLAN_PROJECTION_VERSION,
        "case_id": plan.get("case_id"),
        "task_type": plan.get("task_type"),
        "paper_type": plan.get("paper_type"),
        "version": plan.get("version"),
        "final_slide_count": plan.get("final_slide_count"),
        "final_page_roles": plan.get("final_page_roles"),
        "coverage": plan.get("coverage"),
        "coverage_waivers": plan.get("coverage_waivers"),
        "main_line": plan.get("main_line"),
        "base": base,
        "constraints": plan.get("constraints", {}),
        "layout_policy": plan.get("layout_policy", {}),
        "slides": slides,
        "planning_record": plan.get("planning_record"),
    }


def plan_fingerprint(plan):
    projection = plan_projection(plan)
    return {
        "algorithm": "sha256(canonical-json)",
        "projection_version": PLAN_PROJECTION_VERSION,
        "deck_plan_hash": canonical_hash(projection),
        "projection": projection,
    }


def scientific_text(value):
    text = str(value or "")
    return bool(re.search(r"\d|fig(?:ure)?\.?|table|eq(?:uation)?\.?|图\s*\d|表\s*\d|\[\d+(?:[-,]\d+)*\]", text, re.I))


def required_assertion_selectors(slide):
    required = ["claim"]
    required.extend(f"bullet:{index}" for index in range(1, len(slide.get("bullets", [])) + 1))
    if isinstance(slide.get("visual"), dict):
        required.extend(["caption", "visual.source_ref"])
        if slide["visual"].get("mode") == "redraw":
            required.append("visual.data_binding")
    notes = slide.get("notes", {})
    for field in ("emphasis", "qa_evidence"):
        if scientific_text(notes.get(field)):
            required.append(f"notes.{field}")
    return required


def assertion_text(slide, selector):
    if selector == "claim":
        return str(slide.get("claim", ""))
    if selector == "caption":
        return str((slide.get("visual") or {}).get("caption", ""))
    if selector == "visual.source_ref":
        return str((slide.get("visual") or {}).get("source_ref", ""))
    if selector == "visual.data_binding":
        binding = (slide.get("visual") or {}).get("data_binding", {})
        path = binding.get("values_path")
        return Path(path).read_text(encoding="utf-8-sig") if path and Path(path).is_file() else ""
    if selector.startswith("bullet:"):
        try:
            return bullet_text(slide.get("bullets", [])[int(selector.split(":", 1)[1]) - 1])
        except (ValueError, IndexError):
            return ""
    if selector.startswith("notes."):
        return str((slide.get("notes") or {}).get(selector.split(".", 1)[1], ""))
    return ""


def validate_evidence(item, context, errors):
    if not isinstance(item, dict):
        errors.append(f"{context}: evidence item must be an object")
        return
    for field in EVIDENCE_FIELDS:
        if field not in item:
            errors.append(f"{context}: missing evidence.{field}")
    if item.get("source_type") not in SOURCE_TYPES:
        errors.append(f"{context}: source_type must be figure/table/equation/section/data")
    if item.get("confidence") not in CONFIDENCE_VALUES:
        errors.append(f"{context}: confidence must be high/medium/low")
    if item.get("check") not in CHECK_VALUES:
        errors.append(f"{context}: check must be pass/warn/fail")
    if item.get("check") == "pass" and not str(item.get("quote", "")).strip():
        errors.append(f"{context}: a passing evidence item needs a verbatim quote")
    if item.get("check") == "fail":
        errors.append(f"{context}: failed evidence cannot enter the executable plan")
    supports = item.get("supports")
    if not isinstance(supports, list) or not supports or any(not isinstance(value, str) or not value.strip() for value in supports):
        errors.append(f"{context}: supports must be a non-empty array of assertion selectors")
    spans = item.get("supporting_spans", [])
    if not isinstance(spans, list):
        errors.append(f"{context}: supporting_spans must be an array")
    else:
        for index, span in enumerate(spans, 1):
            if not isinstance(span, dict) or not str(span.get("source_ref", "")).strip() or not str(span.get("quote", "")).strip():
                errors.append(f"{context}.supporting_spans[{index}]: source_ref and quote are required")
    for field in ("source_type", "source_ref"):
        if not str(item.get(field, "")).strip():
            errors.append(f"{context}: evidence.{field} cannot be empty")


def _validate_coverage(plan, errors, warnings):
    paper_type = plan.get("paper_type")
    if paper_type not in PAPER_TYPES:
        errors.append(f"plan.paper_type must be one of {sorted(PAPER_TYPES)}")
        return
    main_line = plan.get("main_line")
    if not isinstance(main_line, dict):
        errors.append("plan.main_line must be an object")
    else:
        if not main_line.get("conclusion"):
            errors.append("plan.main_line.conclusion is required")
        if "limitations" not in main_line:
            errors.append("plan.main_line.limitations is required (use [] only when the source reports none)")
        if paper_type == "review" and not main_line.get("scope"):
            errors.append("review main_line.scope is required")
        elif paper_type == "theory" and not main_line.get("assumptions"):
            errors.append("theory main_line.assumptions is required")
        elif paper_type in {"experimental", "other"} and not main_line.get("research_question"):
            errors.append("main_line.research_question is required")
    final_roles = plan.get("final_page_roles")
    if not isinstance(final_roles, dict) or not final_roles:
        errors.append("plan.final_page_roles must map every final page to its narrative role")
        return
    normalized_roles = {}
    for key, role in final_roles.items():
        try:
            page = int(key)
        except (TypeError, ValueError):
            errors.append(f"final_page_roles has invalid page key {key!r}")
            continue
        if page < 1 or role not in ROLES:
            errors.append(f"final_page_roles[{key!r}] has invalid page/role {role!r}")
            continue
        normalized_roles[page] = role
    expected_count = plan.get("final_slide_count", len(plan.get("slides", [])))
    if not isinstance(expected_count, int) or expected_count < 1:
        errors.append("plan.final_slide_count must be a positive integer")
    elif set(normalized_roles) != set(range(1, expected_count + 1)):
        errors.append(f"final_page_roles must cover pages 1..{expected_count}; got {sorted(normalized_roles)}")
    coverage = plan.get("coverage")
    if not isinstance(coverage, dict):
        errors.append("plan.coverage must map required facets to final page arrays")
        return
    waivers = plan.get("coverage_waivers", {})
    if not isinstance(waivers, dict):
        errors.append("plan.coverage_waivers must be an object")
        waivers = {}
    for facet in PAPER_COVERAGE[paper_type]:
        pages = coverage.get(facet)
        if pages is None and facet in waivers:
            reason = waivers[facet]
            if isinstance(reason, dict):
                reason = reason.get("reason")
            if not str(reason or "").strip():
                errors.append(f"coverage waiver for {facet} needs a reason")
            else:
                warnings.append(f"explicit coverage waiver for {facet}: {reason}")
            continue
        if not isinstance(pages, list) or not pages:
            errors.append(f"coverage.{facet} must list at least one final page or carry an explicit waiver")
            continue
        for page in pages:
            if not isinstance(page, int) or page not in normalized_roles:
                errors.append(f"coverage.{facet} references non-final page {page!r}")


def validate_plan(plan, require_files=True):
    errors, warnings = [], []
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"], warnings
    for field in ("case_id", "task_type", "paper_type", "version", "base", "constraints", "slides", "main_line", "final_page_roles", "coverage"):
        if field not in plan:
            errors.append(f"plan: missing {field}")
    if errors:
        return errors, warnings
    if not str(plan.get("case_id", "")).strip():
        errors.append("plan.case_id cannot be empty")
    if plan.get("task_type") not in TASK_TYPES:
        errors.append(f"plan.task_type must be one of {sorted(TASK_TYPES)}")
    _validate_coverage(plan, errors, warnings)
    if not isinstance(plan.get("version"), int) or plan["version"] < 1:
        errors.append("plan.version must be a positive integer")
    base = plan.get("base")
    if not isinstance(base, dict):
        errors.append("plan.base must be an object")
        base = {}
    task_type = plan.get("task_type")
    base_field = "template_path" if task_type == "generate" else "start_deck_path"
    base_path = base.get(base_field)
    if not base_path:
        errors.append(f"plan.base.{base_field} is required for {task_type}")
    elif require_files and not Path(base_path).is_file():
        errors.append(f"plan.base.{base_field} does not exist: {base_path}")
    if task_type == "generate" and base.get("start_deck_path"):
        warnings.append("generate uses template_path; start_deck_path is not the generation base")

    constraints = plan.get("constraints")
    if not isinstance(constraints, dict):
        errors.append("plan.constraints must be an object")
        constraints = {}
    max_slides = constraints.get("max_slides")
    if max_slides is not None and (not isinstance(max_slides, int) or max_slides < 1):
        errors.append("constraints.max_slides must be null or a positive integer")

    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        errors.append("plan.slides must be a non-empty array")
        return errors, warnings
    seen = set()
    for position, slide in enumerate(slides, 1):
        context = f"slides[{position}]"
        if not isinstance(slide, dict):
            errors.append(f"{context}: must be an object")
            continue
        page_index = slide.get("page_index")
        if not isinstance(page_index, int) or page_index < 1:
            errors.append(f"{context}: page_index must be a positive integer")
        elif page_index in seen:
            errors.append(f"{context}: duplicate page_index {page_index}")
        else:
            seen.add(page_index)
        if task_type == "generate" and page_index != position:
            errors.append(f"{context}: generate page_index must equal narrative position {position}")
        if slide.get("role") not in ROLES:
            errors.append(f"{context}: role must be one of {sorted(ROLES)}")
        if not str(slide.get("layout_name", "")).strip():
            errors.append(f"{context}: layout_name is required")
        if "visual" not in slide:
            errors.append(f"{context}: visual is required (use null when there is no visual operation)")
        if not str(slide.get("claim", "")).strip():
            errors.append(f"{context}: claim is required")
        bullets = slide.get("bullets")
        if not isinstance(bullets, list):
            errors.append(f"{context}: bullets must be an array (use [] when appropriate)")
        else:
            if len(bullets) > 5:
                errors.append(f"{context}: {len(bullets)} bullets exceed the five-point limit")
            for bullet_index, item in enumerate(bullets, 1):
                text = bullet_text(item)
                if not isinstance(text, str) or not text.strip():
                    errors.append(f"{context}.bullets[{bullet_index}]: text must be a non-empty string")
                elif len(text) > 280:
                    warnings.append(f"{context}.bullets[{bullet_index}]: long bullet ({len(text)} chars)")
        notes = slide.get("notes")
        if not isinstance(notes, dict):
            errors.append(f"{context}: notes object is required")
        else:
            for field in ("transition", "emphasis", "qa_evidence"):
                if not str(notes.get(field, "")).strip():
                    errors.append(f"{context}: notes.{field} is required")
            visible_texts = {normalize_text(slide.get("claim"), compact=True)}
            visible_texts.update(normalize_text(bullet_text(item), compact=True) for item in (bullets if isinstance(bullets, list) else []))
            visible_texts.discard("")
            for field in ("transition", "emphasis", "qa_evidence"):
                if normalize_text(notes.get(field), compact=True) in visible_texts:
                    errors.append(f"{context}: notes.{field} repeats visible page text")
        evidence = slide.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{context}: at least one evidence item is required")
        else:
            for evidence_index, item in enumerate(evidence, 1):
                validate_evidence(item, f"{context}.evidence[{evidence_index}]", errors)
            supported = {selector for item in evidence if isinstance(item, dict) for selector in item.get("supports", []) if isinstance(selector, str)}
            for selector in required_assertion_selectors(slide):
                if selector not in supported:
                    errors.append(f"{context}: assertion {selector!r} has no supporting evidence")
                elif not assertion_text(slide, selector):
                    errors.append(f"{context}: supported assertion {selector!r} does not resolve to page content")
            allowed_selectors = set(required_assertion_selectors(slide)) | {"notes.transition"}
            for selector in supported:
                if selector not in allowed_selectors:
                    errors.append(f"{context}: unsupported or unnecessary assertion selector {selector!r}")
        visual = slide.get("visual")
        if visual is not None:
            if not isinstance(visual, dict):
                errors.append(f"{context}: visual must be an object or null")
                continue
            mode = visual.get("mode")
            if mode not in VISUAL_MODES:
                errors.append(f"{context}: visual.mode must be one of {sorted(VISUAL_MODES)}")
                continue
            for field in ("ref", "source_ref", "caption"):
                if not str(visual.get(field, "")).strip():
                    errors.append(f"{context}: visual.{field} is required")
            if mode == "original":
                image_path = visual.get("path")
                if not image_path:
                    errors.append(f"{context}: visual.path is required for original")
                elif require_files and not Path(image_path).is_file():
                    errors.append(f"{context}: visual.path does not exist: {image_path}")
            if mode in {"missing", "reference_only"} and not str(visual.get("limitation", "")).strip():
                errors.append(f"{context}: visual.limitation is required for {mode}")
            if mode == "redraw":
                binding = visual.get("data_binding")
                if not isinstance(binding, dict):
                    errors.append(f"{context}: redraw requires visual.data_binding")
                else:
                    from chartlib import validate_binding
                    for problem in validate_binding(binding, require_files=require_files):
                        errors.append(f"{context}: {problem}")
    if task_type == "generate" and isinstance(max_slides, int) and len(slides) > max_slides:
        errors.append(f"plan has {len(slides)} slides, exceeding max_slides={max_slides}")
    return errors, warnings


def iter_shapes(shapes):
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(shape.shapes)


def shape_text(shape):
    parts = []
    if getattr(shape, "has_text_frame", False):
        value = shape.text_frame.text.strip()
        if value:
            parts.append(value)
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            for cell in row.cells:
                value = cell.text.strip()
                if value:
                    parts.append(value)
    return "\n".join(parts)


def slide_text(slide):
    return "\n".join(filter(None, (shape_text(shape) for shape in iter_shapes(slide.shapes))))


def slide_title(slide):
    if slide.shapes.title is not None:
        return slide.shapes.title.text.strip()
    for shape in iter_shapes(slide.shapes):
        text = shape_text(shape)
        if text:
            return text.splitlines()[0]
    return ""


def shape_descriptor(shape):
    item = {
        "shape_id": shape.shape_id,
        "name": shape.name,
        "shape_type": str(shape.shape_type),
        "left": int(shape.left) if shape.left is not None else None,
        "top": int(shape.top) if shape.top is not None else None,
        "width": int(shape.width) if shape.width is not None else None,
        "height": int(shape.height) if shape.height is not None else None,
        "text": shape_text(shape),
    }
    if shape.is_placeholder:
        item["placeholder"] = {
            "idx": shape.placeholder_format.idx,
            "type": str(shape.placeholder_format.type),
        }
    return item


def slide_signature(slide):
    shapes = []
    for shape in iter_shapes(slide.shapes):
        descriptor = shape_descriptor(shape)
        descriptor["xml_sha256"] = sha256_bytes(shape.element.xml.encode("utf-8"))
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            descriptor["image_sha256"] = sha256_bytes(shape.image.blob)
        if getattr(shape, "has_chart", False):
            chart_part = shape.chart.part
            descriptor["chart_partname"] = str(chart_part.partname)
            descriptor["chart_xml_sha256"] = sha256_bytes(chart_part.blob)
            for rel in chart_part.rels.values():
                if rel.reltype.endswith("/package"):
                    descriptor["chart_workbook_sha256"] = sha256_bytes(rel.target_part.blob)
        shapes.append(descriptor)
    notes = ""
    if slide.has_notes_slide:
        notes = slide.notes_slide.notes_text_frame.text
    relationships = []
    for rel in slide.part.rels.values():
        target = rel.target_ref if rel.is_external else str(getattr(rel.target_part, "partname", ""))
        relationships.append({"reltype": rel.reltype, "target": target, "external": bool(rel.is_external)})
    return {
        "slide_id": slide.slide_id,
        "slide_xml_sha256": sha256_bytes(slide.element.xml.encode("utf-8")),
        "text_sha256": canonical_hash(slide_text(slide)),
        "notes_sha256": canonical_hash(notes),
        "shapes": shapes,
        "relationships": sorted(relationships, key=lambda item: (item["reltype"], item["target"])),
    }


def presentation_snapshot(prs):
    masters, layouts, themes = [], [], []
    for master_index, master in enumerate(prs.slide_masters):
        masters.append({
            "master_index": master_index,
            "xml_sha256": sha256_bytes(master.element.xml.encode("utf-8")),
        })
        for rel in master.part.rels.values():
            if rel.reltype == "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme":
                themes.append({
                    "master_index": master_index,
                    "partname": str(rel.target_part.partname),
                    "sha256": sha256_bytes(rel.target_part.blob),
                })
        for layout_index, layout in enumerate(master.slide_layouts):
            layouts.append({
                "master_index": master_index,
                "layout_index": layout_index,
                "name": layout.name,
                "xml_sha256": sha256_bytes(layout.element.xml.encode("utf-8")),
            })
    return {
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
        "masters": masters,
        "layouts": sorted(layouts, key=lambda x: (x["master_index"], x["layout_index"])),
        "themes": sorted(themes, key=lambda x: (x["master_index"], x["partname"])),
        "slides": [slide_signature(slide) for slide in prs.slides],
    }


def semantic_presentation_projection(prs):
    """Repeat-build comparison without ZIP timestamps or autogenerated XML ids."""
    slides = []
    for slide in prs.slides:
        shapes = []
        for shape in iter_shapes(slide.shapes):
            item = {
                "name": shape.name,
                "shape_type": str(shape.shape_type),
                "left": int(shape.left) if shape.left is not None else None,
                "top": int(shape.top) if shape.top is not None else None,
                "width": int(shape.width) if shape.width is not None else None,
                "height": int(shape.height) if shape.height is not None else None,
                "text": shape_text(shape),
            }
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                item["image_sha256"] = sha256_bytes(shape.image.blob)
            if getattr(shape, "has_chart", False):
                try:
                    item["chart"] = {
                        "categories": [str(value) for value in shape.chart.plots[0].categories],
                        "series": [{"name": str(series.name), "values": list(series.values)} for series in shape.chart.series],
                    }
                except Exception as exc:
                    item["chart_error"] = str(exc)
            shapes.append(item)
        slides.append({
            "layout_name": slide.slide_layout.name,
            "title": slide_title(slide),
            "notes": slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else "",
            "shapes": shapes,
        })
    return {
        "template": template_structure_snapshot(presentation_snapshot(prs)),
        "slides": slides,
    }


def semantic_deck_fingerprint(prs):
    projection = semantic_presentation_projection(prs)
    return {"algorithm": "sha256(canonical-json)", "semantic_deck_hash": canonical_hash(projection), "projection": projection}


def template_structure_snapshot(snapshot):
    return {key: snapshot[key] for key in ("slide_width", "slide_height", "masters", "layouts", "themes")}


def inspect_presentation(path):
    prs = Presentation(str(path))
    layouts = []
    for master_index, master in enumerate(prs.slide_masters):
        for layout_index, layout in enumerate(master.slide_layouts):
            layouts.append({
                "master_index": master_index,
                "layout_index": layout_index,
                "name": layout.name,
                "placeholders": [shape_descriptor(shape) for shape in layout.placeholders],
            })
    slides = []
    for index, slide in enumerate(prs.slides, 1):
        slides.append({
            "page_index": index,
            "layout_name": slide.slide_layout.name,
            "title": slide_title(slide),
            "text": slide_text(slide),
            "notes": slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else "",
            "shapes": [shape_descriptor(shape) for shape in iter_shapes(slide.shapes)],
        })
    return {
        "input_path": str(Path(path).resolve()),
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
        "slide_count": len(prs.slides),
        "layouts": layouts,
        "slides": slides,
        "snapshot": presentation_snapshot(prs),
    }


def placeholder_kind(shape):
    if not shape.is_placeholder:
        return None
    kind = shape.placeholder_format.type
    if kind in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE):
        return "title"
    if kind == PP_PLACEHOLDER.PICTURE:
        return "picture"
    if kind in (PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SUBTITLE):
        return "body"
    return "other"


def layout_score(layout, needs_picture=False):
    kinds = [placeholder_kind(shape) for shape in layout.placeholders]
    score = 0
    if "title" in kinds:
        score += 4
    if "body" in kinds:
        score += 4
    if needs_picture and "picture" in kinds:
        score += 3
    if needs_picture and "body" not in kinds:
        score -= 2
    score -= kinds.count("other") * 0.05
    return score


def choose_layout(prs, slide_spec, policy):
    requested = slide_spec.get("layout_name")
    role = slide_spec.get("role")
    candidates = []
    for master in prs.slide_masters:
        for layout in master.slide_layouts:
            candidates.append(layout)
    if not candidates:
        raise DeckInputError("template has no slide layouts")
    by_name = {}
    for layout in candidates:
        by_name.setdefault((layout.name or "").casefold(), layout)
    reasons = []
    for label, name in (
        ("explicit", requested),
        ("role", policy.get("role_layouts", {}).get(role)),
        ("title", policy.get("title_layout") if role == "title" else None),
        ("default", policy.get("default_layout")),
    ):
        if name:
            match = by_name.get(str(name).casefold())
            if match is not None:
                return match, {"requested": requested, "selected": match.name, "rule": label, "fallback": False}
            reasons.append(f"{label} layout not found: {name}")
    needs_picture = bool(slide_spec.get("visual") and slide_spec["visual"].get("mode") in {"original", "redraw"})
    ranked = sorted(
        enumerate(candidates),
        key=lambda pair: (-layout_score(pair[1], needs_picture), pair[0], pair[1].name or ""),
    )
    selected = ranked[0][1]
    return selected, {
        "requested": requested,
        "selected": selected.name,
        "rule": "deterministic_placeholder_score",
        "fallback": True,
        "reason": "; ".join(reasons) or "no layout name supplied",
    }


def find_shape_by_id(slide, shape_id):
    if shape_id is None:
        return None
    for shape in iter_shapes(slide.shapes):
        if shape.shape_id == int(shape_id):
            return shape
    raise DeckInputError(f"shape_id {shape_id} not found on slide")


def remove_shape(shape):
    element = shape.element
    element.getparent().remove(element)


def change_log_records(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("records"), list):
        return value["records"]
    return []


def evidence_records(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("records"), list):
        return value["records"]
    return []
