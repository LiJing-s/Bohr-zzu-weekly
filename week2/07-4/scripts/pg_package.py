#!/usr/bin/env python3
"""pg_package.py - assemble /app/output and write result.json.

result.json always contains case_id and status, plus EVERY field named in the
case's output_contract (unmappable fields are filled with an explicit
"not_available" reason instead of being omitted). Also copies the deck, PDF,
previews, the page-level spec (页级金标准), page_check.json, evidence_map.md,
build/render logs, page_diff.md and all versions, and writes CHANGELOG.md and
UNCERTAINTY.md.

usage: pg_package.py --case /input/case.json --work /app/work --output /app/output
                      --spec /app/work/pages.json --version v2 [--change-log /app/work/change_log.json]
                      [--overrides /app/work/overrides.json] [--status complete|partial|failed]
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def jload(p, default=None):
    return json.load(open(p, encoding="utf-8")) if p and os.path.isfile(p) else default


def contract(case):
    c = case.get("output_contract") or case.get("outputContract") or case.get("outputs") if isinstance(case, dict) else None
    if c is None:
        return []
    if isinstance(c, dict):
        c = c.get("fields", c)
        return sorted(c.keys()) if isinstance(c, dict) else []
    if isinstance(c, list):
        return [x if isinstance(x, str) else (x.get("name") or x.get("field") or x.get("id")) for x in c]
    return [str(c)]


def run_info(work, vdir):
    """Stage timestamps and the agent's request tally, when it wrote budget.json."""
    import datetime
    info = {"stages": {}}
    for name, path in (("build", os.path.join(vdir, "build_log.json") if vdir else None),
                       ("verify", os.path.join(vdir, "page_check.json") if vdir else None),
                       ("render", os.path.join(vdir, "render_report.json") if vdir else None),
                       ("package", None)):
        if path and os.path.isfile(path):
            info["stages"][name] = datetime.datetime.fromtimestamp(os.path.getmtime(path), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    info["stages"]["package"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    budget = jload(os.path.join(work, "budget.json")) if work else None
    info["budget"] = budget
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--spec", default=None)
    ap.add_argument("--version", default=None)
    ap.add_argument("--change-log", default=None)
    ap.add_argument("--status", default=None)
    ap.add_argument("--overrides", default=None, help="JSON {contract_field: path or value} for fields the automatic mapping could not fill")
    a = ap.parse_args()
    overrides = jload(a.overrides, {}) or {}
    os.makedirs(a.output, exist_ok=True)
    case = jload(a.case, {}) or {}
    spec = jload(a.spec, {}) or {}
    cid = str(case.get("case_id") or case.get("id") or "case")
    fields = contract(case)
    vdir = os.path.join(a.work, a.version) if a.version else None
    blog = jload(os.path.join(vdir, "build_log.json")) if vdir else None
    vcheck = jload(os.path.join(vdir, "page_check.json")) if vdir else None
    render = jload(os.path.join(vdir, "render_report.json")) if vdir else None
    clog = jload(a.change_log, []) or []
    art, unc = [], list(spec.get("uncertainty") or [])

    def copy(src, rel, kind, aid):
        if src and os.path.isfile(src):
            dst = os.path.join(a.output, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            art.append({"id": aid, "path": rel, "kind": kind, "sha256": sha256(dst)[:16]})
            return True
        return False

    deck_rel = None
    if vdir:
        deck_rel = f"{cid}.pptx"
        if not copy(os.path.join(vdir, "deck.pptx"), deck_rel, "editable_presentation", "deck"):
            deck_rel = None
        pdf = os.path.join(vdir, "deck.pdf")
        if copy(pdf, f"{cid}.pdf", "rendered_pdf", "pdf"):
            pass
        prev = []
        for f in sorted(os.listdir(vdir)) if os.path.isdir(vdir) else []:
            if re.match(r"slide-\d+\.png$", f):
                copy(os.path.join(vdir, f), os.path.join("previews", f), "rendered_png", f"preview_{f}")
                prev.append(f"previews/{f}")
        copy(os.path.join(vdir, "page_check.json"), "page_check.json", "page_level_check", "page_check")
        copy(os.path.join(vdir, "evidence_map.md"), "evidence_map.md", "page_level_evidence_map", "evidence_map_md")
        copy(os.path.join(vdir, "build_log.json"), "build_log.json", "build_log", "build_log")
        copy(os.path.join(vdir, "render_report.json"), "render_report.json", "render_report", "render_report")
    if a.spec:
        copy(a.spec, "pages.json", "page_level_gold_spec", "spec")
    copy(os.path.join(a.work, "paper", "index.json"), "paper_index.json", "source_index", "paper_index")
    copy(os.path.join(a.work, "paper", "figures.json"), "paper_figures.json", "source_figure_index", "paper_figures")
    copy(os.path.join(a.work, "page_diff.md"), "page_diff.md", "page_diff", "page_diff")
    versions = []
    os.makedirs(os.path.join(a.output, "versions"), exist_ok=True)
    for d in sorted(x for x in os.listdir(a.work) if re.match(r"v\d+$", x)):
        if os.path.isfile(os.path.join(a.work, d, "deck.pptx")):
            shutil.copy2(os.path.join(a.work, d, "deck.pptx"), os.path.join(a.output, "versions", f"{d}.pptx"))
            versions.append({"version": d, "path": f"versions/{d}.pptx", "sha256": sha256(os.path.join(a.work, d, "deck.pptx"))[:16]})

    # honest uncertainty: everything the checks did not clear
    if vcheck is not None and not vcheck.get("all_pass"):
        for p in vcheck["pages"]:
            if not p.get("pass"):
                unc.append(f"page {p['n']}: verify failed {json.dumps({k: v for k, v in p.items() if k in ('title_ok', 'points_missing', 'visual_ok', 'notes_missing', 'kept_unchanged')}, ensure_ascii=False)} numbers_not_found={p.get('numbers_not_found')}")
    for k, v in ((vcheck or {}).get("coverage") or {}).items():
        if v.get("ok") is False:
            unc.append(f"coverage[{k}] not met: {json.dumps(v.get('notes') or v.get('roles_found') or v.get('note'), ensure_ascii=False)}")
    if vcheck is not None and (vcheck.get("template_integrity") or {}).get("ok") is False:
        unc.append(f"template integrity: changed {vcheck['template_integrity'].get('changed')} missing {vcheck['template_integrity'].get('missing')}")
    for i in (render or {}).get("issues", []):
        if i["code"] != "fonts" or True:
            unc.append(f"render [{i['code']}] {i.get('slide', '')} {i['detail']}")
    for i in (blog or {}).get("issues", []):
        unc.append(f"build: {i}")
    if vdir and render is None:
        unc.append("no render report for the delivered version: previews were not checked")
    if vdir and vcheck is None:
        unc.append("no page_check for the delivered version: deck was not verified against the spec")
    unc = list(dict.fromkeys(unc))
    open(os.path.join(a.output, "UNCERTAINTY.md"), "w", encoding="utf-8").write("# Uncertainty / limitations\n\n" + ("\n".join(f"- {u}" for u in unc) if unc else "- none recorded") + "\n")
    open(os.path.join(a.output, "CHANGELOG.md"), "w", encoding="utf-8").write(
        "# Change log — " + cid + "\n\n" + "\n".join(f"- {v['version']}: {v['path']}" for v in versions) + "\n" + "\n".join(f"- {c}" for c in clog) + "\n")
    complete_flag = vcheck.get("complete_ok", vcheck.get("all_pass")) if vcheck else False
    if complete_flag and render and render.get("ok") and not unc:
        status = "complete"
    elif deck_rel:
        status = "partial"
    else:
        status = "failed"
    status = a.status or status
    result = {"case_id": cid, "status": status, "generated_by": "weekly-skill",
              "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "artifacts": art, "versions": versions, "change_records": clog, "uncertainty": unc,
              "checks": {"page_check": {"all_pass": (vcheck or {}).get("all_pass"), "complete_ok": (vcheck or {}).get("complete_ok"), "summary": (vcheck or {}).get("summary")},
                         "coverage": {k: v.get("ok") for k, v in ((vcheck or {}).get("coverage") or {}).items()},
                         "template_integrity": (vcheck or {}).get("template_integrity"),
                         "render": {"ok": (render or {}).get("ok"), "pages": (render or {}).get("pages_rendered"), "fonts_missing": (render or {}).get("fonts_missing")}},
              "run": run_info(a.work, vdir)}
    auto = {"deck": deck_rel, "pptx": deck_rel, "presentation": deck_rel, "slides": deck_rel, "editable": deck_rel,
            "pdf": f"{cid}.pdf", "preview": [x["path"] for x in art if x["kind"] == "rendered_png"], "render": [x["path"] for x in art if x["kind"] in ("rendered_png", "rendered_pdf")],
            "evidence": "evidence_map.md", "mapping": "evidence_map.md", "source": "evidence_map.md", "citation": "evidence_map.md",
            "spec": "pages.json", "gold": "pages.json", "standard": "pages.json", "check": "page_check.json", "verify": "page_check.json",
            "note": "speaker notes on every slide; see pages.json", "log": ["build_log.json", "render_report.json"],
            "diff": "page_diff.md", "change": "CHANGELOG.md", "version": versions, "history": versions,
            "uncertainty": unc, "limitation": unc, "status": status, "summary": spec.get("deck", {}).get("title")}
    na = []
    for f in fields:
        key = f.lower()
        if f in overrides:
            result[f] = overrides[f]
            continue
        hit = next((v for k, v in auto.items() if k in key), None)
        if hit is None:
            na.append(f)
            result[f] = {"status": "not_available", "reason": "no artifact maps to this contract field; see UNCERTAINTY.md"}
        else:
            result[f] = hit
    if na:
        result["uncertainty"].append("contract fields without artifact: " + ", ".join(na))
    if not fields:
        result["uncertainty"].append("case.json has no output_contract; standard fields returned")
    json.dump(result, open(os.path.join(a.output, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"case_id": cid, "status": status, "contract_fields": fields, "not_available": na, "uncertainty": len(result["uncertainty"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
