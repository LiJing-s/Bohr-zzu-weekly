#!/usr/bin/env python3
"""Inspect a .pptx template: masters, layouts, placeholders, theme fonts/colors.

Usage:
  python3 inspect_template.py --template TEMPLATE.pptx --out template_report.json

The report is the basis for every later decision (layout mapping, figure area,
font fallback). Nothing here modifies the template.
"""
import argparse
import json
import re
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
# python-pptx reports placeholder types as PP_PLACEHOLDER enum names
PH_TYPES = {
    "TITLE": "title", "CENTER_TITLE": "title", "BODY": "body", "OBJECT": "body",
    "SUBTITLE": "subtitle", "DATE": "date", "FOOTER": "footer", "SLIDE_NUMBER": "slide_number",
    "PICTURE": "picture", "TABLE": "table", "CHART": "chart", "MEDIA": "media",
    "VERTICAL_TITLE": "title", "VERTICAL_BODY": "body",
}


def inches(emu):
    return None if emu is None else round(Emu(emu).inches, 3)


def theme_of_master(zf, master_index):
    """Map slideMasterN.xml -> themeN.xml through the relationship file."""
    rels_name = f"ppt/slideMasters/_rels/slideMaster{master_index}.xml.rels"
    try:
        root = ET.fromstring(zf.read(rels_name))
    except KeyError:
        return "ppt/theme/theme1.xml"
    for rel in root:
        if rel.get("Type", "").endswith("/theme"):
            target = rel.get("Target", "")
            return "ppt/" + target.lstrip("./") if not target.startswith("/") else target.lstrip("/")
    return "ppt/theme/theme1.xml"


def parse_theme(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = {"fonts": {}, "colors": {}}
    for scheme, key in (("majorFont", "major"), ("minorFont", "minor")):
        node = root.find(f".//a:{scheme}", NS)
        if node is None:
            continue
        for tag in ("latin", "ea", "cs"):
            child = node.find(f"a:{tag}", NS)
            if child is not None:
                out["fonts"][f"{key}_{tag}"] = child.get("typeface", "")
        # CJK font might be given per-script (e.g. <a:font script="Hans" typeface="..."/>)
        # prefer the Simplified Chinese script font when the theme lists several
        cjk = None
        for script in ("Hans", "Hant", "Jpan", "Kore"):
            for font in node.findall("a:font", NS):
                if font.get("script") == script:
                    out["fonts"][f"{key}_script_{script}"] = font.get("typeface", "")
                    cjk = cjk or font.get("typeface", "")
        if cjk:
            out["fonts"][f"{key}_ea_cjk"] = cjk
    clr = root.find(".//a:clrScheme", NS)
    if clr is not None:
        for child in clr:
            name = child.tag.split("}")[1]
            srgb = child.find("a:srgbClr", NS)
            sysc = child.find("a:sysClr", NS)
            if srgb is not None:
                out["colors"][name] = srgb.get("val")
            elif sysc is not None:
                out["colors"][name] = sysc.get("lastClr", sysc.get("val", ""))
    return out


def describe_placeholders(container):
    items = []
    for ph in container.placeholders:
        fmt = ph.placeholder_format
        items.append({
            "idx": fmt.idx,
            "type": PH_TYPES.get(getattr(fmt.type, "name", str(fmt.type)), str(fmt.type)),
            "raw_type": str(fmt.type),
            "name": ph.name,
            "left_in": inches(ph.left), "top_in": inches(ph.top),
            "width_in": inches(ph.width), "height_in": inches(ph.height),
        })
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    prs = Presentation(args.template)
    report = {
        "template": args.template,
        "slide_width_in": round(Emu(prs.slide_width).inches, 3),
        "slide_height_in": round(Emu(prs.slide_height).inches, 3),
        "existing_slides": len(prs.slides),
        "masters": [],
        "issues": [],
    }
    with zipfile.ZipFile(args.template) as zf:
        for mi, master in enumerate(prs.slide_masters, start=1):
            try:
                theme = parse_theme(zf.read(theme_of_master(zf, mi)))
            except Exception as exc:  # noqa: BLE001
                theme = {"fonts": {}, "colors": {}}
                report["issues"].append(f"theme parse failed for master {mi}: {exc}")
            m = {
                "index": mi - 1,
                "theme_fonts": theme["fonts"],
                "theme_colors": theme["colors"],
                "layouts": [],
            }
            for li, layout in enumerate(master.slide_layouts):
                m["layouts"].append({
                    "index": li,
                    "name": layout.name,
                    "placeholders": describe_placeholders(layout),
                    "has_slide_number": any(PH_TYPES.get(getattr(p.placeholder_format.type, "name", "")) == "slide_number" for p in layout.placeholders),
                })
            report["masters"].append(m)

    all_layouts = [l for m in report["masters"] for l in m["layouts"]]
    if not all_layouts:
        report["issues"].append("template has no layouts")
    if not report["masters"][0]["theme_fonts"].get("minor_ea") and not report["masters"][0]["theme_fonts"].get("minor_ea_cjk"):
        report["issues"].append("theme has no East Asian minor font; CJK text will depend on renderer fallback")
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": True, "layouts": len(all_layouts), "issues": report["issues"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
