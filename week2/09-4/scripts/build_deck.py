#!/usr/bin/env python3
"""Build the deck on the template using the template contract, a grid, and measured text.

Usage:
  python3 build_deck.py --plan deck_plan.json --template TEMPLATE.pptx \
      --contract template_contract.json --out deck.pptx --report build_report.json \
      [--figures DIR] [--deck-name deck.pptx]

Principles (see ../references/layout_rules.md):
  * text goes into the layout's placeholders; fonts/colors are inherited, only the
    size may step down a ladder derived from the placeholder's inherited size;
  * fit decisions are *measured* with the theme fonts (textfit.Metrics), not estimated;
  * figures are laid out on a 12-column grid inside the layout's figure rectangle,
    equal height per row, aspect ratio kept, caption under the figure with its source;
  * a slide's shape registry is written to build_report.json so verify_deck.py can
    check every shape against the template independently.
"""
import argparse
import json
import math
import os
import sys

sys.dont_write_bytecode = True  # keep the submission package text-only
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textfit import Metrics, LINE_SPACING, PARA_SPACE_EM  # noqa: E402

try:
    from pptx import Presentation
    from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls, qn
    from pptx.util import Emu, Inches, Pt
except ImportError:  # pragma: no cover
    sys.stderr.write("python-pptx is required: pip install python-pptx\n")
    raise

LAYOUT_CANDIDATES = {
    "title": ["Title Slide", "标题幻灯片", "标题页", "Cover"],
    "bullet": ["Title and Content", "标题和内容", "标题和文本", "Title, Content"],
    "figure": ["Title Only", "仅标题", "Picture with Caption", "图片与标题", "Title and Content", "标题和内容"],
    "two_figure": ["Two Content", "两栏内容", "Comparison", "比较", "Title Only", "仅标题"],
    "table": ["Title Only", "仅标题", "Title and Content", "标题和内容"],
    "section": ["Section Header", "节标题", "分节标题", "Title Slide", "标题幻灯片"],
    "references": ["Title and Content", "标题和内容", "Title Only", "仅标题"],
}
BODY_FACTORS = [1.0, 0.85, 0.7, 0.6, 0.5]
TITLE_FACTORS = [1.0, 0.85, 0.7, 0.6]
CAPTION_PT = 12
PAGE_NUMBER_PT = 11
MIN_FIGURE_HEIGHT_IN = 1.8
TEXT_FIGURE_GAP_IN = 0.2


class BuildError(Exception):
    pass


def ladder(base, factors, minimum):
    sizes = []
    for f in factors:
        v = int(round((base or 20) * f))
        if v >= minimum and v not in sizes:
            sizes.append(v)
    if minimum not in sizes:
        sizes.append(minimum)
    return sizes


def choose_layout(contract, kind, requested):
    layouts = {(m["index"], l["name"].strip().lower()): l for m in contract["masters"] for l in m["layouts"]}
    if requested:
        for (mi, name), l in layouts.items():
            if name == requested.strip().lower():
                return mi, l, "requested_name"
        return None, None, f"requested layout '{requested}' not in template"
    for cand in LAYOUT_CANDIDATES.get(kind, []):
        for (mi, name), l in layouts.items():
            if name == cand.strip().lower():
                return mi, l, "kind_candidate"
    for (mi, name), l in layouts.items():
        types = {p["type"] for p in l["placeholders"]}
        if "title" in types and (("body" in types) == (kind in ("bullet", "references"))):
            return mi, l, "placeholder_types"
    for m in contract["masters"]:
        for l in m["layouts"]:
            return m["index"], l, "first_layout_fallback"
    raise BuildError("template has no layouts")


def rect_in(p):
    return [p["left_in"], p["top_in"], p["width_in"], p["height_in"]]


def set_text_frame(tf, items, size_pt):
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    for i, item in enumerate(items):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.text = str(item)
        para.font.size = Pt(size_pt)
        para.line_spacing = LINE_SPACING
        para.space_after = Pt(PARA_SPACE_EM * size_pt)


def set_title(slide, text, layout, metrics, entry, prs):
    t = next((p for p in layout["placeholders"] if p["type"] == "title"), None)
    ph = next((s for s in slide.placeholders if t and s.placeholder_format.idx == t["idx"]), None)
    if ph is None or t is None:
        box = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(Emu(prs.slide_width).inches - 1.2), Inches(1.0))
        set_text_frame(box.text_frame, [text], 28)
        entry["deviations"].append("layout has no title placeholder; title placed in a text box (not inherited)")
        entry["title"] = {"text": text, "inherited": False, "size_pt": 28}
        return
    tf = ph.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    width_in = t["width_in"] or 6.0
    height_in = t["height_in"] or 1.0
    size_used = None
    for size in ladder(t.get("inherited_size_pt"), TITLE_FACTORS, contract_min_title(entry)):
        lines = len(metrics.wrap(text, size, width_in * 72))
        if lines <= 2 and lines * size * LINE_SPACING <= height_in * 72 + 2:
            size_used = size
            break
    base = t.get("inherited_size_pt") or 28
    if size_used is None:
        size_used = contract_min_title(entry)
    tf.text = text
    if size_used != base:
        for para in tf.paragraphs:
            para.font.size = Pt(size_used)
    entry["title"] = {"text": text, "inherited": True, "size_pt": size_used, "idx": t["idx"],
                      "inherited_size_pt": base, "size_changed": size_used != base,
                      "lines": len(metrics.wrap(text, size_used, width_in * 72))}


def contract_min_title(entry):
    return entry.get("_min_title_pt", 18)


def set_subtitle(slide, text, layout, entry):
    s = next((p for p in layout["placeholders"] if p["type"] == "subtitle"), None)
    ph = next((x for x in slide.placeholders if s and x.placeholder_format.idx == s["idx"]), None)
    if ph is None:
        entry["deviations"].append("title layout has no subtitle placeholder; subtitle kept in notes only")
        return
    ph.text_frame.text = text
    entry["placeholders_filled"].append({"idx": s["idx"], "role": "subtitle", "inherited": True})


def set_accessory_font(run, fonts):
    """Captions/page numbers: theme minor font for Latin and East Asian text."""
    run.font.name = fonts.get("latin")
    rpr = run._r.get_or_add_rPr()
    ea = rpr.find(qn("a:ea"))
    if ea is None:
        ea = parse_xml(f"<a:ea {nsdecls('a')} typeface=\"{fonts.get('ea', '')}\"/>")
        rpr.append(ea)
    else:
        ea.set("typeface", fonts.get("ea", ""))


def add_caption(slide, text, left, top, width, fonts, metrics):
    lines = metrics.wrap(text, CAPTION_PT, width * 72 - 14)
    height = max(0.3, len(lines) * CAPTION_PT * LINE_SPACING / 72 + 0.08)
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.text = text
    for para in tf.paragraphs:
        para.font.size = Pt(CAPTION_PT)
        para.line_spacing = 1.0
        for run in para.runs:
            set_accessory_font(run, fonts)
    return box, height


def add_page_number(slide, number, layout, prs, fonts):
    sp = next((p for p in layout["placeholders"] if p["type"] == "slide_number"), None)
    if sp is not None:
        lph = next((x for x in slide.slide_layout.placeholders if x.placeholder_format.idx == sp["idx"]), None)
        if lph is not None:
            from copy import deepcopy
            slide.shapes._spTree.insert_element_before(deepcopy(lph._element), "p:extLst")
            shape = slide.shapes[-1]
            p = shape.text_frame.paragraphs[0]._p
            for child in list(p):
                if child.tag.endswith("}r") or child.tag.endswith("}fld"):
                    p.remove(child)
            p.append(parse_xml(f'<a:fld {nsdecls("a")} id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:t>{number}</a:t></a:fld>'))
            return "layout_slide_number_placeholder"
    w, h = Emu(prs.slide_width).inches, Emu(prs.slide_height).inches
    box = slide.shapes.add_textbox(Inches(w - 1.3), Inches(h - 0.55), Inches(0.9), Inches(0.35))
    tf = box.text_frame
    tf.text = str(number)
    for para in tf.paragraphs:
        para.font.size = Pt(PAGE_NUMBER_PT)
        para.alignment = PP_ALIGN.RIGHT
        for run in para.runs:
            set_accessory_font(run, fonts)
    return "added_text_box (layout has no slide-number placeholder)"


def place_figure_row(slide, figures, rect, grid, plan_figs, metrics, fonts, entry, resolve):
    """Lay out n figures as one row on the grid: equal height, aspect kept, caption under each."""
    n = len(figures)
    cols_per_fig = grid["columns"] // n
    col_w = grid["column_width_in"] * cols_per_fig + grid["gutter_in"] * (cols_per_fig - 1)
    infos = []
    for path in figures:
        from PIL import Image
        with Image.open(path) as im:
            px_w, px_h = im.size
        infos.append((path, px_w, px_h, px_h / px_w))
    cap_lines = [len(metrics.wrap(caption_text(pf), CAPTION_PT, col_w * 72 - 14)) for pf in plan_figs]
    cap_h = max(max(cap_lines) * CAPTION_PT * LINE_SPACING / 72 + 0.08, 0.3)
    avail_h = rect[3] - cap_h - 0.1
    row_h = min(avail_h, min(col_w * ratio for _, _, _, ratio in infos))  # limited by the narrowest-column figure
    if row_h < MIN_FIGURE_HEIGHT_IN:
        return None
    placed = []
    for i, ((path, px_w, px_h, ratio), pf) in enumerate(zip(infos, plan_figs)):
        w = row_h / ratio
        col_left = grid["x_in"][i * cols_per_fig]
        left = col_left + (col_w - w) / 2
        top = rect[1] + (avail_h - row_h) / 2
        pic = slide.shapes.add_picture(path, Inches(left), Inches(top), Inches(w), Inches(row_h))
        cap_left = max(col_left, left) if w < col_w else left
        cap_text = caption_text(pf)
        _, ch = add_caption(slide, cap_text, cap_left, top + row_h + 0.05, min(col_w, max(w, 1.5)), fonts, metrics)
        placed.append({"path": path, "source_pixel_size": [px_w, px_h], "aspect_ratio": round(ratio, 4),
                       "displayed_in": [round(w, 4), round(row_h, 4)], "aspect_kept": True,
                       "shape_id": pic.shape_id, "caption": cap_text, "caption_lines": cap_lines[i]})
    entry["figures"] = placed
    return row_h + cap_h + 0.15


def caption_text(pf):
    text = pf.get("caption", "")
    if pf.get("source"):
        text = f"{text}（来源：{pf['source']}）" if text else f"来源：{pf['source']}"
    return text


def add_table(slide, rect, table, entry):
    header, rows = table.get("header", []), table.get("rows", [])
    n_cols = max(1, len(header) or (len(rows[0]) if rows else 1))
    n_rows = len(rows) + 1
    h = min(rect[3], 0.4 * n_rows)
    shape = slide.shapes.add_table(n_rows, n_cols, Inches(rect[0]), Inches(rect[1]), Inches(rect[2]), Inches(h))
    tbl = shape.table
    for c, text in enumerate(header):
        tbl.cell(0, c).text = str(text)
    for r, row in enumerate(rows, start=1):
        for c, text in enumerate(row[:n_cols]):
            tbl.cell(r, c).text = str(text)
    entry["deviations"].append("table inserted as a new table shape (template has no table placeholder)")
    entry["table"] = {"rows": n_rows, "cols": n_cols, "shape_id": shape.shape_id}
    return h


def registry(slide):
    """Every shape on the slide with its placeholder linkage (for verify_deck.py)."""
    items = []
    for sh in slide.shapes:
        is_ph = sh.is_placeholder
        items.append({
            "shape_id": sh.shape_id, "name": sh.name, "is_placeholder": bool(is_ph),
            "placeholder_idx": sh.placeholder_format.idx if is_ph else None,
            "placeholder_type": getattr(sh.placeholder_format.type, "name", None) if is_ph else None,
            "has_text": bool(sh.has_text_frame and sh.text_frame.text.strip()),
            "is_picture": sh.shape_type == 13, "has_table": bool(sh.has_table),
            "geometry_in": [round(Emu(v).inches, 4) if v is not None else None for v in (sh.left, sh.top, sh.width, sh.height)],
        })
    return items


def remove_all_slides(prs):
    lst = prs.slides._sldIdLst
    for sld in list(lst):
        prs.part.drop_rel(sld.rId)
        lst.remove(sld)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--contract", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--figures", default=None)
    ap.add_argument("--min-body-pt", type=int, default=12)
    ap.add_argument("--min-title-pt", type=int, default=18)
    args = ap.parse_args()

    plan = json.load(open(args.plan, encoding="utf-8"))
    contract = json.load(open(args.contract, encoding="utf-8"))
    fonts = contract["masters"][0]["theme"]["fonts"] if contract["masters"] else {}
    metrics = Metrics(fonts.get("minor_latin"), fonts.get("minor_ea") or fonts.get("minor_ea_cjk"))
    prs = Presentation(args.template)
    removed = len(prs.slides)
    remove_all_slides(prs)
    masters = list(prs.slide_masters)

    report = {"template": args.template, "slides_removed_from_template": removed,
              "metrics": {"source": metrics.source, "fonts": metrics.fonts},
              "theme_fonts": fonts, "theme_colors": contract["masters"][0]["theme"]["colors"] if contract["masters"] else {},
              "slides": [], "summary": {}}

    def resolve(p):
        if not p:
            return None
        if os.path.isabs(p) and os.path.exists(p):
            return p
        for base in (args.figures, os.path.dirname(os.path.abspath(args.plan)), os.getcwd()):
            if base and os.path.exists(os.path.join(base, p)):
                return os.path.join(base, p)
        return None

    number = 0
    for spec in plan.get("slides", []):
        kind = spec.get("kind", "bullet")
        mi, layout, how = choose_layout(contract, kind, spec.get("layout"))
        if layout is None:
            mi, layout, how = choose_layout(contract, kind, None)
            if layout is None:
                raise BuildError("template has no layouts")
        ptx_layout = masters[mi].slide_layouts[layout["index"]]
        bullets, figures, table = spec.get("bullets") or [], spec.get("figures") or [], spec.get("table")

        # ---- decide text size and page split before creating slides ------------------------------
        body_desc = next((p for p in layout["placeholders"] if p["type"] == "body"), None)
        text_rect = rect_in(body_desc) if body_desc else layout["text_rect_in"]
        sizes = ladder(body_desc.get("inherited_size_pt") if body_desc else 20, BODY_FACTORS, args.min_body_pt)
        text_h_in = 0.0
        chosen = None
        pages = [bullets]
        if bullets:
            for size in sizes:
                if metrics.block_height_pt(bullets, size, text_rect[2]) <= text_rect[3] * 72 * 0.95:
                    chosen = size
                    break
            if chosen is None:
                chosen = args.min_body_pt
                pages, cur = [], []
                for item in bullets:
                    trial = cur + [item]
                    if cur and metrics.block_height_pt(trial, chosen, text_rect[2]) > text_rect[3] * 72 * 0.95:
                        pages.append(cur)
                        cur = [item]
                    else:
                        cur = trial
                pages.append(cur) if cur else None
            text_h_in = metrics.block_height_pt(pages[0], chosen, text_rect[2]) / 72
        # figure area: the layout's figure rectangle minus the text block when both share a slide
        fig_rect = list(layout["figure_rect_in"])
        figure_moved = False
        if figures and bullets:
            remaining = fig_rect[3] - text_h_in - TEXT_FIGURE_GAP_IN
            if remaining < MIN_FIGURE_HEIGHT_IN:
                figure_moved = True
            else:
                fig_rect = [fig_rect[0], fig_rect[1] + text_h_in + TEXT_FIGURE_GAP_IN, fig_rect[2], remaining]

        page_specs = [(pages[i] if bullets else None) for i in range(len(pages))]
        if figure_moved:
            page_specs.append(None)  # figures get their own slide

        for pi, page_bullets in enumerate(page_specs):
            number += 1
            slide = prs.slides.add_slide(ptx_layout)
            entry = {"slide": number, "kind": kind, "layout_requested": spec.get("layout"), "layout_used": layout["name"],
                     "layout_master": mi, "layout_selection": how, "placeholders_filled": [], "deviations": [],
                     "evidence": spec.get("evidence", []), "source_pages": spec.get("source_pages", []),
                     "_min_title_pt": args.min_title_pt}
            title_text = spec.get("title", "")
            if pi > 0 and page_bullets is not None:
                title_text = f"{title_text}（续）"
                entry["continuation_of"] = number - pi
            if figure_moved and page_bullets is None:
                title_text = f"{title_text}（图）"
                entry["figures_moved_to_own_slide"] = True
                entry["deviations"].append("text and figure did not fit together; figure moved to its own slide")
            if title_text:
                set_title(slide, title_text, layout, metrics, entry, prs)
                entry["placeholders_filled"].append({"idx": entry["title"].get("idx"), "role": "title", "inherited": entry["title"]["inherited"]})
                if entry["title"].get("size_changed"):
                    entry["deviations"].append(f"title stepped down from inherited {entry['title']['inherited_size_pt']} pt to {entry['title']['size_pt']} pt")
            if kind == "title" and spec.get("subtitle"):
                set_subtitle(slide, spec["subtitle"], layout, entry)
            notes = spec.get("notes") or spec.get("speaker_notes")
            if notes and pi == 0:
                slide.notes_slide.notes_text_frame.text = notes
                entry["notes_chars"] = len(notes)
            if page_bullets:
                body_ph = next((s for s in slide.placeholders if body_desc and s.placeholder_format.idx == body_desc["idx"]), None)
                if body_ph is None:
                    box = slide.shapes.add_textbox(Inches(text_rect[0]), Inches(text_rect[1]), Inches(text_rect[2]), Inches(text_rect[3]))
                    tf = box.text_frame
                    entry["deviations"].append("layout has no body placeholder; bullets placed in a text box (not inherited)")
                    entry["placeholders_filled"].append({"idx": None, "role": "body", "inherited": False})
                else:
                    tf = body_ph.text_frame
                    entry["placeholders_filled"].append({"idx": body_ph.placeholder_format.idx, "role": "body", "inherited": True})
                set_text_frame(tf, page_bullets, chosen)
                entry["body"] = {"size_pt": chosen, "ladder": sizes, "inherited_size_pt": body_desc.get("inherited_size_pt") if body_desc else None,
                                 "measured_height_in": round(metrics.block_height_pt(page_bullets, chosen, text_rect[2]) / 72, 3),
                                 "box_height_in": text_rect[3], "fits": metrics.block_height_pt(page_bullets, chosen, text_rect[2]) <= text_rect[3] * 72,
                                 "split_across_slides": len(pages) if bullets else 1}
            if figures and not (figure_moved and page_bullets is not None):
                paths = [resolve(f.get("path")) for f in figures]
                missing = [f.get("path") for f, p in zip(figures, paths) if not p]
                for mpath in missing:
                    entry["deviations"].append(f"figure file not found: {mpath} (skipped)")
                pairs = [(p, f) for p, f in zip(paths, figures) if p]
                if pairs:
                    grid = layout["grid"]
                    # re-derive the grid for the (possibly reduced) figure rectangle
                    if fig_rect[2] != layout["figure_rect_in"][2] or fig_rect[0] != layout["figure_rect_in"][0]:
                        from template_contract import grid_for
                        grid = grid_for(fig_rect)
                    used = place_figure_row(slide, [p for p, _ in pairs], fig_rect, grid, [f for _, f in pairs], metrics, fonts, entry, resolve)
                    if used is None:
                        entry["deviations"].append(f"figure area too small ({fig_rect[3]:.2f} in); figures skipped")
            if table:
                add_table(slide, layout["figure_rect_in"], table, entry)
            if kind != "title":
                entry["page_number"] = add_page_number(slide, number, layout, prs, fonts)
            # empty body/picture placeholders would show "click to add" prompts in edit mode
            for sh in list(slide.shapes):
                if sh.is_placeholder and sh.placeholder_format.type.name in ("BODY", "OBJECT", "PICTURE", "SUBTITLE") \
                        and not (sh.has_text_frame and sh.text_frame.text.strip()) and sh.shape_type != 13:
                    sp = sh._element
                    sp.getparent().remove(sp)
                    entry["deviations"].append(f"empty {sh.placeholder_format.type.name.lower()} placeholder removed")
            entry["shapes"] = registry(slide)
            report["slides"].append(entry)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    prs.save(args.out)
    s = report["summary"]
    s["slides_out"] = len(report["slides"])
    s["layouts_used"] = sorted({e["layout_used"] for e in report["slides"]})
    s["slides_fallback_layout"] = sum(1 for e in report["slides"] if e["layout_selection"] == "first_layout_fallback")
    s["slides_with_inherited_title"] = sum(1 for e in report["slides"] if e.get("title", {}).get("inherited"))
    s["slides_with_inherited_body"] = sum(1 for e in report["slides"] if any(p["role"] == "body" and p["inherited"] for p in e["placeholders_filled"]))
    s["body_size_changes"] = sum(1 for e in report["slides"] if e.get("body") and e["body"]["size_pt"] != e["body"].get("inherited_size_pt"))
    s["continuation_slides"] = sum(1 for e in report["slides"] if "continuation_of" in e)
    s["figures_moved_slides"] = sum(1 for e in report["slides"] if e.get("figures_moved_to_own_slide"))
    s["figures_placed"] = sum(len(e.get("figures", [])) for e in report["slides"])
    s["deviations_total"] = sum(len(e["deviations"]) for e in report["slides"])
    s["metrics_source"] = metrics.source
    json.dump(report, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"ok": True, "out": args.out, **s}, ensure_ascii=False))


if __name__ == "__main__":
    main()
