#!/usr/bin/env python3
"""ga_extract.py - mine candidate evidence sentences from materials to seed claims.jsonl.

  python3 ga_extract.py --materials-dir DIR --out WORK_DIR [--max-per-kind 12] [--json]

Writes WORK_DIR/claims.draft.jsonl (one candidate per line, review="candidate") and
WORK_DIR/materials_index.json (files, pages, sentence counts). The agent must review the
candidates: keep what the figure needs, delete the rest, fix kinds, set review="confirmed".
Nothing here decides what goes on the figure; it only makes the source sentences easy to find.
"""
import argparse, json, os, re, shutil, subprocess, sys

QUESTION = re.compile(r"\b(we asked|we tested|whether|remains? (unclear|unknown)|here we|aim(ed)? to|目的|是否|尚不清楚|未知)\b", re.I)
CONCLUSION = re.compile(r"\b(we conclude|our (data|results) (show|suggest|indicate|support)|taken together|in summary|limitation|has not been|not been determined|however,|improv\w*|enhanc\w*|结论|表明|提示|局限|尚未|改善|提高)\b", re.I)
RELATION = re.compile(r"\b(activat|inhibit|induc|reduc|increas|decreas|promot|suppress|enhanc|block|bind|regulat|drive|lead(s)? to|caus|抑制|激活|诱导|降低|提高|减少|增加|促进|阻断|结合|调控|导致)\w*", re.I)
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?\s?(?:%|μM|mM|mg|g|ml|L|h|min|s|°C|kDa|nm|μm|mm|cm|fold|x)\b|(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])")
SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+(?=[A-Z0-9(\"“])|(?<=[。！？])")


def read_pages(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        if not shutil.which("pdftotext"):
            return None
        txt = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=180).stdout
        return [pg for pg in txt.split("\f")]
    if ext in (".txt", ".md", ".json", ".csv", ".tsv", ".yaml", ".yml", ".html"):
        return [open(path, encoding="utf-8", errors="ignore").read()]
    return None


def sentences(text):
    """Drop markdown headings / table rules, join hard-wrapped lines, then split on sentence ends."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith(("#", "|", "---", "```", ">"))]
    text = re.sub(r"[ \t]+", " ", " ".join(lines))
    out = []
    for s in SENT_SPLIT.split(text):
        s = s.strip()
        if len(s) > 12:
            out.append(s)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--materials-dir", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--max-per-kind", type=int, default=12); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    index, cands = {"files": []}, {"question": [], "conclusion": [], "relation": [], "quantity": []}
    for root, _, files in os.walk(a.materials_dir):
        for fn in sorted(files):
            path = os.path.join(root, fn)
            pages = read_pages(path)
            if pages is None:
                index["files"].append({"file": os.path.relpath(path, a.materials_dir), "status": "unreadable"}); continue
            rel = os.path.relpath(path, a.materials_dir).replace(os.sep, "/")
            n = 0
            for pi, page in enumerate(pages, 1):
                for si, s in enumerate(sentences(page), 1):
                    n += 1
                    loc = f"p.{pi} sent.{si}" if len(pages) > 1 else f"sent.{si}"
                    kinds = []
                    if NUMBER.search(s):
                        kinds.append("quantity")
                    if RELATION.search(s):
                        kinds.append("relation")
                    if QUESTION.search(s):
                        kinds.append("question")
                    if CONCLUSION.search(s):
                        kinds.append("conclusion")
                    for k in kinds:
                        cands[k].append({"kind": k, "review": "candidate", "file": rel, "locator": loc, "quote": s[:400], "text": s[:400],
                                         "numbers": NUMBER.findall(s)[:6]})
            index["files"].append({"file": rel, "pages": len(pages), "sentences": n, "status": "ok"})
    # rank: shorter, number-bearing sentences first for quantity; question/conclusion by order of appearance
    cands["quantity"].sort(key=lambda c: (len(c["quote"]), c["locator"]))
    out_path = os.path.join(a.out, "claims.draft.jsonl")
    with open(out_path, "w", encoding="utf-8") as f:
        i = 0
        for k in ("question", "relation", "quantity", "conclusion"):
            for c in cands[k][:a.max_per_kind]:
                i += 1; c["id"] = f"c{i:03d}"
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open(os.path.join(a.out, "materials_index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    summary = {"draft_claims": i, "by_kind": {k: min(len(v), a.max_per_kind) for k, v in cands.items()}, "files": index["files"]}
    print(json.dumps(summary, ensure_ascii=False, indent=2) if a.json else json.dumps(summary, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
