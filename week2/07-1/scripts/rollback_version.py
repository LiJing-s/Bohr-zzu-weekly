#!/usr/bin/env python3
"""Restore a complete previous deck version and verify the rollback exactly.

Full-file restoration avoids partial OOXML merges. After rollback, intended edits
can be reapplied as a new version with a fresh page diff and change record.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from pptx import Presentation

from decklib import canonical_hash, presentation_snapshot, read_json, sha256_file, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--from-change-log", help="optional change log whose rollback_deck must match --baseline")
    parser.add_argument("--version", type=int, help="optional record version to resolve in --from-change-log")
    args = parser.parse_args()
    baseline = Path(args.baseline).resolve()
    output = Path(args.output).resolve()
    if baseline == output:
        print("ERROR: rollback output must differ from baseline", file=sys.stderr)
        return 2
    if not baseline.is_file():
        print(f"ERROR: baseline does not exist: {baseline}", file=sys.stderr)
        return 2
    if args.from_change_log:
        value = read_json(args.from_change_log)
        records = value.get("records", []) if isinstance(value, dict) else value
        candidates = [record for record in records if args.version is None or record.get("version") == args.version]
        paths = {record.get("rollback_deck") for record in candidates if record.get("rollback_deck")}
        if str(baseline) not in {str(Path(path).resolve()) for path in paths}:
            print("ERROR: baseline is not a rollback_deck in the selected change-log record(s)", file=sys.stderr)
            return 2
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(baseline, output)
    before = presentation_snapshot(Presentation(str(baseline)))
    after = presentation_snapshot(Presentation(str(output)))
    status = "pass" if before == after and sha256_file(baseline) == sha256_file(output) else "fail"
    report = {
        "status": status,
        "baseline": str(baseline),
        "output": str(output),
        "baseline_sha256": sha256_file(baseline),
        "output_sha256": sha256_file(output),
        "presentation_snapshot_sha256": canonical_hash(after),
        "note": "Full previous-version restoration; subsequent edits require a new version and diff.",
    }
    write_json(args.report, report)
    if status != "pass":
        print(f"ERROR: rollback verification failed; see {args.report}", file=sys.stderr)
        return 3
    print(f"rollback restored and verified -> {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
