#!/usr/bin/env python3
"""Extract real sources into stable units, coverage checks, and translation batches."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

TEXT_SUFFIXES = {".txt", ".md", ".rst", ".tex"}
SCHEMA_VERSION = "source-units/v2"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract PDF/text sources without translating or discarding content."
    )
    parser.add_argument("--input-dir", default="/input", help="Runtime input directory")
    parser.add_argument("--work-dir", default="/app/work", help="Writable working directory")
    parser.add_argument(
        "--source",
        action="append",
        default=[],
        help="Specific PDF/text file; repeat to process multiple files",
    )
    parser.add_argument(
        "--pages",
        default="",
        help="Optional PDF page scope such as 1-3,5; applied to every selected PDF",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=3200,
        help="Maximum source characters per unit (minimum 400)",
    )
    parser.add_argument(
        "--batch-chars",
        type=int,
        default=6000,
        help="Soft source-character budget per translation batch (minimum 1000)",
    )
    parser.add_argument(
        "--batch-units",
        type=int,
        default=4,
        help="Maximum units per translation batch (minimum 1)",
    )
    return parser.parse_args()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_pages(specification: str) -> set[int] | None:
    if not specification.strip():
        return None
    pages: set[int] = set()
    for item in specification.split(","):
        item = item.strip()
        if not item:
            continue
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", item)
        if not match:
            raise ValueError(f"Invalid --pages item: {item!r}")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start:
            raise ValueError(f"Invalid --pages range: {item!r}")
        pages.update(range(start, end + 1))
    if not pages:
        raise ValueError("--pages did not select any pages")
    return pages


def read_text(path: Path) -> tuple[str, str | None]:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig"), None
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace"), "Invalid UTF-8 bytes were replaced"


def run_pdftotext(path: Path, mode: str = "reading") -> str:
    if not shutil.which("pdftotext"):
        raise RuntimeError("pdftotext is not installed or not on PATH")
    if mode not in {"reading", "layout", "raw"}:
        raise ValueError(f"Unsupported pdftotext mode: {mode}")
    command = ["pdftotext", "-enc", "UTF-8"]
    if mode == "layout":
        command.append("-layout")
    elif mode == "raw":
        command.append("-raw")
    command.extend([str(path), "-"])
    completed = subprocess.run(command, capture_output=True, check=False)
    if completed.returncode != 0:
        message = completed.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"pdftotext {mode} mode failed for {path}: {message}")
    return completed.stdout.decode("utf-8", errors="replace")


def split_oversize(text: str, limit: int) -> list[str]:
    chunks: list[str] = []
    remaining = text.strip()
    while len(remaining) > limit:
        window = remaining[: limit + 1]
        candidates = [window.rfind("\n")]
        for delimiter in (". ", "! ", "? ", "; ", "。", "！", "？", "；", " "):
            position = window.rfind(delimiter)
            candidates.append(position + len(delimiter) if position >= 0 else -1)
        cut = max(candidates)
        if cut < max(1, int(limit * 0.55)):
            cut = limit
        piece = remaining[:cut].strip()
        if piece:
            chunks.append(piece)
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def segment_text(text: str, limit: int) -> list[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = re.split(r"\n\s*\n", normalized)
    units: list[str] = []
    for paragraph in paragraphs:
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= limit:
            units.append(paragraph)
        else:
            units.extend(split_oversize(paragraph, limit))
    return units


def text_layer_coverage(source_text: str, units: list[dict[str, object]]) -> dict[str, object]:
    """Check segmentation loss only; this does not prove coverage of PDF visual objects."""
    source_normalized = re.sub(r"\s+", "", source_text)
    units_normalized = re.sub(r"\s+", "", "".join(str(unit["text"]) for unit in units))
    return {
        "source_non_whitespace_chars": len(source_normalized),
        "unit_non_whitespace_chars": len(units_normalized),
        "exact_non_whitespace_sequence_match": source_normalized == units_normalized,
        "source_sha256": hashlib.sha256(source_normalized.encode("utf-8")).hexdigest(),
        "units_sha256": hashlib.sha256(units_normalized.encode("utf-8")).hexdigest(),
        "scope_note": "Checks extracted text segmentation, not images, formulas, tables, OCR, or PDF reading order.",
    }


def build_translation_plan(
    units: list[dict[str, object]], batch_chars: int, batch_units: int
) -> list[dict[str, object]]:
    batches: list[dict[str, object]] = []
    current: list[dict[str, object]] = []
    current_chars = 0

    def flush() -> None:
        nonlocal current, current_chars
        if not current:
            return
        batches.append(
            {
                "batch_id": f"B{len(batches) + 1:03d}",
                "unit_ids": [unit["unit_id"] for unit in current],
                "source_char_count": current_chars,
                "first_unit": current[0]["unit_id"],
                "last_unit": current[-1]["unit_id"],
            }
        )
        current = []
        current_chars = 0

    for unit in units:
        unit_chars = int(unit["char_count"])
        if current and (
            len(current) >= batch_units or current_chars + unit_chars > batch_chars
        ):
            flush()
        current.append(unit)
        current_chars += unit_chars
    flush()
    return batches


def discover_sources(input_dir: Path, explicit: list[str]) -> list[Path]:
    if explicit:
        paths = [Path(item).expanduser().resolve() for item in explicit]
    else:
        paths = []
        for path in input_dir.rglob("*"):
            if not path.is_file() or path.name.startswith("."):
                continue
            if path.name.lower() in {"case.json", "task.md"}:
                continue
            if path.suffix.lower() in TEXT_SUFFIXES | {".pdf"}:
                paths.append(path.resolve())
        paths.sort(key=lambda item: str(item))
    if not paths:
        raise ValueError("No supported source files found; use --source for explicit input")
    for path in paths:
        if not path.is_file():
            raise ValueError(f"Source is not a readable file: {path}")
        if path.suffix.lower() not in TEXT_SUFFIXES | {".pdf"}:
            raise ValueError(f"Unsupported source type: {path}")
    return paths


def main() -> int:
    args = parse_args()
    if args.max_chars < 400:
        print("error: --max-chars must be at least 400", file=sys.stderr)
        return 2
    if args.batch_chars < 1000 or args.batch_units < 1:
        print("error: --batch-chars must be >=1000 and --batch-units >=1", file=sys.stderr)
        return 2
    input_dir = Path(args.input_dir).resolve()
    work_dir = Path(args.work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        selected_pages = parse_pages(args.pages)
        sources = discover_sources(input_dir, args.source)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    all_units: list[dict[str, object]] = []
    source_records: list[dict[str, object]] = []
    global_warnings: list[str] = []

    for document_index, source in enumerate(sources, start=1):
        document_id = f"D{document_index:03d}"
        record: dict[str, object] = {
            "document_id": document_id,
            "path": str(source),
            "sha256": None,
            "kind": source.suffix.lower().lstrip("."),
            "status": "pending",
            "unit_count": 0,
        }
        warnings: list[str] = []
        selected_text_parts: list[str] = []
        try:
            raw_bytes = source.read_bytes()
            source_hash = sha256_bytes(raw_bytes)
            record["sha256"] = source_hash
            if source.suffix.lower() == ".pdf":
                extracted = run_pdftotext(source)
                layout_text = run_pdftotext(source, mode="layout")
                layout_path = work_dir / "layout" / f"{document_id}.layout.txt"
                layout_path.parent.mkdir(parents=True, exist_ok=True)
                layout_path.write_text(layout_text, encoding="utf-8")
                record["layout_text"] = str(layout_path)
                try:
                    raw_text = run_pdftotext(source, mode="raw")
                    raw_path = work_dir / "variants" / f"{document_id}.raw.txt"
                    raw_path.parent.mkdir(parents=True, exist_ok=True)
                    raw_path.write_text(raw_text, encoding="utf-8")
                    record["raw_text"] = str(raw_path)
                except RuntimeError as exc:
                    warnings.append(str(exc))
                pages = extracted.split("\f")
                while pages and not pages[-1].strip():
                    pages.pop()
                if not pages:
                    pages = [""]
                record["page_count"] = len(pages)
                empty_pages: list[int] = []
                for page_number, page_text in enumerate(pages, start=1):
                    if selected_pages is not None and page_number not in selected_pages:
                        continue
                    selected_text_parts.append(page_text)
                    if not page_text.strip():
                        empty_pages.append(page_number)
                        continue
                    pieces = segment_text(page_text, args.max_chars)
                    for unit_index, piece in enumerate(pieces, start=1):
                        unit_id = f"{document_id}-P{page_number:04d}-U{unit_index:03d}"
                        all_units.append(
                            {
                                "unit_id": unit_id,
                                "document_id": document_id,
                                "source_path": str(source),
                                "source_sha256": source_hash,
                                "page": page_number,
                                "unit_index": unit_index,
                                "text": piece,
                                "char_count": len(piece),
                                "sha256": hashlib.sha256(piece.encode("utf-8")).hexdigest(),
                            }
                        )
                record["empty_pages_in_scope"] = empty_pages
                if empty_pages:
                    warnings.append(
                        "No text layer extracted for pages: "
                        + ",".join(str(page) for page in empty_pages)
                    )
            else:
                text, decoding_warning = read_text(source)
                if decoding_warning:
                    warnings.append(decoding_warning)
                selected_text_parts = [text]
                pieces = segment_text(text, args.max_chars)
                record["page_count"] = None
                for unit_index, piece in enumerate(pieces, start=1):
                    unit_id = f"{document_id}-S0001-U{unit_index:03d}"
                    all_units.append(
                        {
                            "unit_id": unit_id,
                            "document_id": document_id,
                            "source_path": str(source),
                            "source_sha256": source_hash,
                            "page": None,
                            "unit_index": unit_index,
                            "text": piece,
                            "char_count": len(piece),
                            "sha256": hashlib.sha256(piece.encode("utf-8")).hexdigest(),
                        }
                    )
            document_units = [
                unit for unit in all_units if unit["document_id"] == document_id
            ]
            record["unit_count"] = len(document_units)
            coverage = text_layer_coverage("\n".join(selected_text_parts), document_units)
            record["text_layer_coverage"] = coverage
            if not coverage["exact_non_whitespace_sequence_match"]:
                warnings.append("Source-to-unit non-whitespace sequence mismatch")
            if record["unit_count"]:
                record["status"] = "extracted_with_warnings" if warnings else "extracted"
            else:
                record["status"] = "needs_ocr_or_manual_transcription"
                warnings.append("No translatable text units were extracted")
        except (OSError, RuntimeError) as exc:
            record["status"] = "extraction_failed"
            warnings.append(str(exc))
        record["warnings"] = warnings
        source_records.append(record)
        global_warnings.extend(f"{document_id}: {item}" for item in warnings)

    units_path = work_dir / "source_units.json"
    selection = {
        "pages": args.pages or None,
        "max_chars": args.max_chars,
        "batch_chars": args.batch_chars,
        "batch_units": args.batch_units,
    }
    write_json(
        units_path,
        {"schema_version": SCHEMA_VERSION, "selection": selection, "units": all_units},
    )
    batches = build_translation_plan(all_units, args.batch_chars, args.batch_units)
    plan_path = work_dir / "translation_plan.json"
    write_json(
        plan_path,
        {
            "schema_version": "translation-plan/v1",
            "selection": selection,
            "batch_count": len(batches),
            "batches": batches,
            "usage": "Translate each listed unit exactly once; persist after each batch. Character limits are planning constraints, not quality evidence.",
        },
    )
    markdown_path = work_dir / "source_units.md"
    markdown_lines = [
        "# Source units",
        "",
        "Each unit must be translated exactly once unless the task explicitly excludes it.",
        "",
    ]
    for unit in all_units:
        locator = f"page {unit['page']}" if unit["page"] is not None else "text source"
        markdown_lines.extend(
            [
                f"## {unit['unit_id']}",
                "",
                f"Source: `{unit['source_path']}`; {locator}; unit {unit['unit_index']}.",
                "",
                str(unit["text"]),
                "",
            ]
        )
    markdown_path.write_text("\n".join(markdown_lines), encoding="utf-8")

    case_path = input_dir / "case.json"
    if case_path.is_file():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
            write_json(
                work_dir / "case_contract.json",
                {
                    "case_id": case.get("case_id", case.get("id")),
                    "output_contract": case.get("output_contract"),
                    "source_case_path": str(case_path),
                },
            )
        except (OSError, json.JSONDecodeError) as exc:
            global_warnings.append(f"Could not read case.json: {exc}")

    glossary_path = work_dir / "glossary.csv"
    if not glossary_path.exists():
        with glossary_path.open("w", encoding="utf-8", newline="") as handle:
            csv.writer(handle).writerow(["source", "target", "aliases", "note"])

    manifest = {
        "schema_version": "input-manifest/v2",
        "sources": source_records,
        "unit_count": len(all_units),
        "batch_count": len(batches),
        "source_units_json": str(units_path),
        "source_units_markdown": str(markdown_path),
        "translation_plan": str(plan_path),
        "glossary": str(glossary_path),
        "warnings": global_warnings,
    }
    write_json(work_dir / "input_manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if all_units else 3


if __name__ == "__main__":
    raise SystemExit(main())
