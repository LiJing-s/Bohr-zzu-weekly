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
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from auditlib import (
    audit_build_binding, audit_evidence, audit_gold_standard, audit_plan_deck, audit_visual_review,
)
from decklib import (
    change_log_records, iter_shapes, normalize_text, plan_fingerprint,
    presentation_snapshot, read_json, semantic_deck_fingerprint, sha256_file, shape_text, slide_text,
    slide_title, template_structure_snapshot, validate_plan, write_json,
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


def _preview_paths(preview_dir):
    def order(path):
        match = re.search(r"page-(\d+)\.png$", path.name)
        return int(match.group(1)) if match else 10**9
    return [str(path.resolve()) for path in sorted(preview_dir.glob("page-*.png"), key=order)]


def render_deck(deck, output_dir, preview_root, checks, fallback_command=None, fallback_name=None):
    report = {"status": "not_run", "pdf": None, "preview_pages": [], "commands": {}, "deck_sha256": sha256_file(deck)}
    output_dir.mkdir(parents=True, exist_ok=True)
    preview_dir = preview_root / deck.stem
    preview_dir.mkdir(parents=True, exist_ok=True)
    for old in preview_dir.glob("page-*.png"):
        if old.is_file() and not old.is_symlink():
            old.unlink()
    with tempfile.TemporaryDirectory(prefix="deck-render-") as temporary:
        temp = Path(temporary)
        profile = temp / "libreoffice-profile"
        attempts = []
        if shutil.which("soffice"):
            attempts.append(("LibreOffice", [
                shutil.which("soffice"), f"-env:UserInstallation={profile.as_uri()}",
                "--headless", "--convert-to", "pdf", "--outdir", str(temp), str(deck),
            ]))
        if fallback_command:
            tokens = shlex.split(fallback_command, posix=os.name != "nt")
            if os.name == "nt":
                tokens = [token[1:-1] if len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"} else token for token in tokens]
            tokens = [token.format(deck=str(deck), outdir=str(temp), profile=str(profile)) for token in tokens]
            attempts.append((fallback_name or "configured_fallback_renderer", tokens))
        if not attempts:
            checks.add("pdf_render", "skipped", "neither soffice nor an explicit --renderer-command is available")
            report["status"] = "skipped"
            return report
        produced = temp / f"{deck.stem}.pdf"
        errors = []
        report["commands"]["pdf_attempts"] = []
        for renderer, command in attempts:
            if produced.exists():
                produced.unlink()
            result = run_tool(command)
            report["commands"]["pdf_attempts"].append({"renderer": renderer, "argv": command, "returncode": result["returncode"]})
            if result["returncode"] == 0 and produced.is_file():
                report["renderer"] = renderer
                break
            errors.append({"renderer": renderer, "error": (result["stderr"] or result["stdout"] or "PDF output missing").strip()[:2000]})
        else:
            checks.add("pdf_render", "fail", "all configured PDF renderers failed", attempts=errors)
            report["status"] = "failed"
            report["errors"] = errors
            return report
        pdf = output_dir / f"{deck.stem}.pdf"
        shutil.copy2(produced, pdf)
        report["pdf"] = str(pdf.resolve())
        report["pdf_sha256"] = sha256_file(pdf)
        report["status"] = "pdf_ok"
        report["provenance"] = "script_rendered"
        checks.add("pdf_render", "pass", f"{report['renderer']} produced {pdf.name}", pdf=str(pdf.resolve()), deck_sha256=report["deck_sha256"])
        if not shutil.which("pdftoppm"):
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
        report["preview_pages"] = _preview_paths(preview_dir)
        report["status"] = "ok"
        checks.add("preview_render", "pass" if report["preview_pages"] else "fail", f"pdftoppm returned {len(report['preview_pages'])} page images")
    return report


def render_external_pdf(deck, pdf, preview_root, checks, provenance_path=None):
    """Audit a caller-supplied PDF bound to this deck by explicit provenance."""
    report = {"status": "external_pdf", "pdf": None, "preview_pages": [], "commands": {}, "provenance": "caller_supplied_pdf", "deck_sha256": sha256_file(deck)}
    if not pdf.is_file():
        checks.add("pdf_render", "fail", f"supplied PDF does not exist: {pdf}")
        report["status"] = "failed"
        return report
    report["pdf"] = str(pdf.resolve())
    report["pdf_sha256"] = sha256_file(pdf)
    if not provenance_path:
        checks.add("pdf_render", "not_checked", "external PDF requires --render-provenance for deck/PDF hash binding")
    else:
        provenance = read_json(provenance_path)
        problems = []
        if provenance.get("deck_sha256") != report["deck_sha256"]:
            problems.append("provenance deck_sha256 differs from current deck")
        if provenance.get("pdf_sha256") != report["pdf_sha256"]:
            problems.append("provenance pdf_sha256 differs from supplied PDF")
        if not str(provenance.get("renderer", "")).strip() or not str(provenance.get("command", "")).strip():
            problems.append("provenance renderer and command are required")
        report["external_provenance"] = provenance
        if problems:
            checks.add("pdf_render", "fail", "external PDF provenance mismatch", items=problems)
        else:
            checks.add("pdf_render", "pass", "external PDF hash-bound to current deck; renderer identity is caller-declared", renderer=provenance["renderer"])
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
    report["preview_pages"] = _preview_paths(preview_dir)
    checks.add("preview_render", "pass" if report["preview_pages"] else "fail", f"pdftoppm returned {len(report['preview_pages'])} page images from supplied PDF")
    return report


def check_preview_pages(prs, render, checks):
    if not render.get("pdf"):
        checks.add("preview_page_count", "not_checked", "requires a rendered PDF")
        return
    pages = render.get("preview_pages", [])
    missing = [path for path in pages if not Path(path).is_file()]
    if len(pages) != len(prs.slides) or missing:
        checks.add("preview_page_count", "fail", f"PPTX pages={len(prs.slides)}, PNG previews={len(pages)}, missing={missing}")
    else:
        checks.add("preview_page_count", "pass", f"one readable-path PNG preview per PPTX page ({len(pages)})")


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
                    # Multi-column extraction may insert unrelated text at wrap boundaries.
                    # Require high contiguous-sequence coverage plus both boundaries;
                    # a scattered character subsequence is not accepted as rendered text.
                    if len(needle) < 16:
                        missing.append({"page_index": page_index, "shape_id": shape.shape_id, "text": paragraph[:160]})
                        continue
                    matcher = difflib.SequenceMatcher(None, needle, haystack, autojunk=False)
                    blocks = [block for block in matcher.get_matching_blocks() if block.size]
                    coverage = sum(block.size for block in blocks) / len(needle)
                    boundaries = needle[:6] in haystack and needle[-4:] in haystack
                    longest = max((block.size for block in blocks), default=0)
                    if coverage >= 0.85 and boundaries and longest >= 6:
                        interleaved_matches.append({"page_index": page_index, "shape_id": shape.shape_id, "sequence_coverage": round(coverage, 3), "longest_contiguous_match": longest})
                    else:
                        missing.append({"page_index": page_index, "shape_id": shape.shape_id, "text": paragraph[:160], "sequence_coverage": round(coverage, 3), "longest_contiguous_match": longest, "boundaries": boundaries})
    if len(pdf_pages) != len(prs.slides):
        checks.add("rendered_page_count", "fail", f"PPTX has {len(prs.slides)} pages but PDF text has {len(pdf_pages)}")
    else:
        checks.add("rendered_page_count", "pass", f"PPTX/PDF page counts agree ({len(prs.slides)})")
    if missing:
        checks.add("rendered_text", "fail", f"{len(missing)} source text paragraphs were not found in rendered PDF; inspect clipping/font mapping", items=missing[:100])
    elif interleaved_matches:
        checks.add("rendered_text", "pass", f"all paragraphs matched directly or with bounded contiguous-sequence coverage ({len(interleaved_matches)} multi-column cases)", interleaved_matches=interleaved_matches)
    else:
        checks.add("rendered_text", "pass", "every visible source paragraph matched its rendered PDF page directly")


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


def check_change_log(path, plan, previous_path, diff, deck_path, checks):
    if not path:
        checks.add("change_log", "not_checked", "provide --change-log")
        return
    value = read_json(path)
    records = change_log_records(value)
    version = plan.get("version")
    required = ("version", "page_index", "change_type", "what_changed", "why", "rollback")
    problems = []
    allowed_types = {"generate", "edit", "compress", "expand", "audience", "language", "layout", "figure", "render_fix", "evidence_fix", "rollback", "other"}
    versions = []
    if not isinstance(value, dict):
        problems.append("change log must be an object")
        value = {}
    if value.get("case_id") != plan.get("case_id"):
        problems.append("change log case_id differs from plan")
    if value.get("delivered_version") != version:
        problems.append("change log delivered_version differs from plan")
    if not value.get("delivery_deck"):
        problems.append("change log delivery_deck is required")
    elif Path(value["delivery_deck"]).resolve() != Path(deck_path).resolve():
        problems.append("change log delivery_deck differs from current deck")
    if not value.get("delivery_sha256"):
        problems.append("change log delivery_sha256 is required")
    elif value["delivery_sha256"] != sha256_file(deck_path):
        problems.append("change log delivery_sha256 differs from current deck")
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
        rollback_deck = record.get("rollback_deck")
        if (plan.get("task_type") != "generate" or version > 1) and record.get("version") == version:
            if not rollback_deck or not Path(rollback_deck).is_file():
                problems.append(f"record {index}: existing rollback_deck is required for edit/iteration")
            elif previous_path and Path(rollback_deck).resolve() != Path(previous_path).resolve():
                problems.append(f"record {index}: rollback_deck differs from previous_deck")
    if versions != sorted(versions):
        problems.append("record versions are not monotonic")
    if records and not any(record.get("version") == version for record in records if isinstance(record, dict)):
        problems.append(f"no record for delivered version {version}")
    if diff and (plan.get("task_type") != "generate" or version > 1):
        changed = set(diff.get("changed_pages", []))
        covered = {record.get("page_index") for record in records if isinstance(record, dict) and record.get("version") == version}
        missing = sorted(page for page in changed if page not in covered)
        if missing:
            problems.append(f"changed pages lack current-version change records: {missing}")
    if problems:
        checks.add("change_log", "fail", f"{len(problems)} change-log problems", items=problems)
    else:
        checks.add("change_log", "pass", f"{len(records)} records match delivery version, changed pages and rollback source")


def make_page_diff(previous_path, prs, current_snapshot, output_path, allowed_pages, checks):
    previous_prs = Presentation(str(previous_path))
    previous_snapshot = presentation_snapshot(previous_prs)
    old_slides, new_slides = previous_snapshot["slides"], current_snapshot["slides"]
    old_by_id = {slide["slide_id"]: (index, slide) for index, slide in enumerate(old_slides)}
    new_by_id = {slide["slide_id"]: (index, slide) for index, slide in enumerate(new_slides)}
    pages = []
    changed_pages = set()
    for new_index, new in enumerate(new_slides):
        page = new_index + 1
        previous = old_by_id.get(new["slide_id"])
        record = {"page_index": page, "slide_id": new["slide_id"]}
        if previous is None:
            record["status"] = "added"
        else:
            old_index, old = previous
            record["previous_page_index"] = old_index + 1
            if old == new and old_index == new_index:
                record["status"] = "unchanged"
            elif old == new:
                record["status"] = "reordered"
            else:
                record["status"] = "modified"
                changed_fields = []
                if old["text_sha256"] != new["text_sha256"]:
                    changed_fields.append("text")
                if old["notes_sha256"] != new["notes_sha256"]:
                    changed_fields.append("notes")
                if old["shapes"] != new["shapes"]:
                    changed_fields.append("shapes/media/chart/workbook")
                if old.get("relationships") != new.get("relationships"):
                    changed_fields.append("relationships")
                if old["slide_xml_sha256"] != new["slide_xml_sha256"] and not changed_fields:
                    changed_fields.append("slide_xml")
                record["changed_fields"] = changed_fields
                before_text = slide_text(previous_prs.slides[old_index]).splitlines()
                after_text = slide_text(prs.slides[new_index]).splitlines()
                record["text_diff"] = "\n".join(difflib.unified_diff(before_text, after_text, fromfile="previous", tofile="current", lineterm=""))
                record["before_title"] = slide_title(previous_prs.slides[old_index])
                record["after_title"] = slide_title(prs.slides[new_index])
        if record["status"] != "unchanged":
            changed_pages.add(page)
        pages.append(record)
    for old_index, old in enumerate(old_slides):
        if old["slide_id"] not in new_by_id:
            pages.append({"page_index": old_index + 1, "previous_page_index": old_index + 1, "slide_id": old["slide_id"], "status": "removed"})
            changed_pages.add(old_index + 1)
    diff = {
        "previous_deck": str(Path(previous_path).resolve()),
        "previous_deck_sha256": sha256_file(previous_path),
        "current_deck_sha256": current_snapshot.get("deck_sha256"),
        "pages": pages,
        "changed_pages": sorted(changed_pages),
        "reordered_pages": [item["page_index"] for item in pages if item["status"] == "reordered"],
    }
    write_json(output_path, diff)
    unauthorized = [page for page in diff["changed_pages"] if page not in allowed_pages]
    if unauthorized:
        checks.add("local_edit_safety", "fail", f"non-target pages changed: {unauthorized}", page_diff=str(output_path.resolve()))
    else:
        checks.add("local_edit_safety", "pass", "all changed, added, removed and reordered pages are explicit targets", page_diff=str(output_path.resolve()))
    checks.add("page_diff", "pass", f"slide-id aligned diff written with {len(diff['changed_pages'])} changed pages", page_diff=str(output_path.resolve()))
    return diff


def check_reproducibility(plan, plan_path, repeat_path, repeat_deck_path, deck_path, output_path, checks):
    first = plan_fingerprint(plan)
    result = {
        "scope": "full normative plan plus semantic PPTX repeat-build comparison; not scientific re-interpretation",
        "algorithm": first["algorithm"],
        "first_hash": first["deck_plan_hash"],
        "second_hash": None,
        "first_plan_path": str(Path(plan_path).resolve()),
        "second_plan_path": str(Path(repeat_path).resolve()) if repeat_path else None,
        "semantic_deck_first_hash": None,
        "semantic_deck_second_hash": None,
        "status": "not_checked",
    }
    plan_status = "not_checked"
    if repeat_path:
        if Path(repeat_path).resolve() == Path(plan_path).resolve():
            plan_status = "fail"
            result["plan_error"] = "repeat plan must be a separately produced file, not the same path"
        else:
            second = plan_fingerprint(read_json(repeat_path))
            result["second_hash"] = second["deck_plan_hash"]
            plan_status = "pass" if first["deck_plan_hash"] == second["deck_plan_hash"] else "fail"
            if plan_status == "fail":
                left = json.dumps(first["projection"], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
                right = json.dumps(second["projection"], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
                result["field_diff"] = "\n".join(difflib.unified_diff(left, right, fromfile="first", tofile="second", lineterm=""))
    deck_status = "not_checked"
    if repeat_deck_path:
        if Path(repeat_deck_path).resolve() == Path(deck_path).resolve():
            deck_status = "fail"
            result["deck_error"] = "repeat deck must be a separately built file, not the same path"
        else:
            first_deck = semantic_deck_fingerprint(Presentation(str(deck_path)))
            second_deck = semantic_deck_fingerprint(Presentation(str(repeat_deck_path)))
            result["semantic_deck_first_hash"] = first_deck["semantic_deck_hash"]
            result["semantic_deck_second_hash"] = second_deck["semantic_deck_hash"]
            deck_status = "pass" if first_deck["semantic_deck_hash"] == second_deck["semantic_deck_hash"] else "fail"
            if deck_status == "fail":
                left = json.dumps(first_deck["projection"], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
                right = json.dumps(second_deck["projection"], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
                result["semantic_deck_diff"] = "\n".join(difflib.unified_diff(left, right, fromfile="first", tofile="second", lineterm=""))
    result["plan_status"] = plan_status
    result["deck_status"] = deck_status
    statuses = {plan_status, deck_status}
    result["status"] = "fail" if "fail" in statuses else ("pass" if statuses == {"pass"} else "not_checked")
    write_json(output_path, result)
    checks.add("reproducibility", result["status"], f"independent full-plan and semantic-deck comparison -> {output_path}", reproducibility=str(output_path.resolve()))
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
    parser.add_argument("--build-report")
    parser.add_argument("--gold-standard")
    parser.add_argument("--visual-review")
    parser.add_argument("--repeat-plan")
    parser.add_argument("--repeat-deck")
    parser.add_argument("--repeat-build-report")
    parser.add_argument("--pdf", help="explicitly supplied real rendered PDF to audit instead of invoking configured renderers")
    parser.add_argument("--render-provenance", help="JSON deck/PDF hashes and renderer command for --pdf")
    parser.add_argument("--renderer-command", help="fallback command with {deck}, {outdir}, {profile} placeholders")
    parser.add_argument("--renderer-name")
    parser.add_argument("--render-round", type=int, default=1)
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
    if args.render_round < 1:
        print("ERROR: --render-round must be >= 1", file=sys.stderr)
        return 2
    if args.allowed_changed_pages is not None and not {value.strip() for value in args.allowed_changed_pages.split(",") if value.strip()}:
        print("ERROR: --allowed-changed-pages cannot be empty; omit it to use plan targets", file=sys.stderr)
        return 2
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
    blocking_warnings = [warning for warning in plan_warnings if not warning.startswith("explicit coverage waiver")]
    level = "warn" if blocking_warnings else "pass"
    checks.add("deck_plan", level, "plan structure validated", warnings=plan_warnings, disclosed_coverage_waivers=[warning for warning in plan_warnings if warning.startswith("explicit coverage waiver")])
    prs = Presentation(str(deck))
    current_snapshot = presentation_snapshot(prs)
    current_snapshot["deck_sha256"] = sha256_file(deck)
    task_type = plan.get("task_type", "generate")
    target_pages = {slide["page_index"] for slide in plan.get("slides", [])}
    max_slides = args.max_slides if args.max_slides is not None else plan.get("constraints", {}).get("max_slides")
    inspect_layout(prs, checks, max_slides, target_pages, task_type)
    check_baseline(args.baseline_deck, current_snapshot, checks)
    audit_build_binding(args.build_report, deck, args.plan, plan, checks)
    audit_plan_deck(prs, plan, checks)
    if args.pdf:
        preview_root = Path(args.preview_dir) if args.preview_dir else output_dir / "preview"
        render = render_external_pdf(deck, Path(args.pdf), preview_root, checks, args.render_provenance)
    elif args.render == "skip":
        render = {"status": "skipped", "pdf": None, "preview_pages": [], "commands": {}, "deck_sha256": current_snapshot["deck_sha256"]}
        checks.add("pdf_render", "skipped", "explicit development-only --render skip")
        checks.add("preview_render", "skipped", "explicit development-only --render skip")
    else:
        preview_root = Path(args.preview_dir) if args.preview_dir else output_dir / "preview"
        render = render_deck(deck, output_dir, preview_root, checks, args.renderer_command, args.renderer_name)
    check_preview_pages(prs, render, checks)
    check_rendered_text(prs, render, checks)
    check_rendered_overlap(render, checks)
    check_fonts(render, checks)
    audit_evidence(args.evidence_map, args.source_text, plan, prs, checks)
    if args.allowed_changed_pages is not None:
        allowed = {int(value) for value in args.allowed_changed_pages.split(",") if value.strip()}
    else:
        allowed = target_pages
    previous = args.previous_deck
    diff = None
    if (task_type != "generate" or plan.get("version", 1) > 1) and not previous:
        checks.add("local_edit_safety", "not_checked", "edit/adapt/rewrite and version>1 generate require --previous-deck")
        checks.add("page_diff", "not_checked", "no previous deck supplied")
    elif previous:
        diff_output = Path(args.diff_output) if args.diff_output else output_dir / "page_diff.json"
        diff = make_page_diff(previous, prs, current_snapshot, diff_output, allowed, checks)
    else:
        checks.add("page_diff", "not_applicable", "initial version-1 generation has no previous deck")
    check_change_log(args.change_log, plan, previous, diff, deck, checks)
    repro_output = Path(args.reproducibility_output) if args.reproducibility_output else output_dir / "reproducibility.json"
    reproducibility = check_reproducibility(plan, args.plan, args.repeat_plan, args.repeat_deck, deck, repro_output, checks)
    if args.repeat_plan and args.repeat_deck:
        repeat_plan = read_json(args.repeat_plan)
        audit_build_binding(args.repeat_build_report, args.repeat_deck, args.repeat_plan, repeat_plan, checks, check_name="repeat_build_binding")
    else:
        checks.add("repeat_build_binding", "not_checked", "repeat plan and repeat deck are both required")
    audit_visual_review(args.visual_review, plan, prs, render, checks)
    audit_gold_standard(args.gold_standard, plan, prs, args.evidence_map, checks)
    overall = checks.status()
    report = {
        "case_id": plan.get("case_id"),
        "version": plan.get("version"),
        "deck": str(deck.resolve()),
        "deck_sha256": current_snapshot["deck_sha256"],
        "deck_plan": str(Path(args.plan).resolve()),
        "deck_plan_sha256": sha256_file(args.plan),
        "build_report": str(Path(args.build_report).resolve()) if args.build_report else None,
        "build_report_sha256": sha256_file(args.build_report) if args.build_report else None,
        "repeat_build_report": str(Path(args.repeat_build_report).resolve()) if args.repeat_build_report else None,
        "repeat_build_report_sha256": sha256_file(args.repeat_build_report) if args.repeat_build_report else None,
        "evidence_map": str(Path(args.evidence_map).resolve()) if args.evidence_map else None,
        "evidence_map_sha256": sha256_file(args.evidence_map) if args.evidence_map else None,
        "change_log": str(Path(args.change_log).resolve()) if args.change_log else None,
        "change_log_sha256": sha256_file(args.change_log) if args.change_log else None,
        "visual_review": str(Path(args.visual_review).resolve()) if args.visual_review else None,
        "visual_review_sha256": sha256_file(args.visual_review) if args.visual_review else None,
        "gold_standard": str(Path(args.gold_standard).resolve()) if args.gold_standard else None,
        "gold_standard_sha256": sha256_file(args.gold_standard) if args.gold_standard else None,
        "pdf": render.get("pdf"),
        "pdf_sha256": render.get("pdf_sha256"),
        "preview_pages": render.get("preview_pages", []),
        "page_count": len(prs.slides),
        "page_limit": max_slides,
        "overall_status": overall,
        "checks": checks.items,
        "render": render,
        "page_diff": str(Path(args.diff_output).resolve()) if diff and args.diff_output else (str((output_dir / "page_diff.json").resolve()) if diff else None),
        "efficiency": {
            "target_pages": sorted(target_pages),
            "changed_pages": diff.get("changed_pages", []) if diff else [],
            "rework_page_count": len(diff.get("changed_pages", [])) if diff else 0,
            "reorder_count": len(diff.get("reordered_pages", [])) if diff else 0,
            "export_review_rounds": args.render_round,
            "measurement_note": "Counts derive from slide-id diff and the explicit render round; no baseline speedup is inferred.",
        },
        "reproducibility": reproducibility,
        "reproducibility_path": str(repro_output.resolve()),
        "reproducibility_sha256": sha256_file(repro_output),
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
