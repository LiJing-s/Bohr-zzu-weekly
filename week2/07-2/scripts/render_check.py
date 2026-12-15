#!/usr/bin/env python3
"""Stage 4 - Render the real deck and check what an audience would see.

Converts the .pptx with LibreOffice (office-renderer), rasterises every page,
and reports: page count mismatch, blank pages, ink touching slide edges
(overflow / crop risk), shapes outside the slide, fonts that are not installed
(substitution risk) and the overflow risks estimated at build time.

Usage:
  python3 render_check.py --deck /app/work/v1/deck.pptx --out /app/work/v1/render [--dpi 80]
Exit code 0 = rendered (issues listed), 2 = rendering itself failed.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import zipfile

IN = 914400


def run(cmd, timeout=240, env=None):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def fonts_in_pptx(path):
    fonts = set()
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if (n.startswith("ppt/slides/") or n.startswith("ppt/theme/") or n.startswith("ppt/slideMasters/")) and n.endswith(".xml"):
                data = z.read(n).decode("utf-8", "ignore")
                fonts.update(re.findall(r'<a:(?:latin|ea|cs) typeface="([^"]+)"', data))
    return sorted(f for f in fonts if f and not f.startswith("+"))


def installed_fonts():
    try:
        r = run(["fc-list", ":", "family"])
        return {line.strip().lower() for line in r.stdout.splitlines() if line.strip()}, None
    except Exception as e:
        return set(), f"{type(e).__name__}: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dpi", type=int, default=80)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rep = {"deck": args.deck, "status": "ok", "issues": [], "pages_rendered": 0, "fonts_missing": [], "fonts_note": None}

    env = dict(os.environ)
    env.setdefault("HOME", "/tmp")
    out_abs = os.path.abspath(args.out)
    profile = os.path.join(out_abs, "lo_profile")
    try:
        r = run(["soffice", "--headless", f"-env:UserInstallation=file://{profile}", "--convert-to", "pdf",
                 "--outdir", out_abs, os.path.abspath(args.deck)], timeout=240, env=env)
    except subprocess.TimeoutExpired:
        rep["status"] = "render_failed"
        rep["issues"].append({"slide": None, "code": "render_failed", "detail": "soffice timed out after 240 s",
                              "fix": "Retry once with a fresh --out directory; otherwise report partial render honestly."})
        with open(os.path.join(out_abs, "render_report.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 2
    pdf = os.path.join(args.out, os.path.splitext(os.path.basename(args.deck))[0] + ".pdf")
    if r.returncode != 0 or not os.path.isfile(pdf):
        rep["status"] = "render_failed"
        rep["issues"].append({"slide": None, "code": "render_failed",
                              "detail": (r.stderr or r.stdout)[-600:], "fix": "Check that soffice exists; if conversion keeps failing, report partial render honestly."})
        with open(os.path.join(args.out, "render_report.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 2
    rep["pdf"] = pdf
    info = run(["pdfinfo", pdf]).stdout
    m = re.search(r"Pages:\s+(\d+)", info)
    pdf_pages = int(m.group(1)) if m else 0

    from pptx import Presentation
    prs = Presentation(args.deck)
    if pdf_pages != len(prs.slides):
        rep["issues"].append({"slide": None, "code": "page_count_mismatch",
                              "detail": f"pptx has {len(prs.slides)} slides, PDF has {pdf_pages}", "fix": "Re-save; if persistent, note in uncertainty."})
    W, H = prs.slide_width, prs.slide_height
    for i, s in enumerate(prs.slides, start=1):
        for sh in s.shapes:
            if sh.left is None:
                continue
            if sh.left < -IN * 0.02 or sh.top < -IN * 0.02 or sh.left + sh.width > W + IN * 0.02 or sh.top + sh.height > H + IN * 0.02:
                rep["issues"].append({"slide": i, "code": "shape_out_of_slide", "detail": f"{sh.shape_type} '{sh.name}' exceeds slide bounds",
                                      "fix": "Resize or move the shape inside the slide."})

    # fonts
    used = fonts_in_pptx(args.deck)
    installed, err = installed_fonts()
    if err:
        rep["fonts_note"] = f"could not list installed fonts: {err}"
    else:
        missing = []
        for f in used:
            fl = f.lower()
            if not any(fl == fam or fl in fam or fam in fl for fam in installed):
                missing.append(f)
        rep["fonts_missing"] = missing
        if missing:
            rep["issues"].append({"slide": None, "code": "fonts_not_installed",
                                  "detail": f"fonts referenced but not installed: {', '.join(missing)}",
                                  "fix": "Renderer will substitute these; mention in uncertainty or switch to an installed font only if the template allows."})

    # rasterise and look at ink
    prefix = os.path.join(args.out, "slide")
    rr = run(["pdftoppm", "-r", str(args.dpi), "-png", pdf, prefix])
    pngs = sorted(f for f in os.listdir(args.out) if f.startswith("slide") and f.endswith(".png"))
    rep["pages_rendered"] = len(pngs)
    rep["previews"] = [os.path.join(args.out, f) for f in pngs]
    try:
        from PIL import Image
        for i, f in enumerate(pngs, start=1):
            with Image.open(os.path.join(args.out, f)) as im:
                g = im.convert("L")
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
                    rep["issues"].append({"slide": i, "code": "blank_page", "detail": f"ink fraction {frac:.4f}", "fix": "Fill the slide or remove it."})
                elif edge > 0 and edge / max(1, ink) > 0.08 and frac > 0.02:
                    rep["issues"].append({"slide": i, "code": "ink_at_edge", "detail": f"{edge / max(1, ink):.0%} of ink lies within 1.5% of the slide edge",
                                          "fix": "Check the preview: text may overflow its box or a picture may be clipped; shorten text / shrink visual."})
    except Exception as e:
        rep["issues"].append({"slide": None, "code": "raster_check_skipped", "detail": f"{type(e).__name__}: {e}", "fix": "Inspect previews manually."})

    br = os.path.join(os.path.dirname(os.path.abspath(args.deck)), "build_report.json")
    if os.path.isfile(br):
        with open(br, "r", encoding="utf-8") as f:
            build = json.load(f)
        for it in build.get("issues", []):
            rep["issues"].append({"slide": None, "code": "build_issue", "detail": it, "fix": "See build_report.json; trim text or fix the plan."})
    rep["ok"] = not any(i["code"] in ("render_failed", "page_count_mismatch", "blank_page", "ink_at_edge") for i in rep["issues"])
    with open(os.path.join(args.out, "render_report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: rep[k] for k in ("status", "ok", "pages_rendered", "fonts_missing", "issues")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
