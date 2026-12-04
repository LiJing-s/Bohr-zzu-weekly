#!/usr/bin/env python3
"""Extract page-mapped text and paragraph segments from a PDF.

Primary: Poppler pdftotext (page breaks as \f). Fallback: pypdf.
Also renders page PNGs (pdftoppm) for visual verification when requested.
Writes /app/work/text/<basename>.txt and /app/work/segments.json.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys


def shutil_which(name):
    import shutil
    return shutil.which(name)


def run(cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=180, **kw)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return None


def pdf_to_text_pdftotext(pdf):
    exe = shutil_which("pdftotext")
    if not exe:
        return None
    res = run([exe, "-layout", pdf, "-"])
    if res is None or res.returncode != 0:
        return None
    return res.stdout


def pdf_to_text_pypdf(pdf):
    try:
        from pypdf import PdfReader
    except Exception:
        return None
    try:
        reader = PdfReader(pdf)
    except Exception:
        return None
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    return "\f".join(pages)


def page_count(pdf):
    exe = shutil_which("pdfinfo")
    if exe:
        res = run([exe, pdf])
        if res and res.returncode == 0:
            m = re.search(r"^Pages:\s+(\d+)", res.stdout, re.M)
            if m:
                return int(m.group(1))
    text = pdf_to_text_pypdf(pdf)
    if text is not None:
        return max(1, text.count("\f") + 1)
    return None


def render_pages(pdf, work, mode):
    exe = shutil_which("pdftoppm")
    if not exe or mode == "none":
        return []
    n = page_count(pdf) or 1
    pages = range(1, min(1, n) + 1) if mode == "first" else range(1, n + 1)
    outdir = os.path.join(work, "rendered")
    os.makedirs(outdir, exist_ok=True)
    produced = []
    for p in pages:
        prefix = os.path.join(outdir, f"page-{p:03d}")
        res = run([exe, "-png", "-r", "100", "-f", str(p), "-l", str(p), pdf, prefix])
        if res and res.returncode == 0:
            produced.extend(sorted(glob.glob(os.path.join(outdir, f"page-{p:03d}-*.png"))))
    return produced


def classify(text, page, first_on_page, idx):
    t = text.strip()
    if not t:
        return "blank"
    low = t.lower()
    if page == 1 and idx == 0 and len(t) < 400 and not t.endswith("."):
        return "title"
    # standalone caption/formula labels (not sentences like "Figure 1 shows ...")
    if len(t) < 400 and re.match(r"^(figure|fig\.?)\s*\d+[a-z]?\s*[:.]", low):
        return "caption"
    if len(t) < 400 and re.match(r"^table\s*\d+\s*[:.]", low):
        return "caption"
    if len(t) < 200 and re.match(r"^eq(?:uation)?\.?\s*\(?\d+\)?", low):
        return "formula"
    if re.match(r"^\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\](?:\s+|$)", t):
        return "reference"
    if re.match(r"^[A-Z][A-Za-z'-]+,\s+[A-Z]\.", t) and re.search(r"\b(?:19|20)\d{2}[a-z]?\b", t):
        return "reference"
    if len(t) < 120 and re.match(r"^(abstract|introduction|methods?|materials?|results?|discussion|conclusions?|acknowledg|references?|appendix|supplementary)\b", low, re.I):
        return "heading"
    if len(t) < 120 and (t.isupper() or re.match(r"^\d+(\.\d+)*\s+[A-Z]", t)) and not t.endswith((".", ":", ";")):
        return "heading"
    digits = len(re.findall(r"\d", t))
    if digits > 0 and digits / max(1, len(t)) > 0.15 and len(t) < 400:
        return "table"
    return "body"


def split_layout_block(block):
    """Separate standalone headings/captions/references from wrapped body lines."""
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if len(lines) <= 1:
        return [block]
    standalone = re.compile(
        r"^(?:abstract|introduction|methods?|materials?|results?|discussion|conclusions?|acknowledg\w*|references?|appendix|supplementary)\b"
        r"|^\d+(?:\.\d+)*\s+[A-Z]"
        r"|^\[\s*\d+(?:\s*[-,–]\s*\d+)*\s*\]\s+"
        r"|^(?:figure|fig\.?|table)\s*\d+[a-z]?\s*[:.]", re.I)
    units, buffer = [], []
    for line in lines:
        if standalone.match(line):
            if buffer:
                units.append(" ".join(buffer))
                buffer = []
            units.append(line)
        else:
            buffer.append(line)
    if buffer:
        units.append(" ".join(buffer))
    return units or [block]


def split_into_segments(pages_text):
    segments = []
    for pno, text in enumerate(pages_text, start=1):
        if text is None:
            continue
        raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", text)]
        blocks = []
        for raw_block in raw_blocks:
            if raw_block:
                blocks.extend(split_layout_block(raw_block))
        idx = 0
        first_on_page = True
        for block in blocks:
            if not block:
                continue
            # split overly long blocks at sentence boundaries for stable alignment
            if len(block) > 900:
                parts = re.split(r"(?<=[.;:])\s+(?=[A-Z0-9(])", block)
                merged = []
                for part in parts:
                    if merged and len(merged[-1]) + len(part) < 600:
                        merged[-1] += " " + part
                    else:
                        merged.append(part)
                chunks = merged
            else:
                chunks = [block]
            for chunk in chunks:
                if not chunk.strip():
                    continue
                seg_id = f"p{pno}-s{idx}"
                kind = classify(chunk, pno, first_on_page, idx)
                source_text = chunk.strip()
                segments.append({
                    "seg_id": seg_id,
                    "sequence": len(segments),
                    "page": pno,
                    "kind": kind,
                    "text": source_text,
                    "source_sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
                })
                idx += 1
                first_on_page = False
    return segments


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--work", required=True)
    ap.add_argument("--render-pages", default="first", choices=["none", "first", "all"])
    args = ap.parse_args()

    pdf = args.pdf
    if not os.path.isfile(pdf):
        print(f"ERROR: PDF not found: {pdf}", file=sys.stderr)
        sys.exit(2)

    os.makedirs(args.work, exist_ok=True)
    textdir = os.path.join(args.work, "text")
    os.makedirs(textdir, exist_ok=True)

    text = pdf_to_text_pdftotext(pdf)
    method = "pdftotext"
    if text is None:
        text = pdf_to_text_pypdf(pdf)
        method = "pypdf"
    if text is None:
        print("ERROR: no PDF text tool available (pdftotext or pypdf)", file=sys.stderr)
        sys.exit(3)

    pages_text = text.split("\f")
    if pages_text and pages_text[-1].strip() == "":
        pages_text = pages_text[:-1]

    segments = split_into_segments(pages_text)
    rendered = render_pages(pdf, args.work, args.render_pages)

    base = os.path.splitext(os.path.basename(pdf))[0]
    txt_path = os.path.join(textdir, base + ".txt")
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write("\f".join(pages_text))

    blank_pages = [index + 1 for index, page in enumerate(pages_text) if not page.strip()]
    warnings = ["这些页未抽取到文字，需渲染并 OCR；不得据此认定为空白页。"] if blank_pages else []
    source_text = "\f".join(pages_text)
    seg_path = os.path.join(args.work, "segments.json")
    with open(seg_path, "w", encoding="utf-8") as fh:
        json.dump({
            "pdf": pdf,
            "pdf_sha256": file_sha256(pdf),
            "source_text_sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            "extract_method": method,
            "pages": len(pages_text),
            "blank_text_pages": blank_pages,
            "warnings": warnings,
            "kind_counts": {k: sum(1 for s in segments if s["kind"] == k) for k in sorted({s["kind"] for s in segments})},
            "rendered": rendered,
            "segments": segments,
        }, fh, ensure_ascii=False, indent=2)

    print(json.dumps({
        "pdf": pdf,
        "extract_method": method,
        "pages": len(pages_text),
        "segments": len(segments),
        "kinds": {k: sum(1 for s in segments if s["kind"] == k) for k in sorted({s["kind"] for s in segments})},
        "blank_text_pages": blank_pages,
        "warnings": ["这些页未抽取到文字，需渲染并 OCR；不得据此认定为空白页。"] if blank_pages else [],
        "text_file": txt_path,
        "segments_file": seg_path,
        "rendered": rendered,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
