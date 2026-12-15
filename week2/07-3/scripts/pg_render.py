#!/usr/bin/env python3
"""pg_render.py - export the real deck with LibreOffice and inspect every page.

Produces <out>/<deck>.pdf, <out>/slide-N.png and <out>/render_report.json with:
  page_count   PDF pages vs slides
  blank        pages with almost no ink
  edge_ink     pages where >8% of ink lies within 1.5% of the slide border
               (text running out of its box or a clipped picture)
  bounds       shapes extending beyond the slide
  fonts        fonts named in the deck that are not installed (substitution risk)
`ok` is true when none of page_count/blank/edge_ink/bounds failed.

usage: pg_render.py --deck /app/work/v1/deck.pptx --out /app/work/v1 [--dpi 80]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import zipfile

IN = 914400


def sh(cmd, timeout=240, env=None):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def deck_fonts(path):
    fonts = set()
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith(".xml") and n.startswith(("ppt/slides/", "ppt/theme/", "ppt/slideMasters/", "ppt/slideLayouts/")):
                fonts.update(re.findall(r'<a:(?:latin|ea|cs) typeface="([^"]+)"', z.read(n).decode("utf-8", "ignore")))
    return sorted(f for f in fonts if f and not f.startswith("+"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", type=int, default=80)
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    rep = {"deck": a.deck, "ok": False, "issues": [], "fonts_missing": []}
    env = dict(os.environ)
    env.setdefault("HOME", "/tmp")
    try:
        r = sh(["soffice", "--headless", f"-env:UserInstallation=file://{out}/lo_profile", "--convert-to", "pdf",
                "--outdir", out, os.path.abspath(a.deck)], timeout=240, env=env)
    except subprocess.TimeoutExpired:
        r = None
        rep["issues"].append({"code": "render_failed", "detail": "soffice timed out after 240 s"})
    pdf = os.path.join(out, os.path.splitext(os.path.basename(a.deck))[0] + ".pdf")
    if r is not None and (r.returncode != 0 or not os.path.isfile(pdf)):
        rep["issues"].append({"code": "render_failed", "detail": (r.stderr or r.stdout)[-500:]})
    if any(i["code"] == "render_failed" for i in rep["issues"]):
        json.dump(rep, open(os.path.join(out, "render_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 2
    from pptx import Presentation
    prs = Presentation(a.deck)
    n = len(prs.slides)
    info = sh(["pdfinfo", pdf]).stdout
    pdf_pages = int((re.search(r"Pages:\s+(\d+)", info) or re.search(r"(\d+)", "0")).group(1))
    rep["pdf"], rep["pages_rendered"], rep["slide_count"] = pdf, pdf_pages, n
    if pdf_pages != n:
        rep["issues"].append({"code": "page_count", "detail": f"{n} slides but {pdf_pages} PDF pages"})
    W, H = prs.slide_width, prs.slide_height
    for i, s in enumerate(prs.slides, 1):
        for shape in s.shapes:
            if shape.left is None:
                continue
            if shape.left < -0.02 * IN or shape.top < -0.02 * IN or shape.left + shape.width > W + 0.02 * IN or shape.top + shape.height > H + 0.02 * IN:
                rep["issues"].append({"code": "bounds", "slide": i, "detail": f"'{shape.name}' extends past the slide"})
    installed = {l.strip().lower() for l in sh(["fc-list", ":", "family"]).stdout.splitlines() if l.strip()}
    for f in deck_fonts(a.deck):
        if not any(f.lower() == fam or f.lower() in fam or fam in f.lower() for fam in installed):
            rep["fonts_missing"].append(f)
    if rep["fonts_missing"]:
        rep["issues"].append({"code": "fonts", "detail": "not installed, renderer substitutes: " + ", ".join(rep["fonts_missing"])})
    sh(["pdftoppm", "-r", str(a.dpi), "-png", pdf, os.path.join(out, "slide")])
    pngs = sorted(f for f in os.listdir(out) if re.match(r"slide-\d+\.png$", f))
    rep["previews"] = [os.path.join(out, f) for f in pngs]
    try:
        from PIL import Image
        for i, f in enumerate(pngs, 1):
            g = Image.open(os.path.join(out, f)).convert("L")
            w, h = g.size
            px = g.load()
            ink = edge = total = 0
            ex, ey = max(1, int(w * 0.015)), max(1, int(h * 0.015))
            for y in range(0, h, 2):
                for x in range(0, w, 2):
                    total += 1
                    if px[x, y] < 235:
                        ink += 1
                        if x < ex or x >= w - ex or y < ey or y >= h - ey:
                            edge += 1
            frac = ink / max(1, total)
            if frac < 0.002:
                rep["issues"].append({"code": "blank", "slide": i, "detail": f"ink fraction {frac:.4f}"})
            elif ink and edge / ink > 0.08 and frac > 0.02:
                rep["issues"].append({"code": "edge_ink", "slide": i, "detail": f"{edge / ink:.0%} of ink within the slide border"})
    except Exception as e:
        rep["issues"].append({"code": "raster_check_skipped", "detail": f"{type(e).__name__}: {e}"})
    rep["ok"] = not any(i["code"] in ("page_count", "blank", "edge_ink", "bounds", "raster_check_skipped") for i in rep["issues"])
    json.dump(rep, open(os.path.join(out, "render_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({k: rep[k] for k in ("ok", "pages_rendered", "fonts_missing", "issues")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
