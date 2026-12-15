#!/usr/bin/env python3
"""CLI gates for source-bound biological diagrams."""
import argparse
import json
import sys
from pathlib import Path

from diagram_lib import (
    audit_bundle,
    export_package,
    export_svg_file,
    finalize_result,
    inspect_exports,
    load_json,
    render_package,
    reproduce_bundle,
    write_json,
)


def add_bundle_arguments(parser):
    for name in ("case", "entities", "relations", "source-map", "layout"):
        parser.add_argument("--" + name, required=True)


def bundle(args):
    return tuple(load_json(getattr(args, name)) for name in ("case", "entities", "relations", "source_map", "layout"))


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--version", action="version", version="sourcebound-biological-diagrams 2.1.0")
    sub = root.add_subparsers(dest="command", required=True)
    inventory = sub.add_parser("inventory", help="Hash actual declared case inputs without reading scientific meaning")
    inventory.add_argument("--case", required=True)
    inventory.add_argument("--base-dir")
    inventory.add_argument("--out", required=True)
    audit = sub.add_parser("audit", help="Run identity, relation, topology and evidence gates")
    add_bundle_arguments(audit)
    audit.add_argument("--out", required=True)
    render = sub.add_parser("render", help="Generate deterministic editable SVG, layout and legend")
    add_bundle_arguments(render)
    render.add_argument("--out-dir", required=True)
    export = sub.add_parser("export", help="Render and create real PNG/PDF exports")
    add_bundle_arguments(export)
    export.add_argument("--out-dir", required=True)
    export.add_argument("--dpi", type=int, default=300)
    export.add_argument("--renderer", default="auto", choices=["auto", "cairosvg-module", "rsvg-convert", "inkscape", "imagemagick"])
    inspect = sub.add_parser("inspect-export", help="Inspect actual exports made by another declared renderer")
    inspect.add_argument("--svg", required=True)
    inspect.add_argument("--png", required=True)
    inspect.add_argument("--pdf", required=True)
    inspect.add_argument("--dpi", type=int, default=300)
    inspect.add_argument("--renderer", required=True)
    inspect.add_argument("--renderer-version")
    inspect.add_argument("--out", required=True)
    repro = sub.add_parser("reproduce", help="Hash two actual fresh renders")
    add_bundle_arguments(repro)
    repro.add_argument("--out", required=True)
    edit = sub.add_parser("edit-svg", help="Apply constrained source-preserving SVG text edits")
    edit.add_argument("--source", required=True)
    edit.add_argument("--edits", required=True)
    edit.add_argument("--source-map", required=True)
    edit.add_argument("--out-svg", required=True)
    edit.add_argument("--edit-report", required=True)
    edit.add_argument("--reproducibility", required=True)
    export_svg = sub.add_parser("export-svg", help="Export an existing or source-preserved SVG")
    export_svg.add_argument("--svg", required=True)
    export_svg.add_argument("--out-dir", required=True)
    export_svg.add_argument("--dpi", type=int, default=300)
    export_svg.add_argument("--renderer", default="auto", choices=["auto", "cairosvg-module", "rsvg-convert", "inkscape", "imagemagick"])
    export_svg.add_argument("--base-name")
    final = sub.add_parser("finalize", help="Write result.json only after all evidence/export gates")
    final.add_argument("--case", required=True)
    final.add_argument("--draft", required=True)
    final.add_argument("--audit", required=True)
    final.add_argument("--export-check", required=True)
    final.add_argument("--reproducibility", required=True)
    final.add_argument("--output-dir", required=True)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "inventory":
            from input_lib import build_input_manifest
            report = build_input_manifest(args.case, args.base_dir)
            write_json(args.out, report)
            print(json.dumps({"summary": report["summary"], "out": str(args.out)}, ensure_ascii=False))
            return 0 if report["summary"]["complete"] else 2
        if args.command == "inspect-export":
            report = inspect_exports(args.svg, args.png, args.pdf, args.dpi, args.renderer, args.renderer_version)
            write_json(args.out, report)
            print(json.dumps({"status": report["status"], "out": str(args.out), "issues": len(report["issues"])}, ensure_ascii=False))
            return 2 if report["status"] == "fail" else 0
        if args.command == "finalize":
            result = finalize_result(
                load_json(args.case), load_json(args.draft), load_json(args.audit),
                load_json(args.export_check), load_json(args.reproducibility), Path(args.output_dir),
            )
            print(json.dumps({"status": result["status"], "result": str(Path(args.output_dir) / "result.json")}, ensure_ascii=False))
            return 0
        if args.command == "edit-svg":
            from edit_lib import edit_svg, reproduce_edit
            source = Path(args.source)
            destination = Path(args.out_svg)
            if source.resolve() == destination.resolve():
                raise ValueError("Original SVG must remain untouched; choose a different --out-svg")
            edits = load_json(args.edits)
            source_map = load_json(args.source_map)
            svg_text, edit_report = edit_svg(source, edits, source_map)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(svg_text, encoding="utf-8")
            from diagram_lib import file_sha256
            edit_report["edited_sha256"] = file_sha256(destination)
            write_json(args.edit_report, edit_report)
            repro = reproduce_edit(source, edits, source_map, args.reproducibility)
            print(json.dumps({"operations": len(edit_report["operations"]), "source_preservation": edit_report["source_preservation"]["passed"], "reproducibility": repro["passed"], "svg": str(destination)}, ensure_ascii=False))
            return 0 if repro["passed"] else 2
        if args.command == "export-svg":
            if args.dpi < 1:
                raise ValueError("DPI must be positive")
            report = export_svg_file(args.svg, args.out_dir, args.dpi, args.renderer, args.base_name)
            print(json.dumps({"status": report["status"], "renderer": report.get("renderer"), "out": str(Path(args.out_dir) / "export_check.json"), "issues": report["issues"]}, ensure_ascii=False))
            return 2 if report["status"] == "fail" else 0
        inputs = bundle(args)
        if args.command == "audit":
            report = audit_bundle(*inputs)
            write_json(args.out, report)
            print(json.dumps({"status": report["status"], "summary": report["summary"], "out": str(args.out)}, ensure_ascii=False))
            return 2 if report["summary"]["fail"] else 0
        if args.command == "render":
            result = render_package(*inputs, args.out_dir)
            failed = result["svg"] is None
            print(json.dumps({"audit": result["audit"]["status"], "svg": None if failed else str(result["svg_path"]), "out_dir": str(args.out_dir)}, ensure_ascii=False))
            return 2 if failed else 0
        if args.command == "export":
            if args.dpi < 1:
                raise ValueError("DPI must be positive")
            report = export_package(*inputs, args.out_dir, args.dpi, args.renderer)
            print(json.dumps({"status": report["status"], "renderer": report.get("renderer"), "out": str(Path(args.out_dir) / "export_check.json"), "issues": report["issues"]}, ensure_ascii=False))
            return 2 if report["status"] == "fail" else 0
        if args.command == "reproduce":
            report = reproduce_bundle(*inputs, args.out)
            print(json.dumps({"passed": report["passed"], "out": str(args.out)}, ensure_ascii=False))
            return 0 if report["passed"] else 2
        raise ValueError(f"Unknown command {args.command}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
