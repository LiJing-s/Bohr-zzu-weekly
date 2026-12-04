#!/usr/bin/env python3
"""Geometry-aware scientific PDF extraction using Poppler's native reading order.

Primary channel: pdftotext -bbox-layout. Its flow/block/line order is preserved; this
script never re-clusters unrelated words merely because they share a y coordinate.
Optional MuPDF adds font sizes, image boxes and page-local vector ruling lines.

Outputs under --work: pages.json, segments.json, text/<stem>.txt, diagnostics.json.
All coordinates are PDF points with a top-left origin; page numbers are 1-based.
Only Python's standard library and command-line Poppler are required.
"""
import argparse
import html
import json
import math
import re
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MATH_CHARS = set("αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ∑∏∫√∂∇∞±×÷·≤≥≠≈∝→←↔∈∉⊂⊆∪∩∧∨¬")
SCRIPT_TOKEN = re.compile(r"^[A-Za-z0-9α-ωΑ-Ω+\-]+$")
CAPTION_RE = re.compile(r"^\s*(Fig(?:ure)?\.?|Table|Tab\.)\s*([A-Z]?\d+[A-Z]?)\s*([:.])?", re.I)
SECTION_RE = re.compile(r"^\s*([1-9]\d{0,2}(?:\.\d{1,3}){0,3})(?:\.\s+|\s+|$)(.*)$")
HEADING_WORDS = {"abstract", "introduction", "background", "related work", "methods", "method",
                 "methodology", "materials and methods", "experiments", "experimental", "results",
                 "discussion", "conclusion", "conclusions", "references", "bibliography", "appendix",
                 "acknowledgments", "acknowledgements", "supplementary material"}


def run(cmd, timeout=120):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s: {cmd[0]}"
    except Exception as exc:
        return 1, "", str(exc)


def box(elem):
    a = elem.attrib
    if "xMin" in a:
        x0, y0, x1, y1 = (float(a[k]) for k in ("xMin", "yMin", "xMax", "yMax"))
    else:
        b = a.get("bbox", {})
        x0, y0 = float(b.get("x", 0)), float(b.get("y", 0))
        x1, y1 = x0 + float(b.get("w", 0)), y0 + float(b.get("h", 0))
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}


def union(items):
    items = [x for x in items if x]
    if not items:
        return {"x0": 0.0, "y0": 0.0, "x1": 0.0, "y1": 0.0}
    return {"x0": min(x["x0"] for x in items), "y0": min(x["y0"] for x in items),
            "x1": max(x["x1"] for x in items), "y1": max(x["y1"] for x in items)}


def center(b):
    return ((b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2)


def children(elem, name):
    return [x for x in list(elem) if x.tag.split("}")[-1] == name]


def descendants(elem, name):
    return [x for x in elem.iter() if x.tag.split("}")[-1] == name]


def word_height(word):
    return max(0.1, word["loc"]["y1"] - word["loc"]["y0"])


def normalize_scripts(words, force_math=False):
    """Conservative sub/superscript annotation; raw_text remains available separately."""
    if not words:
        return ""
    heights = [word_height(w) for w in words]
    base_h = statistics.median(heights)
    out = []
    for w in sorted(words, key=lambda x: (x["loc"]["x0"], x["loc"]["y0"])):
        token = w["text"]
        h = word_height(w)
        if out and SCRIPT_TOKEN.match(token) and h < base_h * 0.84:
            prev = out[-1]
            base = prev["text"]
            pb, wb = prev["loc"], w["loc"]
            pcy, wcy = center(pb)[1], center(wb)[1]
            gap = wb["x0"] - pb["x1"]
            base_clean = base.strip(".,;:()[]{}")
            likely_base = len(base_clean) <= 2 or any(c in MATH_CHARS for c in base_clean) or (force_math and len(base_clean) <= 8)
            if likely_base and -pb["x1"] + pb["x0"] <= gap <= max(8.0, base_h * 0.9) and abs(wcy - pcy) >= 1.0:
                marker = "^" if wcy < pcy else "_"
                prev["text"] = base + marker + token
                prev["loc"] = union([pb, wb])
                continue
        out.append({"text": token, "loc": dict(w["loc"])})
    return " ".join(x["text"] for x in out)


def parse_bbox(xml_text):
    root = ET.fromstring(xml_text)
    pages = []
    for pi, page in enumerate(descendants(root, "page"), 1):
        width, height = float(page.attrib["width"]), float(page.attrib["height"])
        blocks = []
        for fi, flow in enumerate(children(page, "flow")):
            for block in children(flow, "block"):
                lines = []
                for line in children(block, "line"):
                    words = []
                    for we in children(line, "word"):
                        text = html.unescape("".join(we.itertext()))
                        if not text.strip():
                            continue
                        words.append({"text": text, "loc": box(we)})
                    if not words:
                        continue
                    raw = " ".join(w["text"] for w in words)  # native word order is the verbatim evidence
                    line_loc = box(line)
                    vertical = (line_loc["y1"]-line_loc["y0"]) > 1.5*(line_loc["x1"]-line_loc["x0"])
                    ordered_words = sorted(words, key=lambda x: x["loc"]["y0"] if vertical else x["loc"]["x0"])
                    n_math = sum(ch in MATH_CHARS for ch in raw)
                    math_zone = n_math >= 1 and (n_math/max(1,len(raw)) >= 0.1 or len(raw) <= 40)
                    lines.append({"loc": line_loc, "words": words, "raw_text": raw,
                                  "text": normalize_scripts(ordered_words, force_math=math_zone),
                                  "vertical": vertical,
                                  "height": statistics.median([word_height(w) for w in words])})
                if lines:
                    blocks.append({"flow_index": fi, "lines": lines, "loc": union([x["loc"] for x in lines])})
        pages.append({"page": pi, "width": width, "height": height, "blocks": blocks})
    return pages


def mutool_page(pdf, page):
    """Return font/image data for one page only; no cross-page leakage."""
    result = {"fonts": {}, "images": [], "rulings": [], "warnings": []}
    code, out, err = run(["mutool", "draw", "-q", "-F", "stext.json", "-o", "-", str(pdf), str(page)], 45)
    if code == 0:
        try:
            data = json.loads(out)
            for page_data in data.get("pages", []):
                for block in page_data.get("blocks", []):
                    if block.get("type") == "image":
                        result["images"].append(box(block))
                    for line in block.get("lines", []):
                        text = re.sub(r"\s+", " ", (line.get("text") or "").strip())
                        font = line.get("font") or {}
                        if text and text not in result["fonts"]:
                            result["fonts"][text] = {"size": font.get("size"), "weight": font.get("weight"),
                                                     "style": font.get("style"), "name": font.get("name")}
        except Exception as exc:
            result["warnings"].append(f"stext parse: {exc}")
    elif code != 127:
        result["warnings"].append(f"stext: {err[:160]}")
    code, out, err = run(["mutool", "draw", "-q", "-F", "trace", "-o", "-", str(pdf), str(page)], 45)
    if code == 0:
        result["rulings"] = parse_rulings(out)
    elif code != 127:
        result["warnings"].append(f"trace: {err[:160]}")
    return result


def parse_rulings(trace):
    """Extract page-local horizontal/vertical vector segments, including rectangles."""
    lines = []
    pattern = re.compile(r'<(stroke_path|fill_path)[^>]*transform="([\d.eE+\- ]+)"[^>]*>(.*?)</\1>', re.S)
    point_re = re.compile(r'<(moveto|lineto)\s+x="([\d.eE+\-]+)"\s+y="([\d.eE+\-]+)"')
    rect_re = re.compile(r'<rect\s+x="([\d.eE+\-]+)"\s+y="([\d.eE+\-]+)"\s+w="([\d.eE+\-]+)"\s+h="([\d.eE+\-]+)"')
    for match in pattern.finditer(trace):
        try:
            a, b, c, d, e, f = (float(x) for x in match.group(2).split()[:6])
        except Exception:
            continue
        pts = [(float(x), float(y)) for _tag, x, y in point_re.findall(match.group(3))]
        for _x, _y, w, h in rect_re.findall(match.group(3)):
            x, y, w, h = float(_x), float(_y), float(w), float(h)
            pts.extend([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)])
        transformed = [(a*x + c*y + e, b*x + d*y + f) for x, y in pts]
        for p, q in zip(transformed, transformed[1:]):
            x1, y1 = p; x2, y2 = q
            if abs(y2-y1) < 0.6 and abs(x2-x1) >= 6:
                lines.append({"orientation": "h", "x0": min(x1,x2), "x1": max(x1,x2), "y0": (y1+y2)/2, "y1": (y1+y2)/2})
            elif abs(x2-x1) < 0.6 and abs(y2-y1) >= 6:
                lines.append({"orientation": "v", "x0": (x1+x2)/2, "x1": (x1+x2)/2, "y0": min(y1,y2), "y1": max(y1,y2)})
    # Coalesce collinear touching/overlapping segments.
    merged = []
    for orient in ("h", "v"):
        selected = [x for x in lines if x["orientation"] == orient]
        groups = {}
        for x in selected:
            key = round(x["y0"] if orient == "h" else x["x0"], 1)
            groups.setdefault(key, []).append(x)
        for group in groups.values():
            group.sort(key=lambda x: x["x0"] if orient == "h" else x["y0"])
            for item in group:
                if merged and merged[-1]["orientation"] == orient:
                    last = merged[-1]
                    same = abs(last["y0"]-item["y0"]) < 0.8 if orient == "h" else abs(last["x0"]-item["x0"]) < 0.8
                    touching = item["x0"] <= last["x1"]+2 if orient == "h" else item["y0"] <= last["y1"]+2
                    if same and touching:
                        if orient == "h": last["x1"] = max(last["x1"], item["x1"])
                        else: last["y1"] = max(last["y1"], item["y1"])
                        continue
                merged.append(dict(item))
    return merged


def caption_match(text):
    match = CAPTION_RE.match(text)
    if not match:
        return None
    if not match.group(3):
        remainder = text[match.end():].strip()
        if remainder and (remainder[0].islower() or re.match(r"(?:summarizes|shows|presents|lists|reports|compares|contains)\b", remainder, re.I)):
            return None
    return match


def raw_block(block):
    return "\n".join(x["raw_text"] for x in block["lines"])


def normalized_block(block):
    return "\n".join(x["text"] for x in block["lines"])


def paragraph_text(block):
    """Join native lines within one native block, conservatively repairing end-line hyphenation."""
    parts = [x["text"].strip() for x in block["lines"]]
    text = ""
    for part in parts:
        if not text:
            text = part
        elif text.endswith("-") and part and part[0].islower():
            text = text[:-1] + part
        else:
            text += " " + part
    return re.sub(r"\s+", " ", text).strip()


def initial_tag(block, body_h):
    text = paragraph_text(block)
    flat = re.sub(r"\s+", " ", text).strip()
    low = flat.lower().strip(" :.")
    if caption_match(flat):
        return "table_caption" if flat.lower().startswith(("table", "tab.")) else "figure_caption"
    if low in HEADING_WORDS:
        return "heading"
    m = SECTION_RE.match(flat)
    if m and m.group(2) and re.search(r"[A-Za-z\u4e00-\u9fff]", m.group(2)) and len(flat) <= 100:
        return "heading"
    if re.fullmatch(r"(?:[1-9]\d?|[1-9]\d?(?:\.\d{1,2}){1,3})", flat):
        return "heading_number"
    if block["lines"]:
        total_chars = sum(len(x.get("raw_text", "")) for x in block["lines"])
        vertical_chars = sum(len(x.get("raw_text", "")) for x in block["lines"] if x.get("vertical"))
        if total_chars and vertical_chars/total_chars > 0.5:
            return "margin_note"
    # Large text alone is not a section heading: figures often contain large labels.
    # Numbered/known headings are handled above; title detection is a separate first-page task.
    if len(block["lines"]) == 1 and re.fullmatch(r"(?:page\s+)?\d{1,4}|[ivxlcdm]+", flat, re.I):
        return "page_number_candidate"
    return "body"


def refresh_block(block, lines, tag=None):
    block["lines"] = lines
    block["loc"] = union([x["loc"] for x in lines])
    block["raw_text"] = "\n".join(x["raw_text"] for x in lines)
    block["text"] = "\n".join(x["text"] for x in lines)
    block["paragraph_text"] = paragraph_text(block)
    if tag:
        block["tag"] = tag
    return block


def split_mixed_column_blocks(page, body_h):
    """Split only native blocks with proven same-baseline column mixing.

    This is deliberately not a page-wide word reclustering. A continuous region is
    reordered only after such a mixed block is found; large gaps and headings stop it.
    """
    blocks = page["blocks"]
    mixed = {}
    for block in blocks:
        if block.get("tag") != "body" or len(block.get("lines", [])) < 2:
            continue
        clusters = []
        for line in sorted(block["lines"], key=lambda x: x["loc"]["x0"]):
            if clusters and abs(line["loc"]["x0"]-statistics.median(x["loc"]["x0"] for x in clusters[-1])) <= 45:
                clusters[-1].append(line)
            else:
                clusters.append([line])
        if len(clusters) < 2:
            continue
        starts = [statistics.median(x["loc"]["x0"] for x in c) for c in clusters]
        if min(b-a for a,b in zip(starts,starts[1:])) < 80:
            continue
        y0 = min(x["loc"]["y0"] for c in clusters for x in c)
        y1 = max(x["loc"]["y1"] for c in clusters for x in c)
        # Every column must cover a substantial part of the mixed block's vertical range.
        if any(max(x["loc"]["y1"] for x in c)-min(x["loc"]["y0"] for x in c) < (y1-y0)*0.35 for c in clusters):
            continue
        mixed[block.get("block_index")] = clusters
    if not mixed:
        page["column_order_regions"] = []
        return
    sources = []
    expanded = []
    for block in blocks:
        clusters = mixed.get(block.get("block_index"))
        if not clusters:
            expanded.append(block)
            continue
        sources.append({"source_block_index":block.get("block_index"),"loc":block["loc"],"raw_text":block.get("raw_text","")})
        for ci,lines in enumerate(clusters):
            clone = {k:v for k,v in block.items() if k not in {"lines","loc","raw_text","text","paragraph_text"}}
            clone["split_from_native"] = block.get("block_index")
            clone["column_index"] = ci
            refresh_block(clone,lines,"body")
            expanded.append(clone)
    for i,block in enumerate(expanded):
        block["block_index"] = i
    page["blocks"] = expanded
    page["mixed_column_sources"] = sources
    regions = []
    for i,block in enumerate(expanded):
        if "split_from_native" not in block or block.get("column_index") != 0:
            continue
        starts = [statistics.median(x["loc"]["x0"] for x in c) for c in mixed[block["split_from_native"]]]
        run = [block];j = i+1;previous_y = block["loc"]["y0"]
        while j < len(expanded):
            candidate = expanded[j]
            if candidate.get("tag") != "body" or candidate["loc"]["y0"]-previous_y > max(60,body_h*6):
                break
            nearest = min(range(len(starts)),key=lambda k:abs(candidate["loc"]["x0"]-starts[k]))
            if abs(candidate["loc"]["x0"]-starts[nearest]) > 60:
                break
            if "column_index" not in candidate:candidate["column_index"] = nearest
            run.append(candidate);previous_y = candidate["loc"]["y0"];j += 1
        if len(run) > 1:
            ordered = sorted(run,key=lambda x:(x.get("column_index",0),x["loc"]["y0"],x["loc"]["x0"]))
            expanded[i:j] = ordered
            regions.append({"columns":len(starts),"column_x0":starts,"loc":union([x["loc"] for x in run]),
                            "method":"native_line_column_split","source_block_index":block["split_from_native"]})
            break
    for i,block in enumerate(expanded):block["block_index"] = i
    page["column_order_regions"] = regions


def split_inline_table_captions(blocks):
    """Split a native block when table rows share the block with a multi-line caption."""
    for i, block in enumerate(list(blocks)):
        if block.get("tag") != "table_caption" or len(block["lines"]) < 3:
            continue
        count = 0
        caption = ""
        for line in block["lines"][:4]:
            caption = (caption + " " + line["raw_text"]).strip()
            count += 1
            if re.search(r"[.)]\s*$", caption):
                break
        if count < len(block["lines"]):
            caption_lines = block["lines"][:count]
            table_lines = block["lines"][count:]
            # Require the remainder to contain table-like separated/numeric content.
            remainder = " ".join(x["raw_text"] for x in table_lines)
            if not re.search(r"\d", remainder):
                continue
            refresh_block(block, caption_lines, "table_caption")
            inline = {"flow_index": block.get("flow_index"), "lines": table_lines}
            refresh_block(inline, table_lines, "table_text")
            blocks.insert(i+1, inline)
    for i, block in enumerate(blocks):
        block["block_index"] = i


def merge_heading_numbers(blocks):
    """Join a section number and its textual title on one baseline, even across table flows."""
    i = 0
    while i < len(blocks):
        a = blocks[i]
        if a.get("tag") != "heading_number":
            i += 1
            continue
        ta = paragraph_text(a)
        found = None
        for j in range(i+1, min(len(blocks), i+12)):
            b = blocks[j]
            tb = paragraph_text(b)
            if not tb or not re.search(r"[A-Za-z\u4e00-\u9fff]", tb) or len(tb) > 110:
                continue
            ac, bc = center(a["loc"])[1], center(b["loc"])[1]
            gap = b["loc"]["x0"] - a["loc"]["x1"]
            if abs(ac-bc) <= 3.0 and -2 <= gap <= 40 and not tb.endswith("."):
                found = j
                break
        if found is not None:
            b = blocks[found]
            text = ta + " " + paragraph_text(b)
            heights = [x["height"] for x in a["lines"]+b["lines"]]
            synthetic = {"loc": union([a["loc"], b["loc"]]), "words": [], "raw_text": text,
                         "text": text, "height": max(heights)}
            refresh_block(a, [synthetic], "heading")
            del blocks[found]
            # A heading that was interleaved with table column flows belongs after the table.
            # Keep its object in place here; final document assembly groups the table by caption.
            i += 1
        else:
            i += 1
    for j, block in enumerate(blocks):
        block["block_index"] = j


def looks_like_prose(block):
    lines = block["lines"]
    if len(lines) < 2:
        return False
    counts = [len(x["raw_text"].split()) for x in lines]
    text = paragraph_text(block)
    return statistics.mean(counts) >= 6 and len(text) >= 100 and not caption_match(text)


def find_table_candidates(blocks):
    """Caption-bounded table candidates. Native block order is retained; no cross-page reuse."""
    candidates = []
    for i, block in enumerate(blocks):
        if block.get("tag") != "table_caption":
            continue
        caption = caption_match(paragraph_text(block))
        number = caption.group(2) if caption else ""
        selected = []
        for following in blocks[i+1:]:
            if following.get("tag") in {"table_caption", "figure_caption"}:
                break
            if following.get("tag") in {"heading", "heading_number"}:
                # Numeric cells can resemble section numbers. Keep them, but skip a real
                # numbered section title interleaved with table-column flows.
                ftext = paragraph_text(following).strip()
                real_section = re.match(r"^[1-9]\d{0,2}(?:\.\d{1,3})*\s+[A-Za-z\u4e00-\u9fff]", ftext)
                if not real_section:
                    selected.append(following)
                continue
            if following.get("tag") in {"page_number", "running_header", "running_footer", "footnote", "footnote_anchor"}:
                continue
            if looks_like_prose(following):
                break
            selected.append(following)
            if union([x["loc"] for x in selected])["y1"] - block["loc"]["y1"] > 500:
                break
        # Caption-below-table fallback: use immediately preceding non-prose blocks.
        if not selected:
            for previous in reversed(blocks[:i]):
                if previous.get("tag") in {"heading", "heading_number", "table_caption", "figure_caption"} or looks_like_prose(previous):
                    break
                selected.insert(0, previous)
        if selected:
            for item in selected:
                if item.get("tag") == "body":
                    item["tag"] = "table_text"
            candidates.append({"number": number, "caption": paragraph_text(block),
                               "caption_block_index": i,
                               "block_indices": [blocks.index(x) for x in selected],
                               "loc": union([x["loc"] for x in selected]),
                               "detection": "caption_bounded", "needs_review": True})
    return candidates


def classify_special_blocks(page, body_h):
    previous_anchor = False
    for block in page["blocks"]:
        if block.get("tag") in {"heading", "figure_caption", "table_caption", "margin_note"}:
            previous_anchor = False
            continue
        text = paragraph_text(block)
        y = center(block["loc"])[1]
        small = bool(body_h and block["lines"] and statistics.median(x["height"] for x in block["lines"]) < body_h*0.92)
        starts_note = re.match(r"^[\*†‡§∗#]|\s*\d+\s+[A-Z]", text) is not None
        if (re.fullmatch(r"\d{1,2}", text) and y < page["height"]*0.94 and y > page["height"]*0.48
                and small and abs(center(block["loc"])[0]-page["width"]/2) > page["width"]*0.18):
            block["tag"] = "footnote_anchor"
            previous_anchor = True
            continue
        if y > page["height"]*0.48 and (previous_anchor or (small and starts_note) or (small and text.startswith(("∗", "†", "‡")))):
            block["tag"] = "footnote"
            previous_anchor = False
        else:
            previous_anchor = False


def repeated_marginals(pages):
    """Tag repeated short top/bottom lines without deleting them from evidence."""
    seen = {}
    for page in pages:
        for block in page["blocks"]:
            text = paragraph_text(block)
            norm = re.sub(r"\d+", "#", re.sub(r"\s+", " ", text)).strip().lower()
            if not norm or len(norm) > 140:
                continue
            y = center(block["loc"])[1]
            region = "top" if y < page["height"]*0.12 else ("bottom" if y > page["height"]*0.86 else None)
            if region:
                seen.setdefault((region, norm), set()).add(page["page"])
    for page in pages:
        for block in page["blocks"]:
            text = paragraph_text(block)
            norm = re.sub(r"\d+", "#", re.sub(r"\s+", " ", text)).strip().lower()
            y = center(block["loc"])[1]
            region = "top" if y < page["height"]*0.12 else ("bottom" if y > page["height"]*0.86 else None)
            cx = center(block["loc"])[0]
            plain = re.sub(r"\s+", " ", text).strip().lower()
            is_pure_page = re.fullmatch(r"(?:page\s+)?\d{1,4}|[ivxlcdm]+", plain, re.I) is not None
            if block.get("tag") in {"footnote", "footnote_anchor", "page_number"}:
                continue
            if block.get("tag") in {"page_number_candidate", "heading_number", "body"} and region and is_pure_page and abs(cx-page["width"]/2) < page["width"]*0.18:
                block["tag"] = "page_number"
            elif block.get("tag") in {"page_number_candidate", "heading_number"} and region == "bottom":
                block["tag"] = "footnote_anchor"
            elif region and len(seen.get((region, norm), set())) >= 2:
                block["tag"] = "running_header" if region == "top" else "running_footer"


def estimate_columns(page):
    """Metadata only. Never used to reorder native blocks."""
    words = []
    for block in page["blocks"]:
        if block.get("tag") not in {"body", "heading", "table_text"}:
            continue
        for line in block["lines"]:
            if len(line["words"]) >= 5 and (line["loc"]["x1"]-line["loc"]["x0"]) > page["width"]*0.18:
                words.extend(line["words"])
    if len(words) < 50:
        return {"estimated_columns": 1, "gutters": []}
    min_x = min(w["loc"]["x0"] for w in words); max_x = max(w["loc"]["x1"] for w in words)
    binw = 2.0; n = max(1, int((max_x-min_x)/binw)+2)
    coverage = [0]*n
    for w in words:
        a = int((w["loc"]["x0"]-min_x)/binw); b = int((w["loc"]["x1"]-min_x)/binw)
        for j in range(max(0,a), min(n,b+1)):
            coverage[j] += 1
    peak = max(coverage)
    gutters = []
    i = 0
    while i < n:
        if coverage[i] <= peak*0.16:
            j = i
            while j < n and coverage[j] <= peak*0.16:
                j += 1
            if (j-i)*binw >= 7:
                gutters.append({"x0": min_x+i*binw, "x1": min_x+j*binw})
            i = j
        else:
            i += 1
    return {"estimated_columns": min(4, len(gutters)+1), "gutters": gutters}


def parse_pages_arg(text, maximum):
    if text == "all":
        return set(range(1, maximum+1))
    if text == "first":
        return {1}
    result = set()
    for part in text.split(","):
        if "-" in part:
            a,b = part.split("-",1); result.update(range(int(a),int(b)+1))
        elif part.strip():
            result.add(int(part))
    return {x for x in result if 1 <= x <= maximum}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--pages", default="all", help="all, first, or comma/ranges such as 1,3-5")
    ap.add_argument("--no-mutool", action="store_true")
    args = ap.parse_args()
    pdf, work = Path(args.pdf), Path(args.work)
    if not pdf.is_file():
        print(f"ERROR: PDF not found: {pdf}", file=sys.stderr); return 2
    work.mkdir(parents=True, exist_ok=True); (work/"text").mkdir(exist_ok=True)

    info_code, info_out, info_err = run(["pdfinfo", str(pdf)], 30)
    if info_code != 0:
        print(f"ERROR: pdfinfo failed: {info_err[:300]}", file=sys.stderr); return 2
    encrypted = re.search(r"^Encrypted:\s+yes", info_out, re.M|re.I) is not None
    if encrypted:
        print("ERROR: encrypted PDF requires a password; refusing to guess content", file=sys.stderr); return 3
    code, xml, err = run(["pdftotext", "-bbox-layout", "-enc", "UTF-8", str(pdf), "-"], 240)
    if code != 0:
        print(f"ERROR: pdftotext -bbox-layout failed: {err[:300]}", file=sys.stderr); return 2
    try:
        pages = parse_bbox(xml)
    except Exception as exc:
        print(f"ERROR: cannot parse bbox-layout XML: {exc}", file=sys.stderr); return 2
    selected = parse_pages_arg(args.pages, len(pages))
    diagnostics = {"pdf": str(pdf), "pages_total": len(pages), "selected_pages": sorted(selected),
                   "mutool_used": False, "warnings": []}
    all_heights = [line["height"] for p in pages for b in p["blocks"] for line in b["lines"] if len(line["words"]) >= 4]
    body_h = statistics.median(all_heights) if all_heights else 0.0

    output_pages, segments = [], []
    for page in pages:
        if page["page"] not in selected:
            continue
        n_chars = sum(len(w["text"]) for b in page["blocks"] for line in b["lines"] for w in line["words"])
        page["scanned"] = n_chars < 30
        page["body_line_height"] = body_h
        for bi, block in enumerate(page["blocks"]):
            block["block_index"] = bi
            block["tag"] = initial_tag(block, body_h)
            block["raw_text"] = raw_block(block)
            block["text"] = normalized_block(block)
            block["paragraph_text"] = paragraph_text(block)
            for line in block["lines"]:
                font = None
                key = re.sub(r"\s+", " ", line["raw_text"].strip())
                line["font_lookup_key"] = key
        split_mixed_column_blocks(page, body_h)
        split_inline_table_captions(page["blocks"])
        merge_heading_numbers(page["blocks"])
        classify_special_blocks(page, body_h)
        repeated_marginals([page])
        page["table_candidates"] = find_table_candidates(page["blocks"])
        if not args.no_mutool:
            extra = mutool_page(pdf, page["page"])
            diagnostics["mutool_used"] = diagnostics["mutool_used"] or bool(extra["fonts"] or extra["rulings"])
            diagnostics["warnings"].extend({"page": page["page"], "warning": w} for w in extra["warnings"])
            for block in page["blocks"]:
                for line in block["lines"]:
                    key = line.pop("font_lookup_key", "")
                    if key in extra["fonts"]:
                        line["font"] = extra["fonts"][key]
            page["images"] = extra["images"]
            page["rulings"] = extra["rulings"]
        else:
            page["images"], page["rulings"] = [], []
        page["column_estimate"] = estimate_columns(page)
        if page.get("column_order_regions"):
            region = page["column_order_regions"][0]
            page["column_estimate"] = {"estimated_columns":region["columns"],
                                       "gutters":[],"evidence":"native_line_column_split"}
        page["n_chars"] = n_chars
        output_pages.append(page)
        for block in page["blocks"]:
            segments.append({"page": page["page"], "block_index": block["block_index"],
                             "flow_index": block.get("flow_index"), "type": block.get("tag", "body"),
                             "text": block["paragraph_text"], "raw_text": block["raw_text"],
                             "loc": block["loc"], "reading_order": len(segments)})
    repeated_marginals(output_pages)
    # Recompute table candidates after cross-page marginal tagging.
    for page in output_pages:
        page["table_candidates"] = find_table_candidates(page["blocks"])

    text_parts = []
    for page in output_pages:
        text_parts.append(f"\n=== PAGE {page['page']} ===\n")
        for block in page["blocks"]:
            tag = block.get("tag", "body")
            if tag in {"body", "heading", "footnote"}:
                text_parts.append(block["paragraph_text"] + "\n")
            elif tag == "table_text":
                text_parts.append(block["raw_text"] + "\n")
            elif tag in {"table_caption", "figure_caption", "running_header", "running_footer", "page_number"}:
                text_parts.append(f"[{tag}] {block['paragraph_text']}\n")
            else:
                text_parts.append(block["raw_text"] + "\n")
    text_path = work/"text"/f"{pdf.stem}.txt"
    text_path.write_text("".join(text_parts), encoding="utf-8")
    result = {"pdf": str(pdf), "page_count": len(pages), "pages": output_pages,
              "coordinate_system": "PDF points; top-left origin; 1-based physical pages",
              "text_file": str(text_path)}
    (work/"pages.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (work/"segments.json").write_text(json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8")
    (work/"diagnostics.json").write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "pages_total": len(pages), "selected_pages": sorted(selected),
                      "scanned_pages": [p["page"] for p in output_pages if p["scanned"]],
                      "table_candidates": [{"page": p["page"], "number": t["number"]} for p in output_pages for t in p["table_candidates"]],
                      "estimated_columns": {str(p["page"]): p["column_estimate"]["estimated_columns"] for p in output_pages},
                      "segments": len(segments), "mutool_used": diagnostics["mutool_used"],
                      "warnings": diagnostics["warnings"], "text_file": str(text_path)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
