#!/usr/bin/env python3
"""把可编辑 SVG 真实渲染为 PNG / PDF，并做导出核验。

渲染器探测顺序（记录实际使用的渲染器，失败则按序回退，绝不静默成功）：
  PDF: cairosvg -> rsvg-convert -> inkscape -> soffice(LibreOffice)
  PNG: cairosvg -> rsvg-convert -> inkscape -> soffice+pdftoppm -> ImageMagick(convert)

核验内容：
- 文件魔数：PNG 为 \\x89PNG，PDF 为 %PDF；
- 非空大小；
- SVG 可解析且含 <text> 元素（文字保持可编辑，未全部转路径）；
- PNG 像素尺寸（手动解析 IHDR，不依赖 PIL）；
- PDF 页数（优先 pypdf，回退按 /Type /Page 计数）与可打开性；
- PDF 文本可选中（调用 pdftotext，若缺失则记为未核验，不谎报成功）；
- 字体嵌入（调用 pdffonts，若缺失则记为未核验）。

用法：
  python3 render_export.py --svg figure.svg --out-dir /app/output [--png-dpi 300] [--formats svg,png,pdf] [--verify-json verify.json]
退出码：0 = 全部成功；1 = 有导出失败；2 = 参数/文件错误。
"""

import argparse
import glob
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET


def _which(*names):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def detect_renderers():
    r = {"cairosvg": False, "rsvg": None, "inkscape": None, "soffice": None, "imagemagick": None,
         "pdftoppm": _which("pdftoppm"), "pdftotext": _which("pdftotext"), "pdffonts": _which("pdffonts")}
    try:
        import cairosvg  # noqa: F401
        r["cairosvg"] = True
    except Exception:
        pass
    r["rsvg"] = _which("rsvg-convert")
    r["inkscape"] = _which("inkscape")
    r["soffice"] = _which("soffice", "libreoffice")
    r["imagemagick"] = _which("convert")
    return r


def _run(cmd, timeout=180):
    return subprocess.run(cmd, capture_output=True, text=False, timeout=timeout)


def render_pdf(svg, out_pdf, r, log):
    for name in ("cairosvg", "rsvg", "inkscape", "soffice"):
        if not r[name]:
            continue
        try:
            if name == "cairosvg":
                import cairosvg
                cairosvg.svg2pdf(url=svg, write_to=out_pdf)
            elif name == "rsvg":
                _run([r["rsvg"], "-f", "pdf", "-o", out_pdf, svg])
            elif name == "inkscape":
                _run([r["inkscape"], svg, "--export-type=pdf", "--export-filename=%s" % out_pdf])
            elif name == "soffice":
                outdir = os.path.dirname(out_pdf)
                _run([r["soffice"], "--headless", "--convert-to", "pdf", "--outdir", outdir, svg])
                # LibreOffice 生成同名 pdf
                base = os.path.splitext(os.path.basename(svg))[0]
                produced = os.path.join(outdir, base + ".pdf")
                if os.path.isfile(produced) and os.path.abspath(produced) != os.path.abspath(out_pdf):
                    os.replace(produced, out_pdf)
            if os.path.isfile(out_pdf) and os.path.getsize(out_pdf) > 0:
                log.append({"format": "pdf", "renderer": name, "status": "ok"})
                return True
        except Exception as e:
            log.append({"format": "pdf", "renderer": name, "status": "failed", "error": str(e)})
    log.append({"format": "pdf", "renderer": None, "status": "failed", "error": "no renderer available"})
    return False


def render_png(svg, out_png, dpi, r, log):
    for name in ("cairosvg", "rsvg", "inkscape", "soffice", "imagemagick"):
        if not r[name]:
            continue
        try:
            if name == "cairosvg":
                import cairosvg
                cairosvg.svg2png(url=svg, write_to=out_png, dpi=dpi)
            elif name == "rsvg":
                _run([r["rsvg"], "-d", str(dpi), "-p", str(dpi), "-o", out_png, svg])
            elif name == "inkscape":
                _run([r["inkscape"], svg, "--export-type=png", "--export-filename=%s" % out_png, "--export-dpi=%d" % dpi])
            elif name == "soffice":
                # soffice -> pdf -> pdftoppm
                if not r["pdftoppm"]:
                    continue
                tmpdir = os.path.dirname(out_png)
                tmp_pdf = os.path.join(tmpdir, "_render_tmp.pdf")
                _run([r["soffice"], "--headless", "--convert-to", "pdf", "--outdir", tmpdir, svg])
                produced = os.path.join(tmpdir, os.path.splitext(os.path.basename(svg))[0] + ".pdf")
                if not os.path.isfile(produced):
                    continue
                if os.path.abspath(produced) != os.path.abspath(tmp_pdf):
                    os.replace(produced, tmp_pdf)
                prefix = os.path.join(tmpdir, "_render_tmp")
                _run([r["pdftoppm"], "-png", "-r", str(dpi), tmp_pdf, prefix])
                first = prefix + "-1.png"
                if os.path.isfile(first):
                    if os.path.abspath(first) != os.path.abspath(out_png):
                        os.replace(first, out_png)
                    for f in glob.glob(prefix + "-*.png"):
                        try:
                            os.remove(f)
                        except OSError:
                            pass
                    try:
                        os.remove(tmp_pdf)
                    except OSError:
                        pass
            elif name == "imagemagick":
                _run([r["imagemagick"], "-density", str(dpi), svg, out_png])
            if os.path.isfile(out_png) and os.path.getsize(out_png) > 0:
                log.append({"format": "png", "renderer": name, "status": "ok", "dpi": dpi})
                return True
        except Exception as e:
            log.append({"format": "png", "renderer": name, "status": "failed", "error": str(e)})
    log.append({"format": "png", "renderer": None, "status": "failed", "error": "no renderer available"})
    return False


# ---------- 核验 ----------
def _magic(path, n=8):
    with open(path, "rb") as f:
        return f.read(n)


def verify_svg(path):
    res = {"format": "svg", "path": path, "exists": os.path.isfile(path)}
    if not res["exists"]:
        res["error"] = "missing"
        return res
    res["size"] = os.path.getsize(path)
    res["non_empty"] = res["size"] > 0
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        res["parseable"] = True
        res["is_svg_root"] = root.tag.endswith("svg")
        texts = [el for el in root.iter() if el.tag.endswith("text")]
        res["text_element_count"] = len(texts)
        res["has_editable_text"] = len(texts) > 0
        ids = [el.attrib["id"] for el in root.iter() if el.attrib.get("id")]
        res["id_count"] = len(ids)
    except Exception as e:
        res["parseable"] = False
        res["error"] = str(e)
    return res


def _png_size(path):
    with open(path, "rb") as f:
        head = f.read(33)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return w, h


def verify_png(path):
    res = {"format": "png", "path": path, "exists": os.path.isfile(path)}
    if not res["exists"]:
        res["error"] = "missing"
        return res
    res["size"] = os.path.getsize(path)
    res["non_empty"] = res["size"] > 0
    res["magic_ok"] = _magic(path, 8) == b"\x89PNG\r\n\x1a\n"
    sz = _png_size(path)
    if sz:
        res["width_px"], res["height_px"] = sz
        res["dimensions_ok"] = sz[0] > 0 and sz[1] > 0
    else:
        res["dimensions_ok"] = False
    return res


def _pdf_pages(path, r):
    # 优先 pypdf
    try:
        from pypdf import PdfReader
        with open(path, "rb") as f:
            return len(PdfReader(f).pages)
    except Exception:
        pass
    try:
        from PyPDF2 import PdfReader
        with open(path, "rb") as f:
            return len(PdfReader(f).pages)
    except Exception:
        pass
    # 回退：统计 /Type /Page
    try:
        data = open(path, "rb").read()
        return len(re.findall(rb"/Type\s*/Page[^s]", data))
    except Exception:
        return None


def verify_pdf(path, r):
    res = {"format": "pdf", "path": path, "exists": os.path.isfile(path)}
    if not res["exists"]:
        res["error"] = "missing"
        return res
    res["size"] = os.path.getsize(path)
    res["non_empty"] = res["size"] > 0
    res["magic_ok"] = _magic(path, 4) == b"%PDF"
    res["pages"] = _pdf_pages(path, r)
    res["pages_ok"] = res["pages"] is not None and res["pages"] >= 1
    # 文本可选中
    if r["pdftotext"] and res["magic_ok"]:
        p = subprocess.run([r["pdftotext"], path, "-"], capture_output=True, text=True, timeout=60)
        txt = (p.stdout or "").strip()
        res["text_selectable"] = len(txt) > 0
        res["text_sample"] = txt[:120]
    else:
        res["text_selectable"] = None
    # 字体嵌入
    if r["pdffonts"] and res["magic_ok"]:
        p = subprocess.run([r["pdffonts"], path], capture_output=True, text=True, timeout=60)
        out = p.stdout or ""
        font_rows = []
        for l in out.splitlines():
            stripped = l.strip()
            if not stripped or stripped.startswith("-"):
                continue
            parts = l.split()
            # pdffonts 列：name type encoding emb sub uni objectID
            if len(parts) >= 7 and parts[0] != "name":
                font_rows.append(parts)
        res["fonts"] = len(font_rows)
        if font_rows:
            emb_flags = [row[3].lower() == "yes" for row in font_rows]
            res["fonts_embedded"] = all(emb_flags)
            res["fonts_not_embedded"] = [row[0] for row, flag in zip(font_rows, emb_flags) if not flag]
        else:
            res["fonts_embedded"] = None
    else:
        res["fonts"] = None
        res["fonts_embedded"] = None
    return res


def main():
    ap = argparse.ArgumentParser(description="SVG -> PNG/PDF 真实渲染与导出核验")
    ap.add_argument("--svg", required=True, help="输入 SVG 路径")
    ap.add_argument("--out-dir", required=True, help="输出目录")
    ap.add_argument("--png-dpi", type=int, default=300, help="PNG 光栅 DPI（默认 300）")
    ap.add_argument("--formats", default="svg,png,pdf", help="逗号分隔：svg,png,pdf")
    ap.add_argument("--verify-json", default=None, help="核验报告 JSON 路径")
    args = ap.parse_args()

    if not os.path.isfile(args.svg):
        print("错误：SVG 不存在: %s" % args.svg, file=sys.stderr)
        sys.exit(2)

    # 输入必须是可解析的 SVG（含 <svg> 根元素），否则拒绝渲染，避免把非 SVG 文件
    # 误当作文本交给渲染器造成"假成功"。
    try:
        _t = ET.parse(args.svg)
        _root = _t.getroot()
        if not _root.tag.endswith("svg"):
            print("错误：输入不是 SVG 文档（根元素为 %s）: %s" % (_root.tag, args.svg), file=sys.stderr)
            sys.exit(2)
    except ET.ParseError as e:
        print("错误：输入 SVG 无法解析: %s" % e, file=sys.stderr)
        sys.exit(2)

    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    os.makedirs(args.out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(args.svg))[0]
    r = detect_renderers()

    report = {"svg": args.svg, "renderers_detected": {k: v for k, v in r.items() if v}, "results": [], "render_log": []}
    failures = 0

    out_svg = os.path.join(args.out_dir, base + ".svg")
    if "svg" in formats:
        if os.path.abspath(args.svg) != os.path.abspath(out_svg):
            import shutil as _sh
            _sh.copyfile(args.svg, out_svg)
        v = verify_svg(out_svg)
        report["results"].append(v)
        if not (v.get("parseable") and v.get("is_svg_root") and v.get("non_empty")):
            failures += 1
            if not v.get("has_editable_text"):
                print("WARNING: SVG 没有可编辑 <text> 元素（文字可能全部转成了路径）")

    if "png" in formats:
        out_png = os.path.join(args.out_dir, base + ".png")
        ok = render_png(args.svg, out_png, args.png_dpi, r, report["render_log"])
        v = verify_png(out_png)
        report["results"].append(v)
        if not ok or not (v.get("magic_ok") and v.get("dimensions_ok") and v.get("non_empty")):
            failures += 1

    if "pdf" in formats:
        out_pdf = os.path.join(args.out_dir, base + ".pdf")
        ok = render_pdf(args.svg, out_pdf, r, report["render_log"])
        v = verify_pdf(out_pdf, r)
        report["results"].append(v)
        if not ok or not (v.get("magic_ok") and v.get("pages_ok") and v.get("non_empty")):
            failures += 1

    report["all_passed"] = failures == 0
    if args.verify_json:
        with open(args.verify_json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        print("RESULT: FAIL (%d 个导出未通过核验)" % failures, file=sys.stderr)
        sys.exit(1)
    print("RESULT: PASS（全部导出通过核验）", file=sys.stderr)
    sys.exit(0)


if __name__ == "__main__":
    main()
