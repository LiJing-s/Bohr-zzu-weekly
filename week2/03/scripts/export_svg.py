#!/usr/bin/env python3
"""Export an existing SVG to PNG and PDF with an available local renderer."""
from __future__ import annotations

import argparse
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def png_dimensions(path: Path) -> list[int]:
    header = path.read_bytes()[:24]
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("invalid PNG")
    return list(struct.unpack(">II", header[16:24]))


def run(command: list[str], timeout: int = 120) -> tuple[bool, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        message = (result.stderr or result.stdout).strip()[-2000:]
        return result.returncode == 0, message
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def cairo_svg(svg: Path, target: Path, fmt: str, dpi: int) -> tuple[bool, str]:
    try:
        import cairosvg
        if fmt == "png":
            cairosvg.svg2png(url=str(svg), write_to=str(target), dpi=dpi)
        else:
            cairosvg.svg2pdf(url=str(svg), write_to=str(target), dpi=dpi)
        return True, "cairosvg"
    except ImportError:
        return False, "cairosvg not installed"
    except Exception as exc:
        return False, f"cairosvg: {exc}"


def libreoffice_one(svg: Path, target: Path, fmt: str, dpi: int) -> tuple[bool, str]:
    office = shutil.which("libreoffice") or shutil.which("soffice")
    if not office:
        return False, "libreoffice not installed"
    with tempfile.TemporaryDirectory(prefix="bio-svg-export-") as temporary:
        work = Path(temporary)
        profile = work / "profile"
        command = [office, f"-env:UserInstallation={profile.as_uri()}", "--headless",
                   "--convert-to", "pdf", "--outdir", str(work), str(svg)]
        ok, message = run(command)
        produced = work / (svg.stem + ".pdf")
        if not ok or not produced.is_file():
            return False, "libreoffice: " + message
        if fmt == "pdf":
            shutil.copy2(produced, target)
            return True, "libreoffice"
        renderer = shutil.which("pdftoppm")
        if not renderer:
            return False, "pdftoppm not installed for LibreOffice PNG export"
        prefix = work / "rendered"
        ok, message = run([renderer, "-png", "-r", str(dpi), "-singlefile", str(produced), str(prefix)])
        png = prefix.with_suffix(".png")
        if not ok or not png.is_file():
            return False, "pdftoppm: " + message
        shutil.copy2(png, target)
        return True, "libreoffice+pdftoppm"


def convert_one(svg: Path, target: Path, fmt: str, dpi: int) -> tuple[bool, str]:
    attempts: list[str] = []
    ok, message = cairo_svg(svg, target, fmt, dpi)
    if ok:
        return True, message
    attempts.append(message)
    if shutil.which("rsvg-convert"):
        command = ["rsvg-convert", "--format", fmt, "--dpi-x", str(dpi), "--dpi-y", str(dpi),
                   "--output", str(target), str(svg)]
        ok, message = run(command)
        attempts.append(message)
        if ok:
            return True, "rsvg-convert"
    if shutil.which("inkscape"):
        command = ["inkscape", str(svg), f"--export-type={fmt}", f"--export-filename={target}",
                   f"--export-dpi={dpi}"]
        ok, message = run(command)
        attempts.append(message)
        if ok:
            return True, "inkscape"
    ok, message = libreoffice_one(svg, target, fmt, dpi)
    attempts.append(message)
    if ok:
        return True, message
    image_tool = shutil.which("magick") or shutil.which("convert")
    if image_tool:
        command = [image_tool, "-background", "white", "-density", str(dpi), str(svg), str(target)]
        ok, message = run(command)
        attempts.append(message)
        if ok:
            return True, Path(image_tool).name
    return False, " | ".join(item for item in attempts if item)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", required=True, type=Path)
    parser.add_argument("--out-prefix", required=True, type=Path)
    parser.add_argument("--dpi", type=int, default=160)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    report: dict[str, Any] = {"status": "failed", "input": str(args.svg), "exports": {}, "errors": [], "warnings": [],
                              "visual_review": "required; file-level checks are not visual review"}
    if args.dpi <= 0:
        print("ERROR: dpi must be positive", file=sys.stderr)
        return 1
    args.out_prefix.parent.mkdir(parents=True, exist_ok=True)
    for fmt in ("png", "pdf"):
        target = args.out_prefix.with_suffix("." + fmt)
        ok, message = convert_one(args.svg, target, fmt, args.dpi)
        if not ok:
            report["errors"].append(f"{fmt}: {message}")
            continue
        try:
            if fmt == "png":
                dimensions = png_dimensions(target)
                record = {"path": str(target), "check": "passed", "pixel_dimensions": dimensions, "backend": message}
                try:
                    from PIL import Image
                    with Image.open(target) as image:
                        preview = image.convert("RGB")
                        preview.thumbnail((500, 500))
                        pixels = list(preview.getdata())
                    nonwhite = sum(1 for red, green, blue in pixels if min(red, green, blue) < 240)
                    fraction = nonwhite / max(1, len(pixels))
                    record["nonwhite_fraction"] = round(fraction, 6)
                    if fraction < 0.005:
                        raise ValueError(f"PNG appears nearly empty (nonwhite fraction {fraction:.6f})")
                except ImportError:
                    report["warnings"].append("Pillow unavailable; raster content heuristic was not run")
                report["exports"][fmt] = record
            else:
                content = target.read_bytes()
                if not content.startswith(b"%PDF-") or b"%%EOF" not in content[-2048:]:
                    raise ValueError("invalid PDF header or EOF")
                report["exports"][fmt] = {"path": str(target), "check": "passed", "backend": message}
        except Exception as exc:
            report["errors"].append(f"{fmt}: {exc}")
    report["status"] = "complete" if len(report["exports"]) == 2 else ("partial" if report["exports"] else "failed")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "report": str(args.report)}, ensure_ascii=False))
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
