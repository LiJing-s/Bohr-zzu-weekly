#!/usr/bin/env python3
"""Rebuild caption-bounded tables into cells, Markdown and HTML.

Input: --work/pages.json from extract_pdf.py. Ruling lines and native text blocks are
page-local. Text-only tables use x-coverage gutters and native-line y clustering.
Ambiguous blanks are not silently promoted to merged cells.
"""
import argparse
import html
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_pdf import center, normalize_scripts, union  # noqa: E402


def numeric_like(text):
    t = text.strip()
    return bool(re.search(r"\d", t) or re.search(r"\bO\s*\(", t) or re.fullmatch(r"[−+\-]?\s*(?:N/?A|NA|n/a|—|–)", t))


def detect_gutters(words, region):
    if not words:
        return []
    min_x = min(w["loc"]["x0"] for w in words); max_x = max(w["loc"]["x1"] for w in words)
    if max_x-min_x < 30:
        return []
    binw = 1.5; n = int((max_x-min_x)/binw)+2
    cov = [0]*n
    for w in words:
        a = int((w["loc"]["x0"]-min_x)/binw); b = int((w["loc"]["x1"]-min_x)/binw)
        for j in range(max(0,a),min(n,b+1)):
            cov[j] += 1
    peak = max(cov) or 1
    gutters = []
    i = 0
    while i < n:
        if cov[i] <= peak*0.12:
            j = i
            while j < n and cov[j] <= peak*0.12:
                j += 1
            if (j-i)*binw >= 6:
                x0, x1 = min_x+i*binw, min_x+j*binw
                if x0 > region["x0"]+5 and x1 < region["x1"]-5:
                    gutters.append({"x0": x0, "x1": x1})
            i = j
        else:
            i += 1
    # Eliminate narrow word-internal gaps that do not separate recurring text columns.
    return gutters[:12]


def block_columns(blocks):
    """Fallback alignment clusters from native blocks (left/right/center alignment)."""
    clusters = []
    for b in sorted(blocks, key=lambda x: x["loc"]["x0"]):
        bx = b["loc"]; bc = center(bx)[0]
        best = None
        for c in clusters:
            if min(abs(bx["x0"]-c["x0"]), abs(bx["x1"]-c["x1"]), abs(bc-c["center"])) <= 12:
                best = c; break
        if best is None:
            clusters.append({"x0": bx["x0"], "x1": bx["x1"], "center": bc, "blocks": [b]})
        else:
            best["blocks"].append(b)
            best["x0"] = min(best["x0"],bx["x0"]); best["x1"] = max(best["x1"],bx["x1"])
            best["center"] = statistics.median(center(x["loc"])[0] for x in best["blocks"])
    clusters.sort(key=lambda x:x["x0"])
    if len(clusters) < 2:
        return []
    bounds = []
    for i,c in enumerate(clusters):
        left = c["x0"]-3 if i == 0 else (clusters[i-1]["x1"]+c["x0"])/2
        right = c["x1"]+3 if i == len(clusters)-1 else (c["x1"]+clusters[i+1]["x0"])/2
        bounds.append({"x0":left,"x1":right})
    return bounds


def row_gutter_columns(blocks, region):
    """Infer columns from the richest header row, constrained by repeated data-row gaps."""
    groups = row_groups(blocks)
    if not groups:
        return []
    # Locate the first predominantly numeric row; preceding rows form a possibly
    # multi-line header. This prevents a complete data row becoming the column template.
    first_data = len(groups)
    for i,group in enumerate(groups):
        if i == 0:
            continue
        nonempty = [line for line in group["lines"] if line["raw_text"].strip()]
        numeric = sum(numeric_like(line["raw_text"]) for line in nonempty)
        if nonempty and numeric >= max(1,(len(nonempty)+1)//2):
            first_data = i
            break
    header_groups = groups[:first_data]
    if not header_groups:
        header_groups = groups[:1]
    # Collect distinct column anchors across main-header and subheader rows. A large
    # spanning header near an existing subcolumn is not a new column.
    header_lines = []
    ordered_headers = sorted(header_groups,key=lambda g:-len(g["lines"]))
    for group_index,group in enumerate(ordered_headers):
        for line in sorted(group["lines"],key=lambda x:x["loc"]["x0"]):
            cx = center(line["loc"])[0]
            # Distinct native lines in the richest header row are distinct cells even
            # when their centers are close. Other header rows only add blank-column anchors.
            if group_index == 0 or all(abs(cx-center(existing["loc"])[0]) > 30 for existing in header_lines):
                header_lines.append(line)
    # A blank corner header has no text. Recover its anchor only when the first data
    # row supplies more distinct cells than the textual header.
    if first_data < len(groups) and len(groups[first_data]["lines"]) > len(header_lines):
        for line in groups[first_data]["lines"]:
            cx = center(line["loc"])[0]
            centers = [center(existing["loc"])[0] for existing in header_lines]
            outside_text_header = centers and (cx < min(centers) or cx > max(centers))
            if outside_text_header or all(abs(cx-c) > 30 for c in centers):
                header_lines.append(line)
    header_lines.sort(key=lambda x:x["loc"]["x0"])
    if len(header_lines) < 2:
        return []
    gaps = []
    for group in groups:
        lines = sorted(group["lines"],key=lambda x:x["loc"]["x0"])
        for a,b in zip(lines,lines[1:]):
            width = b["loc"]["x0"]-a["loc"]["x1"]
            if width >= 8:
                gaps.append({"left":a["loc"]["x1"],"right":b["loc"]["x0"],"width":width})
    clusters = []
    for gap in sorted(gaps,key=lambda x:x["right"]):
        if clusters and abs(gap["right"]-statistics.median(x["right"] for x in clusters[-1])) <= 12:
            clusters[-1].append(gap)
        else:
            clusters.append([gap])
    min_support = 2 if len(groups) >= 4 else 1
    candidates = [{"split":statistics.median(x["right"] for x in c),"support":len(c)}
                  for c in clusters if len(c) >= min_support]
    splits, used = [], set()
    for a,b in zip(header_lines,header_lines[1:]):
        target = (center(a["loc"])[0]+center(b["loc"])[0])/2
        best, best_score = None, float("inf")
        for ci,candidate in enumerate(candidates):
            split = candidate["split"]
            if ci in used or split <= region["x0"]+5 or split >= region["x1"]-5:
                continue
            # Recurrent data-row gaps outweigh a one-off superscript/header-word gap.
            score = abs(split-target)-min(candidate["support"],12)*0.8
            if score < best_score:
                best, best_score = (ci,split), score
        if best is None:
            splits.append(target)
        else:
            used.add(best[0]); splits.append(best[1])
    splits = sorted(splits)
    if any(b-a < 8 for a,b in zip(splits,splits[1:])):
        return []
    edges = [region["x0"]-3]+splits+[region["x1"]+3]
    return [{"x0":a,"x1":b} for a,b in zip(edges,edges[1:])]


def column_bounds(page, blocks, region):
    vertical = []
    for r in page.get("rulings", []):
        if r["orientation"] != "v":
            continue
        overlap = min(r["y1"],region["y1"])-max(r["y0"],region["y0"])
        if region["x0"]-4 <= r["x0"] <= region["x1"]+4 and overlap >= (region["y1"]-region["y0"])*0.25:
            vertical.append(r["x0"])
    vertical = sorted(set(round(x,1) for x in vertical))
    # Two vertical strokes can be the sides of one merged/blank cell, not a table grid.
    if len(vertical) >= 3:
        return [{"x0":a,"x1":b} for a,b in zip(vertical,vertical[1:])], "rulings"
    row_columns = row_gutter_columns(blocks,region)
    if len(row_columns) >= 2:
        return row_columns, "native_row_gaps"
    words = [w for b in blocks for line in b["lines"] for w in line["words"]]
    gutters = detect_gutters(words, region)
    if gutters:
        edges = [region["x0"]-3]
        for g in gutters:
            edges.extend([g["x0"],g["x1"]])
        edges.append(region["x1"]+3)
        return [{"x0":edges[i],"x1":edges[i+1]} for i in range(0,len(edges)-1,2)], "text_gutters"
    return block_columns(blocks), "block_alignment"


def row_groups(blocks):
    lines = [line for b in blocks for line in b["lines"] if line["words"]]
    if not lines:
        return []
    heights = [x["height"] for x in lines]
    tolerance = max(2.5, statistics.median(heights)*0.62)
    groups = []
    for line in sorted(lines,key=lambda x:center(x["loc"])[1]):
        cy = center(line["loc"])[1]
        if groups and abs(cy-groups[-1]["cy"]) <= tolerance:
            groups[-1]["lines"].append(line)
            groups[-1]["cy"] = statistics.mean(center(x["loc"])[1] for x in groups[-1]["lines"])
        else:
            groups.append({"cy":cy,"lines":[line]})
    return groups


def build_grid(groups, columns, region):
    n_cols = len(columns)
    rows = []
    for group in groups:
        cells = [[] for _ in range(n_cols)]
        spans = []
        for line in group["lines"]:
            words = sorted(line["words"],key=lambda w:w["loc"]["x0"])
            segments = []
            for word in words:
                if segments and word["loc"]["x0"]-segments[-1][-1]["loc"]["x1"] >= 8:
                    segments.append([word])
                elif segments:
                    segments[-1].append(word)
                else:
                    segments.append([word])
            for segment in segments:
                loc = union([w["loc"] for w in segment])
                raw = " ".join(w["text"] for w in segment)
                text = normalize_scripts(segment,force_math=any(ch in raw for ch in "αβγδεζηθικλμνξπρστυφχψω∑∏∫√∂∇∞±×÷·≤≥≠≈"))
                cx = center(loc)[0]
                j = min(range(n_cols),key=lambda k:0 if columns[k]["x0"] <= cx <= columns[k]["x1"] else abs(cx-(columns[k]["x0"]+columns[k]["x1"])/2))
                crossed = [k for k in range(n_cols-1) if loc["x0"] < columns[k]["x1"]-3 and loc["x1"] > columns[k+1]["x0"]+3]
                # Long prose across several columns is a merged-cell candidate. Short
                # non-numeric header labels may span two subcolumns. Formulae are never
                # split merely because a superscript lies on the other side of a boundary.
                if len(segment) >= 5 and len(crossed) >= 2:
                    start = min(range(n_cols),key=lambda k:abs(loc["x0"]-columns[k]["x0"]))
                    end = max(crossed)+1
                    j = start
                    if end > start:
                        spans.append({"column":start,"colspan":end-start+1})
                elif crossed and not numeric_like(raw) and not re.search(r"[∑∏∫√∂^]|\bO\s*\(",raw):
                    spans.append({"column":min(crossed),"colspan":2})
                cells[j].append({"text":text,"raw_text":raw,"loc":loc,"words":segment})
        row_cells = []
        for j,segments in enumerate(cells):
            segments.sort(key=lambda s:s["loc"]["x0"])
            raw = " ".join(s["raw_text"] for s in segments)
            cell_words = sorted([w for s in segments for w in s["words"]],key=lambda w:w["loc"]["x0"])
            text = normalize_scripts(cell_words,force_math=any(ch in raw for ch in "αβγδεζηθικλμνξπρστυφχψω∑∏∫√∂∇∞±×÷·≤≥≠≈")) if cell_words else ""
            row_cells.append({"text":text,"raw_text":raw,"loc":union([s["loc"] for s in segments]) if segments else None})
        unique_spans = [{"column":c,"colspan":n} for c,n in sorted({(x["column"],x["colspan"]) for x in spans})]
        rows.append({"cells":row_cells,"loc":union([line["loc"] for line in group["lines"]]),
                     "spans":unique_spans})
    return rows


def table_markdown(header_rows, data_rows, n_cols):
    names = []
    for j in range(n_cols):
        parts = []
        for row in header_rows:
            value = row["cells"][j]["text"].strip()
            if not value:
                for span in row.get("spans",[]):
                    start = span["column"]
                    if start < j < start+span["colspan"]:
                        value = row["cells"][start]["text"].strip()
                        break
            if value and value not in parts:
                parts.append(value)
        names.append(" / ".join(parts) or f"Column {j+1}")
    def clean(s):
        return s.replace("|","\\|").replace("\n"," ").strip()
    lines = ["| "+" | ".join(clean(x) for x in names)+" |", "| "+" | ".join(["---"]*n_cols)+" |"]
    for row in data_rows:
        lines.append("| "+" | ".join(clean(c["text"]) for c in row["cells"])+" |")
    return "\n".join(lines)


def table_html(header_rows, data_rows):
    out = ["<table>"]
    for rows,tag in ((header_rows,"th"),(data_rows,"td")):
        for row in rows:
            out.append("  <tr>")
            span_map = {s["column"]:s["colspan"] for s in row.get("spans",[])}
            for j,cell in enumerate(row["cells"]):
                attr = f' colspan="{span_map[j]}"' if j in span_map else ""
                out.append(f"    <{tag}{attr}>{html.escape(cell['text'])}</{tag}>")
            out.append("  </tr>")
    out.append("</table>")
    return "\n".join(out)


def reconstruct(page, candidate):
    by_index = {b["block_index"]:b for b in page["blocks"]}
    blocks = [by_index[i] for i in candidate["block_indices"] if i in by_index]
    if not blocks:
        return None
    region = union([b["loc"] for b in blocks])
    columns, method = column_bounds(page,blocks,region)
    if len(columns) < 2:
        return {"page":page["page"],"number":candidate["number"],"caption":candidate["caption"],
                "loc":region,"n_rows":len(blocks),"n_cols":1,"columns":columns,
                "rows":[],"header_rows":0,"cells":[],"markdown":"","html":"",
                "raw_text":"\n".join(b["raw_text"] for b in blocks),"method":"caption_only",
                "confidence":0.25,"needs_review":True,"warnings":["could not infer at least two columns"]}
    groups = row_groups(blocks)
    rows = build_grid(groups,columns,region)
    header_end = 1
    for i,row in enumerate(rows):
        nonempty = [c for c in row["cells"] if c["text"].strip()]
        numeric = sum(numeric_like(c["text"]) for c in nonempty)
        if nonempty and numeric >= max(1,(len(nonempty)+1)//2) and i > 0:
            header_end = i
            break
    header_rows, data_rows = rows[:header_end],rows[header_end:]
    if not header_rows and rows:
        header_rows, data_rows = rows[:1],rows[1:]
    for row in header_rows:
        if sum(bool(c["text"].strip()) for c in row["cells"]) >= len(columns):
            row["spans"] = []
    cells = []
    for i,row in enumerate(rows):
        for j,cell in enumerate(row["cells"]):
            cells.append({"row":i,"col":j,"text":cell["text"],"raw_text":cell["raw_text"],
                          "loc":cell["loc"],"kind":"header" if i < header_end else "data",
                          "merge_hint":"unresolved_blank" if not cell["text"] and i >= header_end else ""})
    blank = sum(1 for row in data_rows for c in row["cells"] if not c["text"].strip())
    total = max(1,sum(len(r["cells"]) for r in data_rows))
    confidence = {"rulings":0.9,"native_row_gaps":0.78,"text_gutters":0.65,"block_alignment":0.5}.get(method,0.4)
    warnings = []
    if method != "rulings": warnings.append("text-only table: column boundaries require visual verification")
    if blank/total > 0.2: warnings.append(f"{blank}/{total} data cells are blank; merged/empty cells need review")
    return {"page":page["page"],"number":candidate["number"],"caption":candidate["caption"],
            "loc":region,"n_rows":len(rows),"n_cols":len(columns),"columns":columns,
            "rows":rows,"header_rows":header_end,"cells":cells,
            "markdown":table_markdown(header_rows,data_rows,len(columns)),
            "html":table_html(header_rows,data_rows),
            "raw_text":"\n".join(b["raw_text"] for b in blocks),"method":method,
            "confidence":confidence,"needs_review":bool(warnings),"warnings":warnings,
            "evidence":{"page":page["page"],"block_indices":candidate["block_indices"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work",default="/app/work")
    args = ap.parse_args()
    path = Path(args.work)/"pages.json"
    if not path.is_file():
        print("ERROR: pages.json not found; run extract_pdf.py first",file=sys.stderr); return 2
    data = json.loads(path.read_text(encoding="utf-8"))
    tables = []
    out_dir = Path(args.work)/"tables"; out_dir.mkdir(exist_ok=True)
    for page in data.get("pages",[]):
        for candidate in page.get("table_candidates",[]):
            table = reconstruct(page,candidate)
            if table:
                tables.append(table)
                stem = f"page-{page['page']}-table-{table['number'] or len(tables)}"
                (out_dir/f"{stem}.md").write_text(table["markdown"],encoding="utf-8")
                (out_dir/f"{stem}.html").write_text(table["html"],encoding="utf-8")
    (Path(args.work)/"tables.json").write_text(json.dumps(tables,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"status":"ok","n_tables":len(tables),
                      "tables":[{"page":t["page"],"number":t["number"],"rows":t["n_rows"],"cols":t["n_cols"],
                                 "method":t["method"],"confidence":t["confidence"],"needs_review":t["needs_review"]} for t in tables],
                      "output":str(Path(args.work)/"tables.json")},ensure_ascii=False,indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
