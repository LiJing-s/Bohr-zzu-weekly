#!/usr/bin/env python3
"""Stage 1 - Source extraction: turn the real paper PDF into page text, caption
index, figure crops and a number index that later stages cite verbatim.

Backends: PyMuPDF (fitz) if importable, otherwise poppler (pdftotext/pdftoppm).
All outputs go to <work>/source/. Nothing is inferred: every record carries the
page and bounding box it came from.

Usage:
  python3 extract_source.py --pdf /input/paper.pdf [--work /app/work] [--dpi 150]
                            [--max-figures 40] [--no-figures]
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys

CAPTION_RE = re.compile(
    r"^\s*(Fig(?:ure)?\.?|FIG(?:URE)?\.?|Table|TABLE|Tab\.|图|表|Scheme|Diagram)\s*\.?\s*(\d+|[IVX]+|[A-Z]?\d+)",
    re.UNICODE)
NUM_RE = re.compile(r"(?<![\w.])[+\-−]?\d+(?:[.,]\d+)*(?:\s?%|\s?[a-zA-Zµμ]{1,4})?")
BODY_MIN_CHARS = 220


def run(cmd, timeout=240):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def pdf_pages_poppler(path):
    r = run(["pdfinfo", path])
    m = re.search(r"Pages:\s+(\d+)", r.stdout)
    return int(m.group(1)) if m else 0


def extract_poppler(path, work, dpi, max_figures):
    r = run(["pdftotext", "-layout", path, "-"])
    pages_text = r.stdout.split("\f")
    if pages_text and not pages_text[-1].strip():
        pages_text = pages_text[:-1]
    r = run(["pdftotext", "-bbox-layout", path, "-"])
    import xml.etree.ElementTree as ET
    root = ET.fromstring(r.stdout)
    # pdftotext emits XHTML with a namespace; match on local tag names
    def local(tag):
        return tag.rsplit("}", 1)[-1]
    pages = []
    for i, page in enumerate(x for x in root.iter() if local(x.tag) == "page"):
        blocks = []
        for blk in (x for x in page.iter() if local(x.tag) == "block"):
            words = [w.text or "" for w in (x for x in blk.iter() if local(x.tag) == "word")]
            text = " ".join(words)
            raw_lines = []
            for ln in (x for x in blk.iter() if local(x.tag) == "line"):
                words = [{"t": w.text or "", "xMin": float(w.get("xMin")), "xMax": float(w.get("xMax"))}
                         for w in (x for x in ln.iter() if local(x.tag) == "word")]
                raw_lines.append({"text": " ".join(w["t"] for w in words), "words": words,
                                  "yMin": float(ln.get("yMin")), "yMax": float(ln.get("yMax")),
                                  "xMin": float(ln.get("xMin")), "xMax": float(ln.get("xMax"))})
            # some producers split one visual line into several <line> elements; merge those on the same baseline
            merged = []
            for ln in sorted(raw_lines, key=lambda l: ((l["yMin"] + l["yMax"]) / 2, l["xMin"])):
                yc = (ln["yMin"] + ln["yMax"]) / 2
                same_baseline = False
                if merged:
                    pv = merged[-1]
                    overlap = min(pv["yMax"], ln["yMax"]) - max(pv["yMin"], ln["yMin"])
                    same_baseline = overlap > 0.5 * max(1.0, min(pv["yMax"] - pv["yMin"], ln["yMax"] - ln["yMin"])) or abs((pv["yMin"] + pv["yMax"]) / 2 - yc) < 3.5
                if same_baseline:
                    prev = merged[-1]
                    prev["words"] = sorted(prev["words"] + ln["words"], key=lambda w: w["xMin"])
                    prev["text"] = " ".join(w["t"] for w in prev["words"])
                    prev["xMax"] = max(prev["xMax"], ln["xMax"])
                else:
                    merged.append(dict(ln))
            lines = sorted(merged, key=lambda l: ((l["yMin"] + l["yMax"]) / 2, l["xMin"]))
            blocks.append({"text": text, "xMin": float(blk.get("xMin")), "yMin": float(blk.get("yMin")),
                           "xMax": float(blk.get("xMax")), "yMax": float(blk.get("yMax")), "lines": lines})
        pages.append({"page": i + 1, "width": float(page.get("width")), "height": float(page.get("height")),
                      "blocks": blocks,
                      "text": pages_text[i] if i < len(pages_text) else "\n".join(b["text"] for b in blocks)})
    render = lambda p: render_page_poppler(path, p, dpi, work)
    return pages, render


def extract_fitz(path, work, dpi, max_figures):
    import fitz
    doc = fitz.open(path)
    pages = []
    for i, pg in enumerate(doc):
        blocks = []
        d = pg.get_text("dict")
        for b in d["blocks"]:
            if b.get("type") != 0:
                continue
            lines = []
            for ln in b["lines"]:
                t = "".join(s["text"] for s in ln["spans"])
                lines.append({"text": t, "words": None, "xMin": ln["bbox"][0], "yMin": ln["bbox"][1], "xMax": ln["bbox"][2], "yMax": ln["bbox"][3]})
            blocks.append({"text": " ".join(l["text"] for l in lines), "xMin": b["bbox"][0], "yMin": b["bbox"][1],
                           "xMax": b["bbox"][2], "yMax": b["bbox"][3], "lines": lines})
        pages.append({"page": i + 1, "width": pg.rect.width, "height": pg.rect.height, "blocks": blocks, "text": pg.get_text()})
    def render(p):
        out = os.path.join(work, "source", "pages", f"p{p:03d}.png")
        doc[p - 1].get_pixmap(dpi=dpi).save(out)
        return out
    return pages, render


def render_page_poppler(path, p, dpi, work):
    os.makedirs(os.path.join(work, "source", "pages"), exist_ok=True)
    prefix = os.path.join(work, "source", "pages", f"p{p:03d}")
    run(["pdftoppm", "-r", str(dpi), "-f", str(p), "-l", str(p), "-singlefile", "-png", path, prefix])
    return prefix + ".png"


def caption_start(ln, block_len):
    """Return (match, caption_text, x0) when a line contains a caption start, else None."""
    ws = ln.get("words")
    if ws:
        for i, w in enumerate(ws):
            nxt = ws[i + 1]["t"] if i + 1 < len(ws) else ""
            m = CAPTION_RE.match(w["t"] + " " + nxt)
            if not m:
                continue
            rest = nxt[:1]
            if rest in (".", ":", "—", "–", "|") or block_len < 320:
                return m, " ".join(x["t"] for x in ws[i:]), w["xMin"]
        return None
    m = CAPTION_RE.match(ln["text"])
    if not m:
        return None
    rest = ln["text"][m.end():m.end() + 1]
    if rest in (".", ":", "—", "–", "|") or block_len < 320:
        return m, ln["text"], ln["xMin"]
    return None


def find_captions(pages):
    caps = []
    for pg in pages:
        W, H = pg["width"], pg["height"]
        blocks = sorted(pg["blocks"], key=lambda b: (round(b["yMin"]), b["xMin"]))
        for b in blocks:
            if not b["lines"]:
                continue
            first = None
            for ln in b["lines"][:3]:
                hit = caption_start(ln, len(b["text"]))
                if hit:
                    first = (ln,) + hit
                    break
            if not first:
                continue
            ln0, m, cap_first_text, cap_x0 = first
            kind = "table" if m.group(1).lower().startswith(("tab", "表")) else "figure"
            label = f"{m.group(1).rstrip('.')} {m.group(2)}"
            idx0 = b["lines"].index(ln0)
            cap_lines = [cap_first_text]
            for ln in b["lines"][idx0 + 1:]:
                if len(cap_lines) < 4 and not CAPTION_RE.match(ln["text"]) and len(ln["text"]) < 220:
                    cap_lines.append(ln["text"])
                else:
                    break
            cap_bottom = b["lines"][idx0 + len(cap_lines) - 1]["yMax"]
            cap_top = ln0["yMin"]
            cap_x1 = max([cap_x0] + [l["xMax"] for l in b["lines"][idx0:idx0 + len(cap_lines)]])
            # column of the caption
            if (cap_x1 - cap_x0) < 0.55 * W and W > 0:
                cx = (cap_x0 + cap_x1) / 2
                col = (0.0, W / 2) if cx < W / 2 else (W / 2, W)
            else:
                col = (0.0, W)
            def walk_up(col):
                top = 0.04 * H
                for above in reversed([x for x in blocks if x["yMax"] <= cap_top + 2 and x is not b]):
                    in_col = above["xMax"] > col[0] + 0.1 * W and above["xMin"] < col[1] - 0.1 * W
                    if not in_col:
                        continue
                    if len(above["text"]) >= BODY_MIN_CHARS or CAPTION_RE.match(above["lines"][0]["text"] if above["lines"] else ""):
                        return min(cap_top, above["yMax"] + 4)
                above_same = [l for l in b["lines"][:idx0] if len(l["text"]) >= BODY_MIN_CHARS]
                if above_same:
                    return min(cap_top, above_same[-1]["yMax"] + 4)
                return top
            top = walk_up(col)
            # if the material between `top` and the caption spans most of the page, the figure is full width
            xs = [(l["xMin"], l["xMax"]) for x in blocks if x is not b and top <= x["yMin"] < cap_top + 8 for l in x["lines"]]
            xs += [(l["xMin"], l["xMax"]) for l in b["lines"][:idx0] if top <= l["yMin"] < cap_top + 8]
            if xs and (max(e for _, e in xs) - min(s for s, _ in xs)) > 0.55 * W and col != (0.0, W):
                col = (0.0, W)
                top = walk_up(col)
            crop = [col[0] + 2, top + 2, col[1] - 2, max(top + 10, cap_top - 2)]
            caps.append({"kind": kind, "label": label, "page": pg["page"], "caption": " ".join(cap_lines)[:400],
                         "caption_bbox": [cap_x0, cap_top, cap_x1, cap_bottom], "crop_bbox_pdf_pt": crop,
                         "crop_bbox_frac": [crop[0] / W, crop[1] / H, crop[2] / W, crop[3] / H],
                         "crop_ok": (crop[3] - crop[1]) > 0.08 * H and (crop[2] - crop[0]) > 0.2 * W})
    return caps


def crop_figures(caps, render, dpi, work, max_figures):
    os.makedirs(os.path.join(work, "source", "figures"), exist_ok=True)
    done = 0
    rendered = {}
    for c in caps:
        if c["kind"] != "figure" or not c["crop_ok"] or done >= max_figures:
            c.setdefault("image", None)
            continue
        p = c["page"]
        if p not in rendered:
            try:
                rendered[p] = render(p)
            except Exception as e:
                rendered[p] = None
                c["image"] = None
                c["image_error"] = f"{type(e).__name__}: {e}"
                continue
        img = rendered[p]
        try:
            from PIL import Image
            with Image.open(img) as im:
                W, H = im.size
                x0, y0, x1, y1 = c["crop_bbox_frac"]
                box = (int(x0 * W) + 4, int(y0 * H) + 4, int(x1 * W) - 4, int(y1 * H) - 4)
                if box[2] - box[0] < 40 or box[3] - box[1] < 40:
                    raise ValueError("crop too small")
                out = os.path.join(work, "source", "figures", f"p{p:03d}_{c['label'].replace(' ', '').replace('.', '')}.png")
                im.crop(box).save(out)
                c["image"] = os.path.relpath(out, work)
                c["image_px"] = [box[2] - box[0], box[3] - box[1]]
                done += 1
        except Exception as e:
            c["image"] = None
            c["image_error"] = f"{type(e).__name__}: {e}"
    return caps


def number_index(pages, limit=600):
    idx = []
    for pg in pages:
        text = pg["text"]
        for m in NUM_RE.finditer(text):
            tok = m.group(0).strip()
            if len(tok) < 2 or tok.isdigit() and len(tok) < 2:
                continue
            s, e = max(0, m.start() - 45), min(len(text), m.end() + 45)
            ctx = re.sub(r"\s+", " ", text[s:e])
            idx.append({"page": pg["page"], "token": tok, "context": ctx})
            if len(idx) >= limit:
                return idx
    return idx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--max-figures", type=int, default=40)
    ap.add_argument("--no-figures", action="store_true")
    args = ap.parse_args()

    src = os.path.join(args.work, "source")
    os.makedirs(src, exist_ok=True)
    report = {"pdf": args.pdf, "status": "ok", "backend": None}
    try:
        try:
            import fitz  # noqa: F401
            pages, render = extract_fitz(args.pdf, args.work, args.dpi, args.max_figures)
            report["backend"] = "pymupdf"
        except ImportError:
            pages, render = extract_poppler(args.pdf, args.work, args.dpi, args.max_figures)
            report["backend"] = "poppler"
    except Exception as e:
        report["status"] = "failed"
        report["error"] = f"{type(e).__name__}: {e}"
        with open(os.path.join(src, "source_index.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    with open(os.path.join(src, "pages.jsonl"), "w", encoding="utf-8") as f:
        for pg in pages:
            f.write(json.dumps({"page": pg["page"], "text": pg["text"]}, ensure_ascii=False) + "\n")

    caps = find_captions(pages)
    if not args.no_figures:
        caps = crop_figures(caps, render, args.dpi, args.work, args.max_figures)
    with open(os.path.join(src, "captions.json"), "w", encoding="utf-8") as f:
        json.dump(caps, f, ensure_ascii=False, indent=1)
    nums = number_index(pages)
    with open(os.path.join(src, "numbers.json"), "w", encoding="utf-8") as f:
        json.dump(nums, f, ensure_ascii=False)

    chars = [len(pg["text"].strip()) for pg in pages]
    report.update({
        "pages": len(pages),
        "chars_per_page_min": min(chars) if chars else 0,
        "chars_per_page_median": sorted(chars)[len(chars) // 2] if chars else 0,
        "low_text_pages": [i + 1 for i, c in enumerate(chars) if c < 100],
        "captions": [{"label": c["label"], "kind": c["kind"], "page": c["page"], "image": c.get("image"),
                      "caption": c["caption"][:140]} for c in caps],
        "figures_cropped": sum(1 for c in caps if c.get("image")),
        "numbers_indexed": len(nums),
        "page_text_files": os.path.join("source", "pages.jsonl"),
    })
    if report["low_text_pages"] and len(report["low_text_pages"]) > len(pages) * 0.5:
        report["warning"] = ("Most pages have almost no extractable text: the PDF is probably scanned. "
                             "Run the environment OCR tool on those pages and mark the text as OCR-derived.")
    with open(os.path.join(src, "source_index.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
