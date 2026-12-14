#!/usr/bin/env python3
"""Safely export editable SVG to real PNG/PDF and verify the resulting files.

No renderer is installed by this script. Automatic mode tries available local
backends in order. Visual/scientific review remains a separate required step.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

TOOL_VERSION = "2.0.0"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_command(command: list[str], timeout: int = 90) -> tuple[bool, str]:
    try:
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
        return proc.returncode == 0, (proc.stdout + proc.stderr).strip()[-5000:]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)


def same_file(a: Path, b: Path) -> bool:
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def svg_dimensions(root: ET.Element) -> tuple[float, float] | None:
    def length(value: str | None) -> float | None:
        if not value:
            return None
        try:
            number = float(value.strip().removesuffix("px"))
            return number if math.isfinite(number) and number > 0 else None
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
    return (width, height) if width and height and width > 0 and height > 0 else None


def validate_svg_safety(root: ET.Element) -> list[str]:
    errors: list[str] = []
    for element in root.iter():
        local = element.tag.rsplit("}", 1)[-1].lower()
        if local in {"script", "foreignobject"}:
            errors.append(f"Active/unsupported SVG element is forbidden: {local}")
        for name, value in element.attrib.items():
            attr = name.rsplit("}", 1)[-1].lower()
            if attr.startswith("on"):
                errors.append(f"Event-handler attribute is forbidden: {attr}")
            if attr == "style" and "\\" in value:
                errors.append("Escaped CSS in style attributes is unsupported for safe export")
            if attr in {"href", "src"}:
                ref = value.strip()
                raster_data = bool(re.match(r"^data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=\s]+$", ref, flags=re.I))
                if not (ref.startswith("#") or raster_data):
                    errors.append(f"External or non-raster SVG reference is forbidden: {ref[:120]}")
            for url in re.findall(r"url\(([^)]+)\)", value, flags=re.I):
                ref = url.strip(" \t\r\n\"'")
                if not ref.startswith("#"):
                    errors.append(f"External CSS/SVG URL is forbidden: {ref[:120]}")
        if local == "style":
            css = element.text or ""
            if "\\" in css or re.search(r"@import|https?:|file:|javascript:|expression\s*\(", css, flags=re.I):
                errors.append("External or active stylesheet content is forbidden")
            for url in re.findall(r"url\(([^)]+)\)", css, flags=re.I):
                if not url.strip(" \t\r\n\"'").startswith("#"):
                    errors.append("External stylesheet URL is forbidden")
    return errors


def png_record(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Missing PNG signature")
    offset, chunks = 8, []
    singleton_seen: set[bytes] = set()
    width = height = None
    physical_dpi = None
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise ValueError("Truncated PNG chunk")
        payload = data[offset + 8:offset + 8 + length]
        crc = struct.unpack(">I", data[offset + 8 + length:end])[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != crc:
            raise ValueError(f"PNG CRC mismatch in {kind!r}")
        chunks.append(kind.decode("ascii", errors="replace"))
        if kind in {b"IHDR", b"pHYs", b"IEND"}:
            if kind in singleton_seen:
                raise ValueError(f"Duplicate singleton PNG chunk {kind!r}")
            singleton_seen.add(kind)
        if kind == b"IHDR":
            width, height = struct.unpack(">II", payload[:8])
            if width < 1 or height < 1:
                raise ValueError("Invalid PNG dimensions")
        elif kind == b"pHYs" and length == 9:
            xppm, yppm, unit = struct.unpack(">IIB", payload)
            if unit == 1:
                dpi_x, dpi_y = xppm * 0.0254, yppm * 0.0254
                if abs(dpi_x - dpi_y) > 0.02:
                    raise ValueError("PNG X/Y physical dpi values differ")
                physical_dpi = round(dpi_x, 3)
        offset = end
        if kind == b"IEND":
            if length != 0 or offset != len(data):
                raise ValueError("Invalid or trailing data after PNG IEND")
            break
    else:
        raise ValueError("PNG has no IEND")
    if "IHDR" not in chunks or "IDAT" not in chunks:
        raise ValueError("PNG lacks IHDR or IDAT")
    return {"valid": True, "pixel_width": width, "pixel_height": height, "physical_dpi": physical_dpi, "chunks": chunks}


def set_png_dpi(path: Path, dpi: int) -> None:
    """Replace all pHYs metadata with one standards-based block; pixels are unchanged."""
    data = path.read_bytes()
    png_record(path)  # validate before transformation
    ppm = round(dpi / 0.0254)
    payload = struct.pack(">IIB", ppm, ppm, 1)
    chunk = struct.pack(">I", 9) + b"pHYs" + payload + struct.pack(">I", zlib.crc32(b"pHYs" + payload) & 0xFFFFFFFF)
    output = bytearray(data[:8])
    offset = 8
    inserted = False
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        end = offset + 12 + length
        kind = data[offset + 4:offset + 8]
        if kind != b"pHYs":
            output.extend(data[offset:end])
        if kind == b"IHDR" and not inserted:
            output.extend(chunk)
            inserted = True
        offset = end
    path.write_bytes(bytes(output))
    measured = png_record(path)
    if measured.get("physical_dpi") is None or abs(measured["physical_dpi"] - dpi) > 0.01 or measured["chunks"].count("pHYs") != 1:
        raise ValueError("Failed to write unique, correct PNG physical dpi metadata")


def pdf_record(path: Path, expected_dimensions: tuple[float, float] | None = None) -> dict[str, Any]:
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:] or b"startxref" not in data:
        raise ValueError("PDF header, startxref, or final EOF marker is missing/truncated")
    exe = shutil.which("pdfinfo")
    if not exe:
        raise ValueError("pdfinfo is required to certify PDF page count and geometry; preserve SVG and report export verification unavailable")
    ok, output = run_command([exe, str(path)])
    if not ok:
        raise ValueError("pdfinfo could not parse exported PDF: " + output[-500:])
    pages = re.search(r"^Pages:\s+(\d+)", output, flags=re.M)
    size = re.search(r"^Page size:\s+([0-9.]+)\s+x\s+([0-9.]+)\s+pts", output, flags=re.M)
    rotation = re.search(r"^Page rot:\s+(\d+)", output, flags=re.M)
    page_count = int(pages.group(1)) if pages else None
    if page_count != 1 or not size:
        raise ValueError(f"Expected one measurable SVG-matched PDF page, got pages={page_count}, size={size.group(0) if size else None}")
    if rotation and int(rotation.group(1)) != 0:
        raise ValueError("Rotated PDF page requires explicit review and is not SVG-matched")
    measured_w, measured_h = float(size.group(1)), float(size.group(2))
    if expected_dimensions:
        expected_w, expected_h = expected_dimensions[0] * 72 / 96, expected_dimensions[1] * 72 / 96
        tolerance_w, tolerance_h = max(2.0, expected_w * 0.02), max(2.0, expected_h * 0.02)
        if abs(measured_w - expected_w) > tolerance_w or abs(measured_h - expected_h) > tolerance_h:
            raise ValueError(f"PDF page {measured_w}x{measured_h}pt differs from SVG-derived {expected_w}x{expected_h}pt")
    return {"valid": True, "page_count": 1, "page_geometry": f"{measured_w} x {measured_h} pts", "page_width_pt": measured_w, "page_height_pt": measured_h, "pdfinfo": output[-5000:]}


def inspect_pdf_fonts(path: Path) -> dict[str, Any]:
    exe = shutil.which("pdffonts")
    if not exe:
        return {"status": "not_checked", "reason": "pdffonts unavailable; embedding is not claimed"}
    ok, output = run_command([exe, str(path)])
    if not ok:
        return {"status": "check_failed", "detail": output}
    lines = [line for line in output.splitlines() if line.strip()]
    values = []
    for line in lines[2:]:
        columns = line.split()
        if len(columns) >= 5:
            values.append(columns[-4])
    return {"status": "checked", "pdffonts_output": output[-6000:], "all_fonts_embedded": bool(values) and all(v.lower() == "yes" for v in values)}


def renderer_candidates(requested: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if requested == "none":
        return []
    if requested in {"auto", "cairosvg"} and importlib.util.find_spec("cairosvg") is not None:
        found.append(("cairosvg", "python-module"))
    if requested in {"auto", "inkscape"}:
        exe = shutil.which("inkscape")
        if exe:
            found.append(("inkscape", exe))
    if requested in {"auto", "rsvg-convert"}:
        exe = shutil.which("rsvg-convert")
        if exe:
            found.append(("rsvg-convert", exe))
    if requested in {"auto", "chromium"}:
        for name in ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge"):
            exe = shutil.which(name)
            if exe:
                found.append(("chromium", exe))
                break
    return found


def renderer_version(name: str, executable: str) -> str:
    if name == "cairosvg":
        try:
            import cairosvg  # type: ignore
            return str(cairosvg.__version__)
        except Exception:
            return "unknown"
    ok, output = run_command([executable, "--version"], timeout=20)
    return output.splitlines()[0] if ok and output else "unknown"


def render_one(name: str, executable: str, source: Path, target: Path, fmt: str, png_width: int, dimensions: tuple[float, float], work: Path) -> tuple[bool, str, list[str]]:
    if name == "cairosvg":
        try:
            import cairosvg  # type: ignore
            kwargs: dict[str, Any] = {"url": str(source), "write_to": str(target)}
            if fmt == "png":
                kwargs["output_width"] = png_width
                cairosvg.svg2png(**kwargs)
            else:
                cairosvg.svg2pdf(**kwargs)
            return True, "CairoSVG export completed", ["cairosvg"]
        except Exception as exc:
            return False, f"CairoSVG {type(exc).__name__}: {exc}", ["cairosvg"]
    if name == "inkscape":
        command = [executable, str(source), f"--export-type={fmt}", f"--export-filename={target}"]
        if fmt == "png":
            command.append(f"--export-width={png_width}")
    elif name == "rsvg-convert":
        command = [executable, "-f", fmt, "-o", str(target)]
        if fmt == "png":
            command.extend(["-w", str(png_width)])
        command.append(str(source))
    else:
        page_w, page_h = dimensions
        common = [executable, "--headless", "--disable-gpu", "--disable-background-networking", "--disable-extensions", "--no-sandbox"]
        if fmt == "pdf":
            html = work / "print.html"
            html.write_text("<!doctype html><meta charset='utf-8'><style>" + f"@page{{size:{page_w}px {page_h}px;margin:0}}html,body{{margin:0;width:{page_w}px;height:{page_h}px;overflow:hidden}}img{{display:block;width:{page_w}px;height:{page_h}px}}" + "</style>" + f'<img src="{source.as_uri()}">', encoding="utf-8")
            command = common + ["--no-pdf-header-footer", f"--print-to-pdf={target}", html.as_uri()]
        else:
            command = common + ["--hide-scrollbars", "--force-device-scale-factor=1", f"--window-size={png_width},{max(1, round(png_width * page_h / page_w))}", f"--screenshot={target}", source.as_uri()]
    ok, detail = run_command(command, timeout=120)
    return ok, detail, command


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--formats", default="png,pdf")
    parser.add_argument("--png-width", type=int, default=2400, help="Minimum width; dpi may require more pixels")
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--renderer", choices=["auto", "none", "cairosvg", "inkscape", "rsvg-convert", "chromium"], default="auto")
    parser.add_argument("--report", help="Default: OUTPUT_DIR/export_check.json")
    args = parser.parse_args()
    source, output_dir = Path(args.input).resolve(), Path(args.output_dir).resolve()
    report_path = Path(args.report).resolve() if args.report else output_dir / "export_check.json"
    formats = list(dict.fromkeys(x.strip().lower() for x in args.formats.split(",") if x.strip()))
    report: dict[str, Any] = {"tool": "export_svg", "tool_version": TOOL_VERSION, "status": "failed", "source": source.name, "source_sha256": None, "exports": [], "errors": [], "native_visual_review": "pending"}

    def finish(code: int) -> int:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".export-report-", dir=report_path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp_name, report_path)
        print(json.dumps({"status": report["status"], "exports": report["exports"], "errors": report["errors"], "report": str(report_path)}, ensure_ascii=False))
        return code

    try:
        if not formats or any(f not in {"png", "pdf"} for f in formats):
            raise ValueError("formats must contain only png and/or pdf")
        if not 100 <= args.png_width <= 30000 or not 300 <= args.dpi <= 1200:
            raise ValueError("png-width must be 100..30000 and dpi must be 300..1200")
        if same_file(source, report_path):
            raise ValueError("Report path aliases the source SVG")
        raw_svg = source.read_text(encoding="utf-8-sig")
        if re.search(r"<!DOCTYPE|<\?xml-stylesheet", raw_svg, flags=re.I):
            raise ValueError("DOCTYPE and XML stylesheet processing instructions are forbidden for safe export")
        root = ET.fromstring(raw_svg)
        dimensions = svg_dimensions(root)
        if not dimensions:
            raise ValueError("SVG needs finite width/height or viewBox dimensions")
        safety = validate_svg_safety(root)
        if safety:
            raise ValueError("; ".join(safety))
        report["source_sha256"] = sha256(source)
        report["svg_dimensions_px"] = {"width": dimensions[0], "height": dimensions[1]}
    except (OSError, ValueError, ET.ParseError) as exc:
        report["errors"].append({"code": "invalid_input", "message": str(exc)})
        return finish(2)

    candidates = renderer_candidates(args.renderer)
    if not candidates:
        report["status"] = "unavailable"
        report["errors"].append({"code": "renderer_unavailable", "message": "No requested local renderer is available"})
        return finish(2)
    output_dir.mkdir(parents=True, exist_ok=True)
    targets = {fmt: output_dir / f"{source.stem}.{fmt}" for fmt in formats}
    for target in targets.values():
        if same_file(source, target) or same_file(report_path, target) or report_path == target:
            report["errors"].append({"code": "path_alias", "message": f"Unsafe output/report alias: {target}"})
            return finish(2)
    png_width = max(args.png_width, math.ceil(dimensions[0] * args.dpi / 96)) if "png" in formats else args.png_width
    if png_width > 30000:
        report["errors"].append({"code": "png_width_limit", "message": f"300+ dpi requires {png_width}px, above the 30000px safety limit"})
        return finish(2)
    report["effective_settings"] = {"formats": formats, "png_width": png_width, "requested_dpi": args.dpi}

    with tempfile.TemporaryDirectory(prefix=".svg-export-", dir=output_dir) as temp_dir:
        work = Path(temp_dir)
        for fmt in formats:
            errors = []
            for name, executable in candidates:
                temp_target = work / f"render.{fmt}"
                temp_target.unlink(missing_ok=True)
                ok, detail, command = render_one(name, executable, source, temp_target, fmt, png_width, dimensions, work)
                if not ok or not temp_target.is_file():
                    errors.append({"renderer": name, "message": detail or "renderer produced no file"})
                    continue
                try:
                    if fmt == "png":
                        set_png_dpi(temp_target, args.dpi)
                        record = png_record(temp_target)
                        expected_height = round(png_width * dimensions[1] / dimensions[0])
                        if abs(record["pixel_height"] - expected_height) > max(3, expected_height * 0.01):
                            raise ValueError(f"PNG aspect ratio differs from SVG: {record}")
                        record["effective_dpi"] = record["pixel_width"] / (dimensions[0] / 96)
                        if record["effective_dpi"] + 0.1 < args.dpi:
                            raise ValueError("Effective PNG dpi is below requested dpi")
                    else:
                        record = pdf_record(temp_target, dimensions)
                        record["fonts"] = inspect_pdf_fonts(temp_target)
                    record.update({"format": fmt, "path": targets[fmt].name, "bytes": temp_target.stat().st_size, "sha256": sha256(temp_target), "renderer": name, "renderer_version": renderer_version(name, executable), "renderer_message": detail[-1000:], "effective_command": command})
                    os.replace(temp_target, targets[fmt])
                    report["exports"].append(record)
                    break
                except (OSError, ValueError) as exc:
                    errors.append({"renderer": name, "message": str(exc)})
            if not any(e["format"] == fmt and e["path"] == targets[fmt].name for e in report["exports"]):
                report["errors"].append({"code": "export_failed", "format": fmt, "attempts": errors})
    report["status"] = "success" if len(report["exports"]) == len(formats) else ("partial" if report["exports"] else "failed")
    return finish(0 if report["status"] == "success" else 2)


if __name__ == "__main__":
    raise SystemExit(main())
