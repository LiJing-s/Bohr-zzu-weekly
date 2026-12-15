#!/usr/bin/env python3
"""Stage 6 - Assemble /app/output: result.json (every output_contract field + case_id),
evidence map (json + md), numeric verbatim check, CHANGELOG and artifact copies.

Usage:
  python3 write_result.py --case /input/case.json --work /app/work --output /app/output
                          --plan /app/work/plan.json --deck /app/work/v2/deck.pptx
                          --render-dir /app/work/v2/render [--extras /app/work/result_extras.json]
                          [--status complete|partial|failed]
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

NUM_RE = re.compile(r"(?<![\w.])[+\-−]?\d+(?:[.,]\d+)+(?:\s?%|\s?[a-zA-Zµμ]{1,4})?|(?<![\w.])\d+(?:\s?%|\s?[a-zA-Zµμ]{1,4})")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def contract_fields(case):
    c = case.get("output_contract") or case.get("outputContract") or case.get("outputs") if isinstance(case, dict) else None
    if c is None:
        return [], None
    if isinstance(c, dict) and "fields" in c and isinstance(c["fields"], (list, dict)):
        c = c["fields"]
    if isinstance(c, dict):
        return sorted(c.keys()), c
    if isinstance(c, list):
        names = []
        for item in c:
            names.append(item if isinstance(item, str) else (item.get("name") or item.get("field") or item.get("id")))
        return [n for n in names if n], c
    return [str(c)], c


def norm_tok(t):
    return re.sub(r"\s+", "", t).replace("−", "-").replace(",", "")


def numeric_check(plan, work):
    pages = {}
    pj = os.path.join(work, "source", "pages.jsonl")
    if os.path.isfile(pj):
        with open(pj, "r", encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                pages[d["page"]] = norm_tok(d["text"])
    per_slide = []
    for s in plan.get("slides", []):
        texts = [s.get("title", "")] + list(s.get("bullets") or [])
        v = s.get("visual") or {}
        if v.get("caption"):
            texts.append(v["caption"])
        if v.get("type") == "chart":
            texts += [str(x) for ser in v.get("series", []) for x in ser.get("values", [])]
        if v.get("type") == "table":
            texts += [str(x) for row in v.get("rows", []) for x in row]
        cited = [src.get("page") for src in s.get("sources", []) if isinstance(src.get("page"), int)]
        hay = "".join(pages.get(p, "") for p in cited) if cited else ""
        toks, ok, bad = [], 0, []
        for t in texts:
            for m in NUM_RE.finditer(t):
                tok = m.group(0).strip()
                if len(tok) < 2 or tok in ("1", "2", "3"):
                    continue
                toks.append(tok)
                if not hay:
                    continue
                if norm_tok(tok) in hay:
                    ok += 1
                else:
                    bad.append(tok)
        per_slide.append({"id": s.get("id"), "numbers": len(toks), "verified_on_cited_page": ok,
                          "not_found": sorted(set(bad)), "checkable": bool(hay)})
    return per_slide


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--plan", default=None)
    ap.add_argument("--deck", default=None)
    ap.add_argument("--render-dir", default=None)
    ap.add_argument("--extras", default=None)
    ap.add_argument("--status", default=None)
    args = ap.parse_args()
    os.makedirs(args.output, exist_ok=True)

    case = load_json(args.case, {}) or {}
    plan = load_json(args.plan, {}) or {}
    extras = load_json(args.extras, {}) or {}
    build = load_json(os.path.join(os.path.dirname(os.path.abspath(args.deck)), "build_report.json"), {}) if args.deck else {}
    render = load_json(os.path.join(args.render_dir, "render_report.json"), {}) if args.render_dir else {}
    case_id = case.get("case_id") or case.get("id") or extras.get("case_id") or "unknown"
    fields, contract = contract_fields(case)

    # copy artifacts
    art = []
    deck_out = None
    if args.deck and os.path.isfile(args.deck):
        deck_out = os.path.join(args.output, f"{case_id}.pptx")
        shutil.copy2(args.deck, deck_out)
        art.append({"id": "deck", "path": os.path.basename(deck_out), "kind": "editable_presentation", "sha256": sha256(deck_out)})
    prev = []
    if args.render_dir and os.path.isdir(args.render_dir):
        pdfs = [f for f in os.listdir(args.render_dir) if f.endswith(".pdf")]
        if pdfs:
            shutil.copy2(os.path.join(args.render_dir, pdfs[0]), os.path.join(args.output, f"{case_id}.pdf"))
            art.append({"id": "deck_pdf", "path": f"{case_id}.pdf", "kind": "rendered_pdf"})
        pdir = os.path.join(args.output, "previews")
        os.makedirs(pdir, exist_ok=True)
        for f in sorted(os.listdir(args.render_dir)):
            if re.match(r"slide.*\.png$", f):
                shutil.copy2(os.path.join(args.render_dir, f), os.path.join(pdir, f))
                prev.append(f"previews/{f}")
        if prev:
            art.append({"id": "previews", "path": "previews/", "kind": "rendered_png", "files": len(prev)})
    vdir = os.path.join(args.output, "versions")
    os.makedirs(vdir, exist_ok=True)
    versions = []
    if os.path.isdir(args.work):
        for d in sorted(x for x in os.listdir(args.work) if re.match(r"v\d+$", x)):
            dk = os.path.join(args.work, d, "deck.pptx")
            if os.path.isfile(dk):
                shutil.copy2(dk, os.path.join(vdir, f"{d}.pptx"))
                versions.append({"version": d, "path": f"versions/{d}.pptx", "sha256": sha256(dk)})
    for name in ("page_diff.md",):
        p = os.path.join(args.work, name)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(args.output, name))
            art.append({"id": "page_diff", "path": name, "kind": "page_diff"})
    for name in ("plan.json",):
        if args.plan and os.path.isfile(args.plan):
            shutil.copy2(args.plan, os.path.join(args.output, name))
    src_idx = os.path.join(args.work, "source", "source_index.json")
    if os.path.isfile(src_idx):
        shutil.copy2(src_idx, os.path.join(args.output, "source_index.json"))
    rr = os.path.join(args.render_dir, "render_report.json")
    if os.path.isfile(rr):
        shutil.copy2(rr, os.path.join(args.output, "render_report.json"))

    # evidence map
    numcheck = numeric_check(plan, args.work) if plan else []
    ev_slides = []
    for s, nc in zip(plan.get("slides", []), numcheck):
        ev_slides.append({"id": s.get("id"), "role": s.get("role"), "title": s.get("title"), "claim": s.get("claim"),
                          "bullets": s.get("bullets"), "visual": s.get("visual"), "notes_chars": len(s.get("notes") or ""),
                          "sources": s.get("sources", []), "numeric_check": nc})
    evidence = {"case_id": case_id, "deck": os.path.basename(deck_out) if deck_out else None, "slides": ev_slides,
                "unverified_numbers_total": sum(len(x["not_found"]) for x in numcheck)}
    with open(os.path.join(args.output, "evidence_map.json"), "w", encoding="utf-8") as f:
        json.dump(evidence, f, ensure_ascii=False, indent=2)
    md = [f"# 页级证据映射 / Page-level evidence map — case {case_id}", "",
          "| # | role | 页面主张 | 视觉 | 来源定位（页 / 图表 / 章节） | 数字核对 |", "|---|---|---|---|---|---|"]
    for i, e in enumerate(ev_slides, start=1):
        srcs = "; ".join(f"p.{x.get('page')} {x.get('locator', '')}".strip() for x in e["sources"]) or "—"
        vis = e["visual"]["ref"] if isinstance(e["visual"], dict) and e["visual"].get("ref") else (e["visual"]["type"] if isinstance(e["visual"], dict) else "—")
        nc = e["numeric_check"]
        num = "—" if not nc["checkable"] else f"{nc['verified_on_cited_page']}/{nc['numbers']}" + (f" 未找到: {', '.join(nc['not_found'])}" if nc["not_found"] else "")
        md.append(f"| {i} | {e['role']} | {(e['title'] or '')[:70]} | {vis} | {srcs} | {num} |")
    md += ["", "数字核对：页面文本中的每个数值是否在所引用论文页的原文中逐字出现（脚本自动检查，'未找到' 需人工复核）。"]
    with open(os.path.join(args.output, "evidence_map.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    art.append({"id": "evidence_map", "path": "evidence_map.json", "kind": "page_evidence_map"})
    art.append({"id": "evidence_map_md", "path": "evidence_map.md", "kind": "page_evidence_map_markdown"})

    # uncertainty: honest collection
    unc = list(extras.get("uncertainty") or []) + list(plan.get("uncertainty") or [])
    for x in numcheck:
        if x["not_found"]:
            unc.append(f"slide {x['id']}: numeric tokens not found verbatim on cited page: {', '.join(x['not_found'])}")
    for it in build.get("issues", []):
        unc.append(f"build: {it}")
    for it in render.get("issues", []):
        if it.get("code") in ("fonts_not_installed", "ink_at_edge", "blank_page", "page_count_mismatch", "raster_check_skipped"):
            unc.append(f"render: [{it['code']}] {it.get('detail')}")
    if not render:
        unc.append("no render report found: previews were not verified by render_check.py")
    unc = list(dict.fromkeys(unc))
    with open(os.path.join(args.output, "UNCERTAINTY.md"), "w", encoding="utf-8") as f:
        f.write("# Uncertainty / limitations\n\n" + ("\n".join(f"- {u}" for u in unc) if unc else "- none recorded"))

    # changelog
    cl = [f"# Change log — case {case_id}", ""]
    for v in versions:
        cl.append(f"- {v['version']}: {v['path']} (sha256 {v['sha256'][:12]}…)")
    for r in extras.get("change_records") or []:
        cl.append(f"- {r}")
    with open(os.path.join(args.output, "CHANGELOG.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(cl) + "\n")

    status = args.status or extras.get("status") or ("complete" if deck_out and render.get("ok") else "partial")
    result = {
        "case_id": case_id,
        "status": status,
        "generated_by": "weekly-skill (academic presentation skill)",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifacts": art,
        "versions": versions,
        "uncertainty": unc,
        "change_records": extras.get("change_records") or [],
        "render_summary": {"ok": render.get("ok"), "pages_rendered": render.get("pages_rendered"),
                           "fonts_missing": render.get("fonts_missing"), "issues": len(render.get("issues", []))},
        "numeric_check": {"total_numbers": sum(x["numbers"] for x in numcheck),
                          "verified_on_cited_page": sum(x["verified_on_cited_page"] for x in numcheck),
                          "not_found": evidence["unverified_numbers_total"]},
    }
    # output_contract fields
    auto = {
        "deck": os.path.basename(deck_out) if deck_out else None,
        "pptx": os.path.basename(deck_out) if deck_out else None,
        "editable_presentation": os.path.basename(deck_out) if deck_out else None,
        "evidence_map": "evidence_map.json",
        "page_evidence_map": "evidence_map.json",
        "rendered_pdf": f"{case_id}.pdf" if any(a["id"] == "deck_pdf" for a in art) else None,
        "previews": prev,
        "notes": "speaker notes are inside every slide's notes page; see plan.json",
        "uncertainty": unc,
        "status": status,
        "summary": plan.get("deck", {}).get("thesis"),
    }
    missing = []
    for name in fields:
        if name in extras:
            result[name] = extras[name]
            continue
        key = name.lower()
        hit = None
        for k, v in auto.items():
            if k in key:
                hit = v
                break
        if hit is None:
            if any(w in key for w in ("diff", "change", "version", "history", "log")):
                hit = {"page_diff": "page_diff.md" if os.path.isfile(os.path.join(args.output, "page_diff.md")) else None,
                       "changelog": "CHANGELOG.md", "versions": versions}
            elif any(w in key for w in ("source", "citation", "provenance", "reference")):
                hit = {"evidence_map": "evidence_map.json", "source_index": "source_index.json" if os.path.isfile(os.path.join(args.output, "source_index.json")) else None}
            elif any(w in key for w in ("result", "output", "deliverable", "main")):
                hit = {"deck": auto["deck"], "evidence_map": "evidence_map.json", "previews": prev}
        if hit is None:
            missing.append(name)
            result[name] = {"status": "not_available", "reason": "no artifact could be mapped to this contract field automatically; see UNCERTAINTY.md"}
        else:
            result[name] = hit
    if missing:
        result["uncertainty"].append(f"output_contract fields filled as not_available: {', '.join(missing)}")
    if not fields:
        result["uncertainty"].append("case.json carried no output_contract; standard fields returned instead")
    with open(os.path.join(args.output, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"case_id": case_id, "status": status, "contract_fields": fields, "not_available": missing,
                      "uncertainty_count": len(result["uncertainty"]), "result": os.path.join(args.output, "result.json")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
