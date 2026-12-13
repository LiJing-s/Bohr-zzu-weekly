#!/usr/bin/env python3
"""Export editable SVG to real PNG/PDF with an actually available renderer.

No renderer is installed by this script. Missing tools are reported honestly and
produce a nonzero exit status. PDF font embedding is checked only with pdffonts.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TOOL_VERSION = "1.0.0"


def file_record(path: Path, fmt: str) -> dict[str, Any]:
    data = path.read_bytes()
    record: dict[str, Any] = {
        "format": fmt, "path": path.name, "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "valid_signature": False,
    }
    if fmt == "png" and data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        record["valid_signature"] = True
        record["pixel_width"], record["pixel_height"] = struct.unpack(">II", data[16:24])
    elif fmt == "pdf" and data.startswith(b"%PDF-"):
        record["valid_signature"] = True
    return record


def run_command(command: list[str], timeout: int = 90) -> tuple[bool, str]:
    try:
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
        message = (proc.stdout + proc.stderr).strip()[-4000:]
        return proc.returncode == 0, message
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)


def detect_renderer(requested: str) -> tuple[str | None, str | None]:
    if requested == "none":
        return None, "Renderer disabled by explicit option (failure-path test)."
    if requested in {"auto", "cairosvg"} and importlib.util.find_spec("cairosvg") is not None:
        return "cairosvg", None
    if requested in {"auto", "inkscape"}:
        exe = shutil.which("inkscape")
        if exe:
            return "inkscape", exe
    if requested in {"auto", "rsvg-convert"}:
        exe = shutil.which("rsvg-convert")
        if exe:
            return "rsvg-convert", exe
    if requested in {"auto", "chromium"}:
        for name in ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge"):
            exe = shutil.which(name)
            if exe:
                return "chromium", exe
        if os.name == "nt":
            bases = [os.environ.get(name) for name in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432")]
            system_drive = os.environ.get("SystemDrive", "C:")
            bases.extend([system_drive + "\\Program Files (x86)", system_drive + "\\Program Files"])
            for base in dict.fromkeys(base for base in bases if base):
                for relative in (("Microsoft", "Edge", "Application", "msedge.exe"), ("Google", "Chrome", "Application", "chrome.exe")):
                    candidate = os.path.join(base, *relative)
                    if os.path.isfile(candidate):
                        return "chromium", candidate
    if requested == "auto":
        return None, "No supported renderer found: cairosvg, inkscape, rsvg-convert, or Chromium-family browser."
    return None, f"Requested renderer {requested!r} is unavailable."


def export_with_cairosvg(source: Path, target: Path, fmt: str, png_width: int | None) -> tuple[bool, str]:
    try:
        import cairosvg  # type: ignore
        kwargs: dict[str, Any] = {"url": str(source), "write_to": str(target)}
        if fmt == "png" and png_width:
            kwargs["output_width"] = png_width
        if fmt == "png":
            cairosvg.svg2png(**kwargs)
        else:
            cairosvg.svg2pdf(**kwargs)
        return True, "CairoSVG export completed."
    except Exception as exc:  # library errors must become an honest export failure
        return False, f"CairoSVG {type(exc).__name__}: {exc}"


def inspect_pdf_fonts(path: Path) -> dict[str, Any]:
    exe = shutil.which("pdffonts")
    if not exe:
        return {"status": "not_checked", "reason": "pdffonts is unavailable; embedding is not claimed."}
    ok, output = run_command([exe, str(path)])
    if not ok:
        return {"status": "check_failed", "detail": output}
    lines = [line for line in output.splitlines() if line.strip()]
    embedding_values = []
    for line in lines[2:]:
        columns = line.split()
        if len(columns) >= 5:
            embedding_values.append(columns[-4])
    return {"status": "checked", "pdffonts_output": output[-6000:], "all_fonts_embedded": bool(embedding_values) and all(v.lower() == "yes" for v in embedding_values)}


def svg_dimensions(root: ET.Element) -> tuple[float, float] | None:
    def length(value: str | None) -> float | None:
        if not value:
            return None
        try:
            number = float(value.strip().removesuffix("px"))
            return number if number > 0 else None
        except ValueError:
            return None
    width, height = length(root.attrib.get("width")), length(root.attrib.get("height"))
    if width is None or height is None:
        view_box = root.attrib.get("viewBox", "").replace(",", " ").split()
        if len(view_box) == 4:
            try:
                width, height = float(view_box[2]), float(view_box[3])
            except ValueError:
                pass
    if width and height and width > 0 and height > 0:
        return width, height
    return None


def svg_aspect_ratio(root: ET.Element) -> float:
    dimensions = svg_dimensions(root)
    if dimensions:
        return min(20.0, max(0.05, dimensions[1] / dimensions[0]))
    return 0.625


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Existing editable SVG")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--formats", default="png,pdf", help="Comma-separated: png,pdf")
    parser.add_argument("--png-width", type=int, default=2400)
    parser.add_argument("--renderer", choices=["auto", "none", "cairosvg", "inkscape", "rsvg-convert", "chromium"], default="auto")
    parser.add_argument("--report", help="Default: OUTPUT_DIR/export_report.json")
    args = parser.parse_args()

    source = Path(args.input).resolve()
    output_dir = Path(args.output_dir).resolve()
    report_path = Path(args.report).resolve() if args.report else output_dir / "export_report.json"
    formats = list(dict.fromkeys(x.strip().lower() for x in args.formats.split(",") if x.strip()))
    report: dict[str, Any] = {"tool": "export_svg", "tool_version": TOOL_VERSION, "source": source.name, "exports": [], "errors": []}

    def finish(code: int) -> int:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": report.get("status"), "exports": report["exports"], "errors": report["errors"], "report": str(report_path)}, ensure_ascii=False))
        return code

    try:
        svg_root = ET.parse(source).getroot()
        dimensions = svg_dimensions(svg_root)
        aspect_ratio = svg_aspect_ratio(svg_root)
    except (OSError, ET.ParseError) as exc:
        report["status"] = "failed"
        report["errors"].append({"code": "invalid_svg", "message": str(exc)})
        return finish(2)
    if not formats or any(fmt not in {"png", "pdf"} for fmt in formats):
        report["status"] = "failed"
        report["errors"].append({"code": "formats", "message": "formats must contain only png and/or pdf."})
        return finish(2)
    if args.png_width < 100 or args.png_width > 20000:
        report["status"] = "failed"
        report["errors"].append({"code": "png_width", "message": "png-width must be between 100 and 20000."})
        return finish(2)

    renderer, executable = detect_renderer(args.renderer)
    report["renderer"] = renderer or "unavailable"
    report["font_embedding"] = "not_checked_before_export"
    if renderer is None:
        report["status"] = "unavailable"
        report["errors"].append({"code": "renderer_unavailable", "message": executable})
        return finish(2)
    output_dir.mkdir(parents=True, exist_ok=True)

    for fmt in formats:
        target = output_dir / f"{source.stem}.{fmt}"
        # Do not let a stale prior export masquerade as a new successful render.
        target.unlink(missing_ok=True)
        ok, detail = False, ""
        if renderer == "cairosvg":
            ok, detail = export_with_cairosvg(source, target, fmt, args.png_width)
        elif renderer == "inkscape":
            command = [str(executable), str(source), f"--export-type={fmt}", f"--export-filename={target}"]
            if fmt == "png":
                command.append(f"--export-width={args.png_width}")
            ok, detail = run_command(command)
        elif renderer == "rsvg-convert":
            command = [str(executable), "-f", fmt, "-o", str(target)]
            if fmt == "png":
                command.extend(["-w", str(args.png_width)])
            command.append(str(source))
            ok, detail = run_command(command)
        elif renderer == "chromium":
            uri = source.as_uri()
            print_html: Path | None = None
            if fmt == "pdf":
                if dimensions:
                    # Direct SVG printing uses the browser's default A4 page and can crop
                    # wide scientific figures. A custom zero-margin page preserves geometry.
                    page_w, page_h = dimensions
                    print_html = output_dir / f".{source.stem}-print.html"
                    html = (
                        "<!doctype html><html><head><meta charset=\"utf-8\"><style>"
                        f"@page {{ size: {page_w}px {page_h}px; margin: 0; }}"
                        f"html, body {{ margin: 0; padding: 0; width: {page_w}px; height: {page_h}px; overflow: hidden; }}"
                        f"img {{ display: block; width: {page_w}px; height: {page_h}px; }}"
                        "</style></head><body>"
                        f'<img src="{source.as_uri()}" alt="scientific figure">'
                        "</body></html>"
                    )
                    print_html.write_text(html, encoding="utf-8")
                    uri = print_html.as_uri()
                command = [str(executable), "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={target}", uri]
            else:
                command = [str(executable), "--headless", "--disable-gpu", "--hide-scrollbars", f"--window-size={args.png_width},{max(100, round(args.png_width * aspect_ratio))}", f"--screenshot={target}", uri]
            try:
                ok, detail = run_command(command, timeout=120)
            finally:
                if print_html is not None:
                    print_html.unlink(missing_ok=True)
        if not ok or not target.exists():
            report["errors"].append({"code": "export_failed", "format": fmt, "message": detail or "Renderer returned without creating output."})
            continue
        try:
            record = file_record(target, fmt)
        except OSError as exc:
            report["errors"].append({"code": "export_read_failed", "format": fmt, "message": str(exc)})
            continue
        record["renderer"] = renderer
        record["renderer_message"] = detail[-1000:]
        if not record["valid_signature"]:
            report["errors"].append({"code": "invalid_export", "format": fmt, "message": "Output lacks the expected PNG/PDF signature."})
            continue
        if fmt == "pdf":
            record["page_geometry"] = ({"mode": "svg_matched_zero_margin", "width_px": dimensions[0], "height_px": dimensions[1]} if renderer == "chromium" and dimensions else {"mode": "renderer_default", "visual_review_required": True})
            record["fonts"] = inspect_pdf_fonts(target)
        else:
            record["fonts"] = {"status": "not_applicable_to_png", "note": "PNG is raster; visual glyph inspection is still required."}
        report["exports"].append(record)

    report["status"] = "success" if len(report["exports"]) == len(formats) else ("partial" if report["exports"] else "failed")
    return finish(0 if report["status"] == "success" else 2)


if __name__ == "__main__":
    raise SystemExit(main())
