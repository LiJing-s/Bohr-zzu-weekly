#!/usr/bin/env python3
"""Read actual case inputs and cache source text/media without interpreting claims."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Iterable

from PIL import Image
from pptx import Presentation

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import SkillError, bounds_emu, load_json, resolve_existing, sha256_file, write_failure_result, write_json  # noqa: E402


def enum_name(value: Any) -> str:
    return str(getattr(value, "name", value) or "")


def walk_values(value: Any) -> Iterable[Any]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield item
            yield from walk_values(item)
    elif isinstance(value, list):
        for item in value:
            yield item
            yield from walk_values(item)


def extract_pdf(path: Path, text_dir: Path, pages_dir: Path | None = None, dpi: int = 144) -> dict[str, Any]:
    import fitz
    document = fitz.open(path)
    try:
        if document.needs_pass:
            raise SkillError(f"Password-protected PDF requires an authorized readable input: {path}")
        chunks = []
        page_records = []
        for index in range(document.page_count):
            page = document.load_page(index)
            text = page.get_text("text", sort=True)
            marker = f"===== SOURCE PAGE {index + 1} ====="
            chunks.extend([marker, text])
            record: dict[str, Any] = {"page_index": index + 1, "character_count": len(text), "width_pt": round(page.rect.width, 3), "height_pt": round(page.rect.height, 3)}
            page_text_path = text_dir / f"{path.stem}_pages" / f"page_{index + 1:03d}.txt"
            page_text_path.parent.mkdir(parents=True, exist_ok=True)
            page_text_path.write_text(text, encoding="utf-8", newline="\n")
            record["text_path"] = str(page_text_path)
            if pages_dir is not None:
                destination = pages_dir / f"page_{index + 1:03d}.png"
                destination.parent.mkdir(parents=True, exist_ok=True)
                page.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72), alpha=False).save(destination)
                record["rendered_png"] = str(destination)
            page_records.append(record)
        destination = text_dir / f"{path.stem}.txt"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text("\n".join(chunks), encoding="utf-8", newline="\n")
        return {"page_count": document.page_count, "text_path": str(destination), "pages": page_records, "ocr_status": "not_run", "ocr_note": "Run the runtime OCR tool on low-text pages and figure labels; do not infer missing text."}
    finally:
        document.close()


def extract_shape(shape: Any, media_dir: Path, page_index: int, shape_index: int) -> dict[str, Any]:
    record: dict[str, Any] = {
        "shape_index": shape_index,
        "shape_id": int(shape.shape_id),
        "name": str(shape.name),
        "shape_type": enum_name(shape.shape_type),
        "bounds": bounds_emu(shape),
        "is_placeholder": bool(shape.is_placeholder),
        "placeholder_index": int(shape.placeholder_format.idx) if shape.is_placeholder else None,
        "placeholder_type": enum_name(shape.placeholder_format.type) if shape.is_placeholder else None,
        "text": shape.text if shape.has_text_frame else None,
        "warnings": [],
    }
    if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
        try:
            image = shape.image
            digest = hashlib.sha256(image.blob).hexdigest()
            destination = media_dir / f"source_page_{page_index:03d}_shape_{shape_index:02d}_{digest[:12]}.{image.ext}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(image.blob)
            record["image"] = {"path": str(destination), "sha256": digest, "content_type": image.content_type, "pixel_size": list(image.size), "crop": {side: float(getattr(shape, "crop_" + side)) for side in ("left", "top", "right", "bottom")}}
        except Exception as exc:
            record["warnings"].append(f"Picture extraction failed: {exc}")
    if getattr(shape, "has_table", False):
        record["table"] = [[cell.text for cell in row.cells] for row in shape.table.rows]
    if getattr(shape, "has_chart", False):
        try:
            chart = shape.chart
            series = []
            for item in chart.series:
                values = list(item.values) if hasattr(item, "values") else []
                series.append({"name": str(item.name), "values": [None if value is None else float(value) for value in values]})
            record["chart"] = {"chart_type": enum_name(chart.chart_type), "series": series, "note": "Preserve the original chart object or verify every value against the source; extraction alone does not prove editability."}
        except Exception as exc:
            record["warnings"].append(f"Chart extraction incomplete: {exc}")
    if shape.shape_type == 6:  # GROUP
        record["children"] = [extract_shape(child, media_dir, page_index, index) for index, child in enumerate(shape.shapes)]
    return record


def extract_deck(path: Path, work: Path) -> dict[str, Any]:
    prs = Presentation(str(path))
    media_dir = work / "source_deck_media"
    slides = []
    for page_index, slide in enumerate(prs.slides, start=1):
        try:
            notes = slide.notes_slide.notes_text_frame.text
        except Exception:
            notes = None
        slides.append({
            "page_index": page_index,
            "slide_name": slide._element.cSld.get("name"),
            "layout_name": slide.slide_layout.name,
            "layout_partname": str(slide.slide_layout.part.partname),
            "shapes": [extract_shape(shape, media_dir, page_index, shape_index) for shape_index, shape in enumerate(slide.shapes)],
            "notes": notes,
        })
    result = {"source_deck": str(path), "source_deck_sha256": sha256_file(path), "slide_width_emu": int(prs.slide_width), "slide_height_emu": int(prs.slide_height), "slides": slides, "warnings": ["Grouped/SmartArt/OLE content may require the original editable source; preserve it or record limitations."]}
    write_json(work / "source_deck_content.json", result)
    return result


def inventory_file(path: Path, role: str, work: Path, render_pdf: bool, dpi: int) -> dict[str, Any]:
    suffix = path.suffix.lower()
    record: dict[str, Any] = {"role": role, "path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size, "suffix": suffix, "status": "read"}
    if suffix == ".pdf":
        pages_dir = work / "source_pages" / path.stem if render_pdf else None
        record["pdf"] = extract_pdf(path, work / "source_text", pages_dir, dpi)
    elif suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}:
        with Image.open(path) as image:
            record["image"] = {"pixel_size": list(image.size), "mode": image.mode, "format": image.format, "exif_orientation": image.getexif().get(274, 1)}
    elif suffix in {".pptx", ".potx"}:
        record["deck"] = extract_deck(path, work)
    elif suffix in {".svg", ".emf", ".wmf"}:
        record["vector"] = {"status": "source_preserved", "note": "Inspect actual view box and renderer support before placement."}
    elif suffix in {".csv", ".tsv", ".txt", ".md", ".json"}:
        record["text_preview"] = path.read_text(encoding="utf-8-sig")[:20000]
    else:
        record["status"] = "unparsed"
        record["warning"] = "No generic parser claimed; use the documented runtime tool for this actual file type."
    return record


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, help="Actual case.json")
    parser.add_argument("--task", help="Actual task.md; copied into the work audit trail")
    parser.add_argument("--template", help="Explicit template path selected from case/task")
    parser.add_argument("--start-deck", help="Explicit source deck for migration/repair")
    parser.add_argument("--source", action="append", default=[], help="Actual source file; repeat for each input")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", help="Final output directory for source inventory and early failure result")
    parser.add_argument("--render-pdf", action="store_true", help="Also render every PDF page at --dpi")
    parser.add_argument("--dpi", type=int, default=144)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        case_path = Path(args.case).expanduser().resolve(strict=True)
        case = load_json(case_path)
        work = Path(args.work).expanduser().resolve(strict=False)
        work.mkdir(parents=True, exist_ok=True)
        bases = [case_path.parent, Path("/input") if Path("/input").is_dir() else case_path.parent]
        template_raw = args.template or case.get("template") or case.get("template_path")
        if not template_raw:
            raise SkillError("Template path is unresolved; pass --template after reading case.json and task.md")
        template = resolve_existing(template_raw, bases)
        start_deck_raw = args.start_deck or case.get("start_deck") or case.get("source_deck")
        start_deck = resolve_existing(start_deck_raw, bases) if start_deck_raw else None
        sources_raw = list(args.source)
        if not sources_raw:
            allowed = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg", ".emf", ".wmf", ".csv", ".tsv", ".txt", ".md", ".json", ".pptx"}
            case_sources = {key: value for key, value in case.items() if key != "output_contract"}
            for value in walk_values(case_sources):
                if isinstance(value, str) and "://" not in value and Path(value).suffix.lower() in allowed:
                    try:
                        candidate = resolve_existing(value, bases)
                    except SkillError as exc:
                        raise SkillError(f"Declared input is missing: {value}") from exc
                    if candidate not in {template, start_deck} and candidate != case_path:
                        sources_raw.append(str(candidate))
        sources = []
        seen = set()
        for raw in sources_raw:
            path = resolve_existing(raw, bases)
            if path not in seen and path not in {template, start_deck}:
                sources.append(path)
                seen.add(path)
        if not sources:
            raise SkillError("No actual research sources were resolved; pass --source explicitly after reading the case")
        inventory = [inventory_file(template, "template", work, False, args.dpi)]
        if start_deck:
            inventory.append(inventory_file(start_deck, "start_deck", work, False, args.dpi))
        inventory += [inventory_file(path, "source", work, args.render_pdf, args.dpi) for path in sources]
        task_snapshot = None
        if args.task:
            task_path = resolve_existing(args.task, bases)
            task_snapshot = work / "task_snapshot.md"
            task_snapshot.write_text(task_path.read_text(encoding="utf-8-sig"), encoding="utf-8-sig", newline="\n")
        contract = {"case_id": case.get("case_id"), "task_type": case.get("task_type") or case.get("mode"), "template": str(template), "start_deck": str(start_deck) if start_deck else None, "sources": [str(path) for path in sources], "output_contract": copy.deepcopy(case.get("output_contract", {})), "case_snapshot": copy.deepcopy(case), "task_snapshot": str(task_snapshot) if task_snapshot else None}
        write_json(work / "input_contract.json", contract)
        source_inventory = {"case_id": case.get("case_id"), "inputs": inventory, "uncertainty": ["OCR is not inferred from PDF text extraction; run it for image-only pages and figures when needed.", "Roles are explicit paths from case/task, not semantic guesses from filenames."]}
        write_json(work / "source_inventory.json", source_inventory)
        if args.output:
            output = Path(args.output).expanduser().resolve(strict=False)
            output.mkdir(parents=True, exist_ok=True)
            write_json(output / "source_inventory.json", source_inventory)
            write_json(output / "input_contract.json", contract)
        print(json.dumps({"status": "success", "source_inventory": str(work / "source_inventory.json"), "source_count": len(sources)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"extract_sources.py: {exc}", file=sys.stderr)
        try:
            case = load_json(args.case) if args.case else {}
            output = args.output or ("/app/output" if Path("/app").is_dir() else str(Path(args.work) / "failure_output"))
            write_failure_result(output, case if isinstance(case, dict) else {}, exc, "input_extraction")
        except Exception as failure_error:
            print(f"extract_sources.py: unable to write failed result: {failure_error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
