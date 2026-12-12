#!/usr/bin/env python3
"""Render an editable SVG to PNG/PDF and verify the actual exported files."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command: list[str], timeout: int = 90) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, check=False)


def inspect_svg(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError("not an SVG document")
    ids = [e.get("id") for e in root.iter() if e.get("id")]
    if len(ids) != len(set(ids)):
        raise ValueError("SVG contains duplicate IDs")
    images = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "image"]
    texts = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "text"]
    if images:
        raise ValueError("SVG contains raster image elements; editable-vector check failed")
    if not texts:
        raise ValueError("SVG has no editable text elements")
    return {"width": root.get("width"), "height": root.get("height"), "viewBox": root.get("viewBox"),
            "editable_text_elements": len(texts), "unique_ids": len(ids), "embedded_raster_images": 0}


def inspect_png(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("invalid PNG magic or IHDR")
    width, height = struct.unpack(">II", data[16:24])
    if width < 1 or height < 1:
        raise ValueError("invalid PNG dimensions")
    return {"width": width, "height": height, "bytes": len(data), "magic": "PNG"}


def inspect_pdf(path: Path) -> dict:
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
        raise ValueError("invalid PDF header or EOF")
    pdfinfo = shutil.which("pdfinfo")
    pdftoppm = shutil.which("pdftoppm")
    if not pdfinfo or not pdftoppm:
        raise RuntimeError("pdfinfo and pdftoppm are required to verify PDF page count and openability")
    info = run([pdfinfo, str(path)])
    if info.returncode:
        raise RuntimeError(f"pdfinfo failed: {info.stderr.strip()}")
    match = re.search(r"^Pages:\s+(\d+)\s*$", info.stdout, re.MULTILINE)
    if not match or int(match.group(1)) < 1:
        raise ValueError("PDF page count unavailable or zero")
    with tempfile.TemporaryDirectory(prefix="pdf-open-check-") as directory:
        target = str(Path(directory) / "page")
        rendered = run([pdftoppm, "-f", "1", "-singlefile", "-r", "36", "-png", str(path), target])
        probe = Path(target + ".png")
        if rendered.returncode or not probe.exists():
            raise RuntimeError(f"pdftoppm could not render page 1: {rendered.stderr.strip()}")
        inspect_png(probe)
    return {"pages": int(match.group(1)), "bytes": len(data), "magic": "PDF", "page_1_render_check": "passed"}


def font_check(requested: str | None, required: bool) -> dict:
    if not requested:
        return {"requested": None, "status": "not_requested"}
    executable = shutil.which("fc-match")
    if not executable:
        if required:
            raise RuntimeError("font discovery unavailable: fc-match not found")
        return {"requested": requested, "status": "unverified", "reason": "fc-match not found"}
    result = run([executable, "-f", "%{family}\n", requested])
    if result.returncode:
        raise RuntimeError(f"fc-match failed: {result.stderr.strip()}")
    matched = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
    normalize = lambda value: re.sub(r"[^a-z0-9]", "", value.lower())
    exact = normalize(requested) in normalize(matched) or normalize(matched) in normalize(requested)
    if required and not exact:
        raise RuntimeError(f"requested font {requested!r} was substituted by {matched!r}")
    return {"requested": requested, "matched": matched, "exact_family_match": exact,
            "status": "matched" if exact else "substituted"}


def renderer_commands(renderer: str, source: Path, target: Path, fmt: str, width: int) -> list[str]:
    if renderer == "convert":
        if fmt == "png":
            return [renderer, "-background", "white", "-density", "144", str(source),
                    "-resize", f"{width}x", f"PNG32:{target}"]
        return [renderer, "-background", "white", "-density", "144", str(source), f"PDF:{target}"]
    if renderer == "rsvg-convert":
        command = [renderer, "-f", fmt, "-o", str(target)]
        if fmt == "png":
            command += ["-w", str(width)]
        return command + [str(source)]
    if renderer == "inkscape":
        command = [renderer, str(source), f"--export-type={fmt}", f"--export-filename={target}"]
        if fmt == "png":
            command.append(f"--export-width={width}")
        return command
    if renderer == "cairosvg":
        command = [renderer, str(source), "-f", fmt, "-o", str(target)]
        if fmt == "png":
            command += ["--output-width", str(width)]
        return command
    raise ValueError(f"unsupported renderer: {renderer}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--name", default="figure", help="output basename without extension")
    parser.add_argument("--formats", default="png,pdf", help="comma-separated png and/or pdf")
    parser.add_argument("--png-width", type=int, default=1600)
    parser.add_argument("--renderer", default="auto", choices=["auto", "convert", "rsvg-convert", "inkscape", "cairosvg"])
    parser.add_argument("--font", help="font family to verify with fc-match")
    parser.add_argument("--require-font", action="store_true", help="fail when the requested font is unavailable or substituted")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--force", action="store_true", help="replace generated exports and report only")
    args = parser.parse_args()
    report = {"status": "failed", "exports": {}, "errors": [], "warnings": [],
              "visual_review": "not_performed; inspect the actual PNG/PDF preview for clipping, overlap and font substitution"}
    temporary = None
    try:
        if not re.match(r"^[A-Za-z0-9_.-]+$", args.name):
            raise ValueError("--name may contain only letters, digits, dot, underscore and hyphen")
        if args.report.resolve() == args.svg.resolve():
            raise ValueError("refusing to overwrite the source SVG with the report")
        formats = [item.strip().lower() for item in args.formats.split(",") if item.strip()]
        if not formats or set(formats) - {"png", "pdf"} or len(formats) != len(set(formats)):
            raise ValueError("--formats must contain unique png and/or pdf")
        if not 100 <= args.png_width <= 10000:
            raise ValueError("--png-width must be in [100, 10000]")
        report["input_svg"] = {"sha256": sha256(args.svg), "inspection": inspect_svg(args.svg)}
        report["font"] = font_check(args.font, args.require_font)
        renderer = args.renderer
        if renderer == "auto":
            renderer = next((name for name in ("rsvg-convert", "cairosvg", "inkscape", "convert") if shutil.which(name)), "")
        if not renderer or not shutil.which(renderer):
            raise RuntimeError("no supported SVG renderer found; SVG retained, exports not claimed")
        report["renderer"] = {"name": renderer, "version_command_available": True}
        args.out_dir.mkdir(parents=True, exist_ok=True)
        final_paths = {fmt: args.out_dir / f"{args.name}.{fmt}" for fmt in formats}
        for path in list(final_paths.values()) + [args.report]:
            if path.exists() and not args.force:
                raise FileExistsError(f"refusing to overwrite {path}; use --force")
        temporary = tempfile.TemporaryDirectory(prefix=".render-", dir=args.out_dir)
        temp_dir = Path(temporary.name)
        for fmt in formats:
            temporary_output = temp_dir / f"{args.name}.{fmt}"
            command = renderer_commands(renderer, args.svg, temporary_output, fmt, args.png_width)
            completed = run(command)
            record = {"command_program": command[0], "returncode": completed.returncode}
            if completed.returncode or not temporary_output.exists() or temporary_output.stat().st_size == 0:
                raise RuntimeError(f"{fmt} rendering failed with {renderer}: {completed.stderr.strip()}")
            inspection = inspect_png(temporary_output) if fmt == "png" else inspect_pdf(temporary_output)
            os.replace(temporary_output, final_paths[fmt])
            record.update(path=final_paths[fmt].name, sha256=sha256(final_paths[fmt]), inspection=inspection)
            report["exports"][fmt] = record
        report["status"] = "success"
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}")
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception as report_exc:
            print(f"could not write report: {report_exc}", file=sys.stderr)
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        if temporary is not None:
            temporary.cleanup()


if __name__ == "__main__":
    sys.exit(main())
