#!/usr/bin/env python3
"""Assemble result.json from the case's output_contract and the run's records.

Usage:
  make_result.py --case /input/case.json --contract /app/work/contract_fields.json
                 --evidence /app/work/evidence_map.json --check /app/work/check_report.json
                 --render /app/work/preview/render_record.json --out /app/output/result.json
                 [--status partial|complete|failed]

Every field named by output_contract is present in the output. Fields the script can fill
from records are filled; the rest are null and listed in the printed summary so the agent
writes them with honest content. Fields are matched by key words (pptx/presentation/deck,
evidence/mapping/source, render/preview/record, status, uncertainty, change/log). Unknown
contracts therefore stay valid but need the agent's attention.
"""
import argparse
import datetime
import json
import re


def find_key(obj, key):
    """Depth-first search for a dict key; returns its value or None."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def contract_fields(contract, case):
    if contract:
        c = json.load(open(contract, encoding="utf-8"))
        if isinstance(c, dict) and "fields" in c:
            c = c["fields"]
        elif isinstance(c, dict) and "output_contract" in c:
            c = None  # a case file was passed by mistake; fall through to the case search
        if isinstance(c, dict):
            return list(c.keys()), c
        if c is None:
            pass
        if isinstance(c, list):
            names = [x if isinstance(x, str) else (x.get("name") or x.get("field")) for x in c]
            return [n for n in names if n], c
    oc = find_key(case, "output_contract")
    if isinstance(oc, dict):
        props = oc.get("properties") or oc.get("fields") or oc
        if isinstance(props, dict):
            req = oc.get("required") or list(props.keys())
            return list(req), oc
        if isinstance(props, list):
            return [p if isinstance(p, str) else p.get("name") for p in props], oc
    if isinstance(oc, list):
        return [p if isinstance(p, str) else p.get("name") for p in oc], oc
    return [], oc


MATCH = [
    (r"pptx|presentation|deck|slide_file|slides_path", "deck_file"),
    (r"pdf", "pdf_file"),
    (r"evidence|mapping|citation|source_map|trace", "evidence_file"),
    (r"render|preview|record|version", "render_record"),
    (r"check|report", "check_file"),
    (r"storyline|outline", "storyline_file"),
    (r"status", "status"),
    (r"uncertain", "uncertainty"),
    (r"change|log", "change_log"),
]


def fill(name, ctx):
    n = name.lower()
    for pat, key in MATCH:
        if re.search(pat, n):
            v = ctx.get(key)
            return v
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", required=True)
    ap.add_argument("--contract")
    ap.add_argument("--evidence")
    ap.add_argument("--check")
    ap.add_argument("--render")
    ap.add_argument("--out", required=True)
    ap.add_argument("--status", default=None)
    ap.add_argument("--artifacts-json", help="Optional JSON list of {name,path} for extra artifacts")
    a = ap.parse_args()

    case = json.load(open(a.case, encoding="utf-8"))
    names, oc = contract_fields(a.contract, case)
    case_id = find_key(case, "case_id") or find_key(case, "id")
    chk = json.load(open(a.check, encoding="utf-8")) if a.check else {}
    ren = json.load(open(a.render, encoding="utf-8")) if a.render else {}
    ev = json.load(open(a.evidence, encoding="utf-8")) if a.evidence else {}

    status = a.status
    if not status:
        if chk.get("errors", 0) == 0 and ren.get("status") == "ok":
            status = "complete"
        elif ren.get("status") in ("ok", "partial") or chk:
            status = "partial"
        else:
            status = "failed"
    ctx = {
        "deck_file": "deck.pptx",
        "pdf_file": "preview/deck.pdf",
        "evidence_file": "evidence_map.json",
        "render_record": "render_record.json",
        "check_file": "check_report.json",
        "storyline_file": "storyline.md",
        "status": status,
        "uncertainty": {
            "check_errors": chk.get("errors"), "check_warnings": chk.get("warnings"),
            "render_status": ren.get("status"),
            "theme_fonts_missing_on_host": ren.get("theme_fonts_missing_on_host", []),
            "notes": "Fill in by the agent: what is estimated, unverified or dropped.",
        },
        "change_log": [],
    }
    result = {"case_id": case_id, "status": status, "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    for n in names:
        result[n] = fill(n, ctx)
    result.setdefault("artifacts", {"deck": ctx["deck_file"], "pdf": ctx["pdf_file"],
                                    "evidence_map": ctx["evidence_file"], "render_record": ctx["render_record"],
                                    "check_report": ctx["check_file"]})
    result.setdefault("sources", {"evidence_map": ctx["evidence_file"],
                                  "paper": (ev.get("paper") or {}).get("file")})
    result.setdefault("uncertainty", ctx["uncertainty"])
    result.setdefault("change_log", ctx["change_log"])
    result["output_contract_fields"] = names
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    empty = [n for n in names if result.get(n) is None]
    print(json.dumps({"out": a.out, "contract_fields": len(names), "status": status,
                      "fields_left_null": empty}, ensure_ascii=False))


if __name__ == "__main__":
    main()
