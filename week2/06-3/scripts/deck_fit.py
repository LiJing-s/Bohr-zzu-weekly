"""Shared text-fit estimation for build_deck.py and check_deck.py.

A slide inherits font sizes from the master when runs carry no explicit size, so the
estimate reads the master's title/body sizes per level and compares the text height with
the placeholder height. It is an estimate (character widths vary by font), tuned to flag
overflow early; the rendered PDF/PNG is the final check.
"""
import math
import re

from pptx.oxml.ns import qn


def style_sizes(prs, style_tag):
    """Return {level: size_pt} from the master's titleStyle/bodyStyle."""
    sizes = {}
    try:
        tx = prs.slide_masters[0]._element.find(qn("p:txStyles"))
        st = tx.find(qn(style_tag))
        for el in [c for c in st if c.tag.endswith("pPr")][:5]:
            lvl = int(re.sub(r"\D", "", el.tag.split("}")[-1]) or 1)
            d = el.find(".//" + qn("a:defRPr"))
            sz = d.get("sz") if d is not None else None
            sizes[lvl] = int(sz) / 100 if sz else None
    except Exception:
        pass
    return sizes


A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _lst_style_size(el):
    """Size (pt) from a txBody's a:lstStyle lvl1 defRPr, or None."""
    if el is None:
        return None
    for ls in el.findall(A + "lstStyle"):
        for lvl in ls:
            d = lvl.find(A + "defRPr")
            if d is not None and d.get("sz"):
                return int(d.get("sz")) / 100
    return None


def _pPr_size(tf):
    """Size (pt) set at paragraph level (pPr/defRPr sz), minimum over paragraphs, or None."""
    sizes = []
    for p in tf.paragraphs:
        pPr = p._p.find(A + "pPr")
        if pPr is not None:
            d = pPr.find(A + "defRPr")
            if d is not None and d.get("sz"):
                sizes.append(int(d.get("sz")) / 100)
    return min(sizes) if sizes else None


def effective_size(shape, inherited_pt):
    """Size used by text with no run-level size: paragraph defRPr > shape lstStyle >
    layout-placeholder lstStyle > master style. Explicit run sizes are handled by run_sizes()."""
    cands = []
    try:
        v = _pPr_size(shape.text_frame)
        if v:
            cands.append(v)
        v = _lst_style_size(shape._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}txBody"))
        if v:
            cands.append(v)
        if shape.is_placeholder:
            idx = shape.placeholder_format.idx
            for lp in shape.part.slide.slide_layout.placeholders:
                if lp.placeholder_format.idx == idx:
                    v = _lst_style_size(lp._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}txBody"))
                    if v:
                        cands.append(v)
    except Exception:
        pass
    return min(cands) if cands else inherited_pt


def em_width(text):
    """Approximate text width in em: CJK and full-width glyphs count 1.0, others 0.55."""
    w = 0.0
    for ch in text:
        o = ord(ch)
        if o > 0x2E80 or ch in "“”‘’—…":
            w += 1.0
        elif ch in "iljtfI.,:;'|! ":
            w += 0.3
        else:
            w += 0.55
    return w


def fit_text(text, box_w_in, box_h_in, size_pt, indent_in=0.3, line_spacing=1.15, para_gap=0.4):
    """Estimate whether `text` fits in a box. Returns dict(ratio, lines_needed, lines_available)."""
    if not text:
        return {"ratio": 0.0, "lines_needed": 0, "lines_available": 0}
    usable_w_pt = max(box_w_in * 72 - indent_in * 72 - 14, 10)  # 14 pt ≈ inner margins
    usable_h_pt = max(box_h_in * 72 - 14, 10)
    cap_em = usable_w_pt / size_pt
    lines_needed = 0
    for para in text.split("\n"):
        lines_needed += max(1, math.ceil(em_width(para) / cap_em))
    line_h = size_pt * line_spacing
    need_h = lines_needed * line_h + (lines_needed - 1) * size_pt * para_gap * 0.5
    lines_available = max(1, int(usable_h_pt // line_h))
    return {"ratio": round(need_h / usable_h_pt, 2), "lines_needed": lines_needed,
            "lines_available": lines_available}


TITLE_STEPS = (44, 40, 36, 32, 28, 24, 20, 18)


def fit_size(text, box_w_in, box_h_in, start_pt, floor_pt, indent_in=0.1):
    """Largest size in TITLE_STEPS (not above start_pt, not below floor_pt) at which text fits.
    Returns (size_pt, ratio_at_that_size). Never below floor_pt: overflow is reported instead."""
    best = min(start_pt, TITLE_STEPS[0])
    for sz in TITLE_STEPS:
        if sz > start_pt or sz < floor_pt:
            continue
        f = fit_text(text, box_w_in, box_h_in, sz, indent_in=indent_in)
        if f["ratio"] <= 1.0:
            return sz, f["ratio"]
    f = fit_text(text, box_w_in, box_h_in, floor_pt, indent_in=indent_in)
    return floor_pt, f["ratio"]


def run_sizes(shape, default_size):
    """Explicit run sizes found in a shape's paragraphs (None where inherited)."""
    found = []
    for p in shape.text_frame.paragraphs:
        for r in p.runs:
            found.append(r.font.size.pt if r.font.size is not None else None)
    sizes = [s for s in found if s is not None]
    return {"explicit": sizes, "min": min(sizes) if sizes else default_size}
