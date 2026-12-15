"""Audit slide -> layout -> master -> theme inheritance in a .pptx.

Prints, for every slide, which layout it references, which placeholders it
uses, and how many run-level formatting overrides it carries. A deck that truly
applies a template has few overrides and a layout relationship on every slide.

Usage
  python3 check_inheritance.py deck.pptx [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pptx_ooxml import PKG, q  # noqa: E402


def rels_name(part: str) -> str:
    head, tail = part.rsplit("/", 1)
    return "%s/_rels/%s.rels" % (head, tail)


def read_rels(zf: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    name = rels_name(part)
    if name not in zf.namelist():
        return {}
    out = {}
    for rel in ET.fromstring(zf.read(name)).findall("{%s}Relationship" % PKG):
        out[rel.get("Id")] = (rel.get("Type").rsplit("/", 1)[-1], rel.get("Target"))
    return out


def resolve(base_part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    parts: list[str] = []
    for segment in ("%s/%s" % (base_part.rsplit("/", 1)[0], target)).split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if parts:
                parts.pop()
            continue
        parts.append(segment)
    return "/".join(parts)


def audit(path: str) -> dict:
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        pres_rels = read_rels(zf, "ppt/presentation.xml")
        slides = []
        sld_id_lst = pres.find(q("p:sldIdLst"))
        for sld in (sld_id_lst if sld_id_lst is not None else []):
            rid = sld.get(q("r:id"))
            target = pres_rels.get(rid, (None, None))[1]
            if not target:
                continue
            part = resolve("ppt/presentation.xml", target)
            if part not in names:
                continue
            rels = read_rels(zf, part)
            layout = None
            for _rid, (kind, tgt) in rels.items():
                if kind == "slideLayout":
                    layout = resolve(part, tgt)
            root = ET.fromstring(zf.read(part))
            placeholders, overrides = [], 0
            for sp in root.iter(q("p:sp")):
                ph = sp.find(q("p:nvSpPr") + "/" + q("p:nvPr") + "/" + q("p:ph"))
                if ph is not None:
                    placeholders.append({"type": ph.get("type", "body"), "idx": ph.get("idx", "0")})
                for rpr in sp.iter(q("a:rPr")):
                    if rpr.get("sz") or rpr.find(q("a:latin")) is not None or rpr.find(q("a:solidFill")) is not None:
                        overrides += 1
            slides.append({"part": part, "layout": layout, "placeholders": placeholders,
                           "run_overrides": overrides})
        masters = sorted(n for n in names if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n))
        layouts = sorted(n for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n))
        themes = sorted(n for n in names if re.match(r"ppt/theme/theme\d+\.xml$", n))
        notes = sorted(n for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n))
    missing = [s["part"] for s in slides if not s["layout"]]
    return {
        "file": os.path.abspath(path),
        "slides": slides,
        "masters": masters,
        "layouts": layouts,
        "themes": themes,
        "notes_slides": notes,
        "slides_without_layout": missing,
        "verdict": "inheritance-ok" if slides and not missing else "inheritance-broken",
        "total_run_overrides": sum(s["run_overrides"] for s in slides),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    report = audit(args.pptx)
    print("file                 : %s" % report["file"])
    print("slides               : %d" % len(report["slides"]))
    print("layouts in file      : %d" % len(report["layouts"]))
    print("masters in file      : %d" % len(report["masters"]))
    print("themes in file       : %d" % len(report["themes"]))
    print("notes slides         : %d" % len(report["notes_slides"]))
    print("slides w/o layout    : %s" % (report["slides_without_layout"] or "none"))
    print("run-level overrides  : %d" % report["total_run_overrides"])
    print("verdict              : %s" % report["verdict"])
    for slide in report["slides"]:
        ph = ",".join(p["type"] for p in slide["placeholders"]) or "-"
        print("  %-24s layout=%-38s ph=[%s] overrides=%d"
              % (slide["part"].rsplit("/", 1)[-1], (slide["layout"] or "NONE").rsplit("/", 1)[-1],
                 ph, slide["run_overrides"]))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    return 0 if report["verdict"] == "inheritance-ok" else 1


if __name__ == "__main__":
    sys.exit(main())
