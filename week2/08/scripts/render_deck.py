#!/usr/bin/env python3
"""Render a PPTX with LibreOffice or PowerPoint, then rasterize the actual PDF."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def find_soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        Path("/usr/bin/soffice"),
        Path("/usr/local/bin/soffice"),
        Path("C:/Program Files/LibreOffice/program/soffice.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def find_powerpoint() -> Path | None:
    candidates = [
        Path("C:/Program Files/Microsoft Office/root/Office16/POWERPNT.EXE"),
        Path("C:/Program Files (x86)/Microsoft Office/root/Office16/POWERPNT.EXE"),
    ]
    return next((path for path in candidates if path.is_file()), None)


def run_command(command: list[str], timeout: int) -> dict[str, Any]:
    try:
        completed = subprocess.run(command, capture_output=True, timeout=timeout)
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout.decode("utf-8", errors="replace")[-4000:],
            "stderr": completed.stderr.decode("utf-8", errors="replace")[-4000:],
        }
    except subprocess.TimeoutExpired as exc:
        return {"returncode": 124, "stdout": (exc.stdout or b"").decode("utf-8", errors="replace")[-4000:], "stderr": "Renderer timed out"}


def export_soffice(deck: Path, temporary_pdf: Path, timeout: int) -> dict[str, Any]:
    executable = find_soffice()
    if not executable:
        return {"returncode": 127, "stderr": "LibreOffice/soffice not found", "backend": None}
    with tempfile.TemporaryDirectory(prefix="apo-lo-profile-") as profile:
        profile_uri = Path(profile).resolve().as_uri()
        command = [executable, "--headless", f"-env:UserInstallation={profile_uri}", "--convert-to", "pdf", "--outdir", str(temporary_pdf.parent), str(deck)]
        result = run_command(command, timeout)
    produced = temporary_pdf.parent / f"{deck.stem}.pdf"
    if result["returncode"] == 0 and produced.is_file() and produced != temporary_pdf:
        produced.replace(temporary_pdf)
    version_result = run_command([executable, "--version"], 20)
    result.update({"backend": "libreoffice", "executable": executable, "version": version_result.get("stdout", "").strip(), "command": command})
    if result["returncode"] == 0 and not temporary_pdf.is_file():
        result["returncode"] = 1
        result["stderr"] += "\nLibreOffice returned success but no PDF was produced."
    return result


def export_powerpoint(deck: Path, temporary_pdf: Path, timeout: int) -> dict[str, Any]:
    executable = find_powerpoint()
    shell = shutil.which("powershell.exe") or shutil.which("pwsh")
    if not executable or not shell:
        return {"returncode": 127, "stderr": "Windows PowerPoint or PowerShell not found", "backend": None}
    deck_literal = str(deck).replace("'", "''")
    pdf_literal = str(temporary_pdf).replace("'", "''")
    script = (
        "$ErrorActionPreference='Stop'; "
        "$application=$null; $presentation=$null; "
        "try { "
        "$application=New-Object -ComObject PowerPoint.Application; "
        "Write-Output ('POWERPOINT_VERSION=' + $application.Version); "
        f"$presentation=$application.Presentations.Open('{deck_literal}', $true, $false, $false); "
        f"$presentation.SaveAs('{pdf_literal}', 32); "
        "$presentation.Close(); $presentation=$null; $application.Quit(); $application=$null "
        "} finally { "
        "if ($presentation -ne $null) { $presentation.Close() }; "
        "if ($application -ne $null) { $application.Quit() } "
        "}"
    )
    command = [shell, "-NoProfile", "-NonInteractive", "-Command", script]
    result = run_command(command, timeout)
    version_match = re.search(r"POWERPOINT_VERSION=([^\r\n]+)", result.get("stdout", ""))
    result.update({"backend": "powerpoint-com", "executable": str(executable), "version": version_match.group(1).strip() if version_match else None, "command": ["PowerPoint COM", "Presentations.Open(ReadOnly=True, WithWindow=False)", "SaveAs(PDF)"]})
    if result["returncode"] == 0 and not temporary_pdf.is_file():
        result["returncode"] = 1
        result["stderr"] += "\nPowerPoint returned success but no PDF was produced."
    return result


def inspect_pdf_fonts(document: Any) -> dict[str, Any]:
    fonts: dict[str, dict[str, Any]] = {}
    for page in document:
        for item in page.get_fonts(full=True):
            xref = item[0]
            key = f"{xref}:{item[3] if len(item) > 3 else item}"
            if key in fonts:
                continue
            embedded = None
            extension = None
            try:
                name, extension, font_type, content = document.extract_font(xref)
                embedded = bool(content)
                fonts[key] = {"xref": xref, "name": name, "type": font_type, "extension": extension, "embedded": embedded}
            except Exception as exc:
                fonts[key] = {"xref": xref, "name": str(item), "embedded": None, "error": str(exc)}
    values = list(fonts.values())
    known = [font["embedded"] for font in values if font.get("embedded") is not None]
    return {"fonts": values, "all_known_fonts_embedded": all(known) if known else None, "method": "PyMuPDF extract_font; empty font stream is reported as not embedded"}


def rasterize_pdf(pdf_path: Path, pages_dir: Path, contact_sheet: Path, dpi: int) -> dict[str, Any]:
    import fitz  # type: ignore

    document = fitz.open(pdf_path)
    pages_dir.mkdir(parents=True, exist_ok=True)
    for stale in pages_dir.glob("page-*.png"):
        if stale.is_file() and re.fullmatch(r"page-\d+\.png", stale.name):
            stale.unlink()
    pngs: list[str] = []
    png_records: list[dict[str, Any]] = []
    for index, page in enumerate(document, start=1):
        pixmap = page.get_pixmap(dpi=dpi, alpha=False)
        output = pages_dir / f"page-{index:05d}.png"
        pixmap.save(output)
        pngs.append(str(output))
        png_records.append({"path": str(output), "bytes": output.stat().st_size, "sha256": sha256_file(output)})
    fonts = inspect_pdf_fonts(document)
    page_count = len(document)
    document.close()
    sheet_status = "not_created"
    try:
        from PIL import Image, ImageDraw

        if pngs:
            thumb_width, thumb_height = 360, 220
            columns = 3
            rows = (len(pngs) + columns - 1) // columns
            sheet = Image.new("RGB", (columns * thumb_width, rows * (thumb_height + 28)), "white")
            draw = ImageDraw.Draw(sheet)
            for index, png in enumerate(pngs):
                image = Image.open(png).convert("RGB")
                image.thumbnail((thumb_width - 12, thumb_height - 12))
                x = (index % columns) * thumb_width + (thumb_width - image.width) // 2
                y = (index // columns) * (thumb_height + 28) + 6
                sheet.paste(image, (x, y))
                draw.text(((index % columns) * thumb_width + 10, y + thumb_height), f"Page {index + 1}", fill="black")
            sheet.save(contact_sheet)
            sheet_status = "created"
    except ImportError:
        sheet_status = "skipped_pillow_unavailable"
    return {"pdf_pages": page_count, "pngs": pngs, "png_records": png_records, "png_count": len(pngs), "contact_sheet": str(contact_sheet) if sheet_status == "created" else None, "contact_sheet_status": sheet_status, "fonts": fonts}


def render_set_digest(deck_hash: str, pdf_hash: str, png_records: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    digest.update(deck_hash.encode("ascii"))
    digest.update(pdf_hash.encode("ascii"))
    for record in sorted(png_records, key=lambda item: Path(item["path"]).name):
        digest.update(Path(record["path"]).name.encode("utf-8"))
        digest.update(record["sha256"].encode("ascii"))
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--renderer", choices=["auto", "soffice", "powerpoint"], default="auto")
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()
    deck = args.deck.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = output_dir / f"{deck.stem}.pdf"
    pages_dir = output_dir / f"{deck.stem}_pages"
    contact_sheet = output_dir / f"{deck.stem}_contact_sheet.png"
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "deck": str(deck),
        "deck_sha256": sha256_file(deck) if deck.is_file() else None,
        "requested_renderer": args.renderer,
        "status": "failed",
        "pdf": None,
        "pngs": [],
        "errors": [],
    }
    if not deck.is_file():
        manifest["errors"].append(f"Deck not found: {deck}")
        args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 2
    # Remove only this deck's known generated previews so a failed render cannot leave stale deliverables.
    if pdf_path.is_file():
        pdf_path.unlink()
    if contact_sheet.is_file():
        contact_sheet.unlink()
    if pages_dir.is_dir():
        for stale in pages_dir.glob("page-*.png"):
            if stale.is_file() and re.fullmatch(r"page-\d+\.png", stale.name):
                stale.unlink()
    try:
        with tempfile.TemporaryDirectory(prefix="apo-render-") as temporary:
            temporary_pdf = Path(temporary) / f"{deck.stem}.pdf"
            backend = args.renderer
            if backend == "auto":
                backend = "soffice" if find_soffice() else ("powerpoint" if os.name == "nt" and find_powerpoint() else "soffice")
            export = export_soffice(deck, temporary_pdf, args.timeout) if backend == "soffice" else export_powerpoint(deck, temporary_pdf, args.timeout)
            manifest["export"] = export
            if export["returncode"] != 0 or not temporary_pdf.is_file():
                manifest["errors"].append(export.get("stderr") or "PDF export failed")
            else:
                shutil.copy2(temporary_pdf, pdf_path)
                raster = rasterize_pdf(pdf_path, pages_dir, contact_sheet, args.dpi)
                manifest.update(raster)
                manifest["pdf"] = str(pdf_path)
                manifest["pdf_sha256"] = sha256_file(pdf_path)
                manifest["render_set_sha256"] = render_set_digest(manifest["deck_sha256"], manifest["pdf_sha256"], raster["png_records"])
                manifest["status"] = "success" if raster["pdf_pages"] > 0 and raster["png_count"] == raster["pdf_pages"] else "failed"
                if manifest["status"] != "success":
                    manifest["errors"].append("PDF/PNG page count mismatch or empty PDF")
    except Exception as exc:
        manifest["errors"].append(f"{type(exc).__name__}: {exc}")
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "pdf": manifest.get("pdf"), "png_count": manifest.get("png_count", 0), "errors": manifest["errors"], "manifest": str(args.manifest)}, ensure_ascii=False, indent=2))
    return 0 if manifest["status"] == "success" else 2


if __name__ == "__main__":
    sys.exit(main())
