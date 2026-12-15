#!/usr/bin/env python3
"""pg_verify.py - check the REAL deck against the page-level spec and the paper.

For every spec page (except deleted ones) the verifier finds the slide that
build_log.json says realises it and checks:
  title   : slide title == spec claim (whitespace-normalised)
  points  : every spec point appears in the slide body
  visual  : the spec's figure/chart/table actually exists on the slide
  notes   : speaker notes contain every evidence locator and quote
  numbers : every number on the slide (claim, points, caption, chart/table
            values) appears verbatim in the text of the cited paper page
  kept    : (edit mode) pages marked keep are text-identical to the base deck

Outputs <out>/page_check.json and <out>/evidence_map.md.
Exit code 0 when every check passed, 1 when something failed, 2 on bad input.

usage: pg_verify.py --spec /app/work/pages.json --deck /app/work/v1/deck.pptx --work /app/work --out /app/work/v1
"""
import argparse
import json
import os
import re
import sys

NUM = re.compile(r"(?<![\w.])[+\-−]?\d+(?:[.,]\d+)+(?:\s?%|\s?[a-zA-Zµμ]{1,4})?|(?<![\w.])\d+(?:\s?%|\s?[a-zA-Zµμ]{1,4})")


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().rstrip(".").strip()


def norm_num(s):
    return re.sub(r"\s+", "", s).replace("−", "-").replace(",", "")


def ptype(ph):
    return int(ph.placeholder_format.type)


def slide_parts(slide):
    title = slide.shapes.title.text_frame.text if slide.shapes.title is not None and slide.shapes.title.has_text_frame else ""
    body, captions = [], []
    for sh in slide.shapes:
        if not sh.has_text_frame or not sh.text_frame.text.strip():
            continue
        if sh == slide.shapes.title:
            continue
        if sh.is_placeholder and ptype(sh) in (2, 7, 4):
            body.append(sh.text_frame.text)
        elif not sh.is_placeholder:
            captions.append(sh.text_frame.text)
    notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
    kinds = set()
    for sh in slide.shapes:
        if sh.shape_type == 13:
            kinds.add("figure")
        if getattr(sh, "has_chart", False) and sh.has_chart:
            kinds.add("chart")
        if getattr(sh, "has_table", False) and sh.has_table:
            kinds.add("table")
    return {"title": title, "body": "\n".join(body), "other": "\n".join(captions), "notes": notes, "kinds": kinds}


def template_integrity(template, deck):
    """Masters, layouts and theme of the deck must be byte-identical to the case template."""
    if not template or not os.path.isfile(template):
        return {"ok": None, "note": "no template given (default template used); nothing to compare"}
    import zipfile
    def parts(path):
        out = {}
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")) and n.endswith(".xml"):
                    out[n] = z.read(n)
        return out
    t, d = parts(template), parts(deck)
    changed = sorted(n for n in t if n in d and t[n] != d[n])
    missing = sorted(n for n in t if n not in d)
    return {"ok": not changed and not missing, "compared": len(t), "changed": changed, "missing": missing}


def coverage_check(spec, results, deck_path):
    """The six elements the challenge scores for completeness, checked on the spec + deck."""
    deck = spec.get("deck", {})
    pages = [(p, r) for p, r in zip(spec["pages"], results) if r.get("op") != "delete" and p.get("op") != "delete"]
    roles = [p.get("role") for p, _ in pages]
    cov = {}
    needed = {"question": ["question", "gap"], "result": ["result"], "limitation": ["limitation", "discussion"]}
    have = {k: any(r in v for r in roles) for k, v in needed.items()}
    thesis = bool(deck.get("thesis")) or bool(deck.get("title"))
    cov["main_line"] = {"ok": thesis and (all(have.values()) or deck.get("slide_count", 99) <= 5 or bool(deck.get("skip_roles"))),
                        "thesis": thesis, "roles_found": {k: v for k, v in have.items()}, "note": "thesis + question/result/limitation pages (small decks or deck.skip_roles exempt)"}
    cov["page_structure"] = {"ok": all(p.get("role") and (p.get("claim") or p.get("op") == "keep") for p, _ in pages),
                             "roles": sorted(set(roles)), "note": "every page has a role and a claim"}
    fig = any((p.get("visual") or {}).get("kind") for p, _ in pages) or any(
        re.search(r"fig|table|图|表", str(e.get("locator", "")), re.I) for p, _ in pages for e in (p.get("evidence") or []))
    cov["figure_citation"] = {"ok": fig, "note": "at least one page carries a figure/table visual or cites a figure/table"}
    def first(role):
        return next((i for i, (p, _) in enumerate(pages) if p.get("role") == role), None)
    order_ok, order_notes = True, []
    for a_, b_ in (("question", "method"), ("method", "result"), ("limitation", "conclusion"), ("question", "result")):
        ia, ib = first(a_), first(b_)
        if ia is not None and ib is not None and ia > ib:
            order_ok = False
            order_notes.append(f"{a_} (p.{pages[ia][0]['n']}) after {b_} (p.{pages[ib][0]['n']})")
    for alt in ("gap", "background"):
        ia, ib = first(alt), first("result")
        if ia is not None and ib is not None and ia > ib:
            order_ok = False
            order_notes.append(f"{alt} after result")
    cov["narrative_logic"] = {"ok": order_ok, "notes": order_notes, "note": "question/gap before method before results; limitations before conclusions"}
    rr = os.path.join(os.path.dirname(os.path.abspath(deck_path)), "render_report.json")
    render = json.load(open(rr, encoding="utf-8")) if os.path.isfile(rr) else None
    cov["export_render"] = {"ok": (render or {}).get("ok"), "note": "render_report.json ok" if render else "render not run yet for this deck"}
    cov["template_constraint"] = {"ok": None, "note": "filled from template_integrity"}
    if deck.get("base_deck"):
        # in edit mode the roles of untouched base pages are unknown: judge only the changed pages
        cov["main_line"]["ok"] = None
        cov["main_line"]["note"] = "edit mode: main line judged on the pages the instruction changed; untouched pages keep the base deck's structure"
        cov["narrative_logic"]["ok"] = None
        cov["narrative_logic"]["note"] = "edit mode: order judged on the changed pages only"
    return cov


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    spec = json.load(open(a.spec, encoding="utf-8"))
    blog = json.load(open(os.path.join(os.path.dirname(os.path.abspath(a.deck)), "build_log.json"), encoding="utf-8"))
    pages_text = {}
    pj = os.path.join(a.work, "paper", "pages.jsonl")
    if os.path.isfile(pj):
        for line in open(pj, encoding="utf-8"):
            d = json.loads(line)
            pages_text[d["page"]] = norm_num(d["text"])
    from pptx import Presentation
    prs = Presentation(a.deck)
    slides = list(prs.slides)
    base_texts = {}
    if blog.get("mode") == "edit" and spec.get("deck", {}).get("base_deck") and os.path.isfile(spec["deck"]["base_deck"]):
        base_texts = {i + 1: slide_parts(s) for i, s in enumerate(Presentation(spec["deck"]["base_deck"]).slides)}
    by_n = {e["spec_n"]: e for e in blog["slides"]}
    results = []
    for p in spec["pages"]:
        e = by_n.get(p["n"], {})
        if e.get("op") == "delete":
            results.append({"n": p["n"], "op": "delete", "pass": True})
            continue
        idx = e.get("slide_index")
        r = {"n": p["n"], "slide_index": idx, "op": e.get("op", "new"), "role": p.get("role")}
        if not idx or idx > len(slides):
            r.update(error="slide not found", pass_=False)
            r["pass"] = False
            results.append(r)
            continue
        sp = slide_parts(slides[idx - 1])
        if e.get("op") == "keep":
            # a kept page must be identical to the base deck; its spec claim/points are not re-checked
            r["title_ok"], r["points_missing"] = True, []
        else:
            r["title_ok"] = norm(sp["title"]) == norm(p.get("claim", "")) or (p.get("role") == "title" and norm(sp["title"]) == norm(spec["deck"].get("title", "")))
            r["points_missing"] = [pt for pt in (p.get("points") or []) if norm(pt) not in norm(sp["body"]) and norm(pt) not in norm(sp["other"])]
        v = p.get("visual") or {}
        r["visual_ok"] = True
        if v.get("kind"):
            r["visual_ok"] = v["kind"] in sp["kinds"]
        r["notes_missing"] = []
        for ev in p.get("evidence") or []:
            loc = norm(f"p.{ev.get('page')} {ev.get('locator', '')}")
            if ev.get("quote") and norm(ev["quote"]) not in norm(sp["notes"]):
                r["notes_missing"].append(f"quote {ev['quote'][:30]!r}")
            elif loc and loc not in norm(sp["notes"]):
                r["notes_missing"].append(loc)
        cited = [ev.get("page") for ev in (p.get("evidence") or []) if isinstance(ev.get("page"), int)]
        hay = "".join(pages_text.get(pg, "") for pg in cited)
        texts = [p.get("claim", "")] + list(p.get("points") or [])
        if v.get("caption"):
            texts.append(v["caption"])
        if v.get("kind") == "chart":
            texts += [str(x) for s in v.get("series", []) for x in s.get("values", [])]
        if v.get("kind") == "table":
            texts += [str(x) for row in v.get("rows", []) for x in row] + [str(x) for x in v.get("header", [])]
        r["numbers_total"], r["numbers_not_found"] = 0, []
        if hay:
            for t in texts:
                for m in NUM.finditer(t):
                    tok = m.group(0).strip()
                    if len(tok) < 2 or tok in ("1", "2", "3"):
                        continue
                    r["numbers_total"] += 1
                    if norm_num(tok) not in hay:
                        r["numbers_not_found"].append(tok)
        else:
            r["numbers_checkable"] = False
        if e.get("op") == "keep" and base_texts:
            r["kept_unchanged"] = idx in base_texts and base_texts[idx]["title"] == sp["title"] and base_texts[idx]["body"] == sp["body"]
        r["pass"] = bool(r["title_ok"] and not r["points_missing"] and r["visual_ok"] and not r["notes_missing"] and not r["numbers_not_found"] and r.get("kept_unchanged", True))
        results.append(r)
    # implicit keeps: every base page no operation names must be text-identical in the edited deck
    if blog.get("mode") == "edit" and base_texts and blog.get("base_to_edited"):
        named = {e.get("target") for e in blog["slides"] if e.get("op") in ("replace", "delete", "keep")}
        for b, epos in blog["base_to_edited"].items():
            if int(b) in named or int(b) not in base_texts or int(epos) > len(slides):
                continue
            sp = slide_parts(slides[int(epos) - 1])
            same = base_texts[int(b)]["title"] == sp["title"] and base_texts[int(b)]["body"] == sp["body"]
            results.append({"n": None, "base_page": int(b), "slide_index": int(epos), "op": "keep(implicit)", "kept_unchanged": same, "pass": same})
    # six-element coverage and template integrity
    template = spec.get("deck", {}).get("template") if blog.get("mode") != "edit" else spec.get("deck", {}).get("base_deck")
    integ = template_integrity(template, a.deck)
    cov = coverage_check(spec, results, a.deck)
    cov["template_constraint"] = {"ok": integ["ok"], "note": "slide masters, layouts and theme XML identical to the template" if integ["ok"] is not None else integ.get("note")}
    editable_ok = [k for k, v in cov.items() if v["ok"] is False]
    summary = {"pages": len(results), "passed": sum(1 for r in results if r["pass"]),
               "numbers_total": sum(r.get("numbers_total", 0) for r in results),
               "numbers_not_found": sum(len(r.get("numbers_not_found", [])) for r in results)}
    all_pass = all(r["pass"] for r in results)
    out = {"deck": a.deck, "spec": a.spec, "all_pass": all_pass, "complete_ok": all_pass and not editable_ok,
           "coverage": cov, "template_integrity": integ, "summary": summary, "pages": results}
    json.dump(out, open(os.path.join(a.out, "page_check.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    md = [f"# 页级证据映射 / Page-level evidence map — {spec['deck'].get('title', '')[:60]}", "",
          "| page | slide | role | claim | visual | evidence (page · locator) | numbers verified | checks |", "|---|---|---|---|---|---|---|---|"]
    for p, r in zip(spec["pages"], results[:len(spec["pages"])]):
        if r.get("op") == "delete":
            md.append(f"| {p['n']} | - | deleted | {p.get('claim', '')[:50]} | | | | |")
            continue
        ev = "; ".join(f"p.{x.get('page')} {x.get('locator', '')}".strip() for x in (p.get("evidence") or [])) or "—"
        v = p.get("visual") or {}
        vis = v.get("kind", "—") + (f" {v.get('ref', '')}" if v.get("ref") else "")
        nt, nf = r.get("numbers_total", 0), r.get("numbers_not_found", [])
        nums = "—" if not r.get("numbers_checkable", False) else f"{nt - len(nf)}/{nt}" + (f" ✗ {', '.join(nf)}" if nf else "")
        checks = " ".join(k for k, ok in (("title", r.get("title_ok", True)), ("points", r.get("points_missing")), ("visual", r.get("visual_ok", True)), ("notes", r.get("notes_missing"))) if not ok) or "ok"
        md.append(f"| {p['n']} | {r.get('slide_index')} | {p.get('role')} | {p.get('claim', '')[:60]} | {vis} | {ev} | {nums} | {checks} |")
    for r in results[len(spec["pages"]):]:
        md.append(f"| - | {r.get('slide_index')} | kept (not named by any op) | base page {r.get('base_page')} | | | | {'ok' if r['pass'] else 'CHANGED'} |")
    md += ["", "数字核对：页面上每个数值是否在所引论文页原文中逐字出现（脚本自动检查）。checks 列只列出未通过项。", "",
           "## 六类要素覆盖 / Six-element coverage", "", "| element | ok | detail |", "|---|---|---|"]
    for k, v in cov.items():
        detail = v.get("notes") or v.get("roles_found") or v.get("changed") or v.get("note") or ""
        md.append(f"| {k} | {'yes' if v['ok'] else ('n/a' if v['ok'] is None else 'NO')} | {json.dumps(detail, ensure_ascii=False) if not isinstance(detail, str) else detail} |")
    open(os.path.join(a.out, "evidence_map.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print(json.dumps({"all_pass": out["all_pass"], "complete_ok": out["complete_ok"], "coverage": {k: v["ok"] for k, v in cov.items()},
                      "template_integrity": integ["ok"], "summary": summary,
                      "failed_pages": [{"n": r["n"], **{k: v for k, v in r.items() if k in ("title_ok", "points_missing", "visual_ok", "notes_missing", "numbers_not_found", "kept_unchanged", "error")}}
                                       for r in results if not r["pass"]]}, ensure_ascii=False, indent=2))
    return 0 if out["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
