#!/usr/bin/env python3
"""Stage 3 - Build the editable deck from plan.json.

New mode : start from the case template (master/layouts untouched) or the default
           python-pptx template when the case gives none, add one slide per plan
           entry, fill ONLY existing placeholders, add the figure crop / native
           chart / table, speaker notes and a source line per slide.
Edit mode: open the starting deck, apply keep/replace/delete/insert operations,
           never touch slides marked keep, write a per-page diff.

The script never invents content: every string on a slide comes from plan.json.
Usage:
  python3 build_deck.py --plan /app/work/plan.json --out /app/work/v1/deck.pptx
                        [--template /input/template.pptx] [--base-deck /input/start.pptx]
                        [--work /app/work]
"""
import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys

IN = 914400
MIN_BODY_PT = 12
MAX_BODY_PT = 24
ROLES = {"title", "section", "background", "gap", "question", "method_overview", "method_detail",
         "setup", "result", "discussion", "limitation", "conclusion", "references", "other"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_plan(path):
    with open(path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    errors = []
    if not isinstance(plan, dict) or "slides" not in plan or not isinstance(plan["slides"], list):
        errors.append("plan must be an object with a non-empty 'slides' list")
        return plan, errors
    for i, s in enumerate(plan["slides"]):
        p = f"slides[{i}]"
        for k in ("id", "role", "title", "notes", "sources"):
            if k not in s:
                errors.append(f"{p}: missing '{k}'")
        if s.get("role") not in ROLES:
            errors.append(f"{p}: role '{s.get('role')}' not in {sorted(ROLES)}")
        if not isinstance(s.get("sources", []), list):
            errors.append(f"{p}: 'sources' must be a list")
    return plan, errors


def text_width_in(text, font_pt):
    cjk = sum(1 for ch in text if ord(ch) > 0x2E80)
    latin = len(text) - cjk
    total = max(1, cjk + latin)
    char_w = ((latin * 0.52 + cjk * 1.0) / total) * font_pt / 72.0
    return char_w


def est_height_in(texts, width_in, font_pt, para_gap_pt=6):
    height = 0.0
    for t in texts:
        cw = text_width_in(t, font_pt)
        per_line = max(1, int(width_in / cw))
        lines = max(1, math.ceil(len(t) / per_line))
        height += lines * font_pt * 1.25 / 72.0 + para_gap_pt / 72.0
    return height


def inherited_size_pt(prs, ph):
    try:
        if ph.placeholder_format.type in (13, 3):  # title / center title
            style = prs.slide_masters[0]._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}txStyles/{http://schemas.openxmlformats.org/presentationml/2006/main}titleStyle")
        else:
            style = prs.slide_masters[0]._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}txStyles/{http://schemas.openxmlformats.org/presentationml/2006/main}otherStyle")
        if style is not None:
            sz = style.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}lvl1pPr/{http://schemas.openxmlformats.org/drawingml/2006/main}defRPr")
            if sz is not None and sz.get("sz"):
                return int(sz.get("sz")) / 100.0
    except Exception:
        pass
    return 18.0


def set_paragraph_text(p, text):
    """Replace text while keeping the paragraph's own run formatting."""
    runs = p.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        p.text = text


def clone_paragraph(tf, model_p, text):
    new_p = copy.deepcopy(model_p._p)
    tf._txBody.append(new_p)
    from pptx.text.text import _Paragraph
    para = _Paragraph(new_p, tf)
    set_paragraph_text(para, text)
    return para


def fill_text_frame(tf, lines, prs, ph, width_in, height_in, report, label):
    """Write bullet lines into a text frame, keeping template formatting; shrink font if needed."""
    base_pt = inherited_size_pt(prs, ph)
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    first = tf.paragraphs[0]
    set_paragraph_text(first, lines[0] if lines else "")
    for ln in lines[1:]:
        clone_paragraph(tf, first, ln)
    tf.word_wrap = True
    # try to inherit an explicit size from the template's first run
    explicit = None
    for r in first.runs:
        if r.font.size is not None:
            explicit = r.font.size.pt
            break
    pt = explicit or base_pt
    pt = max(MIN_BODY_PT, min(MAX_BODY_PT, pt))
    while est_height_in(lines, width_in, pt) > height_in and pt > MIN_BODY_PT:
        pt -= 2
    overflow = est_height_in(lines, width_in, pt) > height_in
    if pt != (explicit or base_pt):
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = __import__("pptx.util", fromlist=["Pt"]).Pt(pt)
    report[label + "_font_pt"] = pt
    report[label + "_overflow_risk"] = bool(overflow)
    return pt


def ph_type(ph):
    return int(ph.placeholder_format.type)


def pick_layout(prs, s):
    layouts = list(prs.slide_layouts)
    names = [l.name.lower() for l in layouts]

    def find(*keys, need_body=True):
        for i, n in enumerate(names):
            if all(k in n for k in keys):
                types = [ph_type(p) for p in layouts[i].placeholders]
                has_title = 13 in types or 3 in types
                has_body = any(t in (2, 7, 4) for t in types)
                if has_title and (has_body or not need_body):
                    return layouts[i]
        return None

    hint = (s.get("layout_hint") or "").lower()
    role = s.get("role", "")
    has_visual = s.get("visual") is not None
    if role == "title" or hint == "title":
        return find("title slide") or find("title", need_body=True) or (layouts[0] if layouts else None)
    if role == "section" or hint == "section":
        return find("section") or find("title only", need_body=False) or find("title and content") or (layouts[1] if len(layouts) > 1 else layouts[0])
    if has_visual or hint in ("two_content", "two content", "picture"):
        return (find("two content") or find("content with caption") or find("picture with caption")
                or find("comparison") or find("title and content") or find("title") or (layouts[1] if len(layouts) > 1 else layouts[0]))
    return (find("title and content") or find("content") or find("title") or (layouts[1] if len(layouts) > 1 else layouts[0]))


def add_textbox(slide, left, top, width, height, text, pt=11, italic=False):
    from pptx.util import Inches, Pt
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.text = text
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = Pt(pt)
            r.font.italic = italic
    return tb


def source_line_text(s):
    parts = []
    for src in s.get("sources", [])[:3]:
        loc = src.get("locator") or ""
        pg = src.get("page")
        parts.append((f"p.{pg}, " if pg else "") + loc if loc else (f"p.{pg}" if pg else ""))
    parts = [p for p in parts if p]
    return ("Source: " + " · ".join(parts)) if parts else ""


def add_visual(slide, s, prs, body_ph, work, rep):
    from pptx.util import Inches, Pt
    from pptx.enum.shapes import PP_PLACEHOLDER
    v = s.get("visual")
    if not v:
        return
    W, H = prs.slide_width / IN, prs.slide_height / IN
    title_bottom = 1.3
    if slide.shapes.title is not None:
        title_bottom = slide.shapes.title.top / IN + slide.shapes.title.height / IN + 0.05
    area_top = title_bottom
    area_bottom = H - 0.55
    vtype = v.get("type")
    rep["visual_type"] = vtype
    if vtype == "figure":
        img = v.get("image")
        path = img if os.path.isabs(img or "") else os.path.join(work, img or "")
        if not img or not os.path.isfile(path):
            rep["visual_status"] = "missing_image"
            rep["visual_note"] = f"{v.get('ref')}: no crop available; no placeholder inserted"
            return
        second = None
        if body_ph is not None:
            for ph in slide.placeholders:
                if ph is not body_ph and ph_type(ph) in (2, 7, 18) and ph != slide.shapes.title:
                    second = ph
                    break
        if second is not None:
            try:
                second.insert_picture(path)
                rep["visual_status"] = "figure_in_placeholder"
            except Exception:
                second = None
        if second is None:
            if body_ph is not None:
                body_ph.width = Inches(max(2.0, W * 0.46))
            left = W * 0.52
            width = W * 0.45
            pic = slide.shapes.add_picture(path, Inches(left), Inches(area_top), width=Inches(width))
            if pic.height / IN > (area_bottom - area_top - 0.35):
                ratio = (area_bottom - area_top - 0.35) / (pic.height / IN)
                pic.height = Inches(pic.height / IN * ratio)
                pic.width = Inches(pic.width / IN * ratio)
            rep["visual_status"] = "figure_right"
        cap = v.get("caption") or v.get("ref") or ""
        ref = v.get("ref") or ""
        src = v.get("source", {}) or {}
        caption = f"{ref + '. ' if ref else ''}{cap}" if cap else ""
        if src.get("page"):
            caption += f" (paper p.{src['page']})"
        if caption:
            pics = [sh for sh in slide.shapes if sh.shape_type == 13]
            if pics:
                p = pics[-1]
                add_textbox(slide, p.left / IN, p.top / IN + p.height / IN + 0.03, p.width / IN, 0.5, caption, pt=10, italic=True)
        return
    # chart / table occupy the right side or a second placeholder
    if body_ph is not None:
        body_ph.width = Inches(max(2.0, W * 0.46))
    left, top, width = W * 0.52, area_top, W * 0.45
    height = max(1.5, area_bottom - area_top - 0.6)
    src = v.get("source", {}) or {}
    if vtype == "chart":
        try:
            from pptx.chart.data import CategoryChartData
            from pptx.enum.chart import XL_CHART_TYPE
            cd = CategoryChartData()
            cd.categories = [str(c) for c in v.get("categories", [])]
            for ser in v.get("series", []):
                cd.add_series(str(ser.get("name", "")), [float(x) if x is not None else None for x in ser.get("values", [])])
            ctype = XL_CHART_TYPE.LINE_MARKERS if v.get("chart") == "line" else XL_CHART_TYPE.COLUMN_CLUSTERED
            gf = slide.shapes.add_chart(ctype, Inches(left), Inches(top), Inches(width), Inches(height), cd)
            ch = gf.chart
            ch.has_legend = len(v.get("series", [])) > 1
            ch.font.size = Pt(11)
            rep["visual_status"] = "native_chart"
        except Exception as e:
            rep["visual_status"] = "chart_failed"
            rep["visual_note"] = f"{type(e).__name__}: {e}"
            return
    elif vtype == "table":
        try:
            header = [str(h) for h in v.get("header", [])]
            rows = v.get("rows", [])
            cols = max(1, len(header))
            gf = slide.shapes.add_table(len(rows) + 1, cols, Inches(left), Inches(top), Inches(width), Inches(min(height, 0.35 * (len(rows) + 1))))
            tbl = gf.table
            for j, h in enumerate(header[:cols]):
                c = tbl.cell(0, j)
                c.text = h
                for p in c.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(10)
                        r.font.bold = True
            for i, row in enumerate(rows, start=1):
                for j, val in enumerate(row[:cols]):
                    c = tbl.cell(i, j)
                    c.text = str(val)
                    for p in c.text_frame.paragraphs:
                        for r in p.runs:
                            r.font.size = Pt(10)
            rep["visual_status"] = "table"
        except Exception as e:
            rep["visual_status"] = "table_failed"
            rep["visual_note"] = f"{type(e).__name__}: {e}"
            return
    else:
        rep["visual_status"] = "unknown_type"
        return
    cap = v.get("caption") or ""
    if src.get("page") or src.get("locator"):
        cap = (cap + " " if cap else "") + f"(paper p.{src.get('page')}, {src.get('locator')})"
    if cap:
        add_textbox(slide, left, top + height + 0.03, width, 0.5, cap, pt=10, italic=True)


def fill_new_slide(prs, s, deck, work, rep):
    layout = pick_layout(prs, s)
    slide = prs.slides.add_slide(layout)
    rep["layout"] = layout.name if layout is not None else None
    role = s.get("role")
    bullets = [b for b in (s.get("bullets") or []) if isinstance(b, str) and b.strip()]
    lines = bullets if role != "title" else ([deck.get("subtitle")] if deck.get("subtitle") else [])
    title_ph = None
    body_ph = None
    for ph in slide.placeholders:
        t = ph_type(ph)
        if t in (13, 3) and title_ph is None:
            title_ph = ph
        elif t in (2, 7, 4) and body_ph is None:
            body_ph = ph
    if title_ph is None and slide.shapes.title is not None:
        title_ph = slide.shapes.title
    title_text = deck.get("title") if role == "title" else s.get("title", "")
    if title_ph is not None:
        tf = title_ph.text_frame
        set_paragraph_text(tf.paragraphs[0], title_text)
        for p in list(tf.paragraphs)[1:]:
            p._p.getparent().remove(p._p)
        tf.word_wrap = True
        pt = max(MIN_BODY_PT, min(44, inherited_size_pt(prs, title_ph)))
        while est_height_in([title_text], title_ph.width / IN, pt) > title_ph.height / IN and pt > 18:
            pt -= 2
        rep["title_font_pt"] = pt
        rep["title_overflow_risk"] = est_height_in([title_text], title_ph.width / IN, pt) > title_ph.height / IN
        if pt != inherited_size_pt(prs, title_ph):
            from pptx.util import Pt
            for p in tf.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(pt)
    else:
        add_textbox(slide, 0.5, 0.35, prs.slide_width / IN - 1.0, 0.9, title_text, pt=28)
        rep["title_in_textbox"] = True
    if body_ph is not None and lines:
        fill_text_frame(body_ph.text_frame, lines, prs, body_ph, body_ph.width / IN, body_ph.height / IN, rep, "body")
    elif lines:
        top = 1.35
        tb_h = prs.slide_height / IN - top - 0.7
        tb = add_textbox(slide, 0.6, top, prs.slide_width / IN - 1.2, tb_h, lines[0], pt=18)
        for ln in lines[1:]:
            p = tb.text_frame.add_paragraph()
            p.text = ln
            from pptx.util import Pt
            for r in p.runs:
                r.font.size = Pt(18)
        rep["body_in_textbox"] = True
    if s.get("visual"):
        add_visual(slide, s, prs, body_ph, work, rep)
    src_line = source_line_text(s)
    if src_line and role != "title":
        add_textbox(slide, 0.45, prs.slide_height / IN - 0.45, prs.slide_width / IN - 0.9, 0.35, src_line, pt=9)
    write_notes(slide, s)
    return slide


def write_notes(slide, s):
    notes = s.get("notes") or ""
    ev = []
    for src in s.get("sources", []):
        q = (src.get("quote") or "").strip()
        loc = src.get("locator") or ""
        pg = src.get("page")
        ev.append(f"- p.{pg} {loc}".strip() + (f': "{q[:220]}"' if q else ""))
    text = notes
    if ev:
        text += ("\n\nEvidence:\n" if text else "Evidence:\n") + "\n".join(ev)
    if s.get("uncertainty"):
        text += "\n\nUncertainty:\n- " + "\n- ".join(s["uncertainty"])
    slide.notes_slide.notes_text_frame.text = text


def slide_texts(slide):
    out = {}
    if slide.shapes.title is not None and slide.shapes.title.has_text_frame:
        out["title"] = slide.shapes.title.text_frame.text.strip()
    bodies = []
    for sh in slide.shapes:
        if sh.has_text_frame and sh != slide.shapes.title and sh.text_frame.text.strip():
            if sh.is_placeholder and ph_type(sh) in (2, 7, 4):
                bodies.append(sh.text_frame.text.strip())
    out["body"] = "\n".join(bodies)
    return out


def edit_deck(prs, plan, work, report):
    base = list(prs.slides)
    before = [slide_texts(s) for s in base]
    ops = []
    for i, s in enumerate(plan["slides"]):
        op = (s.get("op") or "keep").lower()
        tgt = s.get("target")
        ops.append((op, tgt, s))
    errors = []
    for op, tgt, s in ops:
        if op in ("replace", "delete") and not (isinstance(tgt, int) and 1 <= tgt <= len(base)):
            errors.append(f"slide {s.get('id')}: op={op} needs integer target in 1..{len(base)}, got {tgt}")
        if op in ("insert_before", "insert_after") and not (isinstance(tgt, int) and 1 <= tgt <= len(base)):
            errors.append(f"slide {s.get('id')}: op={op} needs integer target in 1..{len(base)}, got {tgt}")
    if errors:
        return errors
    # 1) replace content in place, keep formatting
    for op, tgt, s in ops:
        if op != "replace":
            continue
        slide = base[tgt - 1]
        rep = {"id": s.get("id"), "op": "replace", "target": tgt}
        title_ph = slide.shapes.title
        if title_ph is not None and s.get("title"):
            set_paragraph_text(title_ph.text_frame.paragraphs[0], s["title"])
        body_ph = None
        for ph in slide.placeholders:
            if ph_type(ph) in (2, 7) and ph != title_ph:
                body_ph = ph
                break
        lines = [b for b in (s.get("bullets") or []) if isinstance(b, str)]
        if body_ph is None:
            for sh in slide.shapes:
                if sh.has_text_frame and sh != title_ph and sh.text_frame.text.strip() and not sh.is_placeholder:
                    body_ph = sh
                    break
        if body_ph is not None and lines:
            fill_text_frame(body_ph.text_frame, lines, prs, body_ph, body_ph.width / IN, body_ph.height / IN, rep, "body")
        if s.get("visual"):
            add_visual(slide, s, prs, body_ph, work, rep)
        write_notes(slide, s)
        report["slides"].append(rep)
    # 2) compute the final order from original indices, inserting new slides where planned
    sldIdLst = prs.slides._sldIdLst
    ids_old = list(sldIdLst)
    deletes = {tgt for op, tgt, _ in ops if op == "delete"}
    order = [("old", i) for i in range(len(base)) if (i + 1) not in deletes]
    inserts_at = {}
    for op, tgt, s in ops:
        if op not in ("insert_before", "insert_after"):
            continue
        rep = {"id": s.get("id"), "op": op, "target": tgt}
        fill_new_slide(prs, s, plan.get("deck", {}), work, rep)
        report["slides"].append(rep)
        new_id = list(sldIdLst)[-1]
        sldIdLst.remove(new_id)
        # position among surviving originals relative to the original target index
        surviving = [i for (k, i) in order if k == "old"]
        if op == "insert_before":
            before_count = sum(1 for i in surviving if i < tgt - 1)
        else:
            before_count = sum(1 for i in surviving if i < tgt - 1 or (i == tgt - 1 and (tgt - 1) not in deletes))
        key = (op, tgt)
        pos = before_count + inserts_at.get(key, 0)
        inserts_at[key] = inserts_at.get(key, 0) + 1
        order.insert(pos, ("new", new_id))
    for op, tgt, s in ops:
        if op == "delete":
            report["slides"].append({"id": s.get("id"), "op": "delete", "target": tgt})
    # 3) rebuild the id list in the computed order (keeps every kept slide untouched)
    for el in list(sldIdLst):
        sldIdLst.remove(el)
    for kind, ref in order:
        sldIdLst.append(ids_old[ref] if kind == "old" else ref)
    # diff aligned to original page numbers (inserts/deletes do not shift the rows)
    after = [slide_texts(s) for s in prs.slides]
    diff = ["# Page diff (base deck -> edited deck)", "",
            "| base page | edited page | op | base title | edited title | bullets changed |", "|---|---|---|---|---|---|"]
    changed = 0
    new_pos = {ref: i for i, (k, ref) in enumerate(order) if k == "new"}
    old_pos = {ref: i for i, (k, ref) in enumerate(order) if k == "old"}
    ops_by_target = {}
    for op, tgt, s_ in ops:
        ops_by_target.setdefault(tgt, []).append((op, s_))
    for i in range(len(base)):
        tgt = i + 1
        if tgt in deletes:
            diff.append(f"| {tgt} | - | deleted | {before[i].get('title', '')[:60]} | | |")
            continue
        a = after[old_pos[i]]
        b = before[i]
        op = "kept" if b == a else "replaced"
        changed += op == "replaced"
        diff.append(f"| {tgt} | {old_pos[i] + 1} | {op} | {b.get('title', '')[:60]} | {a.get('title', '')[:60]} | {'yes' if b.get('body') != a.get('body') else 'no'} |")
    # inserted rows: find their new id via creation order
    new_ids = [ref for (k, ref) in order if k == "new"]
    for (op, tgt, s_), nid in zip([(o, t, x) for o, t, x in ops if o in ("insert_before", "insert_after")], new_ids):
        pos = new_pos.get(nid)
        if pos is None:
            continue
        diff.append(f"| - | {pos + 1} | inserted ({op}, after base page {tgt if op == 'insert_after' else tgt - 1}) | | {after[pos].get('title', '')[:60]} | new |")
    report["page_diff_changed"] = changed
    with open(os.path.join(work, "page_diff.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(diff) + "\n")
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--template")
    ap.add_argument("--base-deck")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    plan, errors = load_plan(args.plan)
    if errors:
        print(json.dumps({"status": "invalid_plan", "errors": errors}, ensure_ascii=False, indent=2))
        return 2
    deck = plan.get("deck", {})
    template = args.template or deck.get("template")
    base_deck = args.base_deck or deck.get("base_deck")
    mode = "edit" if base_deck else "new"

    from pptx import Presentation
    if mode == "edit" and os.path.isfile(base_deck):
        prs = Presentation(base_deck)
    else:
        prs = Presentation(template) if template and os.path.isfile(template) else Presentation()
        if mode == "edit":
            mode = "new"
            errors.append(f"base deck {base_deck} not found; built a new deck instead")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    report = {"status": "ok", "mode": mode, "plan": args.plan, "template": template if template and os.path.isfile(template) else None,
              "base_deck": base_deck if mode == "edit" else None, "slides": [], "issues": list(errors)}
    target = deck.get("slide_count_target")
    if mode == "new":
        if len(plan["slides"]) > 60:
            report["issues"].append(f"{len(plan['slides'])} slides planned; trimming is recommended")
        for s in plan["slides"]:
            rep = {"id": s.get("id"), "role": s.get("role")}
            fill_new_slide(prs, s, deck, args.work, rep)
            report["slides"].append(rep)
    else:
        errs = edit_deck(prs, plan, args.work, report)
        if errs:
            print(json.dumps({"status": "invalid_edit_plan", "errors": errs}, ensure_ascii=False, indent=2))
            return 2
    if isinstance(target, int) and len(prs.slides) != target:
        report["issues"].append(f"deck has {len(prs.slides)} slides, case target is {target}")
    for r in report["slides"]:
        if r.get("body_overflow_risk") or r.get("title_overflow_risk"):
            report["issues"].append(f"slide {r.get('id')}: text may overflow (body={r.get('body_overflow_risk')}, title={r.get('title_overflow_risk')})")
        if r.get("visual_status") in ("missing_image", "chart_failed", "table_failed", "unknown_type"):
            report["issues"].append(f"slide {r.get('id')}: visual {r.get('visual_status')} {r.get('visual_note', '')}")
    prs.save(args.out)
    report["out"] = args.out
    report["slide_count"] = len(prs.slides)
    report["sha256"] = sha256(args.out)
    with open(os.path.join(os.path.dirname(os.path.abspath(args.out)), "build_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: report[k] for k in ("status", "mode", "slide_count", "issues", "sha256")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
