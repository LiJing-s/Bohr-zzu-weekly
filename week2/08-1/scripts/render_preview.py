#!/usr/bin/env python3
"""Render an editable presentation to real PDF/PNG previews with a JSON report.

Standard-library Python only. LibreOffice and Poppler are required for rendering.
No placeholder PDF or image is ever generated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def command_result(cmd: list[str], timeout: int) -> dict:
    completed = subprocess.run(
        cmd,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    return {
        "command": cmd,
        "returncode": completed.returncode,
        "stdout_tail": completed.stdout[-4000:],
        "stderr_tail": completed.stderr[-4000:],
    }


def natural_pngs(directory: Path) -> list[Path]:
    def key(path: Path) -> tuple[int, str]:
        match = re.search(r"(\d+)$", path.stem)
        return (int(match.group(1)) if match else 10**9, path.name)

    return sorted(directory.glob("slide-*.png"), key=key)


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editable", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--work-dir", required=True, type=Path)
    parser.add_argument("--expected-slides", type=positive_int)
    parser.add_argument("--dpi", type=positive_int, default=120)
    parser.add_argument("--timeout", type=positive_int, default=180)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    editable = args.editable.resolve()
    output_dir = args.output_dir.resolve()
    work_dir = args.work_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "render_report.json"
    report = {
        "status": "running",
        "started_at": utc_now(),
        "editable": str(editable),
        "output_dir": str(output_dir),
        "expected_slides": args.expected_slides,
        "requested_dpi": args.dpi,
        "timeout_seconds_per_command": args.timeout,
        "commands": [],
        "warnings": [],
    }
    write_json(report_path, report)
    stage = "input inventory"

    try:
        if not editable.is_file():
            raise FileNotFoundError(f"Editable presentation not found: {editable}")
        if editable.suffix.lower() not in {".pptx", ".odp"}:
            raise ValueError("Expected a .pptx or .odp editable presentation")
        if not 50 <= args.dpi <= 300:
            raise ValueError("--dpi must be between 50 and 300")

        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        pdftoppm = shutil.which("pdftoppm")
        if not soffice:
            raise RuntimeError("LibreOffice (soffice/libreoffice) is unavailable")
        if not pdftoppm:
            raise RuntimeError("Poppler pdftoppm is unavailable")

        report["tools"] = {"soffice": soffice, "pdftoppm": pdftoppm}
        report["editable_sha256"] = sha256(editable)

        with tempfile.TemporaryDirectory(prefix="slide-render-", dir=work_dir) as tmp:
            temp_root = Path(tmp)
            profile = temp_root / "lo-profile"
            converted = temp_root / "converted"
            rendered_pngs = temp_root / "previews"
            converted.mkdir()
            rendered_pngs.mkdir()

            stage = "LibreOffice PDF conversion"
            convert_cmd = [
                soffice,
                "--headless",
                "--nologo",
                "--nodefault",
                "--nolockcheck",
                "--nofirststartwizard",
                f"-env:UserInstallation={profile.resolve().as_uri()}",
                "--convert-to",
                "pdf",
                "--outdir",
                str(converted),
                str(editable),
            ]
            conversion = command_result(convert_cmd, args.timeout)
            report["commands"].append(conversion)
            if conversion["returncode"] != 0:
                raise RuntimeError(
                    f"LibreOffice exited {conversion['returncode']}; see commands"
                )

            candidates = list(converted.glob("*.pdf"))
            if len(candidates) != 1 or candidates[0].stat().st_size < 8:
                raise RuntimeError("LibreOffice did not produce exactly one nonempty PDF")
            if candidates[0].read_bytes()[:5] != b"%PDF-":
                raise RuntimeError("Rendered PDF has an invalid signature")

            stage = "PDF publication"
            pdf_path = output_dir / "presentation.pdf"
            shutil.copy2(candidates[0], pdf_path)
            report["pdf"] = str(pdf_path)
            report["pdf_sha256"] = sha256(pdf_path)

            page_count = None
            pdfinfo = shutil.which("pdfinfo")
            if pdfinfo:
                stage = "PDF page-count inspection"
                info = command_result([pdfinfo, str(pdf_path)], args.timeout)
                report["commands"].append(info)
                if info["returncode"] == 0:
                    match = re.search(r"^Pages:\s+(\d+)\s*$", info["stdout_tail"], re.M)
                    if match:
                        page_count = int(match.group(1))
                if page_count is None:
                    report["warnings"].append("pdfinfo page count unavailable; used PNG count")

            stage = "Poppler PNG rendering"
            raster = command_result(
                [
                    pdftoppm,
                    "-png",
                    "-r",
                    str(args.dpi),
                    str(pdf_path),
                    str(rendered_pngs / "slide"),
                ],
                args.timeout,
            )
            report["commands"].append(raster)
            if raster["returncode"] != 0:
                raise RuntimeError(
                    f"pdftoppm exited {raster['returncode']}; see commands"
                )

            new_pngs = natural_pngs(rendered_pngs)
            if not new_pngs:
                raise RuntimeError("pdftoppm produced no slide PNGs")
            for png in new_pngs:
                with png.open("rb") as handle:
                    header = handle.read(24)
                if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
                    raise RuntimeError(f"Invalid PNG produced: {png.name}")
            if page_count is None:
                page_count = len(new_pngs)
            if len(new_pngs) != page_count:
                raise RuntimeError(
                    f"PDF has {page_count} pages but {len(new_pngs)} PNGs were rendered"
                )
            if args.expected_slides is not None and page_count != args.expected_slides:
                raise RuntimeError(
                    f"Expected {args.expected_slides} slides, rendered {page_count}"
                )

            stage = "PNG publication"
            previews = output_dir / "previews"
            previews.mkdir(exist_ok=True)
            for stale in previews.glob("slide-*.png"):
                if stale.is_file() or stale.is_symlink():
                    stale.unlink()
            published = []
            for index, source in enumerate(new_pngs, start=1):
                target = previews / f"slide-{index:03d}.png"
                shutil.copy2(source, target)
                published.append(str(target))

            report["page_count"] = page_count
            report["previews"] = published
            report["status"] = "completed"
            report["completed_at"] = utc_now()
            write_json(report_path, report)

        print(f"Rendering completed: {report['page_count']} pages; report={report_path}")
        return 0
    except Exception as exc:
        report["status"] = "failed"
        report["failed_at"] = utc_now()
        report["error"] = {
            "stage": stage,
            "type": type(exc).__name__,
            "message": str(exc),
        }
        write_json(report_path, report)
        print(f"Rendering failed at {stage}: {exc}; report={report_path}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
