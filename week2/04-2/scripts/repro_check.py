#!/usr/bin/env python3
"""Run the same case/IR twice and record byte-level reproducibility evidence."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from diagram_tool import TOOL_VERSION, dump_json, load_json


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", required=True)
    p.add_argument("--ir", required=True)
    p.add_argument("--output", required=True, help="reproducibility.json path")
    args = p.parse_args()
    case, ir = Path(args.case).resolve(), Path(args.ir).resolve()
    script = Path(__file__).with_name("diagram_tool.py")
    report_path = Path(args.output).resolve()
    report: dict = {"schema_version": "reproducibility/v2", "tool_version": TOOL_VERSION, "case_sha256": digest(case), "ir_sha256": digest(ir), "ir_canonical_sha256": hashlib.sha256(json.dumps(load_json(ir), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(), "generator_sha256": digest(script), "python": platform.python_version(), "runs": [], "comparisons": [], "status": "failed", "scope": "Deterministic IR/SVG/evidence generation; renderer and native scientific judgment are separate."}
    names = ("ir.validated.json", "diagram.svg", "source_map.json", "validation.json", "render_report.json", "result.json")
    try:
        with tempfile.TemporaryDirectory(prefix="diagram-repro-") as temp:
            root = Path(temp)
            for index in (1, 2):
                work = root / f"cwd-{index}"
                out = root / f"out-{index}"
                work.mkdir()
                proc = subprocess.run([sys.executable, str(script), "run", "--case", str(case), "--ir", str(ir), "--output", str(out)], cwd=work, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=90, check=False)
                if proc.returncode != 0:
                    raise RuntimeError(f"Run {index} failed: {proc.stdout}{proc.stderr}"[-2000:])
                report["runs"].append({"run": index, "artifacts": {name: digest(out / name) for name in names}})
            for name in names:
                first, second = report["runs"][0]["artifacts"][name], report["runs"][1]["artifacts"][name]
                report["comparisons"].append({"artifact": name, "first_sha256": first, "second_sha256": second, "byte_identical": first == second, "diff": [] if first == second else ["SHA-256 differs; inspect canonical JSON/XML diff"]})
        report["status"] = "passed" if all(c["byte_identical"] for c in report["comparisons"]) else "failed"
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        report["error"] = str(exc)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    dump_json(report_path, report)
    print(json.dumps({"status": report["status"], "comparisons": len(report["comparisons"]), "report": str(report_path)}, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
