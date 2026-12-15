#!/usr/bin/env python3
"""pg_build.py - realise the page-level spec (pages.json) as an editable .pptx.

New mode : start from the case template (or the default template), add one
           slide per spec page, write ONLY into the layout's own placeholders,
           insert the figure crop / native chart / table, speaker notes with
           the evidence list, and a small source line.
Edit mode: open the starting deck and apply per-page ops
           (keep | replace | delete | insert_before | insert_after); pages
           marked keep are not touched. Writes page_diff.md.

Writes build_log.json next to the deck: which spec page became which slide,
which layout was used, font sizes, overflow estimates, visual status, issues.

usage: pg_build.py --spec /app/work/pages.json --out /app/work/v1/deck.pptx [--work /app/work]
"""
import argparse
import copy
import hashlib
import json
import math
import os
import sys

IN = 914400
MIN_PT, MAX_PT = 12, 24


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def text_width_in(text, pt):
    cjk = sum(1 for ch in text if ord(ch) > 0x2E80)
    latin = len(text) - cjk
    return ((latin * 0.52 + cjk) / max(1, len(text))) * pt / 72.0


def height_in(lines, width_in, pt):
    h = 0.0
    for t in lines:
        per_line = max(1, int(width_in / text_width_in(t, pt)))
        h += math.ceil(len(t) / per_line) * pt * 1.25 / 72.0 + 0.08
    return h


def ptype(ph):
    return int(ph.placeholder_format.type)


def theme_body_pt(prs, ph):
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main",
          "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
    style = "titleStyle" if ptype(ph) in (1, 3) else "otherStyle"
    try:
        el = prs.slide_masters[0]._element.find(f".//p:txStyles/p:{style}/a:lvl1pPr/a:defRPr", ns)
        if el is not None and el.get("sz"):
            return int(el.get("sz")) / 100.0
    except Exception:
        pass
    return 18.0


def set_text(paragraph, text):
    runs = paragraph.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        paragraph.text = text


def clone_with_text(tf, model_para, text):
    el = copy.deepcopy(model_para._p)
    tf._txBody.append(el)
    from pptx.text.text import _Paragraph
    p = _Paragraph(el, tf)
    set_text(p, text)
    return p


def fit_body(tf, lines, prs, ph, log, key):
    from pptx.util import Pt
    paras = list(tf.paragraphs)
    for p in paras[1:]:
        p._p.getparent().remove(p._p)
    set_text(paras[0], lines[0] if lines else "")
    for ln in lines[1:]:
        clone_with_text(tf, paras[0], ln)
    tf.word_wrap = True
    explicit = next((r.font.size.pt for r in paras[0].runs if r.font.size is not None), None)
    pt = max(MIN_PT, min(MAX_PT, explicit or theme_body_pt(prs, ph)))
    while height_in(lines, ph.width / IN, pt) > ph.height / IN and pt > MIN_PT:
        pt -= 2
    if pt != (explicit or theme_body_pt(prs, ph)):
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = Pt(pt)
    log[key + "_pt"] = pt
    log[key + "_overflow"] = height_in(lines, ph.width / IN, pt) > ph.height / IN


def choose_layout(prs, page):
    layouts = list(prs.slide_layouts)
    names = [l.name.lower() for l in layouts]

    def find(*keys, body=True):
        for i, n in enumerate(names):
            if all(k in n for k in keys):
                types = [ptype(p) for p in layouts[i].placeholders]
                if (1 in types or 3 in types) and (any(t in (2, 7, 4) for t in types) or not body):
                    return layouts[i]
        return None

    def by_composition(min_bodies, max_bodies=9):
        for lay in layouts:
            types = [ptype(p) for p in lay.placeholders]
            if (1 in types or 3 in types) and min_bodies <= sum(1 for t in types if t in (2, 7)) <= max_bodies:
                return lay
        return None

    want = (page.get("layout") or ("visual" if page.get("visual") else "text")).lower()
    if want == "title":
        return find("title slide") or find("title") or by_composition(1) or layouts[0]
    if want == "section":
        return find("section") or find("title only", body=False) or by_composition(0, 0) or find("title and content") or by_composition(1) or layouts[min(1, len(layouts) - 1)]
    if want == "blank":
        return find("blank", body=False) or layouts[0]
    if want == "visual":
        return (find("two content") or find("content with caption") or find("picture") or find("comparison")
                or by_composition(2) or find("title and content") or by_composition(1) or find("title") or layouts[min(1, len(layouts) - 1)])
    return find("title and content") or find("content") or by_composition(1, 1) or by_composition(1) or find("title") or layouts[min(1, len(layouts) - 1)]


def textbox(slide, x, y, w, h, text, pt, italic=False):
    from pptx.util import Inches, Pt
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.text_frame.word_wrap = True
    tb.text_frame.text = text
    for p in tb.text_frame.paragraphs:
        for r in p.runs:
            r.font.size = Pt(pt)
            r.font.italic = italic
    return tb


def place_visual(slide, page, prs, body, work, log):
    from pptx.util import Inches, Pt
    v = page.get("visual") or {}
    kind = v.get("kind")
    if not kind:
        return
    W, H = prs.slide_width / IN, prs.slide_height / IN
    top = 1.35
    if slide.shapes.title is not None:
        top = min(H - 1.5, slide.shapes.title.top / IN + slide.shapes.title.height / IN + 0.05)
    bottom = H - 0.6
    log["visual_kind"] = kind
    if body is not None:
        body.width = Inches(max(2.0, W * 0.46))
    x, w = W * 0.52, W * 0.45
    h = max(1.5, bottom - top - 0.5)
    if kind == "figure":
        path = v.get("file") or ""
        path = path if os.path.isabs(path) else os.path.join(work, path)
        if not v.get("file") or not os.path.isfile(path):
            log["visual_status"] = "missing_file"
            return
        pic = slide.shapes.add_picture(path, Inches(x), Inches(top), width=Inches(w))
        if pic.height / IN > h:
            k = h / (pic.height / IN)
            pic.height, pic.width = Inches(pic.height / IN * k), Inches(pic.width / IN * k)
        log["visual_status"] = "figure"
    elif kind == "chart":
        try:
            from pptx.chart.data import CategoryChartData
            from pptx.enum.chart import XL_CHART_TYPE
            cd = CategoryChartData()
            cd.categories = [str(c) for c in v.get("categories", [])]
            for s in v.get("series", []):
                cd.add_series(str(s.get("name", "series")), [None if x is None else float(x) for x in s.get("values", [])])
            gf = slide.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS if v.get("style") == "line" else XL_CHART_TYPE.COLUMN_CLUSTERED,
                                        Inches(x), Inches(top), Inches(w), Inches(h), cd)
            gf.chart.has_legend = len(v.get("series", [])) > 1
            gf.chart.font.size = Pt(11)
            log["visual_status"] = "chart"
        except Exception as e:
            log["visual_status"] = "chart_failed"
            log["visual_error"] = f"{type(e).__name__}: {e}"
            return
    elif kind == "table":
        try:
            header, rows = [str(c) for c in v.get("header", [])], v.get("rows", [])
            cols = max(1, len(header))
            gf = slide.shapes.add_table(len(rows) + 1, cols, Inches(x), Inches(top), Inches(w), Inches(min(h, 0.32 * (len(rows) + 1))))
            for j, htxt in enumerate(header[:cols]):
                gf.table.cell(0, j).text = htxt
            for i, row in enumerate(rows, 1):
                for j, val in enumerate(row[:cols]):
                    gf.table.cell(i, j).text = str(val)
            for r in gf.table.rows:
                for c in r.cells:
                    for p in c.text_frame.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(10)
            log["visual_status"] = "table"
        except Exception as e:
            log["visual_status"] = "table_failed"
            log["visual_error"] = f"{type(e).__name__}: {e}"
            return
    else:
        log["visual_status"] = "unknown_kind"
        return
    cap = v.get("caption") or ""
    src = page.get("evidence") or []
    if src and src[0].get("page"):
        cap = (cap + " " if cap else "") + f"(paper p.{src[0]['page']})"
    if cap:
        last = slide.shapes[-1]
        textbox(slide, last.left / IN, min(bottom, last.top / IN + last.height / IN + 0.03), last.width / IN, 0.5, cap, 10, italic=True)


def source_text(page):
    parts = []
    for e in page.get("evidence", [])[:3]:
        loc = e.get("locator") or ""
        parts.append((f"p.{e['page']}" if e.get("page") else "") + (f" {loc}" if loc else ""))
    return "Source: " + " · ".join(p for p in parts if p) if parts else ""


def write_notes(slide, page):
    lines = [page.get("notes") or ""]
    ev = page.get("evidence") or []
    if ev:
        lines.append("Evidence:")
        lines += [f"- p.{e.get('page')} {e.get('locator', '')}".strip() + (f': "{str(e.get("quote", ""))[:220]}"' if e.get("quote") else "") for e in ev]
    if page.get("uncertainty"):
        lines.append("Uncertainty:\n- " + "\n- ".join(page["uncertainty"]))
    slide.notes_slide.notes_text_frame.text = "\n".join(lines)


def new_slide(prs, page, deck, work, log):
    layout = choose_layout(prs, page)
    slide = prs.slides.add_slide(layout)
    log["layout"] = layout.name
    title_ph, body_ph = None, None
    for ph in slide.placeholders:
        t = ptype(ph)
        if t in (1, 3) and title_ph is None:
            title_ph = ph
        elif t in (2, 7, 4) and body_ph is None:
            body_ph = ph
    claim = deck.get("title") if page.get("role") == "title" else page.get("claim", "")
    if title_ph is not None:
        tf = title_ph.text_frame
        for p in list(tf.paragraphs)[1:]:
            p._p.getparent().remove(p._p)
        set_text(tf.paragraphs[0], claim)
        tf.word_wrap = True
        pt = max(16, min(44, theme_body_pt(prs, title_ph)))
        while height_in([claim], title_ph.width / IN, pt) > title_ph.height / IN and pt > 18:
            pt -= 2
        if pt != theme_body_pt(prs, title_ph):
            from pptx.util import Pt
            for p in tf.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(pt)
        log["title_pt"], log["title_overflow"] = pt, height_in([claim], title_ph.width / IN, pt) > title_ph.height / IN
    else:
        textbox(slide, 0.5, 0.35, prs.slide_width / IN - 1, 0.9, claim, 28)
        log["title_in_textbox"] = True
    points = [p for p in (page.get("points") or []) if isinstance(p, str) and p.strip()]
    if page.get("role") == "title" and deck.get("subtitle"):
        points = [deck["subtitle"]]
    if body_ph is not None and points:
        fit_body(body_ph.text_frame, points, prs, body_ph, log, "body")
    elif points:
        tb = textbox(slide, 0.6, 1.35, prs.slide_width / IN - 1.2, prs.slide_height / IN - 2.0, points[0], 18)
        for ln in points[1:]:
            p = tb.text_frame.add_paragraph()
            p.text = ln
        log["body_in_textbox"] = True
    place_visual(slide, page, prs, body_ph, work, log)
    st = source_text(page)
    if st and page.get("role") != "title":
        textbox(slide, 0.45, prs.slide_height / IN - 0.45, prs.slide_width / IN - 0.9, 0.35, st, 9)
    write_notes(slide, page)
    return slide


def slide_text(slide):
    title = slide.shapes.title.text_frame.text.strip() if slide.shapes.title is not None and slide.shapes.title.has_text_frame else ""
    body = "\n".join(sh.text_frame.text.strip() for sh in slide.shapes
                     if sh.has_text_frame and sh != slide.shapes.title and sh.is_placeholder and ptype(sh) in (2, 7, 4) and sh.text_frame.text.strip())
    return {"title": title, "body": body}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding="utf-8"))
    deck, pages = spec.get("deck", {}), spec.get("pages", [])
    problems = []
    for i, p in enumerate(pages):
        for k in ("n", "role", "claim", "evidence"):
            if k not in p:
                problems.append(f"pages[{i}] missing {k}")
    if problems:
        print(json.dumps({"status": "invalid_spec", "errors": problems}, ensure_ascii=False, indent=2))
        return 2
    from pptx import Presentation
    mode = "edit" if deck.get("base_deck") and os.path.isfile(deck["base_deck"]) else "new"
    prs = Presentation(deck["base_deck"]) if mode == "edit" else Presentation(deck["template"]) if deck.get("template") and os.path.isfile(deck["template"]) else Presentation()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    log = {"mode": mode, "slides": [], "issues": []}
    if mode == "new":
        for p in pages:
            entry = {"spec_n": p["n"], "slide_index": len(prs.slides) + 1, "op": "new"}
            new_slide(prs, p, deck, a.work, entry)
            log["slides"].append(entry)
    else:
        base = list(prs.slides)
        before = [slide_text(s) for s in base]
        ids = list(prs.slides._sldIdLst)
        ops = [(p.get("op", "keep"), p.get("target"), p) for p in pages]
        for op, tgt, p in ops:
            if op in ("replace", "delete", "insert_before", "insert_after") and not (isinstance(tgt, int) and 1 <= tgt <= len(base)):
                problems.append(f"page {p['n']}: {op} needs target 1..{len(base)}")
        if problems:
            print(json.dumps({"status": "invalid_edit_spec", "errors": problems}, ensure_ascii=False, indent=2))
            return 2
        deleted = {t for op, t, _ in ops if op == "delete"}
        order = [("old", i) for i in range(len(base)) if (i + 1) not in deleted]
        for op, tgt, p in ops:
            if op == "keep":
                log["slides"].append({"spec_n": p["n"], "slide_index": None, "op": "keep", "target": tgt})
            if op == "replace":
                s = base[tgt - 1]
                entry = {"spec_n": p["n"], "slide_index": None, "op": "replace", "target": tgt}
                if s.shapes.title is not None and p.get("claim"):
                    set_text(s.shapes.title.text_frame.paragraphs[0], p["claim"])
                body = next((ph for ph in s.placeholders if ptype(ph) in (2, 7) and ph != s.shapes.title), None)
                pts = [x for x in (p.get("points") or []) if isinstance(x, str)]
                if body is None:
                    body = next((sh for sh in s.shapes if sh.has_text_frame and sh != s.shapes.title and sh.text_frame.text.strip() and not sh.is_placeholder), None)
                if body is not None and pts:
                    fit_body(body.text_frame, pts, prs, body, entry, "body")
                # the old page's pictures/charts/tables belong to the replaced content: remove them
                removed = 0
                for sh in list(s.shapes):
                    if sh.shape_type == 13 or getattr(sh, "has_chart", False) or getattr(sh, "has_table", False):
                        sh._element.getparent().remove(sh._element)
                        removed += 1
                entry["removed_visuals"] = removed
                if p.get("visual"):
                    place_visual(s, p, prs, body, a.work, entry)
                write_notes(s, p)
                log["slides"].append(entry)
        new_ids_at = {}
        for op, tgt, p in ops:
            if op not in ("insert_before", "insert_after"):
                continue
            entry = {"spec_n": p["n"], "slide_index": None, "op": op, "target": tgt}
            new_slide(prs, p, deck, a.work, entry)
            nid = list(prs.slides._sldIdLst)[-1]
            prs.slides._sldIdLst.remove(nid)
            survivors = [i for k, i in order if k == "old"]
            if op == "insert_before":
                pos = sum(1 for i in survivors if i < tgt - 1)
            else:
                pos = sum(1 for i in survivors if i < tgt - 1 or (i == tgt - 1 and (i + 1) not in deleted))
            pos += len(new_ids_at.get((op, tgt), []))
            new_ids_at.setdefault((op, tgt), []).append(nid)
            order.insert(min(pos, len(order)), ("new", nid))
            entry["new_id"] = int(nid.id)
            log["slides"].append(entry)
        for op, tgt, p in ops:
            if op == "delete":
                log["slides"].append({"spec_n": p["n"], "op": "delete", "target": tgt})
        # drop deleted slides completely (id element AND relationship, so no orphan part name is reused)
        for i in range(len(base)):
            if (i + 1) in deleted:
                el = ids[i]
                prs.slides._sldIdLst.remove(el)
                prs.part.drop_rel(el.rId)
        for el in list(prs.slides._sldIdLst):
            prs.slides._sldIdLst.remove(el)
        for kind, ref in order:
            prs.slides._sldIdLst.append(ids[ref] if kind == "old" else ref)
        # resolve slide indices for the verifier and write the page diff
        log["base_to_edited"] = {str(r + 1): i + 1 for i, (k, r) in enumerate(order) if k == "old"}
        pos_of_new = {int(ref.id): i for i, (k, ref) in enumerate(order) if k == "new"}
        for e in log["slides"]:
            if e["op"] in ("insert_before", "insert_after"):
                e["slide_index"] = pos_of_new[e["new_id"]] + 1
            elif e["op"] in ("replace", "keep"):
                e["slide_index"] = [i for i, (k, r) in enumerate(order) if k == "old" and r == e["target"] - 1][0] + 1
        after = [slide_text(s) for s in prs.slides]
        md = ["# Page diff (base → edited)", "", "| base page | edited page | op | base title | edited title | body changed |", "|---|---|---|---|---|---|"]
        for i in range(len(base)):
            if (i + 1) in deleted:
                md.append(f"| {i + 1} | - | deleted | {before[i]['title'][:60]} | | |")
                continue
            pos = [k for k, (kk, r) in enumerate(order) if kk == "old" and r == i][0]
            a_, b_ = after[pos], before[i]
            md.append(f"| {i + 1} | {pos + 1} | {'kept' if a_ == b_ else 'replaced'} | {b_['title'][:60]} | {a_['title'][:60]} | {'yes' if a_['body'] != b_['body'] else 'no'} |")
        for e in log["slides"]:
            if e["op"] in ("insert_before", "insert_after"):
                md.append(f"| - | {e['slide_index']} | inserted ({e['op']} base page {e['target']}) | | {after[e['slide_index'] - 1]['title'][:60]} | new |")
        open(os.path.join(a.work, "page_diff.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    for e in log["slides"]:
        if e.get("body_overflow") or e.get("title_overflow"):
            log["issues"].append(f"page {e['spec_n']}: text may overflow")
        if e.get("visual_status") in ("missing_file", "chart_failed", "table_failed", "unknown_kind"):
            log["issues"].append(f"page {e['spec_n']}: visual {e['visual_status']} {e.get('visual_error', '')}")
    if isinstance(deck.get("slide_count"), int) and len(prs.slides) != deck["slide_count"]:
        log["issues"].append(f"{len(prs.slides)} slides built, spec targets {deck['slide_count']}")
    prs.save(a.out)
    log.update(out=a.out, slide_count=len(prs.slides), sha256=sha256(a.out))
    json.dump(log, open(os.path.join(os.path.dirname(os.path.abspath(a.out)), "build_log.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({k: log[k] for k in ("mode", "slide_count", "issues")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
