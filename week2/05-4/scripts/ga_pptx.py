#!/usr/bin/env python3
"""ga_pptx.py - export the composed canvas primitives as an editable PowerPoint file.

Used by ga_compose.py (optional). Requires python-pptx. Shapes become shapes, text becomes text
boxes; primitives are grouped per panel so the slide mirrors the SVG layer structure.
"""
import re

EMU_PER_PX = 9525


def _w(text, size):
    return sum(1.0 if 0x2E80 <= ord(ch) <= 0x9FFF or 0xFF00 <= ord(ch) <= 0xFFEF else 0.32 if ch in "iljtfr.,:;'|! " else 0.58 for ch in text) * size


def _rgb(hexstr):
    h = re.sub(r"[^0-9a-fA-F]", "", hexstr or "")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) == 6:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return (50, 63, 75)


def _alpha(color_fmt, op):
    """Apply SVG opacity (0..1) to a pptx solid fill / line colour."""
    if op is None or op >= 0.999:
        return
    srgb = color_fmt._xFill.find(qn("a:srgbClr")) if hasattr(color_fmt, "_xFill") else None
    target = srgb if srgb is not None else color_fmt._xFill.find(qn("a:srgbClr")) if hasattr(color_fmt, "_xFill") else None
    if target is not None:
        a = target.makeelement(qn("a:alpha"), {"val": str(int(op * 100000))}); target.append(a)


def export(canvas, path, lang="en"):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(canvas.w * EMU_PER_PX), Emu(canvas.h * EMU_PER_PX)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    groups = {}

    def container(panel):
        if not panel:
            return slide.shapes
        if panel not in groups:
            groups[panel] = slide.shapes.add_group_shape()
        return groups[panel].shapes

    def _with_alpha(color_fmt, op):
        if op is None or op >= 0.999:
            return
        try:
            srgb = color_fmt._xFill.find(qn("a:srgbClr"))
        except Exception:
            srgb = None
        if srgb is not None:
            srgb.append(srgb.makeelement(qn("a:alpha"), {"val": str(int(op * 100000))}))

    def fill_line(sh, fill, stroke, sw, op=None):
        sh.shadow.inherit = False
        if fill and fill != "none":
            sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor(*_rgb(fill)); _with_alpha(sh.fill.fore_color, op)
        else:
            sh.fill.background()
        if stroke and stroke != "none":
            sh.line.color.rgb = RGBColor(*_rgb(stroke)); sh.line.width = Pt(max(0.5, (sw or 1) * 0.75))
        else:
            sh.line.fill.background()

    def head_xml(conn, head):
        if not head:
            return
        ln = conn.line._get_or_add_ln()
        for old in ln.findall(qn("a:tailEnd")):
            ln.remove(old)
        el = ln.makeelement(qn("a:tailEnd"), {"type": {"arrow": "triangle", "open": "stealth", "inhibit": "none", "diamond": "diamond"}.get(head, "triangle"), "w": "med", "len": "med"})
        ln.append(el)
        if head == "inhibit":
            ln.append(ln.makeelement(qn("a:headEnd"), {"type": "none"}))

    for p in canvas.prims:
        shapes = container(p.get("panel"))
        k = p["kind"]
        if k == "rect":
            shp = shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if (p.get("rx") or 0) > 0 else MSO_SHAPE.RECTANGLE, Emu(int(p["x"] * EMU_PER_PX)), Emu(int(p["y"] * EMU_PER_PX)), Emu(int(p["w"] * EMU_PER_PX)), Emu(int(p["h"] * EMU_PER_PX)))
            if (p.get("rx") or 0) > 0:
                try:
                    shp.adjustments[0] = min(0.5, p["rx"] / max(1.0, min(p["w"], p["h"])))
                except Exception:
                    pass
            fill_line(shp, p.get("fill"), p.get("stroke"), p.get("sw"), p.get("op"))
            shp.text_frame.text = ""
        elif k == "ellipse":
            shp = shapes.add_shape(MSO_SHAPE.OVAL, Emu(int((p["cx"] - p["rx"]) * EMU_PER_PX)), Emu(int((p["cy"] - p["ry"]) * EMU_PER_PX)), Emu(int(2 * p["rx"] * EMU_PER_PX)), Emu(int(2 * p["ry"] * EMU_PER_PX)))
            fill_line(shp, p.get("fill"), p.get("stroke"), p.get("sw"))
        elif k == "poly":
            pts = p["pts"]
            ff = shapes.build_freeform(Emu(int(pts[0][0] * EMU_PER_PX)), Emu(int(pts[0][1] * EMU_PER_PX)), scale=1.0)
            ff.add_line_segments([(Emu(int(x * EMU_PER_PX)), Emu(int(y * EMU_PER_PX))) for x, y in pts[1:]], close=True)
            shp = ff.convert_to_shape(); fill_line(shp, p.get("fill"), p.get("stroke"), p.get("sw"))
        elif k == "line":
            pts = p["pts"]
            for i in range(len(pts) - 1):
                (x1, y1), (x2, y2) = pts[i], pts[i + 1]
                conn = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(int(x1 * EMU_PER_PX)), Emu(int(y1 * EMU_PER_PX)), Emu(int(x2 * EMU_PER_PX)), Emu(int(y2 * EMU_PER_PX)))
                conn.line.color.rgb = RGBColor(*_rgb(p.get("stroke"))); conn.line.width = Pt((p.get("sw") or 1.5) * 0.75)
                if p.get("dash"):
                    conn.line.dash_style = 4  # MSO_LINE_DASH_STYLE.DASH
                if i == len(pts) - 2:
                    head_xml(conn, p.get("head"))
        elif k == "text":
            size = float(p.get("size") or 12); w = max(20.0, _w(p["text"], size) + 6); x = p["x"]
            if p.get("anchor") == "middle":
                x -= w / 2
            elif p.get("anchor") == "end":
                x -= w
            tb = shapes.add_textbox(Emu(int(x * EMU_PER_PX)), Emu(int((p["y"] - size * 0.95) * EMU_PER_PX)), Emu(int(w * EMU_PER_PX)), Emu(int(size * 1.3 * EMU_PER_PX)))
            tf = tb.text_frame; tf.word_wrap = False; tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            para = tf.paragraphs[0]; run = para.add_run(); run.text = p["text"]
            run.font.size = Pt(size * 0.75); run.font.bold = bool(p.get("bold")); run.font.color.rgb = RGBColor(*_rgb(p.get("fill")))
            run.font.name = canvas.family
            para.alignment = {"middle": PP_ALIGN.CENTER, "end": PP_ALIGN.RIGHT}.get(p.get("anchor"), PP_ALIGN.LEFT)
            tf.vertical_anchor = MSO_ANCHOR.TOP
    prs.save(path)
    return path
