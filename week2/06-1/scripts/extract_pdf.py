#!/usr/bin/env python3
"""Extract page-aligned PDF text and optionally render genuine page images."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from common import budget_timeout, command_version, sha256_file, write_json


def natural_key(path: Path) -> list[object]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", path.name)]


def run(command: list[str], timeout: int = 180) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=budget_timeout(timeout), check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 124, "", "Command exceeded stage/shared deadline")
    except OSError as error:
        return subprocess.CompletedProcess(command, 126, "", str(error))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--dpi", type=int, default=144)
    args = parser.parse_args()
    pdf = Path(args.pdf).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not pdf.is_file():
        raise FileNotFoundError(pdf)
    if not 72 <= args.dpi <= 300:
        raise ValueError("dpi must be between 72 and 300")

    report = {
        "schema_version": "1.0",
        "pdf": str(pdf),
        "sha256": sha256_file(pdf),
        "status": "partial",
        "text": {"status": "not-run", "tool": None, "pages": []},
        "render": {"status": "not-run", "tool": None, "dpi": args.dpi, "pages": []},
        "uncertainties": [],
    }
    pdftotext = shutil.which("pdftotext")
    pdfinfo = shutil.which("pdfinfo")
    pdftoppm = shutil.which("pdftoppm")
    page_count = None
    metadata = ""
    if pdfinfo:
        completed = run([pdfinfo, str(pdf)], timeout=60)
        metadata = (completed.stdout + "\n" + completed.stderr).strip()
        (out / "pdfinfo.txt").write_text(metadata + "\n", encoding="utf-8")
        match = re.search(r"^Pages:\s+(\d+)", completed.stdout, re.MULTILINE)
        if match:
            page_count = int(match.group(1))
        if completed.returncode:
            report["uncertainties"].append("pdfinfo reported an error; inspect pdfinfo.txt")
    else:
        report["uncertainties"].append("pdfinfo unavailable; page count is inferred from extracted text")

    if pdftotext:
        report["text"]["tool"] = {"path": pdftotext, "version": command_version([pdftotext, "-v"])}
        full_text_path = out / "full_text.txt"
        completed = run([pdftotext, "-layout", "-enc", "UTF-8", str(pdf), str(full_text_path)])
        (out / "pdftotext_stderr.txt").write_text(completed.stderr, encoding="utf-8")
        if completed.returncode == 0 and full_text_path.is_file():
            raw = full_text_path.read_text(encoding="utf-8-sig", errors="replace")
            pages = raw.split("\f")
            if pages and not pages[-1].strip():
                pages.pop()
            if page_count is not None:
                if len(pages) < page_count:
                    pages.extend([""] * (page_count - len(pages)))
                elif len(pages) > page_count:
                    report["uncertainties"].append("Text page separators exceed pdfinfo page count; verify page alignment")
            pages_dir = out / "text_pages"
            pages_dir.mkdir(exist_ok=True)
            nonempty = 0
            for index, text in enumerate(pages, 1):
                page_path = pages_dir / f"page_{index:04d}.txt"
                page_path.write_text(text, encoding="utf-8", newline="\n")
                if text.strip():
                    nonempty += 1
                report["text"]["pages"].append({
                    "pdf_page": index,
                    "path": str(page_path),
                    "line_count": len(text.splitlines()),
                    "characters": len(text),
                    "sha256": sha256_file(page_path),
                })
            report["text"]["status"] = "pass" if nonempty else "warn"
            if not nonempty:
                report["uncertainties"].append("No text layer extracted; render and OCR are required")
            elif nonempty < len(pages):
                report["uncertainties"].append("Some pages have no extracted text; inspect page images and OCR as needed")
        else:
            report["text"]["status"] = "fail"
            report["uncertainties"].append("pdftotext failed; the PDF may be encrypted or malformed")
    else:
        report["text"]["status"] = "fail"
        report["uncertainties"].append("pdftotext unavailable")

    if args.render:
        if pdftoppm:
            report["render"]["tool"] = {"path": pdftoppm, "version": command_version([pdftoppm, "-v"])}
            pages_dir = out / "page_images"
            pages_dir.mkdir(exist_ok=True)
            prefix = pages_dir / "page"
            completed = run([pdftoppm, "-png", "-r", str(args.dpi), str(pdf), str(prefix)], timeout=600)
            (out / "pdftoppm_stderr.txt").write_text(completed.stderr, encoding="utf-8")
            images = sorted(pages_dir.glob("page-*.png"), key=natural_key)
            report["render"]["pages"] = [{"pdf_page": index, "path": str(path), "size_bytes": path.stat().st_size} for index, path in enumerate(images, 1)]
            report["render"]["status"] = "pass" if images and completed.returncode == 0 else "fail"
            if not images:
                report["uncertainties"].append("PDF rendering produced no page images")
        else:
            report["render"]["status"] = "fail"
            report["uncertainties"].append("pdftoppm unavailable; use the environment pdf-render-tool instead")
    else:
        report["render"]["status"] = "not-requested"

    pdfimages = shutil.which("pdfimages")
    if pdfimages:
        completed = run([pdfimages, "-list", str(pdf)], timeout=90)
        (out / "embedded_images.txt").write_text(completed.stdout + completed.stderr, encoding="utf-8")

    statuses = [report["text"]["status"], report["render"]["status"]]
    report["status"] = "fail" if statuses == ["fail", "fail"] else ("pass" if report["text"]["status"] == "pass" and report["render"]["status"] in {"pass", "not-requested"} else "partial")
    write_json(out / "extraction_report.json", report)
    print(json.dumps({"status": report["status"], "text_pages": len(report["text"]["pages"]), "rendered_pages": len(report["render"]["pages"]), "output": str(out)}, ensure_ascii=False))
    return 0 if report["status"] != "fail" else 3


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
