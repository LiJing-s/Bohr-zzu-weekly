#!/usr/bin/env python3
"""Render the pptx with LibreOffice, rasterize with pdftoppm, and compare page by page.

Usage:
  python3 render_check.py --pptx deck.pptx --out-dir render --report render_report.json \
      [--build-report build_report.json] [--timeout 240]

Checks performed (each one is recorded, none is silently skipped):
  1. soffice conversion succeeds; page count of PDF == slide count of pptx;
  2. every slide title appears in the text of the corresponding PDF page (text loss / clipping);
  3. fonts listed by pdffonts vs. theme fonts -> substitution flagged;
  4. images per PDF page (pdfimages) vs. pictures per slide -> lost images flagged;
  5. rendering warnings from soffice are captured.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

try:
    from pptx import Presentation
except ImportError:  # pragma: no cover
    sys.stderr.write("python-pptx is required: pip install python-pptx\n")
    raise


def run(cmd, timeout, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        return r.returncode, r.stdout, r.stderr
    except FileNotFoundError:
        return 127, "", f"not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s: {' '.join(cmd)}"


def norm(s):
    return re.sub(r"\s+", "", s or "")


# LibreOffice replaces missing fonts by metric-compatible ones; these are known pairs
METRIC_COMPATIBLE = {"carlito": "calibri", "caladea": "cambria", "liberationsans": "arial",
                     "arimo": "arial", "liberationserif": "timesnewroman", "tinos": "timesnewroman",
                     "cousine": "couriernew", "liberationmono": "couriernew"}


def font_key(name):
    """'CAAAAA+Carlito-Bold' -> 'carlito' (subset prefix and style suffix removed)."""
    name = re.sub(r"^[A-Z]{6}\+", "", name or "")
    name = re.split(r"[-,]", name)[0]
    return re.sub(r"[\s_]", "", name).lower()


def font_check(wanted, pdf_fonts):
    """For each theme font: matched | metric_compatible_substitute | substituted."""
    keys = {font_key(f): f for f in pdf_fonts}
    out = {}
    for w in sorted(wanted):
        k = font_key(w)
        hit = next((p for pk, p in keys.items() if pk == k or pk.startswith(k) or k.startswith(pk)), None)
        if hit:
            out[w] = "matched"
            continue
        sub = next((p for pk, p in keys.items() if METRIC_COMPATIBLE.get(pk) == k), None)
        out[w] = f"metric_compatible_substitute:{sub}" if sub else "substituted"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--build-report", default=None)
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--dpi", type=int, default=80)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    prs = Presentation(args.pptx)
    report = {"pptx": args.pptx, "slides_in_pptx": len(prs.slides), "steps": [], "pages": [], "issues": [], "ok": False}

    def step(name, rc, detail=""):
        report["steps"].append({"step": name, "returncode": rc, "detail": (detail or "").strip()[-2000:]})
        return rc

    # 1. convert to pdf
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        report["issues"].append("soffice/libreoffice not found; PDF export impossible in this environment")
        report["ok"] = False
        json.dump(report, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(json.dumps({"ok": False, "issues": report["issues"]}, ensure_ascii=False))
        return 2
    with tempfile.TemporaryDirectory() as profile:
        rc, out, err = run([soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--convert-to", "pdf",
                            "--outdir", args.out_dir, os.path.abspath(args.pptx)], args.timeout)
        step("soffice_pdf", rc, out + err)
    pdf = os.path.join(args.out_dir, os.path.splitext(os.path.basename(args.pptx))[0] + ".pdf")
    if rc != 0 or not os.path.exists(pdf):
        report["issues"].append(f"PDF export failed (rc={rc}); see steps.soffice_pdf")
        report["ok"] = False
        json.dump(report, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(json.dumps({"ok": False, "issues": report["issues"]}, ensure_ascii=False))
        return 3
    report["pdf"] = pdf

    # 2. rasterize
    rc, out, err = run(["pdftoppm", "-png", "-r", str(args.dpi), pdf, os.path.join(args.out_dir, "page")], args.timeout)
    step("pdftoppm", rc, out + err)
    pngs = sorted(f for f in os.listdir(args.out_dir) if f.startswith("page") and f.endswith(".png"))
    report["png_pages"] = pngs

    # 3. fonts
    rc, out, err = run(["pdffonts", pdf], 30)
    step("pdffonts", rc, out + err)
    pdf_fonts = []
    if rc == 0:
        for line in out.splitlines()[2:]:
            parts = line.split()
            if parts:
                pdf_fonts.append(parts[0])
    report["pdf_fonts"] = sorted(set(pdf_fonts))
    theme_fonts = {}
    if args.build_report and os.path.exists(args.build_report):
        theme_fonts = json.load(open(args.build_report, encoding="utf-8")).get("theme_fonts", {})
    wanted = {v for k, v in theme_fonts.items() if v and (k.endswith("latin") or k.endswith("ea"))}
    report["theme_fonts"] = sorted(wanted)
    report["font_check"] = font_check(wanted, report["pdf_fonts"])
    report["font_substitution_suspected"] = [f for f, r in report["font_check"].items() if r == "substituted"]

    # 4. per page text + images
    rc, out, err = run(["pdfimages", "-list", pdf], 60)
    step("pdfimages_list", rc, out + err)
    images_per_page = {}
    if rc == 0:
        for line in out.splitlines()[2:]:
            parts = line.split()
            if len(parts) > 1 and parts[0].isdigit():
                images_per_page[int(parts[0])] = images_per_page.get(int(parts[0]), 0) + 1

    slides = list(prs.slides)
    for i, slide in enumerate(slides, start=1):
        titles = []
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                if sh == slide.shapes.title or (sh.is_placeholder and sh.placeholder_format.idx == 0):
                    titles.append(sh.text_frame.text.strip())
        page_png = [p for p in pngs if p.endswith(f"-{i:02d}.png") or p.endswith(f"-{i}.png")]
        txt_file = os.path.join(args.out_dir, f"page-{i:02d}.txt")
        rc_t, out_t, err_t = run(["pdftotext", "-f", str(i), "-l", str(i), "-layout", pdf, txt_file], 30)
        page_txt = ""
        if rc_t == 0 and os.path.exists(txt_file):
            page_txt = open(txt_file, encoding="utf-8", errors="replace").read()
        ntext = norm(page_txt)
        title_found = [bool(norm(t) and norm(t) in ntext) for t in titles] if titles else []
        n_pics = sum(1 for sh in slide.shapes if sh.shape_type == 13)
        n_pdf_imgs = images_per_page.get(i, images_per_page.get(i - 1, 0))
        page = {
            "page": i,
            "png": page_png[0] if page_png else None,
            "title_text_found_in_pdf": all(title_found) if title_found else None,
            "pictures_in_slide": n_pics,
            "images_in_pdf_page": n_pdf_imgs if images_per_page else None,
            "page_text_chars": len(page_txt.strip()),
        }
        if title_found and not all(title_found):
            page["flag"] = "title text missing from rendered page"
            report["issues"].append(f"page {i}: title text missing from rendered page")
        if images_per_page and n_pics > n_pdf_imgs:
            page["flag"] = "fewer images on PDF page than pictures on slide"
            report["issues"].append(f"page {i}: {n_pics} pictures on slide, {n_pdf_imgs} images on PDF page")
        if len(page_txt.strip()) == 0 and n_pics == 0:
            page["flag"] = "empty page text"
        report["pages"].append(page)

    if len(pngs) != len(slides):
        report["issues"].append(f"PDF has {len(pngs)} pages, pptx has {len(slides)} slides")
    if report["font_substitution_suspected"]:
        report["issues"].append("font substitution suspected for: " + ", ".join(report["font_substitution_suspected"]))
    report["ok"] = len(pngs) == len(slides) and not any("missing" in i for i in report["issues"])
    json.dump(report, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"ok": report["ok"], "pages": len(pngs), "issues": report["issues"]}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
