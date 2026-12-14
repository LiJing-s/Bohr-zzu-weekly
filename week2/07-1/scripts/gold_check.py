#!/usr/bin/env python3
"""Evaluate independent page-level gold criteria against a real deck."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pptx import Presentation

from auditlib import audit_gold_standard
from decklib import read_json, write_json


class LocalChecks:
    def __init__(self, items=None):
        self.items = list(items or [])

    def add(self, name, status, detail, **extra):
        item = {"name": name, "status": status, "detail": detail}
        item.update(extra)
        self.items.append(item)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--evidence-map", required=True)
    parser.add_argument("--gold-standard", required=True)
    parser.add_argument("--export-check", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    export = read_json(args.export_check)
    checks = LocalChecks([item for item in export.get("checks", []) if item.get("name") != "gold_standard"])
    plan = read_json(args.plan)
    audit_gold_standard(args.gold_standard, plan, Presentation(args.deck), args.evidence_map, checks)
    gold_items = [item for item in checks.items if item["name"] == "gold_standard"]
    status = gold_items[-1]["status"] if gold_items else "fail"
    overall = "pass" if status == "pass" and export.get("overall_status") == "pass" else "fail"
    report = {
        "case_id": plan.get("case_id"),
        "version": plan.get("version"),
        "overall_status": overall,
        "gold_standard_status": status,
        "export_check": str(Path(args.export_check).resolve()),
        "checks": gold_items,
    }
    write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if overall == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
