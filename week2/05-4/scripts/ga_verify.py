#!/usr/bin/env python3
"""ga_verify.py - verify evidence claims and blueprint before composing.

  python3 ga_verify.py --claims C.jsonl --blueprint B.json [--materials-dir DIR] [--json]

FAIL conditions
  claim:missing_fields      entity/relation/quantity/conclusion claims need file+locator+quote
  quote:not_in_material     quote (whitespace-normalised) not found in the referenced material
  value:not_in_quote        quantity value does not appear in its own quote
  relation:endpoints        relation from/to refer to unknown claim ids
  blueprint:unknown_claim   blueprint item references a claim id that does not exist
  blueprint:no_claim        drawable item without a claim reference
Exit 0 when no FAIL.
"""
import argparse, json, os, re, shutil, subprocess, sys

NUM = re.compile(r"-?\d+(?:\.\d+)?")
NEEDS_SOURCE = {"entity", "relation", "quantity", "observation", "conclusion", "question", "limit"}


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def read_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md", ".json", ".csv", ".tsv", ".yaml", ".yml", ".html", ".jsonl"):
        return open(path, encoding="utf-8", errors="ignore").read()
    if ext == ".pdf" and shutil.which("pdftotext"):
        return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=120).stdout
    return None


def resolve(root, ref):
    for cand in (ref, os.path.join(root, ref)):
        if os.path.isfile(cand):
            return os.path.abspath(cand)
    hits = []
    for r, _, files in os.walk(root):
        for fn in files:
            full = os.path.join(r, fn); rel = os.path.relpath(full, root).replace(os.sep, "/")
            if rel == ref.replace(os.sep, "/") or rel.endswith("/" + ref.replace(os.sep, "/")) or fn == os.path.basename(ref):
                hits.append(full)
    return sorted(hits)[0] if hits else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claims", required=True); ap.add_argument("--blueprint", required=True)
    ap.add_argument("--materials-dir", default=None); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    findings, texts = [], {}
    claims = {}
    for ln, line in enumerate(open(a.claims, encoding="utf-8"), 1):
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        c = json.loads(line); c.setdefault("id", f"L{ln}")
        if c["id"] in claims:
            findings.append(("FAIL", "claim:duplicate_id", c["id"]))
        claims[c["id"]] = c
    bp = json.load(open(a.blueprint, encoding="utf-8"))

    def add(lv, code, detail):
        findings.append((lv, code, detail))

    def check_src(ctx, c):
        if c.get("kind") in NEEDS_SOURCE and not (c.get("file") and c.get("locator") and c.get("quote")):
            add("FAIL", "claim:missing_fields", f"{ctx}: kind={c.get('kind')} needs file+locator+quote")
            return
        if a.materials_dir and c.get("file"):
            fp = resolve(a.materials_dir, c["file"])
            if not fp:
                add("WARN", "quote:file_missing", f"{ctx}: {c['file']} not under {a.materials_dir}"); return
            if fp not in texts:
                texts[fp] = read_text(fp)
            body = texts[fp]
            if body is None:
                add("WARN", "quote:unreadable", f"{ctx}: cannot extract text from {c['file']}")
            elif norm(c.get("quote")) not in norm(body):
                add("FAIL", "quote:not_in_material", f"{ctx}: quote not found in {c['file']} @ {c.get('locator')}")

    for cid, c in claims.items():
        check_src(cid, c)
        if c.get("kind") == "quantity" or c.get("value") is not None:
            hay = norm(c.get("quote", "")) + " " + norm(c.get("text", ""))
            sv = f"{float(c['value']):.3g}"
            if sv not in hay and str(c.get("value")) not in hay and not any(n == sv for n in NUM.findall(hay)):
                add("FAIL", "value:not_in_quote", f"{cid}: value {sv} not in quote/text")
        if c.get("kind") == "relation":
            for k in ("from", "to"):
                if c.get(k) not in claims:
                    add("FAIL", "relation:endpoints", f"{cid}: {k}={c.get(k)} is not a claim id")

    used = set()
    for p in bp.get("panels", []):
        if p.get("stage") not in ("problem", "method", "result", "conclusion"):
            add("FAIL", "blueprint:stage", f"{p.get('id')}: stage={p.get('stage')}")
        for it in p.get("items", []):
            cid = it.get("claim")
            if it.get("item") != "legend":
                if not cid:
                    add("FAIL", "blueprint:no_claim", f"{p.get('id')}/{it.get('id', it.get('item'))}: drawable item without claim")
                    continue
                if cid not in claims:
                    add("FAIL", "blueprint:unknown_claim", f"{p.get('id')}/{it.get('id')}: {cid}")
                used.add(cid)
            for b in it.get("bars", []) if it.get("item") == "chart" else []:
                if b.get("claim") not in claims:
                    add("FAIL", "blueprint:unknown_claim", f"{it.get('id')}/bar: {b.get('claim')}")
                used.add(b.get("claim"))
    # legend must cover every chart series within a panel
    for p in bp.get("panels", []):
        series, legend = set(), set()
        for it in p.get("items", []):
            if it.get("item") == "chart":
                series |= {b.get("series", "S1") for b in it.get("bars", [])}
            if it.get("item") == "legend":
                legend |= {e.get("series") for e in it.get("entries", [])}
        if series:
            missing = sorted(s for s in series if s not in legend)
            add("WARN" if missing else "PASS", "encoding:legend_covers_series", f"{p.get('id')}: " + ("legend covers all series" if not missing else f"series without legend {missing}"))
    for cid in claims:
        if cid not in used:
            add("WARN", "blueprint:unused_claim", cid)
        elif claims[cid].get("review", "confirmed") != "confirmed":
            add("WARN", "claim:unreviewed", f"{cid}: still marked '{claims[cid].get('review')}' - confirm or delete before composing")
    summary = {lv: sum(1 for f in findings if f[0] == lv) for lv in ("FAIL", "WARN")}
    if not any(f[0] == "FAIL" and f[1].startswith("quote") for f in findings):
        summary["PASS"] = 1
    if a.json:
        print(json.dumps({"ok": summary["FAIL"] == 0, "summary": summary, "findings": [{"level": l, "code": c, "detail": d} for l, c, d in findings]}, ensure_ascii=False, indent=2))
    else:
        for l, c, d in findings:
            print(f"[{l}] {c}: {d}")
        print(f"summary: {summary}")
    sys.exit(0 if summary["FAIL"] == 0 else 1)


if __name__ == "__main__":
    main()
