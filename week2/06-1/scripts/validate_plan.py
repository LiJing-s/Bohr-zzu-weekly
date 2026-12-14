#!/usr/bin/env python3
"""Validate deck-plan structure, source anchors and edit/adapt invariants."""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

from common import contains_quote, load_json, normalize_text, numeric_tokens, sha256_file, write_json

REQUIRED_SLIDE_FIELDS = ["page_index", "page_kind", "role", "claim", "title", "layout", "bullets", "sources", "visuals", "speaker_notes", "origin"]
ALLOWED_ROLES = {"question", "background", "method", "result", "conclusion", "limitation"}
ALLOWED_SOURCE_TYPES = {"figure", "table", "equation", "section", "data"}


def bullet_text(item) -> str:
    return item.get("text", "") if isinstance(item, dict) else str(item)


def numeric_token_in(token: str, context: str) -> bool:
    pattern = re.compile(r"(?<![\d.])" + re.escape(normalize_text(token)) + r"(?!\d|\.\d)")
    return bool(pattern.search(normalize_text(context)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--outline", required=True)
    parser.add_argument("--extraction-report", action="append", default=[])
    parser.add_argument("--template-map")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    plan = load_json(args.plan)
    outline_path = Path(args.outline)
    if not outline_path.is_file():
        raise FileNotFoundError(f"Required narrative outline is missing: {outline_path}")
    outline = load_json(outline_path)
    errors: list[str] = []
    warnings: list[str] = []
    corpora: dict[str, dict[int, str]] = {}
    for report_path in args.extraction_report:
        path = Path(report_path)
        if not path.is_file():
            errors.append(f"Extraction report not found: {path}")
            continue
        report = load_json(path)
        source_id = str(Path(report.get("pdf", "")).resolve())
        source_pages = corpora.setdefault(source_id, {})
        for page in report.get("text", {}).get("pages", []):
            page_path = Path(page.get("path", ""))
            if page_path.is_file():
                source_pages[int(page["pdf_page"])] = page_path.read_text(encoding="utf-8-sig", errors="replace")
    template_map = load_json(args.template_map) if args.template_map and Path(args.template_map).is_file() else None
    quote_checks_performed = 0
    numeric_checks_performed = 0
    schema_status = "not-run"
    schema_errors = []
    try:
        import jsonschema
        for label, instance, schema_name in [("plan", plan, "deck_plan_schema.json"), ("outline", outline, "outline_template.json")]:
            schema = load_json(Path(__file__).resolve().parents[1] / "assets" / schema_name)
            validator = jsonschema.Draft202012Validator(schema)
            schema_errors.extend(f"{label} schema {'.'.join(str(item) for item in issue.absolute_path) or '$'}: {issue.message}" for issue in validator.iter_errors(instance))
        schema_status = "pass (jsonschema: plan and outline)"
    except ImportError:
        from simple_json_schema import iter_errors
        for label, instance, schema_name in [("plan", plan, "deck_plan_schema.json"), ("outline", outline, "outline_template.json")]:
            schema = load_json(Path(__file__).resolve().parents[1] / "assets" / schema_name)
            schema_errors.extend(f"{label} schema {issue}" for issue in iter_errors(instance, schema))
        schema_status = "pass (embedded validator: plan and outline)"
    if schema_errors:
        errors.extend(schema_errors)
        schema_status = "fail"

    if not isinstance(plan, dict):
        raise ValueError("deck plan must be a JSON object")
    for field in ["schema_version", "case_id", "mode", "outline_path", "template_path", "max_slides", "slide_count_rule", "coverage_notes", "slides", "deleted_original_pages", "change_log", "uncertainties"]:
        if field not in plan:
            errors.append(f"Missing top-level field: {field}")
    template_path = Path(plan.get("template_path", ""))
    if not template_path.is_file():
        errors.append(f"Template does not exist: {template_path}")
    slides = plan.get("slides", [])
    if not isinstance(slides, list) or not slides:
        errors.append("slides must be a non-empty array")
        slides = []
    maximum = plan.get("max_slides")
    if not isinstance(maximum, int) or maximum < 1:
        errors.append("max_slides must be a positive integer")
    elif len(slides) > maximum:
        errors.append(f"Slide count {len(slides)} exceeds max_slides={maximum}")
    count_rule = plan.get("slide_count_rule", {})
    if count_rule.get("value") != maximum:
        errors.append("slide_count_rule.value and max_slides must carry the same actual task constraint")
    if count_rule.get("mode") == "exact" and len(slides) != count_rule.get("value"):
        errors.append(f"Exact slide count required: planned {len(slides)} != required {count_rule.get('value')}")
    if count_rule.get("mode") not in {"exact", "maximum"}:
        errors.append("slide_count_rule.mode must be exact or maximum after reading task semantics")
    if plan.get("outline_path") and Path(plan["outline_path"]).resolve() != outline_path.resolve():
        errors.append("outline_path in plan differs from --outline being validated")
    if outline.get("case_id") != plan.get("case_id"):
        errors.append("Outline and plan case_id differ")
    indices = [slide.get("page_index") for slide in slides if isinstance(slide, dict)]
    if indices != list(range(1, len(slides) + 1)):
        errors.append("page_index values must be consecutive and ordered from 1")

    original_uses: list[int] = []
    for position, slide in enumerate(slides, 1):
        prefix = f"slide[{position}]"
        if not isinstance(slide, dict):
            errors.append(f"{prefix}: not an object")
            continue
        for field in REQUIRED_SLIDE_FIELDS:
            if field not in slide:
                errors.append(f"{prefix}: missing {field}")
        if slide.get("role") not in ALLOWED_ROLES:
            errors.append(f"{prefix}: unsupported role {slide.get('role')!r}")
        if not str(slide.get("claim", "")).strip():
            errors.append(f"{prefix}: empty claim")
        if not str(slide.get("title", "")).strip():
            errors.append(f"{prefix}: empty title")
        if len(str(slide.get("title", ""))) > 140:
            warnings.append(f"{prefix}: title exceeds 140 characters; shorten before layout")
        bullets = slide.get("bullets", [])
        if not isinstance(bullets, list) or len(bullets) > 5:
            errors.append(f"{prefix}: bullets must be an array with at most five items")
            bullets = []
        for bullet_index, bullet in enumerate(bullets, 1):
            text = bullet_text(bullet)
            if not text.strip():
                errors.append(f"{prefix}.bullets[{bullet_index}]: empty text")
            if len(text) > 240:
                warnings.append(f"{prefix}.bullets[{bullet_index}]: {len(text)} characters; likely too dense")
            if isinstance(bullet, dict) and bullet.get("level", 0) not in {0, 1, 2, 3}:
                errors.append(f"{prefix}.bullets[{bullet_index}]: invalid level")
        notes = slide.get("speaker_notes", {})
        if not isinstance(notes, dict):
            errors.append(f"{prefix}: speaker_notes must be an object")
            notes = {}
        early_origin = slide.get("origin", {})
        notes_required = early_origin.get("action") == "new" or "speaker_notes" in early_origin.get("update_fields", [])
        for field in ["transition", "emphasis", "question_answer"]:
            if notes_required and not str(notes.get(field, "")).strip():
                errors.append(f"{prefix}.speaker_notes: missing or empty {field} for new/explicit-notes-update page")
        notes_text = " ".join(str(notes.get(field, "")) for field in ["transition", "emphasis", "question_answer"])
        visible_text = " ".join([str(slide.get("title", ""))] + [bullet_text(item) for item in bullets])
        if notes_required and normalize_text(notes_text) and normalize_text(visible_text):
            similarity = difflib.SequenceMatcher(None, normalize_text(notes_text), normalize_text(visible_text)).ratio()
            if similarity > 0.82:
                warnings.append(f"{prefix}: speaker notes resemble visible text (similarity={similarity:.3f})")
        assertion_parts = [str(slide.get("title", "")), str(slide.get("claim", ""))]
        assertion_parts += [bullet_text(item) for item in bullets]
        assertion_parts += [str(visual.get("caption", "")) for visual in slide.get("visuals", []) if isinstance(visual, dict)]
        table_value = slide.get("table") or {}
        assertion_parts += [str(item) for item in table_value.get("headers", [])]
        assertion_parts += [str(item) for row in table_value.get("rows", []) for item in row]
        assertion_parts.append(notes_text)
        assertion_corpus = "\n".join(assertion_parts)

        sources = slide.get("sources", [])
        if not isinstance(sources, list) or not sources:
            errors.append(f"{prefix}: at least one source is required")
            sources = []
        source_refs = set()
        for source_index, source in enumerate(sources, 1):
            sprefix = f"{prefix}.sources[{source_index}]"
            if not isinstance(source, dict):
                errors.append(f"{sprefix}: not an object")
                continue
            for field in ["source_type", "source_ref", "source_id", "pdf_page", "quote", "attribution", "supports", "confidence", "check"]:
                if field not in source:
                    errors.append(f"{sprefix}: missing {field}")
            if source.get("source_type") not in ALLOWED_SOURCE_TYPES:
                errors.append(f"{sprefix}: invalid source_type")
            source_ref = str(source.get("source_ref", "")).strip()
            source_refs.add(source_ref)
            if not source_ref:
                errors.append(f"{sprefix}: empty source_ref")
            if source.get("attribution") not in {"current-study", "prior-work", "unknown"}:
                errors.append(f"{sprefix}: invalid attribution")
            if source.get("attribution") == "unknown":
                warnings.append(f"{sprefix}: attribution is unknown; manually distinguish this study from prior work")
            quote = str(source.get("quote", "")).strip()
            pdf_page = source.get("pdf_page")
            origin = source.get("quote_origin", "pdf-text")
            source_id = str(Path(source.get("source_id", "")).resolve())
            source_pages = corpora.get(source_id, {})
            source_corpus = "\n".join(source_pages.values())
            if not quote:
                errors.append(f"{sprefix}: empty quote; use an exact sentence/caption/cell value or an audited OCR quote")
            if source.get("check") not in {"pass", "warn", "fail"}:
                errors.append(f"{sprefix}: invalid evidence check")
            if source.get("check") != "pass":
                warnings.append(f"{sprefix}: evidence check is {source.get('check')}; resolve before success")
            if not isinstance(source.get("confidence"), (int, float)) or not 0 <= float(source.get("confidence")) <= 1:
                errors.append(f"{sprefix}: confidence must be a number between 0 and 1")
            supports = source.get("supports", [])
            if not isinstance(supports, list) or not supports:
                errors.append(f"{sprefix}: supports must list exact page or notes assertions supported by this source")
                supports = []
            for target in supports:
                if not isinstance(target, str) or not target.strip() or not contains_quote(assertion_corpus, target):
                    errors.append(f"{sprefix}: support target is not an exact assertion on this page or its notes: {target!r}")
            if quote and origin == "pdf-text":
                page_text = source_pages.get(pdf_page, "")
                if page_text:
                    if not contains_quote(page_text, quote):
                        if contains_quote(source_corpus, quote):
                            errors.append(f"{sprefix}: quote occurs in this PDF but not on declared page {pdf_page}")
                        else:
                            errors.append(f"{sprefix}: quote not found in the declared PDF; use exact text or audited OCR")
                    else:
                        quote_checks_performed += 1
                else:
                    errors.append(f"{sprefix}: declared source/page unavailable for quote verification; no cross-document fallback is allowed")
                if source.get("source_type") in {"figure", "table", "equation"}:
                    label = re.search(r"(?:Fig(?:ure)?|Table|Tab|Eq(?:uation)?)\s*\.?\s*(?:S\s*)?\d+[A-Za-z]?(?:[-–][A-Za-z0-9]+)?", source_ref, re.IGNORECASE)
                    if not label:
                        errors.append(f"{sprefix}: source_ref lacks a verifiable Figure/Table/Equation number")
                    elif not page_text or normalize_text(label.group(0)) not in normalize_text(page_text):
                        errors.append(f"{sprefix}: source reference {label.group(0)!r} not found on declared source page {pdf_page}")
            elif origin == "ocr":
                required_ocr = ["ocr_tool", "ocr_version", "image_path", "bbox", "visual_review_status"]
                missing_ocr = [field for field in required_ocr if not source.get(field)]
                if missing_ocr:
                    errors.append(f"{sprefix}: OCR quote lacks audit fields {missing_ocr}")
                if source.get("visual_review_status") != "pass":
                    errors.append(f"{sprefix}: OCR quote requires visual_review_status=pass after inspecting the region")
                if source.get("image_path") and not Path(source["image_path"]).is_file():
                    errors.append(f"{sprefix}: OCR image_path does not exist")
                bbox = source.get("bbox")
                bbox_valid = isinstance(bbox, list) and len(bbox) == 4
                if bbox is not None and not bbox_valid:
                    errors.append(f"{sprefix}: OCR bbox must be [left, top, right, bottom]")
                if not missing_ocr and bbox_valid and source.get("visual_review_status") == "pass" and Path(source.get("image_path", "")).is_file():
                    quote_checks_performed += 1
            elif origin in {"starting-deck", "data", "user-input"}:
                if not Path(source_id).is_file():
                    errors.append(f"{sprefix}: {origin} source_id does not identify an existing file")
                if source.get("manual_source_review_status") != "pass":
                    errors.append(f"{sprefix}: {origin} quote requires manual_source_review_status=pass with source_ref and exact quote")
                else:
                    quote_checks_performed += 1
            elif origin != "pdf-text":
                warnings.append(f"{sprefix}: custom quote_origin={origin!r} requires documented manual verification")
            source_context = " ".join(str(source.get(key, "")) for key in ["source_ref", "quote", "context", "caption"])
            for target in supports:
                for token in numeric_tokens(target):
                    numeric_checks_performed += 1
                    if not numeric_token_in(token, source_context):
                        warnings.append(f"{sprefix}: numeric/unit token {token!r} not found in the supplied quote/context; verify against original")
        visuals = slide.get("visuals", [])
        if not isinstance(visuals, list):
            errors.append(f"{prefix}: visuals must be an array")
            visuals = []
        for visual_index, visual in enumerate(visuals, 1):
            vprefix = f"{prefix}.visuals[{visual_index}]"
            if not isinstance(visual, dict):
                errors.append(f"{vprefix}: not an object")
                continue
            visual_path = Path(str(visual.get("path", "")))
            if not visual_path.is_file():
                errors.append(f"{vprefix}: visual file missing: {visual.get('path')}")
            else:
                actual_visual_sha = sha256_file(visual_path)
                if visual.get("source_image_sha256") != actual_visual_sha:
                    errors.append(f"{vprefix}: source_image_sha256 does not match the actual image; regenerate and re-review")
            matching_sources = [source for source in sources if isinstance(source, dict) and source.get("source_ref") == visual.get("source_ref")]
            if not matching_sources:
                errors.append(f"{vprefix}: visual source_ref does not match a page source")
            elif not any(str(Path(str(source.get("source_id", ""))).resolve()) == str(Path(str(visual.get("source_id", ""))).resolve()) and source.get("pdf_page") == visual.get("pdf_page") for source in matching_sources):
                errors.append(f"{vprefix}: visual must bind source_id + pdf_page to its exact evidence entry; same figure number alone is insufficient")
            if visual.get("kind") == "schematic" or visual.get("evidence_nature") == "schematic":
                if visual.get("kind") != "schematic" or visual.get("evidence_nature") != "schematic":
                    errors.append(f"{vprefix}: schematic kind and evidence_nature must agree")
                if not re.search(r"schematic|示意图", str(visual.get("caption", "")), re.IGNORECASE):
                    errors.append(f"{vprefix}: schematic must be explicitly labeled in its caption")
            if visual.get("evidence_nature") not in {"measured", "simulated", "theoretical", "schematic", "prior-work", "other"}:
                errors.append(f"{vprefix}: evidence_nature must distinguish measured, simulated, theoretical, schematic and prior-work material")
            crop = visual.get("crop")
            if crop:
                if float(crop.get("left", 0)) + float(crop.get("right", 0)) >= 95 or float(crop.get("top", 0)) + float(crop.get("bottom", 0)) >= 95:
                    errors.append(f"{vprefix}: crop leaves too little image area; check original figure bounds")
        if slide.get("role") == "result" and visuals and all(visual.get("evidence_nature") == "schematic" for visual in visuals if isinstance(visual, dict)):
            errors.append(f"{prefix}: result page cannot rely only on schematic images; cite actual result evidence")
        table = slide.get("table")
        if table and visuals:
            errors.append(f"{prefix}: editable table and visuals must not be silently combined in one visual region; split the page")
        if table:
            if table.get("source_ref") not in source_refs:
                errors.append(f"{prefix}.table: source_ref does not match a page source")
            headers = table.get("headers", [])
            if not headers or any(len(row) != len(headers) for row in table.get("rows", [])):
                errors.append(f"{prefix}.table: headers/rows have inconsistent column counts")
        page_evidence_context = " ".join(
            " ".join(str(source.get(key, "")) for key in ["source_ref", "quote", "context", "caption"])
            for source in sources if isinstance(source, dict)
        )
        visible_assertions = [str(slide.get("title", "")), str(slide.get("claim", ""))]
        visible_assertions += [bullet_text(item) for item in bullets]
        visible_assertions += [str(visual.get("caption", "")) for visual in visuals if isinstance(visual, dict)]
        if table:
            visible_assertions += [str(item) for item in table.get("headers", [])]
            visible_assertions += [str(item) for row in table.get("rows", []) for item in row]
        for target_text in visible_assertions:
            for token in numeric_tokens(target_text):
                numeric_checks_performed += 1
                if not numeric_token_in(token, page_evidence_context):
                    warnings.append(f"{prefix}: visible numeric/unit token {token!r} is absent from this page's evidence context: {target_text[:90]!r}")
        origin = slide.get("origin", {})
        action = origin.get("action") if isinstance(origin, dict) else None
        if plan.get("mode") == "build-from-scratch" and action != "new":
            errors.append(f"{prefix}: build-from-scratch requires origin.action=new")
        if action in {"keep", "update"}:
            original_page = origin.get("original_page")
            if not isinstance(original_page, int) or original_page < 1:
                errors.append(f"{prefix}: {action} requires a positive original_page")
            else:
                original_uses.append(original_page)
            if action == "update" and not origin.get("update_fields"):
                errors.append(f"{prefix}: update requires non-empty update_fields")
        elif action not in {"new", "keep", "update"}:
            errors.append(f"{prefix}: invalid origin.action")
    if len(original_uses) != len(set(original_uses)):
        errors.append("An original slide is referenced more than once")
    deleted = plan.get("deleted_original_pages", [])
    if set(deleted) & set(original_uses):
        errors.append("A deleted original slide is also present in the final plan")
    if plan.get("mode") == "edit-adapt":
        starting = plan.get("starting_deck_path")
        if not starting or not Path(starting).is_file():
            errors.append("edit-adapt requires an existing starting_deck_path")
        if template_map and template_map.get("slide_count") is not None:
            original_count = int(template_map["slide_count"])
            expected = set(range(1, original_count + 1))
            accounted = set(original_uses) | set(deleted)
            if accounted != expected:
                errors.append(f"edit-adapt must account for every original slide; missing={sorted(expected-accounted)}, extra={sorted(accounted-expected)}")
    valid_pages = set(indices)
    roles = {slide.get("role") for slide in slides if isinstance(slide, dict)}
    coverage_notes = plan.get("coverage_notes", {})
    for role in ["question", "method", "result", "conclusion", "limitation"]:
        if role not in roles and not str(coverage_notes.get(role, "")).strip():
            errors.append(f"Narrative coverage lacks {role}; add a page or document an explicit source-backed merged page in coverage_notes.{role}")
    outline_objects = [("research_question", outline.get("research_question", {})), ("central_contribution", outline.get("central_contribution", {}))]
    outline_objects += [(f"narrative[{index}]", item) for index, item in enumerate(outline.get("narrative", []), 1)]
    outline_objects += [(f"limitations[{index}]", item) for index, item in enumerate(outline.get("limitations", []), 1)]
    for label, item in outline_objects:
        targets = item.get("target_pages", []) if isinstance(item, dict) else []
        if not isinstance(targets, list) or not targets:
            errors.append(f"{label}: must map to at least one final page")
        elif any(target not in valid_pages for target in targets):
            errors.append(f"{label}: target_pages references a missing final page: {targets}")
    total_sources = sum(len(slide.get("sources", [])) for slide in slides if isinstance(slide, dict))
    quote_error_terms = ("quote", "declared source/page", "extraction report", "source_id")
    cross_error_terms = ("source reference", "source_ref lacks", "extraction report", "declared source/page")
    quote_verification = "fail" if total_sources == 0 or any(any(term in error.lower() for term in quote_error_terms) for error in errors) else ("pass" if quote_checks_performed == total_sources else ("warn" if quote_checks_performed else "not-run"))
    cross_reference_verification = "fail" if any(any(term in error.lower() for term in cross_error_terms) for error in errors) else ("pass" if quote_verification == "pass" else "not-run")
    numeric_verification = "warn" if any("numeric/unit" in item for item in warnings) else ("pass" if slides else "not-run")
    report = {
        "schema_version": "1.1",
        "case_id": plan.get("case_id"),
        "plan_sha256": sha256_file(args.plan),
        "outline_sha256": sha256_file(outline_path),
        "status": "fail" if errors else ("warn" if warnings else "pass"),
        "slide_count": len(slides),
        "errors": errors,
        "warnings": warnings,
        "verification_counts": {
            "sources": total_sources,
            "quotes_verified": quote_checks_performed,
            "numeric_tokens_verified": numeric_checks_performed,
            "pages_fully_scanned_including_notes": len(slides),
        },
        "checks": {
            "json_schema": schema_status,
            "structure": "fail" if errors else "pass",
            "narrative_coverage": "fail" if any("Narrative coverage" in item or "target_pages" in item for item in errors) else "pass",
            "quote_verification": quote_verification,
            "numeric_verification": numeric_verification,
            "cross_reference_verification": cross_reference_verification,
            "scientific_review": "manual-review-required",
        },
    }
    write_json(args.out, report)
    print(json.dumps({"status": report["status"], "errors": len(errors), "warnings": len(warnings), "output": str(Path(args.out).resolve())}, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
