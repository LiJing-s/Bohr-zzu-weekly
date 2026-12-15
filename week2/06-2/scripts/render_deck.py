#!/usr/bin/env python3
"""Export PPTX to PDF and each slide to PNG using real installed tools."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pptx", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--dpi", type=int, default=140)
    parser.add_argument("--timeout", type=int, default=120)
    return parser.parse_args()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command, timeout):
    started = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    return {
        "command": command,
        "returncode": started.returncode,
        "stdout": started.stdout[-12000:],
        "stderr": started.stderr[-12000:],
    }


def main():
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": "1.0",
        "input": str(args.pptx.resolve()),
        "status": "failed",
        "visual_review": "not_run",
        "commands": [],
        "scope": "Export/render evidence only; scientific and visual correctness require inspection."
    }
    try:
        if not args.pptx.is_file():
            raise FileNotFoundError(f"PPTX not found: {args.pptx}")
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        pdftoppm = shutil.which("pdftoppm")
        pdfinfo = shutil.which("pdfinfo")
        if not all([soffice, pdftoppm, pdfinfo]):
            raise RuntimeError("Required LibreOffice/Poppler tools are not all installed.")
        with tempfile.TemporaryDirectory(prefix="paper-ppt-render-", dir=args.output_dir) as profile:
            profile_uri = Path(profile).as_uri()
            command = [soffice, "--headless", "--norestore", "--nologo",
                       f"-env:UserInstallation={profile_uri}", "--convert-to",
                       "pdf:impress_pdf_Export", "--outdir", str(args.output_dir),
                       str(args.pptx.resolve())]
            conversion = run(command, args.timeout)
            report["commands"].append(conversion)
        pdf = args.output_dir / (args.pptx.stem + ".pdf")
        if conversion["returncode"] != 0 or not pdf.is_file() or pdf.stat().st_size == 0:
            raise RuntimeError("LibreOffice did not produce a nonempty PDF; inspect command output.")

        info = run([pdfinfo, str(pdf)], 30)
        report["commands"].append(info)
        if info["returncode"] != 0:
            raise RuntimeError("pdfinfo failed on exported PDF.")
        match = re.search(r"^Pages:\s+(\d+)", info["stdout"], re.MULTILINE)
        report["pdf_pages"] = int(match.group(1)) if match else None
        report["pdfinfo"] = info["stdout"]

        preview_dir = args.output_dir / "previews"
        preview_dir.mkdir(exist_ok=True)
        prefix = preview_dir / "slide"
        preview = run([pdftoppm, "-png", "-r", str(args.dpi), str(pdf), str(prefix)], args.timeout)
        report["commands"].append(preview)
        if preview["returncode"] != 0:
            raise RuntimeError("pdftoppm failed to generate slide previews.")
        previews = sorted(preview_dir.glob("slide-*.png"))
        if not previews:
            raise RuntimeError("No PNG previews were generated.")
        if report["pdf_pages"] is not None and len(previews) != report["pdf_pages"]:
            raise RuntimeError(f"Preview count {len(previews)} differs from PDF pages {report['pdf_pages']}.")

        version = run([soffice, "--version"], 20)
        report["tool_versions"] = {"libreoffice": version["stdout"].strip() or version["stderr"].strip()}
        pdffonts = shutil.which("pdffonts")
        if pdffonts:
            fonts = run([pdffonts, str(pdf)], 30)
            report["commands"].append(fonts)
            report["embedded_and_substituted_font_observations"] = fonts["stdout"] if fonts["returncode"] == 0 else fonts["stderr"]
        report.update({
            "status": "rendered",
            "input_sha256": sha256(args.pptx),
            "pdf": str(pdf),
            "pdf_size_bytes": pdf.stat().st_size,
            "pdf_sha256": sha256(pdf),
            "preview_count": len(previews),
            "previews": [str(path) for path in previews],
            "dpi": args.dpi,
        })
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        report["error"] = str(exc)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "pdf": report.get("pdf"),
                      "previews": report.get("preview_count", 0), "report": str(args.report)}, ensure_ascii=False))
    return 0 if report["status"] == "rendered" else 1


if __name__ == "__main__":
    raise SystemExit(main())

