#!/usr/bin/env python3
"""Build a page-level index of a paper PDF and check evidence references against it.

Usage:
  pdf_extract.py PAPER.pdf --out DIR            -> DIR/paper_index.json, DIR/text.txt
  pdf_extract.py PAPER.pdf --index DIR/paper_index.json --check-evidence evidence_map.json [--out check.json]

paper_index.json:
  {"file":..., "pages": N, "status": "ok" | "no_text_layer" | "encrypted" | "partial",
   "text_by_page": ["...", ...],
   "captions": [{"type": "figure"|"table"|"equation", "id": "Figure 3", "page": 5, "text": "..."}],
   "headings": [{"id": "3.2", "text": "...", "page": 4}]}

Only poppler's pdftotext or pypdf are needed. pymupdf is used if present (better layout), never required.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

CAPTION_RE = re.compile(
    r"^\s*(?P<kind>Fig(?:ure)?s?\.?|Table|Eq(?:uation)?s?\.?|图|表|式)\s*"
    r"(?P<num>\d{1,3}[A-Za-z]?(?:\.\d{1,3})?)\s*[:.．:：\-—–]?\s*(?P<text>.*)$",
    re.I,
)
KIND_MAP = {"fig": "figure", "figure": "figure", "figs": "figure", "图": "figure",
            "table": "table", "表": "table", "eq": "equation", "equation": "equation", "式": "equation"}
HEADING_RE = re.compile(r"^\s*(?P<num>\d{1,2}(?:\.\d{1,2}){0,2})\.?\s+(?P<text>[A-Z\u4e00-\u9fff][^\n]{2,80})\s*$")


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:  # pragma: no cover
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


def page_texts(path):
    """Return (list_of_page_texts, status)."""
    if shutil.which("pdftotext"):
        tmp = path + ".__pt.txt"
        r = _run(["pdftotext", "-enc", "UTF-8", path, tmp])
        if r.returncode == 0 and os.path.exists(tmp):
            with open(tmp, encoding="utf-8", errors="replace") as f:
                raw = f.read()
            os.remove(tmp)
            pages = raw.split("\f")
            if pages and not pages[-1].strip():
                pages.pop()
            status = "ok" if any(p.strip() for p in pages) else "no_text_layer"
            return pages, status
        if "Incorrect password" in r.stderr or "password" in r.stderr.lower():
            return [], "encrypted"
    try:
        from pypdf import PdfReader
    except ImportError:
        return [], "no_tool"
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return [], "encrypted"
        pages = [(p.extract_text() or "") for p in reader.pages]
        status = "ok" if any(p.strip() for p in pages) else "no_text_layer"
        return pages, status
    except Exception as e:
        return [], "error: %s" % e


def build_index(path):
    pages, status = page_texts(path)
    if not pages:
        return {"file": os.path.basename(path), "pages": 0, "status": status,
                "text_by_page": [], "captions": [], "headings": []}
    captions, headings = [], []
    for i, text in enumerate(pages, start=1):
        for line in text.splitlines():
            s = line.strip()
            if len(s) > 400 or len(s) < 3:
                continue
            m = CAPTION_RE.match(s)
            if m:
                kind = KIND_MAP.get(m.group("kind").lower()[:4].rstrip("."), None) or \
                       KIND_MAP.get(m.group("kind"), None)
                # normalise the id to the paper's own label style
                label = m.group("kind") + " " + m.group("num")
                captions.append({"type": kind, "id": label, "page": i, "text": s[:300]})
                continue
            h = HEADING_RE.match(s)
            if h and not s.endswith((".", ",", ";", ":")) and len(h.group("num")) <= 6:
                headings.append({"id": h.group("num"), "text": s, "page": i})
    # de-duplicate captions by (id, page)
    seen, uniq = set(), []
    for c in captions:
        k = (c["id"].lower(), c["page"])
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return {"file": os.path.basename(path), "pages": len(pages), "status": status,
            "text_by_page": pages, "captions": uniq, "headings": headings}


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def norm_id(s):
    s = norm(s)
    s = re.sub(r"^(figure|fig\.?|figs\.?|table|eq\.?|equation|图|表|式)\s*", "", s)
    return s


def check_evidence(index, ev):
    """Resolve every source_ref in the evidence map. Returns list of findings."""
    findings = []
    caps = index.get("captions", [])
    by_id = {}
    for c in caps:
        by_id.setdefault(norm_id(c["id"]), []).append(c)
    heads = index.get("headings", [])
    pages_text = [norm(t) for t in index.get("text_by_page", [])]
    for sl in ev.get("slides", []):
        sid = sl.get("slide_id", "?")
        refs = sl.get("source_refs", [])
        if not refs:
            findings.append({"slide_id": sid, "level": "error", "code": "no_source_ref"})
        for r in refs:
            rid, rtype, rpage = r.get("id", ""), r.get("type"), r.get("page")
            ok = False
            if rtype in ("figure", "table", "equation"):
                matches = by_id.get(norm_id(rid), [])
                if matches:
                    ok = True
                    mp = {m["page"] for m in matches}
                    if rpage and rpage not in mp and not any(abs(rpage - p) <= 1 for p in mp):
                        findings.append({"slide_id": sid, "level": "warn", "code": "page_mismatch",
                                         "ref": rid, "given_page": rpage, "index_pages": sorted(mp)})
                else:
                    findings.append({"slide_id": sid, "level": "error", "code": "unknown_label",
                                     "ref": rid, "hint": "Label not found among captions; check the paper's numbering"})
            elif rtype == "section":
                ok = any(norm_id(rid) == norm_id(h["id"]) or norm(h["text"]).startswith(norm(rid)) for h in heads)
                if not ok:
                    findings.append({"slide_id": sid, "level": "error", "code": "unknown_section", "ref": rid})
            elif rtype == "quote":
                q = norm(r.get("quote"))
                ok = bool(q) and any(q in t for t in pages_text)
                if not ok:
                    findings.append({"slide_id": sid, "level": "error", "code": "quote_not_found", "ref": rid[:80]})
            else:  # page or other
                ok = isinstance(rpage, int) and 1 <= rpage <= len(pages_text)
                if not ok:
                    findings.append({"slide_id": sid, "level": "error", "code": "page_out_of_range", "ref": rid})
        for f in sl.get("figures", []):
            if f.get("ref_id") and norm_id(f["ref_id"]) not in by_id and f.get("mode") != "none":
                findings.append({"slide_id": sid, "level": "error", "code": "figure_ref_not_in_index", "ref": f["ref_id"]})
            if f.get("mode") == "image" and f.get("file") and not os.path.exists(f["file"]):
                findings.append({"slide_id": sid, "level": "error", "code": "figure_file_missing", "ref": f.get("file")})
        for k in sl.get("key_facts", []):
            if not k.get("verbatim", False) and not k.get("note"):
                findings.append({"slide_id": sid, "level": "warn", "code": "non_verbatim_without_note", "ref": str(k.get("value"))[:60]})
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paper", nargs="?")
    ap.add_argument("--out", help="Directory for paper_index.json and text.txt")
    ap.add_argument("--index", help="Existing paper_index.json (for --check-evidence)")
    ap.add_argument("--check-evidence", help="evidence_map.json to resolve against the index")
    a = ap.parse_args()

    index = None
    if a.index:
        with open(a.index, encoding="utf-8") as f:
            index = json.load(f)
    elif a.paper:
        index = build_index(a.paper)
    else:
        ap.error("give PAPER.pdf or --index")

    if a.out:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "paper_index.json"), "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
        with open(os.path.join(a.out, "text.txt"), "w", encoding="utf-8") as f:
            for i, t in enumerate(index["text_by_page"], 1):
                f.write("\n===== PAGE %d =====\n%s\n" % (i, t))
        print(json.dumps({"status": index["status"], "pages": index["pages"],
                          "captions": len(index["captions"]), "headings": len(index["headings"]),
                          "out": a.out}, ensure_ascii=False))
        if index["status"] != "ok":
            sys.exit(2)

    if a.check_evidence:
        with open(a.check_evidence, encoding="utf-8") as f:
            ev = json.load(f)
        findings = check_evidence(index, ev)
        errors = [f for f in findings if f["level"] == "error"]
        report = {"slides": len(ev.get("slides", [])), "errors": len(errors),
                  "warnings": len(findings) - len(errors), "findings": findings}
        out = a.out
        if out and os.path.isdir(out):
            with open(os.path.join(out, "evidence_check.json"), "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
