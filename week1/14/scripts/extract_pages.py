#!/usr/bin/env python3
"""Extract a real PDF/text file into page-addressable UTF-8 records.

PDF extraction uses the pinned runtime's pdftotext (-layout). No answer layer,
OCR, network access, or third-party Python package is used by this script.

Usage: python3 extract_pages.py --source /input/paper.pdf --work /app/work
Outputs: paper.txt, pages.jsonl, extraction-manifest.json.
Exit 3 means extraction produced no usable text and OCR is required.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".text"}


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--work", default="/app/work", type=Path)
    args = ap.parse_args()
    source = args.source.resolve()
    if not source.is_file():
        print("ERROR: source is not a file: %s" % source, file=sys.stderr)
        return 2
    args.work.mkdir(parents=True, exist_ok=True)
    raw_path = args.work / "paper-raw.txt"
    warnings = []
    suffix = source.suffix.lower()
    extractor = None

    if suffix == ".pdf":
        exe = shutil.which("pdftotext")
        if not exe:
            print("ERROR: pdftotext unavailable; use the provided OCR/PDF tool, then rerun on its UTF-8 text", file=sys.stderr)
            return 2
        proc = subprocess.run(
            [exe, "-layout", "-enc", "UTF-8", str(source), str(raw_path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        if proc.returncode != 0:
            print("ERROR: pdftotext failed: %s" % proc.stderr.strip(), file=sys.stderr)
            return 2
        if proc.stderr.strip():
            warnings.append(proc.stderr.strip())
        extractor = "pdftotext -layout -enc UTF-8"
    elif suffix in TEXT_SUFFIXES:
        raw_path.write_text(source.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
        extractor = "utf8-text-copy"
    else:
        print("ERROR: unsupported input suffix %s; use the supplied parser/OCR first" % suffix, file=sys.stderr)
        return 2

    raw = raw_path.read_text(encoding="utf-8", errors="replace")
    chunks = raw.split("\f")
    if chunks and not chunks[-1].strip():
        chunks.pop()
    paginated = suffix == ".pdf" or "\f" in raw
    pages = []
    for i, text in enumerate(chunks):
        pages.append({
            "page_index": i + 1,
            "page": i + 1 if paginated else None,
            "source_path": str(source),
            "text": text,
        })
    usable = sum(1 for p in pages if p["text"].strip())
    if not usable:
        warnings.append("no usable text layer; OCR or manual inspection is required")
    if any(not p["text"].strip() for p in pages):
        warnings.append("one or more pages have no extracted text; inspect/render those pages")

    paper_path = args.work / "paper.txt"
    pages_path = args.work / "pages.jsonl"
    manifest_path = args.work / "extraction-manifest.json"
    paper_path.write_text("\f".join(p["text"] for p in pages), encoding="utf-8")
    with pages_path.open("w", encoding="utf-8") as f:
        for page in pages:
            f.write(json.dumps(page, ensure_ascii=False) + "\n")
    manifest = {
        "source_path": str(source),
        "source_sha256": sha256_file(source),
        "extractor": extractor,
        "text_quality": "native_text" if usable else "needs_ocr",
        "page_records": len(pages),
        "nonempty_pages": usable,
        "characters": len(raw),
        "warnings": warnings,
        "paper_text": str(paper_path),
        "pages_jsonl": str(pages_path),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 3 if not usable else 0


if __name__ == "__main__":
    sys.exit(main())
