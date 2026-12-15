#!/usr/bin/env python3
"""ga_scaffold.py - draft a blueprint from curated claims so the agent adjusts instead of writing coordinates.

  python3 ga_scaffold.py --claims C.jsonl --out WORK_DIR [--case-id ID] [--title-claim ID] [--json]

Reads claims.jsonl (prefer review=confirmed), groups them by kind and lays them out:
  problem    : first question claim as headline + up to 3 entity claims in a row + relation arrows between them
  method     : remaining entity claims as a left-to-right chain (all entity claims if the problem panel took none)
  result     : one bar chart with up to 6 quantity claims (series colours cycle S1..S3, legend generated)
  conclusion : first conclusion claim as headline + limit/observation claims as notes
Writes WORK_DIR/blueprint.draft.json and WORK_DIR/scaffold_report.json (placed / skipped claims).
The draft is a starting point: the agent must check entities, arrow heads, labels and positions before composing.
"""
import argparse, json, os, sys

CYCLE = ["S1", "S2", "S3"]


def load(path):
    out = []
    for ln, line in enumerate(open(path, encoding="utf-8"), 1):
        line = line.strip()
        if line and not line.startswith("//"):
            c = json.loads(line); c.setdefault("id", f"L{ln}"); out.append(c)
    return out


def row(n, y=0.3, h=0.32, left=0.0, right=1.0, gap=0.03):
    """n slots across [left,right]; returns list of [x,y,w,h] fractions."""
    w = (right - left - gap * (n - 1)) / n
    return [[round(left + i * (w + gap), 4), y, round(w, 4), h] for i in range(n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claims", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--case-id", default=None); ap.add_argument("--title-claim", default=None); ap.add_argument("--language", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    claims = load(a.claims)
    confirmed = [c for c in claims if c.get("review", "confirmed") == "confirmed"]
    pool = confirmed if confirmed else claims
    by = {}
    for c in pool:
        by.setdefault(c.get("kind", "observation"), []).append(c)
    first = lambda k: (by.get(k) or [None])[0]
    placed, skipped = [], []

    def use(c, where):
        if c:
            placed.append({"claim": c["id"], "where": where})

    panels = []
    # ---- problem
    q = first("question")
    items = []
    if q:
        items.append({"item": "text", "id": "q", "role": "headline", "claim": q["id"], "at": [0, 0, 1, 0.26]}); use(q, "problem")
    ents = by.get("entity", [])[:3]
    slots = row(len(ents), y=0.42, h=0.34) if ents else []
    for c, at in zip(ents, slots):
        items.append({"item": "entity", "id": f"e_{c['id']}", "claim": c["id"], "at": at}); use(c, "problem")
    ids = {c["id"] for c in ents}
    for r in by.get("relation", []):
        if r.get("from") in ids and r.get("to") in ids:
            items.append({"item": "arrow", "id": f"a_{r['id']}", "from": f"e_{r['from']}", "to": f"e_{r['to']}", "claim": r["id"],
                          "head": {"inhibit": "inhibit", "bind": "bind", "hypothetical": "hypothetical"}.get(r.get("direction"), "activate"), "at": [0, 0, 0, 0]})
            use(r, "problem")
    panels.append({"id": "problem", "stage": "problem", "title": {"text": "<研究问题 / Research question>"}, "items": items})
    # ---- method: entity claims not placed yet (or all entities if none were)
    remaining = [c for c in by.get("entity", []) if c["id"] not in ids] or by.get("entity", [])
    if remaining:
        slots = row(len(remaining), y=0.3, h=0.32)
        items = [{"item": "entity", "id": f"m_{c['id']}", "claim": c["id"], "at": at} for c, at in zip(remaining, slots)]
        for i in range(len(remaining) - 1):
            items.append({"item": "arrow", "id": f"am{i}", "from": f"m_{remaining[i]['id']}", "to": f"m_{remaining[i + 1]['id']}", "claim": remaining[i + 1]["id"], "at": [0, 0, 0, 0]})
        for c in remaining:
            use(c, "method")
    else:
        items = [{"item": "text", "id": "m_note", "role": "note", "claim": (q or pool[0])["id"], "at": [0, 0.3, 1, 0.4]}]
    panels.append({"id": "method", "stage": "method", "title": {"text": "<方法路线 / Method>"}, "items": items})
    # ---- result: quantities
    qs = by.get("quantity", [])[:6]
    items = []
    if qs:
        bars = [{"claim": c["id"], "series": CYCLE[i % len(CYCLE)], "label": c.get("text", c["id"])[:18]} for i, c in enumerate(qs)]
        items.append({"item": "chart", "id": "chart", "claim": qs[0]["id"], "unit": qs[0].get("unit", ""), "at": [0, 0.04, 0.62, 0.78], "bars": bars, "caption": "<n, condition>"})
        legend = [{"label": b["label"], "series": b["series"]} for b in bars]
        items.append({"item": "legend", "id": "lg", "at": [0.02, 0.86, 0.62, 0.1], "entries": legend})
        for c in qs:
            use(c, "result")
    obs = by.get("observation", []) + by.get("relation", [])
    obs = [c for c in obs if c["id"] not in {p["claim"] for p in placed}][:2]
    for i, c in enumerate(obs):
        items.append({"item": "text", "id": f"obs{i}", "role": "note", "claim": c["id"], "at": [0.66, 0.1 + 0.4 * i, 0.33, 0.36]}); use(c, "result")
    panels.append({"id": "result", "stage": "result", "title": {"text": "<核心结果 / Key result>"}, "items": items})
    # ---- conclusion
    con = first("conclusion")
    items = []
    if con:
        items.append({"item": "text", "id": "con", "role": "headline", "claim": con["id"], "at": [0, 0.02, 1, 0.42]}); use(con, "conclusion")
    lims = by.get("limit", [])[:2]
    for i, c in enumerate(lims):
        items.append({"item": "text", "id": f"lim{i}", "role": "note", "claim": c["id"], "at": [0, 0.5 + 0.25 * i, 1, 0.22]}); use(c, "conclusion")
    panels.append({"id": "conclusion", "stage": "conclusion", "title": {"text": "<结论 / Conclusion>"}, "items": items})
    # ---- report
    used = {p["claim"] for p in placed}
    skipped = [c["id"] for c in claims if c["id"] not in used]
    lang = a.language or ("zh" if any("\u4e00" <= ch <= "\u9fff" for c in pool for ch in c.get("text", "") + c.get("quote", "")) else "en")
    bp = {"_notice": "DRAFT blueprint generated by ga_scaffold.py. Replace <...> titles, check entity labels, arrow heads, bar labels and positions, then run ga_verify.py.",
          "case_id": a.case_id or "<case_id>",
          "figure": {"width": 1800, "height": 1000, "language": lang,
                     "title": {"claim": a.title_claim} if a.title_claim else ({"claim": con["id"]} if con else {"text": "<title>"}),
                     "subtitle": {"text": "<system · condition · n>"}, "footer": "<source id> · composed from blueprint.json"},
          "layout": "2x2", "panels": panels}
    out_bp = os.path.join(a.out, "blueprint.draft.json")
    json.dump(bp, open(out_bp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    rep = {"blueprint": out_bp, "placed": placed, "skipped_claims": skipped, "language": lang,
           "counts": {k: len(v) for k, v in by.items()}}
    json.dump(rep, open(os.path.join(a.out, "scaffold_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(rep, ensure_ascii=False, indent=2) if a.json else json.dumps({k: rep[k] for k in ("placed", "skipped_claims")}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
