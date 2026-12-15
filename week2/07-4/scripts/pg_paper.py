#!/usr/bin/env python3
"""pg_paper.py - turn the real paper PDF into things later steps can cite.

Outputs under <work>/paper/:
  pages.jsonl     text per page (1-based page numbers)
  figures.json    every "Figure/Fig./Table/图/表 N" caption: page, caption text,
                  bbox in PDF points, and the cropped PNG when the picture above
                  the caption could be isolated (tables are listed, not cropped)
  numbers.json    every number with page and 90 chars of context
  index.json      backend, pages, low-text pages (scanned-PDF warning)

Backends: poppler (pdftotext -bbox, pdftoppm). PyMuPDF is used for cropping only
when importable. Nothing is inferred beyond caption-position geometry.

usage: pg_paper.py --pdf /input/paper.pdf [--work /app/work] [--dpi 150] [--max-figures 40]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

CAP = re.compile(r"^(Fig\.?|Figure|FIG\.?|FIGURE|Table|TABLE|Tab\.|图|表|Scheme)\.?\s*(\d+|[IVX]+)\s*[.:|—–-]?\s*(.*)$")
NUM = re.compile(r"(?<![\w.])[+\-−]?\d+(?:[.,]\d+)*%?")


def sh(cmd, timeout=240):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def read_words(path):
    """[(page, W, H, [word...])] with word = {t,x0,y0,x1,y1}."""
    xml = sh(["pdftotext", "-bbox", path, "-"]).stdout
    root = ET.fromstring(xml)
    pages = []
    for pg in (e for e in root.iter() if local(e.tag) == "page"):
        words = []
        for w in (e for e in pg.iter() if local(e.tag) == "word"):
            words.append({"t": (w.text or ""), "x0": float(w.get("xMin")), "y0": float(w.get("yMin")),
                          "x1": float(w.get("xMax")), "y1": float(w.get("yMax"))})
        pages.append({"page": len(pages) + 1, "W": float(pg.get("width")), "H": float(pg.get("height")), "words": words})
    return pages


def group_lines(words):
    """Group words into visual lines by vertical overlap, then sort left→right."""
    lines = []
    for w in sorted(words, key=lambda w: ((w["y0"] + w["y1"]) / 2, w["x0"])):
        yc = (w["y0"] + w["y1"]) / 2
        if lines:
            L = lines[-1]
            overlap = min(L["y1"], w["y1"]) - max(L["y0"], w["y0"])
            if overlap > 0.5 * max(1.0, min(L["y1"] - L["y0"], w["y1"] - w["y0"])):
                L["words"].append(w)
                L["y0"], L["y1"] = min(L["y0"], w["y0"]), max(L["y1"], w["y1"])
                L["x0"], L["x1"] = min(L["x0"], w["x0"]), max(L["x1"], w["x1"])
                continue
        lines.append({"words": [w], "x0": w["x0"], "x1": w["x1"], "y0": w["y0"], "y1": w["y1"]})
    for L in lines:
        L["words"].sort(key=lambda w: w["x0"])
        L["text"] = " ".join(w["t"] for w in L["words"])
        L["yc"] = (L["y0"] + L["y1"]) / 2
    return sorted(lines, key=lambda L: (L["yc"], L["x0"]))


def find_captions(lines, W, H):
    caps = []
    for i, L in enumerate(lines):
        ws = L["words"]
        for k, w in enumerate(ws):
            m = CAP.match(w["t"] + (" " + ws[k + 1]["t"] if k + 1 < len(ws) else ""))
            if not m:
                continue
            # "Figure 3 shows" (no separator, long line) is running text, not a caption
            if not re.match(r"^(Fig|FIG|Table|TABLE|Tab|图|表|Figure|FIGURE|Scheme)\.?\s*\d+[.:|—–]", w["t"] + " " + (ws[k + 1]["t"] if k + 1 < len(ws) else "")) and len(L["text"]) > 300:
                continue
            kind = "table" if m.group(1).lower().startswith(("tab", "表")) else "figure"
            label = f"{m.group(1).rstrip('.')} {m.group(2)}"
            x0 = w["x0"]
            # caption may continue on the next 1-3 lines (short lines, same column)
            cap_lines = [L]
            j = i + 1
            while j < len(lines) and len(cap_lines) < 4 and lines[j]["yc"] - cap_lines[-1]["yc"] < 2.2 * (L["y1"] - L["y0"]) and len(lines[j]["text"]) < 240:
                cap_lines.append(lines[j])
                j += 1
            cap_text = " ".join(c["text"] for c in cap_lines)
            cap_x1 = max(c["x1"] for c in cap_lines)
            cap_bottom = max(c["y1"] for c in cap_lines)
            col = (0.0, W)
            if (cap_x1 - x0) < 0.55 * W:
                col = (0.0, W / 2) if (x0 + cap_x1) / 2 < W / 2 else (W / 2, W)
            caps.append({"kind": kind, "label": label, "page": None, "caption": cap_text[:500],
                         "caption_bbox": [x0, L["y0"], cap_x1, cap_bottom], "column": list(col), "line_index": i})
            break
    return caps


def body_flags(lines, W):
    """Mark justified text lines; then extend the flag to the short last line of each paragraph."""
    flags = []
    for L in lines:
        flags.append(len(L["text"]) >= 45 or len(L["text"].split()) >= 6 or bool(CAP.match(L["text"])))
    for i in range(1, len(lines)):
        if flags[i - 1] and not flags[i]:
            gap = lines[i]["y0"] - lines[i - 1]["y1"]
            h_prev = max(4.0, lines[i - 1]["y1"] - lines[i - 1]["y0"])
            if -0.6 * h_prev <= gap < 1.2 * h_prev and len(lines[i]["text"]) >= 12:
                flags[i] = True
    return flags


def crop_region(caps, lines, W, H):
    """Picture region = column above the caption, down to the last body-text line above it."""
    flags = body_flags(lines, W)
    for c in caps:
        cb = c["caption_bbox"]
        col = c["column"]
        top = 0.04 * H
        for L, is_body in zip(lines, flags):
            if L["yc"] >= cb[1] - 1 or not is_body:
                continue
            if L["x1"] > col[0] + 0.1 * W and L["x0"] < col[1] - 0.1 * W:
                top = max(top, L["y1"] + 3)
        # full-width picture? material between top and caption spans most of the page
        above = [L for L in lines if top - 1 <= L["yc"] < cb[1] - 1]
        xs = [(L["x0"], L["x1"]) for L in above]
        if xs and (max(b for _, b in xs) - min(a for a, _ in xs)) > 0.55 * W and col != (0.0, W):
            col = (0.0, W)
            c["column"] = list(col)
            for L, is_body in zip(lines, flags):
                if L["yc"] >= cb[1] - 1 or not is_body:
                    continue
                top = max(top, L["y1"] + 3)
        box = [col[0] + 2, top + 2, col[1] - 2, cb[1] - 2]
        c["crop_bbox_pt"] = box
        c["crop_frac"] = [box[0] / W, box[1] / H, box[2] / W, box[3] / H]
        c["crop_ok"] = kind_ok(c) and (box[3] - box[1]) > 0.08 * H and (box[2] - box[0]) > 0.2 * W
    return caps


def kind_ok(c):
    return c["kind"] == "figure"


def crop_images(caps, pdf, work, dpi, max_figures):
    from PIL import Image
    os.makedirs(os.path.join(work, "paper", "figures"), exist_ok=True)
    rendered, n = {}, 0
    for c in caps:
        if not c.get("crop_ok") or n >= max_figures:
            c["file"] = None
            continue
        p = c["page"]
        if p not in rendered:
            prefix = os.path.join(work, "paper", f"page{p:03d}")
            r = sh(["pdftoppm", "-r", str(dpi), "-f", str(p), "-l", str(p), "-singlefile", "-png", pdf, prefix])
            rendered[p] = prefix + ".png" if r.returncode == 0 else None
        img = rendered[p]
        try:
            im = Image.open(img)
            Wp, Hp = im.size
            x0, y0, x1, y1 = c["crop_frac"]
            box = (int(x0 * Wp) + 4, int(y0 * Hp) + 4, int(x1 * Wp) - 4, int(y1 * Hp) - 4)
            out = os.path.join(work, "paper", "figures", f"p{p:03d}_{c['label'].replace(' ', '').replace('.', '')}.png")
            im.crop(box).save(out)
            c["file"] = os.path.relpath(out, work)
            c["file_px"] = [box[2] - box[0], box[3] - box[1]]
            n += 1
        except Exception as e:
            c["file"] = None
            c["file_error"] = f"{type(e).__name__}: {e}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--max-figures", type=int, default=40)
    a = ap.parse_args()
    paper = os.path.join(a.work, "paper")
    os.makedirs(paper, exist_ok=True)
    if not os.path.isfile(a.pdf):
        print(json.dumps({"status": "failed", "error": f"{a.pdf} not found"}))
        return 2
    pages = read_words(a.pdf)
    caps, numbers, chars = [], [], []
    with open(os.path.join(paper, "pages.jsonl"), "w", encoding="utf-8") as f:
        for pg in pages:
            lines = group_lines(pg["words"])
            text = "\n".join(L["text"] for L in lines)
            chars.append(len(text.strip()))
            f.write(json.dumps({"page": pg["page"], "text": text}, ensure_ascii=False) + "\n")
            for m in NUM.finditer(text):
                tok = m.group(0)
                if len(tok) < 2:
                    continue
                s, e = max(0, m.start() - 45), min(len(text), m.end() + 45)
                numbers.append({"page": pg["page"], "token": tok, "context": re.sub(r"\s+", " ", text[s:e])})
            for c in find_captions(lines, pg["W"], pg["H"]):
                c["page"] = pg["page"]
                crop_region([c], lines, pg["W"], pg["H"])
                caps.append(c)
    crop_images(caps, a.pdf, a.work, a.dpi, a.max_figures)
    json.dump(caps, open(os.path.join(paper, "figures.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(numbers[:800], open(os.path.join(paper, "numbers.json"), "w", encoding="utf-8"), ensure_ascii=False)
    low = [i + 1 for i, c in enumerate(chars) if c < 100]
    idx = {"backend": "poppler", "pages": len(pages), "chars_per_page": chars, "low_text_pages": low,
           "figures": [{"label": c["label"], "kind": c["kind"], "page": c["page"], "file": c.get("file"),
                        "caption": c["caption"][:160]} for c in caps],
           "figures_cropped": sum(1 for c in caps if c.get("file")), "numbers": len(numbers)}
    if len(low) > len(pages) * 0.5:
        idx["warning"] = "most pages have almost no text: scanned PDF; run the OCR tool and mark text as OCR-derived"
    json.dump(idx, open(os.path.join(paper, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(idx, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
