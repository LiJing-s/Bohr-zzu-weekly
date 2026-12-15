#!/usr/bin/env python3
"""One command for the whole case: plan check -> template contract -> build -> verify -> render -> result.

Usage:
  python3 run_pipeline.py --case /input/case.json --template TEMPLATE.pptx \
      --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output \
      [--figures DIR] [--notes "..."] [--uncertainty FILE.json] [--changes FILE.md] [--deck-name deck.pptx]

Exit code 0 = success, 1 = partial, 2 = failed. The status is never `success` when the
verifier or the render check reported a problem or a figure was missing.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, *a):
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *map(str, a)], capture_output=True, text=True)
    tail = (r.stdout + r.stderr).strip()[-1500:]
    print(tail)
    return r.returncode, tail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--figures", default=None)
    ap.add_argument("--notes", default="")
    ap.add_argument("--uncertainty", default=None)
    ap.add_argument("--changes", default=None)
    ap.add_argument("--deck-name", default="deck.pptx")
    args = ap.parse_args()
    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)
    log, status, notes = [], "success", args.notes

    def record(step, rc, tail):
        log.append({"step": step, "returncode": rc, "tail": tail})

    # 1. plan check (fail fast)
    cmd = ["plan_check.py", "--plan", args.plan, "--json"]
    if args.figures:
        cmd += ["--figures", args.figures]
    rc, tail = run(*cmd)
    record("plan_check", rc, tail)
    try:
        pc = json.loads(tail)
    except ValueError:
        pc = {}
    json.dump(pc, open(os.path.join(args.work_dir, "plan_check.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    missing_figs = [e for e in pc.get("errors", []) if "figure file not found" in e]
    other_errs = [e for e in pc.get("errors", []) if e not in missing_figs]
    if other_errs:
        status, notes = "failed", ";".join(x for x in [notes, "页级计划字段或证据不完整（plan_check 失败）：见 work/plan_check.json"] if x)
    elif missing_figs:
        # missing material, not a broken plan: build without the figures and say so
        status = "partial"
        notes = ";".join(x for x in [notes, "材料缺失：图片文件未找到 " + ";".join(missing_figs)] if x)

    contract = os.path.join(args.work_dir, "template_contract.json")
    pptx = os.path.join(args.out_dir, args.deck_name)
    build_rep = os.path.join(args.work_dir, "build_report.json")
    verify_rep = os.path.join(args.work_dir, "verify_report.json")
    render_rep = os.path.join(args.work_dir, "render_report.json")
    checklist = os.path.join(args.out_dir, "checklist.md")

    # 2. template contract
    if status != "failed":
        rc, tail = run("template_contract.py", "--template", args.template, "--out", contract)
        record("template_contract", rc, tail)
        if rc != 0:
            status, notes = "failed", ";".join(x for x in [notes, "模板没有可用版式（template_contract）"] if x)

    # 3. build
    if status != "failed":
        cmd = ["build_deck.py", "--plan", args.plan, "--template", args.template, "--contract", contract, "--out", pptx, "--report", build_rep]
        if args.figures:
            cmd += ["--figures", args.figures]
        rc, tail = run(*cmd)
        record("build_deck", rc, tail)
        if rc != 0:
            status, notes = "failed", ";".join(x for x in [notes, "构建失败：见 work/pipeline_log.json"] if x)
        else:
            try:
                missing = [d for s in json.load(open(build_rep, encoding="utf-8")).get("slides", []) for d in s.get("deviations", []) if "figure file not found" in d]
            except (OSError, ValueError):
                missing = []
            if missing:
                status = "partial" if status == "success" else status
                notes = ";".join(x for x in [notes, "图片文件缺失：" + ";".join(missing)] if x)

    # 4. verify against contract + plan
    if status != "failed":
        rc, tail = run("verify_deck.py", "--pptx", pptx, "--contract", contract, "--plan", args.plan, "--report", verify_rep,
                       "--checklist", checklist, "--build-report", build_rep)
        record("verify_deck", rc, tail)
        if rc != 0:
            status = "partial" if status == "success" else status
            notes = ";".join(x for x in [notes, "页级核对发现问题：见 output/checklist.md"] if x)

    # 5. render + check
    if status != "failed":
        rc, tail = run("render_check.py", "--pptx", pptx, "--out-dir", os.path.join(args.out_dir, "render"), "--report", render_rep, "--contract", contract)
        record("render_check", rc, tail)
        if rc != 0:
            status = "partial" if status == "success" else status
            notes = ";".join(x for x in [notes, "渲染核对发现问题：见 result.json.rendering_check"] if x)

    # 6. result.json (always written, even for a failed build)
    for p in (build_rep, verify_rep, render_rep, contract):
        if not os.path.exists(p):
            json.dump({}, open(p, "w", encoding="utf-8"))
    cmd = ["make_result.py", "--case", args.case, "--plan", args.plan, "--contract", contract, "--build-report", build_rep,
           "--verify-report", verify_rep, "--render-report", render_rep, "--out-dir", args.out_dir, "--status", status,
           "--notes", notes, "--pptx", pptx]
    if args.uncertainty:
        cmd += ["--uncertainty", args.uncertainty]
    if args.changes:
        cmd += ["--changes", args.changes]
    rc, tail = run(*cmd)
    record("make_result", rc, tail)
    try:
        final = json.load(open(os.path.join(args.out_dir, "result.json"), encoding="utf-8")).get("status", status)
    except (OSError, ValueError):
        final = status
    json.dump(log, open(os.path.join(args.work_dir, "pipeline_log.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"status": final, "out_dir": args.out_dir}, ensure_ascii=False))
    return {"success": 0, "partial": 1, "failed": 2}[final]


if __name__ == "__main__":
    sys.exit(main())
