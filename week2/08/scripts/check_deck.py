#!/usr/bin/env python3
"""Audit editable PPTX, evidence, QA, real rendering, and review provenance."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

from pptx import Presentation
from reproducibility import METHOD_SCOPES, semantic_projection

EVIDENCE_FIELDS = ["evidence_id", "page_index", "claim", "role", "evidence_strength", "source_type", "source_ref", "source_locator", "quote", "confidence", "check"]
QA_FIELDS = ["topic", "anticipated_question", "answer_points", "cite_page", "backup_page"]
NUMBER_RE = re.compile(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def theme_hashes(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as archive:
        return {name: hashlib.sha256(archive.read(name)).hexdigest() for name in archive.namelist() if name.startswith("ppt/theme/") and name.endswith(".xml")}


def render_set_digest(deck_hash: str, pdf_hash: str, png_records: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    digest.update(deck_hash.encode("ascii"))
    digest.update(pdf_hash.encode("ascii"))
    for record in sorted(png_records, key=lambda item: Path(item["path"]).name):
        digest.update(Path(record["path"]).name.encode("utf-8"))
        digest.update(record["sha256"].encode("ascii"))
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def records_of(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("records"), list):
        return value["records"]
    raise ValueError("Expected a list or an object containing records")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = re.sub(r"(?<=\w)-\s+(?=\w)", "", text)
    return re.sub(r"\s+", " ", text).strip()


def canonical_number(token: str) -> str:
    return token.replace(",", "").replace("+", "").lower()


def semantic_hash(plan: dict[str, Any]) -> str:
    projected = semantic_projection(plan)
    return hashlib.sha256(json.dumps(projected, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def case_value(case: dict[str, Any], names: tuple[str, ...]) -> Any:
    for name in names:
        if name in case:
            return case[name]
    for container_name in ("presentation", "constraints", "input", "task", "requirements"):
        container = case.get(container_name)
        if isinstance(container, dict):
            for name in names:
                if name in container:
                    return container[name]
    return None


def add_issue(issues: list[dict[str, Any]], severity: str, code: str, message: str, page: int | None = None) -> None:
    issues.append({"severity": severity, "code": code, "message": message, "page_index": page})


def load_source_index(path: Path) -> dict[tuple[str, int], dict[str, Any]]:
    result: dict[tuple[str, int], dict[str, Any]] = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            locator = record.get("locator", {})
            key = (str(locator.get("source_id")), int(locator.get("pdf_page", 0)))
            if key in result:
                raise ValueError(f"Duplicate source locator {key} at JSONL line {line_number}")
            result[key] = record
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--qa", required=True, type=Path)
    parser.add_argument("--source-index", required=True, type=Path)
    parser.add_argument("--deck", required=True, type=Path)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--png-dir", type=Path)
    parser.add_argument("--render-manifest", type=Path)
    parser.add_argument("--generation-log", type=Path)
    parser.add_argument("--reproducibility", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    case = load_json(args.case)
    plan = load_json(args.plan)
    evidence = records_of(load_json(args.evidence))
    qa = records_of(load_json(args.qa))
    source_index = load_source_index(args.source_index)
    deck_path = args.deck.resolve()
    output_path = args.output.resolve()
    previous = load_json(output_path) if output_path.exists() else {}
    deck_hash = sha256_file(deck_path) if deck_path.is_file() else None
    evidence_hash = sha256_file(args.evidence)
    qa_hash = sha256_file(args.qa)
    source_index_hash = sha256_file(args.source_index)
    issues: list[dict[str, Any]] = []

    deck_openable = False
    editable_pages: list[int] = []
    notes_pages: list[int] = []
    deck_full_texts: dict[int, str] = {}
    deck_notes: dict[int, str] = {}
    slide_count = 0
    slide_layouts: list[str] = []
    pptx_embedded_fonts: list[str] = []
    text_details: list[dict[str, Any]] = []
    keep_pages = {int(slide["page_index"]) for slide in plan.get("slides", []) if slide.get("action") == "keep"}
    required_notes_pages = {int(slide["page_index"]) for slide in plan.get("slides", []) if slide.get("action") in {"new", "update"}}
    try:
        with zipfile.ZipFile(deck_path) as archive:
            corrupt = archive.testzip()
            if corrupt:
                add_issue(issues, "error", "pptx_zip_corrupt", f"Corrupt ZIP member: {corrupt}")
            pptx_embedded_fonts = [name for name in archive.namelist() if name.startswith("ppt/fonts/") and not name.endswith("/")]
        prs = Presentation(str(deck_path))
        deck_openable = True
        slide_count = len(prs.slides)
        for page_index, slide in enumerate(prs.slides, start=1):
            slide_layouts.append(slide.slide_layout.name)
            texts: list[str] = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    text = shape.text_frame.text.strip()
                    if text:
                        texts.append(text)
                        if len(text) > 140 and shape.height < 500000:
                            add_issue(issues, "warning", "possible_text_overflow", f"Long text in a shallow box ({len(text)} chars); inspect rendered page.", page_index)
            if texts:
                editable_pages.append(page_index)
                deck_full_texts[page_index] = "\n".join(texts)
            else:
                add_issue(issues, "error", "no_editable_text", "Slide has no editable text object.", page_index)
            try:
                notes = slide.notes_slide.notes_text_frame.text.strip()
            except Exception:
                notes = ""
            if notes:
                notes_pages.append(page_index)
                deck_notes[page_index] = notes
                if page_index not in keep_pages:
                    for marker in ("Transition", "Emphasis", "Backup evidence"):
                        if marker not in notes:
                            add_issue(issues, "error", "notes_section_missing", f"Notes missing section {marker}.", page_index)
                    visible_normalized = normalize_text(" ".join(texts)).casefold()
                    if visible_normalized and normalize_text(notes).casefold() == visible_normalized:
                        add_issue(issues, "error", "notes_duplicate", "Notes exactly duplicate visible text.", page_index)
            elif page_index in keep_pages:
                add_issue(issues, "info", "inherited_keep_notes", "Original keep page has no speaker notes; page remains unchanged as required.", page_index)
            else:
                add_issue(issues, "error", "notes_missing", "Speaker notes are empty on a new/update page.", page_index)
            text_details.append({"page_index": page_index, "editable_characters": sum(len(text) for text in texts), "notes_characters": len(notes), "layout": slide.slide_layout.name})
    except Exception as exc:
        add_issue(issues, "error", "pptx_open_failed", f"{type(exc).__name__}: {exc}")

    configured_limit = case_value(case, ("slide_limit", "max_slides", "page_limit")) or plan.get("slide_limit")
    try:
        slide_limit = int(configured_limit)
    except (TypeError, ValueError):
        slide_limit = int(plan.get("slide_limit", slide_count or 1))
        add_issue(issues, "warning", "slide_limit_inferred", "Could not read case slide limit; used plan value.")
    within_limit = deck_openable and slide_count <= slide_limit
    if deck_openable and not within_limit:
        add_issue(issues, "error", "slide_limit_exceeded", f"Deck has {slide_count} slides; limit is {slide_limit}.")
    active_plan_pages = [int(slide["page_index"]) for slide in plan.get("slides", []) if slide.get("action") != "delete"]
    if len(active_plan_pages) != len(set(active_plan_pages)):
        add_issue(issues, "error", "duplicate_plan_page", "Active plan page_index values must be unique.")

    evidence_by_id: dict[str, dict[str, Any]] = {}
    quote_pass = 0
    manual_quote = 0
    numeric_warnings = 0
    evidence_pages: set[int] = set()
    for index, record in enumerate(evidence):
        for field in EVIDENCE_FIELDS:
            if field not in record:
                add_issue(issues, "error", "evidence_field_missing", f"Evidence record {index} missing {field}.")
        evidence_id = str(record.get("evidence_id", ""))
        page_index = record.get("page_index")
        if evidence_id in evidence_by_id:
            add_issue(issues, "error", "duplicate_evidence_id", evidence_id)
        evidence_by_id[evidence_id] = record
        if isinstance(page_index, int):
            evidence_pages.add(page_index)
        if record.get("check") == "fail":
            add_issue(issues, "error", "evidence_self_check_failed", f"{evidence_id} is marked fail.", page_index)
        elif record.get("check") == "warn":
            add_issue(issues, "warning", "evidence_self_check_warn", f"{evidence_id} is marked warn; document the limitation.", page_index)
        locator = record.get("source_locator", {})
        key = (str(locator.get("source_id")), int(locator.get("pdf_page", 0)))
        source = source_index.get(key)
        quote = str(record.get("quote", ""))
        extraction = locator.get("extraction", "text")
        if not quote.strip():
            add_issue(issues, "error", "quote_empty", f"{evidence_id} has no supporting quote.", page_index)
        elif source is None:
            add_issue(issues, "error", "source_locator_missing", f"{evidence_id} locator {key} not in source_index.", page_index)
        else:
            normalized_quote = normalize_text(quote)
            source_text = str(source.get("text", ""))
            quote_on_page = bool(normalized_quote) and normalized_quote in normalize_text(source_text)
            if quote_on_page:
                line_start = locator.get("line_start")
                line_end = locator.get("line_end")
                if extraction in {"text", "data", "pptx"}:
                    if not isinstance(line_start, int) or not isinstance(line_end, int) or line_start < 1 or line_end < line_start:
                        add_issue(issues, "error", "line_locator_missing", f"{evidence_id} requires a valid line range for text/data/PPTX evidence.", page_index)
                    else:
                        selected_lines = source_text.splitlines()[line_start - 1:line_end]
                        if normalized_quote not in normalize_text("\n".join(selected_lines)):
                            add_issue(issues, "error", "quote_line_range_mismatch", f"{evidence_id} quote is on the page but outside declared lines {line_start}-{line_end}.", page_index)
                        else:
                            quote_pass += 1
                else:
                    quote_pass += 1
            elif extraction in {"visual", "ocr"} and record.get("agent_verified") is True:
                cited_image_hash = locator.get("page_image_sha256")
                actual_image_hash = source.get("page_image_sha256")
                if cited_image_hash and actual_image_hash and cited_image_hash == actual_image_hash:
                    manual_quote += 1
                else:
                    add_issue(issues, "error", "visual_lineage_missing", f"{evidence_id} visual/OCR verification requires matching page_image_sha256 in locator and source index.", page_index)
            else:
                add_issue(issues, "error", "quote_not_found", f"{evidence_id} quote not found at cited page/lines. For image/OCR evidence, direct inspection must set agent_verified=true and bind the rendered-page hash.", page_index)
        claim_numbers = {canonical_number(token) for token in NUMBER_RE.findall(str(record.get("claim", "")))}
        quote_numbers = {canonical_number(token) for token in NUMBER_RE.findall(quote)}
        missing_numbers = sorted(claim_numbers - quote_numbers)
        if missing_numbers:
            override = record.get("numeric_check_override")
            if override and override.get("reviewed_by") == "agent-after-source-inspection" and override.get("reason"):
                add_issue(issues, "info", "numeric_override", f"{evidence_id}: numeric difference explicitly reviewed: {override['reason']}", page_index)
            else:
                numeric_warnings += 1
                add_issue(issues, "warning", "numeric_not_in_quote", f"{evidence_id} claim numbers absent from quote: {missing_numbers}; verify units/context and do not round from memory.", page_index)
        confidence = record.get("confidence")
        if not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            add_issue(issues, "error", "confidence_invalid", f"{evidence_id} confidence must be in [0,1].", page_index)
    if deck_openable:
        for page_index in range(1, slide_count + 1):
            if page_index not in evidence_pages:
                add_issue(issues, "error", "page_evidence_missing", f"No evidence map record for output page {page_index}.", page_index)
        extra_pages = sorted(page for page in evidence_pages if page < 1 or page > slide_count)
        for page_index in extra_pages:
            add_issue(issues, "error", "evidence_page_out_of_range", f"Evidence points to nonexistent output page {page_index}.", page_index)
    for slide in plan.get("slides", []):
        if slide.get("action") == "delete":
            continue
        page_index = slide.get("page_index")
        ids = set(slide.get("evidence_ids", []))
        for bullet in slide.get("bullets", []):
            if not bullet.get("evidence_ids"):
                add_issue(issues, "error", "bullet_evidence_missing", "Every visible bullet must link evidence.", page_index)
            ids.update(bullet.get("evidence_ids", []))
        linked_records = []
        for evidence_id in ids:
            record = evidence_by_id.get(evidence_id)
            if record is None:
                add_issue(issues, "error", "plan_evidence_unknown", f"{evidence_id} absent from evidence map.", page_index)
            elif record.get("page_index") != page_index:
                add_issue(issues, "error", "plan_evidence_page_mismatch", f"{evidence_id} does not match plan page.", page_index)
            else:
                linked_records.append(record)
        if linked_records and not any(normalize_text(str(record.get("claim", ""))) == normalize_text(str(slide.get("claim", ""))) for record in linked_records):
            add_issue(issues, "error", "slide_claim_evidence_mismatch", "No linked evidence record has a claim identical to the planned slide claim.", page_index)
        actual_text = normalize_text(deck_full_texts.get(page_index, ""))
        if deck_openable:
            if normalize_text(str(slide.get("claim", ""))) not in actual_text:
                add_issue(issues, "error", "deck_claim_mismatch", "Actual PPTX text does not contain the planned slide claim.", page_index)
            if page_index not in keep_pages and normalize_text(str(slide.get("on_slide_source", ""))) not in actual_text:
                add_issue(issues, "error", "deck_source_strip_mismatch", "Actual PPTX does not contain the planned on-slide source on a new/update page.", page_index)
            if page_index not in keep_pages:
                actual_notes = normalize_text(deck_notes.get(page_index, ""))
                for field in ("transition", "emphasis", "backup_evidence"):
                    planned_note = normalize_text(str(slide.get("notes", {}).get(field, "")))
                    if planned_note and planned_note not in actual_notes:
                        add_issue(issues, "error", "deck_notes_mismatch", f"Actual notes do not contain planned {field}.", page_index)
        for bullet in slide.get("bullets", []):
            bullet_text = normalize_text(str(bullet.get("text", "")))
            if deck_openable and bullet_text not in actual_text:
                add_issue(issues, "error", "deck_bullet_mismatch", "Actual PPTX text does not contain a planned bullet.", page_index)
            bullet_records = [evidence_by_id[evidence_id] for evidence_id in bullet.get("evidence_ids", []) if evidence_id in evidence_by_id]
            bullet_numbers = {canonical_number(token) for token in NUMBER_RE.findall(str(bullet.get("text", "")))}
            supporting_numbers = {canonical_number(token) for record in bullet_records for token in NUMBER_RE.findall(str(record.get("quote", "")))}
            missing_bullet_numbers = sorted(bullet_numbers - supporting_numbers)
            if missing_bullet_numbers and not any(record.get("numeric_check_override", {}).get("reviewed_by") == "agent-after-source-inspection" for record in bullet_records):
                add_issue(issues, "warning", "bullet_numeric_not_in_quote", f"Bullet numbers absent from linked quotes: {missing_bullet_numbers}; inspect source and units.", page_index)
    if not plan.get("selection_log"):
        add_issue(issues, "error", "selection_log_missing", "No auditable main/backup/omitted selection log.")

    topics: set[str] = set()
    valid_qa = 0
    known_source_refs = {str(record.get("source_ref")) for record in evidence}
    for index, item in enumerate(qa):
        missing = [field for field in QA_FIELDS if field not in item]
        if missing:
            add_issue(issues, "error", "qa_field_missing", f"QA record {index} missing {missing}.")
            continue
        topics.add(str(item.get("topic")))
        if not item.get("answer_points"):
            add_issue(issues, "error", "qa_answer_empty", f"QA record {index} has no answer points.")
        for field in ("cite_page", "backup_page"):
            value = item.get(field)
            if field == "backup_page" and value is None:
                continue
            if not isinstance(value, int) or value < 1 or (deck_openable and value > slide_count):
                add_issue(issues, "error", "qa_page_invalid", f"QA record {index} has invalid {field}: {value}.")
        refs = item.get("source_refs", [])
        if not refs:
            add_issue(issues, "error", "qa_sources_missing", f"QA record {index} has no source_refs.")
        elif not set(refs).issubset(known_source_refs):
            add_issue(issues, "warning", "qa_source_not_in_map", f"QA record {index} cites a source_ref absent from evidence_map; add the supporting record.")
        qa_evidence_ids = item.get("evidence_ids", [])
        linked_qa_records = []
        if not qa_evidence_ids:
            add_issue(issues, "error", "qa_evidence_missing", f"QA record {index} must link supporting evidence_ids.")
        for evidence_id in qa_evidence_ids:
            record = evidence_by_id.get(evidence_id)
            if record is None:
                add_issue(issues, "error", "qa_evidence_unknown", f"QA record {index} cites unknown {evidence_id}.")
            else:
                linked_qa_records.append(record)
        answer_numbers = {canonical_number(token) for text in item.get("answer_points", []) for token in NUMBER_RE.findall(str(text))}
        qa_quote_numbers = {canonical_number(token) for record in linked_qa_records for token in NUMBER_RE.findall(str(record.get("quote", "")))}
        missing_answer_numbers = sorted(answer_numbers - qa_quote_numbers)
        if missing_answer_numbers:
            add_issue(issues, "warning", "qa_numeric_not_in_quote", f"QA record {index} answer numbers absent from linked quotes: {missing_answer_numbers}.")
        valid_qa += 1
    required_topics = {"mechanism", "data", "controls", "limitations"}
    missing_topics = sorted(required_topics - topics)
    if missing_topics:
        add_issue(issues, "error", "qa_topics_missing", f"QA topics missing: {missing_topics}.")

    generation_log_path = args.generation_log or deck_path.with_suffix(".generation.json")
    generation_log = load_json(generation_log_path) if generation_log_path and generation_log_path.exists() else None
    if generation_log:
        if generation_log.get("deck_sha256") != deck_hash:
            add_issue(issues, "error", "generation_log_stale", "Generation log deck hash differs from current PPTX; regenerate or record a new checked edit lineage.")
        if generation_log.get("master_count_before") != generation_log.get("master_count_after"):
            add_issue(issues, "error", "template_master_changed", "Master count changed during generation.")
        for warning in generation_log.get("warnings", []):
            add_issue(issues, "error", "generation_warning", str(warning))
        base_path_value = generation_log.get("starting_deck") or generation_log.get("template_path")
        if base_path_value and deck_openable:
            base_path = Path(base_path_value)
            if not base_path.is_file():
                add_issue(issues, "error", "template_base_missing", f"Cannot independently compare actual base: {base_path}")
            else:
                try:
                    base_prs = Presentation(str(base_path))
                    if (base_prs.slide_width, base_prs.slide_height) != (prs.slide_width, prs.slide_height):
                        add_issue(issues, "error", "template_slide_size_changed", "Output slide size differs from actual template/starting deck.")
                    if len(base_prs.slide_masters) != len(prs.slide_masters):
                        add_issue(issues, "error", "template_master_count_mismatch", "Output master count differs from actual base.")
                    base_layouts = {layout.name for master in base_prs.slide_masters for layout in master.slide_layouts}
                    if not set(slide_layouts).issubset(base_layouts):
                        add_issue(issues, "error", "template_layout_mismatch", "Output uses a layout absent from the actual base.")
                    base_themes = theme_hashes(base_path)
                    output_themes = theme_hashes(deck_path)
                    if any(output_themes.get(name) != digest for name, digest in base_themes.items()):
                        add_issue(issues, "error", "template_theme_changed", "An original slide theme XML hash differs between actual base and output. Additional notes-theme parts are allowed.")
                except Exception as exc:
                    add_issue(issues, "error", "template_compare_failed", f"{type(exc).__name__}: {exc}")
    else:
        add_issue(issues, "warning", "generation_log_missing", "No generation log; template/lineage must be verified manually.")
    if plan.get("template", {}).get("preserved_master") is not True:
        add_issue(issues, "error", "template_preservation_not_declared", "Plan must record preserved_master=true after actual template inspection.")
    for index, layout_name in enumerate(slide_layouts, start=1):
        requested = next((slide.get("layout_name") for slide in plan.get("slides", []) if slide.get("page_index") == index), None)
        if "blank" in layout_name.casefold() and (not requested or "blank" not in str(requested).casefold()):
            add_issue(issues, "error", "blank_layout_bypass", "Blank layout used without an explicit template-based request.", index)

    rendering: dict[str, Any] = {"pdf_exists": False, "png_count": 0, "page_count_match": False, "deck_hash_match": False}
    render_manifest = load_json(args.render_manifest) if args.render_manifest and args.render_manifest.exists() else None
    if render_manifest is None:
        add_issue(issues, "error", "render_manifest_missing", "No real rendering manifest supplied.")
    else:
        rendering["manifest_status"] = render_manifest.get("status")
        rendering["deck_hash_match"] = render_manifest.get("deck_sha256") == deck_hash
        if not rendering["deck_hash_match"]:
            add_issue(issues, "error", "stale_render", "Render manifest deck hash differs from current PPTX.")
        if render_manifest.get("status") != "success":
            add_issue(issues, "error", "render_failed", f"Renderer did not succeed: {render_manifest.get('errors')}")
    pdf_path = args.pdf.resolve() if args.pdf else deck_path.with_suffix(".pdf")
    rendering["pdf_exists"] = pdf_path.is_file()
    pdf_pages = 0
    if pdf_path.is_file():
        try:
            import fitz  # type: ignore
            document = fitz.open(pdf_path)
            pdf_pages = len(document)
            document.close()
        except Exception as exc:
            add_issue(issues, "error", "pdf_open_failed", str(exc))
    else:
        add_issue(issues, "error", "pdf_missing", str(pdf_path))
    png_dir = args.png_dir.resolve() if args.png_dir else deck_path.parent / f"{deck_path.stem}_pages"
    pngs = sorted(png_dir.glob("page-*.png")) if png_dir.is_dir() else []
    rendering.update({"pdf": str(pdf_path), "pdf_pages": pdf_pages, "png_dir": str(png_dir), "png_count": len(pngs), "page_count_match": pdf_pages == slide_count == len(pngs) and slide_count > 0})
    actual_render_set_hash = None
    if render_manifest and pdf_path.is_file() and deck_hash:
        actual_png_records = [{"path": str(path), "sha256": sha256_file(path)} for path in pngs]
        expected_png_records = render_manifest.get("png_records", [])
        expected_pngs = {Path(record.get("path", "")).name: record.get("sha256") for record in expected_png_records}
        actual_pngs = {Path(record["path"]).name: record["sha256"] for record in actual_png_records}
        rendering["png_hash_match"] = expected_pngs == actual_pngs and bool(actual_pngs)
        rendering["pdf_hash_match"] = render_manifest.get("pdf_sha256") == sha256_file(pdf_path)
        if not rendering["png_hash_match"] or not rendering["pdf_hash_match"]:
            add_issue(issues, "error", "render_file_hash_mismatch", "Current PDF/PNG hashes differ from render manifest.")
        else:
            actual_render_set_hash = render_set_digest(deck_hash, sha256_file(pdf_path), actual_png_records)
            if actual_render_set_hash != render_manifest.get("render_set_sha256"):
                add_issue(issues, "error", "render_set_hash_mismatch", "Combined render-set hash differs from manifest.")
    else:
        rendering["png_hash_match"] = False
        rendering["pdf_hash_match"] = False
    rendering["render_set_sha256"] = actual_render_set_hash
    if deck_openable and not rendering["page_count_match"]:
        add_issue(issues, "error", "render_page_count_mismatch", f"PPTX/PDF/PNG counts: {slide_count}/{pdf_pages}/{len(pngs)}.")
    fonts = render_manifest.get("fonts", {}) if render_manifest else {}
    fonts = {"pptx_embedded_font_parts": pptx_embedded_fonts, "pdf": fonts, "pptx_embedding_not_assumed": not pptx_embedded_fonts}
    pdf_embedding = fonts["pdf"].get("all_known_fonts_embedded") if isinstance(fonts["pdf"], dict) else None
    if pdf_embedding is False:
        add_issue(issues, "error", "pdf_font_not_embedded", "At least one PDF font has no embedded font stream; select an embeddable installed font and re-export.")
    elif pdf_embedding is None:
        add_issue(issues, "warning", "pdf_font_embedding_unknown", "PDF font embedding could not be determined.")

    reproducibility_path = args.reproducibility or args.plan.parent / "reproducibility.json"
    reproducibility = load_json(reproducibility_path) if reproducibility_path.exists() else {"match": False, "status": "missing"}
    current_semantic_hash = semantic_hash(plan)
    reported_semantic_hashes = {reproducibility.get("first", {}).get("semantic_sha256"), reproducibility.get("second", {}).get("semantic_sha256")}
    if not reproducibility.get("match"):
        add_issue(issues, "error", "reproducibility_not_matched", "Two actual planning passes do not match or reproducibility report is missing.")
    if current_semantic_hash not in reported_semantic_hashes:
        add_issue(issues, "error", "reproducibility_plan_mismatch", "Current final deck_plan semantic hash is absent from both reported planning passes.")
    if reproducibility.get("case_id") not in {None, plan.get("case_id")}:
        add_issue(issues, "error", "reproducibility_case_mismatch", "Reproducibility report belongs to a different case.")
    if reproducibility.get("method") not in METHOD_SCOPES:
        add_issue(issues, "error", "reproducibility_method_invalid", "Unknown or missing reproducibility method.")
    if reproducibility.get("method") == "deterministic-materialization":
        add_issue(issues, "warning", "reproducibility_scope_limited", "Only deterministic materialization was tested, not planning stability.")

    same_deck_review = previous.get("deck_sha256") == deck_hash and deck_hash is not None
    same_render_review = same_deck_review and actual_render_set_hash is not None and previous.get("rendering", {}).get("render_set_sha256") == actual_render_set_hash
    previous_visual = previous.get("agent_visual_review", {}) if same_render_review else {}
    if previous_visual.get("status") in {"pass", "fail"} and set(previous_visual.get("pages_inspected", [])) == set(range(1, slide_count + 1)):
        visual_review = previous_visual
    else:
        visual_review = {"status": "pending", "pages_inspected": [], "issues": [], "fixes": []}
        if same_deck_review and previous_visual:
            add_issue(issues, "warning", "visual_review_reset", "Previous visual review did not cover every current page.")
    visual_review["provenance"] = "Preserved only when the combined deck/PDF/every-PNG render-set SHA-256 is unchanged and every page was inspected."
    if visual_review["status"] == "pending":
        add_issue(issues, "warning", "visual_review_pending", "Agent must inspect every rendered page before success.")
    elif visual_review["status"] == "fail":
        add_issue(issues, "error", "visual_review_failed", "Agent visual review reported unresolved problems.")

    previous_source_review = previous.get("agent_source_review", {}) if same_deck_review and previous.get("evidence_sha256") == evidence_hash and previous.get("source_index_sha256") == source_index_hash and previous.get("qa_sha256") == qa_hash else {}
    checked_ids = set(previous_source_review.get("evidence_ids_checked", []))
    checked_qa = set(previous_source_review.get("qa_records_checked", []))
    if previous_source_review.get("status") in {"pass", "fail"} and checked_ids == set(evidence_by_id) and checked_qa == set(range(len(qa))):
        source_review = previous_source_review
        scientific_status = "reviewed" if source_review["status"] == "pass" else "failed"
    else:
        source_review = {"status": "pending", "evidence_ids_checked": [], "qa_records_checked": [], "issues": []}
        scientific_status = "pending"
    source_review["provenance"] = "Preserved only for identical deck, evidence, source-index and QA hashes with every evidence ID and QA record checked."
    if scientific_status == "pending":
        add_issue(issues, "warning", "source_review_pending", "Agent must compare every claim/number/unit/figure reference with the actual source before success.")
    elif scientific_status == "failed":
        add_issue(issues, "error", "source_review_failed", "Agent source review reported unresolved scientific-content errors.")

    error_count = sum(issue["severity"] == "error" for issue in issues)
    warning_count = sum(issue["severity"] == "warning" for issue in issues)
    technical_status = "fail" if error_count else ("warn" if warning_count else "pass")
    report = {
        "schema_version": "1.0",
        "case_id": plan.get("case_id"),
        "deck_sha256": deck_hash,
        "evidence_sha256": evidence_hash,
        "plan_sha256": sha256_file(args.plan),
        "plan_semantic_sha256": current_semantic_hash,
        "qa_sha256": qa_hash,
        "source_index_sha256": source_index_hash,
        "technical_status": technical_status,
        "scientific_content_status": scientific_status,
        "deck_openable": deck_openable,
        "editable_text": {"pass": deck_openable and len(editable_pages) == slide_count, "pages": editable_pages, "details": text_details, "note": "Editable PPT text objects, not whole-slide images."},
        "slide_count": {"actual": slide_count, "limit": slide_limit, "active_plan_pages": active_plan_pages},
        "within_slide_limit": within_limit,
        "notes": {"pass": deck_openable and required_notes_pages.issubset(set(notes_pages)), "pages": notes_pages, "required_new_or_update_pages": sorted(required_notes_pages), "inherited_keep_pages": sorted(keep_pages), "duplication_check": "Exact/heuristic checks on new/update pages; keep pages remain unchanged and still require evidence plus visual/source review."},
        "template": {"generation_log": str(generation_log_path) if generation_log_path else None, "layouts": slide_layouts, "preserved_master": plan.get("template", {}).get("preserved_master")},
        "fonts": fonts,
        "overflow": {"method": "Conservative text-box heuristics plus required PNG review; automated check alone cannot certify layout.", "agent_visual_review_required": True},
        "rendering": rendering,
        "evidence": {"records": len(evidence), "pages_covered": sorted(evidence_pages), "quote_exact_pass": quote_pass, "quote_agent_verified_visual": manual_quote, "numeric_warnings": numeric_warnings},
        "qa": {"records": len(qa), "valid_records": valid_qa, "topics": sorted(topics), "required_topics_missing": missing_topics},
        "reproducibility": reproducibility,
        "agent_visual_review": visual_review,
        "agent_source_review": source_review,
        "issues": issues,
        "summary": {"errors": error_count, "warnings": warning_count, "technical_pass_is_not_scientific_certification": True},
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"technical_status": technical_status, "scientific_content_status": scientific_status, "errors": error_count, "warnings": warning_count, "output": str(output_path)}, ensure_ascii=False, indent=2))
    return 0 if technical_status == "pass" and scientific_status == "reviewed" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"check_deck failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
