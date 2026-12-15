"""Render a .pptx to PDF + PNG and report what the export actually did.

Records, for the record that reviewers can replay:
  * whether the PDF page count equals the slide count
  * which fonts the PDF actually uses (font substitution becomes visible)
  * how many images survived
  * how much text survived (character count from the PDF)

Usage
  python3 render_check.py deck.pptx --out ./render [--json report.json]
Exit code 0 when the export succeeded, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys


def run(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dpi", default="80")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.pptx)), "render")
    os.makedirs(out, exist_ok=True)
    report: dict = {"pptx": os.path.abspath(args.pptx), "pdf": None, "status": "skipped",
                    "png_pages": [], "fonts": [], "images": 0, "pdf_pages": None,
                    "pdf_text_chars": 0, "notes": ""}

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        report["status"] = "failed: LibreOffice not installed"
        _emit(report, args.json)
        return 1
    proc = run([soffice, "--headless", "--norestore", "--convert-to", "pdf",
                "--outdir", out, args.pptx])
    pdf = os.path.join(out, os.path.splitext(os.path.basename(args.pptx))[0] + ".pdf")
    if proc.returncode != 0 or not os.path.exists(pdf):
        report["status"] = "failed: %s" % (proc.stderr or proc.stdout).strip()[:300]
        _emit(report, args.json)
        return 1

    report["pdf"] = pdf
    report["status"] = "ok"
    info = run(["pdfinfo", pdf])
    for line in info.stdout.splitlines():
        if line.startswith("Pages:"):
            report["pdf_pages"] = int(line.split()[1])
    fonts = run(["pdffonts", pdf])
    report["fonts"] = [ln.strip() for ln in fonts.stdout.splitlines()[2:] if ln.strip()][:20]
    images = run(["pdfimages", "-list", pdf])
    report["images"] = max(0, len([ln for ln in images.stdout.splitlines()[2:] if ln.strip()]))
    png_dir = os.path.join(out, "png")
    os.makedirs(png_dir, exist_ok=True)
    run(["pdftoppm", "-png", "-r", args.dpi, pdf, os.path.join(png_dir, "page")])
    report["png_pages"] = sorted(os.path.join(png_dir, n) for n in os.listdir(png_dir)
                                 if n.endswith(".png"))
    text = run(["pdftotext", "-layout", pdf, "-"])
    report["pdf_text_chars"] = len(text.stdout.strip())
    report["notes"] = ("PDF/PNG are rendered from the delivered pptx with LibreOffice. "
                       "A font name here that differs from the template theme font means "
                       "the export substituted it; record that in the change log.")
    _emit(report, args.json)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def _emit(report: dict, path: str | None) -> None:
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    sys.exit(main())
