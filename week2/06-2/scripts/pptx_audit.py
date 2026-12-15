#!/usr/bin/env python3
"""Audit PPTX OOXML for structure, notes, geometry and obvious editability risks."""

import argparse
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET


NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/package/2006/relationships",
}
EMU_PER_POINT = 12700
PLACEHOLDER_RE = re.compile(r"lorem|ipsum|click to add|double.click to|add title|add text|xxxx|占位符|单击此处", re.I)
SOURCE_RE = re.compile(r"evidence|source|fig\.?|figure|table|equation|section|supplement|doi|pdf\s*p|p\.\s*\d+|图\s*\d|表\s*\d|证据|来源", re.I)
SHAPE_TAGS = {
    "sp": "text", "pic": "picture", "graphicFrame": "graphic_frame",
    "grpSp": "group", "cxnSp": "connector"
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True, type=Path)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--strict", action="store_true", help="Treat warnings as a failing audit.")
    return parser.parse_args()


def natural_slide(path):
    match = re.search(r"slide(\d+)\.xml$", path)
    return int(match.group(1)) if match else 10**9


def add(items, code, message, **details):
    items.append({"code": code, "message": message, **details})


def shape_name(shape):
    descriptors = shape.findall(".//p:cNvPr", NS)
    return descriptors[0].get("name", "unnamed") if descriptors else "unnamed"


def shape_geometry(shape, kind):
    if kind == "graphic_frame":
        transform = shape.find("./p:xfrm", NS)
    elif kind == "group":
        transform = shape.find("./p:grpSpPr/a:xfrm", NS)
    else:
        transform = shape.find("./p:spPr/a:xfrm", NS)
    if transform is None:
        return None
    offset = transform.find("./a:off", NS)
    extent = transform.find("./a:ext", NS)
    if offset is None or extent is None:
        return None
    try:
        return [int(offset.get("x")), int(offset.get("y")), int(extent.get("cx")), int(extent.get("cy"))]
    except (TypeError, ValueError):
        return None


def read_xml(archive, path):
    return ET.fromstring(archive.read(path))


def metadata(archive, names):
    presentation = read_xml(archive, "ppt/presentation.xml")
    slide_size = presentation.find("./p:sldSz", NS)
    dimensions = [int(slide_size.get("cx")), int(slide_size.get("cy"))] if slide_size is not None else None
    return {
        "slide_size_emu": dimensions,
        "slide_masters": len([n for n in names if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml", n)]),
        "slide_layouts": len([n for n in names if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", n)]),
        "themes": len([n for n in names if re.fullmatch(r"ppt/theme/theme\d+\.xml", n)]),
    }


def notes_for_slide(archive, names, slide_path, slide_index):
    base = PurePosixPath(slide_path)
    rel_path = str(base.parent / "_rels" / (base.name + ".rels"))
    if rel_path not in names:
        return {"status": "missing", "text_chars": 0, "path": None}
    relationships = read_xml(archive, rel_path)
    target = None
    for relation in relationships:
        if relation.get("Type", "").endswith("/notesSlide"):
            target = relation.get("Target")
            break
    if not target:
        return {"status": "missing", "text_chars": 0, "path": None}
    if target.startswith("/"):
        note_path = posixpath.normpath(target.lstrip("/"))
    else:
        note_path = posixpath.normpath(posixpath.join(str(base.parent), target))
    if note_path not in names:
        return {"status": "broken_relationship", "text_chars": 0, "path": note_path}
    root = read_xml(archive, note_path)
    pieces = [node.text or "" for node in root.findall(".//a:t", NS)]
    useful = " ".join(piece.strip() for piece in pieces if piece.strip() and piece.strip() != str(slide_index))
    return {
        "status": "present" if len(useful) >= 20 else "present_but_empty",
        "text_chars": len(useful),
        "path": note_path,
        "text_preview": useful[:300],
    }


def inspect(path):
    errors, warnings, slides = [], [], []
    with zipfile.ZipFile(path) as archive:
        bad_member = archive.testzip()
        if bad_member:
            add(errors, "corrupt_zip_member", f"CRC check failed: {bad_member}")
        names = set(archive.namelist())
        for required in ("[Content_Types].xml", "ppt/presentation.xml"):
            if required not in names:
                add(errors, "missing_package_part", f"Required package part missing: {required}")
                return {"errors": errors, "warnings": warnings, "slides": slides, "metadata": {}}
        info = metadata(archive, names)
        slide_paths = sorted(
            [n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
            key=natural_slide,
        )
        if not slide_paths:
            add(errors, "no_slides", "No slide XML parts found.")
        dimensions = info["slide_size_emu"]
        for index, slide_path in enumerate(slide_paths, 1):
            root = read_xml(archive, slide_path)
            tree = root.find("./p:cSld/p:spTree", NS)
            slide = {
                "slide_index": index,
                "path": slide_path,
                "shape_count": 0,
                "text_shapes": 0,
                "pictures": 0,
                "graphic_frames": 0,
                "text_chars": 0,
                "text_preview": "",
                "min_explicit_font_pt": None,
                "source_cue_detected": False,
                "geometry_inherited_count": 0,
                "notes": {},
            }
            if tree is None:
                add(errors, "slide_tree_missing", "Slide has no shape tree.", slide=index)
                slides.append(slide)
                continue
            texts, sizes = [], []
            for shape in list(tree):
                local = shape.tag.rsplit("}", 1)[-1]
                if local not in SHAPE_TAGS:
                    continue
                kind = SHAPE_TAGS[local]
                slide["shape_count"] += 1
                if kind == "picture":
                    slide["pictures"] += 1
                if kind == "graphic_frame":
                    slide["graphic_frames"] += 1
                shape_text = " ".join((node.text or "").strip() for node in shape.findall(".//a:t", NS) if (node.text or "").strip())
                if shape_text:
                    slide["text_shapes"] += 1
                    slide["text_chars"] += len(shape_text)
                    texts.append(shape_text)
                    if PLACEHOLDER_RE.search(shape_text):
                        add(errors, "placeholder_text", f"Residual placeholder text in {shape_name(shape)!r}.", slide=index)
                for node in shape.findall(".//*[@sz]", NS):
                    if node.tag.rsplit("}", 1)[-1] in ("rPr", "defRPr", "endParaRPr"):
                        try:
                            sizes.append(int(node.get("sz")) / 100)
                        except (TypeError, ValueError):
                            pass
                geometry = shape_geometry(shape, kind)
                if geometry is None:
                    slide["geometry_inherited_count"] += 1
                elif dimensions:
                    x, y, width, height = geometry
                    slide_w, slide_h = dimensions
                    tolerance = 1000
                    outside = x < -tolerance or y < -tolerance or x + width > slide_w + tolerance or y + height > slide_h + tolerance
                    if outside:
                        target = errors if shape_text else warnings
                        add(target, "off_slide_text" if shape_text else "off_slide_object",
                            f"Shape {shape_name(shape)!r} exceeds slide bounds; verify intentional bleed or clipping.",
                            slide=index, geometry_emu=geometry)
                    if kind == "picture" and not shape_text and width * height >= slide_w * slide_h * 0.90 and slide["text_chars"] < 20:
                        add(warnings, "full_slide_image", "A large image may be replacing editable slide content.", slide=index)
            joined = " | ".join(texts)
            slide["text_preview"] = joined[:800]
            slide["min_explicit_font_pt"] = min(sizes) if sizes else None
            slide["source_cue_detected"] = bool(SOURCE_RE.search(joined))
            if sizes and min(sizes) < 8:
                add(errors, "tiny_text", f"Explicit text size {min(sizes):.2f} pt is below 8 pt.", slide=index)
            elif sizes and min(sizes) < 10:
                add(warnings, "small_text", f"Explicit text size {min(sizes):.2f} pt needs legibility review.", slide=index)
            if slide["text_chars"] > 1000:
                add(warnings, "dense_slide", f"Slide contains {slide['text_chars']} text characters.", slide=index)
            if index > 1 and not slide["source_cue_detected"]:
                add(warnings, "source_cue_not_detected", "No recognizable visible source cue; confirm citation manually.", slide=index)
            slide["notes"] = notes_for_slide(archive, names, slide_path, index)
            if slide["notes"]["status"] != "present":
                add(errors, "notes_missing", f"Speaker notes state: {slide['notes']['status']}.", slide=index)
            slides.append(slide)
        return {"errors": errors, "warnings": warnings, "slides": slides, "metadata": info}


def main():
    args = parse_args()
    report = {"schema_version": "1.0", "pptx": str(args.pptx), "scope":
              "Static OOXML checks only; overlap, font substitution, scientific accuracy and visual fidelity need rendering review."}
    try:
        report.update(inspect(args.pptx))
        if args.template:
            with zipfile.ZipFile(args.template) as template_archive:
                template_info = metadata(template_archive, set(template_archive.namelist()))
            report["template"] = str(args.template)
            report["template_metadata"] = template_info
            current = report.get("metadata", {})
            if current.get("slide_size_emu") != template_info.get("slide_size_emu"):
                add(report["errors"], "slide_size_changed", "Output slide dimensions differ from the supplied template.")
            if current.get("slide_masters", 0) < template_info.get("slide_masters", 0):
                add(report["warnings"], "master_count_reduced", "Output exposes fewer slide masters than the template; inspect template preservation.")
        report["slide_count"] = len(report.get("slides", []))
        report["notes_present_count"] = sum(s.get("notes", {}).get("status") == "present" for s in report.get("slides", []))
        report["status"] = "failed" if report["errors"] else "passed_with_warnings" if report["warnings"] else "passed"
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError, ValueError) as exc:
        report["status"] = "failed"
        report.setdefault("errors", []).append({"code": "audit_exception", "message": str(exc)})
        report.setdefault("warnings", [])
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "errors": len(report.get("errors", [])),
                      "warnings": len(report.get("warnings", [])),
                      "slides": report.get("slide_count", 0), "report": str(args.report)}, ensure_ascii=False))
    return 1 if report.get("errors") or (args.strict and report.get("warnings")) else 0


if __name__ == "__main__":
    raise SystemExit(main())

