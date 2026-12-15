#!/usr/bin/env python3
"""Derive a *template contract* from a .pptx template.

The contract is the single source of truth for the builder and the verifier:
layouts and their placeholders (idx, type, geometry), the font size each
placeholder inherits from the layout or master text styles, theme fonts and
colors, the content rectangle per layout, and a 12-column grid inside it.

Usage:
  python3 template_contract.py --template TEMPLATE.pptx --out template_contract.json
"""
import argparse
import json
import sys
import zipfile
import xml.etree.ElementTree as ET

try:
    from pptx import Presentation
    from pptx.util import Emu
except ImportError:  # pragma: no cover
    sys.stderr.write("python-pptx is required: pip install python-pptx\n")
    raise

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
PH_TYPES = {
    "TITLE": "title", "CENTER_TITLE": "title", "VERTICAL_TITLE": "title",
    "BODY": "body", "OBJECT": "body", "VERTICAL_BODY": "body",
    "SUBTITLE": "subtitle", "DATE": "date", "FOOTER": "footer", "SLIDE_NUMBER": "slide_number",
    "PICTURE": "picture", "TABLE": "table", "CHART": "chart", "MEDIA": "media",
}
GRID_COLUMNS = 12
GRID_GUTTER_IN = 0.15


def inches(emu):
    return None if emu is None else round(Emu(emu).inches, 4)


def ph_type(ph):
    return PH_TYPES.get(getattr(ph.placeholder_format.type, "name", ""), "other")


def theme_of_master(zf, master_index):
    rels = f"ppt/slideMasters/_rels/slideMaster{master_index}.xml.rels"
    try:
        root = ET.fromstring(zf.read(rels))
    except KeyError:
        return "ppt/theme/theme1.xml"
    for rel in root:
        if rel.get("Type", "").endswith("/theme"):
            t = rel.get("Target", "")
            return t.lstrip("/") if t.startswith("/") else "ppt/" + t.lstrip("./")
    return "ppt/theme/theme1.xml"


def parse_theme(xml_bytes):
    root = ET.fromstring(xml_bytes)
    fonts, colors = {}, {}
    for scheme, key in (("majorFont", "major"), ("minorFont", "minor")):
        node = root.find(f".//a:{scheme}", NS)
        if node is None:
            continue
        for tag in ("latin", "ea", "cs"):
            child = node.find(f"a:{tag}", NS)
            if child is not None:
                fonts[f"{key}_{tag}"] = child.get("typeface", "")
        cjk = None
        for script in ("Hans", "Hant", "Jpan", "Kore"):
            for font in node.findall("a:font", NS):
                if font.get("script") == script:
                    fonts[f"{key}_script_{script}"] = font.get("typeface", "")
                    cjk = cjk or font.get("typeface", "")
        if cjk:
            fonts[f"{key}_ea_cjk"] = cjk
    clr = root.find(".//a:clrScheme", NS)
    if clr is not None:
        for child in clr:
            name = child.tag.split("}")[1]
            srgb, sysc = child.find("a:srgbClr", NS), child.find("a:sysClr", NS)
            if srgb is not None:
                colors[name] = srgb.get("val")
            elif sysc is not None:
                colors[name] = sysc.get("lastClr", sysc.get("val", ""))
    return {"fonts": fonts, "colors": colors}


def inherited_size_pt(sp_element, master_style_element=None):
    """Font size inherited by a placeholder: layout lstStyle -> layout paragraph -> master txStyles."""
    for path in (".//a:lstStyle/a:lvl1pPr/a:defRPr", ".//a:p/a:pPr/a:defRPr", ".//a:p/a:r/a:rPr"):
        node = sp_element.find(path, NS)
        if node is not None and node.get("sz"):
            return int(node.get("sz")) / 100.0
    if master_style_element is not None:
        node = master_style_element.find(".//a:lvl1pPr/a:defRPr", NS)
        if node is not None and node.get("sz"):
            return int(node.get("sz")) / 100.0
    return None


def master_text_styles(master_element):
    tx = master_element.find("p:txStyles", NS)
    if tx is None:
        return {}
    return {name: tx.find(f"p:{name}", NS) for name in ("titleStyle", "bodyStyle", "otherStyle") if tx.find(f"p:{name}", NS) is not None}


def grid_for(rect):
    left, top, width, height = rect
    col_w = (width - GRID_GUTTER_IN * (GRID_COLUMNS - 1)) / GRID_COLUMNS
    xs = [round(left + i * (col_w + GRID_GUTTER_IN), 4) for i in range(GRID_COLUMNS)]
    return {"columns": GRID_COLUMNS, "gutter_in": GRID_GUTTER_IN, "column_width_in": round(col_w, 4), "x_in": xs,
            "y_in": round(top, 4), "height_in": round(height, 4)}


def _union(rects):
    l = min(r[0] for r in rects); t = min(r[1] for r in rects)
    r_ = max(r[0] + r[2] for r in rects); b = max(r[1] + r[3] for r in rects)
    return [round(l, 4), round(t, 4), round(r_ - l, 4), round(b - t, 4)]


def rects_for_layout(phs, slide_w, slide_h):
    """Return (text_rect, text_source, figure_rect, figure_source).

    text_rect   : the largest body placeholder (where bullet text goes);
    figure_rect : picture placeholder when the layout has one, else the union of the
                  full-height body placeholders (so Two Content/Comparison give the full
                  content width), else a rectangle derived from the title and margins.
    """
    bodies = [p for p in phs if p["type"] == "body" and p["width_in"] and p["height_in"]]
    title = next((p for p in phs if p["type"] == "title" and p["top_in"] is not None and p["height_in"]), None)
    derived_top = round(title["top_in"] + title["height_in"] + 0.25, 4) if title else 1.6
    derived = [0.6, derived_top, round(slide_w - 1.2, 4), round(slide_h - derived_top - 0.8, 4)]
    if bodies:
        big = max(bodies, key=lambda p: p["width_in"] * p["height_in"])
        text_rect, text_src = [big["left_in"], big["top_in"], big["width_in"], big["height_in"]], "body_placeholder"
        row = [p for p in bodies if abs(p["top_in"] - big["top_in"]) < 0.3 and p["height_in"] >= 0.8 * big["height_in"]]
        figure_rect = _union([[p["left_in"], p["top_in"], p["width_in"], p["height_in"]] for p in row])
        figure_src = "union_of_body_placeholders" if len(row) > 1 else "body_placeholder"
    else:
        text_rect, text_src = derived, "derived_from_title_and_margins"
        figure_rect, figure_src = derived, "derived_from_title_and_margins"
    pic = next((p for p in phs if p["type"] == "picture" and p["width_in"]), None)
    if pic:
        figure_rect, figure_src = [pic["left_in"], pic["top_in"], pic["width_in"], pic["height_in"]], "picture_placeholder"
    return text_rect, text_src, figure_rect, figure_src


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    prs = Presentation(args.template)
    contract = {
        "template": args.template,
        "slide_width_in": round(Emu(prs.slide_width).inches, 4),
        "slide_height_in": round(Emu(prs.slide_height).inches, 4),
        "existing_slides": len(prs.slides),
        "grid_columns": GRID_COLUMNS,
        "masters": [],
        "issues": [],
    }
    with zipfile.ZipFile(args.template) as zf:
        for mi, master in enumerate(prs.slide_masters, start=1):
            try:
                theme = parse_theme(zf.read(theme_of_master(zf, mi)))
            except Exception as exc:  # noqa: BLE001
                theme = {"fonts": {}, "colors": {}}
                contract["issues"].append(f"theme parse failed for master {mi}: {exc}")
            styles = master_text_styles(master._element)
            m = {"index": mi - 1, "theme": theme, "layouts": []}
            for li, layout in enumerate(master.slide_layouts):
                phs = []
                for ph in layout.placeholders:
                    t = ph_type(ph)
                    style = styles.get("bodyStyle" if t in ("body", "subtitle") else "titleStyle" if t == "title" else "otherStyle")
                    phs.append({
                        "idx": ph.placeholder_format.idx,
                        "type": t,
                        "name": ph.name,
                        "left_in": inches(ph.left), "top_in": inches(ph.top),
                        "width_in": inches(ph.width), "height_in": inches(ph.height),
                        "inherited_size_pt": inherited_size_pt(ph._element, style),
                    })
                tr, ts, fr, fs = rects_for_layout(phs, contract["slide_width_in"], contract["slide_height_in"])
                m["layouts"].append({
                    "index": li, "name": layout.name, "placeholders": phs,
                    "has_slide_number": any(p["type"] == "slide_number" for p in phs),
                    "text_rect_in": tr, "text_rect_source": ts,
                    "figure_rect_in": fr, "figure_rect_source": fs,
                    "grid": grid_for(fr),
                })
            contract["masters"].append(m)

    fonts = contract["masters"][0]["theme"]["fonts"] if contract["masters"] else {}
    if not fonts.get("minor_ea"):
        contract["issues"].append("theme has no East Asian minor font; CJK text depends on renderer fallback")
    if not any(m["layouts"] for m in contract["masters"]):
        contract["issues"].append("template has no layouts")
    contract["policies"] = {
        "placeholder_text": "inherits layout/master fonts, sizes and colors; only size may step down the ladder",
        "accessory_text": "captions and page numbers use the theme minor font (latin + East Asian), 12 pt / 11 pt",
        "min_body_pt": 12, "min_title_pt": 18,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(contract, fh, ensure_ascii=False, indent=2)
    n = sum(len(m["layouts"]) for m in contract["masters"])
    print(json.dumps({"ok": not any("no layouts" in i for i in contract["issues"]), "layouts": n,
                      "issues": [i for i in contract["issues"] if not i.startswith("note:")]}, ensure_ascii=False))
    return 0 if n else 1


if __name__ == "__main__":
    sys.exit(main())
