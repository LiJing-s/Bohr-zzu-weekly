#!/usr/bin/env python3
"""Render and audit an academic deck without certifying scientific quality by fiat.

Example:
  python check_deck.py --deck /app/output/case.pptx --plan /app/output/deck_plan.json \
    --output /app/output/export_check.json --evidence-map /app/output/evidence_map.json \
    --change-log /app/output/change_log.json --source-text /app/work/source_corpus.txt \
    --baseline-deck /input/template.pptx --repeat-plan /app/work/deck_plan_repeat.json

Rendering is required by default. --render skip --allow-partial is for development only;
the resulting report remains partial and must not support a success result.json.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from decklib import (
    SOURCE_TYPES, change_log_records, evidence_records, iter_shapes, normalize_text, plan_fingerprint,
    presentation_snapshot, read_json, shape_text, slide_text, slide_title,
    template_structure_snapshot, validate_plan, write_json,
)


class Checks:
    def __init__(self):
        self.items = []

    def add(self, name, status, detail, **extra):
        item = {"name": name, "status": status, "detail": detail}
        item.update(extra)
        self.items.append(item)
        return item

    def status(self):
        statuses = [item["status"] for item in self.items]
        if "fail" in statuses:
            return "fail"
        if any(value in {"warn", "skipped", "not_checked"} for value in statuses):
            return "partial"
        return "pass"


def run_tool(command, timeout=240):
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
        return {
            "returncode": result.returncode,
            "stdout": result.stdout.decode("utf-8", errors="replace"),
            "stderr": result.stderr.decode("utf-8", errors="replace"),
        }
    except FileNotFoundError:
        return {"returncode": None, "stdout": "", "stderr": f"tool not found: {command[0]}"}
    except subprocess.TimeoutExpired:
        return {"returncode": "timeout", "stdout": "", "stderr": f"timeout after {timeout}s"}


def pdf_page_text(pdf_path):
    tool = shutil.which("pdftotext")
    if not tool:
        return None, "pdftotext not found"
    result = run_tool([tool, "-layout", str(pdf_path), "-"])
    if result["returncode"] != 0:
        return None, result["stderr"] or result["stdout"]
    return result["stdout"].split("\f"), None


def render_deck(deck, output_dir, preview_root, checks):
    report = {"status": "not_run", "pdf": None, "preview_pages": [], "commands": {}}
    if not shutil.which("soffice"):
        checks.add("pdf_render", "skipped", "soffice/LibreOffice was not found; no PDF was fabricated")
        report["status"] = "skipped"
        return report
    output_dir.mkdir(parents=True, exist_ok=True)
    preview_dir = preview_root / deck.stem
    preview_dir.mkdir(parents=True, exist_ok=True)
    for old in preview_dir.glob("page-*.png"):
        if old.is_file() and not old.is_symlink():
            old.unlink()
    with tempfile.TemporaryDirectory(prefix="deck-render-") as temporary:
        temp = Path(temporary)
        profile = temp / "libreoffice-profile"
        command = [
            shutil.which("soffice"),
            f"-env:UserInstallation={profile.as_uri()}",
            "--headless", "--convert-to", "pdf", "--outdir", str(temp), str(deck),
        ]
        result = run_tool(command)
        report["commands"]["pdf"] = {"argv": command[:-1] + [str(deck)], "returncode": result["returncode"]}
        produced = temp / f"{deck.stem}.pdf"
        if result["returncode"] != 0 or not produced.is_file():
            detail = (result["stderr"] or result["stdout"] or "PDF output missing").strip()
            checks.add("pdf_render", "fail", detail[:2000])
            report["status"] = "failed"
            report["error"] = detail
            return report
        pdf = output_dir / f"{deck.stem}.pdf"
        shutil.copy2(produced, pdf)
        report["pdf"] = str(pdf.resolve())
        report["status"] = "pdf_ok"
        if not shutil.which("pdftoppm"):
            checks.add("pdf_render", "pass", f"LibreOffice produced {pdf.name}", pdf=str(pdf.resolve()))
            checks.add("preview_render", "fail", "pdftoppm was not found; PDF is preserved but required PNG previews were not produced")
            report["status"] = "png_failed"
            return report
        prefix = preview_dir / "page"
        command = [shutil.which("pdftoppm"), "-png", "-r", "120", str(pdf), str(prefix)]
        result = run_tool(command)
        report["commands"]["png"] = {"argv": command, "returncode": result["returncode"]}
        if result["returncode"] != 0:
            detail = (result["stderr"] or result["stdout"] or "PNG rendering failed").strip()
            checks.add("preview_render", "fail", detail[:2000])
            report["status"] = "png_failed"
            return report
        report["preview_pages"] = [str(path.resolve()) for path in sorted(preview_dir.glob("page-*.png"))]
        report["status"] = "ok"
        checks.add("pdf_render", "pass", f"LibreOffice produced {pdf.name}", pdf=str(pdf.resolve()))
        checks.add("preview_render", "pass", f"pdftoppm produced {len(report['preview_pages'])} page images")
    return report


def render_external_pdf(deck, pdf, preview_root, checks):
    """Audit a caller-supplied real PDF without claiming this script rendered it."""
    report = {"status": "external_pdf", "pdf": None, "preview_pages": [], "commands": {}, "provenance": "caller_supplied_pdf"}
    if not pdf.is_file():
        checks.add("pdf_render", "fail", f"supplied PDF does not exist: {pdf}")
        report["status"] = "failed"
        return report
    report["pdf"] = str(pdf.resolve())
    checks.add("pdf_render", "pass", f"auditing explicitly supplied rendered PDF: {pdf.name}; renderer not invoked by this script")
    tool = shutil.which("pdftoppm")
    if not tool:
        checks.add("preview_render", "fail", "pdftoppm was not found; cannot produce required PNG previews")
        report["status"] = "png_failed"
        return report
    preview_dir = preview_root / deck.stem
    preview_dir.mkdir(parents=True, exist_ok=True)
    for old in preview_dir.glob("page-*.png"):
        if old.is_file() and not old.is_symlink():
            old.unlink()
    prefix = preview_dir / "page"
    command = [tool, "-png", "-r", "120", str(pdf), str(prefix)]
    result = run_tool(command)
    report["commands"]["png"] = {"argv": command, "returncode": result["returncode"]}
    if result["returncode"] != 0:
        detail = (result["stderr"] or result["stdout"] or "PNG rendering failed").strip()
        checks.add("preview_render", "fail", detail[:2000])
        report["status"] = "png_failed"
        return report
    report["preview_pages"] = [str(path.resolve()) for path in sorted(preview_dir.glob("page-*.png"))]
    checks.add("preview_render", "pass", f"pdftoppm produced {len(report['preview_pages'])} page images from supplied PDF")
    return report


def inspect_layout(prs, checks, max_slides, target_pages, task_type):
    width, height = int(prs.slide_width), int(prs.slide_height)
    count = len(prs.slides)
    if max_slides is None or count <= max_slides:
        checks.add("page_count", "pass", f"slide count={count}; limit={max_slides}")
    else:
        checks.add("page_count", "fail", f"slide count={count} exceeds limit={max_slides}")
    overflow, image_crop, small_fonts, notes_missing, density = [], [], [], [], []
    picture_count = 0
    for page_index, slide in enumerate(prs.slides, 1):
        notes = slide.notes_slide.notes_text_frame.text.strip() if slide.has_notes_slide else ""
        required_notes = task_type == "generate" or page_index in target_pages
        if not notes and required_notes:
            notes_missing.append(page_index)
        char_count = len(slide_text(slide))
        if char_count > 900:
            density.append({"page_index": page_index, "characters": char_count})
        for shape in iter_shapes(slide.shapes):
            try:
                if shape.left < -9144 or shape.top < -9144 or shape.left + shape.width > width + 9144 or shape.top + shape.height > height + 9144:
                    overflow.append({"page_index": page_index, "shape_id": shape.shape_id, "name": shape.name})
            except TypeError:
                pass
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                picture_count += 1
                crops = [float(shape.crop_left), float(shape.crop_right), float(shape.crop_top), float(shape.crop_bottom)]
                if any(abs(value) > 0.001 for value in crops):
                    image_crop.append({"page_index": page_index, "shape_id": shape.shape_id, "crop": crops})
            if getattr(shape, "has_text_frame", False):
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.size is not None and run.font.size.pt < 10:
                            small_fonts.append({"page_index": page_index, "shape_id": shape.shape_id, "points": run.font.size.pt})
    if overflow:
        checks.add("shape_bounds", "fail", f"{len(overflow)} shapes extend beyond slide bounds", items=overflow)
    else:
        checks.add("shape_bounds", "pass", "all shape bounding boxes lie within slide bounds")
    if image_crop:
        checks.add("image_crop", "warn", f"{len(image_crop)} pictures have crop values; verify these are intentional", items=image_crop)
    else:
        checks.add("image_crop", "pass", "no picture crop values detected", picture_count=picture_count)
    if notes_missing:
        checks.add("speaker_notes", "fail", f"required notes missing on pages {notes_missing}")
    else:
        checks.add("speaker_notes", "pass", "all required pages have non-empty notes")
    if small_fonts:
        checks.add("font_size", "warn", f"{len(small_fonts)} runs are below 10 pt", items=small_fonts)
    else:
        checks.add("font_size", "pass", "no explicit run below 10 pt")
    if density:
        checks.add("information_density", "warn", "pages above 900 characters need manual readability review", items=density)
    else:
        checks.add("information_density", "pass", "no page exceeds the 900-character review threshold")


def check_rendered_text(prs, render, checks):
    if not render.get("pdf"):
        checks.add("rendered_text", "not_checked", "requires a successfully rendered PDF")
        return
    pages, error = pdf_page_text(render["pdf"])
    if pages is None:
        checks.add("rendered_text", "not_checked", error)
        return
    pdf_pages = [normalize_text(page, compact=True) for page in pages]
    if len(pdf_pages) > len(prs.slides) and not pdf_pages[-1]:
        pdf_pages = pdf_pages[:-1]
    missing = []
    interleaved_matches = []
    for page_index, slide in enumerate(prs.slides, 1):
        if page_index > len(pdf_pages):
            missing.append({"page_index": page_index, "reason": "PDF page missing"})
            continue
        haystack = pdf_pages[page_index - 1]
        for shape in iter_shapes(slide.shapes):
            for paragraph in ([shape_text(shape)] if not getattr(shape, "has_text_frame", False) else [p.text for p in shape.text_frame.paragraphs]):
                needle = normalize_text(paragraph, compact=True)
                if len(needle) >= 2 and needle not in haystack:
                    # Multi-column PDF extraction can interleave unrelated text between
                    # lines of one paragraph. Require every character to remain present
                    # in order, rather than demanding a contiguous extraction string.
                    iterator = iter(haystack)
                    interleaved = all(any(char == candidate for candidate in iterator) for char in needle)
                    if interleaved:
                        interleaved_matches.append({"page_index": page_index, "shape_id": shape.shape_id})
                    else:
                        missing.append({"page_index": page_index, "shape_id": shape.shape_id, "text": paragraph[:160]})
    if len(pdf_pages) != len(prs.slides):
        checks.add("rendered_page_count", "fail", f"PPTX has {len(prs.slides)} pages but PDF text has {len(pdf_pages)}")
    else:
        checks.add("rendered_page_count", "pass", f"PPTX/PDF page counts agree ({len(prs.slides)})")
    if missing:
        checks.add("rendered_text", "fail", f"{len(missing)} source text paragraphs were not found in rendered PDF; inspect clipping/font mapping", items=missing[:100])
    else:
        checks.add("rendered_text", "pass", f"every visible source paragraph was found in its rendered PDF page ({len(interleaved_matches)} required ordered multi-column matching)", interleaved_matches=interleaved_matches)


def check_rendered_overlap(render, checks):
    if not render.get("pdf"):
        checks.add("rendered_overlap", "not_checked", "requires a successfully rendered PDF")
        return
    tool = shutil.which("pdftotext")
    if not tool:
        checks.add("rendered_overlap", "not_checked", "pdftotext was not found")
        return
    result = run_tool([tool, "-bbox-layout", render["pdf"], "-"])
    if result["returncode"] != 0:
        checks.add("rendered_overlap", "not_checked", result["stderr"] or "pdftotext bbox extraction failed")
        return
    try:
        root = ET.fromstring(result["stdout"])
    except ET.ParseError as exc:
        checks.add("rendered_overlap", "not_checked", f"could not parse bbox XHTML: {exc}")
        return
    local = lambda element: element.tag.rsplit("}", 1)[-1]
    problems = []
    for page_index, page in enumerate((item for item in root.iter() if local(item) == "page"), 1):
        lines = []
        for line in (item for item in page.iter() if local(item) == "line"):
            words = [item for item in line.iter() if local(item) == "word" and (item.text or "").strip()]
            if not words:
                continue
            try:
                x0 = min(float(word.attrib["xMin"]) for word in words)
                y0 = min(float(word.attrib["yMin"]) for word in words)
                x1 = max(float(word.attrib["xMax"]) for word in words)
                y1 = max(float(word.attrib["yMax"]) for word in words)
                page_width, page_height = float(page.attrib["width"]), float(page.attrib["height"])
                for word in words:
                    if float(word.attrib["xMin"]) < -0.5 or float(word.attrib["yMin"]) < -0.5 or float(word.attrib["xMax"]) > page_width + 0.5 or float(word.attrib["yMax"]) > page_height + 0.5:
                        problems.append({"page_index": page_index, "type": "rendered_word_outside_page", "text": word.text})
            except (KeyError, ValueError):
                continue
            lines.append({"bbox": (x0, y0, x1, y1), "text": " ".join((word.text or "") for word in words)})
        for first in range(len(lines)):
            for second in range(first + 1, len(lines)):
                a, b = lines[first], lines[second]
                width = min(a["bbox"][2], b["bbox"][2]) - max(a["bbox"][0], b["bbox"][0])
                height = min(a["bbox"][3], b["bbox"][3]) - max(a["bbox"][1], b["bbox"][1])
                if width <= 1.0 or height <= 1.0:
                    continue
                intersection = width * height
                area_a = max(1.0, (a["bbox"][2] - a["bbox"][0]) * (a["bbox"][3] - a["bbox"][1]))
                area_b = max(1.0, (b["bbox"][2] - b["bbox"][0]) * (b["bbox"][3] - b["bbox"][1]))
                ratio = intersection / min(area_a, area_b)
                if ratio >= 0.20:
                    problems.append({"page_index": page_index, "type": "rendered_text_lines_overlap", "overlap_ratio": round(ratio, 3), "first": a["text"][:100], "second": b["text"][:100]})
    if problems:
        checks.add("rendered_overlap", "fail", f"{len(problems)} rendered overlap/out-of-page issues", items=problems[:100])
    else:
        checks.add("rendered_overlap", "pass", "no significant rendered line overlap or out-of-page words detected by PDF bounding boxes")


def check_fonts_pymupdf(pdf, checks):
    try:
        import fitz
    except ImportError:
        checks.add("font_embedding", "not_checked", "neither pdffonts nor optional PyMuPDF is available")
        return
    try:
        document = fitz.open(pdf)
        by_xref = {}
        for page in document:
            for font in page.get_fonts(full=True):
                by_xref[font[0]] = font
        fonts = []
        for xref, font in sorted(by_xref.items()):
            try:
                extracted = document.extract_font(xref)
                embedded = bool(extracted and len(extracted) > 3 and extracted[3])
                extension = extracted[1] if extracted and len(extracted) > 1 else None
            except Exception:
                embedded, extension = False, None
            fonts.append({"xref": xref, "name": font[3], "type": font[2], "extension": extension, "embedded": embedded})
        document.close()
    except Exception as exc:
        checks.add("font_embedding", "not_checked", f"PyMuPDF could not inspect fonts: {exc}")
        return
    not_embedded = [font["name"] for font in fonts if not font["embedded"]]
    if not_embedded:
        checks.add("font_embedding", "fail", f"PyMuPDF found fonts without an embedded font file: {not_embedded}", fonts=fonts, backend="PyMuPDF.extract_font")
    else:
        checks.add("font_embedding", "pass", f"PyMuPDF confirmed embedded font files for all {len(fonts)} fonts", fonts=fonts, backend="PyMuPDF.extract_font")


def check_fonts(render, checks):
    pdf = render.get("pdf")
    if not pdf:
        checks.add("font_embedding", "not_checked", "requires a rendered PDF")
        return
    tool = shutil.which("pdffonts")
    if not tool:
        check_fonts_pymupdf(pdf, checks)
        return
    result = run_tool([tool, pdf])
    if result["returncode"] != 0:
        checks.add("font_embedding", "fail", result["stderr"] or "pdffonts failed")
        return
    lines = result["stdout"].splitlines()
    if len(lines) < 2 or "emb" not in lines[0]:
        checks.add("font_embedding", "not_checked", "unrecognized pdffonts output", raw=result["stdout"][:2000])
        return
    header = lines[0]
    emb_start, sub_start = header.index("emb"), header.index("sub")
    fonts = []
    for line in lines[2:]:
        if not line.strip():
            continue
        name = line.split()[0]
        embedded = line[emb_start:sub_start].strip().casefold() == "yes"
        fonts.append({"name": name, "embedded": embedded})
    not_embedded = [font["name"] for font in fonts if not font["embedded"]]
    if not_embedded:
        checks.add("font_embedding", "fail", f"fonts not embedded: {not_embedded}", fonts=fonts, backend="pdffonts")
    else:
        checks.add("font_embedding", "pass", f"all {len(fonts)} reported PDF fonts are embedded", fonts=fonts, backend="pdffonts")


def check_baseline(baseline_path, current_snapshot, checks):
    if not baseline_path:
        checks.add("template_integrity", "not_checked", "provide --baseline-deck (template or starting deck)")
        return
    baseline = Presentation(str(baseline_path))
    old = template_structure_snapshot(presentation_snapshot(baseline))
    new = template_structure_snapshot(current_snapshot)
    if old == new:
        checks.add("template_integrity", "pass", "slide size, masters, layouts and themes are unchanged")
    else:
        changed = [key for key in old if old[key] != new[key]]
        checks.add("template_integrity", "fail", f"template structures changed: {changed}")


def check_evidence(path, source_path, plan, deck_count, checks):
    if not path:
        checks.add("evidence_map", "not_checked", "provide --evidence-map")
        return
    value = read_json(path)
    records = evidence_records(value)
    if not records:
        checks.add("evidence_map", "fail", "evidence map contains no records")
        return
    source = ""
    if source_path:
        source = Path(source_path).read_text(encoding="utf-8", errors="replace").replace("−", "-")
    source_compact = normalize_text(source, compact=True)
    problems, warnings = [], []
    covered = set()
    main_claim_covered = set()
    planned = {slide["page_index"]: slide for slide in plan.get("slides", [])}
    required = ("page_index", "claim", "role", "source_type", "source_ref", "quote", "confidence", "check")
    for index, record in enumerate(records, 1):
        context = f"record {index}"
        if not isinstance(record, dict):
            problems.append(f"{context}: not an object")
            continue
        for field in required:
            if field not in record:
                problems.append(f"{context}: missing {field}")
        page = record.get("page_index")
        if not isinstance(page, int) or not 1 <= page <= deck_count:
            problems.append(f"{context}: invalid page_index {page}")
            continue
        covered.add(page)
        for field in ("claim", "role", "source_ref"):
            if not str(record.get(field, "")).strip():
                problems.append(f"{context}: empty {field}")
        if record.get("source_type") not in SOURCE_TYPES:
            problems.append(f"{context}: invalid source_type")
        if record.get("check") not in {"pass", "warn", "fail"}:
            problems.append(f"{context}: invalid check value")
        if record.get("confidence") not in {"high", "medium", "low"}:
            problems.append(f"{context}: invalid confidence value")
        if record.get("check") == "fail":
            problems.append(f"{context}: evidence is explicitly marked fail")
        if page in planned:
            expected = normalize_text(planned[page].get("claim"), compact=True)
            actual = normalize_text(record.get("claim"), compact=True)
            if expected == actual:
                main_claim_covered.add(page)
        quote = str(record.get("quote", "")).strip()
        if record.get("check") == "pass" and not quote:
            problems.append(f"{context}: pass record has an empty quote")
        if source_path and quote and normalize_text(quote, compact=True) not in source_compact:
            problems.append(f"{context}: quote not found verbatim (whitespace-normalized) in source corpus")
        if source_path:
            claim = str(record.get("claim", "")).replace("−", "-")
            for token in re.findall(r"(?<![A-Za-z])[-+]?\d+(?:[.,]\d+)*(?:[eE][-+]?\d+)?%?", claim):
                if normalize_text(token, compact=True) not in source_compact:
                    problems.append(f"{context}: numeric token {token!r} in claim not found in source corpus")
        if record.get("check") == "warn":
            warnings.append(f"{context}: evidence is marked warn")
    missing = sorted(set(range(1, deck_count + 1)) - covered)
    if missing:
        problems.append(f"pages without evidence records: {missing}")
    missing_main_claims = sorted(set(planned) - main_claim_covered)
    if missing_main_claims:
        problems.append(f"planned pages without a record matching the main claim: {missing_main_claims}")
    if problems:
        checks.add("evidence_map", "fail", f"{len(problems)} evidence problems", items=problems[:150], coverage=sorted(covered))
    elif not source_path:
        checks.add("evidence_map", "not_checked", "structure/coverage pass; verbatim quote check requires --source-text", coverage=sorted(covered))
    elif warnings:
        checks.add("evidence_map", "warn", f"coverage and source checks pass with {len(warnings)} declared warnings", items=warnings, coverage=sorted(covered))
    else:
        checks.add("evidence_map", "pass", f"all {deck_count} pages covered; claims/quotes/numeric tokens checked against source corpus")


def check_change_log(path, version, checks):
    if not path:
        checks.add("change_log", "not_checked", "provide --change-log")
        return
    records = change_log_records(read_json(path))
    required = ("version", "page_index", "change_type", "what_changed", "why", "rollback")
    problems = []
    allowed_types = {"generate", "edit", "compress", "expand", "audience", "language", "layout", "figure", "render_fix", "evidence_fix", "rollback", "other"}
    versions = []
    if not records:
        problems.append("no change records")
    for index, record in enumerate(records, 1):
        if not isinstance(record, dict):
            problems.append(f"record {index}: not an object")
            continue
        for field in required:
            if field not in record:
                problems.append(f"record {index}: missing {field}")
        for field in ("change_type", "what_changed", "why", "rollback"):
            if not str(record.get(field, "")).strip():
                problems.append(f"record {index}: empty {field}")
        if not isinstance(record.get("version"), int) or record["version"] < 1:
            problems.append(f"record {index}: invalid version")
        else:
            versions.append(record["version"])
        if record.get("change_type") not in allowed_types:
            problems.append(f"record {index}: invalid change_type")
        page_index = record.get("page_index")
        if page_index is not None and (not isinstance(page_index, int) or page_index < 1):
            problems.append(f"record {index}: page_index must be null or a positive integer")
    if versions != sorted(versions):
        problems.append("record versions are not monotonic")
    if records and not any(record.get("version") == version for record in records if isinstance(record, dict)):
        problems.append(f"no record for delivered version {version}")
    if problems:
        checks.add("change_log", "fail", f"{len(problems)} change-log problems", items=problems)
    else:
        checks.add("change_log", "pass", f"{len(records)} records include delivered version {version} and rollback instructions")


def make_page_diff(previous_path, prs, current_snapshot, output_path, allowed_pages, checks):
    if not previous_path:
        checks.add("page_diff", "not_checked", "provide --previous-deck for edit/adapt/rewrite or iteration checks")
        return None
    previous_prs = Presentation(str(previous_path))
    previous_snapshot = presentation_snapshot(previous_prs)
    old_slides, new_slides = previous_snapshot["slides"], current_snapshot["slides"]
    pages = []
    for index in range(max(len(old_slides), len(new_slides))):
        page = index + 1
        if index >= len(old_slides):
            status = "added"
        elif index >= len(new_slides):
            status = "removed"
        elif old_slides[index] == new_slides[index]:
            status = "unchanged"
        else:
            status = "modified"
        record = {"page_index": page, "status": status}
        if status == "modified":
            before_text = slide_text(previous_prs.slides[index]).splitlines()
            after_text = slide_text(prs.slides[index]).splitlines()
            record["text_diff"] = "\n".join(difflib.unified_diff(before_text, after_text, fromfile="previous", tofile="current", lineterm=""))
            record["before_title"] = slide_title(previous_prs.slides[index])
            record["after_title"] = slide_title(prs.slides[index])
        pages.append(record)
    diff = {
        "previous_deck": str(Path(previous_path).resolve()),
        "pages": pages,
        "changed_pages": [item["page_index"] for item in pages if item["status"] != "unchanged"],
    }
    write_json(output_path, diff)
    unauthorized = [page for page in diff["changed_pages"] if allowed_pages and page not in allowed_pages]
    if unauthorized:
        checks.add("local_edit_safety", "fail", f"non-target pages changed: {unauthorized}", page_diff=str(output_path.resolve()))
    else:
        checks.add("local_edit_safety", "pass", "all changed pages are explicit targets", page_diff=str(output_path.resolve()))
    checks.add("page_diff", "pass", f"page diff written with {len(diff['changed_pages'])} changed pages", page_diff=str(output_path.resolve()))
    return diff


def check_reproducibility(plan, repeat_path, output_path, checks):
    first = plan_fingerprint(plan)
    result = {
        "scope": "page order, claims, evidence locations and layout choices from the normative plan projection",
        "algorithm": first["algorithm"],
        "first_hash": first["deck_plan_hash"],
        "second_hash": None,
        "status": "not_checked",
    }
    if repeat_path:
        second = plan_fingerprint(read_json(repeat_path))
        result["second_hash"] = second["deck_plan_hash"]
        result["status"] = "pass" if first["deck_plan_hash"] == second["deck_plan_hash"] else "fail"
        if result["status"] == "fail":
            left = json.dumps(first["projection"], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
            right = json.dumps(second["projection"], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
            result["field_diff"] = "\n".join(difflib.unified_diff(left, right, fromfile="first", tofile="second", lineterm=""))
    write_json(output_path, result)
    checks.add("reproducibility", result["status"], f"independent plan projection comparison -> {output_path}", reproducibility=str(output_path.resolve()))
    return result


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--deck", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--evidence-map")
    parser.add_argument("--change-log")
    parser.add_argument("--source-text")
    parser.add_argument("--baseline-deck")
    parser.add_argument("--previous-deck")
    parser.add_argument("--repeat-plan")
    parser.add_argument("--pdf", help="explicitly supplied real rendered PDF to audit instead of invoking LibreOffice")
    parser.add_argument("--diff-output")
    parser.add_argument("--reproducibility-output")
    parser.add_argument("--preview-dir")
    parser.add_argument("--max-slides", type=int)
    parser.add_argument("--allowed-changed-pages", help="comma-separated 1-based target pages; defaults to plan targets")
    parser.add_argument("--render", choices=("require", "skip"), default="require")
    parser.add_argument("--allow-partial", action="store_true", help="return zero for partial development checks, never for fail")
    return parser


def main():
    args = build_parser().parse_args()
    deck = Path(args.deck)
    output = Path(args.output)
    output_dir = output.parent
    checks = Checks()
    plan = read_json(args.plan)
    plan_errors, plan_warnings = validate_plan(plan, require_files=False)
    if plan_errors:
        checks.add("deck_plan", "fail", "invalid deck plan; rendering and downstream checks stopped", items=plan_errors)
        report = {
            "case_id": plan.get("case_id") if isinstance(plan, dict) else None,
            "version": plan.get("version") if isinstance(plan, dict) else None,
            "deck": str(deck.resolve()),
            "pdf": None,
            "preview_pages": [],
            "page_count": 0,
            "page_limit": None,
            "overall_status": "fail",
            "checks": checks.items,
            "render": {"status": "not_run", "pdf": None, "preview_pages": [], "commands": {}},
            "reproducibility": {"scope": "not_run", "algorithm": "sha256(canonical-json)", "first_hash": "", "second_hash": None, "status": "not_checked"},
            "scientific_quality": "not_certified_by_this_mechanical_script",
        }
        write_json(output, report)
        print(json.dumps({"overall_status": "fail", "report": str(output.resolve()), "checks": checks.items}, ensure_ascii=False, indent=2))
        return 1
    level = "warn" if plan_warnings else "pass"
    checks.add("deck_plan", level, "plan structure validated", warnings=plan_warnings)
    prs = Presentation(str(deck))
    current_snapshot = presentation_snapshot(prs)
    task_type = plan.get("task_type", "generate")
    target_pages = {slide["page_index"] for slide in plan.get("slides", [])}
    max_slides = args.max_slides if args.max_slides is not None else plan.get("constraints", {}).get("max_slides")
    inspect_layout(prs, checks, max_slides, target_pages, task_type)
    check_baseline(args.baseline_deck, current_snapshot, checks)
    if args.pdf:
        preview_root = Path(args.preview_dir) if args.preview_dir else output_dir / "preview"
        render = render_external_pdf(deck, Path(args.pdf), preview_root, checks)
    elif args.render == "skip":
        render = {"status": "skipped", "pdf": None, "preview_pages": [], "commands": {}}
        checks.add("pdf_render", "skipped", "explicit development-only --render skip")
        checks.add("preview_render", "skipped", "explicit development-only --render skip")
    else:
        preview_root = Path(args.preview_dir) if args.preview_dir else output_dir / "preview"
        render = render_deck(deck, output_dir, preview_root, checks)
    check_rendered_text(prs, render, checks)
    check_rendered_overlap(render, checks)
    check_fonts(render, checks)
    check_evidence(args.evidence_map, args.source_text, plan, len(prs.slides), checks)
    check_change_log(args.change_log, plan.get("version"), checks)
    if args.allowed_changed_pages:
        allowed = {int(value) for value in args.allowed_changed_pages.split(",") if value.strip()}
    else:
        allowed = target_pages
    previous = args.previous_deck
    if task_type != "generate" and not previous:
        checks.add("local_edit_safety", "not_checked", "edit/adapt/rewrite requires --previous-deck")
        checks.add("page_diff", "not_checked", "no previous deck supplied")
    elif previous:
        diff_output = Path(args.diff_output) if args.diff_output else output_dir / "page_diff.json"
        make_page_diff(previous, prs, current_snapshot, diff_output, allowed, checks)
    else:
        checks.add("page_diff", "not_applicable", "initial generation has no previous deck; subsequent iterations must supply one")
    repro_output = Path(args.reproducibility_output) if args.reproducibility_output else output_dir / "reproducibility.json"
    reproducibility = check_reproducibility(plan, args.repeat_plan, repro_output, checks)
    overall = checks.status()
    report = {
        "case_id": plan.get("case_id"),
        "version": plan.get("version"),
        "deck": str(deck.resolve()),
        "pdf": render.get("pdf"),
        "preview_pages": render.get("preview_pages", []),
        "page_count": len(prs.slides),
        "page_limit": max_slides,
        "overall_status": overall,
        "checks": checks.items,
        "render": render,
        "reproducibility": reproducibility,
        "scientific_quality": "not_certified_by_this_mechanical_script",
    }
    write_json(output, report)
    print(json.dumps({"overall_status": overall, "report": str(output.resolve()), "checks": [{"name": item["name"], "status": item["status"]} for item in checks.items]}, ensure_ascii=False, indent=2))
    if overall == "pass" or (overall == "partial" and args.allow_partial):
        return 0
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
