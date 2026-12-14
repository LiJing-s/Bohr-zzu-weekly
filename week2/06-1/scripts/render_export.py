#!/usr/bin/env python3
"""Render PPTX to PDF/PNG and record actual renderer and font checks."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from common import budget_timeout, command_version, load_json, safe_case_id, sha256_file, write_json

try:
    from pptx import Presentation
except ImportError as error:
    raise SystemExit("python-pptx>=1.0 is required") from error


def run(command, timeout=300, env=None):
    try:
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=budget_timeout(timeout), check=False, env=env)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 124, "", "Command exceeded stage/shared deadline")
    except OSError as error:
        return subprocess.CompletedProcess(command, 126, "", str(error))


def render_libreoffice(executable, pptx, target_pdf, timeout):
    with tempfile.TemporaryDirectory(prefix="pap-lo-", dir=str(target_pdf.parent)) as temporary:
        profile = Path(temporary) / "profile"
        completed = run([
            executable,
            f"-env:UserInstallation={profile.resolve().as_uri()}",
            "--headless",
            "--convert-to",
            "pdf:impress_pdf_Export",
            "--outdir",
            temporary,
            str(pptx),
        ], timeout=timeout)
        produced = Path(temporary) / (pptx.stem + ".pdf")
        if completed.returncode == 0 and produced.is_file():
            shutil.copy2(produced, target_pdf)
        output = (completed.stdout + "\n" + completed.stderr).strip()
        return completed.returncode == 0 and target_pdf.is_file(), output, command_version([executable, "--version"])


def render_powerpoint(executable, pptx, target_pdf, timeout):
    script = r'''
$ErrorActionPreference = "Stop"
$presentation = $null
$application = $null
try {
  $application = New-Object -ComObject PowerPoint.Application
  Write-Output ("PowerPoint " + $application.Version)
  $presentation = $application.Presentations.Open($env:PAP_PPTX, $true, $false, $false)
  $presentation.SaveAs($env:PAP_PDF, 32)
  $presentation.Close()
  $presentation = $null
} finally {
  if ($presentation -ne $null) { $presentation.Close() }
  if ($application -ne $null) { $application.Quit() }
}
'''
    env = os.environ.copy()
    env["PAP_PPTX"] = str(pptx)
    env["PAP_PDF"] = str(target_pdf)
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        return False, "PowerShell is unavailable for PowerPoint COM rendering", "unknown"
    completed = run([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], timeout=timeout, env=env)
    output = (completed.stdout + "\n" + completed.stderr).strip()
    return completed.returncode == 0 and target_pdf.is_file(), output, output.splitlines()[0] if output else "Microsoft PowerPoint"


def pdf_page_count(pdfinfo, pdf):
    if not pdfinfo:
        return None
    completed = run([pdfinfo, str(pdf)], timeout=60)
    match = re.search(r"^Pages:\s+(\d+)", completed.stdout, re.MULTILINE)
    return int(match.group(1)) if match else None


def inspect_fonts(pdffonts, pdf):
    if pdffonts:
        completed = run([pdffonts, str(pdf)], timeout=60)
        if completed.returncode:
            return None, [], "pdffonts failed: " + completed.stderr.strip(), "pdffonts"
        fonts = []
        for line in completed.stdout.splitlines()[2:]:
            if not line.strip():
                continue
            match = re.search(r"\s+(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
            fonts.append({"raw": line.strip(), "name": line.split()[0], "embedded": match.group(1) == "yes" if match else None})
        embedded = all(font["embedded"] is True for font in fonts) if fonts else None
        return embedded, fonts, "", "pdffonts"
    try:
        import pymupdf
    except ImportError:
        return None, [], "Neither pdffonts nor PyMuPDF is available; PDF font embedding was not verified", "unavailable"
    try:
        document = pymupdf.open(str(pdf))
        fonts = []
        seen = set()
        for page_number, page in enumerate(document, 1):
            for item in page.get_fonts(full=True):
                xref = int(item[0])
                if xref in seen:
                    continue
                seen.add(xref)
                basefont = str(item[3])
                font_type = str(item[2])
                if font_type == "Type3":
                    embedded = True  # Type3 glyph procedures reside in the PDF itself.
                    byte_count = None
                else:
                    try:
                        extracted = document.extract_font(xref)
                        byte_count = len(extracted[3]) if extracted and len(extracted) > 3 else 0
                        embedded = byte_count > 0
                    except (ValueError, RuntimeError):
                        byte_count = 0
                        embedded = False
                fonts.append({"name": basefont, "type": font_type, "xref": xref, "embedded": embedded, "font_program_bytes": byte_count, "first_page": page_number})
        document.close()
        version = getattr(pymupdf, "VersionBind", "unknown")
        tool = f"PyMuPDF {version} font objects"
        embedded = all(font["embedded"] is True for font in fonts) if fonts else None
        return embedded, fonts, "", tool
    except Exception as error:
        return None, [], f"PyMuPDF font inspection failed: {error}", "PyMuPDF"


def validate_bound_review(review, pptx, plan_path, png_paths, case_id, slide_count):
    """A self-declared pass is rejected unless it covers this exact plan, PPTX and rendered images."""
    if review.get("case_id") != str(case_id):
        raise ValueError("Visual review case_id differs from rendered case")
    if not plan_path or review.get("plan_sha256") != sha256_file(plan_path):
        raise ValueError("Visual review requires --plan and must match its current SHA-256")
    if review.get("pptx_sha256") != sha256_file(pptx):
        raise ValueError("Visual review is stale: PPTX SHA-256 differs")
    if review.get("reviewed_pages") != list(range(1, slide_count + 1)):
        raise ValueError("reviewed_pages must contain every page in order")
    records = review.get("pages", [])
    if len(records) != slide_count:
        raise ValueError("Visual review pages must match rendered slide count")
    expected_checks = {"scientific_claims_to_sources", "numeric_units_and_attribution", "figure_number_panel_crop", "conclusion_scope_and_limitations", "notes_and_transition", "no_overflow_or_occlusion", "template_and_safety_region"}
    expected_narrative = {"research_question", "central_contribution", "method", "result", "conclusion", "limitation"}
    for index, (record, png) in enumerate(zip(records, png_paths), 1):
        if record.get("page_index") != index or Path(record.get("png_path", "")).resolve() != Path(png).resolve():
            raise ValueError(f"Visual review page {index} is not bound to its actual PNG path")
        if record.get("png_sha256") != sha256_file(png):
            raise ValueError(f"Visual review page {index} is stale: PNG SHA-256 differs")
        checks = record.get("checks", {})
        if set(checks) != expected_checks or set(checks.values()) != {"pass"}:
            raise ValueError(f"Visual review page {index} must explicitly pass every required scientific/visual check; N/A requires a review note")
    narratives = review.get("narrative_review", {})
    if set(narratives) != expected_narrative or any(item.get("status") != "pass" or not str(item.get("basis", "")).strip() for item in narratives.values()):
        raise ValueError("Narrative review must give an actual basis and pass for question, contribution, method, result, conclusion and limitation")
    reviewer_record = str(review.get("reviewer_record", "")).strip()
    if not reviewer_record or reviewer_record.lower() == "unfilled":
        raise ValueError("Visual review must identify its actual reviewer/session record")
    from datetime import datetime
    try:
        review_time = datetime.fromisoformat(str(review.get("reviewed_utc") or "").strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Visual review requires an actual ISO-8601 reviewed_utc timestamp") from error
    if review_time.utcoffset() is None or review_time.utcoffset().total_seconds() != 0:
        raise ValueError("reviewed_utc must explicitly use UTC (Z or +00:00)")
    if review.get("issues"): 
        raise ValueError("Visual review cannot pass while unresolved issues remain listed")


def failure_report(args, error):
    """Persist honest structured failure even when renderer discovery/execution fails."""
    try:
        pptx = Path(args.pptx).resolve()
        output_dir = Path(args.output_dir).resolve()
        pdf = Path(args.pdf).resolve() if args.pdf else output_dir / f"{safe_case_id(args.case_id)}.pdf"
        try:
            count = len(Presentation(str(pptx)).slides)
        except Exception:
            count = 0
        report = {
            "schema_version": "1.1", "case_id": str(args.case_id), "status": "fail",
            "source_pptx": str(pptx), "source_pptx_sha256": sha256_file(pptx) if pptx.is_file() else None,
            "pdf": None, "pdf_sha256": None, "png_pages": [], "slide_count": count, "pdf_page_count": 0,
            "renderer": {"name": "failed", "version": "unknown"},
            "fonts": {"all_embedded": None, "pdf_fonts": [], "substitutions": None, "inspection_tool": "unavailable"},
            "technical_checks": [{"name": "render-pipeline", "status": "fail", "details": f"{type(error).__name__}: {error}"}],
            "visual_review": {"status": "not-run", "reviewed_pages": [], "issues": [str(error)]},
            "uncertainties": ["No verified PDF/PNG output was produced by this invocation."],
            "failed_pdf_target": str(pdf),
        }
        write_json(args.out, report)
    except Exception as secondary:
        print(f"ERROR: could not persist render failure report: {secondary}", file=sys.stderr)


LAST_ARGS = None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--renderer", choices=["auto", "libreoffice", "powerpoint"], default="auto")
    parser.add_argument("--renderer-path")
    parser.add_argument("--inspect-only", action="store_true", help="Inspect an existing real PDF produced by the environment office-renderer")
    parser.add_argument("--renderer-name", help="Optional assertion checked against the external render manifest")
    parser.add_argument("--renderer-version", help="Optional assertion checked against the external render manifest")
    parser.add_argument("--provenance", help="Required for --inspect-only: actual external command, renderer, input and output hashes")
    parser.add_argument("--pdf", help="Existing PDF path; default OUTPUT_DIR/CASE_ID.pdf")
    parser.add_argument("--plan", help="Exact current deck_plan.json; mandatory with --visual-review")
    parser.add_argument("--visual-review", help="Hash-bound scientific visual review from prepare_review_template.py")
    parser.add_argument("--dpi", type=int, default=120)
    parser.add_argument("--out", required=True)
    global LAST_ARGS
    args = parser.parse_args()
    LAST_ARGS = args
    pptx = Path(args.pptx).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_case_id(args.case_id)
    pdf = Path(args.pdf).resolve() if args.pdf else output_dir / f"{stem}.pdf"
    slide_count = len(Presentation(str(pptx)).slides)
    renderer_record = {"name": "not-run", "version": "unknown"}
    uncertainties = []
    technical = []
    render_ok = pdf.is_file() if args.inspect_only else False
    render_log = "Inspection-only mode; PDF supplied externally"
    if args.inspect_only and not pdf.is_file():
        raise FileNotFoundError(f"inspect-only requires an existing PDF: {pdf}")
    if args.inspect_only:
        if not args.provenance:
            raise ValueError("--inspect-only requires --provenance from the actual external render")
        provenance = load_json(args.provenance)
        required = ["renderer_name", "renderer_version", "command", "source_pptx", "source_pptx_sha256", "pdf", "pdf_sha256"]
        missing = [field for field in required if not provenance.get(field)]
        if missing:
            raise ValueError(f"External render manifest lacks {missing}")
        if provenance["source_pptx_sha256"] != sha256_file(pptx):
            raise ValueError("External render was not produced from the current PPTX (source SHA-256 mismatch)")
        if provenance["pdf_sha256"] != sha256_file(pdf):
            raise ValueError("Delivered PDF differs from the externally rendered PDF (SHA-256 mismatch)")
        if Path(provenance["source_pptx"]).resolve() != pptx or Path(provenance["pdf"]).resolve() != pdf:
            raise ValueError("External render manifest paths differ from the inspected source/output paths")
        if args.renderer_name and args.renderer_name != provenance["renderer_name"]:
            raise ValueError("--renderer-name contradicts external render manifest")
        if args.renderer_version and args.renderer_version != provenance["renderer_version"]:
            raise ValueError("--renderer-version contradicts external render manifest")
        renderer_record = {
            "name": provenance["renderer_name"],
            "version": provenance["renderer_version"],
            "mode": "external-render-inspection",
            "provenance": str(Path(args.provenance).resolve()),
            "command": provenance["command"],
        }
        render_log = "Verified external render manifest: " + json.dumps(provenance, ensure_ascii=False)
    if not args.inspect_only:
        libreoffice = args.renderer_path if args.renderer in {"auto", "libreoffice"} and args.renderer_path else shutil.which("soffice") or shutil.which("libreoffice")
        powerpoint = args.renderer_path if args.renderer == "powerpoint" and args.renderer_path else None
        if not powerpoint and args.renderer in {"auto", "powerpoint"} and os.name == "nt":
            candidates = [Path(os.environ.get("ProgramFiles", "")) / "Microsoft Office/root/Office16/POWERPNT.EXE", Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WindowsApps/POWERPNT.EXE"]
            powerpoint = next((str(path) for path in candidates if path.is_file()), None)
        if args.renderer == "libreoffice" and not libreoffice:
            raise RuntimeError("LibreOffice requested but not found")
        if args.renderer == "powerpoint" and not powerpoint:
            raise RuntimeError("PowerPoint requested but not found")
        if libreoffice and args.renderer in {"auto", "libreoffice"}:
            renderer_record = {"name": "LibreOffice", "path": str(libreoffice)}
            with tempfile.TemporaryDirectory(prefix="pap-fresh-pdf-", dir=str(output_dir)) as temporary:
                fresh_pdf = Path(temporary) / f"{stem}.pdf"
                render_ok, render_log, version = render_libreoffice(libreoffice, pptx, fresh_pdf, 300)
                if render_ok:
                    shutil.copy2(fresh_pdf, pdf)
            renderer_record["version"] = version
        elif powerpoint and args.renderer in {"auto", "powerpoint"}:
            renderer_record = {"name": "Microsoft PowerPoint", "path": str(powerpoint)}
            with tempfile.TemporaryDirectory(prefix="pap-fresh-pdf-", dir=str(output_dir)) as temporary:
                fresh_pdf = Path(temporary) / f"{stem}.pdf"
                render_ok, render_log, version = render_powerpoint(powerpoint, pptx, fresh_pdf, 300)
                if render_ok:
                    shutil.copy2(fresh_pdf, pdf)
            renderer_record["version"] = version
        else:
            raise RuntimeError("No renderer found; use environment office-renderer or rerun with --inspect-only --pdf existing.pdf")
    (output_dir / "renderer.log").write_text(render_log + "\n", encoding="utf-8")
    technical.append({"name": "real-pdf-render", "status": "pass" if render_ok and pdf.read_bytes()[:4] == b"%PDF" else "fail", "details": render_log or f"PDF: {pdf}"})
    page_count = pdf_page_count(shutil.which("pdfinfo"), pdf) if pdf.is_file() else None
    png_records = []
    pdftoppm = shutil.which("pdftoppm")
    if render_ok and pdftoppm:
        with tempfile.TemporaryDirectory(prefix="pap-png-", dir=str(output_dir)) as temporary:
            prefix = Path(temporary) / "page"
            completed = run([pdftoppm, "-png", "-r", str(args.dpi), str(pdf), str(prefix)], timeout=600)
            produced = sorted(Path(temporary).glob("page-*.png"), key=lambda path: int(re.search(r"(\d+)$", path.stem).group(1)))
            for old in output_dir.glob(f"{stem}_page_*.png"):
                if re.fullmatch(re.escape(stem) + r"_page_\d{3}\.png", old.name):
                    old.unlink()
            for index, source in enumerate(produced, 1):
                target = output_dir / f"{stem}_page_{index:03d}.png"
                shutil.copy2(source, target)
                png_records.append(str(target))
        if completed.returncode:
            technical.append({"name": "png-render", "status": "fail", "details": completed.stderr.strip()})
    elif render_ok:
        uncertainties.append("pdftoppm unavailable; PNG previews were not generated")
        technical.append({"name": "png-render", "status": "fail", "details": "pdftoppm unavailable"})
    if page_count is None:
        page_count = len(png_records)
        uncertainties.append("PDF page count inferred from rendered PNG count")
    technical.append({"name": "page-count-match", "status": "pass" if page_count == slide_count and len(png_records) == slide_count else "fail", "details": f"PPTX={slide_count}, PDF={page_count}, PNG={len(png_records)}"})
    technical.append({"name": "nonempty-previews", "status": "pass" if png_records and all(Path(path).stat().st_size > 1000 for path in png_records) else "fail", "details": "Each preview must exist and contain more than a trivial empty file"})
    all_embedded, fonts, font_warning, font_tool = inspect_fonts(shutil.which("pdffonts"), pdf) if pdf.is_file() else (None, [], "No PDF", "unavailable")
    if font_warning:
        uncertainties.append(font_warning)
    technical.append({"name": "pdf-fonts-embedded", "status": "pass" if all_embedded is True else "warn", "details": f"All reported fonts embedded; inspected with {font_tool}" if all_embedded is True else f"Font embedding unavailable or incomplete; tool={font_tool}; inspect font records"})
    visual_review = {"status": "not-run", "reviewed_pages": [], "issues": []}
    if args.visual_review:
        review = load_json(args.visual_review)
        if review.get("status") == "pass":
            validate_bound_review(review, pptx, args.plan, png_records, args.case_id, slide_count)
        elif not args.plan:
            raise ValueError("Visual review requires --plan for current-plan binding")
        pending_pages = review.get("pages", [])
        stale_pending = len(pending_pages) != len(png_records) or any(item.get("png_sha256") != sha256_file(record) or Path(item.get("png_path", "")).resolve() != Path(record).resolve() for item, record in zip(pending_pages, png_records))
        if review.get("plan_sha256") != sha256_file(args.plan) or review.get("pptx_sha256") != sha256_file(pptx) or stale_pending:
            raise ValueError("Pending visual review refers to a different plan/PPTX/PNG")
        visual_review = review
        review_status = review.get("status", "not-run")
        technical_status = review_status if review_status in {"pass", "warn", "fail"} else "warn"
        technical.append({"name": "visual-review-coverage", "status": technical_status, "details": f"{len(review.get('reviewed_pages', []))} current page(s) reviewed with plan/PPTX/PNG hashes and scientific narrative coverage"})
    else:
        technical.append({"name": "visual-review-coverage", "status": "warn", "details": "No visual review record; prepare review template and inspect every real PNG"})
    overall = "fail" if any(check["status"] == "fail" for check in technical) else ("pass" if all(check["status"] == "pass" for check in technical) else "warn")
    report = {
        "schema_version": "1.1",
        "case_id": str(args.case_id),
        "plan_sha256": sha256_file(args.plan) if args.plan else None,
        "status": overall,
        "source_pptx": str(pptx),
        "source_pptx_sha256": sha256_file(pptx),
        "pdf": str(pdf) if render_ok and pdf.is_file() else None,
        "pdf_sha256": sha256_file(pdf) if render_ok and pdf.is_file() else None,
        "png_pages": png_records,
        "slide_count": slide_count,
        "pdf_page_count": page_count or 0,
        "renderer": renderer_record,
        "fonts": {"all_embedded": all_embedded, "pdf_fonts": fonts, "substitutions": None, "substitution_status": "not-run", "inspection_tool": font_tool},
        "technical_checks": technical,
        "visual_review": visual_review,
        "uncertainties": uncertainties,
    }
    write_json(args.out, report)
    print(json.dumps({"status": overall, "slides": slide_count, "pdf_pages": page_count, "png_pages": len(png_records), "all_fonts_embedded": all_embedded, "output": str(Path(args.out).resolve())}, ensure_ascii=False))
    return 2 if overall == "fail" else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        if LAST_ARGS is not None:
            failure_report(LAST_ARGS, error)
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
