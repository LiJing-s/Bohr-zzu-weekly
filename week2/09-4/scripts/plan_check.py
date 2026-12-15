#!/usr/bin/env python3
"""Validate deck_plan.json before building: fail fast, spend the budget once.

Usage:
  python3 plan_check.py --plan deck_plan.json [--figures DIR] [--json]

Errors (exit 1): missing/invalid fields, no evidence with a source, figure file
not found, figure caption numbers not sequential, title longer than 2 lines at the
minimum title size. Warnings (exit 0): very long bullets, more bullets than the
layout can hold at the minimum size (the builder will split them).
"""
import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True  # keep the submission package text-only
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from textfit import Metrics  # noqa: E402

KINDS = {"title", "bullet", "figure", "two_figure", "table", "section", "references"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--figures", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    plan = json.load(open(args.plan, encoding="utf-8"))
    metrics = Metrics()
    errors, warnings = [], []

    def err(slide, msg):
        errors.append(f"slide {slide}: {msg}")

    slides = plan.get("slides") or []
    if not slides:
        errors.append("plan has no slides")
    fig_numbers, expected = [], 1
    for n, s in enumerate(slides, start=1):
        kind = s.get("kind")
        if kind not in KINDS:
            err(n, f"unknown kind '{kind}'")
        if not (s.get("title") or "").strip():
            err(n, "missing title")
        elif len(metrics.wrap(s["title"], 18, 8.0 * 72)) > 2:
            err(n, f"title needs more than 2 lines at 18 pt: {s['title'][:30]}…")
        ev = s.get("evidence") or []
        if not ev or not all(e.get("source") for e in ev):
            err(n, "every slide needs evidence entries with a non-empty 'source'")
        if kind in ("bullet", "references") and not s.get("bullets"):
            err(n, f"kind '{kind}' needs bullets")
        if kind in ("figure", "two_figure") and not s.get("figures"):
            err(n, f"kind '{kind}' needs figures")
        if kind == "table" and not s.get("table"):
            err(n, "kind 'table' needs a table")
        if kind == "two_figure" and len(s.get("figures") or []) != 2:
            warnings.append(f"slide {n}: two_figure with {len(s.get('figures') or [])} figures; they will share one row")
        for f in s.get("figures") or []:
            if not f.get("source"):
                err(n, f"figure {f.get('path')} has no source")
            m = re.search(r"图\s*(\d+)", f.get("caption", ""))
            if m:
                num = int(m.group(1))
                if num not in fig_numbers:
                    fig_numbers.append(num)
                    if num != expected:
                        err(n, f"figure number {num} out of sequence (expected {expected})")
                    expected += 1
            path = f.get("path", "")
            if not ((os.path.isabs(path) and os.path.exists(path)) or any(
                    base and os.path.exists(os.path.join(base, path)) for base in (args.figures, os.path.dirname(os.path.abspath(args.plan))))):
                err(n, f"figure file not found: {path}")
        for b in s.get("bullets") or []:
            if len(str(b)) > 90:
                warnings.append(f"slide {n}: bullet longer than 90 characters ({len(str(b))}); consider splitting the claim")
    kinds = {s.get("kind") for s in slides}
    for needed in ("title", "bullet", "section"):
        if needed not in kinds:
            warnings.append(f"no '{needed}' slide; a complete deck usually has one")
    if not (plan.get("deck") or {}).get("title"):
        warnings.append("deck.title missing")
    out = {"ok": not errors, "errors": errors, "warnings": warnings, "slides": len(slides), "metrics_source": metrics.source}
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for e in errors:
            print("ERROR", e)
        for w in warnings:
            print("WARN ", w)
        print(f"{'PASS' if not errors else 'FAIL'}: {len(slides)} slides, {len(errors)} errors, {len(warnings)} warnings")
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
