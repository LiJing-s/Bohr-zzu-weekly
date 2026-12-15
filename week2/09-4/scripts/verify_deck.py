#!/usr/bin/env python3
"""Verify a built deck against the template contract and the deck plan, page by page.

This runs *independently of the builder*: it reads the pptx, the contract and the plan,
and re-derives every check from the files. Output: verify_report.json (machine) and
checklist.md (page-level checklist a reviewer can rerun).

Usage:
  python3 verify_deck.py --pptx deck.pptx --contract template_contract.json --plan deck_plan.json \
      --report verify_report.json --checklist checklist.md [--build-report build_report.json]

Checks
  A. every slide uses a layout that exists in the template contract;
  B. every placeholder on a slide maps to a placeholder of its layout (idx + type);
  C. placeholder text carries no explicit font name / colour (inheritance is real);
  D. title >= 18 pt, body >= 12 pt (explicit sizes only; inherited sizes are accepted);
  E. all shapes inside the slide; non-placeholder shapes do not overlap the title area
     (except page numbers);
  F. pictures keep their aspect ratio; pictures on one slide share the same height;
     each picture has a caption with a source below it;
  G. body text fits its placeholder (measured with the theme fonts);
  H. every plan slide has evidence with a source; figure numbers are sequential;
  I. non-title slides carry a page number;
  J. when the layout provides title/body placeholders, the slide's title and bullets are in them.
"""
import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True  # keep the submission package text-only
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textfit import Metrics, LINE_SPACING, PARA_SPACE_EM  # noqa: E402

try:
    from pptx import Presentation
    from pptx.util import Emu
except ImportError:  # pragma: no cover
    sys.stderr.write("python-pptx is required: pip install python-pptx\n")
    raise

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
TYPE_NAMES = {
    "title": {"TITLE", "CENTER_TITLE", "VERTICAL_TITLE"}, "body": {"BODY", "OBJECT", "VERTICAL_BODY"},
    "subtitle": {"SUBTITLE"}, "slide_number": {"SLIDE_NUMBER"}, "footer": {"FOOTER"}, "date": {"DATE"},
    "picture": {"PICTURE"}, "table": {"TABLE"}, "chart": {"CHART"}, "media": {"MEDIA"},
}


def inch(v):
    return None if v is None else Emu(v).inches


def explicit_overrides(shape):
    """Explicit latin/ea typefaces or solid fills set on runs of a placeholder (should be none)."""
    overrides = []
    for rpr in shape._element.iter(f"{{{NS_A}}}rPr"):
        for tag in ("latin", "ea"):
            node = rpr.find(f"{{{NS_A}}}{tag}")
            if node is not None and node.get("typeface"):
                overrides.append(f"{tag}={node.get('typeface')}")
        if rpr.find(f"{{{NS_A}}}solidFill") is not None:
            overrides.append("solidFill")
    return overrides


def run_sizes(shape):
    """Explicit sizes set at run level (a:rPr) or paragraph-default level (a:pPr/a:defRPr)."""
    sizes = set()
    for tag in ("rPr", "defRPr"):
        for rpr in shape._element.iter(f"{{{NS_A}}}{tag}"):
            if rpr.get("sz"):
                sizes.add(int(rpr.get("sz")) / 100)
    return sizes


def overlaps(a, b, tol=0.02):
    return not (a[0] + a[2] <= b[0] + tol or b[0] + b[2] <= a[0] + tol or a[1] + a[3] <= b[1] + tol or b[1] + b[3] <= a[1] + tol)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pptx", required=True)
    ap.add_argument("--contract", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--checklist", default=None)
    ap.add_argument("--build-report", default=None)
    ap.add_argument("--min-body-pt", type=int, default=12)
    ap.add_argument("--min-title-pt", type=int, default=18)
    args = ap.parse_args()

    prs = Presentation(args.pptx)
    contract = json.load(open(args.contract, encoding="utf-8"))
    plan = json.load(open(args.plan, encoding="utf-8"))
    build = json.load(open(args.build_report, encoding="utf-8")) if args.build_report and os.path.exists(args.build_report) else None
    fonts = contract["masters"][0]["theme"]["fonts"]
    metrics = Metrics(fonts.get("minor_latin"), fonts.get("minor_ea") or fonts.get("minor_ea_cjk"))
    layouts = {l["name"]: l for m in contract["masters"] for l in m["layouts"]}
    sw, sh = contract["slide_width_in"], contract["slide_height_in"]
    issues, rows = [], []
    plan_slides = plan.get("slides", [])
    plan_idx = 0
    fig_numbers = []

    def issue(slide_no, check, detail):
        issues.append({"slide": slide_no, "check": check, "detail": detail})

    for i, slide in enumerate(prs.slides, start=1):
        lname = slide.slide_layout.name
        layout = layouts.get(lname)
        row = {"slide": i, "layout": lname, "title": None, "title_inherited": None, "title_pt": None, "body_fit": None,
               "body_pt": None, "pictures": 0, "aspect_ok": None, "equal_height": None, "captions": None,
               "evidence": None, "page_number": None, "issues": 0}
        # A
        if layout is None:
            issue(i, "A.layout_in_contract", f"layout '{lname}' not found in template contract")
        # map to the plan slide (continuation / figure-moved slides keep the parent's evidence)
        if build and i - 1 < len(build["slides"]):
            b = build["slides"][i - 1]
            if "continuation_of" not in b and not b.get("figures_moved_to_own_slide"):
                plan_idx = min(plan_idx + 1, len(plan_slides))
            ps = plan_slides[min(plan_idx, len(plan_slides)) - 1] if plan_slides else {}
        else:
            ps = plan_slides[min(i, len(plan_slides)) - 1] if plan_slides else {}
        title_rect = None
        if layout:
            t = next((p for p in layout["placeholders"] if p["type"] == "title"), None)
            if t and t["width_in"]:
                title_rect = [t["left_in"], t["top_in"], t["width_in"], t["height_in"]]
        pics = []
        for shp in slide.shapes:
            geo = [inch(shp.left), inch(shp.top), inch(shp.width), inch(shp.height)]
            if any(v is None for v in geo):
                issue(i, "E.geometry", f"shape {shp.name} has no explicit geometry")
                continue
            # E. inside slide
            if geo[0] < -0.02 or geo[1] < -0.02 or geo[0] + geo[2] > sw + 0.02 or geo[1] + geo[3] > sh + 0.02:
                issue(i, "E.inside_slide", f"shape {shp.name} exceeds slide bounds: {['%.2f' % g for g in geo]}")
            if shp.is_placeholder and layout:
                idx = shp.placeholder_format.idx
                lp = next((p for p in layout["placeholders"] if p["idx"] == idx), None)
                # B
                if lp is None:
                    issue(i, "B.placeholder_link", f"placeholder idx {idx} not in layout '{lname}'")
                elif getattr(shp.placeholder_format.type, "name", "") not in TYPE_NAMES.get(lp["type"], set()):
                    issue(i, "B.placeholder_type", f"placeholder idx {idx} type {shp.placeholder_format.type} vs layout {lp['type']}")
                # C
                if shp.has_text_frame and shp.text_frame.text.strip():
                    ov = explicit_overrides(shp)
                    if ov:
                        issue(i, "C.inheritance", f"placeholder idx {idx} overrides inherited formatting: {sorted(set(ov))}")
                # D + G for text placeholders
                if shp.has_text_frame and shp.text_frame.text.strip():
                    sizes = run_sizes(shp)
                    type_name = getattr(shp.placeholder_format.type, "name", "")
                    is_title = type_name in ("TITLE", "CENTER_TITLE")
                    if type_name in ("SLIDE_NUMBER", "FOOTER", "DATE", "SUBTITLE"):
                        continue  # accessory placeholders: not body text
                    if is_title:
                        row["title"] = shp.text_frame.text
                        row["title_inherited"] = not explicit_overrides(shp)
                        row["title_pt"] = max(sizes) if sizes else "inherited"
                        if sizes and min(sizes) < args.min_title_pt:
                            issue(i, "D.title_size", f"title {min(sizes)} pt < {args.min_title_pt}")
                    else:
                        para_texts = [p.text for p in shp.text_frame.paragraphs if p.text.strip()]
                        size = max(sizes) if sizes else (lp.get("inherited_size_pt") or 20)
                        need = metrics.block_height_pt(para_texts, size, geo[2]) / 72
                        row["body_fit"] = need <= geo[3] + 0.02
                        row["body_pt"] = max(sizes) if sizes else f"inherited({size})"
                        if sizes and min(sizes) < args.min_body_pt:
                            issue(i, "D.body_size", f"body {min(sizes)} pt < {args.min_body_pt}")
                        if not row["body_fit"]:
                            issue(i, "G.body_fit", f"body text needs {need:.2f} in, placeholder is {geo[3]:.2f} in")
            elif shp.shape_type == 13:
                pics.append((shp, geo))
            else:
                # E. accessory shapes must stay out of the title area
                text = shp.text_frame.text if shp.has_text_frame else ""
                is_page_number = bool(re.fullmatch(r"\s*\d+\s*", text or ""))
                if title_rect and not is_page_number and overlaps(geo, title_rect):
                    issue(i, "E.title_overlap", f"shape {shp.name} overlaps the title area")
        # J. content must live in the layout's placeholders when the layout provides them
        if layout:
            has_title_ph = any(p["type"] == "title" for p in layout["placeholders"])
            filled_title = any(shp.is_placeholder and getattr(shp.placeholder_format.type, "name", "") in ("TITLE", "CENTER_TITLE")
                               and shp.has_text_frame and shp.text_frame.text.strip() for shp in slide.shapes)
            if has_title_ph and not filled_title and ps.get("title"):
                issue(i, "J.title_placeholder", "layout provides a title placeholder but the slide title is not in it")
            has_body_ph = any(p["type"] == "body" for p in layout["placeholders"])
            filled_body = any(shp.is_placeholder and getattr(shp.placeholder_format.type, "name", "") in ("BODY", "OBJECT")
                              and shp.has_text_frame and shp.text_frame.text.strip() for shp in slide.shapes)
            if ps.get("bullets") and has_body_ph and not filled_body:
                issue(i, "J.body_placeholder", "layout provides a body placeholder but the bullets are not in it")
        # F. pictures
        row["pictures"] = len(pics)
        if pics:
            ratios, heights, caps = [], [], 0
            for shp, geo in pics:
                px_w, px_h = shp.image.size
                ratios.append(abs((geo[3] / geo[2]) / (px_h / px_w) - 1))
                heights.append(geo[3])
                below = [s for s in slide.shapes if s.has_text_frame and "来源" in s.text_frame.text
                         and inch(s.top) >= geo[1] + geo[3] - 0.05 and inch(s.left) >= geo[0] - 0.2 and inch(s.left) <= geo[0] + geo[2]]
                caps += int(bool(below))
                m = re.search(r"图\s*(\d+)", " ".join(s.text_frame.text for s in below))
                if m:
                    fig_numbers.append(int(m.group(1)))
            row["aspect_ok"] = all(r < 0.01 for r in ratios)
            row["pictures_aspect_ok"] = sum(1 for r in ratios if r < 0.01)
            row["equal_height"] = (max(heights) - min(heights)) < 0.01 if len(heights) > 1 else None
            row["captions"] = f"{caps}/{len(pics)}"
            if not row["aspect_ok"]:
                issue(i, "F.aspect", "picture aspect ratio deviates from the source image")
            if row["equal_height"] is False:
                issue(i, "F.equal_height", "pictures on one slide have different heights")
            if caps < len(pics):
                issue(i, "F.caption", f"{len(pics) - caps} picture(s) without a caption that carries a source")
        # H. evidence
        ev = ps.get("evidence") or []
        row["evidence"] = f"{sum(1 for e in ev if e.get('source'))}/{len(ev)}"
        if not ev or not all(e.get("source") for e in ev):
            issue(i, "H.evidence", "plan slide lacks evidence entries with a source")
        if pics and not any("source" in (f.get("source") or "") or f.get("source") for f in ps.get("figures", [])):
            issue(i, "H.figure_source", "figures on this slide have no source in the plan")
        # I. page number
        if ps.get("kind") != "title":
            has_num = any(shp.is_placeholder and getattr(shp.placeholder_format.type, "name", "") == "SLIDE_NUMBER" for shp in slide.shapes) \
                or any(shp.has_text_frame and re.fullmatch(r"\s*\d+\s*", shp.text_frame.text or "") for shp in slide.shapes)
            row["page_number"] = bool(has_num)
            if not has_num:
                issue(i, "I.page_number", "no page number on a non-title slide")
        row["issues"] = sum(1 for x in issues if x["slide"] == i)
        rows.append(row)

    # first appearances must be 1, 2, 3, ...; a figure may be shown again under its own number
    first_seen, expected, ok = [], 1, True
    for n in fig_numbers:
        if n not in first_seen:
            first_seen.append(n)
            if n != expected:
                ok = False
            expected += 1
    if not ok:
        issues.append({"slide": None, "check": "H.figure_numbering", "detail": f"first appearances of figure numbers are not sequential: {fig_numbers}"})
    rep = {"pptx": args.pptx, "ok": not issues, "metrics_source": metrics.source, "issue_count": len(issues),
           "issues": issues, "per_slide": rows,
           "summary": {"slides": len(rows), "title_inherited": sum(1 for r in rows if r["title_inherited"]),
                       "body_fit": sum(1 for r in rows if r["body_fit"]), "pictures": sum(r["pictures"] for r in rows),
                       "aspect_ok": sum(r.get("pictures_aspect_ok", 0) for r in rows), "equal_height": sum(1 for r in rows if r["equal_height"])}}
    json.dump(rep, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if args.checklist:
        lines = ["# 页级核对单（verify_deck.py 生成，可复跑）", "",
                 "| 页 | 版式 | 标题继承 | 标题字号 | 正文放得下 | 正文字号 | 图片（比例/等高/图注） | 证据 | 页码 | 问题 |",
                 "|-|-|-|-|-|-|-|-|-|-|"]
        for r in rows:
            pic = f"{r['pictures']}" + (f"（{'✓' if r['aspect_ok'] else '✗'}/{'✓' if r['equal_height'] else ('–' if r['equal_height'] is None else '✗')}/{r['captions']}）" if r["pictures"] else "")
            lines.append(f"| {r['slide']} | {r['layout']} | {'✓' if r['title_inherited'] else '✗'} | {r['title_pt']} | "
                         f"{'–' if r['body_fit'] is None else ('✓' if r['body_fit'] else '✗')} | {r['body_pt'] or '–'} | {pic} | "
                         f"{r['evidence'] or '–'} | {'–' if r['page_number'] is None else ('✓' if r['page_number'] else '✗')} | {r['issues']} |")
        lines += ["", f"问题总数：{len(issues)}"]
        for it in issues:
            lines.append(f"- 第 {it['slide']} 页 [{it['check']}] {it['detail']}")
        open(args.checklist, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(json.dumps({"ok": rep["ok"], "issues": len(issues), **rep["summary"]}, ensure_ascii=False))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
