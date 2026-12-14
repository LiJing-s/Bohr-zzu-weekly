#!/usr/bin/env python3
"""Probe actual parser, renderer and PDF tools before committing to the 900-second workflow."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import shutil
from pathlib import Path

from common import write_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resources", help="Optional actual environment/resources.yaml; record, do not claim execution of listed commands")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    commands = {name: shutil.which(name) for name in ["pdftotext", "pdfinfo", "pdftoppm", "pdffonts", "soffice", "libreoffice"]}
    powerpoint = None
    if os.name == "nt":
        candidates = [Path(os.environ.get("ProgramFiles", "")) / "Microsoft Office/root/Office16/POWERPNT.EXE", Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WindowsApps/POWERPNT.EXE"]
        powerpoint = next((str(path.resolve()) for path in candidates if path.is_file()), None)
    modules = {}
    for name in ["python-pptx", "Pillow", "PyMuPDF", "jsonschema"]:
        try:
            modules[name] = {"available": True, "version": importlib.metadata.version(name)}
        except importlib.metadata.PackageNotFoundError:
            modules[name] = {"available": False, "version": None, "optional": name != "python-pptx"}
    resources = None
    if args.resources:
        resource_path = Path(args.resources)
        if resource_path.is_file():
            resources = {"path": str(resource_path.resolve()), "read_successfully": True, "note": "Listed tools must be discovered or executed by documented command; their presence in YAML is not a completed render."}
        else:
            resources = {"path": str(resource_path.resolve()), "read_successfully": False}
    missing_required = [name for name in ["pdftotext", "pdftoppm"] if not commands[name]]
    if not modules["python-pptx"]["available"]:
        missing_required.append("python-pptx")
    renderer = commands["soffice"] or commands["libreoffice"] or powerpoint
    report = {
        "schema_version": "1.0",
        "status": "warn" if missing_required or not renderer or (resources is not None and not resources.get("read_successfully")) else "pass",
        "platform": platform.platform(),
        "commands": commands,
        "optional_tools": {"pdfinfo": commands["pdfinfo"], "fallback": "If pdfinfo is absent, PDF page count is inferred from fresh PNGs and clearly recorded."},
        "modules": modules,
        "native_renderer_candidate": renderer,
        "preflight_actions_required": missing_required + ([] if renderer else ["No native renderer discovered before planning. Resolve the actual environment renderer and test its command early; do not leave PDF export until the deadline."]),
        "resources": resources,
        "boundary": "Discovery is not a successful render; the pipeline still requires a real PDF, one PNG per slide, font inspection and current hash-bound review.",
    }
    write_json(args.out, report)
    print(json.dumps({"status": report["status"], "native_renderer_discovered": bool(renderer), "missing_required": missing_required, "out": str(Path(args.out).resolve())}, ensure_ascii=False))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
