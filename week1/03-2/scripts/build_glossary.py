#!/usr/bin/env python3
"""Extract candidate terminology from segments.json.

Deterministic first pass: acronyms, title-case multiword phrases, and frequent
content words. Writes /app/work/glossary_draft.json for the agent to curate and
lock (fill target translations, set status=locked/review).
"""
import argparse
import json
import os
import re
from collections import Counter, defaultdict

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "been", "can", "may", "also", "used", "using", "which",
    "their", "these", "those", "than", "then", "into", "over", "under",
    "between", "through", "during", "after", "before", "each", "such", "other",
    "more", "most", "not", "but", "due", "one", "two", "three", "via", "per",
}


def is_acronym(w):
    return bool(re.fullmatch(r"[A-Z][A-Z0-9-]{1,9}", w)) and w.lower() not in STOPWORDS


def is_title_phrase(words):
    return (2 <= len(words) <= 5
            and all(re.fullmatch(r"[A-Z][a-zA-Z-]*", w) for w in words)
            and any(w.lower() not in STOPWORDS for w in words))


def tokenize(text):
    return re.findall(r"[A-Za-z][A-Za-z-]*", text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("segments_json")
    ap.add_argument("--work", required=True)
    args = ap.parse_args()

    with open(args.segments_json, encoding="utf-8") as fh:
        data = json.load(fh)
    segments = data.get("segments", [])

    acronym_counter = defaultdict(Counter)
    phrase_counter = defaultdict(Counter)
    lowercase_phrase_counter = defaultdict(Counter)
    word_counter = defaultdict(Counter)
    first_page = {}

    for seg in segments:
        page = seg.get("page", 0)
        text = seg.get("text", "")
        toks = tokenize(text)
        for w in toks:
            if is_acronym(w):
                acronym_counter[w][page] += 1
            wl = w.lower()
            if wl not in STOPWORDS and len(w) > 2:
                word_counter[wl][page] += 1
                first_page.setdefault(wl, page)
        # title-case phrases
        sent_parts = re.split(r"(?<=[.;:])\s+|\n", text)
        for part in sent_parts:
            ws = [w for w in re.findall(r"[A-Za-z][A-Za-z-]*", part)]
            i = 0
            while i < len(ws):
                for n in (5, 4, 3, 2):
                    cand = ws[i:i + n]
                    if is_title_phrase(cand):
                        key = " ".join(cand)
                        phrase_counter[key][page] += 1
                        i += n
                        break
                else:
                    i += 1
        # Recurrent lowercase technical bigrams/trigrams; agent must curate false positives.
        lower_tokens = [w.lower() for w in toks]
        for n in (2, 3):
            for i in range(len(lower_tokens) - n + 1):
                cand = lower_tokens[i:i + n]
                if all(w not in STOPWORDS and len(w) > 2 for w in cand):
                    lowercase_phrase_counter[" ".join(cand)][page] += 1

    entries = []
    for term, pages in acronym_counter.items():
        if sum(pages.values()) >= 1:
            entries.append({
                "source": term,
                "kind": "acronym",
                "count": sum(pages.values()),
                "pages": sorted(pages),
                "target": None,
                "status": "proposed",
                "rationale": "",
            })
    for term, pages in phrase_counter.items():
        if sum(pages.values()) >= 2:
            entries.append({
                "source": term,
                "kind": "phrase",
                "count": sum(pages.values()),
                "pages": sorted(pages),
                "target": None,
                "status": "proposed",
                "rationale": "",
            })
    for term, pages in lowercase_phrase_counter.items():
        if sum(pages.values()) >= 2:
            entries.append({
                "source": term,
                "kind": "phrase",
                "count": sum(pages.values()),
                "pages": sorted(pages),
                "target": None,
                "status": "proposed",
                "rationale": "",
            })
    # frequent content words (top by document frequency, capped)
    common = [w for w, pc in word_counter.items() if sum(pc.values()) >= 3]
    common.sort(key=lambda w: -sum(word_counter[w].values()))
    for w in common[:60]:
        entries.append({
            "source": w,
            "kind": "word",
            "count": sum(word_counter[w].values()),
            "pages": sorted(word_counter[w]),
            "target": None,
            "status": "proposed",
            "rationale": "",
        })

    # deduplicate by source, prefer richer kind (acronym > phrase > word)
    by_source = {}
    order = {"acronym": 0, "phrase": 1, "word": 2}
    for e in entries:
        key = e["source"]
        cur = by_source.get(key)
        if cur is None or order[e["kind"]] < order[cur["kind"]]:
            by_source[key] = e
    entries = sorted(by_source.values(), key=lambda e: (-e["count"], e["source"].lower()))

    os.makedirs(args.work, exist_ok=True)
    out = os.path.join(args.work, "glossary_draft.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"terms": entries, "note": "draft candidates; agent must fill target and lock status"}, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"candidates": len(entries), "file": out}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
