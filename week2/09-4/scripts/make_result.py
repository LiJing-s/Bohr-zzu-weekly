#!/usr/bin/env python3
"""Assemble result.json for one case from the run's reports.

Usage:
  python3 make_result.py --case /input/case.json --plan deck_plan.json --contract template_contract.json \
      --build-report build_report.json --verify-report verify_report.json --render-report render_report.json \
      --out-dir /app/output --status success|partial|failed [--notes "..."] [--uncertainty FILE] [--changes FILE]

Every field of the case's output contract is present at the top level: filled from the
run when the field is recognised, otherwise null and listed in
`_contract_fields_filled_with_null` (and the status is lowered to `partial`).
"""
import argparse
import datetime
import glob
import json
import os
import re


def load(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def find_key(obj, names):
    wanted = {re.sub(r"[_\-]", "", n.lower()) for n in names}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if re.sub(r"[_\-]", "", k.lower()) in wanted:
                yield k, v
        for v in obj.values():
            yield from find_key(v, names)
    elif isinstance(obj, list):
        for v in obj:
            yield from find_key(v, names)


def contract_fields(contract):
    if contract is None:
        return []
    if isinstance(contract, str):
        return [contract]
    if isinstance(contract, list):
        out = []
        for c in contract:
            out.extend([c] if isinstance(c, str) else contract_fields(c))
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
                            out.append(next((str(c[k]) for k in ("name", "field", "key", "id") if k in c), ""))
                    return [o for o in out if o]
        return list(contract.keys())
    return []


def rel(path, base):
    try:
        return os.path.relpath(path, base)
    except ValueError:
        return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--contract", required=True)
    ap.add_argument("--build-report", required=True)
    ap.add_argument("--verify-report", required=True)
    ap.add_argument("--render-report", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--pptx", default=None)
    ap.add_argument("--status", choices=["success", "partial", "failed"], required=True)
    ap.add_argument("--notes", default="")
    ap.add_argument("--uncertainty", default=None)
    ap.add_argument("--changes", default=None)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)

    case = load(args.case) or {}
    plan = load(args.plan) or {}
    contract = load(args.contract) or {}
    build = load(args.build_report) or {}
    verify = load(args.verify_report) or {}
    render = load(args.render_report) or {}
    plan_slides = plan.get("slides", [])

    case_id = next((str(v) for _, v in find_key(case, ["case_id", "caseId", "id"]) if isinstance(v, (str, int))), None)
    contract_spec = next((v for _, v in find_key(case, ["output_contract", "outputContract", "outputs", "deliverables"])), None)
    fields = contract_fields(contract_spec)

    pptx = args.pptx or (max(glob.glob(os.path.join(args.out_dir, "**", "*.pptx"), recursive=True), key=os.path.getmtime, default=None))
    pdf = render.get("pdf")
    pngs = render.get("png_pages") or []

    mapping, idx = [], 0
    for s in build.get("slides", []):
        ps = plan_slides[min(idx, len(plan_slides) - 1)] if plan_slides else {}
        if "continuation_of" not in s and not s.get("figures_moved_to_own_slide"):
            idx += 1
        mapping.append({
            "page": s.get("slide"), "title": (s.get("title") or {}).get("text"), "kind": s.get("kind"),
            "continuation_of": s.get("continuation_of"), "figures_moved": s.get("figures_moved_to_own_slide"),
            "claims": ps.get("bullets") if "continuation_of" not in s else None,
            "evidence": s.get("evidence", []), "source_pages": s.get("source_pages", []),
            "layout_used": s.get("layout_used"), "layout_selection": s.get("layout_selection"),
            "title_inherited": (s.get("title") or {}).get("inherited"), "title_size_pt": (s.get("title") or {}).get("size_pt"),
            "body": s.get("body"), "figures": s.get("figures"), "deviations": s.get("deviations"),
        })

    uncertainty = load(args.uncertainty) if args.uncertainty else plan.get("uncertainty")
    if isinstance(uncertainty, str):
        uncertainty = [uncertainty]
    uncertainty = uncertainty or []
    changes = open(args.changes, encoding="utf-8").read() if args.changes and os.path.exists(args.changes) else None

    status = args.status
    notes = args.notes or plan.get("status_notes") or ""
    issues = verify.get("issues") or []
    if status == "success" and (issues or render.get("issues")):
        status = "partial"
        notes = ";".join(x for x in [notes, "核对器或渲染检查报告了问题，见 layout_checks / rendering_check"] if x)

    result = {
        "case_id": case_id,
        "status": status,
        "status_notes": notes,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "input": {"case_file": args.case, "task": case.get("task") or case.get("instruction"),
                  "materials": case.get("materials") or case.get("inputs") or case.get("files"),
                  "output_contract": contract_spec},
        "outputs": {
            "pptx": rel(pptx, args.out_dir) if pptx else None,
            "pdf": rel(pdf, args.out_dir) if pdf else None,
            "png_pages": pngs,
            "deck_plan": rel(os.path.abspath(args.plan), args.out_dir),
            "page_checklist": rel(os.path.join(args.out_dir, "checklist.md"), args.out_dir) if os.path.exists(os.path.join(args.out_dir, "checklist.md")) else None,
            "editable_presentation": {"pptx": rel(pptx, args.out_dir) if pptx else None, "slide_count": len(build.get("slides", []))},
            "rendered_previews": {"pdf": rel(pdf, args.out_dir) if pdf else None, "png_pages": pngs},
        },
        "template_application": {
            "template": build.get("template"), "theme_fonts": build.get("theme_fonts"), "theme_colors": build.get("theme_colors"),
            "text_metrics": build.get("metrics"), "build_summary": build.get("summary"),
            "layout_checks": {"ok": verify.get("ok"), "issue_count": verify.get("issue_count"), "summary": verify.get("summary"), "issues": issues},
            "template_issues": contract.get("issues"),
        },
        "page_evidence_mapping": mapping,
        "rendering_check": {k: render.get(k) for k in ("ok", "pages", "issues", "font_check", "font_substitution_suspected", "notes_pages")},
        "uncertainty": uncertainty,
        "change_records": changes,
        "missing_or_failed": {"items": [x for x in notes.split(";") if x.strip()] if notes else [], "note": "材料缺失、无法判断和运行失败分别说明" if status != "success" else "无"},
    }
    known = {
        "pptx": result["outputs"]["pptx"], "pdf": result["outputs"]["pdf"], "pngpages": pngs,
        "editablepresentation": result["outputs"]["editable_presentation"], "renderedpreviews": result["outputs"]["rendered_previews"],
        "pageevidencemapping": mapping, "evidencemapping": mapping, "evidence": mapping, "sourcemap": mapping,
        "renderingcheck": result["rendering_check"], "rendercheck": result["rendering_check"], "rendering": result["rendering_check"],
        "templateapplication": result["template_application"], "templateapplicationrecord": result["template_application"],
        "status": status, "uncertainty": uncertainty, "changerecords": changes, "changes": changes, "changelog": changes,
        "notes": [{"page": m["page"], "notes": plan_slides[i].get("notes")} for i, m in enumerate(mapping) if i < len(plan_slides)] or None,
    }
    null_fields = []
    for f in fields:
        key = str(f)
        if key in result:
            continue
        nk = re.sub(r"[_\-]", "", key.lower())
        if nk in known and known[nk] is not None:
            result[key] = known[nk]
        else:
            result[key] = None
            null_fields.append(key)
    result["_contract_fields_filled_with_null"] = null_fields
    if null_fields and result["status"] == "success":
        result["status"] = "partial"
        result["status_notes"] = (result["status_notes"] + ";" if result["status_notes"] else "") + f"输出契约字段未能由本 Skill 产生：{null_fields}"
    out = os.path.join(args.out_dir, "result.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": True, "result": out, "status": result["status"], "contract_fields": fields, "null_fields": null_fields}, ensure_ascii=False))


if __name__ == "__main__":
    main()
