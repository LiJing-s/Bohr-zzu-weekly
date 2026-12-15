#!/usr/bin/env python3
"""Assemble /app/output/result.json from the case input and the run reports.

Usage:
  python3 make_result.py --case /input/case.json --plan deck_plan.json \
      --build-report build_report.json --render-report render_report.json \
      --template-report template_report.json --out-dir /app/output \
      --status success|partial|failed [--notes "what is missing and why"]

The case file decides the shape: every field named in its output contract is
present in result.json (filled, or explicitly null with a reason). Unknown
contract shapes are handled generically; the contract is echoed so a reviewer
can see what was requested.
"""
import argparse
import datetime
import glob
import json
import os
import re
import sys


def deep_get(obj, names):
    """Find the first dict value whose key (case-insensitive, ignoring _ -) is in names."""
    wanted = {re.sub(r"[_\-]", "", n.lower()) for n in names}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if re.sub(r"[_\-]", "", k.lower()) in wanted:
                yield k, v
        for v in obj.values():
            yield from deep_get(v, names)
    elif isinstance(obj, list):
        for v in obj:
            yield from deep_get(v, names)


def contract_fields(contract):
    """Return list of field names from a contract of unknown shape."""
    if contract is None:
        return []
    if isinstance(contract, str):
        return [contract]
    if isinstance(contract, list):
        out = []
        for c in contract:
            if isinstance(c, str):
                out.append(c)
            elif isinstance(c, dict):
                out.extend(contract_fields(c))
        return out
    if isinstance(contract, dict):
        for key in ("fields", "required", "properties", "keys", "outputs", "output_fields"):
            if key in contract:
                sub = contract[key]
                if isinstance(sub, dict):
                    return list(sub.keys())
                if isinstance(sub, list):
                    out = []
                    for c in sub:
                        if isinstance(c, str):
                            out.append(c)
                        elif isinstance(c, dict):
                            for k2 in ("name", "field", "key", "id"):
                                if k2 in c:
                                    out.append(str(c[k2]))
                                    break
                    return out
        return list(contract.keys())
    return []


def load(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--build-report", required=True)
    ap.add_argument("--render-report", required=True)
    ap.add_argument("--template-report", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--pptx", default=None, help="pptx path; default: newest .pptx under out-dir")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--status", choices=["success", "partial", "failed"], required=True)
    ap.add_argument("--notes", default="", help="for partial/failed: what is missing and why")
    ap.add_argument("--uncertainty", default=None, help="JSON list of uncertainty statements")
    ap.add_argument("--changes", default=None, help="markdown/txt change log to embed")
    args = ap.parse_args()

    case = load(args.case) or {}
    plan = load(args.plan) or {}
    build = load(args.build_report) or {}
    render = load(args.render_report) or {}
    treport = load(args.template_report) or {}
    os.makedirs(args.out_dir, exist_ok=True)

    case_id = None
    for k in ("case_id", "caseId", "id", "case"):
        if isinstance(case.get(k), (str, int)):
            case_id = str(case[k])
            break
    contract = None
    for k in ("output_contract", "outputContract", "outputs", "output", "deliverables"):
        if k in case:
            contract = case[k]
            break
    fields = contract_fields(contract)

    pptx = args.pptx
    if not pptx:
        cands = sorted(glob.glob(os.path.join(args.out_dir, "**", "*.pptx"), recursive=True), key=os.path.getmtime)
        pptx = cands[-1] if cands else None
    pdf = args.pdf
    if not pdf and render.get("pdf"):
        pdf = render["pdf"]
    pngs = render.get("png_pages") or []

    evidence = []
    plan_slides = plan.get("slides", [])
    idx = 0
    for s in build.get("slides", []):
        if "continuation_of" in s:
            claims = None  # continuation slides carry the remaining bullets of their parent
        else:
            claims = plan_slides[idx].get("bullets") if idx < len(plan_slides) else None
            idx += 1
        evidence.append({
            "page": s.get("slide"),
            "title": (s.get("title") or {}).get("text"),
            "kind": s.get("kind"),
            "claims": claims,
            "continuation_of": s.get("continuation_of"),
            "layout_used": s.get("layout_used"),
            "template_inheritance": {
                "layout_selection": s.get("layout_selection"),
                "placeholders_filled": s.get("placeholders_filled"),
                "deviations": s.get("deviations"),
            },
            "evidence": s.get("evidence", []),
            "source_pages": s.get("source_pages", []),
            "figures": s.get("figures"),
        })

    uncertainty = load(args.uncertainty) if args.uncertainty else plan.get("uncertainty")
    if uncertainty is None:
        uncertainty = []
    if isinstance(uncertainty, str):
        uncertainty = [uncertainty]
    changes = None
    if args.changes and os.path.exists(args.changes):
        changes = open(args.changes, encoding="utf-8").read()

    status_notes = args.notes or plan.get("status_notes") or ""

    result = {
        "case_id": case_id,
        "status": args.status,
        "status_notes": status_notes,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "input": {
            "case_file": args.case,
            "task": case.get("task") or case.get("instruction") or case.get("prompt"),
            "materials": case.get("materials") or case.get("inputs") or case.get("files"),
            "output_contract": contract,
        },
        "outputs": {
            "editable_presentation": {
                "pptx": os.path.relpath(pptx, args.out_dir) if pptx else None,
                "slide_count": len(build.get("slides", [])),
                "deck_plan": os.path.relpath(os.path.abspath(args.plan), args.out_dir),
            },
            "rendered_previews": {
                "pdf": os.path.relpath(pdf, args.out_dir) if pdf else None,
                "png_pages": pngs,
            },
            "reports": {
                "template_report": os.path.relpath(os.path.abspath(args.template_report), args.out_dir),
                "build_report": os.path.relpath(os.path.abspath(args.build_report), args.out_dir),
                "render_report": os.path.relpath(os.path.abspath(args.render_report), args.out_dir),
            },
        },
        "template_application": {
            "template": build.get("template"),
            "theme_fonts": build.get("theme_fonts"),
            "theme_colors": build.get("theme_colors"),
            "summary": build.get("summary"),
            "template_issues": treport.get("issues"),
        },
        "page_evidence_mapping": evidence,
        "rendering_check": {
            "ok": render.get("ok"),
            "pages": render.get("pages"),
            "issues": render.get("issues"),
            "font_substitution_suspected": render.get("font_substitution_suspected"),
            "pdf_fonts": render.get("pdf_fonts"),
        },
        "uncertainty": uncertainty,
        "change_records": changes,
        "missing_or_failed": {
            "items": [s for s in status_notes.split(";") if s.strip()] if status_notes else [],
            "note": "材料缺失、无法判断和运行失败分别说明" if args.status != "success" else "无",
        },
    }

    # make sure every contract field is present at top level, filled from known results when possible
    known = {
        "pptx": result["outputs"]["editable_presentation"]["pptx"],
        "pptxpath": result["outputs"]["editable_presentation"]["pptx"],
        "editablepresentation": result["outputs"]["editable_presentation"],
        "editabledresentation": result["outputs"]["editable_presentation"],
        "deckplan": result["outputs"]["editable_presentation"]["deck_plan"],
        "pdf": result["outputs"]["rendered_previews"]["pdf"],
        "pdfpath": result["outputs"]["rendered_previews"]["pdf"],
        "pngpages": result["outputs"]["rendered_previews"]["png_pages"],
        "renderedpreviews": result["outputs"]["rendered_previews"],
        "pageevidencemapping": result["page_evidence_mapping"],
        "evidencemapping": result["page_evidence_mapping"],
        "evidence": result["page_evidence_mapping"],
        "sourcemap": result["page_evidence_mapping"],
        "renderingcheck": result["rendering_check"],
        "rendercheck": result["rendering_check"],
        "rendering": result["rendering_check"],
        "templateapplication": result["template_application"],
        "template": result["template_application"],
        "status": result["status"],
        "uncertainty": result["uncertainty"],
        "changerecords": result["change_records"],
        "changes": result["change_records"],
        "changelog": result["change_records"],
    }
    notes_map = []
    for i, ps in enumerate(plan_slides):
        notes_map.append({"plan_slide": i + 1, "notes": ps.get("notes") or ps.get("speaker_notes")})
    known["speakernotes"] = notes_map
    known["notes"] = notes_map
    missing = []
    for f in fields:
        key = f if isinstance(f, str) else str(f)
        if key in result:
            continue
        nk = re.sub(r"[_\-]", "", key.lower())
        if nk in known and known[nk] is not None:
            result[key] = known[nk]
        else:
            result[key] = None
            missing.append(key)
    result["_contract_fields_filled_with_null"] = missing
    if missing and args.status == "success":
        result["status"] = "partial"
        result["status_notes"] = (result["status_notes"] + ";" if result["status_notes"] else "") + \
            f"output contract fields not produced by this Skill version: {missing}"

    out = os.path.join(args.out_dir, "result.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": True, "result": out, "status": result["status"], "contract_fields": fields,
                      "null_fields": missing}, ensure_ascii=False))


if __name__ == "__main__":
    main()
