#!/usr/bin/env python3
"""Report actual PowerPoint masters, layouts, placeholders, text and notes."""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from common import sha256_file, write_json

try:
    from pptx import Presentation
    from pptx import __version__ as pptx_version
except ImportError as error:
    raise SystemExit("python-pptx>=1.0 is required: python -m pip install python-pptx") from error


def emu(value):
    return int(value) if value is not None else None


def shape_record(shape) -> dict:
    record = {
        "name": shape.name,
        "shape_type": str(shape.shape_type),
        "left": emu(shape.left),
        "top": emu(shape.top),
        "width": emu(shape.width),
        "height": emu(shape.height),
        "is_placeholder": bool(shape.is_placeholder),
        "has_text_frame": bool(getattr(shape, "has_text_frame", False)),
    }
    if shape.is_placeholder:
        record["placeholder"] = {
            "idx": int(shape.placeholder_format.idx),
            "type": str(shape.placeholder_format.type),
        }
    if getattr(shape, "has_text_frame", False):
        record["text"] = shape.text
        fonts = []
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                font = run.font
                fonts.append({
                    "name": font.name,
                    "size_pt": font.size.pt if font.size else None,
                    "bold": font.bold,
                    "italic": font.italic,
                })
        record["explicit_run_fonts"] = fonts
    return record


def theme_records(path: Path) -> list[dict]:
    themes = []
    with zipfile.ZipFile(path) as archive:
        for name in sorted(item for item in archive.namelist() if item.startswith("ppt/theme/theme") and item.endswith(".xml")):
            root = ET.fromstring(archive.read(name))
            fonts = {}
            colors = {}
            for element in root.iter():
                local = element.tag.rsplit("}", 1)[-1]
                if local in {"majorFont", "minorFont"}:
                    for child in element:
                        if child.tag.rsplit("}", 1)[-1] == "latin":
                            fonts[local] = child.attrib.get("typeface")
                if local in {"dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"}:
                    for child in element:
                        child_local = child.tag.rsplit("}", 1)[-1]
                        if child_local in {"srgbClr", "sysClr"}:
                            colors[local] = child.attrib.get("val") or child.attrib.get("lastClr")
            themes.append({"part": name, "fonts": fonts, "colors": colors})
    return themes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    path = Path(args.pptx).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    prs = Presentation(str(path))
    masters = []
    layouts = []
    for master_index, master in enumerate(prs.slide_masters):
        masters.append({
            "master_index": master_index,
            "name": getattr(master, "name", f"Master {master_index + 1}"),
            "shapes": [shape_record(shape) for shape in master.shapes],
            "layout_indices": [],
        })
        for layout in master.slide_layouts:
            global_index = len(layouts)
            masters[-1]["layout_indices"].append(global_index)
            layouts.append({
                "layout_index": global_index,
                "master_index": master_index,
                "partname": str(layout.part.partname),
                "name": layout.name,
                "placeholders": [shape_record(shape) for shape in layout.placeholders],
                "shapes": [shape_record(shape) for shape in layout.shapes],
            })
    slides = []
    for index, slide in enumerate(prs.slides, 1):
        layout_index = next(
            (item["layout_index"] for item in layouts if item["partname"] == str(slide.slide_layout.part.partname)),
            None,
        )
        title = slide.shapes.title.text if slide.shapes.title is not None else ""
        notes = ""
        if slide.has_notes_slide:
            try:
                notes = slide.notes_slide.notes_text_frame.text
            except (AttributeError, ValueError):
                notes = ""
        slides.append({
            "slide_index": index,
            "layout_name": slide.slide_layout.name,
            "layout_index": layout_index,
            "title": title,
            "notes": notes,
            "shapes": [shape_record(shape) for shape in slide.shapes],
        })
    report = {
        "schema_version": "1.0",
        "path": str(path),
        "sha256": sha256_file(path),
        "python_pptx_version": pptx_version,
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
        "slide_count": len(prs.slides),
        "masters": masters,
        "layouts": layouts,
        "slides": slides,
        "themes": theme_records(path),
        "notes": "Layout indices refer to the layouts array in this file, not always to Presentation.slide_layouts. Resolve by master and layout name or partname.",
    }
    write_json(args.out, report)
    print(json.dumps({"status": "success", "slides": len(slides), "masters": len(masters), "layouts": len(layouts), "output": str(Path(args.out).resolve())}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
