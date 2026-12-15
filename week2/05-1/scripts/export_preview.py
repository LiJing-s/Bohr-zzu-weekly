#!/usr/bin/env python3
"""Render final SVG to real PNG/PDF and record only checks actually run.

Backends: CairoSVG, Inkscape, librsvg, Chromium/Chrome/Edge, then pdftoppm
for PDF-to-PNG recovery. No dependencies are installed automatically.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
from quality_checks import coverage_report, evidence_semantics, legend_consistency


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def valid_file(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def artifact(path: Path) -> dict[str, Any]:
    exists = valid_file(path)
    return {"path": str(path), "exists": exists, "bytes": path.stat().st_size if path.is_file() else 0, "sha256": sha256(path) if exists else None}


def run(command: list[str], timeout: int = 120, stdout_limit: int = 2000) -> dict[str, Any]:
    try:
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return {"command": command, "returncode": proc.returncode, "stderr": proc.stderr[-2000:], "stdout": proc.stdout[-stdout_limit:]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": command, "returncode": None, "stderr": str(exc), "stdout": ""}


def browser_candidates(explicit: str | None) -> list[str]:
    candidates = [explicit, os.environ.get("CHROME_BIN"), os.environ.get("CHROMIUM_BIN")]
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge", "microsoft-edge"):
        candidates.append(shutil.which(name))
    if platform.system() == "Windows":
        candidates.extend([
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ])
    return list(dict.fromkeys(str(p) for p in candidates if p and Path(p).is_file()))


def svg_geometry(svg_text: str, dpi: int) -> dict[str, Any]:
    root = re.search(r"<svg\b[^>]*>", svg_text)
    if not root:
        raise ValueError("No SVG root element")
    tag = root.group(0)
    width = re.search(r'\bwidth="([^"]+)"', tag)
    height = re.search(r'\bheight="([^"]+)"', tag)
    viewbox = re.search(r'\bviewBox="([^"]+)"', tag)
    w, h = width.group(1) if width else "", height.group(1) if height else ""
    a4 = w.endswith("mm") and h.endswith("mm")
    if a4:
        mm_w, mm_h = float(w[:-2]), float(h[:-2])
        px_w, px_h = round(mm_w / 25.4 * dpi), round(mm_h / 25.4 * dpi)
        page_css = f"{mm_w}mm {mm_h}mm"
        effective_dpi = px_w / (mm_w / 25.4)
    else:
        if viewbox:
            values = [float(v) for v in re.split(r"[ ,]+", viewbox.group(1).strip())]
            ratio = values[2] / values[3]
        else:
            ratio = 16 / 9
        px_w = 3200
        px_h = round(px_w / ratio)
        mm_w = mm_h = None
        page_css = f"{px_w / 2}px {px_h / 2}px"
        effective_dpi = None
    return {"width_px": px_w, "height_px": px_h, "page_css": page_css, "mm_width": mm_w, "mm_height": mm_h, "effective_dpi": effective_dpi}


def wrapper_html(svg_text: str, geometry: dict[str, Any], probe: bool = False) -> str:
    body = re.sub(r"^\s*<\?xml[^>]*>\s*", "", svg_text)
    probe_script = ""
    if probe:
        probe_script = r"""
<script>
(function () {
  const svg = document.querySelector('svg');
  const vb = svg.viewBox.baseVal;
  const overflow = [];
  let count = 0;
  document.querySelectorAll('text').forEach(function (el) {
    count += 1;
    const b = el.getBBox();
    if (b.x < -0.5 || b.y < -0.5 || b.x + b.width > vb.width + 0.5 || b.y + b.height > vb.height + 0.5) {
      overflow.push({text: el.textContent, x: b.x, y: b.y, width: b.width, height: b.height});
    }
  });
  const pre = document.createElement('pre');
  pre.id = 'bbox-report';
  pre.textContent = JSON.stringify({method: 'browser SVGTextElement.getBBox()', text_elements: count, overflow: overflow, viewBox: {width: vb.width, height: vb.height}});
  document.body.appendChild(pre);
}());
</script>
"""
    return f"""<!doctype html><html><head><meta charset=\"utf-8\"><style>
@page {{ size: {geometry['page_css']}; margin: 0; }}
html, body {{ margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background: #FFFFFF; }}
svg {{ display: block; width: 100vw !important; height: 100vh !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
#bbox-report {{ display: none; }}
</style></head><body>{body}{probe_script}</body></html>"""


def png_dimensions(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            return None
        return struct.unpack(">II", header[16:24])
    except OSError:
        return None


def inspect_pdf_page(path: Path, expected: dict[str, Any]) -> dict[str, Any]:
    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo and path.is_file():
        result = run([pdfinfo, str(path)], timeout=30)
        match = re.search(r"Page size:\s+([0-9.]+) x ([0-9.]+) pts", result["stdout"])
        if result["returncode"] == 0 and match:
            w_pt, h_pt = float(match.group(1)), float(match.group(2))
            detail: dict[str, Any] = {"width_pt": w_pt, "height_pt": h_pt, "method": "pdfinfo"}
            if expected["mm_width"]:
                w_mm, h_mm = w_pt * 25.4 / 72, h_pt * 25.4 / 72
                detail.update({"width_mm": w_mm, "height_mm": h_mm})
                ok = abs(w_mm - expected["mm_width"]) < 2 and abs(h_mm - expected["mm_height"]) < 2
                return {"status": "pass" if ok else "fail", "method": "measured: pdfinfo", "detail": detail}
            return {"status": "pass", "method": "measured: pdfinfo", "detail": detail}
        return {"status": "fail", "method": "pdfinfo", "detail": result["stderr"] or "Page size not found"}
    try:
        payload = path.read_bytes()
        match = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)\s+([0-9.]+)\s*\]", payload)
        if match:
            w_pt, h_pt = float(match.group(1)), float(match.group(2))
            if expected["mm_width"]:
                w_mm, h_mm = w_pt * 25.4 / 72, h_pt * 25.4 / 72
                ok = abs(w_mm - expected["mm_width"]) < 2 and abs(h_mm - expected["mm_height"]) < 2
                return {"status": "pass" if ok else "fail", "method": "measured: PDF MediaBox", "detail": {"width_mm": w_mm, "height_mm": h_mm}}
            return {"status": "pass", "method": "measured: PDF MediaBox", "detail": {"width_pt": w_pt, "height_pt": h_pt}}
    except OSError:
        pass
    return {"status": "not_checked", "method": "pdfinfo unavailable and MediaBox not readable", "detail": None}


def inspect_pdf_font_objects(path: Path) -> dict[str, Any]:
    """Inspect simple PDF font dictionaries, including Skia Type 3 fonts.

    This is a bounded fallback, not a full PDF parser. Type 3 fonts embed glyph
    procedures in CharProcs instead of FontFile/FontFile2/FontFile3 streams.
    """
    try:
        payload = path.read_bytes()
        objects: dict[tuple[int, int], bytes] = {}
        for match in re.finditer(rb"(?m)(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj\b", payload, re.S):
            body = match.group(3).strip()
            if body.startswith(b"<<"):
                objects[(int(match.group(1)), int(match.group(2)))] = body
        descriptors = {key: body for key, body in objects.items() if re.search(rb"/Type\s*/FontDescriptor\b", body)}
        font_objects = [(key, body) for key, body in objects.items() if re.search(rb"/Type\s*/Font\b", body)]
        if not font_objects:
            return {"status": "not_checked", "method": "bounded PDF object inspection found no font dictionaries", "detail": None}
        rows, unsupported = [], []
        for key, body in sorted(font_objects):
            subtype_match = re.search(rb"/Subtype\s*/([A-Za-z0-9]+)", body)
            subtype = subtype_match.group(1).decode("ascii") if subtype_match else "unknown"
            direct_descriptor = re.search(rb"/FontDescriptor\s+(\d+)\s+(\d+)\s+R", body)
            descriptor = descriptors.get((int(direct_descriptor.group(1)), int(direct_descriptor.group(2)))) if direct_descriptor else None
            if descriptor is None and subtype == "Type0":
                descendant = re.search(rb"/DescendantFonts\s*\[\s*(\d+)\s+(\d+)\s+R", body)
                if descendant:
                    descendant_body = objects.get((int(descendant.group(1)), int(descendant.group(2))), b"")
                    ref = re.search(rb"/FontDescriptor\s+(\d+)\s+(\d+)\s+R", descendant_body)
                    descriptor = descriptors.get((int(ref.group(1)), int(ref.group(2)))) if ref else None
            name_match = re.search(rb"/BaseFont\s*/([^\s/<>()\[\]]+)", body)
            if not name_match and descriptor:
                name_match = re.search(rb"/FontName\s*/([^\s/<>()\[\]]+)", descriptor)
            name = name_match.group(1).decode("latin1") if name_match else "unknown"
            if subtype == "Type3":
                embedded = bool(re.search(rb"/CharProcs\s*(?:<<|\d+\s+\d+\s+R)", body))
                basis = "Type3 CharProcs glyph programs"
            else:
                embedded = bool(descriptor and re.search(rb"/FontFile(?:2|3)?\b", descriptor))
                basis = "FontFile/FontFile2/FontFile3 in FontDescriptor"
            if descriptor is None and subtype != "Type3":
                embedded = False
            rows.append({"object": f"{key[0]} {key[1]}", "name": name, "subtype": subtype, "embedded": embedded, "basis": basis})
            if subtype not in ("Type3", "Type0", "Type1", "TrueType", "CIDFontType0", "CIDFontType2"):
                unsupported.append(f"{key[0]} {key[1]}: {subtype}")
        nonembedded = [row for row in rows if not row["embedded"]]
        if unsupported:
            return {"status": "warn", "method": "bounded PDF object inspection", "detail": {"fonts": rows, "unsupported_subtypes": unsupported}}
        return {
            "status": "fail" if nonembedded else "pass",
            "method": "measured: PDF font dictionaries and Type3 CharProcs/FontFile objects",
            "detail": {"fonts": rows, "nonembedded": nonembedded, "font_count": len(rows), "parser_scope": "Direct PDF objects; Type0 with one direct descendant; no object-stream parser"},
        }
    except (OSError, ValueError) as exc:
        return {"status": "not_checked", "method": "bounded PDF font object inspection failed", "detail": str(exc)}


def inspect_fonts(path: Path) -> dict[str, Any]:
    pdffonts = shutil.which("pdffonts")
    if not pdffonts or not path.is_file():
        return inspect_pdf_font_objects(path)
    result = run([pdffonts, str(path)], timeout=30)
    if result["returncode"] != 0:
        return {"status": "fail", "method": "pdffonts", "detail": result["stderr"]}
    lines = result["stdout"].splitlines()
    font_lines = [line for line in lines if re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s", line)]
    if not font_lines:
        return inspect_pdf_font_objects(path)
    not_embedded = [line for line in font_lines if not re.search(r"\syes\s+(yes|no)\s+(yes|no)\s", line)]
    return {"status": "pass" if not not_embedded else "fail", "method": "measured: pdffonts", "detail": {"font_rows": font_lines, "not_embedded": not_embedded}}


def browser_bbox(browser: str, svg_text: str, geometry: dict[str, Any], work: Path) -> dict[str, Any]:
    page = work / "bbox.html"
    page.write_text(wrapper_html(svg_text, geometry, probe=True), encoding="utf-8")
    profile = work / "bbox-profile"
    profile.mkdir(exist_ok=True)
    result = run([browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage", f"--user-data-dir={profile}", "--virtual-time-budget=2000", "--dump-dom", page.as_uri()], timeout=60)
    match = re.search(r'<pre id="bbox-report">(.*?)</pre>', result["stdout"], flags=re.DOTALL)
    if result["returncode"] == 0 and match:
        try:
            report = json.loads(html.unescape(match.group(1)))
            return {"status": "pass" if not report["overflow"] else "fail", "method": report["method"], "detail": report}
        except (json.JSONDecodeError, KeyError) as exc:
            return {"status": "warn", "method": "browser bbox response parse failed", "detail": str(exc)}
    return {"status": "not_checked", "method": "browser getBBox probe failed", "detail": result["stderr"][-1000:]}


def pdf_text_bbox(path: Path) -> dict[str, Any]:
    """Measure PDF word boxes against page boundaries, not pairwise overlap."""
    pdftotext = shutil.which("pdftotext")
    if not pdftotext or not path.is_file():
        return {"status": "not_checked", "method": "browser and pdftotext bbox unavailable", "detail": None}
    result = run([pdftotext, "-bbox", str(path), "-"], timeout=60, stdout_limit=2_000_000)
    if result["returncode"] != 0:
        return {"status": "warn", "method": "pdftotext -bbox failed", "detail": result["stderr"][-1000:]}
    pages = re.findall(r'<page\b[^>]*\bwidth="([0-9.]+)"[^>]*\bheight="([0-9.]+)"[^>]*>(.*?)</page>', result["stdout"], flags=re.DOTALL)
    if not pages:
        return {"status": "warn", "method": "pdftotext -bbox returned no readable pages", "detail": None}
    overflow, word_count = [], 0
    for page_index, (width, height, body) in enumerate(pages, start=1):
        page_width, page_height = float(width), float(height)
        for match in re.finditer(r'<word\b[^>]*\bxMin="([0-9.-]+)"[^>]*\byMin="([0-9.-]+)"[^>]*\bxMax="([0-9.-]+)"[^>]*\byMax="([0-9.-]+)"[^>]*>(.*?)</word>', body, flags=re.DOTALL):
            word_count += 1
            x0, y0, x1, y1 = (float(match.group(i)) for i in range(1, 5))
            if x0 < -0.5 or y0 < -0.5 or x1 > page_width + 0.5 or y1 > page_height + 0.5:
                overflow.append({"page": page_index, "text": html.unescape(re.sub(r"<[^>]+>", "", match.group(5))), "bbox": [x0, y0, x1, y1], "page_size": [page_width, page_height]})
    if not word_count:
        return {"status": "warn", "method": "pdftotext -bbox found no text words", "detail": None}
    return {
        "status": "pass" if not overflow else "fail",
        "method": "measured: pdftotext -bbox PDF word boxes against page boundaries; pairwise text overlap not checked",
        "detail": {"pages": len(pages), "word_count": word_count, "overflow": overflow},
    }


def grayscale_check(path: Path, output: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"status": "not_checked", "method": "Pillow unavailable", "detail": None}
    if importlib.util.find_spec("PIL") is not None:
        try:
            from PIL import Image
            with Image.open(path) as image:
                gray = image.convert("L")
                extrema = gray.getextrema()
                gray.save(output)
            return {"status": "pass" if extrema[0] < extrema[1] else "warn", "method": "actual Pillow grayscale render; visual discrimination still requires review", "detail": {"path": str(output), "luminance_extrema": extrema}}
        except Exception as exc:
            return {"status": "warn", "method": "Pillow grayscale conversion failed", "detail": str(exc)}
    imagemagick = shutil.which("magick") or shutil.which("convert")
    if imagemagick:
        result = run([imagemagick, str(path), "-colorspace", "Gray", str(output)], timeout=60)
        if result["returncode"] == 0 and valid_file(output):
            return {"status": "pass", "method": "actual ImageMagick grayscale render; visual discrimination still requires review", "detail": {"path": str(output)}}
        return {"status": "warn", "method": "ImageMagick grayscale conversion failed", "detail": result["stderr"][-1000:]}
    return {"status": "not_checked", "method": "Pillow and ImageMagick unavailable", "detail": None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--browser")
    parser.add_argument("--spec", type=Path, help="spec.json for literal provenance and visual-encoding checks")
    parser.add_argument("--source-map", type=Path, help="source_map.json for evidence coverage checks")
    args = parser.parse_args()
    if bool(args.spec) != bool(args.source_map):
        raise ValueError("--spec and --source-map must be supplied together")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    png_path = args.output_dir / f"{args.svg.stem}.png"
    pdf_path = args.output_dir / f"{args.svg.stem}.pdf"
    gray_path = args.output_dir / f"{args.svg.stem}.gray.png"
    # Never let a stale preview make a later failed render look successful.
    for stale in (png_path, pdf_path, gray_path):
        if stale.is_file():
            stale.unlink()
    attempts: list[dict[str, Any]] = []
    uncertainty: list[str] = []
    successful_backends: list[str] = []
    svg_text = args.svg.read_text(encoding="utf-8")
    geometry = svg_geometry(svg_text, args.dpi)
    checks: dict[str, Any] = {
        "png_dimensions": {"status": "not_checked", "method": "not run", "detail": None},
        "pdf_page": {"status": "not_checked", "method": "not run", "detail": None},
        "fonts": {"status": "not_checked", "method": "not run", "detail": None},
        "text_bbox": {"status": "not_checked", "method": "not run", "detail": None},
        "grayscale": {"status": "not_checked", "method": "not run", "detail": None},
        "legend_consistency": {"status": "not_checked", "method": "spec/source map not supplied", "detail": None},
        "coverage_report": {"status": "not_checked", "method": "spec/source map not supplied", "detail": None},
        "evidence_semantics": {"status": "not_checked", "method": "spec/source map not supplied", "detail": None},
    }

    def record(backend: str, kind: str, result: dict[str, Any], target: Path) -> bool:
        ok = result["returncode"] == 0 and valid_file(target)
        if not ok and target.is_file():
            target.unlink()
        attempts.append({"backend": backend, "artifact": kind, "returncode": result["returncode"], "success": ok, "command": result["command"], "error": None if ok else result["stderr"][-2000:]})
        return ok

    def backend_succeeded(backend: str) -> bool:
        return any(attempt.get("backend") == backend and attempt.get("success") for attempt in attempts)

    with tempfile.TemporaryDirectory(prefix="graphical-abstract-export-") as temp_name:
        temp = Path(temp_name)
        page = temp / "render.html"
        page.write_text(wrapper_html(svg_text, geometry), encoding="utf-8")

        if importlib.util.find_spec("cairosvg") is not None:
            backend = "cairosvg"
            try:
                import cairosvg
                for kind, target in (("png", png_path), ("pdf", pdf_path)):
                    try:
                        if kind == "png":
                            cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), write_to=str(target), output_width=geometry["width_px"], output_height=geometry["height_px"])
                        else:
                            cairosvg.svg2pdf(bytestring=svg_text.encode("utf-8"), write_to=str(target))
                        record(backend, kind, {"command": ["python", "cairosvg.svg2" + kind], "returncode": 0, "stderr": "", "stdout": ""}, target)
                    except Exception as exc:
                        record(backend, kind, {"command": ["python", "cairosvg.svg2" + kind], "returncode": 1, "stderr": str(exc), "stdout": ""}, target)
            except Exception as exc:
                attempts.append({"backend": backend, "success": False, "error": str(exc)})
            if valid_file(png_path) or valid_file(pdf_path):
                successful_backends.append(backend)

        inkscape = shutil.which("inkscape")
        if inkscape and (not valid_file(png_path) or not valid_file(pdf_path)):
            for kind, target in (("png", png_path), ("pdf", pdf_path)):
                if valid_file(target):
                    continue
                cmd = [inkscape, str(args.svg), f"--export-type={kind}", f"--export-filename={target}"]
                if kind == "png":
                    cmd.extend([f"--export-width={geometry['width_px']}", f"--export-height={geometry['height_px']}"])
                result = run(cmd)
                record("inkscape", kind, result, target)
            if backend_succeeded("inkscape"):
                successful_backends.append("inkscape")

        rsvg = shutil.which("rsvg-convert")
        if rsvg and (not valid_file(png_path) or not valid_file(pdf_path)):
            for kind, target in (("png", png_path), ("pdf", pdf_path)):
                if valid_file(target):
                    continue
                cmd = [rsvg, "-f", kind, "-o", str(target)]
                if kind == "png":
                    cmd.extend(["-w", str(geometry["width_px"]), "-h", str(geometry["height_px"])])
                result = run(cmd + [str(args.svg)])
                record("librsvg", kind, result, target)
            if backend_succeeded("librsvg"):
                successful_backends.append("librsvg")

        browsers = browser_candidates(args.browser)
        browser = browsers[0] if browsers else None
        if browser and (not valid_file(png_path) or not valid_file(pdf_path)):
            common = [browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage", "--no-first-run", "--disable-extensions", "--hide-scrollbars", f"--user-data-dir={temp / 'profile'}"]
            if not valid_file(png_path):
                cmd = common + ["--force-device-scale-factor=1", f"--window-size={geometry['width_px']},{geometry['height_px']}", f"--screenshot={png_path}", page.as_uri()]
                record("browser-automation", "png", run(cmd), png_path)
            if not valid_file(pdf_path):
                cmd = common + ["--print-to-pdf-no-header", "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}", page.as_uri()]
                record("browser-automation", "pdf", run(cmd), pdf_path)
            if backend_succeeded("browser-automation"):
                successful_backends.append("browser-automation")
            checks["text_bbox"] = browser_bbox(browser, svg_text, geometry, temp)
        elif browser:
            checks["text_bbox"] = browser_bbox(browser, svg_text, geometry, temp)

        office = shutil.which("libreoffice") or shutil.which("soffice")
        if office and not valid_file(pdf_path):
            office_out = temp / "libreoffice-output"
            office_out.mkdir()
            profile_uri = (temp / "libreoffice-profile").as_uri()
            cmd = [office, f"-env:UserInstallation={profile_uri}", "--headless", "--convert-to", "pdf:draw_pdf_Export", "--outdir", str(office_out), str(args.svg)]
            result = run(cmd, timeout=120)
            generated_pdf = office_out / f"{args.svg.stem}.pdf"
            if result["returncode"] == 0 and valid_file(generated_pdf):
                shutil.copyfile(generated_pdf, pdf_path)
            record("libreoffice", "pdf", result, pdf_path)
            if backend_succeeded("libreoffice"):
                successful_backends.append("libreoffice")

        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm and valid_file(pdf_path) and not valid_file(png_path):
            stem = temp / "pdf-preview"
            result = run([pdftoppm, "-png", "-r", str(args.dpi), "-scale-to-x", str(geometry["width_px"]), "-scale-to-y", str(geometry["height_px"]), "-singlefile", str(pdf_path), str(stem)])
            generated = temp / "pdf-preview.png"
            if generated.exists():
                shutil.copyfile(generated, png_path)
            record("pdf-render-tool", "png", result, png_path)
            if backend_succeeded("pdf-render-tool"):
                successful_backends.append("pdf-render-tool")

    png_info = artifact(png_path)
    pdf_info = artifact(pdf_path)
    if png_info["exists"]:
        dimensions = png_dimensions(png_path)
        if dimensions:
            png_info["width_px"], png_info["height_px"] = dimensions
            expected = (geometry["width_px"], geometry["height_px"])
            tolerance = (2, 2)
            ok = abs(dimensions[0] - expected[0]) <= tolerance[0] and abs(dimensions[1] - expected[1]) <= tolerance[1]
            checks["png_dimensions"] = {"status": "pass" if ok else "fail", "method": "measured: PNG IHDR", "detail": {"actual": dimensions, "expected": expected, "effective_dpi": geometry["effective_dpi"]}}
        else:
            checks["png_dimensions"] = {"status": "fail", "method": "PNG IHDR", "detail": "Invalid PNG header"}
        checks["grayscale"] = grayscale_check(png_path, gray_path)
    if pdf_info["exists"]:
        checks["pdf_page"] = inspect_pdf_page(pdf_path, geometry)
        checks["fonts"] = inspect_fonts(pdf_path)
        if checks["text_bbox"]["status"] == "not_checked":
            checks["text_bbox"] = pdf_text_bbox(pdf_path)
    if args.spec and args.source_map:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
        source_map = json.loads(args.source_map.read_text(encoding="utf-8"))
        checks["legend_consistency"] = {
            **legend_consistency(args.svg, spec),
            "method": "SVG/spec per-element color, line, endpoint and scaled-size comparison",
        }
        checks["coverage_report"] = {
            **coverage_report(source_map),
            "method": "source_map record and declared-count recomputation",
        }
        checks["evidence_semantics"] = {
            **evidence_semantics(spec),
            "method": "verbatim numeric/unit, figure-text and schematic-label rules",
        }
    for name, check in checks.items():
        if check["status"] == "not_checked":
            uncertainty.append(f"{name}: not checked; {check['method']}")
    if not browser_candidates(args.browser):
        uncertainty.append("No browser backend detected; measured browser text bbox was unavailable.")

    both = png_info["exists"] and pdf_info["exists"]
    either = png_info["exists"] or pdf_info["exists"]
    hard_fail = any(check["status"] == "fail" for check in checks.values())
    status = "success" if both and not hard_fail else ("partial" if either and not hard_fail else "failed")
    if hard_fail:
        uncertainty.append("One or more measured export checks failed; inspect checks before delivery.")
    report = {
        "schema_version": "1.1.0",
        "source_svg": str(args.svg),
        "source_sha256": sha256(args.svg),
        "status": status,
        "renderer": successful_backends or None,
        "dpi_requested": args.dpi,
        "attempts": attempts,
        "artifacts": {"png": png_info, "pdf": pdf_info},
        "checks": checks,
        "runtime": {"python": sys.version.split()[0], "platform": platform.platform(), "checked_at_utc": datetime.now(timezone.utc).isoformat()},
        "uncertainty": uncertainty,
    }
    report_path = args.output_dir / "export_check.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "png": png_info["exists"], "pdf": pdf_info["exists"], "export_check": str(report_path), "backends": successful_backends}, ensure_ascii=False))
    return 0 if status == "success" else (1 if status == "partial" else 2)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2)
