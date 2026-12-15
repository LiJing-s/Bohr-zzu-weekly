#!/usr/bin/env python3
"""Check a built deck against the template, the evidence map and the paper index.

Usage:
  check_deck.py DECK.pptx --template TEMPLATE.pptx --evidence evidence_map.json
              --index paper_index.json --out check_report.json [--size-floor 14]

Checks (error = must fix before delivery; warn = review):
  master_modified        master / layout / theme parts differ from the template       (error)
  font_not_in_theme      a run names a font family the theme does not use             (error)
  below_size_floor       explicit run size below the floor                            (error)
  overflow               estimated text height exceeds the placeholder                (error)
  tight_fit              estimated fill above 90 % of the placeholder                 (warn)
  free_textbox           text box outside the template's placeholders                 (warn)
  figure_ref_mismatch    slide cites a figure/table label absent from the paper       (error)
  source_not_cited       evidence source label is not cited on the slide              (warn)
  fact_not_on_slide      a key fact from the evidence map is missing from slide+notes (warn)
  notes_missing          no speaker notes                                                    (warn)
  notes_repeat_bullets   notes contain every bullet verbatim                                (warn)
  slide_limit_exceeded   more non-backup slides than allowed                               (error)
"""
import argparse
import json
import re
import sys
import zipfile

try:
    from pptx import Presentation
    from pptx.util import Emu
except ImportError:
    sys.exit("python-pptx is required: python3 -m pip install python-pptx")

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import deck_fit  # noqa: E402
from pdf_extract import norm_id  # noqa: E402

REF_RE = re.compile(r"\b(?:Fig(?:ure)?s?\.?|Table|Eq(?:uation)?\.?|图|表)\s*(\d{1,3}[A-Za-z]?(?:\.\d{1,3})?)", re.I)
PROTECTED = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")


def protected_parts(path):
    out = {}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.startswith(PROTECTED) and n.endswith(".xml"):
                out[n] = z.read(n)
    return out


def run_fonts(shape):
    fonts = set()
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            rPr = r._r.find("{http://schemas.openxmlformats.org/drawingml/2006/main}rPr")
            if rPr is None:
                continue
            for tag in ("latin", "ea", "cs"):
                el = rPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}" + tag)
                if el is not None:
                    fonts.add(el.get("typeface"))
    return fonts


def ptype(ph):
    try:
        return str(ph.placeholder_format.type).split(".")[-1].split(" ")[0].upper()
    except Exception:
        return ""


TITLES = ("TITLE", "CENTER_TITLE")
BODIES = ("BODY", "OBJECT", "CONTENT")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck")
    ap.add_argument("--template", required=True)
    ap.add_argument("--evidence")
    ap.add_argument("--index")
    ap.add_argument("--out")
    ap.add_argument("--size-floor", type=float, default=14)
    a = ap.parse_args()

    deck = Presentation(a.deck)
    tpl = Presentation(a.template)
    body_pt = deck_fit.style_sizes(tpl, "p:bodyStyle").get(1) or 18
    title_pt = deck_fit.style_sizes(tpl, "p:titleStyle").get(1) or 28
    ev = json.load(open(a.evidence, encoding="utf-8")) if a.evidence else {"slides": []}
    ev_by_id = {s["slide_id"]: s for s in ev.get("slides", [])}
    index = json.load(open(a.index, encoding="utf-8")) if a.index else {"captions": []}
    known = {norm_id(c["id"]) for c in index.get("captions", [])}
    limit = ev.get("slide_limit")
    findings = []

    def add(slide_no, level, code, detail):
        findings.append({"slide": slide_no, "level": level, "code": code, "detail": detail})

    # 1. master / layouts / theme untouched
    tp, dp = protected_parts(a.template), protected_parts(a.deck)
    changed = [n for n in tp if dp.get(n) != tp[n]]
    missing = [n for n in tp if n not in dp]
    if changed or missing:
        add(0, "error", "master_modified", {"changed": changed, "missing": missing})

    theme_fonts = set()
    try:
        import inspect_template
        tf = inspect_template.theme_fonts(tpl)
        for k in ("major", "minor"):
            for v in tf.get(k, {}).values():
                if v:
                    theme_fonts.add(v)
    except Exception:
        pass

    main_slides = 0
    for no, slide in enumerate(deck.slides, start=1):
        texts = []
        bullets = []
        is_backup = False
        for shape in slide.shapes:
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            texts.append(cell.text.strip())
                continue
            if not shape.has_text_frame:
                continue
            text = shape.text_frame.text.strip()
            if not text:
                continue
            texts.append(text)
            is_ph = shape.is_placeholder
            if is_ph and ptype(shape) in BODIES:
                bullets.extend(p.text for p in shape.text_frame.paragraphs if p.text.strip())
            # fonts
            for f in run_fonts(shape):
                if f and f not in theme_fonts and not f.startswith("+"):
                    add(no, "error", "font_not_in_theme", {"font": f, "text": text[:40]})
            # size floor
            sizes = deck_fit.run_sizes(shape, 0)["explicit"]
            if sizes and min(sizes) < a.size_floor:
                add(no, "error", "below_size_floor", {"min_pt": min(sizes), "text": text[:40]})
            # fit
            if is_ph:
                inherited = title_pt if ptype(shape) in TITLES else body_pt
                eff = min(sizes) if sizes else deck_fit.effective_size(shape, inherited)
                f = deck_fit.fit_text(text, Emu(shape.width).inches, Emu(shape.height).inches, eff,
                                      indent_in=0.1 if ptype(shape) in TITLES else 0.3)
                if f["ratio"] > 1.0:
                    add(no, "error", "overflow", {"ratio": f["ratio"], "lines": f["lines_needed"],
                                                  "available": f["lines_available"], "text": text[:60]})
                elif f["ratio"] > 0.9:
                    add(no, "warn", "tight_fit", {"ratio": f["ratio"], "text": text[:60]})
            elif str(shape.shape_type).split(".")[-1] not in ("PICTURE", "TABLE"):
                add(no, "warn", "free_textbox", {"text": text[:60]})
        joined = "\n".join(texts)
        # 2. figure refs cited on the slide must exist in the paper
        for m in REF_RE.finditer(joined):
            if norm_id(m.group(0)) not in known and known:
                add(no, "error", "figure_ref_mismatch", {"ref": m.group(0)})
        # 3. notes
        notes = ""
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        if not notes:
            add(no, "warn", "notes_missing", {})
        elif bullets and all(b in notes for b in bullets):
            add(no, "warn", "notes_repeat_bullets", {})
        # 4. evidence map cross-check (slides are in spec order)
        sid = None
        if a.evidence:
            try:
                bl = json.load(open(a.deck + ".build_log.json", encoding="utf-8"))
                sid = bl["slides"][no - 1]["slide_id"] if no - 1 < len(bl["slides"]) else None
            except Exception:
                sid = None
            if sid and sid in ev_by_id:
                rec = ev_by_id[sid]
                if rec.get("role") == "backup":
                    is_backup = True
                for r in rec.get("source_refs", []):
                    if r.get("type") in ("figure", "table", "equation"):
                        if norm_id(r["id"]) not in {norm_id(x) for x in REF_RE.findall(joined)}:
                            add(no, "warn", "source_not_cited", {"ref": r["id"]})
                for k in rec.get("key_facts", []):
                    v = str(k.get("value", "")).strip()
                    if v and v not in joined and v not in notes:
                        add(no, "warn", "fact_not_on_slide", {"value": v[:50]})
        if not is_backup:
            main_slides += 1
    if limit and main_slides > limit:
        add(0, "error", "slide_limit_exceeded", {"main_slides": main_slides, "limit": limit})

    errors = [f for f in findings if f["level"] == "error"]
    report = {"deck": a.deck, "slides": len(deck.slides), "main_slides": main_slides,
              "inherited_title_pt": title_pt, "inherited_body_pt": body_pt,
              "size_floor_pt": a.size_floor, "errors": len(errors),
              "warnings": len(findings) - len(errors), "findings": findings}
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: report[k] for k in ("slides", "errors", "warnings")}, ensure_ascii=False))
    for f in findings:
        print(f["level"].upper(), f["slide"], f["code"], json.dumps(f["detail"], ensure_ascii=False), file=sys.stderr)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
