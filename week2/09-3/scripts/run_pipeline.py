#!/usr/bin/env python3
"""One-shot pipeline: inspect template -> build deck -> render check -> result.json.

Usage:
  python3 run_pipeline.py --case /input/case.json --template TEMPLATE.pptx \
      --plan /app/work/deck_plan.json --work-dir /app/work --out-dir /app/output \
      --status success|partial|failed [--figures DIR] [--notes "..."] [--uncertainty FILE.json]

Keeps model requests low: the agent writes deck_plan.json once and calls this
script once; every intermediate report is kept under work-dir and referenced
from result.json.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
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
    ap.add_argument("--status", default="success")
    ap.add_argument("--notes", default="")
    ap.add_argument("--uncertainty", default=None)
    ap.add_argument("--changes", default=None)
    ap.add_argument("--deck-name", default="deck.pptx")
    args = ap.parse_args()

    os.makedirs(args.work_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)
    log = []

    treport = os.path.join(args.work_dir, "template_report.json")
    rc, t = run([os.path.join(HERE, "inspect_template.py"), "--template", args.template, "--out", treport])
    log.append({"step": "inspect_template", "rc": rc, "tail": t})

    pptx = os.path.join(args.out_dir, args.deck_name)
    breport = os.path.join(args.work_dir, "build_report.json")
    cmd = [os.path.join(HERE, "build_deck.py"), "--plan", args.plan, "--template", args.template, "--template-report", treport,
           "--out", pptx, "--report", breport]
    if args.figures:
        cmd += ["--figures", args.figures]
    rc, t = run(cmd)
    log.append({"step": "build_deck", "rc": rc, "tail": t})
    if rc != 0:
        status = "failed"
    else:
        status = args.status
        # a skipped figure means the deck is incomplete: never report success for it
        try:
            missing = [d for s in json.load(open(breport, encoding="utf-8")).get("slides", [])
                       for d in s.get("deviations", []) if "figure file not found" in d]
        except (OSError, ValueError):
            missing = []
        if missing:
            status = "partial" if status == "success" else status
            args.notes = (args.notes + ";" if args.notes else "") + "图片文件缺失：" + "; ".join(missing)

    rreport = os.path.join(args.work_dir, "render_report.json")
    rdir = os.path.join(args.out_dir, "render")
    if rc == 0:
        rc, t = run([os.path.join(HERE, "render_check.py"), "--pptx", pptx, "--out-dir", rdir, "--report", rreport, "--build-report", breport])
        log.append({"step": "render_check", "rc": rc, "tail": t})
        if rc != 0 and status == "success":
            status = "partial"
            args.notes = (args.notes + ";" if args.notes else "") + "rendering check reported issues; see render_report.json"

    cmd = [os.path.join(HERE, "make_result.py"), "--case", args.case, "--plan", args.plan, "--build-report", breport,
           "--render-report", rreport, "--template-report", treport, "--out-dir", args.out_dir,
           "--status", status, "--notes", args.notes, "--pptx", pptx]
    if args.uncertainty:
        cmd += ["--uncertainty", args.uncertainty]
    if args.changes:
        cmd += ["--changes", args.changes]
    rc, t = run(cmd)
    log.append({"step": "make_result", "rc": rc, "tail": t})
    with open(os.path.join(args.work_dir, "pipeline_log.json"), "w", encoding="utf-8") as fh:
        json.dump(log, fh, ensure_ascii=False, indent=2)
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
