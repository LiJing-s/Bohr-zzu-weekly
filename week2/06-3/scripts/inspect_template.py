#!/usr/bin/env python3
"""Describe a .pptx template so that slides can be filled without touching the master.

Usage: inspect_template.py TEMPLATE.pptx [--out template_report.json]

Reports, per layout: name, placeholders (idx, type, name, position/size in inches), and
whether it carries a picture or table placeholder. Also reports theme fonts (latin and
East Asian), the master's body text size per level, and the page size.
The body size floor = smallest master body size, or 14 pt, whichever is larger.
"""
import argparse
import json
import re
import sys

try:
    from pptx import Presentation
    from pptx.util import Emu
except ImportError:
    sys.exit("python-pptx is required: python3 -m pip install python-pptx")

from lxml import etree
from pptx.oxml.ns import qn

EMU_IN = 914400


def inches(v):
    return round(Emu(int(v)).inches, 2) if v is not None else None


def theme_fonts(prs):
    out = {"major": {}, "minor": {}}
    try:
        theme_part = prs.slide_masters[0].part.part_related_by(
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme")
        root = etree.fromstring(theme_part.blob)
        tag_major, tag_minor = qn("a:majorFont"), qn("a:minorFont")
        for name, tag in (("major", tag_major), ("minor", tag_minor)):
            el = root.find(".//" + tag)
            if el is None:
                continue
            latin = el.find(qn("a:latin"))
            ea = el.find(qn("a:ea"))
            out[name]["latin"] = latin.get("typeface") if latin is not None else None
            out[name]["ea"] = ea.get("typeface") if ea is not None else None
    except Exception as e:  # fall back to defaults
        out["error"] = str(e)
    return out


def master_body_sizes(prs):
    sizes = {}
    try:
        txStyles = prs.slide_masters[0]._element.find(qn("p:txStyles"))
        body = txStyles.find(qn("p:bodyStyle"))
        for el in [c for c in body if c.tag.endswith("pPr")][:5]:
            lvl = int(re.sub(r"\D", "", el.tag.split("}")[-1]) or 1)
            d = el.find(".//" + qn("a:defRPr"))
            sz = d.get("sz") if d is not None else None
            sizes["lvl%d" % lvl] = int(sz) / 100 if sz else None
    except Exception:
        pass
    return sizes


def layout_info(layout):
    phs = []
    for ph in layout.placeholders:
        phs.append({
            "idx": ph.placeholder_format.idx,
            "type": str(ph.placeholder_format.type).split(".")[-1].split(" ")[0],
            "name": ph.name,
            "left": inches(ph.left), "top": inches(ph.top),
            "width": inches(ph.width), "height": inches(ph.height),
        })
    return {"name": layout.name, "placeholders": phs,
            "has_picture_placeholder": any(p["type"] in ("PICTURE", "OBJECT", "CONTENT") for p in phs),
            "has_body": any(p["type"] in ("BODY", "OBJECT", "CONTENT") for p in phs),
            "has_title": any(p["type"] in ("TITLE", "CENTER_TITLE") for p in phs)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("template")
    ap.add_argument("--out")
    a = ap.parse_args()
    prs = Presentation(a.template)
    master_sizes = master_body_sizes(prs)
    vals = [v for v in master_sizes.values() if v]
    floor = max(min(vals) if vals else 14, 14)
    report = {
        "file": a.template,
        "slide_width_in": inches(prs.slide_width),
        "slide_height_in": inches(prs.slide_height),
        "existing_slides": len(prs.slides),
        "theme_fonts": theme_fonts(prs),
        "master_body_sizes_pt": master_sizes,
        "body_size_floor_pt": floor,
        "layouts": [layout_info(l) for l in prs.slide_layouts],
        "master_has_footer": any(ph.placeholder_format.type == 15 or "footer" in (ph.name or "").lower()
                                 for ph in prs.slide_masters[0].placeholders),
        "master_has_slide_number": any("slide number" in (ph.name or "").lower()
                                       for ph in prs.slide_masters[0].placeholders),
    }
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
