#!/usr/bin/env python3
"""Author-side comparison: the same deck plan built the *naive* way vs. with this Skill.

The naive build is what a template-unaware agent typically does: blank layout, free
text boxes with an explicit font, pictures stretched to a fixed box, no captions, no
page numbers. Both decks are then checked with verify_deck.py so the difference is a
table of checks, not an opinion.

Usage:
  python3 baseline_compare.py --plan deck_plan.json --template TEMPLATE.pptx \
      --contract template_contract.json --figures DIR --out-dir compare \
      [--skill-deck deck.pptx]

Output: compare/baseline.pptx, compare/baseline_verify.json, compare/compare.md
This is an author self-test on example data; it is NOT a platform score.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def build_naive(plan, template, figures_dir, out):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation(template)
    lst = prs.slides._sldIdLst
    for sld in list(lst):
        prs.part.drop_rel(sld.rId)
        lst.remove(sld)
    blank = next((l for m in prs.slide_masters for l in m.slide_layouts if l.name.lower() == "blank"), prs.slide_layouts[6])
    for spec in plan.get("slides", []):
        s = prs.slides.add_slide(blank)
        tb = s.shapes.add_textbox(Inches(0.5), Inches(0.4), Inches(9), Inches(1))
        tb.text_frame.text = spec.get("title", "")
        for p in tb.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(32)
                r.font.name = "Arial"
        body = s.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(6), Inches(5))
        tf = body.text_frame
        for i, b in enumerate(spec.get("bullets") or []):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.text = b
            for r in para.runs:
                r.font.size = Pt(10)
                r.font.name = "Arial"
        for f in spec.get("figures") or []:
            path = f.get("path", "")
            for base in (figures_dir, os.getcwd()):
                if base and os.path.exists(os.path.join(base, path)):
                    path = os.path.join(base, path)
                    break
            if os.path.exists(path):
                s.shapes.add_picture(path, Inches(6.6), Inches(1.5), Inches(3), Inches(2.2))  # fixed box: stretched
    prs.save(out)


def run_verify(pptx, contract, plan, report):
    r = subprocess.run([sys.executable, os.path.join(HERE, "verify_deck.py"), "--pptx", pptx, "--contract", contract,
                        "--plan", plan, "--report", report], capture_output=True, text=True)
    try:
        return json.load(open(report, encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "issues": [{"detail": r.stderr[-300:]}], "per_slide": [], "summary": {}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--contract", required=True)
    ap.add_argument("--figures", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--skill-deck", default=None, help="deck built by build_deck.py; built here when omitted")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    naive = os.path.join(args.out_dir, "baseline.pptx")
    build_naive(json.load(open(args.plan, encoding="utf-8")), args.template, args.figures, naive)
    skill = args.skill_deck
    if not skill:
        skill = os.path.join(args.out_dir, "skill.pptx")
        subprocess.run([sys.executable, os.path.join(HERE, "build_deck.py"), "--plan", args.plan, "--template", args.template,
                        "--contract", args.contract, "--out", skill, "--report", os.path.join(args.out_dir, "skill_build.json"),
                        "--figures", args.figures], check=True, capture_output=True)
    b = run_verify(naive, args.contract, args.plan, os.path.join(args.out_dir, "baseline_verify.json"))
    k = run_verify(skill, args.contract, args.plan, os.path.join(args.out_dir, "skill_verify.json"))

    def count(rep, prefix):
        return sum(1 for i in rep["issues"] if i["check"].startswith(prefix))
    rows = [
        ("通过全部检查", "是" if k["ok"] else "否", "是" if b["ok"] else "否"),
        ("标题在版式占位符中（继承）", f"{k['summary'].get('title_inherited', 0)}/{k['summary'].get('slides', 0)}", f"{b['summary'].get('title_inherited', 0)}/{b['summary'].get('slides', 0)}"),
        ("正文字号 ≥ 12 pt（占位符内）", f"{count(k, 'D.body') } 处违规", f"{count(b, 'D.body')} 处违规"),
        ("图片保持比例", f"{k['summary'].get('aspect_ok', 0)}/{k['summary'].get('pictures', 0)}", f"{b['summary'].get('aspect_ok', 0)}/{b['summary'].get('pictures', 0)}"),
        ("图片带来源图注", f"{count(k, 'F.caption')} 页缺失", f"{count(b, 'F.caption')} 页缺失"),
        ("页码", f"{count(k, 'I.')} 页缺失", f"{count(b, 'I.')} 页缺失"),
        ("标题/正文进入占位符（J）", f"{count(k, 'J.')} 页违规", f"{count(b, 'J.')} 页违规"),
        ("问题总数", str(len(k["issues"])), str(len(b["issues"]))),
    ]
    lines = ["# 对照：直接贴入默认版式 vs 本 Skill（作者自测示例，非平台评分）", "",
             "| 检查项 | 本 Skill | 直接贴入 |", "|-|-|-|"] + [f"| {a} | {c} | {d} |" for a, c, d in rows]
    open(os.path.join(args.out_dir, "compare.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    json.dump({"skill": k["summary"], "naive": b["summary"], "skill_issues": len(k["issues"]), "naive_issues": len(b["issues"])},
              open(os.path.join(args.out_dir, "compare.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
