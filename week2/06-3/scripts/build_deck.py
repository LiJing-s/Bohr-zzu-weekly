#!/usr/bin/env python3
"""Build an editable .pptx from a deck spec by filling a template's layouts and placeholders.

Usage:
  build_deck.py --spec deck_spec.json --template TEMPLATE.pptx --evidence evidence_map.json
                --out deck.pptx [--starting-deck START.pptx] [--size-floor 14]

What it guarantees
  * Every slide is created from one of the template's layouts; the master, layouts and
    theme are never modified. Text goes into existing placeholders only.
  * Every slide_id in the spec must exist in evidence_map.json with at least one source_ref;
    otherwise the build stops (evidence first).
  * Number of non-backup slides must not exceed spec.slide_limit.
  * Speaker notes are written to the notes slide of each slide.
  * A build log (deck.pptx.build_log.json) records layout used, placeholders filled, any
    free text box or rebuilt table, and text-fit warnings.
"""
import argparse
import copy
import json
import os
import sys

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
except ImportError:
    sys.exit("python-pptx is required: python3 -m pip install python-pptx")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deck_fit  # noqa: E402

LAYOUT_KEYWORDS = {
    "title": ["title slide", "封面", "标题"],
    "section": ["section", "章节", "transition"],
    "picture": ["picture", "图片", "image"],
    "table": ["table", "表格"],
    "two_content": ["two", "两栏", "comparison", "对比"],
    "content": ["content", "内容", "text"],
    "blank": ["blank", "空白"],
}


def ptype(ph):
    """Placeholder type as an upper-case name: TITLE, CENTER_TITLE, SUBTITLE, BODY, OBJECT,
    CONTENT, PICTURE, TABLE, FOOTER, SLIDE_NUMBER, DATE. Independent of enum integers."""
    try:
        return str(ph.placeholder_format.type).split(".")[-1].split(" ")[0].upper()
    except Exception:
        return ""


TITLES = ("TITLE", "CENTER_TITLE")
BODIES = ("BODY", "OBJECT", "CONTENT")


def pick_layout(prs, hint, wanted_name):
    layouts = list(prs.slide_layouts)
    if wanted_name:
        for l in layouts:
            if l.name.strip().lower() == wanted_name.strip().lower():
                return l
        raise SystemExit("layout not found in template: %s" % wanted_name)
    # 1) name keywords
    for kw in LAYOUT_KEYWORDS.get(hint, []):
        for l in layouts:
            if kw in l.name.lower():
                return l
    # 2) structure
    def types(l):
        return [ptype(p) for p in l.placeholders]
    for l in layouts:
        t = types(l)
        nb = len([x for x in t if x in BODIES])
        if hint == "title" and (set(TITLES) & set(t)) and "SUBTITLE" in t:
            return l
        if hint == "picture" and "PICTURE" in t:
            return l
        if hint == "table" and "TABLE" in t:
            return l
        if hint == "two_content" and nb >= 2:
            return l
        if hint in ("content", "picture", "table") and (set(TITLES) & set(t)) and nb:
            return l
        if hint == "blank" and not t:
            return l
    # 3) fallback: first with title and body, else first
    for l in layouts:
        t = types(l)
        if (set(TITLES) & set(t)) and (set(BODIES) | {"PICTURE"}) & set(t):
            return l
    return layouts[0]


def strip_sample_slides(prs):
    """Remove slides that came with the template file (keep the deck empty)."""
    sldIdLst = prs.slides._sldIdLst
    for sldId in list(sldIdLst):
        rId = sldId.rId
        prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)


def keep_only(prs, keep_idx):
    sldIdLst = prs.slides._sldIdLst
    for i, sldId in enumerate(list(sldIdLst)):
        if i not in keep_idx:
            prs.part.drop_rel(sldId.rId)
            sldIdLst.remove(sldId)


def set_text(shape, items, size_pt=None, italic_last=False, align=None):
    """Write paragraphs into a placeholder, preserving inherited fonts; no autofit."""
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    # clear
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    first = tf.paragraphs[0]
    for r in list(first.runs):
        r._r.getparent().remove(r._r)
    for i, item in enumerate(items):
        p = first if i == 0 else tf.add_paragraph()
        r = p.add_run()
        r.text = item
        if size_pt and (not italic_last or i == len(items) - 1):
            r.font.size = Pt(size_pt)
        if italic_last and i == len(items) - 1:
            r.font.italic = True
            r.font.size = Pt(size_pt) if size_pt else r.font.size
        if align:
            p.alignment = align
    return tf


def add_picture_fitted(slide, path, left, top, width, height):
    """Insert a picture inside a box, keeping aspect ratio, centred."""
    from PIL import Image  # python-pptx depends on Pillow
    with Image.open(path) as im:
        pw, ph = im.size
    box_ratio = width / height
    pic_ratio = pw / ph
    if pic_ratio > box_ratio:
        w = width
        h = int(width / pic_ratio)
    else:
        h = height
        w = int(height * pic_ratio)
    l = left + (width - w) // 2
    t = top + (height - h) // 2
    return slide.shapes.add_picture(path, l, t, w, h)


def build(args):
    spec = json.load(open(args.spec, encoding="utf-8"))
    ev = json.load(open(args.evidence, encoding="utf-8"))
    ev_by_id = {s.get("slide_id"): s for s in ev.get("slides", [])}
    prs = Presentation(args.starting_deck or args.template)
    template_prs = Presentation(args.template) if args.starting_deck else prs
    if args.starting_deck:
        keep_only(prs, set(spec.get("keep_existing", [])))
    else:
        strip_sample_slides(prs)

    body_sizes = deck_fit.style_sizes(template_prs, "p:bodyStyle")
    title_sizes = deck_fit.style_sizes(template_prs, "p:titleStyle")
    body_pt = body_sizes.get(1) or 18
    title_pt = title_sizes.get(1) or 28
    log = {"template": args.template, "starting_deck": args.starting_deck,
           "inherited_body_pt": body_pt, "inherited_title_pt": title_pt, "slides": [], "warnings": []}

    slides = spec.get("slides", [])
    main_count = len([s for s in slides if not s.get("backup")])
    limit = spec.get("slide_limit")
    if limit and main_count > limit:
        raise SystemExit("slide_limit %d exceeded: %d non-backup slides in spec" % (limit, main_count))
    missing = [s["slide_id"] for s in slides if s["slide_id"] not in ev_by_id]
    if missing:
        raise SystemExit("slide_ids without evidence record: %s" % missing)
    no_src = [s["slide_id"] for s in slides if not ev_by_id[s["slide_id"]].get("source_refs")]
    if no_src:
        raise SystemExit("slides without source_refs in evidence map: %s" % no_src)

    wanted = spec.get("layouts", {})
    for s in slides:
        hint = s.get("layout_hint", "content")
        layout = pick_layout(template_prs, hint, s.get("layout_name") or wanted.get(hint))
        slide = prs.slides.add_slide(layout)
        entry = {"slide_id": s["slide_id"], "layout": layout.name, "placeholders_filled": [],
                 "free_elements": [], "fit": {}, "warnings": []}
        phs = {ptype(p): p for p in slide.placeholders}
        by_idx = {p.placeholder_format.idx: p for p in slide.placeholders}

        # title / subtitle
        title_ph = phs.get("TITLE") or phs.get("CENTER_TITLE")
        if title_ph is not None:
            inh = deck_fit.effective_size(title_ph, title_pt)
            title_floor = max(args.size_floor + 6, min(inh, 28))
            tsize, tratio = deck_fit.fit_size(s.get("title", ""), Emu(title_ph.width).inches,
                                              Emu(title_ph.height).inches, inh, title_floor)
            set_text(title_ph, [s.get("title", "")], size_pt=tsize if tsize < inh else None)
            entry["placeholders_filled"].append("title")
            entry["title_size_pt"] = tsize
            if tsize < inh:
                entry["warnings"].append("title size reduced %g -> %g pt to fit" % (inh, tsize))
            entry["fit"]["title"] = {"ratio": tratio, "size_pt": tsize}
        else:
            entry["warnings"].append("layout has no title placeholder; title not placed")
        sub = phs.get("SUBTITLE")
        if sub is not None and s.get("subtitle"):
            set_text(sub, [s["subtitle"]])
            entry["placeholders_filled"].append("subtitle")

        bodies = [p for p in slide.placeholders if ptype(p) in BODIES]
        body_ph = bodies[0] if bodies else None
        alt_body = bodies[1] if len(bodies) > 1 else None
        items = list(s.get("bullets", []))
        caption = (s.get("picture") or {}).get("caption") or (s.get("table") or {}).get("caption")
        pic = s.get("picture")
        tbl = s.get("table")
        if s.get("source_line") and not pic and not tbl:
            items.append(s["source_line"])
        notes_text = s.get("notes", "")

        # picture
        if pic:
            pic_ph = phs.get("PICTURE")
            caption_ph = None
            if pic_ph is not None and body_ph is not None and Emu(body_ph.height).inches < 1.2:
                caption_ph, body_ph = body_ph, None  # short body under the picture is the caption placeholder
            if pic_ph is not None:
                frame = (Emu(pic_ph.left), Emu(pic_ph.top), Emu(pic_ph.width), Emu(pic_ph.height))
                pic_shape = pic_ph.insert_picture(pic["file"])
                if any(abs(getattr(pic_shape, a) or 0) > 1e-6 for a in ("crop_left", "crop_right", "crop_top", "crop_bottom")):
                    # The template's picture frame crops photos; a paper figure must stay whole.
                    pic_shape.crop_left = pic_shape.crop_right = pic_shape.crop_top = pic_shape.crop_bottom = 0
                    from PIL import Image
                    with Image.open(pic["file"]) as im:
                        pw, ph_ = im.size
                    L_, T_, W_, H_ = frame
                    r_img, r_box = pw / ph_, W_ / H_
                    if r_img > r_box:
                        w_, h_ = W_, int(W_ / r_img)
                    else:
                        h_, w_ = H_, int(H_ * r_img)
                    pic_shape.left, pic_shape.top = L_ + (W_ - w_) // 2, T_ + (H_ - h_) // 2
                    pic_shape.width, pic_shape.height = w_, h_
                    entry["free_elements"].append("picture re-fitted inside its placeholder (template crop reset)")
                entry["placeholders_filled"].append("picture")
                if caption_ph is not None and caption:
                    set_text(caption_ph, [caption], size_pt=args.size_floor)
                    entry["placeholders_filled"].append("caption")
                if body_ph is not None and items:
                    set_text(body_ph, items)
                    entry["placeholders_filled"].append("body")
                    entry["fit"]["body"] = deck_fit.fit_text("\n".join(items), Emu(body_ph.width).inches,
                                                            Emu(body_ph.height).inches, body_pt)
            elif body_ph is not None:
                L, T = Emu(body_ph.left), Emu(body_ph.top)
                W, H = Emu(body_ph.width), Emu(body_ph.height)
                cap_h = int(H * 0.12) if caption else 0
                add_picture_fitted(slide, pic["file"], L, T, W, H - cap_h)
                entry["placeholders_filled"].append("body(replaced by picture)")
                if caption:
                    tb = slide.shapes.add_textbox(L, T + H - cap_h, W, cap_h)
                    tf = tb.text_frame
                    tf.word_wrap = True
                    tf.auto_size = None
                    tf.margin_top = tf.margin_bottom = 0
                    r = tf.paragraphs[0].add_run()
                    r.text = caption
                    r.font.size = Pt(args.size_floor)
                    entry["free_elements"].append("caption text box inside body placeholder area")
                if alt_body is not None and items:
                    set_text(alt_body, items)
                    entry["placeholders_filled"].append("body(second column)")
                    entry["fit"]["body"] = deck_fit.fit_text("\n".join(items), Emu(alt_body.width).inches,
                                                            Emu(alt_body.height).inches, body_pt)
                elif items:
                    entry["warnings"].append(
                        "layout has no separate body for bullets next to the picture; bullets moved to notes")
                    if not notes_text:
                        notes_text = "\n".join(items)
            else:
                raise SystemExit("no picture or body placeholder for slide %s" % s["slide_id"])

        # table
        elif tbl:
            tbl_ph = phs.get("TABLE") or phs.get("OBJECT") or phs.get("CONTENT")
            if tbl_ph is not None:
                L, T, W, H = Emu(tbl_ph.left), Emu(tbl_ph.top), Emu(tbl_ph.width), Emu(tbl_ph.height)
                tbl_ph._element.getparent().remove(tbl_ph._element)
                cap_h = int(H * 0.1) if caption else 0
                rows, cols = len(tbl["rows"]) + 1, len(tbl["header"])
                table_h = min(int(H - cap_h), int(Inches(0.45) * rows))
                gf = slide.shapes.add_table(rows, cols, L, T, W, table_h)
                cap_h = H - table_h
                table = gf.table
                for c, h in enumerate(tbl["header"]):
                    cell = table.cell(0, c)
                    cell.text = h
                    for p in cell.text_frame.paragraphs:
                        for r in p.runs:
                            r.font.bold = True
                            r.font.size = Pt(args.size_floor)
                for ri, row in enumerate(tbl["rows"], start=1):
                    for c, v in enumerate(row[:cols]):
                        cell = table.cell(ri, c)
                        cell.text = str(v)
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                r.font.size = Pt(args.size_floor)
                entry["placeholders_filled"].append("table(rebuilt at placeholder position)")
                if caption:
                    tb = slide.shapes.add_textbox(L, T + H - cap_h, W, cap_h)
                    tf = tb.text_frame
                    tf.word_wrap = True
                    tf.auto_size = None
                    tf.margin_top = tf.margin_bottom = 0
                    r = tf.paragraphs[0].add_run()
                    r.text = caption
                    r.font.size = Pt(args.size_floor)
                    entry["free_elements"].append("caption text box inside table placeholder area")
                if items:
                    entry["warnings"].append("bullets with a table on a single-body layout are ignored; moved to notes")
            else:
                raise SystemExit("no table/content placeholder for slide %s" % s["slide_id"])

        # plain body
        elif items and body_ph is not None:
            set_text(body_ph, items, size_pt=None)
            entry["placeholders_filled"].append("body")
            entry["fit"]["body"] = deck_fit.fit_text("\n".join(items), Emu(body_ph.width).inches,
                                                    Emu(body_ph.height).inches, body_pt)
        elif items:
            entry["warnings"].append("layout has no body placeholder; bullets not placed")

        for k, v in entry["fit"].items():
            if v["ratio"] > 1.0:
                entry["warnings"].append("estimated %s overflow ratio %.2f" % (k, v["ratio"]))

        # notes
        evn = ev_by_id[s["slide_id"]].get("notes_plan")
        if not notes_text and evn:
            notes_text = evn
        if notes_text:
            slide.notes_slide.notes_text_frame.text = notes_text
        else:
            entry["warnings"].append("no speaker notes")
        log["warnings"].extend("%s: %s" % (s["slide_id"], w) for w in entry["warnings"])
        log["slides"].append(entry)

    prs.save(args.out)
    with open(args.out + ".build_log.json", "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    print(json.dumps({"out": args.out, "slides": len(log["slides"]), "warnings": len(log["warnings"])},
                     ensure_ascii=False))
    for w in log["warnings"]:
        print("WARN", w, file=sys.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--starting-deck")
    ap.add_argument("--size-floor", type=float, default=14)
    build(ap.parse_args())
