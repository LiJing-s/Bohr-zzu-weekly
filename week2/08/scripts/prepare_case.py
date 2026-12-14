#!/usr/bin/env python3
"""Inventory actual inputs, extract page-located text, and bootstrap honest outputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml"}
INSTRUCTION_NAMES = {"case.json", "task.md", "resources.yaml"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def source_id_for(path: Path, digest: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", path.stem).strip("-") or "source"
    return f"{stem[:60]}-{digest[:10]}"


def contract_fields(contract: Any) -> list[str]:
    if isinstance(contract, dict):
        return [str(key) for key in contract]
    if isinstance(contract, list):
        fields: list[str] = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                for key in ("field", "name", "key", "path"):
                    if isinstance(item.get(key), str):
                        fields.append(item[key])
                        break
        return fields
    return []


def case_value(case: dict[str, Any], names: tuple[str, ...]) -> Any:
    for name in names:
        if name in case:
            return case[name]
    for container_name in ("presentation", "constraints", "input", "task", "requirements"):
        container = case.get(container_name)
        if isinstance(container, dict):
            for name in names:
                if name in container:
                    return container[name]
    return None


def bootstrap_result(case: dict[str, Any], output_root: Path) -> None:
    result_path = output_root / "result.json"
    if result_path.exists():
        return
    contract = case.get("output_contract", {})
    case_id = str(case.get("case_id") or case.get("id") or "unknown-case")
    result: dict[str, Any] = {
        "case_id": case_id,
        "status": "partial",
        "output_contract": contract,
        "artifacts": [],
        "sources": [],
        "goal": None,
        "audience": None,
        "outline": None,
        "deck_plan": None,
        "evidence_map": None,
        "qa_prep": None,
        "export_check": None,
        "uncertainty": [
            {
                "code": "pipeline_incomplete",
                "message": "Only input inventory/extraction has run; presentation artifacts are not yet validated.",
            }
        ],
        "change_log": [
            {"action": "bootstrap", "detail": "Created an honest partial result before presentation generation."}
        ],
        "reproducibility": None,
    }
    for field in contract_fields(contract):
        if field not in result:
            result[field] = None
    write_json(result_path, result)


def extract_with_pymupdf(pdf_path: Path, source_id: str, work_root: Path, render: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    import fitz  # type: ignore

    records: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    document = fitz.open(pdf_path)
    if document.needs_pass:
        document.close()
        return [], [], "PDF is encrypted and requires a password"
    page_dir = work_root / "sources" / source_id
    page_dir.mkdir(parents=True, exist_ok=True)
    render_dir = work_root / "rendered_sources" / source_id
    if render:
        render_dir.mkdir(parents=True, exist_ok=True)
    for page_number, page in enumerate(document, start=1):
        text = page.get_text("text", sort=True).replace("\r\n", "\n").replace("\r", "\n")
        relative_text = Path("sources") / source_id / f"page-{page_number:04d}.txt"
        text_path = work_root / relative_text
        text_path.write_text(text, encoding="utf-8")
        line_count = len(text.splitlines())
        rendered = None
        rendered_sha256 = None
        image_path = render_dir / f"page-{page_number:04d}.png"
        if render:
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image_path.parent.mkdir(parents=True, exist_ok=True)
            pixmap.save(image_path)
        if image_path.is_file():
            rendered = str(image_path)
            rendered_sha256 = sha256_file(image_path)
        locator = {"source_id": source_id, "pdf_page": page_number, "line_start": 1, "line_end": max(1, line_count)}
        records.append({"locator": locator, "extraction": "pymupdf-text", "text": text, "text_sha256": sha256_bytes(text.encode("utf-8")), "page_image_path": rendered, "page_image_sha256": rendered_sha256})
        pages.append({"pdf_page": page_number, "text_path": str(text_path), "text_characters": len(text), "line_count": line_count, "rendered_png": rendered})
    document.close()
    return records, pages, None


def extract_with_pdftotext(pdf_path: Path, source_id: str, work_root: Path, render: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    executable = shutil.which("pdftotext")
    if not executable:
        return [], [], "Neither PyMuPDF nor pdftotext is available"
    completed = subprocess.run([executable, "-layout", str(pdf_path), "-"], capture_output=True, timeout=120)
    if completed.returncode != 0:
        return [], [], completed.stderr.decode("utf-8", errors="replace").strip()
    full_text = completed.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    chunks = full_text.split("\f")
    if chunks and not chunks[-1].strip():
        chunks.pop()
    records: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    page_dir = work_root / "sources" / source_id
    page_dir.mkdir(parents=True, exist_ok=True)
    for page_number, text in enumerate(chunks, start=1):
        text_path = page_dir / f"page-{page_number:04d}.txt"
        text_path.write_text(text, encoding="utf-8")
        line_count = len(text.splitlines())
        locator = {"source_id": source_id, "pdf_page": page_number, "line_start": 1, "line_end": max(1, line_count)}
        records.append({"locator": locator, "extraction": "pdftotext-layout", "text": text, "text_sha256": sha256_bytes(text.encode("utf-8"))})
        pages.append({"pdf_page": page_number, "text_path": str(text_path), "text_characters": len(text), "line_count": line_count, "rendered_png": None})
    render_dir = work_root / "rendered_sources" / source_id
    if render:
        renderer = shutil.which("pdftoppm")
        if not renderer:
            return records, pages, "Text extracted but pdftoppm is unavailable for PDF page rendering"
        render_dir.mkdir(parents=True, exist_ok=True)
        prefix = render_dir / "page"
        rendered = subprocess.run([renderer, "-png", "-r", "144", str(pdf_path), str(prefix)], capture_output=True, timeout=240)
        if rendered.returncode != 0:
            return records, pages, rendered.stderr.decode("utf-8", errors="replace").strip()
    for page in pages:
        candidates = []
        for candidate in render_dir.glob("page-*.png"):
            match = re.search(r"(\d+)$", candidate.stem)
            if match and int(match.group(1)) == page["pdf_page"]:
                candidates.append(candidate)
        if candidates:
            selected = sorted(candidates)[0]
            page["rendered_png"] = str(selected)
            records[page["pdf_page"] - 1]["page_image_path"] = str(selected)
            records[page["pdf_page"] - 1]["page_image_sha256"] = sha256_file(selected)
    return records, pages, None


def extract_text_file(path: Path, source_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    try:
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        return [], [], "Text file is not valid UTF-8; inspect with an appropriate parser"
    lines = len(text.splitlines())
    locator = {"source_id": source_id, "pdf_page": 1, "line_start": 1, "line_end": max(1, lines)}
    record = {"locator": locator, "extraction": "utf8-text", "text": text, "text_sha256": sha256_bytes(text.encode("utf-8"))}
    page = {"pdf_page": 1, "text_path": str(path), "text_characters": len(text), "line_count": lines, "rendered_png": None}
    return [record], [page], None


def extract_presentation(path: Path, source_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    from pptx import Presentation  # type: ignore

    prs = Presentation(str(path))
    records: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    for slide_index, slide in enumerate(prs.slides, start=1):
        lines: list[str] = []
        shapes: list[dict[str, Any]] = []
        for shape in slide.shapes:
            text = shape.text.strip() if getattr(shape, "has_text_frame", False) else ""
            if text:
                lines.append(text)
            shapes.append({"shape_id": shape.shape_id, "shape_name": shape.name, "shape_type": str(shape.shape_type), "text": text})
        try:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes = ""
        if notes:
            lines.extend(["Notes", notes])
        text = "\n".join(lines)
        locator = {"source_id": source_id, "pdf_page": slide_index, "slide_index": slide_index, "line_start": 1, "line_end": max(1, len(text.splitlines()))}
        records.append({"locator": locator, "extraction": "pptx", "text": text, "text_sha256": sha256_bytes(text.encode("utf-8"))})
        pages.append({"pdf_page": slide_index, "slide_index": slide_index, "slide_id": slide.slide_id, "layout": slide.slide_layout.name, "text_path": str(path), "text_characters": len(text), "line_count": len(text.splitlines()), "rendered_png": None, "shapes": shapes})
    return records, pages, None


def extract_xlsx(path: Path, source_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    """Read raw XLSX cell values with the standard library; preserve source numbers verbatim."""
    def column_index(reference: str) -> int:
        match = re.match(r"([A-Z]+)", reference.upper())
        if not match:
            raise ValueError(f"Invalid XLSX cell reference: {reference}")
        value = 0
        for character in match.group(1):
            value = value * 26 + ord(character) - ord("A") + 1
        return value

    with zipfile.ZipFile(path) as archive:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in shared_root.findall("{*}si"):
                shared_strings.append("".join(node.text or "" for node in item.iter() if node.tag.rsplit("}", 1)[-1] == "t"))
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        relationship_targets = {node.attrib["Id"]: node.attrib["Target"] for node in relationships}
        records: list[dict[str, Any]] = []
        pages: list[dict[str, Any]] = []
        sheets = workbook.find("{*}sheets")
        if sheets is None:
            return [], [], "XLSX workbook has no sheets collection"
        for sheet_index, sheet in enumerate(list(sheets), start=1):
            relationship_id = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = relationship_targets.get(relationship_id or "")
            if not target:
                return records, pages, f"Missing worksheet relationship for {sheet.attrib.get('name')}"
            sheet_path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
            worksheet = ET.fromstring(archive.read(sheet_path))
            row_values: dict[int, dict[int, str]] = {}
            max_column = 0
            for fallback_row, row in enumerate(worksheet.findall(".//{*}sheetData/{*}row"), start=1):
                row_number = int(row.attrib.get("r", fallback_row))
                values: dict[int, str] = {}
                for cell in row.findall("{*}c"):
                    column = column_index(cell.attrib.get("r", ""))
                    cell_type = cell.attrib.get("t", "n")
                    value_node = cell.find("{*}v")
                    raw_value = value_node.text or "" if value_node is not None else ""
                    if cell_type == "s" and raw_value:
                        value = shared_strings[int(raw_value)]
                    elif cell_type == "inlineStr":
                        value = "".join(node.text or "" for node in cell.iter() if node.tag.rsplit("}", 1)[-1] == "t")
                    elif cell_type == "b":
                        value = "TRUE" if raw_value == "1" else "FALSE"
                    else:
                        value = raw_value
                    values[column] = value
                    max_column = max(max_column, column)
                row_values[row_number] = values
            max_row = max(row_values, default=0)
            rows = ["\t".join(row_values.get(row_number, {}).get(column, "") for column in range(1, max_column + 1)) for row_number in range(1, max_row + 1)]
            text = "\n".join(rows)
            sheet_name = sheet.attrib.get("name", f"Sheet{sheet_index}")
            locator = {"source_id": source_id, "pdf_page": sheet_index, "sheet_name": sheet_name, "line_start": 1, "line_end": max(1, max_row)}
            records.append({"locator": locator, "extraction": "data", "text": text, "text_sha256": sha256_bytes(text.encode("utf-8"))})
            pages.append({"pdf_page": sheet_index, "sheet_name": sheet_name, "text_path": str(path), "text_characters": len(text), "line_count": max_row, "rendered_png": None, "value_semantics": "Raw XLSX cell values; date, number and display formats require actual sheet inspection before interpretation."})
        return records, pages, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--render-pdfs", action="store_true")
    parser.add_argument("--render-source", action="append", default=[], help="Render only this source_id; repeatable")
    args = parser.parse_args()

    case_path = args.case.resolve()
    input_root = args.input_root.resolve()
    work_root = args.work.resolve()
    output_root = args.output.resolve()
    work_root.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)
    case = json.loads(case_path.read_text(encoding="utf-8"))
    if not isinstance(case, dict):
        raise ValueError("case.json must contain an object")
    case_id = str(case.get("case_id") or case.get("id") or "unknown-case")
    bootstrap_result(case, output_root)

    inventory: list[dict[str, Any]] = []
    source_records: list[dict[str, Any]] = []
    source_manifest: list[dict[str, Any]] = []
    for path in sorted(input_root.rglob("*"), key=lambda item: str(item).lower()):
        if path.is_symlink() or not path.is_file():
            continue
        digest = sha256_file(path)
        relative = str(path.relative_to(input_root))
        kind = "instruction" if path.name.lower() in INSTRUCTION_NAMES else "material"
        inventory.append({"path": str(path), "relative_path": relative, "bytes": path.stat().st_size, "sha256": digest, "kind": kind})
        if kind == "instruction":
            continue
        suffix = path.suffix.lower()
        supported = suffix in TEXT_SUFFIXES or suffix in {".pdf", ".pptx", ".potx", ".xlsx"}
        if not supported:
            continue
        source_id = source_id_for(path, digest)
        error = None
        records: list[dict[str, Any]] = []
        pages: list[dict[str, Any]] = []
        render_this_source = args.render_pdfs or source_id in set(args.render_source)
        try:
            if suffix == ".pdf":
                try:
                    records, pages, error = extract_with_pymupdf(path, source_id, work_root, render_this_source)
                except ImportError:
                    records, pages, error = extract_with_pdftotext(path, source_id, work_root, render_this_source)
            elif suffix in {".pptx", ".potx"}:
                records, pages, error = extract_presentation(path, source_id)
            elif suffix == ".xlsx":
                records, pages, error = extract_xlsx(path, source_id)
            else:
                records, pages, error = extract_text_file(path, source_id)
        except Exception as exc:  # preserve honest per-source failure and continue
            error = f"{type(exc).__name__}: {exc}"
        source_records.extend(records)
        empty_pages = [page["pdf_page"] for page in pages if page["text_characters"] == 0]
        source_manifest.append({
            "source_id": source_id,
            "path": str(path),
            "relative_path": relative,
            "sha256": digest,
            "media_type": suffix.lower(),
            "status": "failed" if error and not records else ("warn" if error or empty_pages else "ok"),
            "error": error,
            "pages": pages,
            "empty_text_pages_requiring_visual_or_ocr": empty_pages,
        })

    index_path = work_root / "source_index.jsonl"
    with index_path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in source_records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    write_json(work_root / "source_manifest.json", source_manifest)
    write_json(work_root / "input_inventory.json", inventory)
    contract_snapshot = {
        "case_id": case_id,
        "case": case,
        "presentation_type": case_value(case, ("presentation_type", "report_type", "type")),
        "mode": case_value(case, ("mode", "operation")),
        "goal": case_value(case, ("goal", "objective", "presentation_goal")),
        "audience": case_value(case, ("audience", "audience_profile")),
        "duration_minutes": case_value(case, ("duration_minutes", "duration", "time_limit_minutes")),
        "slide_limit": case_value(case, ("slide_limit", "max_slides", "page_limit")),
        "template_path": case_value(case, ("template_path", "template", "deck_template")),
        "start_deck": case_value(case, ("start_deck", "starting_deck", "deck_path")),
        "output_contract": case.get("output_contract", {}),
        "input_inventory": "input_inventory.json",
    }
    write_json(work_root / "input_contract.json", contract_snapshot)

    result_path = output_root / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["sources"] = [{"source_id": item["source_id"], "path": item["path"], "sha256": item["sha256"], "status": item["status"]} for item in source_manifest]
    write_json(result_path, result)
    print(json.dumps({"case_id": case_id, "files": len(inventory), "sources": len(source_manifest), "page_records": len(source_records), "result": str(result_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"prepare_case failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
