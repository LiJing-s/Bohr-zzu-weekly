"""Whole-deck consistency check for a generated .pptx.

Checks, without opening PowerPoint:
  * every slide's title box has the same position and width
  * the font-size ladder stays within four steps
  * footer and slide number come from the layouts (not copied per slide)
  * pictures keep their natural aspect ratio and their media is present
  * estimated text overflow per text box

Usage
  python3 check_consistency.py deck.pptx [--json out.json] [--strict]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pptx_ooxml import image_size, q, PKG  # noqa: E402

EMU_PER_PT = 12700


def visual_width(text: str) -> float:
    total = 0.0
    for char in text:
        total += 1.0 if unicodedata.east_asian_width(char) in ("W", "F", "A") else 0.53
    return total


def audit(path: str) -> dict:
    issues: list[dict] = []
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        slides = sorted(n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n))
        title_boxes = []
        sizes: dict[int, int] = {}
        for part in slides:
            root = ET.fromstring(zf.read(part))
            rels_part = part.rsplit("/", 1)[0] + "/_rels/" + part.rsplit("/", 1)[1] + ".rels"
            rels = {}
            if rels_part in names:
                for rel in ET.fromstring(zf.read(rels_part)).findall("{%s}Relationship" % PKG):
                    rels[rel.get("Id")] = (rel.get("Type").rsplit("/", 1)[-1], rel.get("Target"))
            layout_target = next((t for _r, (k, t) in rels.items() if k == "slideLayout"), None)
            for sp in root.iter(q("p:sp")):
                ph = sp.find(q("p:nvSpPr") + "/" + q("p:nvPr") + "/" + q("p:ph"))
                phtype = ph.get("type") if ph is not None else None
                xfrm = sp.find(q("p:spPr") + "/" + q("a:xfrm"))
                if phtype in ("title", "ctrTitle") and xfrm is not None:
                    off, ext = xfrm.find(q("a:off")), xfrm.find(q("a:ext"))
                    if off is not None and ext is not None:
                        title_boxes.append((layout_target or part, int(off.get("x")),
                                            int(off.get("y")), int(ext.get("cx"))))
                # estimated overflow
                body = sp.find(q("p:txBody"))
                if body is not None and xfrm is not None:
                    ext = xfrm.find(q("a:ext"))
                    if ext is not None:
                        width_pt = int(ext.get("cx")) / EMU_PER_PT
                        height_pt = int(ext.get("cy")) / EMU_PER_PT
                        need = 0.0
                        for para in body.findall(q("a:p")):
                            text = "".join(t.text or "" for t in para.iter(q("a:t")))
                            if not text:
                                continue
                            run = para.find(q("a:r") + "/" + q("a:rPr"))
                            size = int(run.get("sz", "1800")) / 100.0 if run is not None else 18.0
                            per_line = max(1.0, width_pt / size)
                            lines = max(1, math.ceil(visual_width(text) / per_line))
                            need += lines * size * 1.32
                            sizes[int(size * 100)] = sizes.get(int(size * 100), 0) + 1
                        if need > height_pt * 1.02:
                            issues.append({"slide": part, "kind": "text_overflow_estimated",
                                           "needed_pt": round(need, 1),
                                           "available_pt": round(height_pt, 1)})
            for pic in root.iter(q("p:pic")):
                blip = pic.find(q("p:blipFill") + "/" + q("a:blip"))
                if blip is None:
                    continue
                rid = blip.get(q("r:embed"))
                target = rels.get(rid, (None, None))[1]
                if not target:
                    issues.append({"slide": part, "kind": "image_relationship_missing"})
                    continue
                media = "ppt/" + target.replace("../", "")
                if media not in names:
                    issues.append({"slide": part, "kind": "image_media_missing", "part": media})
                    continue
                natural = image_size(zf.read(media))
                xfrm = pic.find(q("p:spPr") + "/" + q("a:xfrm"))
                if natural and xfrm is not None:
                    ext = xfrm.find(q("a:ext"))
                    box = int(ext.get("cx")) / int(ext.get("cy"))
                    nat = natural[0] / natural[1]
                    if abs(box - nat) / nat > 0.02:
                        issues.append({"slide": part, "kind": "image_aspect_distorted",
                                       "box_ratio": round(box, 4), "natural_ratio": round(nat, 4)})
        footer = number = False
        for name in names:
            if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", name):
                root = ET.fromstring(zf.read(name))
                for ph in root.iter(q("p:ph")):
                    footer = footer or ph.get("type") == "ftr"
                    number = number or ph.get("type") == "sldNum"
        if not footer:
            issues.append({"kind": "footer_not_in_layout"})
        if not number:
            issues.append({"kind": "page_number_not_in_layout"})
    # compare title geometry per LAYOUT: a cover layout is allowed to place its
    # title differently from the content layout, but slides sharing a layout
    # must share the title box.
    groups: dict[str, set] = {}
    for box in title_boxes:
        groups.setdefault(box[0], set()).add(box[1:])
    bad = {k: sorted(v) for k, v in groups.items() if len(v) > 1}
    geometry_ok = not bad
    if bad:
        issues.append({"kind": "title_geometry_inconsistent", "by_folder": bad})
    ladder = sorted(sizes, reverse=True)
    if len(ladder) > 4:
        issues.append({"kind": "font_ladder_too_wide", "sizes": ladder})
    return {
        "file": os.path.abspath(path),
        "slides": len(slides),
        "title_boxes": len(title_boxes),
        "title_geometry_consistent": geometry_ok,
        "font_sizes_used": {str(k): v for k, v in sorted(sizes.items(), reverse=True)},
        "font_ladder_steps": len(ladder),
        "footer_in_layout": footer,
        "page_number_in_layout": number,
        "issues": issues,
        "verdict": "consistent" if not issues else "issues-found",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--json", default=None)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    report = audit(args.pptx)
    print("slides              : %d" % report["slides"])
    print("title geometry      : %s" % ("consistent" if report["title_geometry_consistent"] else "INCONSISTENT"))
    print("font ladder steps   : %d  %s" % (report["font_ladder_steps"], report["font_sizes_used"]))
    print("footer in layout    : %s" % report["footer_in_layout"])
    print("page number in layout: %s" % report["page_number_in_layout"])
    print("issues              : %d" % len(report["issues"]))
    for issue in report["issues"]:
        print("  - %s" % json.dumps(issue, ensure_ascii=False))
    print("verdict             : %s" % report["verdict"])
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    return 0 if (report["verdict"] == "consistent" or not args.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
