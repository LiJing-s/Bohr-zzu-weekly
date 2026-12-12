#!/usr/bin/env python3
"""Run the diagram pipeline: source SVG -> render -> result contract, non-interactively.

The pipeline never claims scientific correctness on its own. It produces a real
editable SVG, real PNG/PDF exports, and a `partial` result.json that records actual
artifact hashes; visual and scientific review remain explicit agent steps.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(step: str, args: list[str]) -> None:
    command = [sys.executable, str(SCRIPTS / step), *args]
    completed = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    print(f"[pipeline] {step} exit={completed.returncode}", file=sys.stderr)
    if completed.stdout.strip():
        print(completed.stdout.strip(), file=sys.stderr)
    if completed.stderr.strip():
        print(completed.stderr.strip(), file=sys.stderr)
    if completed.returncode:
        raise RuntimeError(f"step failed: {step}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--contract", type=Path, help="JSON output_contract; defaults to case.output_contract")
    parser.add_argument("--spec", type=Path, help="relation specification; generates the source SVG")
    parser.add_argument("--input-svg", type=Path, help="existing editable SVG to use or edit")
    parser.add_argument("--edit", type=Path, help="operations JSON for source-preserving edits")
    parser.add_argument("--chart-data", type=Path, help="actual CSV/JSON records for a data-driven chart")
    parser.add_argument("--chart-config", type=Path, help="chart mapping/style config; required with --chart-data")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--name", default="figure")
    parser.add_argument("--formats", default="png,pdf")
    parser.add_argument("--png-width", type=int, default=1600)
    parser.add_argument("--renderer", default="auto")
    parser.add_argument("--font", help="font family to verify")
    parser.add_argument("--require-font", action="store_true")
    parser.add_argument("--report", required=True, type=Path, help="final pipeline report")
    args = parser.parse_args()
    report = {"status": "failed", "stages": {}, "errors": []}
    try:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        args.work_dir.mkdir(parents=True, exist_ok=True)
        final_svg = args.output_dir / f"{args.name}.svg"
        if args.report.resolve() in {args.case.resolve()} or (args.contract and args.report.resolve() == args.contract.resolve()):
            raise ValueError("report must not overwrite case or contract")
        if args.edit and args.input_svg is None and args.spec is None:
            raise ValueError("--edit requires --input-svg or --spec as the SVG source")
        if bool(args.chart_data) != bool(args.chart_config):
            raise ValueError("--chart-data and --chart-config must be provided together")
        if args.chart_data and (args.spec or args.input_svg or args.edit):
            raise ValueError("chart generation is a separate path; do not combine it with --spec/--input-svg/--edit")
        if args.spec is None and args.input_svg is None and args.chart_data is None:
            raise ValueError("provide --spec, --input-svg, or --chart-data")
        if args.spec is not None:
            run("spec_to_svg.py", ["--spec", str(args.spec), "--out", str(final_svg),
                                   "--validation-report", str(args.work_dir / "spec.json"), "--force"])
            report["stages"]["generate"] = "success"
        elif args.chart_data is not None:
            run("plot_chart.py", ["--data", str(args.chart_data), "--config", str(args.chart_config),
                                  "--presets", str(SCRIPTS.parent / "assets" / "presets.json"),
                                  "--out", str(final_svg), "--report", str(args.work_dir / "chart.json"), "--force"])
            report["stages"]["chart"] = "success"
        elif args.input_svg is not None and not args.edit:
            if args.input_svg.resolve() == final_svg.resolve():
                raise ValueError("input SVG and output SVG must differ")
            shutil.copyfile(args.input_svg, final_svg)
            report["stages"]["copy_source_svg"] = "success"
        if args.edit is not None:
            edit_input = args.input_svg if args.input_svg is not None else final_svg
            if edit_input.resolve() == final_svg.resolve():
                staging = args.work_dir / f"{args.name}.pre-edit.svg"
                shutil.copyfile(edit_input, staging)
                edit_input = staging
            run("edit_svg.py", ["--input", str(edit_input), "--operations", str(args.edit),
                                "--out", str(final_svg), "--report", str(args.work_dir / "edit.json"), "--force"])
            report["stages"]["edit"] = "success"
        if not final_svg.exists() or final_svg.stat().st_size == 0:
            raise RuntimeError("source SVG was not produced")
        render_args = ["--svg", str(final_svg), "--out-dir", str(args.output_dir), "--name", args.name,
                       "--formats", args.formats, "--png-width", str(args.png_width),
                       "--renderer", args.renderer, "--report", str(args.work_dir / "export.json"), "--force"]
        if args.font:
            render_args += ["--font", args.font]
        if args.require_font:
            render_args.append("--require-font")
        run("render_and_verify.py", render_args)
        report["stages"]["render"] = "success"
        audit_report = args.work_dir / "audit.json"
        if args.spec is not None:
            run("audit_figure.py", ["--svg", str(final_svg), "--source", str(args.spec),
                                    "--report", str(audit_report)])
            report["stages"]["audit"] = "success"
        elif args.chart_data is not None:
            run("audit_figure.py", ["--svg", str(final_svg), "--source", str(args.chart_config),
                                    "--data", str(args.chart_data), "--report", str(audit_report)])
            report["stages"]["audit"] = "success"
        result_path = args.output_dir / "result.json"
        if not result_path.exists():
            init_args = ["init", "--case", str(args.case), "--out", str(result_path), "--force"]
            if args.contract:
                init_args += ["--contract", str(args.contract)]
            run("result_contract.py", init_args)
        result = json.loads(result_path.read_text(encoding="utf-8"))
        artifacts = []
        for name in [f"{args.name}.svg"] + [f"{args.name}.{fmt}" for fmt in args.formats.split(",") if fmt.strip()]:
            path = args.output_dir / name
            if path.exists():
                role = "editable-source" if name.endswith(".svg") else ("export" if name.endswith(".pdf") else "rendered-preview")
                artifacts.append({"path": name, "sha256": sha256(path), "role": role})
        result["artifacts"] = artifacts
        input_files = [args.case, args.contract, args.spec, args.input_svg, args.edit, args.chart_data, args.chart_config]
        result["input_checksums"] = [{"file": str(path), "sha256": sha256(path)}
                                     for path in input_files if path is not None and path.is_file()]
        sources = []
        if args.spec is not None:
            spec_payload = json.loads(args.spec.read_text(encoding="utf-8"))
            for node in spec_payload.get("nodes", []):
                sources.append(node.get("source"))
            for relation in spec_payload.get("relations", []):
                sources.append(relation.get("evidence"))
            for group in spec_payload.get("groups", []):
                sources.append(group.get("source"))
        elif args.chart_config is not None:
            config_payload = json.loads(args.chart_config.read_text(encoding="utf-8"))
            sources.append(config_payload.get("source"))
        unique_sources = []
        seen_sources = set()
        for source in sources:
            if isinstance(source, dict) and source.get("file") and source.get("locator"):
                key = (source["file"], source["locator"])
                if key not in seen_sources:
                    seen_sources.add(key)
                    unique_sources.append({"file": source["file"], "locator": source["locator"]})
        result["sources"] = unique_sources
        result["status"] = "partial"
        result.setdefault("uncertainties", [])
        if "visual and scientific review remain pending" not in result["uncertainties"]:
            result["uncertainties"].append("visual and scientific review remain pending")
        result["export_checks"] = {"report": str(args.work_dir / "export.json"), "renderer": args.renderer}
        if audit_report.exists():
            result["export_checks"]["audit_report"] = str(audit_report)
        result["change_records"] = [{"action": "chart" if args.chart_data else ("edit" if args.edit else "generate"),
                                     "pipeline_report": str(args.report)}]
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        validate_args = ["validate", "--case", str(args.case), "--result", str(result_path),
                         "--output-root", str(args.output_dir), "--report", str(args.work_dir / "result-validation.json")]
        if args.contract:
            validate_args += ["--contract", str(args.contract)]
        run("result_contract.py", validate_args)
        report.update(status="success", result=str(result_path), artifacts=artifacts)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}")
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
