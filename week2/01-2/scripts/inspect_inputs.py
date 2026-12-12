#!/usr/bin/env python3
"""Inventory actual case inputs and extract available source text without guessing.

Produces one JSON manifest with file hashes, types, SVG structure, CSV headers and
JSON keys. PDF text is extracted only when pdftotext is actually available; a
missing extractor is reported as a limitation rather than silently replaced.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"
TEXT_SUFFIXES = {".md", ".txt", ".yaml", ".yml", ".xml"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def png_size(path: Path) -> list[int] | None:
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) == 24 and header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR":
        return list(struct.unpack(">II", header[16:24]))
    return None


def inspect_file(path: Path, relative: str, work_dir: Path, tools: dict) -> tuple[dict, list[str]]:
    suffix = path.suffix.lower()
    item = {"path": relative, "bytes": path.stat().st_size, "sha256": sha256(path), "suffix": suffix}
    warnings = []
    if suffix == ".svg":
        root = ET.parse(path).getroot()
        if root.tag.rsplit("}", 1)[-1] != "svg":
            raise ValueError(f"not an SVG root: {relative}")
        ids = [e.get("id") for e in root.iter() if e.get("id")]
        texts = ["".join(e.itertext()).strip() for e in root.findall(f".//{NS}text")]
        item["svg"] = {"viewBox": root.get("viewBox"), "unique_ids": len(ids) == len(set(ids)),
                       "id_count": len(ids), "editable_text_elements": len(texts),
                       "embedded_raster_images": len(root.findall(f".//{NS}image")),
                       "text_preview": texts[:200]}
    elif suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            rows = []
            for index, row in enumerate(reader):
                rows.append(row)
                if index >= 5:
                    break
        item["csv"] = {"header": rows[0] if rows else [], "preview_rows": rows[1:], "preview_complete": len(rows) < 6}
    elif suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        item["json"] = {"root_type": type(payload).__name__,
                        "keys": sorted(payload.keys()) if isinstance(payload, dict) else None,
                        "array_items": len(payload) if isinstance(payload, list) else None}
        if isinstance(payload, dict):
            if "case_id" in payload:
                item["json"]["case_id"] = payload["case_id"]
            if "output_contract" in payload:
                item["json"]["has_output_contract"] = True
    elif suffix == ".pdf":
        if tools.get("pdftotext"):
            extracted = work_dir / "extracted" / (relative.replace("/", "__") + ".txt")
            extracted.parent.mkdir(parents=True, exist_ok=True)
            completed = subprocess.run([tools["pdftotext"], "-layout", str(path), str(extracted)],
                                       text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
            if completed.returncode:
                raise RuntimeError(f"pdftotext failed for {relative}: {completed.stderr.strip()}")
            item["pdf"] = {"text_path": str(extracted.relative_to(work_dir)), "text_bytes": extracted.stat().st_size,
                           "extractor": "pdftotext -layout"}
            if not extracted.read_text(encoding="utf-8", errors="replace").strip():
                warnings.append(f"PDF has no extracted text; page rendering/OCR may be required: {relative}")
        else:
            item["pdf"] = {"text_path": None, "extractor": None}
            warnings.append(f"pdftotext unavailable; PDF text not extracted: {relative}")
    elif suffix == ".png":
        item["png_dimensions"] = png_size(path)
    elif suffix in TEXT_SUFFIXES:
        item["text_readable"] = True
    return item, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    report = {"status": "failed", "files": [], "warnings": [], "errors": []}
    try:
        input_dir = args.input_dir.resolve()
        work_dir = args.work_dir.resolve()
        if not input_dir.is_dir():
            raise ValueError(f"input directory does not exist: {input_dir}")
        if work_dir == input_dir or input_dir in work_dir.parents:
            raise ValueError("work directory must not be inside the read-only input directory")
        work_dir.mkdir(parents=True, exist_ok=True)
        tools = {name: shutil.which(name) for name in ("pdftotext", "pdfinfo", "pdftoppm")}
        files = sorted(path for path in input_dir.rglob("*") if path.is_file() and not path.is_symlink())
        if not files:
            raise ValueError("input directory contains no regular files")
        for path in files:
            relative = path.relative_to(input_dir).as_posix()
            item, warnings = inspect_file(path, relative, work_dir, tools)
            report["files"].append(item)
            report["warnings"].extend(warnings)
        report.update(status="success", input_files=len(files), tools=tools,
                      extracted_text=[item["pdf"]["text_path"] for item in report["files"]
                                      if item.get("pdf", {}).get("text_path")])
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "success", "input_files": len(files),
                          "pdf_text_extracted": len(report["extracted_text"]),
                          "warnings": len(report["warnings"])}, ensure_ascii=False))
        return 0
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}")
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
