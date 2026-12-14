#!/usr/bin/env python3
"""Cross-artifact consistency, scientific evidence and acceptance audits."""
from __future__ import annotations

import copy
import re
from pathlib import Path

from pptx.enum.shapes import MSO_SHAPE_TYPE

from chartlib import verify_native_chart
from decklib import (
    ROLES, SOURCE_TYPES, assertion_text, bullet_text, evidence_records, iter_shapes,
    normalize_text, notes_text, placeholder_kind, plan_fingerprint, read_json,
    required_assertion_selectors, sha256_file, shape_text, slide_text, slide_title,
)

NUMBER = r"[-+]?(?:\d+(?:[.,]\d+)*)(?:[eE][-+]?\d+)?"
UNIT = r"(?:%|ppm|ppb|ms|µs|μs|ns|min|km|cm|mm|µm|μm|nm|kg|mg|µg|μg|mol|mmol|µmol|μmol|mM|µM|μM|nM|kHz|MHz|GHz|Hz|kPa|MPa|GPa|Pa|kJ|kWh|kW|MW|mV|mA|mL|µL|μL|dB|dpi|px|°C|K|V|A|W|J|L|g|m|s|h)"
NUMBER_RE = re.compile(rf"(?<![A-Za-z]){NUMBER}%?")
NUMBER_UNIT_RE = re.compile(rf"(?<![A-Za-z]){NUMBER}\s*{UNIT}(?![A-Za-z])", re.I)
REFERENCE_RE = re.compile(r"(?:Fig(?:ure)?\.?\s*\d+[A-Za-z]?|Table\s*\d+[A-Za-z]?|Eq(?:uation)?\.?\s*\(?\d+[A-Za-z]?\)?|图\s*\d+[A-Za-z]?|表\s*\d+[A-Za-z]?)", re.I)
CITATION_RE = re.compile(r"\[\d+(?:[-,]\d+)*\]")


def _shape_by_spec(slide, spec, kind):
    targets = spec.get("targets", {})
    shape_id = targets.get(f"{kind}_shape_id")
    if shape_id is not None:
        for shape in iter_shapes(slide.shapes):
            if shape.shape_id == int(shape_id):
                return shape
        return None
    expected_name = "EVIDENCE_TITLE" if kind == "title" else "EVIDENCE_BODY"
    named = [shape for shape in iter_shapes(slide.shapes) if shape.name == expected_name]
    if named:
        return named[0]
    placeholder_idx = targets.get(f"{kind}_placeholder_idx")
    candidates = []
    for shape in slide.placeholders:
        if placeholder_idx is not None and shape.placeholder_format.idx != int(placeholder_idx):
            continue
        if placeholder_kind(shape) == kind:
            candidates.append(shape)
    if candidates:
        return sorted(candidates, key=lambda shape: shape.placeholder_format.idx)[0]
    if kind == "title":
        return slide.shapes.title
    return None


def _paragraphs(shape):
    if shape is None or not getattr(shape, "has_text_frame", False):
        return []
    return [paragraph.text for paragraph in shape.text_frame.paragraphs if paragraph.text.strip()]


def _named(slide, prefix):
    return [shape for shape in iter_shapes(slide.shapes) if shape.name.startswith(prefix)]


def audit_build_binding(path, deck_path, plan_path, plan, checks, check_name="build_binding"):
    if not path:
        checks.add(check_name, "not_checked", "provide the build report to bind this deck to the executed plan")
        return
    report = read_json(path)
    problems = []
    if report.get("status") != "pass":
        problems.append("build report status is not pass")
    if report.get("case_id") != plan.get("case_id") or report.get("version") != plan.get("version"):
        problems.append("build report case/version differs from plan")
    if Path(report.get("output_deck", "")).resolve() != Path(deck_path).resolve():
        problems.append("build report output_deck is a different path")
    if report.get("output_sha256") != sha256_file(deck_path):
        problems.append("deck bytes differ from the build report output_sha256")
    if report.get("deck_plan_file_sha256") != sha256_file(plan_path):
        problems.append("deck_plan.json bytes differ from the build input")
    if report.get("deck_plan_hash") != plan_fingerprint(plan)["deck_plan_hash"]:
        problems.append("normative plan hash differs from build report")
    if problems:
        checks.add(check_name, "fail", f"{len(problems)} build/deck/plan binding problems", items=problems)
    else:
        checks.add(check_name, "pass", "current deck and plan match the executed build report and hashes")


def audit_plan_deck(prs, plan, checks):
    problems = []
    verified_charts = []
    planned = plan.get("slides", [])
    if plan.get("task_type") == "generate" and len(planned) != len(prs.slides):
        problems.append(f"plan has {len(planned)} pages but deck has {len(prs.slides)}")
    for spec in planned:
        page = spec["page_index"]
        if page > len(prs.slides):
            problems.append({"page_index": page, "field": "page", "problem": "planned page missing"})
            continue
        slide = prs.slides[page - 1]
        if slide.slide_layout.name != spec.get("layout_name"):
            problems.append({"page_index": page, "field": "layout_name", "expected": spec.get("layout_name"), "actual": slide.slide_layout.name})
        title_shape = _shape_by_spec(slide, spec, "title")
        title = title_shape.text_frame.text if title_shape is not None and getattr(title_shape, "has_text_frame", False) else slide_title(slide)
        if normalize_text(title, compact=True) != normalize_text(spec.get("claim"), compact=True):
            problems.append({"page_index": page, "field": "claim", "expected": spec.get("claim"), "actual": title})
        body_shape = _shape_by_spec(slide, spec, "body")
        actual_bullets = _paragraphs(body_shape)
        expected_bullets = [bullet_text(item) for item in spec.get("bullets", [])]
        if [normalize_text(value, compact=True) for value in actual_bullets] != [normalize_text(value, compact=True) for value in expected_bullets]:
            problems.append({"page_index": page, "field": "bullets", "expected": expected_bullets, "actual": actual_bullets})
        actual_notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        if normalize_text(actual_notes, compact=True) != normalize_text(notes_text(spec.get("notes")), compact=True):
            problems.append({"page_index": page, "field": "notes", "expected": notes_text(spec.get("notes")), "actual": actual_notes})
        visual = spec.get("visual")
        if visual:
            ref = visual["ref"]
            if visual["mode"] in {"missing", "reference_only"}:
                shapes = _named(slide, "EVIDENCE_REFERENCE_ONLY")
                expected = f"{ref}：{visual['limitation']}\n来源：{visual['source_ref']}\n{visual['caption']}"
                if len(shapes) != 1 or normalize_text(shape_text(shapes[0]), compact=True) != normalize_text(expected, compact=True):
                    problems.append({"page_index": page, "field": "reference_only", "expected": expected, "actual": [shape_text(shape) for shape in shapes]})
            else:
                shapes = _named(slide, f"EVIDENCE_VISUAL_{ref}")
                if len(shapes) != 1:
                    problems.append({"page_index": page, "field": "visual", "problem": f"expected one visual named EVIDENCE_VISUAL_{ref}", "actual": len(shapes)})
                else:
                    shape = shapes[0]
                    if visual["mode"] == "original":
                        if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                            problems.append({"page_index": page, "field": "visual.original", "problem": "planned original is not a picture"})
                        else:
                            import hashlib
                            actual = hashlib.sha256(shape.image.blob).hexdigest()
                            expected = sha256_file(visual["path"])
                            if actual != expected:
                                problems.append({"page_index": page, "field": "visual.original_sha256", "expected": expected, "actual": actual})
                    else:
                        verification = verify_native_chart(shape, visual["data_binding"])
                        verified_charts.append({"page_index": page, **verification})
                        if verification["status"] != "pass":
                            problems.append({"page_index": page, "field": "visual.redraw", "problems": verification["problems"]})
                captions = _named(slide, "EVIDENCE_CAPTION")
                if len(captions) != 1 or normalize_text(shape_text(captions[0]), compact=True) != normalize_text(visual["caption"], compact=True):
                    problems.append({"page_index": page, "field": "caption", "expected": visual["caption"], "actual": [shape_text(shape) for shape in captions]})
        elif plan.get("task_type") == "generate":
            stale = _named(slide, "EVIDENCE_VISUAL") + _named(slide, "EVIDENCE_REFERENCE_ONLY") + _named(slide, "EVIDENCE_CAPTION")
            if stale:
                problems.append({"page_index": page, "field": "visual", "problem": "plan visual=null but generated visual objects exist"})
    if problems:
        checks.add("deck_plan_consistency", "fail", f"{len(problems)} deck/plan mismatches", items=problems[:200], native_charts=verified_charts)
    else:
        checks.add("deck_plan_consistency", "pass", "deck implements planned titles, bullets, notes, layouts, captions and visual identities", native_charts=verified_charts)


def _actual_spec(slide):
    bullets = []
    caption = ""
    source_ref = ""
    visual_kind = None
    for shape in iter_shapes(slide.shapes):
        if shape == slide.shapes.title:
            continue
        if shape.name.startswith("EVIDENCE_TITLE"):
            continue
        if shape.name.startswith("EVIDENCE_CAPTION"):
            caption = shape_text(shape)
            continue
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            visual_kind = "original"
            source_ref = shape.element.nvPicPr.cNvPr.get("descr", "")
            continue
        if getattr(shape, "has_chart", False):
            visual_kind = "reference_only"
            source_ref = shape.element.nvGraphicFramePr.cNvPr.get("descr", "")
            continue
        for paragraph in _paragraphs(shape):
            bullets.append(paragraph)
    if "; " in source_ref:
        source_ref = source_ref.split("; ", 1)[1]
    notes = {"transition": "", "emphasis": "", "qa_evidence": ""}
    if slide.has_notes_slide:
        text = slide.notes_slide.notes_text_frame.text
        for field, label in (("transition", "过渡"), ("emphasis", "强调"), ("qa_evidence", "追问证据")):
            match = re.search(rf"(?:^|\n){label}：([^\n]*)", text)
            if match:
                notes[field] = match.group(1)
    visual = {"mode": visual_kind, "caption": caption, "source_ref": source_ref} if visual_kind or caption else None
    return {"claim": slide_title(slide), "bullets": bullets, "visual": visual, "notes": notes}


def _spans(record):
    spans = [{"source_ref": record.get("source_ref"), "quote": record.get("quote", "")}]
    spans.extend(record.get("supporting_spans", []))
    return spans


def _audit_supported_text(text, selector, record, source_compact):
    problems = []
    spans = _spans(record)
    compact = [normalize_text(span.get("quote"), compact=True) for span in spans]
    if selector != "visual.source_ref":
        for token in NUMBER_RE.findall(text):
            if not any(normalize_text(token, compact=True) in quote for quote in compact):
                problems.append(f"numeric token {token!r} is absent from the record's evidence span(s)")
        for token in NUMBER_UNIT_RE.findall(text):
            if not any(normalize_text(token, compact=True) in quote for quote in compact):
                problems.append(f"number-unit pair {token!r} is not adjacent in one evidence span")
    for token in REFERENCE_RE.findall(text):
        normalized = normalize_text(token, compact=True)
        if normalized not in source_compact:
            problems.append(f"figure/table/equation reference {token!r} does not exist in source corpus")
        if not any(normalized in quote for quote in compact) and normalized not in normalize_text(record.get("source_ref"), compact=True):
            problems.append(f"reference {token!r} is not tied to this evidence record")
    for token in CITATION_RE.findall(text):
        normalized = normalize_text(token, compact=True)
        if normalized not in source_compact:
            problems.append(f"citation {token!r} does not exist in source corpus")
        if not any(normalized in quote for quote in compact) and normalized not in normalize_text(record.get("source_ref"), compact=True):
            problems.append(f"citation {token!r} is not tied to this evidence record")
    return problems


def audit_evidence(path, source_path, plan, prs, checks):
    if not path:
        checks.add("evidence_map", "not_checked", "provide --evidence-map")
        return
    value = read_json(path)
    records = evidence_records(value)
    problems, warnings = [], []
    if isinstance(value, dict):
        if value.get("case_id") != plan.get("case_id"):
            problems.append("evidence map case_id differs from plan")
        if value.get("version") != plan.get("version"):
            problems.append("evidence map version differs from plan")
    if not records:
        checks.add("evidence_map", "fail", "evidence map contains no records")
        return
    source = Path(source_path).read_text(encoding="utf-8", errors="replace").replace("−", "-") if source_path else ""
    source_compact = normalize_text(source, compact=True)
    planned = {slide["page_index"]: slide for slide in plan.get("slides", [])}
    by_page = {}
    required = ("page_index", "claim", "role", "source_type", "source_ref", "quote", "confidence", "check", "supports")
    for index, record in enumerate(records, 1):
        context = f"record {index}"
        if not isinstance(record, dict):
            problems.append(f"{context}: not an object")
            continue
        for field in required:
            if field not in record:
                problems.append(f"{context}: missing {field}")
        page = record.get("page_index")
        if not isinstance(page, int) or not 1 <= page <= len(prs.slides):
            problems.append(f"{context}: invalid page_index {page}")
            continue
        by_page.setdefault(page, []).append(record)
        for field in ("claim", "role", "source_ref"):
            if not str(record.get(field, "")).strip():
                problems.append(f"{context}: empty {field}")
        if record.get("role") not in ROLES:
            problems.append(f"{context}: invalid role")
        if record.get("source_type") not in SOURCE_TYPES:
            problems.append(f"{context}: invalid source_type")
        if record.get("check") not in {"pass", "warn", "fail"}:
            problems.append(f"{context}: invalid check")
        if record.get("check") == "fail":
            problems.append(f"{context}: evidence is explicitly marked fail")
        if record.get("check") == "warn":
            warnings.append(f"{context}: evidence is marked warn")
        if record.get("confidence") not in {"high", "medium", "low"}:
            problems.append(f"{context}: invalid confidence")
        if not isinstance(record.get("supports"), list) or not record.get("supports"):
            problems.append(f"{context}: supports must be a non-empty array")
        for span in _spans(record):
            quote = str(span.get("quote", "")).strip()
            if not str(span.get("source_ref", "")).strip():
                problems.append(f"{context}: evidence span has empty source_ref")
            if record.get("check") == "pass" and not quote:
                problems.append(f"{context}: pass record has an empty quote")
            if source_path and quote and normalize_text(quote, compact=True) not in source_compact:
                problems.append(f"{context}: quote not found verbatim in source corpus")
    covered = set(by_page)
    for page in range(1, len(prs.slides) + 1):
        spec = planned.get(page) or _actual_spec(prs.slides[page - 1])
        if page in planned and spec.get("visual") is None and plan.get("task_type") != "generate":
            actual = _actual_spec(prs.slides[page - 1])
            if actual.get("visual"):
                spec = copy.deepcopy(spec)
                spec["visual"] = actual["visual"]
        page_records = by_page.get(page, [])
        if not page_records:
            problems.append(f"page {page} has no evidence records")
            continue
        if page in planned and not any(normalize_text(record.get("claim"), compact=True) == normalize_text(spec.get("claim"), compact=True) for record in page_records):
            problems.append(f"page {page} has no record matching its planned main claim")
        if page not in planned and not any(normalize_text(record.get("claim"), compact=True) == normalize_text(spec.get("claim"), compact=True) for record in page_records):
            problems.append(f"preserved page {page} has no record matching its actual title")
        for selector in required_assertion_selectors(spec):
            matching = [record for record in page_records if selector in (record.get("supports") or [])]
            if not matching:
                problems.append(f"page {page} assertion {selector!r} has no supporting record")
                continue
            text = assertion_text(spec, selector)
            for record in matching:
                if source_path:
                    problems.extend(f"page {page} {selector}: {problem}" for problem in _audit_supported_text(text, selector, record, source_compact))
    if problems:
        checks.add("evidence_map", "fail", f"{len(problems)} evidence problems", items=problems[:250], coverage=sorted(covered))
    elif not source_path:
        checks.add("evidence_map", "not_checked", "structure/coverage pass; scientific source checks require --source-text", coverage=sorted(covered))
    elif warnings:
        checks.add("evidence_map", "warn", f"source checks pass with {len(warnings)} declared warnings", items=warnings, coverage=sorted(covered))
    else:
        checks.add("evidence_map", "pass", "all final pages and supported assertions have verbatim, number-unit and reference checks", coverage=sorted(covered))


def audit_visual_review(path, plan, prs, render, checks):
    if not path:
        checks.add("visual_review", "not_checked", "provide --visual-review after actually inspecting required PNG pages")
        return
    value = read_json(path)
    problems = []
    if value.get("case_id") != plan.get("case_id") or value.get("version") != plan.get("version"):
        problems.append("visual review case/version differs from plan")
    if value.get("status") != "pass":
        problems.append("visual review status is not pass")
    deck_path = value.get("deck_path")
    if not deck_path or not Path(deck_path).is_file():
        problems.append("visual review deck_path is missing")
    elif value.get("deck_sha256") != sha256_file(deck_path):
        problems.append("visual review deck hash differs from reviewed deck")
    if value.get("deck_sha256") != render.get("deck_sha256"):
        problems.append("visual review deck hash differs from current deck")
    if not render.get("pdf"):
        problems.append("visual review requires a rendered PDF")
    elif value.get("pdf_sha256") != sha256_file(render["pdf"]):
        problems.append("visual review PDF hash differs from current render")
    reviewed = {item.get("page_index"): item for item in value.get("pages", []) if isinstance(item, dict)}
    required_pages = {len(prs.slides)}
    densities = []
    for page, slide in enumerate(prs.slides, 1):
        densities.append((len(slide_text(slide)), page))
        role = plan.get("final_page_roles", {}).get(str(page))
        if role in {"result", "synthesis", "derivation", "gap"}:
            required_pages.add(page)
        if any(shape.shape_type == MSO_SHAPE_TYPE.PICTURE or getattr(shape, "has_chart", False) for shape in iter_shapes(slide.shapes)):
            required_pages.add(page)
    if densities:
        required_pages.add(max(densities)[1])
    expected_pngs = {Path(path).resolve() for path in render.get("preview_pages", [])}
    for page in sorted(required_pages):
        item = reviewed.get(page)
        if not item:
            problems.append(f"required visual review page {page} is absent")
            continue
        png = item.get("png")
        if not png or Path(png).resolve() not in expected_pngs:
            problems.append(f"visual review page {page} is not bound to a current preview PNG")
        elif not Path(png).is_file():
            problems.append(f"visual review page {page} PNG does not exist")
        elif item.get("png_sha256") != sha256_file(png):
            problems.append(f"visual review page {page} PNG hash differs from the current preview")
        for field in ("no_overlap", "no_clipping", "fonts_readable", "visual_fidelity"):
            if item.get(field) is not True:
                problems.append(f"visual review page {page}: {field} is not true")
        if not str(item.get("observation", "")).strip():
            problems.append(f"visual review page {page}: observation is empty")
    if problems:
        checks.add("visual_review", "fail", f"{len(problems)} visual review problems", items=problems, required_pages=sorted(required_pages))
    else:
        checks.add("visual_review", "pass", f"hash-bound visual review covers {len(required_pages)} required pages", required_pages=sorted(required_pages))


def audit_gold_standard(path, plan, prs, evidence_path, checks):
    if not path:
        checks.add("gold_standard", "not_checked", "provide --gold-standard for independent page-level acceptance criteria")
        return
    gold = read_json(path)
    records = evidence_records(read_json(evidence_path)) if evidence_path else []
    problems = []
    if gold.get("case_id") != plan.get("case_id") or gold.get("version") != plan.get("version"):
        problems.append("gold standard case/version differs from plan")
    pages = gold.get("pages")
    if not isinstance(pages, list) or not pages:
        problems.append("gold standard pages must be a non-empty array")
        pages = []
    planned = {slide["page_index"]: slide for slide in plan.get("slides", [])}
    for expected in pages:
        page = expected.get("page_index")
        if not isinstance(page, int) or not 1 <= page <= len(prs.slides):
            problems.append(f"gold page {page!r} is invalid")
            continue
        actual_text = slide_text(prs.slides[page - 1])
        compact = normalize_text(actual_text, compact=True)
        for term in expected.get("required_terms", []):
            if normalize_text(term, compact=True) not in compact:
                problems.append(f"gold page {page}: required term {term!r} is absent")
        for term in expected.get("forbidden_terms", []):
            if normalize_text(term, compact=True) in compact:
                problems.append(f"gold page {page}: forbidden term {term!r} is present")
        role = plan.get("final_page_roles", {}).get(str(page))
        if expected.get("role") and role != expected.get("role"):
            problems.append(f"gold page {page}: role {role!r} != {expected.get('role')!r}")
        page_records = [record for record in records if record.get("page_index") == page]
        refs = {record.get("source_ref") for record in page_records}
        for ref in expected.get("required_evidence_refs", []):
            if ref not in refs:
                problems.append(f"gold page {page}: required evidence ref {ref!r} is absent")
        selectors = {selector for record in page_records for selector in record.get("supports", [])}
        for selector in expected.get("required_selectors", []):
            if selector not in selectors:
                problems.append(f"gold page {page}: required supported assertion {selector!r} is absent")
        if page in planned and expected.get("visual_mode"):
            actual_mode = (planned[page].get("visual") or {}).get("mode")
            if actual_mode != expected["visual_mode"]:
                problems.append(f"gold page {page}: visual mode {actual_mode!r} != {expected['visual_mode']!r}")
    required_checks = set(gold.get("required_checks", []))
    statuses = {item["name"]: item["status"] for item in checks.items}
    for name in sorted(required_checks):
        if statuses.get(name) not in {"pass", "not_applicable"}:
            problems.append(f"gold required check {name!r} has status {statuses.get(name)!r}")
    if problems:
        checks.add("gold_standard", "fail", f"{len(problems)} page-level gold-standard failures", items=problems[:200])
    else:
        checks.add("gold_standard", "pass", f"{len(pages)} pages satisfy independent gold criteria")
