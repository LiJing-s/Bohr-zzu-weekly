#!/usr/bin/env python3
"""Export a PPTX to PDF and page PNGs without inventing direct-render evidence.

Python 3.10+; runtime dependencies are limited to the standard library,
PyMuPDF, and Pillow.  PowerPoint export uses a read-only COM presentation on
Windows.  LibreOffice export uses an isolated user profile and converts to PDF;
its PNG files are always identified as PDF rasterizations, never direct PPTX
renderings.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any


DEFAULT_DPI = 144
PDF_SAVE_AS_FORMAT = 32  # ppSaveAsPDF
LO_TIMEOUT_SECONDS = 600

_POWERPOINT_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Release-ComObject {
    param([object]$Value)
    if ($null -ne $Value -and
        [System.Runtime.InteropServices.Marshal]::IsComObject($Value)) {
        [void][System.Runtime.InteropServices.Marshal]::FinalReleaseComObject($Value)
    }
}

$powerPoint = $null
$presentations = $null
$presentation = $null
$slides = $null
$pageSetup = $null
$pageCount = 0
$exportedPages = 0
$pngOK = $true
$pdfCreated = $false
$errors = @()
$textMetrics = @()

function Add-TextMetric {
    param([object]$Shape, [int]$PageIndex, [string]$ShapeName)
    $frame = $null
    $range = $null
    try {
        if ($Shape.HasTextFrame -eq 0) { return }
        $frame = $Shape.TextFrame2
        if ($frame.HasText -eq 0) { return }
        $range = $frame.TextRange
        $availableWidth = [double]$Shape.Width - [double]$frame.MarginLeft - [double]$frame.MarginRight
        $availableHeight = [double]$Shape.Height - [double]$frame.MarginTop - [double]$frame.MarginBottom
        $boundWidth = [double]$range.BoundWidth
        $boundHeight = [double]$range.BoundHeight
        $overflow = ($boundWidth -gt ($availableWidth + 1.5)) -or ($boundHeight -gt ($availableHeight + 1.5))
        $script:textMetrics += [pscustomobject]@{
            page_index = $PageIndex
            shape_name = $ShapeName
            bound_width_pt = $boundWidth
            bound_height_pt = $boundHeight
            available_width_pt = $availableWidth
            available_height_pt = $availableHeight
            text_overflow = [bool]$overflow
        }
    }
    catch { $script:errors += ('text metric {0} page {1}: {2}' -f $ShapeName, $PageIndex, $_.Exception.Message) }
    finally {
        if ($null -ne $range) { Release-ComObject $range }
        if ($null -ne $frame) { Release-ComObject $frame }
    }
}

try {
    $pptxPath = [string]$env:RENDER_DECK_PPTX
    $pdfPath = [string]$env:RENDER_DECK_PDF
    $pngDir = [string]$env:RENDER_DECK_PPTX_PNG_DIR
    $dpi = [int]$env:RENDER_DECK_DPI
    $textMetricsPath = [string]$env:RENDER_DECK_TEXT_METRICS

    $powerPoint = New-Object -ComObject PowerPoint.Application
    $presentations = $powerPoint.Presentations
    # ReadOnly=-1, Untitled=0, WithWindow=0.  The source deck is never saved.
    $presentation = $presentations.Open($pptxPath, -1, 0, 0)
    $slides = $presentation.Slides
    $pageCount = [int]$slides.Count
    if ($pageCount -lt 1) {
        throw 'The presentation contains no slides.'
    }

    $pageSetup = $presentation.PageSetup
    $width = [Math]::Max(1, [int][Math]::Round(
        [double]$pageSetup.SlideWidth * $dpi / 72.0))
    $height = [Math]::Max(1, [int][Math]::Round(
        [double]$pageSetup.SlideHeight * $dpi / 72.0))

    for ($index = 1; $index -le $pageCount; $index++) {
        $slide = $null
        try {
            $slide = $slides.Item($index)
            $shapeCollection = $slide.Shapes
            for ($shapeIndex = 1; $shapeIndex -le $shapeCollection.Count; $shapeIndex++) {
                $shape = $null
                try {
                    $shape = $shapeCollection.Item($shapeIndex)
                    Add-TextMetric $shape $index ([string]$shape.Name)
                    if ($shape.HasTable -eq -1) {
                        $table = $shape.Table
                        for ($rowIndex = 1; $rowIndex -le $table.Rows.Count; $rowIndex++) {
                            $row = $table.Rows.Item($rowIndex)
                            for ($columnIndex = 1; $columnIndex -le $row.Cells.Count; $columnIndex++) {
                                $cell = $row.Cells.Item($columnIndex)
                                $cellShape = $cell.Shape
                                try { Add-TextMetric $cellShape $index (('{0}/R{1}C{2}' -f $shape.Name, $rowIndex, $columnIndex)) }
                                finally { Release-ComObject $cellShape; Release-ComObject $cell }
                            }
                            Release-ComObject $row
                        }
                        Release-ComObject $table
                    }
                }
                catch { $errors += ('shape metric {0} page {1}: {2}' -f $shapeIndex, $index, $_.Exception.Message) }
                finally { if ($null -ne $shape) { Release-ComObject $shape } }
            }
            Release-ComObject $shapeCollection
            $filename = 'page_{0:D3}.png' -f $index
            $destination = Join-Path $pngDir $filename
            $slide.Export($destination, 'PNG', $width, $height)
            if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
                throw 'Slide.Export returned without creating the PNG file.'
            }
            $exportedPages++
        }
        catch {
            $pngOK = $false
            $errors += ('slide {0} PNG export failed: {1}' -f
                $index, $_.Exception.Message)
        }
        finally {
            if ($null -ne $slide) {
                try {
                    Release-ComObject $slide
                }
                catch {
                    $pngOK = $false
                    $errors += ('slide {0} COM release failed: {1}' -f
                        $index, $_.Exception.Message)
                }
            }
        }
    }

    try {
        # ppSaveAsPDF=32.  Keep this separate so PDF can survive PNG failures.
        $presentation.SaveAs($pdfPath, 32)
        if (-not (Test-Path -LiteralPath $pdfPath -PathType Leaf)) {
            throw 'SaveAs(PDF, 32) returned without creating the PDF file.'
        }
        $pdfCreated = $true
    }
    catch {
        $errors += ('PDF SaveAs(ppSaveAsPDF=32) failed: {0}' -f
            $_.Exception.Message)
    }
}
catch {
    $pngOK = $false
    $errors += ('PowerPoint COM export failed: {0}' -f $_.Exception.Message)
}
finally {
    if ($null -ne $pageSetup) {
        try { Release-ComObject $pageSetup }
        catch { $errors += ('PageSetup COM release failed: {0}' -f $_.Exception.Message) }
    }
    if ($null -ne $slides) {
        try { Release-ComObject $slides }
        catch { $errors += ('Slides COM release failed: {0}' -f $_.Exception.Message) }
    }
    if ($null -ne $presentation) {
        try { $presentation.Close() }
        catch { $errors += ('Presentation close failed: {0}' -f $_.Exception.Message) }
        try { Release-ComObject $presentation }
        catch { $errors += ('Presentation COM release failed: {0}' -f $_.Exception.Message) }
    }
    if ($null -ne $presentations) {
        try { Release-ComObject $presentations }
        catch { $errors += ('Presentations COM release failed: {0}' -f $_.Exception.Message) }
    }
    if ($null -ne $powerPoint) {
        try { $powerPoint.Quit() }
        catch { $errors += ('PowerPoint Quit failed: {0}' -f $_.Exception.Message) }
        try { Release-ComObject $powerPoint }
        catch { $errors += ('PowerPoint COM release failed: {0}' -f $_.Exception.Message) }
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}

$result = [ordered]@{
    page_count = $pageCount
    exported_page_count = $exportedPages
    pdf_created = $pdfCreated
    direct_png_complete = [bool]($pngOK -and
        $pageCount -gt 0 -and $exportedPages -eq $pageCount)
    errors = @($errors)
}
if ($textMetricsPath) {
    $metricPayload = [ordered]@{ backend = 'powerpoint'; metrics = @($textMetrics) }
    $metricJson = ConvertTo-Json -InputObject $metricPayload -Compress -Depth 5
    [System.IO.File]::WriteAllText($textMetricsPath, $metricJson, [System.Text.UTF8Encoding]::new($false))
}
$json = $result | ConvertTo-Json -Compress -Depth 4
$resultPath = [string]$env:RENDER_DECK_RESULT
if ($resultPath) {
    [System.IO.File]::WriteAllText($resultPath, $json, [System.Text.UTF8Encoding]::new($false))
}
$json
"""


class RenderError(RuntimeError):
    """A renderer or output error suitable for the deterministic manifest."""


class PdfRenderError(RenderError):
    """PDF rasterization error, optionally retaining a known page count."""

    def __init__(self, message: str, page_count: int = 0) -> None:
        super().__init__(message)
        self.page_count = page_count


def _resolve(path: str | os.PathLike[str]) -> Path:
    return Path(path).expanduser().resolve(strict=False)


def _plain_error(error: BaseException | str) -> str:
    text = str(error).replace("\x00", "").strip()
    text = re.sub(r"[\r\n]+", " | ", text)
    return text if text else error.__class__.__name__ if isinstance(error, BaseException) else "unknown error"


def _process_diagnostics(stdout: str, stderr: str, temporary: Path | None = None) -> str:
    parts = []
    for label, value in (("stdout", stdout), ("stderr", stderr)):
        value = value.strip()
        if temporary is not None:
            value = value.replace(str(temporary), "<temporary>")
        if value:
            parts.append(f"{label}: {value}")
    return _plain_error(" | ".join(parts))[:4000] if parts else "no process diagnostics"


def _is_nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _clear_page_pngs(directory: Path) -> None:
    if not directory.exists():
        return
    if not directory.is_dir():
        raise RenderError(f"PNG output path is not a directory: {directory}")
    for path in directory.glob("page_*.png"):
        if path.is_file() or path.is_symlink():
            path.unlink()


def _prepare_pdf_target(pdf_path: Path) -> None:
    if pdf_path.exists() or pdf_path.is_symlink():
        if pdf_path.is_dir() and not pdf_path.is_symlink():
            raise RenderError(f"PDF output path is a directory: {pdf_path}")
        pdf_path.unlink()


def _validate_basename(value: str) -> str:
    if not value or value in {".", ".."}:
        raise RenderError("--basename must be a non-empty file basename, not '.' or '..'")
    if value.endswith((" ", ".")):
        raise RenderError("--basename cannot end with a space or period")
    if any(ord(char) < 32 for char in value) or any(char in '<>:"/\\|?*' for char in value):
        raise RenderError("--basename contains a path separator or reserved filename character")
    stem = value.split(".", 1)[0].upper()
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"COM{number}" for number in range(1, 10))
    reserved.update(f"LPT{number}" for number in range(1, 10))
    if stem in reserved:
        raise RenderError("--basename is a reserved device name")
    return value


def _find_powershell() -> Path:
    for name in ("powershell.exe", "powershell", "pwsh.exe", "pwsh"):
        found = shutil.which(name)
        if found:
            return _resolve(found)
    raise RenderError("PowerShell was not found on PATH")


def _parse_powershell_result(stdout: str) -> dict[str, Any]:
    candidates = [stdout.strip()]
    candidates.extend(reversed(stdout.splitlines()))
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise RenderError("PowerShell did not return its structured export result")


def _run_powerpoint(deck: Path, pdf: Path, png_dir: Path, dpi: int) -> dict[str, Any]:
    result: dict[str, Any] = {
        "page_count": 0,
        "exported_page_count": 0,
        "pdf_created": False,
        "direct_png_complete": False,
        "errors": [],
    }
    if os.name != "nt":
        result["errors"].append("PowerPoint COM export is available only on Windows")
        return result

    try:
        shell = _find_powershell()
        text_metrics_path = png_dir.parent / "text_metrics.json"
        with tempfile.TemporaryDirectory(prefix="render_deck_ps_") as temporary_name:
            result_path = Path(temporary_name) / "powerpoint_result.json"
            env = os.environ.copy()
            env.update(
                {
                    "RENDER_DECK_PPTX": str(deck),
                    "RENDER_DECK_PDF": str(pdf),
                    "RENDER_DECK_PPTX_PNG_DIR": str(png_dir),
                    "RENDER_DECK_DPI": str(dpi),
                    "RENDER_DECK_RESULT": str(result_path),
                    "RENDER_DECK_TEXT_METRICS": str(text_metrics_path),
                }
            )
            encoded_command = base64.b64encode(_POWERPOINT_SCRIPT.encode("utf-16le")).decode("ascii")
            completed = subprocess.run(
                [
                    str(shell), "-NoLogo", "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded_command,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
            try:
                if result_path.is_file():
                    parsed = json.loads(result_path.read_text(encoding="utf-8-sig"))
                else:
                    parsed = _parse_powershell_result(completed.stdout)
                result.update(parsed)
                errors_value = result.get("errors")
                if not isinstance(errors_value, list):
                    result["errors"] = [] if errors_value is None else [str(errors_value)]
            except Exception as error:
                result["errors"].append(_plain_error(error))
                result["errors"].append(
                    "PowerShell diagnostics: " + _process_diagnostics(completed.stdout, completed.stderr)
                )
            if completed.returncode != 0:
                result["errors"].append(f"PowerShell exited with code {completed.returncode}")
    except (OSError, RenderError) as error:
        result["errors"].append(_plain_error(error))
    except Exception as error:
        result["errors"].append(f"unexpected PowerPoint launcher error: {_plain_error(error)}")

    # The filesystem is authoritative if PowerShell exits after creating a PDF
    # but before emitting its final JSON object.
    result["pdf_created"] = _is_nonempty_file(pdf)
    if not isinstance(result.get("errors"), list):
        result["errors"] = [str(result["errors"])]
    result["errors"] = [_plain_error(item) for item in result["errors"] if str(item).strip()]
    return result


def _find_libreoffice(renderer_path: str | None) -> Path:
    if renderer_path:
        executable = _resolve(renderer_path)
        if not executable.is_file():
            raise RenderError(f"--renderer-path is not a file: {executable}")
        return executable

    candidates: list[Path] = []
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            candidates.append(_resolve(found))
    if os.name == "nt":
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            root = os.environ.get(variable)
            if root:
                candidates.append(_resolve(root) / "LibreOffice" / "program" / "soffice.exe")
    elif sys.platform == "darwin":
        candidates.append(_resolve("/Applications/LibreOffice.app/Contents/MacOS/soffice"))

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise RenderError("LibreOffice soffice was not found; use --renderer-path to specify it")


def _run_libreoffice(
    deck: Path, pdf: Path, renderer_path: str | None
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "page_count": 0,
        "exported_page_count": 0,
        "pdf_created": False,
        "direct_png_complete": False,
        "errors": [],
    }
    try:
        executable = _find_libreoffice(renderer_path)
        with tempfile.TemporaryDirectory(prefix="render_deck_") as temporary_name:
            temporary = Path(temporary_name).resolve()
            profile = temporary / "profile"
            converted = temporary / "converted"
            converted.mkdir()
            command = [
                str(executable),
                "--headless",
                "--nologo",
                "--nodefault",
                "--nolockcheck",
                "--nofirststartwizard",
                "--norestore",
                f"-env:UserInstallation={profile.as_uri()}",
                "--convert-to",
                "pdf:impress_pdf_Export",
                "--outdir",
                str(converted),
                str(deck),
            ]
            completed = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=temporary,
                timeout=LO_TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
            generated = converted / f"{deck.stem}.pdf"
            if completed.returncode != 0:
                result["errors"].append(
                    f"LibreOffice exited with code {completed.returncode}: "
                    + _process_diagnostics(completed.stdout, completed.stderr, temporary)
                )
            elif not _is_nonempty_file(generated):
                result["errors"].append(
                    "LibreOffice did not create the expected PDF: "
                    + _process_diagnostics(completed.stdout, completed.stderr, temporary)
                )
            else:
                shutil.copyfile(generated, pdf)
                result["pdf_created"] = _is_nonempty_file(pdf)
                if not result["pdf_created"]:
                    result["errors"].append("The copied LibreOffice PDF is empty or missing")
    except subprocess.TimeoutExpired:
        result["errors"].append(f"LibreOffice conversion exceeded {LO_TIMEOUT_SECONDS} seconds")
    except (OSError, RenderError) as error:
        result["errors"].append(_plain_error(error))
    except Exception as error:
        result["errors"].append(f"unexpected LibreOffice launcher error: {_plain_error(error)}")
    return result


def _pdf_dependencies() -> tuple[Any, Any]:
    try:
        import pymupdf as fitz  # type: ignore[import-not-found]
    except ImportError:
        try:
            import fitz  # type: ignore[import-not-found,no-redef]
        except ImportError as error:
            raise RenderError("PyMuPDF is required to rasterize the exported PDF") from error
    try:
        from PIL import Image  # type: ignore[import-not-found]
    except ImportError as error:
        raise RenderError("Pillow is required to write PDF page PNG files") from error
    return fitz, Image


def _render_pdf_png(pdf: Path, output_dir: Path, dpi: int) -> int:
    fitz, Image = _pdf_dependencies()
    document = None
    page_count = 0
    try:
        document = fitz.open(str(pdf))
        if getattr(document, "needs_pass", False):
            raise PdfRenderError("The exported PDF unexpectedly requires a password")
        page_count = int(document.page_count)
        if page_count < 1:
            raise PdfRenderError("The exported PDF contains no pages")
        output_dir.mkdir(parents=True, exist_ok=True)
        _clear_page_pngs(output_dir)
        scale = dpi / 72.0
        matrix = fitz.Matrix(scale, scale)
        for index in range(page_count):
            page = document.load_page(index)
            pixmap = page.get_pixmap(matrix=matrix, colorspace=fitz.csRGB, alpha=False, annots=True)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            destination = output_dir / f"page_{index + 1:03d}.png"
            with image:
                image.save(destination, format="PNG", dpi=(dpi, dpi))
            if not _is_nonempty_file(destination):
                raise PdfRenderError(
                    f"PDF page {index + 1} rasterization did not create a PNG", page_count
                )
        return page_count
    except PdfRenderError as error:
        if error.page_count == 0:
            error.page_count = page_count
        raise
    except Exception as error:
        raise PdfRenderError(f"PDF rasterization failed: {_plain_error(error)}", page_count) from error
    finally:
        if document is not None:
            document.close()


def _complete_png_set(directory: Path, page_count: int) -> bool:
    if page_count < 1 or not directory.is_dir():
        return False
    expected = {f"page_{index:03d}.png" for index in range(1, page_count + 1)}
    try:
        actual = {path.name for path in directory.glob("page_*.png") if path.is_file()}
        return actual == expected and all(_is_nonempty_file(directory / name) for name in expected)
    except OSError:
        return False


def _new_manifest(deck: Path) -> dict[str, Any]:
    return {
        "backend": None,
        "pptx": str(deck),
        "pdf": None,
        "pdf_png_dir": None,
        "pptx_png_dir": None,
        "page_count": 0,
        "direct_pptx_render": False,
        "pptx_pdf_comparison_basis": "not_available",
        "text_metrics": None,
        "attempted_backends": [],
        "errors": [],
        "status": "failed",
        "overall_status": "failed",
    }


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _page_hashes(directory: Path | None) -> dict[str, str] | None:
    if directory is None or not directory.is_dir():
        return None
    return {path.name: _file_sha256(path) for path in sorted(directory.glob("page_*.png")) if path.is_file()}


def _write_manifest(output_dir: Path, manifest: dict[str, Any]) -> None:
    manifest["overall_status"] = manifest["status"]
    deck = Path(manifest["pptx"])
    manifest["pptx_sha256"] = _file_sha256(deck) if deck.is_file() else None
    pdf = Path(manifest["pdf"]) if manifest.get("pdf") else None
    manifest["pdf_sha256"] = _file_sha256(pdf) if pdf is not None and pdf.is_file() else None
    text_metrics = Path(manifest["text_metrics"]) if manifest.get("text_metrics") else None
    manifest["text_metrics_sha256"] = _file_sha256(text_metrics) if text_metrics is not None and text_metrics.is_file() else None
    manifest["pptx_png_sha256"] = _page_hashes(Path(manifest["pptx_png_dir"]) if manifest.get("pptx_png_dir") else None)
    manifest["pdf_png_sha256"] = _page_hashes(Path(manifest["pdf_png_dir"]) if manifest.get("pdf_png_dir") else None)
    destination = output_dir / "render_manifest.json"
    destination.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def execute(args: argparse.Namespace) -> int:
    deck = _resolve(args.deck)
    output_dir = _resolve(args.output_dir)
    manifest = _new_manifest(deck)
    pdf_ready = False
    direct_ready = False
    exit_code = 1

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        output_dir = output_dir.resolve()
        basename = _validate_basename(args.basename if args.basename is not None else deck.stem)
        if not deck.is_file():
            raise RenderError(f"Deck does not exist or is not a file: {deck}")
        if deck.suffix.lower() != ".pptx":
            raise RenderError(f"--deck must name a .pptx file: {deck}")
        deck = deck.resolve(strict=True)

        pdf_path = (output_dir / f"{basename}.pdf").resolve(strict=False)
        pdf_png_dir = (output_dir / "pdf_png").resolve(strict=False)
        pptx_png_dir = (output_dir / "pptx_png").resolve(strict=False)
        text_metrics_path = (output_dir / "text_metrics.json").resolve(strict=False)
        _prepare_pdf_target(pdf_path)
        _prepare_pdf_target(text_metrics_path)
        pdf_png_dir.mkdir(parents=True, exist_ok=True)
        _clear_page_pngs(pdf_png_dir)
        _clear_page_pngs(pptx_png_dir)

        if args.method == "auto":
            backends = ["powerpoint", "libreoffice"] if os.name == "nt" else ["libreoffice"]
        else:
            backends = [args.method]

        for position, backend in enumerate(backends):
            if position:
                # Never combine stale PDF/PNG artifacts from different attempts.
                _prepare_pdf_target(pdf_path)
                _clear_page_pngs(pdf_png_dir)
                _clear_page_pngs(pptx_png_dir)
                manifest["backend"] = None
                manifest["pdf"] = None
                manifest["pdf_png_dir"] = None
                manifest["text_metrics"] = None
                manifest["page_count"] = 0

            manifest["attempted_backends"].append(backend)
            if backend == "powerpoint":
                pptx_png_dir.mkdir(parents=True, exist_ok=True)
                result = _run_powerpoint(deck, pdf_path, pptx_png_dir, args.dpi)
            else:
                result = _run_libreoffice(deck, pdf_path, args.renderer_path)
            manifest["errors"].extend(f"{backend}: {message}" for message in result["errors"])

            if not result.get("pdf_created") or not _is_nonempty_file(pdf_path):
                if _is_nonempty_file(pdf_path):
                    manifest["errors"].append(f"{backend}: renderer reported PDF failure despite an output file")
                continue

            manifest["backend"] = backend
            manifest["pdf"] = str(pdf_path.resolve())
            if backend == "powerpoint" and _is_nonempty_file(text_metrics_path):
                manifest["text_metrics"] = str(text_metrics_path.resolve())
            try:
                page_count = _render_pdf_png(pdf_path, pdf_png_dir, args.dpi)
            except PdfRenderError as error:
                manifest["page_count"] = error.page_count
                manifest["errors"].append(f"{backend}: {_plain_error(error)}")
                # A malformed PowerPoint PDF can be recovered by auto's LO fallback.
                if args.method == "auto" and backend == "powerpoint" and position + 1 < len(backends):
                    continue
                break

            manifest["page_count"] = page_count
            manifest["pdf_png_dir"] = str(pdf_png_dir.resolve())
            pdf_ready = True

            if backend == "powerpoint":
                direct_ready = _complete_png_set(pptx_png_dir, page_count)
                if not direct_ready:
                    manifest["errors"].append(
                        "powerpoint: direct Slide.Export PNG set is incomplete or does not match the PDF page count"
                    )
                    _clear_page_pngs(pptx_png_dir)
            if direct_ready:
                manifest["pptx_png_dir"] = str(pptx_png_dir.resolve())
                manifest["pptx_pdf_comparison_basis"] = (
                    "direct PowerPoint Slide.Export PNG pages versus PyMuPDF rasterization "
                    "of the PowerPoint SaveAs(ppSaveAsPDF=32) PDF"
                )
            else:
                manifest["pptx_png_dir"] = None
                manifest["pptx_pdf_comparison_basis"] = (
                    "not_independent: PDF rasterization only; no complete direct PPTX PNG set"
                )
            break

        if not pdf_ready:
            if not manifest["errors"]:
                manifest["errors"].append("No renderer produced a usable PDF")
            manifest["status"] = "failed"
        else:
            manifest["pdf"] = str(pdf_path.resolve())
            manifest["direct_pptx_render"] = direct_ready
            if direct_ready and not manifest["errors"]:
                manifest["status"] = "success"
            else:
                manifest["status"] = "partial"
            # PDF + PDF PNG + unavailable direct PPTX PNG is an allowed partial
            # delivery.  A complete direct set with operational errors remains
            # non-zero so cleanup/launcher failures are not silently hidden.
            exit_code = 0 if not direct_ready or not manifest["errors"] else 1
    except Exception as error:
        manifest["errors"].append(_plain_error(error))
        manifest["status"] = "failed"
        manifest["direct_pptx_render"] = False
        manifest["pptx_png_dir"] = None
        exit_code = 1

    try:
        _write_manifest(output_dir, manifest)
    except Exception as error:
        print(f"render_deck.py: cannot write render_manifest.json: {_plain_error(error)}", file=sys.stderr)
        return 1

    print(f"{manifest['status']}: {output_dir / 'render_manifest.json'}")
    return exit_code


def _dpi(value: str) -> int:
    try:
        dpi = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("DPI must be an integer") from error
    if not 1 <= dpi <= 1200:
        raise argparse.ArgumentTypeError("DPI must be between 1 and 1200")
    return dpi


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export PPTX to PDF, PDF-derived PNGs, and (with PowerPoint) direct slide PNGs."
    )
    parser.add_argument("--deck", required=True, help="Input .pptx path")
    parser.add_argument("--output-dir", required=True, help="Directory for PDF, PNG, and manifest outputs")
    parser.add_argument("--method", choices=("auto", "powerpoint", "libreoffice"), default="auto")
    parser.add_argument("--basename", default=None, help="Output PDF basename (default: input deck stem)")
    parser.add_argument("--dpi", type=_dpi, default=DEFAULT_DPI, help="PNG resolution (default: 144)")
    parser.add_argument(
        "--renderer-path",
        default=None,
        help="LibreOffice soffice executable; PowerPoint COM does not use this option",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return execute(args)
    except Exception as error:
        # Path.resolve failures can occur before an output directory is usable.
        print(f"render_deck.py: {_plain_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
