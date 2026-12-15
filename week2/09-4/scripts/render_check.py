#!/usr/bin/env python3
"""Export the pptx with LibreOffice and check the rendering page by page.

Usage:
  python3 render_check.py --pptx deck.pptx --out-dir render --report render_report.json \
      [--contract template_contract.json] [--timeout 240] [--dpi 80]

Checks (each recorded, none silently skipped):
  1. soffice -> PDF succeeds, PDF page count == slide count, PNG per page;
  2. every slide title appears in the text of the corresponding PDF page;
  3. pictures per slide vs. images per PDF page (lost images);
  4. theme fonts vs. fonts embedded in the PDF (matched / metric-compatible / substituted);
  5. notes count in pptx (备注) for the record.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

try:
    from pptx import Presentation
except ImportError:  # pragma: no cover
    sys.stderr.write("python-pptx is required: pip install python-pptx\n")
    raise

# LibreOffice swaps missing fonts for metric-compatible ones
METRIC_COMPATIBLE = {"carlito": "calibri", "caladea": "cambria", "liberationsans": "arial", "arimo": "arial",
                     "liberationserif": "timesnewroman", "tinos": "timesnewroman", "cousine": "couriernew",
                     "liberationmono": "couriernew"}


def run(cmd, timeout, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        return r.returncode, r.stdout, r.stderr
    except FileNotFoundError:
        return 127, "", f"not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s: {' '.join(cmd[:3])}"


def squash(s):
    return re.sub(r"\s+", "", s or "")


def font_key(name):
    name = re.sub(r"^[A-Z]{6}\+", "", name or "")
    return re.sub(r"[\s_]", "", re.split(r"[-,]", name)[0]).lower()


def font_check(wanted, pdf_fonts):
    keys = {font_key(f): f for f in pdf_fonts}
    out = {}
    for w in sorted(wanted):
        k = font_key(w)
        hit = next((p for pk, p in keys.items() if pk == k or pk.startswith(k) or k.startswith(pk)), None)
        if hit:
            out[w] = f"matched:{hit}"
            continue
        sub = next((p for pk, p in keys.items() if METRIC_COMPATIBLE.get(pk) == k), None)
        out[w] = f"metric_compatible_substitute:{sub}" if sub else "substituted"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--contract", default=None)
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--dpi", type=int, default=80)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    prs = Presentation(args.pptx)
    rep = {"pptx": args.pptx, "slides_in_pptx": len(prs.slides), "steps": [], "pages": [], "issues": [], "ok": False}

    def step(name, rc, detail=""):
        rep["steps"].append({"step": name, "returncode": rc, "detail": (detail or "").strip()[-1500:]})

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        rep["issues"].append("soffice not found; PDF export impossible here")
        json.dump(rep, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(json.dumps({"ok": False, "issues": rep["issues"]}, ensure_ascii=False))
        return 2
    import tempfile
    with tempfile.TemporaryDirectory() as profile:
        rc, out, err = run([soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--convert-to", "pdf",
                            "--outdir", os.path.abspath(args.out_dir), os.path.abspath(args.pptx)], args.timeout)
        step("soffice_pdf", rc, out + err)
    pdf = os.path.join(args.out_dir, os.path.splitext(os.path.basename(args.pptx))[0] + ".pdf")
    if rc != 0 or not os.path.exists(pdf):
        rep["issues"].append(f"PDF export failed (rc={rc})")
        json.dump(rep, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(json.dumps({"ok": False, "issues": rep["issues"]}, ensure_ascii=False))
        return 3
    rep["pdf"] = pdf

    rc, out, err = run(["pdftoppm", "-png", "-r", str(args.dpi), pdf, os.path.join(args.out_dir, "page")], args.timeout)
    step("pdftoppm", rc, out + err)
    pngs = sorted((f for f in os.listdir(args.out_dir) if re.match(r"page-\d+\.png$", f)),
                  key=lambda f: int(re.search(r"(\d+)", f).group(1)))
    rep["png_pages"] = pngs

    rc, out, err = run(["pdffonts", pdf], 30)
    step("pdffonts", rc, out + err)
    pdf_fonts = [line.split()[0] for line in out.splitlines()[2:] if line.split()] if rc == 0 else []
    wanted = set()
    if args.contract and os.path.exists(args.contract):
        fonts = json.load(open(args.contract, encoding="utf-8"))["masters"][0]["theme"]["fonts"]
        wanted = {fonts[k] for k in ("minor_latin", "minor_ea", "major_latin", "major_ea") if fonts.get(k)}
    rep["font_check"] = font_check(wanted, pdf_fonts)
    rep["font_substitution_suspected"] = [f for f, r in rep["font_check"].items() if r == "substituted"]

    rc, out, err = run(["pdfimages", "-list", pdf], 60)
    step("pdfimages_list", rc, out + err)
    imgs = {}
    if rc == 0:
        for line in out.splitlines()[2:]:
            parts = line.split()
            if len(parts) > 1 and parts[0].isdigit():
                imgs[int(parts[0])] = imgs.get(int(parts[0]), 0) + 1

    notes_total = 0
    for i, slide in enumerate(prs.slides, start=1):
        titles = [sh.text_frame.text for sh in slide.shapes
                  if sh.has_text_frame and sh.text_frame.text.strip() and sh.is_placeholder
                  and getattr(sh.placeholder_format.type, "name", "") in ("TITLE", "CENTER_TITLE")]
        png = next((p for p in pngs if int(re.search(r"(\d+)", p).group(1)) == i), None)
        txt = os.path.join(args.out_dir, f"page-{i:02d}.txt")
        rc_t, _, _ = run(["pdftotext", "-f", str(i), "-l", str(i), "-layout", pdf, txt], 30)
        text = open(txt, encoding="utf-8", errors="replace").read() if rc_t == 0 and os.path.exists(txt) else ""
        ntext = squash(text)
        pics = sum(1 for sh in slide.shapes if sh.shape_type == 13)
        pdf_imgs = imgs.get(i, imgs.get(i - 1)) if imgs else None
        has_notes = slide.has_notes_slide and bool(slide.notes_slide.notes_text_frame.text.strip())
        notes_total += int(has_notes)
        page = {"page": i, "png": png, "title_text_found_in_pdf": all(squash(t) in ntext for t in titles) if titles else None,
                "pictures_in_slide": pics, "images_in_pdf_page": pdf_imgs, "page_text_chars": len(text.strip()), "has_notes": has_notes}
        if titles and not all(squash(t) in ntext for t in titles):
            page["flag"] = "title text missing from rendered page"
            rep["issues"].append(f"page {i}: title text missing from rendered page")
        if imgs and pics > (pdf_imgs or 0):
            page["flag"] = "fewer images on PDF page than pictures on slide"
            rep["issues"].append(f"page {i}: {pics} pictures on slide, {pdf_imgs} images on PDF page")
        if not text.strip() and pics == 0:
            page["flag"] = "empty page"
            rep["issues"].append(f"page {i}: empty page")
        rep["pages"].append(page)
    rep["notes_pages"] = notes_total
    if len(pngs) != len(prs.slides):
        rep["issues"].append(f"PDF has {len(pngs)} pages, pptx has {len(prs.slides)} slides")
    if rep["font_substitution_suspected"]:
        rep["issues"].append("font substitution suspected: " + ", ".join(rep["font_substitution_suspected"]))
    rep["ok"] = not any(("missing" in i or "fewer" in i or "pages" in i or "empty" in i) for i in rep["issues"])
    json.dump(rep, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"ok": rep["ok"], "pages": len(pngs), "issues": rep["issues"]}, ensure_ascii=False))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
