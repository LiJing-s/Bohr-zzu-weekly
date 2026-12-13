#!/usr/bin/env python3
"""Probe declared graphics/PDF/font tools without installing anything or dumping environment secrets."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

COMMANDS = ("pdftotext", "pdftoppm", "pdfinfo", "fc-list", "rsvg-convert", "inkscape", "chromium", "chromium-browser", "google-chrome", "msedge")
MODULES = ("cairosvg", "PIL", "matplotlib", "pypdf", "yaml", "lxml")


def command_version(executable: str) -> str | None:
    for flag in ("--version", "-v"):
        try:
            completed = subprocess.run([executable, flag], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
            output = (completed.stdout or completed.stderr).strip()
            if completed.returncode == 0 and output:
                return output.splitlines()[0][:300]
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--browser", help="Optional explicit browser executable")
    parser.add_argument("--require-renderer", action="store_true")
    parser.add_argument("--require-font", help="Require an exact discovered font-family name")
    args = parser.parse_args()
    report: dict[str, Any] = {
        "status": "complete",
        "python": {"version": platform.python_version(), "implementation": platform.python_implementation()},
        "commands": {},
        "python_modules": {},
        "available_renderers": [],
        "font_families": [],
        "warnings": [],
        "network_install_attempted": False,
    }
    for name in COMMANDS:
        executable = shutil.which(name)
        report["commands"][name] = {
            "available": bool(executable),
            "path": executable,
            "version": command_version(executable) if executable else None,
        }
    for name in MODULES:
        available = importlib.util.find_spec(name) is not None
        version = None
        if available:
            try:
                version = importlib.metadata.version("pillow" if name == "PIL" else name)
            except importlib.metadata.PackageNotFoundError:
                version = getattr(__import__(name), "__version__", None)
        report["python_modules"][name] = {"available": available, "version": version}
    if report["python_modules"]["cairosvg"]["available"]:
        report["available_renderers"].append("cairosvg")
    for name in ("rsvg-convert", "inkscape", "chromium", "chromium-browser", "google-chrome", "msedge"):
        if report["commands"][name]["available"]:
            report["available_renderers"].append(name)
    if args.browser:
        browser = Path(shutil.which(args.browser) or args.browser)
        if browser.is_file():
            report["available_renderers"].append(f"chromium-explicit:{browser}")
        else:
            report["warnings"].append("Explicit browser executable was not found.")
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            completed = subprocess.run([fc_list, ":", "family"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            if completed.returncode == 0:
                families = {part.strip() for line in completed.stdout.splitlines() for part in line.split(",") if part.strip()}
                report["font_families"] = sorted(families)[:200]
        except (OSError, subprocess.SubprocessError) as exc:
            report["warnings"].append(f"fc-list failed: {exc}")
    elif report["python_modules"]["matplotlib"]["available"]:
        try:
            from matplotlib import font_manager

            report["font_families"] = sorted({font.name for font in font_manager.fontManager.ttflist})[:200]
        except Exception as exc:
            report["warnings"].append(f"Matplotlib font discovery failed: {exc}")
    if not report["font_families"]:
        report["warnings"].append("No font families discovered; inspect renderer substitution explicitly.")
    if args.require_font:
        report["required_font"] = args.require_font
        if not any(family.casefold() == args.require_font.casefold() for family in report["font_families"]):
            report["status"] = "partial"
            report["missing_font"] = args.require_font
            report["limitation"] = "Required font was not discovered. Do not claim exact typography; use an authorized fallback and inspect substitution."
    if args.require_renderer and not report["available_renderers"]:
        report["status"] = "partial"
        report["limitation"] = "No SVG renderer found. Preserve editable SVG and report missing PNG/PDF verification."
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(payload, encoding="utf-8")
        except OSError as exc:
            print(f"Cannot write probe report: {exc}", file=sys.stderr)
            return 1
    print(payload, end="", file=sys.stdout if report["status"] == "complete" else sys.stderr)
    return 3 if report["status"] == "partial" else 0


if __name__ == "__main__":
    raise SystemExit(main())
