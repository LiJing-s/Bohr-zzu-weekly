#!/usr/bin/env python3
"""Really render an editable SVG to PNG/PDF and verify the resulting files."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"


class RendererUnavailable(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def inspect_svg(path: Path) -> tuple[ET.Element, dict[str, Any], list[str]]:
    tree = ET.parse(path)
    root = tree.getroot()
    if local_name(root.tag) != "svg":
        raise ValueError("Input root is not SVG.")
    elements = list(root.iter())
    ids = [element.attrib["id"] for element in elements if "id" in element.attrib]
    duplicates = sorted({value for value in ids if ids.count(value) > 1})
    if duplicates:
        raise ValueError(f"Duplicate SVG IDs: {duplicates}")
    text_count = sum(1 for element in elements if local_name(element.tag) == "text")
    image_count = sum(1 for element in elements if local_name(element.tag) == "image")
    warnings = []
    if text_count == 0:
        warnings.append("No editable SVG text elements were found.")
    if image_count:
        warnings.append(f"{image_count} embedded image element(s) limit editability.")
    view_box = root.attrib.get("viewBox", "")
    numbers = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", view_box)
    if len(numbers) == 4:
        width = float(numbers[2])
        height = float(numbers[3])
    else:
        width_text = root.attrib.get("width", "1200")
        height_text = root.attrib.get("height", "700")
        width_match = re.match(r"[-+]?(?:\d+\.?\d*|\.\d+)", width_text)
        height_match = re.match(r"[-+]?(?:\d+\.?\d*|\.\d+)", height_text)
        if not width_match or not height_match:
            raise ValueError("Cannot determine SVG dimensions; add viewBox or numeric width/height.")
        width = float(width_match.group(0))
        height = float(height_match.group(0))
    if width <= 0 or height <= 0:
        raise ValueError("SVG dimensions must be positive.")
    checks = {
        "parseable": True,
        "width": width,
        "height": height,
        "viewBox": view_box or None,
        "element_count": len(elements),
        "editable_text_elements": text_count,
        "group_elements": sum(1 for element in elements if local_name(element.tag) == "g"),
        "embedded_raster_images": image_count,
        "unique_id_count": len(set(ids)),
        "duplicate_ids": duplicates,
    }
    return root, checks, warnings


def browser_candidate(explicit: str | None) -> str | None:
    if explicit:
        resolved = shutil.which(explicit)
        candidate = Path(resolved or explicit)
        return str(candidate) if candidate.is_file() else None
    for name in ("chromium", "chromium-browser", "google-chrome", "msedge"):
        resolved = shutil.which(name)
        if resolved:
            return resolved
    return None


def choose_renderer(requested: str, browser: str | None, warnings: list[str]) -> dict[str, Any]:
    if requested in {"auto", "cairosvg"}:
        if importlib.util.find_spec("cairosvg"):
            try:
                module = importlib.import_module("cairosvg")
                return {"kind": "cairosvg", "module": module, "version": getattr(module, "__version__", "unknown")}
            except Exception as exc:
                if requested == "cairosvg":
                    raise RendererUnavailable(f"CairoSVG import failed: {exc}") from exc
                warnings.append(f"CairoSVG was present but could not be imported: {exc}")
        elif requested == "cairosvg":
            raise RendererUnavailable("CairoSVG is not installed; no installation was attempted.")
    if requested in {"auto", "rsvg-convert"}:
        executable = shutil.which("rsvg-convert")
        if executable:
            return {"kind": "rsvg-convert", "executable": executable}
        if requested == "rsvg-convert":
            raise RendererUnavailable("rsvg-convert is not available in PATH.")
    if requested in {"auto", "inkscape"}:
        executable = shutil.which("inkscape")
        if executable:
            return {"kind": "inkscape", "executable": executable}
        if requested == "inkscape":
            raise RendererUnavailable("Inkscape is not available in PATH.")
    if requested in {"auto", "chromium"}:
        executable = browser_candidate(browser)
        if executable:
            return {"kind": "chromium", "executable": executable}
        raise RendererUnavailable("No Chromium-compatible browser was found; pass --browser if one is installed outside PATH.")
    raise RendererUnavailable(f"Unsupported renderer: {requested}")


def run_command(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "no diagnostic output").strip()[-2000:]
        raise RuntimeError(f"Command exited {completed.returncode}: {detail}")
    return completed


def render_with_browser(executable: str, source: Path, target: Path, fmt: str, width: int, height: int) -> None:
    with tempfile.TemporaryDirectory(prefix="svg-render-profile-") as profile:
        command = [
            executable,
            "--headless",
            "--disable-gpu",
            "--disable-background-networking",
            "--disable-extensions",
            "--no-first-run",
            "--allow-file-access-from-files",
            "--hide-scrollbars",
            "--run-all-compositor-stages-before-draw",
            f"--user-data-dir={profile}",
        ]
        if os.name != "nt":
            command.append("--no-sandbox")
        if fmt == "png":
            command.extend([f"--screenshot={target}", f"--window-size={width},{height}"])
        else:
            command.extend([f"--print-to-pdf={target}", "--no-pdf-header-footer"])
        command.append(source.resolve().as_uri())
        run_command(command)
        deadline = time.monotonic() + 10
        while not target.is_file() and time.monotonic() < deadline:
            time.sleep(0.2)
        if not target.is_file():
            raise RuntimeError(f"Browser returned success but did not create {target}.")


def render_one(renderer: dict[str, Any], source: Path, target: Path, fmt: str, width: int, height: int) -> None:
    kind = renderer["kind"]
    if kind == "cairosvg":
        module = renderer["module"]
        if fmt == "png":
            module.svg2png(url=str(source), write_to=str(target), output_width=width, output_height=height)
        else:
            module.svg2pdf(url=str(source), write_to=str(target))
    elif kind == "rsvg-convert":
        command = [renderer["executable"], "-f", fmt, "-o", str(target)]
        if fmt == "png":
            command.extend(["-w", str(width), "-h", str(height)])
        command.append(str(source))
        run_command(command)
    elif kind == "inkscape":
        command = [renderer["executable"], str(source), f"--export-type={fmt}", f"--export-filename={target}"]
        if fmt == "png":
            command.extend([f"--export-width={width}", f"--export-height={height}"])
        run_command(command)
    elif kind == "chromium":
        render_with_browser(renderer["executable"], source, target, fmt, width, height)
    else:
        raise RuntimeError(f"Unknown renderer kind: {kind}")
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(f"Renderer did not create a non-empty {fmt} file.")


def verify_png(path: Path, expected_width: int, expected_height: int) -> dict[str, Any]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("PNG magic bytes are absent.")
    offset = 8
    chunks: list[tuple[bytes, bytes]] = []
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        end = offset + 12 + length
        if end > len(data):
            raise ValueError("PNG chunk extends beyond file size.")
        chunk_data = data[offset + 8 : offset + 8 + length]
        expected_crc = struct.unpack(">I", data[offset + 8 + length : end])[0]
        actual_crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise ValueError(f"PNG CRC mismatch in {chunk_type!r}.")
        chunks.append((chunk_type, chunk_data))
        offset = end
        if chunk_type == b"IEND":
            break
    ihdr = next((payload for kind, payload in chunks if kind == b"IHDR"), None)
    if not ihdr or len(ihdr) != 13:
        raise ValueError("PNG IHDR is missing or invalid.")
    width, height = struct.unpack(">II", ihdr[:8])
    if width <= 0 or height <= 0:
        raise ValueError("PNG dimensions are zero.")
    if (width, height) != (expected_width, expected_height):
        raise ValueError(f"PNG dimensions {width}x{height} differ from requested {expected_width}x{expected_height}.")
    idat = b"".join(payload for kind, payload in chunks if kind == b"IDAT")
    if not idat or not any(kind == b"IEND" for kind, _ in chunks):
        raise ValueError("PNG IDAT or IEND is missing.")
    decompressed = zlib.decompress(idat)
    if not decompressed:
        raise ValueError("PNG image stream is empty.")
    return {
        "status": "verified",
        "magic": "PNG",
        "pixel_width": width,
        "pixel_height": height,
        "chunk_crc": "pass",
        "idat_decompression": "pass",
        "decompressed_image_bytes": len(decompressed),
    }


def pdf_page_count(data: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?!s)\b", data))


def pdf_media_box(data: bytes) -> list[float] | None:
    match = re.search(
        rb"/MediaBox\s*\[\s*([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s+([-+0-9.]+)\s*\]",
        data,
    )
    return [float(value) for value in match.groups()] if match else None


def verify_pdf(path: Path) -> tuple[dict[str, Any], list[str]]:
    data = path.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("PDF magic bytes are absent.")
    if b"%%EOF" not in data[-2048:]:
        raise ValueError("PDF EOF marker is absent near the end of file.")
    warnings: list[str] = []
    pages = pdf_page_count(data)
    open_check = "unverified"
    if importlib.util.find_spec("pypdf"):
        try:
            reader = importlib.import_module("pypdf").PdfReader(str(path))
            pages = len(reader.pages)
            open_check = "pypdf parse"
        except Exception as exc:
            raise ValueError(f"pypdf could not open PDF: {exc}") from exc
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        with tempfile.TemporaryDirectory(prefix="pdf-open-check-") as temp_dir:
            prefix = Path(temp_dir) / "first-page"
            run_command([pdftoppm, "-f", "1", "-l", "1", "-singlefile", "-png", str(path), str(prefix)], timeout=90)
            rendered = prefix.with_suffix(".png")
            if not rendered.is_file():
                raise ValueError("pdftoppm did not produce a first-page preview.")
            probe = verify_png(rendered, *png_dimensions(rendered))
            open_check = f"pdftoppm first-page render ({probe['pixel_width']}x{probe['pixel_height']})"
    elif open_check == "unverified":
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            with tempfile.TemporaryDirectory(prefix="pdf-open-check-") as temp_dir:
                output = Path(temp_dir) / "first-page.txt"
                run_command([pdftotext, "-f", "1", "-l", "1", str(path), str(output)], timeout=60)
                open_check = "pdftotext first-page parse"
    if pages < 1:
        raise ValueError("PDF page count could not be established.")
    if open_check == "unverified":
        warnings.append("PDF structure and page count passed, but no pypdf/pdftoppm/pdftotext opener was available.")
    media_box = pdf_media_box(data)
    page_size = [media_box[2] - media_box[0], media_box[3] - media_box[1]] if media_box else None
    return {
        "status": "verified" if open_check != "unverified" else "partial",
        "magic": "PDF",
        "eof_marker": True,
        "page_count": pages,
        "media_box_points": media_box,
        "page_size_points": page_size,
        "openability_check": open_check,
    }, warnings


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 24:
        raise ValueError("Cannot read PNG dimensions.")
    return struct.unpack(">II", data[16:24])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--name", default="figure")
    parser.add_argument("--formats", default="png,pdf", help="Comma-separated subset of png,pdf")
    parser.add_argument("--renderer", choices=("auto", "cairosvg", "rsvg-convert", "inkscape", "chromium"), default="auto")
    parser.add_argument("--browser", help="Explicit browser executable when not in PATH")
    parser.add_argument("--width", type=int, help="PNG pixel width; defaults to SVG viewBox width")
    parser.add_argument("--height", type=int, help="PNG pixel height; defaults to SVG viewBox height")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--overwrite", action="store_true", help="Replace only this command's named render outputs and report")
    args = parser.parse_args()
    formats = list(dict.fromkeys(value.strip().lower() for value in args.formats.split(",") if value.strip()))
    if not formats or any(fmt not in {"png", "pdf"} for fmt in formats):
        parser.error("--formats must be a non-empty comma-separated subset of png,pdf")
    report_path = args.report or args.output_dir / f"{args.name}-render-report.json"
    targets = {fmt: args.output_dir / f"{args.name}.{fmt}" for fmt in formats}
    if args.svg.resolve() in {path.resolve() for path in targets.values()} or args.svg.resolve() == report_path.resolve():
        parser.error("Render outputs/report must not overwrite input SVG")
    if report_path.resolve() in {path.resolve() for path in targets.values()}:
        parser.error("--report must be separate from PNG/PDF outputs")
    if not args.overwrite:
        existing = [str(path) for path in [*targets.values(), report_path] if path.exists()]
        if existing:
            print(f"Refusing to overwrite existing outputs without --overwrite: {existing}", file=sys.stderr)
            return 1
    try:
        args.output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"Cannot create output directory: {exc}", file=sys.stderr)
        return 1
    base_report: dict[str, Any] = {
        "status": "partial",
        "scope": "Real rendering and file-integrity checks only; scientific correctness and visual/font inspection remain separate.",
        "source_svg": str(args.svg),
        "source_sha256": sha256_file(args.svg) if args.svg.is_file() else None,
        "requested_formats": formats,
        "artifacts": {},
        "warnings": [],
        "errors": [],
    }
    try:
        _, svg_checks, svg_warnings = inspect_svg(args.svg)
        base_report["svg_checks"] = svg_checks
        base_report["warnings"].extend(svg_warnings)
        width = args.width or int(round(svg_checks["width"]))
        height = args.height or int(round(svg_checks["height"]))
        if width <= 0 or height <= 0 or width > 20000 or height > 20000:
            raise ValueError("PNG dimensions must be between 1 and 20000 pixels.")
        renderer = choose_renderer(args.renderer, args.browser, base_report["warnings"])
        base_report["renderer"] = {key: value for key, value in renderer.items() if key != "module"}
        for fmt in formats:
            target = targets[fmt]
            if target.exists() and args.overwrite:
                target.unlink()
            try:
                render_one(renderer, args.svg.resolve(), target.resolve(), fmt, width, height)
                if fmt == "pdf" and renderer["kind"] == "chromium":
                    base_report["warnings"].append("Chromium print-to-PDF is paginated; verify MediaBox against any required physical dimensions.")
                if fmt == "png":
                    checks: dict[str, Any] = verify_png(target, width, height)
                    verification_warnings: list[str] = []
                else:
                    checks, verification_warnings = verify_pdf(target)
                base_report["warnings"].extend(verification_warnings)
                checks.update({"path": str(target), "bytes": target.stat().st_size, "sha256": sha256_file(target)})
                base_report["artifacts"][fmt] = checks
                if checks["status"] != "verified":
                    base_report["errors"].append({"code": "verification_incomplete", "format": fmt, "message": f"{fmt} was rendered but not fully verified."})
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, zlib.error) as exc:
                artifact: dict[str, Any] = {"status": "failed", "path": str(target), "error": str(exc)}
                if target.is_file():
                    artifact.update({"bytes": target.stat().st_size, "sha256": sha256_file(target)})
                base_report["artifacts"][fmt] = artifact
                base_report["errors"].append({"code": "render_or_verify_failed", "format": fmt, "message": str(exc)})
        base_report["status"] = "complete" if not base_report["errors"] else "partial"
        write_json(report_path, base_report)
        print(json.dumps(base_report, ensure_ascii=False, indent=2), file=sys.stdout if not base_report["errors"] else sys.stderr)
        return 0 if not base_report["errors"] else 4
    except RendererUnavailable as exc:
        base_report["errors"].append({"code": "renderer_unavailable", "message": str(exc)})
        base_report["limitation"] = "Editable SVG is preserved; requested raster/vector exports were not produced."
        write_json(report_path, base_report)
        print(json.dumps(base_report, ensure_ascii=False, indent=2), file=sys.stderr)
        return 3
    except (OSError, ValueError, ET.ParseError) as exc:
        base_report["errors"].append({"code": "invalid_svg_or_output", "message": str(exc)})
        write_json(report_path, base_report)
        print(json.dumps(base_report, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
