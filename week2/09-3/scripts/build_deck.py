#!/usr/bin/env python3
"""Build an editable deck on a real template, using its layouts and placeholders.

Usage:
  python3 build_deck.py --plan deck_plan.json --template TEMPLATE.pptx \
      --template-report template_report.json --out deck.pptx --report build_report.json \
      [--figures DIR] [--min-body-pt 12] [--min-title-pt 18]

Rules enforced here (see ../references/layout_rules.md):
  * every slide is created from a template layout; content goes into the layout's
    placeholders so the master -> layout -> slide inheritance stays real;
  * theme fonts and theme colors are never overridden on placeholders; sizes are
    only changed through a documented ladder and never below the minimum;
  * pictures keep their aspect ratio and are fitted into the content rectangle;
  * text that does not fit at the minimum size is moved to a continuation slide,
    never deleted or rewritten;
  * every decision is written to build_report.json for page-by-page review.
"""
import argparse
import json
import math
import os
import re
import sys

try:
    from pptx import Presentation
    from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
    from pptx.util import Emu, Inches, Pt
except ImportError:  # pragma: no cover
    sys.stderr.write("python-pptx is required: pip install python-pptx\n")
    raise

# kind -> preferred layout names (English and Chinese template names), in order
LAYOUT_CANDIDATES = {
    "title": ["Title Slide", "标题幻灯片", "标题页", "Cover"],
    "bullet": ["Title and Content", "标题和内容", "标题和文本", "Title, Content", "Content with Caption"],
    "figure": ["Title Only", "仅标题", "Picture with Caption", "图片与标题", "Title and Content", "标题和内容"],
    "two_figure": ["Two Content", "两栏内容", "Comparison", "比较", "Title Only", "仅标题"],
    "table": ["Title Only", "仅标题", "Title and Content", "标题和内容"],
    "section": ["Section Header", "节标题", "分节标题", "Title Slide", "标题幻灯片"],
    "references": ["Title and Content", "标题和内容", "Title Only", "仅标题"],
}
BODY_LADDER = [20, 18, 16, 14, 12]  # pt, body text
TITLE_LADDER = [32, 28, 24, 20, 18]  # pt, slide title
CAPTION_PT = 12
LINE_SPACING = 1.15
PARA_SPACE = 0.4  # x font size
INSET_PT = 7.2  # default left/right inset 0.1 in


class TemplateError(Exception):
    """Template cannot be used as-is (no layouts, unreadable)."""


def is_cjk(ch):
    return "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef"


def text_width_pt(text, size_pt):
    """Rough width: CJK glyph = 1 em, other glyph = 0.55 em. Used only for fitting decisions."""
    return sum((1.0 if is_cjk(c) else 0.55) * size_pt for c in text)


def count_lines(text, size_pt, width_in):
    usable = max(width_in * 72.0 - 2 * INSET_PT, 10)
    total = 0
    for para in str(text).split("\n"):
        total += max(1, math.ceil(text_width_pt(para, size_pt) / usable))
    return total


def block_height_pt(items, size_pt, width_in):
    h = 0.0
    for item in items:
        lines = count_lines(item, size_pt, width_in)
        h += lines * size_pt * LINE_SPACING + PARA_SPACE * size_pt
    return h


def find_layout(report, kind, requested):
    """Return (layout_index_global, name, how) or (None, None, reason)."""
    layouts = [(m["index"], l) for m in report["masters"] for l in m["layouts"]]

    def by_name(names):
        # candidate priority order wins, not template order
        lowered = {l["name"].strip().lower(): (m_idx, l) for m_idx, l in layouts}
        for n in names:
            hit = lowered.get(n.strip().lower())
            if hit:
                return hit[0], hit[1], "name"
        return None

    def by_types(need_title, need_body):
        best = None
        for m_idx, l in layouts:
            types = {p["type"] for p in l["placeholders"]}
            if need_title and "title" not in types:
                continue
            if need_body and "body" not in types:
                continue
            if not need_body and "body" in types and best is not None:
                continue  # prefer layouts without body for figure slides
            best = (m_idx, l, "placeholder_types")
            if not need_body:
                break
        return best

    if requested:
        hit = by_name([requested])
        if hit:
            return hit[0], hit[1], "requested_name"
        return None, None, f"requested layout '{requested}' not in template"
    hit = by_name(LAYOUT_CANDIDATES.get(kind, []))
    if hit:
        return hit
    hit = by_types(True, kind in ("bullet", "references"))
    if hit:
        return hit
    if layouts:
        return layouts[0][0], layouts[0][1], "first_layout_fallback"
    return None, None, "template has no layouts"


def remove_all_slides(prs):
    sld_id_lst = prs.slides._sldIdLst
    for sldId in list(sld_id_lst):
        prs.part.drop_rel(sldId.rId)
        sld_id_lst.remove(sldId)


def rect_of(ph):
    return (Emu(ph.left).inches, Emu(ph.top).inches, Emu(ph.width).inches, Emu(ph.height).inches)


def content_rect(slide, layout_desc, prs):
    """Rectangle (inches) available for body content: body placeholder, else computed margins."""
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 1 and ph.left is not None:
            return rect_of(ph), "body_placeholder"
    for p in layout_desc["placeholders"]:
        if p["type"] == "body" and p["width_in"]:
            return (p["left_in"], p["top_in"], p["width_in"], p["height_in"]), "layout_body_placeholder"
    w, h = Emu(prs.slide_width).inches, Emu(prs.slide_height).inches
    top = 1.6
    for p in layout_desc["placeholders"]:
        if p["type"] == "title" and p["top_in"] is not None and p["height_in"]:
            top = p["top_in"] + p["height_in"] + 0.25
    return (0.6, top, w - 1.2, h - top - 0.8), "computed_margins"


def title_placeholder(slide):
    for ph in slide.placeholders:
        if ph.placeholder_format.type in (13, 3) or ph.placeholder_format.idx in (0,):  # TITLE / CENTER_TITLE
            return ph
    return None


def body_placeholder(slide):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == 1:
            return ph
    return None


def set_title(slide, text, report_entry, prs):
    ph = title_placeholder(slide)
    if ph is None:
        # no title placeholder in this layout: add a text box and record the deviation
        box = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(Emu(prs.slide_width).inches - 1.2), Inches(1.0))
        box.text_frame.text = text
        report_entry["deviations"].append("layout has no title placeholder; title placed in a text box (not inherited)")
        report_entry["title"] = {"text": text, "inherited": False, "size_pt": None}
        return box
    tf = ph.text_frame
    tf.text = text
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    width_in = Emu(ph.width).inches if ph.width else 6.0
    height_in = Emu(ph.height).inches if ph.height else 1.0
    size = None
    for candidate in TITLE_LADDER:
        if candidate < int(report_entry.get("min_title_pt", 18)):
            break
        if count_lines(text, candidate, width_in) * candidate * LINE_SPACING <= height_in:
            size = candidate
            break
    if size is None:
        size = int(report_entry.get("min_title_pt", 18))
    # Only touch the size when the inherited size cannot hold the title; record it.
    if size != TITLE_LADDER[0]:
        for p in tf.paragraphs:
            p.font.size = Pt(size)
    report_entry["title"] = {"text": text, "inherited": True, "size_pt": size if size != TITLE_LADDER[0] else "inherited"}
    return ph


def add_bullets(tf, items, size_pt):
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    first = True
    for item in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        # keep the inherited bullet formatting of the layout; only set size
        p.text = str(item)
        p.font.size = Pt(size_pt)
        p.line_spacing = LINE_SPACING
        p.space_after = Pt(PARA_SPACE * size_pt)
    return tf


def fit_bullets(items, width_in, height_in, min_pt):
    """Return (size_pt, fits). Never returns a size below min_pt."""
    for size in BODY_LADDER:
        if size < min_pt:
            break
        if block_height_pt(items, size, width_in) <= height_in * 72 * 0.95:
            return size, True
    return min_pt, False


def split_items(items, width_in, height_in, min_pt):
    """Greedily fill slides with whole bullets at min_pt. Bullets themselves are never cut."""
    pages, current = [], []
    for item in items:
        trial = current + [item]
        if current and block_height_pt(trial, min_pt, width_in) > height_in * 72 * 0.95:
            pages.append(current)
            current = [item]
        else:
            current = trial
    if current:
        pages.append(current)
    return pages


def add_picture_fitted(slide, path, rect, caption, source, theme):
    from PIL import Image  # python-pptx depends on Pillow
    left, top, width, height = rect
    cap_h = 0.0
    if caption or source:
        cap_h = 0.6  # room for a two-line caption at CAPTION_PT
    avail_h = height - cap_h
    with Image.open(path) as im:
        px_w, px_h = im.size
    ratio = px_h / px_w
    box_ratio = avail_h / width
    if ratio > box_ratio:
        h = avail_h
        w = h / ratio
    else:
        w = width
        h = w * ratio
    l = left + (width - w) / 2
    t = top + (avail_h - h) / 2
    pic = slide.shapes.add_picture(path, Inches(l), Inches(t), Inches(w), Inches(h))
    entry = {"path": path, "pixel_size": [px_w, px_h], "aspect_ratio_kept": True,
             "displayed_in": [round(w, 3), round(h, 3)], "shape_id": pic.shape_id}
    if caption or source:
        tb = slide.shapes.add_textbox(Inches(left), Inches(top + avail_h + 0.05), Inches(width), Inches(cap_h))
        tf = tb.text_frame
        tf.word_wrap = True
        text = caption or ""
        if source:
            text = f"{text}  （来源：{source}）" if text else f"来源：{source}"
        tf.text = text
        for p in tf.paragraphs:
            p.font.size = Pt(CAPTION_PT)
            p.alignment = PP_ALIGN.CENTER
            if theme.get("minor_ea") or theme.get("minor_latin"):
                p.font.name = theme.get("minor_latin") or theme.get("minor_ea")
        entry["caption"] = text
    return entry


def add_table(slide, rect, table, report_entry):
    left, top, width, height = rect
    header, rows = table.get("header", []), table.get("rows", [])
    n_rows, n_cols = len(rows) + 1, max(1, len(header) or (len(rows[0]) if rows else 1))
    shape = slide.shapes.add_table(n_rows, n_cols, Inches(left), Inches(top), Inches(width), Inches(min(height, 0.4 * n_rows)))
    tbl = shape.table
    for c, text in enumerate(header):
        tbl.cell(0, c).text = str(text)
    for r, row in enumerate(rows, start=1):
        for c, text in enumerate(row[:n_cols]):
            tbl.cell(r, c).text = str(text)
    report_entry["deviations"].append("table added as a new table shape (template has no table placeholder)")
    return {"rows": n_rows, "cols": n_cols}


def add_page_number(slide, number, layout_desc, prs):
    """Use the layout's slide-number placeholder when present, else a consistent text box."""
    for ph in slide.slide_layout.placeholders:
        if getattr(ph.placeholder_format.type, "name", "") == "SLIDE_NUMBER":
            # clone the layout placeholder XML so the field inherits the master's position/format
            from copy import deepcopy
            sp = deepcopy(ph._element)
            slide.shapes._spTree.insert_element_before(sp, "p:extLst")
            clone = slide.shapes[-1]
            # a real slide-number field (updates in PowerPoint), not static text
            from pptx.oxml import parse_xml
            from pptx.oxml.ns import nsdecls
            p = clone.text_frame.paragraphs[0]._p
            for child in list(p):
                if child.tag.endswith("}r") or child.tag.endswith("}fld"):
                    p.remove(child)
            p.append(parse_xml(
                f'<a:fld {nsdecls("a")} id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum">'
                f"<a:t>{number}</a:t></a:fld>"))
            return "layout_slide_number_placeholder"
    w, h = Emu(prs.slide_width).inches, Emu(prs.slide_height).inches
    tb = slide.shapes.add_textbox(Inches(w - 1.3), Inches(h - 0.55), Inches(0.9), Inches(0.35))
    tb.text_frame.text = str(number)
    for p in tb.text_frame.paragraphs:
        p.font.size = Pt(11)
        p.alignment = PP_ALIGN.RIGHT
    return "added_text_box (layout has no slide-number placeholder)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--template-report", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--figures", default=None, help="base dir for relative figure paths")
    ap.add_argument("--min-body-pt", type=int, default=12)
    ap.add_argument("--min-title-pt", type=int, default=18)
    args = ap.parse_args()

    with open(args.plan, encoding="utf-8") as fh:
        plan = json.load(fh)
    with open(args.template_report, encoding="utf-8") as fh:
        treport = json.load(fh)

    prs = Presentation(args.template)
    remove_all_slides(prs)
    master_list = list(prs.slide_masters)
    theme = treport["masters"][0]["theme_fonts"] if treport.get("masters") else {}

    report = {
        "template": args.template,
        "slides_removed_from_template": treport.get("existing_slides"),
        "theme_fonts": theme,
        "theme_colors": treport["masters"][0]["theme_colors"] if treport.get("masters") else {},
        "slides": [],
        "summary": {},
    }

    def layout_desc(m_idx, l_idx):
        return treport["masters"][m_idx]["layouts"][l_idx]

    def resolve_path(p):
        if os.path.isabs(p) and os.path.exists(p):
            return p
        for base in (args.figures, os.path.dirname(os.path.abspath(args.plan)), os.getcwd()):
            if base and os.path.exists(os.path.join(base, p)):
                return os.path.join(base, p)
        return None

    number = 0
    for s_idx, spec in enumerate(plan.get("slides", [])):
        kind = spec.get("kind", "bullet")
        m_idx, l_idx, how = None, None, None
        requested = spec.get("layout")
        # find_layout returns (master_index, layout_dict, how)
        rm, rl, how = find_layout(treport, kind, requested)
        if rm is None:
            # hard failure for this slide -> record and create on first layout
            layouts = [(m["index"], l) for m in treport["masters"] for l in m["layouts"]]
            if not layouts:
                raise TemplateError("template has no layouts; cannot apply template")
            rm, rl, how = layouts[0][0], layouts[0][1], "first_layout_fallback"
        layout = master_list[rm].slide_layouts[rl["index"]]
        number += 1
        entry = {
            "slide": number,
            "kind": kind,
            "layout_requested": requested,
            "layout_used": layout.name,
            "layout_selection": how,
            "placeholders_filled": [],
            "deviations": [],
            "min_title_pt": args.min_title_pt,
            "evidence": spec.get("evidence", []),
            "source_pages": spec.get("source_pages", []),
        }
        slide = prs.slides.add_slide(layout)
        if spec.get("title"):
            set_title(slide, spec["title"], entry, prs)
            entry["placeholders_filled"].append({"idx": 0, "role": "title", "inherited": entry["title"]["inherited"]})
        subtitle = spec.get("subtitle")
        if subtitle and kind == "title":
            sub_ph = next((ph for ph in slide.placeholders
                           if getattr(ph.placeholder_format.type, "name", "") == "SUBTITLE"), None)
            if sub_ph is not None:
                sub_ph.text_frame.text = subtitle
                entry["placeholders_filled"].append({"idx": sub_ph.placeholder_format.idx, "role": "subtitle", "inherited": True})
            else:
                entry["deviations"].append("title layout has no subtitle placeholder; subtitle omitted from slide, kept in notes")
        notes = spec.get("notes") or spec.get("speaker_notes")
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
            entry["notes_chars"] = len(notes)

        bullets = spec.get("bullets") or []
        figures = spec.get("figures") or []
        table = spec.get("table")

        if bullets:
            body = body_placeholder(slide)
            if body is None:
                rect, rect_how = content_rect(slide, rl, prs)
                box = slide.shapes.add_textbox(Inches(rect[0]), Inches(rect[1]), Inches(rect[2]), Inches(rect[3]))
                tf = box.text_frame
                entry["deviations"].append(f"layout has no body placeholder; bullets placed in a text box ({rect_how})")
                entry["placeholders_filled"].append({"idx": None, "role": "body", "inherited": False})
            else:
                tf = body.text_frame
                entry["placeholders_filled"].append({"idx": 1, "role": "body", "inherited": True})
            width_in = Emu(body.width).inches if body is not None and body.width else rect[2]
            height_in = Emu(body.height).inches if body is not None and body.height else rect[3]
            if figures:
                # share the body area: text on top 45 %, figures below
                height_in *= 0.45
            size, fits = fit_bullets(bullets, width_in, height_in, args.min_body_pt)
            entry["body_fit"] = {"size_pt": size, "fits": fits, "ladder": BODY_LADDER}
            if fits:
                add_bullets(tf, bullets, size)
            else:
                pages = split_items(bullets, width_in, height_in, args.min_body_pt)
                add_bullets(tf, pages[0], args.min_body_pt)
                entry["deviations"].append(f"text exceeded body at {args.min_body_pt} pt; moved to {len(pages) - 1} continuation slide(s) instead of shrinking further")
                # continuation slides are created after this slide
                entry["_continuations"] = pages[1:]

        if figures:
            rect, rect_how = content_rect(slide, rl, prs)
            if bullets:
                rect = (rect[0], rect[1] + rect[3] * 0.5, rect[2], rect[3] * 0.5)
            n = len(figures)
            entry["figures"] = []
            for fi, fig in enumerate(figures):
                path = resolve_path(fig.get("path", ""))
                if not path:
                    entry["deviations"].append(f"figure file not found: {fig.get('path')} (skipped)")
                    continue
                if n == 1:
                    sub = rect
                else:
                    sub_w = rect[2] / n - 0.1
                    sub = (rect[0] + fi * (rect[2] / n), rect[1], sub_w, rect[3])
                entry["figures"].append(add_picture_fitted(slide, path, sub, fig.get("caption"), fig.get("source"), theme))

        if table:
            rect, _ = content_rect(slide, rl, prs)
            if bullets:
                rect = (rect[0], rect[1] + rect[3] * 0.45, rect[2], rect[3] * 0.55)
            entry["table"] = add_table(slide, rect, table, entry)

        if kind != "title":
            entry["page_number"] = add_page_number(slide, number, rl, prs)
        report["slides"].append(entry)

        for cont in entry.pop("_continuations", []):
            number += 1
            slide = prs.slides.add_slide(layout)
            centry = {
                "slide": number, "kind": kind, "continuation_of": entry["slide"],
                "layout_used": layout.name, "layout_selection": how,
                "placeholders_filled": [], "deviations": ["continuation slide"], "evidence": entry["evidence"],
            }
            set_title(slide, f"{spec.get('title', '')}（续）", centry, prs)
            body = body_placeholder(slide)
            tf = body.text_frame if body is not None else slide.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(7), Inches(5)).text_frame
            add_bullets(tf, cont, args.min_body_pt)
            centry["placeholders_filled"].append({"idx": 1 if body is not None else None, "role": "body", "inherited": body is not None})
            centry["page_number"] = add_page_number(slide, number, rl, prs)
            report["slides"].append(centry)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    prs.save(args.out)

    s = report["summary"]
    s["slides_out"] = len(report["slides"])
    s["layouts_used"] = sorted({e["layout_used"] for e in report["slides"]})
    s["slides_on_requested_or_named_layout"] = sum(1 for e in report["slides"] if e["layout_selection"] in ("requested_name", "name"))
    s["slides_fallback_layout"] = sum(1 for e in report["slides"] if e["layout_selection"] not in ("requested_name", "name"))
    s["slides_with_inherited_title"] = sum(1 for e in report["slides"] if e.get("title", {}).get("inherited"))
    s["continuation_slides"] = sum(1 for e in report["slides"] if "continuation_of" in e)
    s["deviations_total"] = sum(len(e["deviations"]) for e in report["slides"])
    with open(args.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": True, "out": args.out, **s}, ensure_ascii=False))


if __name__ == "__main__":
    main()
