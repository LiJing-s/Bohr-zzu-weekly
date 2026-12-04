#!/usr/bin/env python3
"""Bind every evidence quote to real page text; never invent a match.

Exact matching is preferred. Normalized matching only repairs Unicode compatibility,
line-break hyphenation and whitespace. It never repairs paraphrase or translation.
The script annotates match evidence and exits nonzero when manual repair is needed.
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path


def normalize(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"\s+", " ", text).strip().casefold()


def occurrences(haystack, needle):
    start = 0
    out = []
    while needle:
        pos = haystack.find(needle, start)
        if pos < 0:
            break
        out.append((pos, pos + len(needle)))
        start = pos + len(needle)
    return out


def match_page(quote, page_text):
    exact = occurrences(page_text, quote)
    if exact:
        return "exact", exact
    normalized = occurrences(normalize(page_text), normalize(quote))
    if normalized:
        return "normalized", normalized
    return None, []


def load_pages(path):
    pages = []
    with path.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if line.strip():
                try:
                    pages.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError("pages.jsonl line %d: %s" % (line_no, exc))
    if not pages:
        raise ValueError("pages file contains no page records")
    return pages


def add_flag(assertion, flag):
    quality = assertion.setdefault("quality", {})
    flags = quality.setdefault("flags", [])
    if flag not in flags:
        flags.append(flag)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True, type=Path, help="canonical draft JSON")
    ap.add_argument("--pages", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--audit", type=Path)
    args = ap.parse_args()
    try:
        data = json.loads(args.result.read_text(encoding="utf-8"))
        pages = load_pages(args.pages)
    except Exception as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2

    counts = {"exact": 0, "normalized": 0, "not_found": 0, "page_mismatch": 0, "ambiguous": 0}
    unresolved = 0
    for assertion in data.get("assertions", []):
        for evidence in assertion.get("evidence", []):
            quote = evidence.get("quote") or ""
            locator = evidence.setdefault("locator", {})
            wanted_page = locator.get("page")
            candidates = []
            for record in pages:
                method, spans = match_page(quote, record.get("text") or "")
                if method:
                    candidates.append((record, method, spans))
            selected = None
            status = "not_found"
            if wanted_page is not None:
                same_page = [c for c in candidates if c[0].get("page") == wanted_page]
                if same_page:
                    selected = same_page[0]
                    status = selected[1]
                elif candidates:
                    status = "page_mismatch"
            elif len(candidates) == 1:
                selected = candidates[0]
                status = selected[1]
                if selected[0].get("page") is not None:
                    locator["page"] = selected[0]["page"]
            elif len(candidates) > 1:
                status = "ambiguous"

            match = {"status": status, "matched_pages": [c[0].get("page") for c in candidates]}
            if selected:
                record, method, spans = selected
                match["matched_pages"] = [record.get("page")]
                if len(spans) == 1:
                    match["char_start"], match["char_end"] = spans[0]
                    match["offset_basis"] = "raw_page_text" if method == "exact" else "normalized_page_text"
                else:
                    match["status"] = "ambiguous"
                    match["occurrences_on_page"] = len(spans)
            evidence["match"] = match
            final_status = match["status"]
            counts[final_status if final_status in counts else "ambiguous"] += 1
            if final_status not in ("exact", "normalized") or "char_start" not in match:
                unresolved += 1
                flag = {
                    "not_found": "evidence_not_found",
                    "page_mismatch": "locator_mismatch",
                }.get(final_status, "ambiguous_evidence")
                add_flag(assertion, flag)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    audit = {"evidence": sum(counts.values()), "counts": counts, "unresolved": unresolved, "output": str(args.output)}
    text = json.dumps(audit, ensure_ascii=False, indent=2) + "\n"
    if args.audit:
        args.audit.write_text(text, encoding="utf-8")
    print(text, end="")
    return 1 if unresolved else 0


if __name__ == "__main__":
    sys.exit(main())
