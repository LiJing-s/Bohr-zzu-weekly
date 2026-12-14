#!/usr/bin/env python3
"""Execute one command and append its real timing/result to a JSONL run log."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument("--timeout", type=float, default=3600)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = list(args.command)
    if command and command[0] == "--":
        command.pop(0)
    if not command:
        parser.error("provide a command after --")
    started = datetime.now(timezone.utc)
    start = time.perf_counter()
    try:
        result = subprocess.run(command, timeout=args.timeout, check=False)
        returncode = result.returncode
        error = None
    except Exception as exc:
        returncode = 127
        error = f"{type(exc).__name__}: {exc}"
        print(f"ERROR: {error}", file=sys.stderr)
    finished = datetime.now(timezone.utc)
    record = {
        "case_id": args.case_id,
        "version": args.version,
        "command": command,
        "cwd": str(Path.cwd().resolve()),
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_ms": round((time.perf_counter() - start) * 1000, 3),
        "returncode": returncode,
        "error": error,
    }
    log = Path(args.log)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return returncode


if __name__ == "__main__":
    raise SystemExit(main())
