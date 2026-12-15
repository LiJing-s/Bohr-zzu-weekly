#!/usr/bin/env python3
"""Export the deck to PDF with LibreOffice and to one PNG per slide with pdftoppm.

Usage: render_preview.py DECK.pptx --out PREVIEW_DIR [--template TEMPLATE.pptx] [--dpi 80]

Writes PREVIEW_DIR/<name>.pdf, PREVIEW_DIR/slide-NN.png and PREVIEW_DIR/render_record.json:
  soffice version, elapsed seconds, page counts (pptx vs pdf), fonts named in the PDF
  (pdffonts), theme fonts missing on this host (fc-list), and any LibreOffice warnings.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time


def run(cmd, timeout=240):
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr, round(time.time() - t0, 1)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e), round(time.time() - t0, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck")
    ap.add_argument("--out", required=True)
    ap.add_argument("--template")
    ap.add_argument("--dpi", type=int, default=80)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rec = {"deck": a.deck, "steps": []}

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        rec["status"] = "no_libreoffice"
        json.dump(rec, open(os.path.join(a.out, "render_record.json"), "w"), indent=1)
        sys.exit("LibreOffice (soffice) not found; cannot render previews")
    code, out, err, dt = run([soffice, "--version"])
    rec["soffice"] = (out or err).strip().splitlines()[0] if (out or err) else "unknown"

    # Use a private profile so concurrent runs do not share a lock
    profile = tempfile.mkdtemp(prefix="lo_profile_")
    pdfdir = tempfile.mkdtemp(prefix="lo_pdf_")
    try:
        code, out, err, dt = run([soffice, "--headless", "-env:UserInstallation=file://" + profile,
                                  "--convert-to", "pdf", "--outdir", pdfdir, a.deck])
        rec["steps"].append({"step": "pptx_to_pdf", "returncode": code, "elapsed_s": dt,
                             "stderr": (err or "").strip()[-500:]})
        pdf = os.path.join(pdfdir, os.path.splitext(os.path.basename(a.deck))[0] + ".pdf")
        if code != 0 or not os.path.exists(pdf):
            rec["status"] = "pdf_export_failed"
            json.dump(rec, open(os.path.join(a.out, "render_record.json"), "w"), indent=1)
            sys.exit("PDF export failed: %s" % (err or out)[-300:])
        shutil.copy(pdf, os.path.join(a.out, os.path.splitext(os.path.basename(a.deck))[0] + ".pdf"))
        pdf_out = os.path.join(a.out, os.path.splitext(os.path.basename(a.deck))[0] + ".pdf")
    finally:
        shutil.rmtree(profile, ignore_errors=True)

    # page counts
    from pptx import Presentation
    rec["pptx_slides"] = len(Presentation(a.deck).slides)
    if shutil.which("pdfinfo"):
        code, out, err, dt = run(["pdfinfo", pdf_out])
        m = re.search(r"Pages:\s+(\d+)", out)
        rec["pdf_pages"] = int(m.group(1)) if m else None
    rec["page_count_matches"] = rec.get("pdf_pages") == rec["pptx_slides"]

    # png per slide
    # remove stale PNGs from earlier renders (slide count may have changed)
    for f in os.listdir(a.out):
        if re.match(r"slide[-_]\d+\.png$", f):
            os.remove(os.path.join(a.out, f))
    if shutil.which("pdftoppm"):
        code, out, err, dt = run(["pdftoppm", "-png", "-r", str(a.dpi), pdf_out, os.path.join(a.out, "slide")])
        rec["steps"].append({"step": "pdf_to_png", "returncode": code, "elapsed_s": dt})
    # normalise names to slide-NN.png
    pngs = sorted(f for f in os.listdir(a.out) if f.startswith("slide") and f.endswith(".png"))
    for i, f in enumerate(pngs, start=1):
        dst = "slide-%02d.png" % i
        if f != dst:
            os.replace(os.path.join(a.out, f), os.path.join(a.out, dst))
    rec["png_count"] = len([f for f in os.listdir(a.out) if f.startswith("slide-") and f.endswith(".png")])

    # fonts in the PDF
    if shutil.which("pdffonts"):
        code, out, err, dt = run(["pdffonts", pdf_out])
        fonts = []
        for line in out.splitlines()[2:]:
            parts = line.split()
            if parts:
                fonts.append(parts[0])
        rec["pdf_fonts"] = sorted(set(fonts))
    # theme fonts present on this host?
    if a.template:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import inspect_template
            tf = inspect_template.theme_fonts(Presentation(a.template))
            rec["theme_fonts"] = tf
            if shutil.which("fc-list"):
                code, out, err, dt = run(["fc-list", ":family"])
                installed = {l.strip().lower() for l in out.splitlines() if l.strip()}
                missing = []
                for k in ("major", "minor"):
                    for kind in ("latin", "ea"):
                        f = tf.get(k, {}).get(kind)
                        if f and f.lower() not in installed and not any(f.lower() in x for x in installed):
                            missing.append(f)
                rec["theme_fonts_missing_on_host"] = sorted(set(missing))
        except Exception as e:
            rec["theme_font_check_error"] = str(e)
    rec["status"] = "ok" if rec.get("page_count_matches") and rec.get("png_count") == rec["pptx_slides"] else "partial"
    with open(os.path.join(a.out, "render_record.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: rec.get(k) for k in ("status", "pptx_slides", "pdf_pages", "png_count",
                                                "theme_fonts_missing_on_host")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
