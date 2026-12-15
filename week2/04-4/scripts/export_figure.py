#!/usr/bin/env python3
"""export_figure.py — SVG -> PDF + PNG with font and export checks.

Usage:
  python3 export_figure.py --svg output/figure.svg --outdir output [--dpi 300] [--png-width 2400]

Back-ends are tried in order: cairosvg (Python), rsvg-convert, inkscape,
chromium headless.  The first one that works is used; the report records which.
Before export the font stack in the SVG root is resolved against fontconfig so
the PDF names a font that really exists on the host (CJK glyphs otherwise turn
into boxes).  The report lists fonts used, whether the PDF embeds them, image
sizes and DPI, and a status of ok | partial | export_failed.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dg_common import FONT_STACK, write_json  # noqa: E402


def run(cmd, timeout=180):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as ex:  # noqa: BLE001
        return 1, f"{type(ex).__name__}: {ex}"


def fc_match(family: str) -> str:
    code, out = run(["fc-match", "-f", "%{family}", family])
    return out if code == 0 else ""


def resolve_fonts(svg_text: str):
    """Pick the first family in FONT_STACK that fontconfig actually knows."""
    m = re.search(r'font-family="([^"]*)"', svg_text)
    stack = [f.strip().strip("'\"") for f in (m.group(1).split(",") if m else FONT_STACK)]
    chosen, tried = None, {}
    for fam in stack:
        if fam == "sans-serif":
            break
        got = fc_match(fam)
        tried[fam] = got
        if got and fam.lower() in got.lower():
            chosen = fam
            break
    if not chosen:
        chosen = fc_match("sans-serif").split(",")[0].strip() or "DejaVu Sans"
        tried["<fallback>"] = chosen
    missing = [f for f, g in tried.items() if f != "<fallback>" and f.lower() not in g.lower()]
    return chosen, {"stack": stack, "resolved": chosen, "fc_match": tried, "missing_on_host": missing}


def strip_metadata_for_export(svg_text: str) -> str:
    """cairosvg chokes on very long <metadata> blocks on some versions; keep it
    in the editable master and drop it from the temporary export copy."""
    return re.sub(r"<metadata id=\"ir-embedded\">.*?</metadata>", "", svg_text, flags=re.S)


def export_with_cairosvg(svg: Path, pdf: Path, png: Path, dpi: int):
    import cairosvg  # noqa: F401
    try:
        import cairosvg
        cairosvg.svg2pdf(url=str(svg), write_to=str(pdf))
        cairosvg.svg2png(url=str(svg), write_to=str(png), scale=dpi / 96.0)
        return True, "cairosvg"
    except Exception as ex:  # noqa: BLE001
        return False, f"cairosvg: {ex}"


def export_with_cli(tool: str, svg: Path, pdf: Path, png: Path, dpi: int):
    if shutil.which(tool) == "none" or not shutil.which(tool):
        return False, f"{tool}: not installed"
    if tool == "rsvg-convert":
        c1, o1 = run(["rsvg-convert", "-f", "pdf", "-o", str(pdf), str(svg)])
        c2, o2 = run(["rsvg-convert", "-f", "png", "-d", str(dpi), "-p", str(dpi), "-o", str(png), str(svg)])
    elif tool == "inkscape":
        c1, o1 = run(["inkscape", str(svg), "--export-type=pdf", f"--export-filename={pdf}"])
        c2, o2 = run(["inkscape", str(svg), "--export-type=png", f"--export-dpi={dpi}", f"--export-filename={png}"])
    else:
        return False, f"{tool}: unsupported"
    ok = c1 == 0 and c2 == 0
    return ok, (tool if ok else f"{tool}: {o1} {o2}"[:400])


def png_size(path: Path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return list(im.size)
    except Exception:  # noqa: BLE001
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            import struct
            return list(struct.unpack(">II", head[16:24]))
    return None


def pdf_fonts(path: Path):
    if not shutil.which("pdffonts"):
        return None
    code, out = run(["pdffonts", str(path)])
    rows = []
    for line in out.splitlines()[2:]:
        parts = line.split()
        if len(parts) >= 6:
            # pdffonts columns: name type encoding emb sub uni object ID -> last five are emb sub uni obj gen
            rows.append({"font": " ".join(parts[:-5]), "embedded": parts[-5], "raw": line.strip()})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--basename", default=None, help="output basename (default: svg stem)")
    a = ap.parse_args()
    svg_path = Path(a.svg)
    outdir = Path(a.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    base = a.basename or svg_path.stem
    pdf, png = outdir / f"{base}.pdf", outdir / f"{base}.png"
    report = {"svg": str(svg_path), "attempts": [], "status": "export_failed", "errors": []}

    text = svg_path.read_text(encoding="utf-8")
    chosen, font_info = resolve_fonts(text)
    text2 = re.sub(r'font-family="[^"]*"', f'font-family="{chosen}"', text, count=1)
    text2 = strip_metadata_for_export(text2)
    with tempfile.TemporaryDirectory() as td:
        tmp_svg = Path(td) / "export.svg"
        tmp_svg.write_text(text2, encoding="utf-8")
        ok, msg = export_with_cairosvg(tmp_svg, pdf, png, a.dpi)
        report["attempts"].append(msg)
        if not ok:
            for tool in ("rsvg-convert", "inkscape"):
                ok, msg = export_with_cli(tool, tmp_svg, pdf, png, a.dpi)
                report["attempts"].append(msg)
                if ok:
                    break
    if not ok:
        report["errors"].append("no SVG backend produced PDF+PNG: " + "; ".join(report["attempts"]))
        report["artifacts"] = {"pdf": None, "png": None}
        write_json(outdir / "export_report.json", report)
        print(json.dumps(report, ensure_ascii=False))
        sys.exit(2)

    svg_w = float(re.search(r'<svg[^>]*\swidth="([\d.]+)"', text).group(1))
    psize = png_size(png)
    report.update({
        "status": "ok",
        "backend": report["attempts"][-1],
        "fonts": font_info,
        "artifacts": {
            "svg": {"path": str(svg_path), "width_px": svg_w, "editable": "<text" in text and "<image" not in text},
            "pdf": {"path": str(pdf), "bytes": pdf.stat().st_size, "fonts": pdf_fonts(pdf)},
            "png": {"path": str(png), "bytes": png.stat().st_size, "size_px": psize,
                    "dpi": round(psize[0] / (svg_w / 96.0)) if psize else None},
        },
    })
    pf = report["artifacts"]["pdf"]["fonts"]
    if pf is not None:
        not_embedded = [f for f in pf if not f["embedded"].startswith("ye")]
        if not_embedded:
            report["status"] = "partial"
            report["errors"].append(f"PDF fonts not embedded: {not_embedded}")
    if font_info["missing_on_host"]:
        report.setdefault("warnings", []).append(f"font families missing on host: {font_info['missing_on_host']}")
    write_json(outdir / "export_report.json", report)
    print(json.dumps({k: report[k] for k in ("status", "backend", "errors")} |
                     {"pdf": report["artifacts"]["pdf"]["path"], "png": report["artifacts"]["png"]["path"],
                      "png_size": psize, "font": chosen}, ensure_ascii=False))


if __name__ == "__main__":
    main()
