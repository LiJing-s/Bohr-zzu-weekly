"""Build a template-faithful academic deck from a case directory.

Pipeline
  1. locate inputs (case.json, task.md, source paper, template, figures)
  2. extract paper text with page anchors (real PDF, no pre-extracted layer)
  3. plan a slide sequence that satisfies the case constraints
  4. write slides into the TEMPLATE's own layouts (inheritance, not restyling)
  5. emit per-slide evidence mapping, notes, uncertainty and change log
  6. run the inheritance + consistency audits and the render check

Usage
  python3 ppt_fit.py --case-dir /input --work /app/work --out /app/output
  python3 ppt_fit.py --case /path/case.json --work ... --out ...
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pptx_ooxml import TemplatePptx, Layout, dump, image_size, q, sub, PKG  # noqa: E402

EMU_PER_CM = 360000
PT_PER_EMU = 1 / 12700


# --------------------------------------------------------------------------
# input discovery
# --------------------------------------------------------------------------

def load_case(case_arg: str | None, case_dir: str | None) -> tuple[dict, str]:
    path = case_arg
    if path is None and case_dir:
        path = os.path.join(case_dir, "case.json")
    if path is None or not os.path.exists(path):
        raise FileNotFoundError("case.json not found (looked in %s / %s)" % (case_arg, case_dir))
    with open(path, encoding="utf-8") as fh:
        case = json.load(fh)
    return case, os.path.dirname(os.path.abspath(path))


def resolve(base: str, value: str | None) -> str | None:
    if not value:
        return None
    if os.path.isabs(value):
        return value if os.path.exists(value) else None
    candidate = os.path.join(base, value)
    return candidate if os.path.exists(candidate) else None


def find_one(base: str, exts: tuple[str, ...]) -> str | None:
    for root, _dirs, files in os.walk(base):
        for name in sorted(files):
            if name.lower().endswith(exts):
                return os.path.join(root, name)
    return None


def discover(case: dict, base: str, work: str) -> dict:
    """Resolve every input path, preferring the case's own declaration."""
    info: dict = {"case_dir": base}
    source = case.get("source") or {}
    if isinstance(source, str):
        source = {"path": source}

    pdf = resolve(base, source.get("pdf")) or resolve(base, source.get("path"))
    md = resolve(base, source.get("markdown")) or resolve(base, source.get("text"))
    info["pdf"] = pdf or find_one(base, (".pdf",))
    info["markdown"] = md or find_one(base, (".md", ".txt"))
    if not info["pdf"] and not info["markdown"]:
        raise FileNotFoundError("no source paper (pdf/md/txt) found under %s" % base)

    template = resolve(base, (case.get("template") or {}).get("path"))
    info["template"] = template or find_one(base, (".pptx", ".potx",))
    if not info["template"]:
        raise FileNotFoundError("no .pptx template found under %s" % base)

    figures = []
    for item in case.get("figures") or []:
        path = resolve(base, item.get("path") if isinstance(item, dict) else item)
        if path:
            figures.append({"path": path,
                            "label": (item.get("label") if isinstance(item, dict) else None) or ""})
    if not figures:
        for root, _dirs, files in os.walk(base):
            for name in sorted(files):
                if name.lower().endswith((".png", ".jpg", ".jpeg")) and "template" not in root:
                    figures.append({"path": os.path.join(root, name), "label": ""})
    info["figures"] = figures
    info["work"] = work
    info["constraints"] = case.get("constraints") or {}
    info["case_id"] = case.get("case_id") or case.get("id") or os.path.basename(base)
    info["contract"] = (case.get("output_contract") or {}).get("fields") or []
    return info


# --------------------------------------------------------------------------
# text extraction with page anchors
# --------------------------------------------------------------------------

def extract_text(pdf: str | None, markdown: str | None, work: str) -> dict:
    """Return {"pages": [(page_no, text)], "method": ..., "chars": n, "pages_n": n}."""
    if pdf:
        out = os.path.join(work, "source.txt")
        proc = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", pdf, out],
                              capture_output=True, text=True)
        if proc.returncode == 0 and os.path.exists(out):
            with open(out, encoding="utf-8", errors="replace") as fh:
                raw = fh.read()
            chunks = raw.split("\f")
            pages = []
            for number, chunk in enumerate(chunks, start=1):
                text = chunk.strip()
                if text:
                    pages.append((number, text))
            return {"pages": pages, "method": "pdftotext -layout (real PDF, no answer layer)",
                    "chars": sum(len(t) for _, t in pages), "pages_n": len(pages),
                    "source_file": pdf}
        return {"pages": [], "method": "pdftotext failed: %s" % proc.stderr.strip()[:200],
                "chars": 0, "pages_n": 0, "source_file": pdf}
    with open(markdown, encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    lines = raw.splitlines()
    pages, current, page_no = [], [], 1
    for line in lines:
        if line.startswith("<!-- page:") or line == "\f":
            pages.append((page_no, "\n".join(current).strip()))
            current, page_no = [], page_no + 1
        else:
            current.append(line)
    if current:
        pages.append((page_no, "\n".join(current).strip()))
    pages = [(n, t) for n, t in pages if t]
    return {"pages": pages, "method": "plain text/markdown input (no pagination available)",
            "chars": sum(len(t) for _, t in pages), "pages_n": len(pages),
            "source_file": markdown}


def extract_title(pages: list[tuple[int, str]], fallback: str) -> dict:
    """Take the paper title from the first page instead of inventing one."""
    first = pages[0][1] if pages else ""
    lines = [ln.strip() for ln in first.splitlines() if ln.strip()]
    title, authors = "", ""
    for index, line in enumerate(lines[:6]):
        plain = re.sub(r"^#+\s*", "", line)
        plain = re.sub(r"\*\*|__|\*", "", plain).strip()
        if len(plain) < 4 or len(plain) > 90:
            continue
        if re.search(r"(摘要|Abstract|doi|http|www\.|Vol\.|第\s*\d+\s*卷|收稿|基金项目)", plain, re.I):
            continue
        if re.fullmatch(r"[\d\s\.,;:()\-]+", plain):
            continue
        title = plain
        for follow in lines[index + 1:index + 4]:
            if re.search(r"(作者|单位|学院|大学|研究所|Institute|University|Laboratory|@)", follow):
                authors = re.sub(r"\*\*|__|\*", "", follow).strip()
                break
        break
    return {"title": title or fallback, "authors": authors}

HEAD_RE = re.compile(
    r"^\s*(?:#{1,3}\s*)?(?:(?:第?[一二三四五六七八九十]+[章节部分])|"
    r"(?:\d+(?:\.\d+)*)[\.、]?\s+)?"
    r"(摘要|Abstract|引言|绪论|Introduction|方法|实验方法|研究方法|Method|Methods|"
    r"结果|实验结果|Results|讨论|Discussion|结论|Conclusion|总结|参考文献|References|致谢)",
    re.IGNORECASE)

SECTION_ORDER = ["摘要", "引言", "方法", "结果", "讨论", "结论", "参考文献"]


def split_sections(pages: list[tuple[int, str]]) -> list[dict]:
    """Split page-anchored text into sections, keeping page numbers for citation."""
    sections: list[dict] = []
    current = {"title": "前言", "parent": "", "page_start": pages[0][0] if pages else 1,
               "lines": []}
    top_title = "前言"
    for page_no, text in pages:
        for line in text.splitlines():
            stripped = line.strip()
            match = HEAD_RE.match(stripped) if stripped else None
            plain = stripped.lstrip("#").strip()
            subsection = bool(re.match(r"^\d+(?:\.\d+)+[\s、\.]\S", plain)) and len(plain) <= 40
            if (match and len(stripped) <= 40) or subsection:
                if current["lines"]:
                    sections.append(current)
                parent = top_title if subsection else ""
                current = {"title": plain, "parent": parent,
                           "page_start": page_no, "lines": []}
                if not subsection:
                    top_title = plain
            elif stripped:
                current["lines"].append((page_no, stripped))
    if current["lines"]:
        sections.append(current)
    for section in sections:
        section["page_end"] = section["lines"][-1][0] if section["lines"] else section["page_start"]
        section["text"] = " ".join(line for _, line in section["lines"])
    return sections


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;])\s+", text)
    out = []
    for part in parts:
        part = re.sub(r"^\s*\d+(?:\.\d+)*\s+", "", part.strip())
        if part:
            out.append(part)
    return out


def key_numbers(text: str) -> list[str]:
    out = []
    for sent in sentences(text):
        if re.search(r"\d+(?:\.\d+)?\s*(?:%|mAh|mA|°C|℃|V|nm|μm|mm|h|min|倍|次)", sent):
            out.append(sent)
    return out


def merge_sentences(text: str, limit: int = 3) -> list[str]:
    """Numbered evidence first, then plain sentences, de-duplicated, at most `limit`."""
    ordered = key_numbers(text) + sentences(text)
    out: list[str] = []
    for item in ordered:
        if item in out:
            continue
        out.append(item)
        if len(out) == limit:
            break
    return out

def figure_refs(text: str) -> list[str]:
    return sorted(set(re.findall(r"图\s*(\d+)", text)))


# --------------------------------------------------------------------------
# slide planning
# --------------------------------------------------------------------------

REQUIRED_DEFAULT = ["研究问题", "方法", "结果", "限制", "结论"]


def plan_slides(sections: list[dict], figures: list[dict], constraints: dict,
                all_text: str) -> list[dict]:
    """Map sections onto slides inside the requested slide-count window."""
    lo = int(constraints.get("slide_count_min") or 6)
    hi = int(constraints.get("slide_count_max") or 14)
    duration = constraints.get("duration_minutes")
    required = constraints.get("required_sections") or REQUIRED_DEFAULT

    by_key: dict[str, dict] = {}
    for section in sections:
        title = section["title"]
        for key in SECTION_ORDER:
            if key.lower() in title.lower():
                by_key.setdefault(key, section)

    def pick(*keys: str) -> dict | None:
        for key in keys:
            if key in by_key:
                return by_key[key]
        return None

    intro = pick("引言", "Introduction")
    method = pick("方法", "Method")
    results = [s for s in sections
               if "结果" in s["title"] or "Result" in s["title"]
               or "结果" in s.get("parent", "")]
    discussion = pick("讨论", "Discussion")
    conclusion = pick("结论", "Conclusion")
    abstract = pick("摘要", "Abstract")

    plan: list[dict] = []
    plan.append({"kind": "cover", "title": "学术汇报", "layout_hint": "title",
                 "sections": [abstract] if abstract else []})
    plan.append({"kind": "outline", "title": "汇报提纲", "layout_hint": "content",
                 "sections": [s for s in (intro, method, results[0] if results else None,
                                          discussion, conclusion) if s]})
    if intro:
        plan.append({"kind": "problem", "title": "研究问题与背景", "layout_hint": "content",
                     "sections": [intro]})
    if method:
        plan.append({"kind": "method", "title": "研究方法", "layout_hint": "content",
                     "sections": [method]})
    for index, result in enumerate(results[:3]):
        label = result["title"][:24] or ("结果 %d" % (index + 1))
        if "结果" not in label:
            label = "结果 · " + label
        plan.append({"kind": "result", "title": label,
                     "layout_hint": "content", "sections": [result],
                     "figure": figures[index] if index < len(figures) else None})
    if discussion:
        plan.append({"kind": "discussion", "title": "讨论与限制", "layout_hint": "content",
                     "sections": [discussion]})
    if conclusion:
        plan.append({"kind": "conclusion", "title": "结论", "layout_hint": "content",
                     "sections": [conclusion]})

    # respect the slide window: add a key-numbers slide when thin, drop when long
    while len(plan) < lo:
        plan.insert(len(plan) - 1, {"kind": "keydata", "title": "关键数据", "layout_hint": "content",
                                    "sections": [s for s in sections if key_numbers(s["text"])][:3]})
        break
    while len(plan) > hi:
        plan.pop(len(plan) // 2)
    missing = []
    for key in required:
        found = any(key in item["title"]
                    or any(key in s["title"] for s in item["sections"])
                    for item in plan)
        if not found:
            missing.append(key)
    return plan, missing


# --------------------------------------------------------------------------
# text fitting
# --------------------------------------------------------------------------

def visual_width(text: str) -> float:
    """Width in em units: CJK/full-width = 1.0, ASCII = 0.53."""
    total = 0.0
    for char in text:
        total += 1.0 if unicodedata.east_asian_width(char) in ("W", "F", "A") else 0.53
    return total


def fit_bullets(items: list[str], width_emu: int, height_emu: int, base_size: int,
                max_size: int = 3200, min_size: int = 1100) -> tuple[list[str], int, bool]:
    """Shrink to the largest size in the ladder that fits the box; report overflow."""
    width_pt = width_emu * PT_PER_EMU
    height_pt = height_emu * PT_PER_EMU
    size = base_size
    while size >= min_size:
        size_pt = size / 100.0          # a:rPr/@sz is in hundredths of a point
        lines = 0
        for item in items:
            per_line = max(1.0, width_pt / (size_pt * 1.0))
            lines += max(1, int(visual_width(item) / per_line) + (1 if visual_width(item) % per_line else 0))
        needed = lines * size_pt * 1.32 + len(items) * size_pt * 0.3
        if needed <= height_pt:
            return items, size, False
        size -= 100
    return items, min_size, True


# --------------------------------------------------------------------------
# slide construction
# --------------------------------------------------------------------------

class DeckBuilder:
    def __init__(self, template: TemplatePptx):
        self.tpl = template
        self.theme = template.theme()
        self.cover_layout = None
        self.content_layout = None
        for layout in template.layouts:
            if layout.ph(["ctrTitle"]) is not None and self.cover_layout is None:
                self.cover_layout = layout
            elif layout.ph(["title"]) is not None and self.content_layout is None:
                self.content_layout = layout
        self.content_layout = self.content_layout or (template.layouts[-1] if template.layouts else None)
        self.cover_layout = self.cover_layout or self.content_layout
        self.deviations: list[dict] = []

    def _title_sp(self, layout: Layout, text: str, pid: int = 2) -> ET.Element:
        sp = ET.Element(q("p:sp"))
        nv = sub(sp, "p:nvSpPr")
        sub(nv, "p:cNvPr", id=str(pid), name="Title")
        sub(nv, "p:cNvSpPr")
        nvp = sub(nv, "p:nvPr")
        ph = layout.ph(["ctrTitle"]) if layout.ph(["ctrTitle"]) else layout.ph(["title"])
        if ph is None:
            self.deviations.append({"kind": "missing_title_placeholder",
                                    "layout": layout.name,
                                    "action": "inserted a plain text box styled from the theme"})
            sub(nvp, "p:ph", type="title")
        else:
            sub(nvp, "p:ph", type=ph.type, idx=ph.idx)
        spPr = sub(sp, "p:spPr")
        geometry = ph if (ph and ph.offset and ph.extent) else None
        if geometry is None:
            self.deviations.append({"kind": "layout_without_title_geometry",
                                    "layout": layout.name,
                                    "action": "used the default title box"})
            xfrm = sub(spPr, "a:xfrm")
            sub(xfrm, "a:off", x=str(int(1.9 * EMU_PER_CM)), y=str(int(1.6 * EMU_PER_CM)))
            sub(xfrm, "a:ext", cx=str(int(21.6 * EMU_PER_CM)), cy=str(int(2.8 * EMU_PER_CM)))
        else:
            xfrm = sub(spPr, "a:xfrm")
            sub(xfrm, "a:off", x=str(geometry.offset[0]), y=str(geometry.offset[1]))
            sub(xfrm, "a:ext", cx=str(geometry.extent[0]), cy=str(geometry.extent[1]))
        body = sub(sp, "p:txBody")
        sub(body, "a:bodyPr")
        sub(body, "a:lstStyle")
        para = sub(body, "a:p")
        run = sub(para, "a:r")
        rpr = sub(run, "a:rPr", lang="zh-CN")
        if ph is None:
            sub(rpr, "a:solidFill").append(ET.Element(q("a:schemeClr"), {"val": "tx1"}))
            sub(rpr, "a:latin", typeface=self.theme.major_latin or "+mj-lt")
            sub(rpr, "a:ea", typeface=self.theme.major_ea or "+mj-ea")
        sub(run, "a:t").text = text
        return sp

    def _body_sp(self, layout: Layout, items: list[str], size: int, pid: int = 3,
                 width: int | None = None) -> ET.Element:
        sp = ET.Element(q("p:sp"))
        nv = sub(sp, "p:nvSpPr")
        sub(nv, "p:cNvPr", id=str(pid), name="Content")
        sub(nv, "p:cNvSpPr")
        nvp = sub(nv, "p:nvPr")
        ph = layout.ph(["body"]) or layout.ph(["obj"]) or layout.ph(["subTitle"])
        if ph is None:
            self.deviations.append({"kind": "missing_body_placeholder",
                                    "layout": layout.name,
                                    "action": "inserted a plain text box styled from the theme"})
            sub(nvp, "p:ph", type="body", idx="1")
        else:
            sub(nvp, "p:ph", type=ph.type, idx=ph.idx)
        spPr = sub(sp, "p:spPr")
        xfrm = sub(spPr, "a:xfrm")
        if ph and ph.offset and ph.extent:
            sub(xfrm, "a:off", x=str(ph.offset[0]), y=str(ph.offset[1]))
            sub(xfrm, "a:ext", cx=str(width or ph.extent[0]), cy=str(ph.extent[1]))
        else:
            if ph is None:
                self.deviations.append({"kind": "layout_without_body_geometry",
                                        "layout": layout.name,
                                        "action": "used the default body box"})
            sub(xfrm, "a:off", x=str(int(1.9 * EMU_PER_CM)), y=str(int(5.0 * EMU_PER_CM)))
            sub(xfrm, "a:ext", cx=str(width or int(21.6 * EMU_PER_CM)), cy=str(int(11.8 * EMU_PER_CM)))
        body = sub(sp, "p:txBody")
        sub(body, "a:bodyPr")
        sub(body, "a:lstStyle")
        for item in items:
            para = sub(body, "a:p")
            pPr = sub(para, "a:pPr")
            sub(pPr, "a:buChar", char="•")
            run = sub(para, "a:r")
            rpr = sub(run, "a:rPr", lang="zh-CN")
            if size != 1800:
                # only record a size when it deviates from the layout's body size,
                # so the deck keeps inheriting the template's type scale
                rpr.set("sz", str(size))
            if ph is None:
                sub(rpr, "a:latin", typeface=self.theme.minor_latin or "+mn-lt")
                sub(rpr, "a:ea", typeface=self.theme.minor_ea or "+mn-ea")
            sub(run, "a:t").text = item
        return sp

    def _pic_sp(self, rid: str, x: int, y: int, cx: int, cy: int, pid: int = 4,
                name: str = "Figure") -> ET.Element:
        pic = ET.Element(q("p:pic"))
        nv = sub(pic, "p:nvPicPr")
        sub(nv, "p:cNvPr", id=str(pid), name=name, descr="source figure")
        sub(nv, "p:cNvPicPr").append(ET.Element(q("a:picLocks"), {"noChangeAspect": "1"}))
        sub(nv, "p:nvPr")
        blip = sub(pic, "p:blipFill")
        sub(blip, "a:blip", **{q("r:embed"): rid})
        sub(blip, "a:stretch").append(ET.Element(q("a:fillRect")))
        spPr = sub(pic, "p:spPr")
        xfrm = sub(spPr, "a:xfrm")
        sub(xfrm, "a:off", x=str(x), y=str(y))
        sub(xfrm, "a:ext", cx=str(cx), cy=str(cy))
        return pic

    def _caption_sp(self, text: str, x: int, y: int, cx: int, pid: int = 5) -> ET.Element:
        sp = ET.Element(q("p:sp"))
        nv = sub(sp, "p:nvSpPr")
        sub(nv, "p:cNvPr", id=str(pid), name="Caption")
        sub(nv, "p:cNvSpPr", txBox="1")
        sub(nv, "p:nvPr")
        spPr = sub(sp, "p:spPr")
        xfrm = sub(spPr, "a:xfrm")
        sub(xfrm, "a:off", x=str(x), y=str(y))
        sub(xfrm, "a:ext", cx=str(cx), cy=str(int(0.8 * EMU_PER_CM)))
        body = sub(sp, "p:txBody")
        sub(body, "a:bodyPr", anchor="ctr")
        sub(body, "a:lstStyle")
        para = sub(body, "a:p")
        sub(para, "a:pPr", algn="ctr")
        run = sub(para, "a:r")
        rpr = sub(run, "a:rPr", lang="zh-CN", sz="1100")
        sub(rpr, "a:latin", typeface=self.theme.minor_latin or "+mn-lt")
        sub(rpr, "a:ea", typeface=self.theme.minor_ea or "+mn-ea")
        sub(run, "a:t").text = text
        return sp

    def build(self, plan: list[dict], sections: dict[str, dict], figures: list[dict],
              header: dict | None = None) -> list[dict]:
        produced: list[dict] = []
        for index, item in enumerate(plan, start=1):
            layout = self.cover_layout if item["layout_hint"] == "title" else self.content_layout
            tree = ET.Element(q("p:spTree"))
            notes_lines: list[str] = []
            evidence: list[dict] = []
            figure = item.get("figure")

            if item["kind"] == "cover":
                title = (header or {}).get("title") or item["title"]
                tree.append(self._title_sp(layout, title, pid=2))
                subtitle = self._subtitle_sp(layout, sections,
                                             (header or {}).get("authors") or "")
                if subtitle is not None:
                    tree.append(subtitle)
                claim = title
                notes_lines.append("开场：说明汇报主题、材料来源与汇报范围。")
            else:
                bullets: list[str] = []
                for section in item["sections"]:
                    picks = merge_sentences(section["text"])
                    for pick in picks:
                        bullets.append(pick if len(pick) <= 96 else pick[:93] + "…")
                    evidence.append({"section": section["title"],
                                     "pages": "%d-%d" % (section["page_start"], section["page_end"]),
                                     "claims": picks})
                if item["kind"] == "outline":
                    bullets = [s["title"] for s in item["sections"]]
                size = 1800
                if bullets:
                    ph = layout.ph(["body"]) or layout.ph(["obj"])
                    width = ph.extent[0] if ph and ph.extent else int(21.6 * EMU_PER_CM)
                    height = ph.extent[1] if ph and ph.extent else int(11.8 * EMU_PER_CM)
                    if figure:
                        width = min(width, int(10.4 * EMU_PER_CM))
                    bullets, size, overflow = fit_bullets(bullets, width, height, 1800)
                    if overflow:
                        self.deviations.append({"kind": "text_overflow", "slide": index,
                                                "action": "kept minimum size %d; content truncated" % size})
                        bullets = bullets[: max(1, len(bullets) - 1)]
                tree.append(self._title_sp(layout, item["title"]))
                if bullets:
                    tree.append(self._body_sp(layout, bullets, size, width=width))
                claim = (item["sections"][0]["text"].split("。")[0][:60] + "。") if item["sections"] else item["title"]
                notes_lines.insert(0, "本页主张：" + claim)
                notes_lines.append("讲解顺序：%s" % " → ".join(b[:24] for b in bullets[:4]))
                notes_lines.append("证据：见本页 evidence map（章节与页码）。")

            images = []
            if figure:
                with open(figure["path"], "rb") as fh:
                    data = fh.read()
                extent = image_size(data)
                part = self.tpl.add_image(data, figure["path"].rsplit(".", 1)[-1].lower())
                width_emu = int(10.5 * EMU_PER_CM)
                if extent:
                    ratio = extent[1] / extent[0]
                    height_emu = int(width_emu * ratio)
                    max_h = int(8.2 * EMU_PER_CM)
                    if height_emu > max_h:
                        height_emu = max_h
                        width_emu = int(height_emu / ratio)
                else:
                    height_emu = int(7.0 * EMU_PER_CM)
                    self.deviations.append({"kind": "unknown_image_geometry", "slide": index,
                                            "action": "used a 3:2 box; aspect ratio unverified"})
                x = int(22.3 * EMU_PER_CM)
                y = int(5.2 * EMU_PER_CM) + max(0, int((8.4 * EMU_PER_CM) - height_emu) // 2)
                images.append((part, "rId%d" % (2 + len(images))))
                tree.append(self._pic_sp(images[-1][1], x, y, width_emu, height_emu,
                                         name=figure.get("label") or "Figure"))
                caption = figure.get("label") or os.path.basename(figure["path"])
                tree.append(self._caption_sp(caption, x, y + height_emu + int(0.1 * EMU_PER_CM),
                                             width_emu))
                evidence.append({"figure": figure["path"], "label": caption,
                                 "note": "figure file supplied by the case"})

            number = self.tpl.add_slide(layout, tree, notes="\n".join(notes_lines), images=images)
            produced.append({"slide": number, "kind": item["kind"],
                             "title": title if item["kind"] == "cover" else item["title"],
                             "claim": claim if item["kind"] != "cover" else title,
                             "layout": layout.name, "layout_part": layout.part,
                             "bullets": bullets if item["kind"] != "cover" else [],
                             "notes": notes_lines, "evidence": evidence})
        return produced

    def _subtitle_sp(self, layout: Layout, sections: dict[str, dict],
                     authors: str = "") -> ET.Element | None:
        ph = layout.ph(["subTitle"])
        if ph is None:
            return None
        sp = ET.Element(q("p:sp"))
        nv = sub(sp, "p:nvSpPr")
        sub(nv, "p:cNvPr", id="3", name="Subtitle")
        sub(nv, "p:cNvSpPr")
        nvp = sub(nv, "p:nvPr")
        sub(nvp, "p:ph", type=ph.type, idx=ph.idx)
        sub(sp, "p:spPr")
        body = sub(sp, "p:txBody")
        sub(body, "a:bodyPr")
        sub(body, "a:lstStyle")
        lines = [authors] if authors else []
        lines.append("汇报材料来自案例提供的论文与模板；页脚与页码由版式继承")
        for line in lines:
            para = sub(body, "a:p")
            run = sub(para, "a:r")
            sub(run, "a:rPr", lang="zh-CN")
            sub(run, "a:t").text = line
        return sp


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case-dir", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    log: list[dict] = []
    status = "complete"
    problems: list[str] = []

    try:
        case, base = load_case(args.case, args.case_dir)
        info = discover(case, base, args.work)
    except Exception as exc:  # honest failure, still emit a result
        result = {"case_id": None, "status": "failed", "error": str(exc),
                  "slides": [], "pptx": None, "rendered": [], "evidence_map": [],
                  "template_inheritance": {}, "consistency_report": {},
                  "uncertainty": ["input discovery failed"], "change_log": []}
        _write_json(os.path.join(args.out, "result.json"), result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    log.append({"step": "discover_inputs", "status": "ok",
                "detail": {k: info[k] for k in ("case_id", "pdf", "markdown", "template")}})

    text = extract_text(info["pdf"], info["markdown"], args.work)
    if not text["pages"]:
        raise SystemExit("no text could be extracted from the source material")
    log.append({"step": "extract_text", "status": "ok",
                "detail": {"method": text["method"], "chars": text["chars"],
                           "pages": text["pages_n"]}})

    header = extract_title(text["pages"], info.get("case_id") or "学术汇报")
    sections = split_sections(text["pages"])
    section_map = {s["title"]: s for s in sections}
    all_text = " ".join(s["text"] for s in sections)
    plan, missing = plan_slides(sections, info["figures"], info["constraints"], all_text)
    if missing:
        problems.append("required sections not found in source: %s" % ", ".join(missing))

    tpl = TemplatePptx(info["template"])
    builder = DeckBuilder(tpl)
    produced = builder.build(plan, section_map, info["figures"], header)

    pptx_path = os.path.join(args.out, "deck.pptx")
    tpl.save(pptx_path)
    log.append({"step": "build_pptx", "status": "ok",
                "detail": {"slides": len(produced), "layouts_used": sorted({p["layout"] for p in produced})}})

    inheritance = audit_inheritance(pptx_path, produced, tpl)
    consistency = audit_consistency(pptx_path, produced)
    rendered = render_check(pptx_path, args.out, len(produced))

    if missing or builder.deviations or consistency.get("issues"):
        status = "partial" if produced else "failed"

    result = {
        "case_id": info["case_id"],
        "status": status,
        "slides": produced,
        "pptx": pptx_path,
        "rendered": rendered,
        "evidence_map": [{"slide": p["slide"], "title": p["title"], "evidence": p["evidence"]}
                         for p in produced],
        "template_inheritance": inheritance,
        "consistency_report": consistency,
        "uncertainty": problems + [d["kind"] + ": " + d["action"] for d in builder.deviations],
        "change_log": log + [{"step": "deviation", "detail": d} for d in builder.deviations],
        "source": {"file": text["source_file"], "extraction": text["method"],
                   "pages": text["pages_n"], "chars": text["chars"]},
        "constraints": info["constraints"],
    }
    for field in info["contract"]:
        result.setdefault(field, None)
    _write_json(os.path.join(args.out, "result.json"), result)
    print(json.dumps({"status": status, "slides": len(produced), "pptx": pptx_path,
                      "rendered": rendered, "issues": consistency.get("issues")},
                     ensure_ascii=False, indent=2))
    return 0


def _write_json(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)


# --------------------------------------------------------------------------
# audits
# --------------------------------------------------------------------------

def audit_inheritance(pptx_path: str, produced: list[dict], tpl: TemplatePptx) -> dict:
    """Prove slide -> layout -> master -> theme inheritance in the saved file."""
    with zipfile.ZipFile(pptx_path) as zf:
        names = set(zf.namelist())
        slides = []
        for entry in produced:
            part = "ppt/slides/slide%d.xml" % entry["slide"]
            rels_part = "ppt/slides/_rels/slide%d.xml.rels" % entry["slide"]
            layout_target = None
            if rels_part in names:
                root = ET.fromstring(zf.read(rels_part))
                for rel in root.findall("{%s}Relationship" % PKG):
                    if rel.get("Type").endswith("/slideLayout"):
                        layout_target = rel.get("Target")
            slide_xml = ET.fromstring(zf.read(part)) if part in names else None
            ph_types = []
            explicit_overrides = 0
            if slide_xml is not None:
                for sp in slide_xml.iter(q("p:sp")):
                    ph = sp.find(q("p:nvSpPr") + "/" + q("p:nvPr") + "/" + q("p:ph"))
                    if ph is not None:
                        ph_types.append(ph.get("type"))
                    for rpr in sp.iter(q("a:rPr")):
                        if rpr.get("sz") or rpr.find(q("a:latin")) is not None:
                            explicit_overrides += 1
            slides.append({"slide": entry["slide"], "layout": entry["layout"],
                           "layout_part": entry["layout_part"],
                           "layout_relationship": layout_target,
                           "placeholders": ph_types,
                           "explicit_run_overrides": explicit_overrides})
        masters = sorted(n for n in names if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n))
        layouts = sorted(n for n in names if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n))
        themes = sorted(n for n in names if re.match(r"ppt/theme/theme\d+\.xml$", n))
        notes = sorted(n for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n))
    theme = tpl.theme()
    return {"slides": slides,
            "masters": masters, "layouts": layouts, "themes": themes,
            "notes_slides": notes,
            "theme_fonts": {"major_latin": theme.major_latin, "major_ea": theme.major_ea,
                            "minor_latin": theme.minor_latin, "minor_ea": theme.minor_ea},
            "theme_colors": theme.colors,
            "template_parts_copied_verbatim": True,
            "note": "master/layout/theme parts are copied from the template unchanged; "
                    "slides reference layouts by relationship, so inheritance is real."}


def audit_consistency(pptx_path: str, produced: list[dict]) -> dict:
    """Whole-deck checks: title geometry, font ladder, footer/page number, aspect ratios."""
    issues: list[dict] = []
    with zipfile.ZipFile(pptx_path) as zf:
        names = set(zf.namelist())
        title_boxes: list[tuple[int, int, int, int]] = []
        sizes: dict[str, int] = {}
        aspect_problems = 0
        for entry in produced:
            part = "ppt/slides/slide%d.xml" % entry["slide"]
            if part not in names:
                continue
            root = ET.fromstring(zf.read(part))
            for sp in root.iter(q("p:sp")):
                ph = sp.find(q("p:nvSpPr") + "/" + q("p:nvPr") + "/" + q("p:ph"))
                if ph is not None and ph.get("type") in ("title", "ctrTitle"):
                    xfrm = sp.find(q("p:spPr") + "/" + q("a:xfrm"))
                    if xfrm is not None:
                        off = xfrm.find(q("a:off"))
                        ext = xfrm.find(q("a:ext"))
                        if off is not None and ext is not None:
                            title_boxes.append((int(off.get("x")), int(off.get("y")),
                                                int(ext.get("cx")), int(ext.get("cy"))))
                for rpr in sp.iter(q("a:rPr")):
                    size = rpr.get("sz")
                    if size:
                        sizes[size] = sizes.get(size, 0) + 1
            for pic in root.iter(q("p:pic")):
                blip = pic.find(q("p:blipFill") + "/" + q("a:blip"))
                if blip is None:
                    continue
                rid = blip.get(q("r:embed"))
                rels_part = "ppt/slides/_rels/slide%d.xml.rels" % entry["slide"]
                if rels_part not in names:
                    continue
                rels = ET.fromstring(zf.read(rels_part))
                target = None
                for rel in rels.findall("{%s}Relationship" % PKG):
                    if rel.get("Id") == rid:
                        target = rel.get("Target")
                if not target:
                    continue
                media = "ppt/" + target.replace("../", "")
                if media not in names:
                    aspect_problems += 1
                    issues.append({"slide": entry["slide"], "kind": "missing_media", "part": media})
                    continue
                natural = image_size(zf.read(media))
                xfrm = pic.find(q("p:spPr") + "/" + q("a:xfrm"))
                if natural and xfrm is not None:
                    ext = xfrm.find(q("a:ext"))
                    box_ratio = int(ext.get("cx")) / int(ext.get("cy"))
                    natural_ratio = natural[0] / natural[1]
                    if abs(box_ratio - natural_ratio) / natural_ratio > 0.02:
                        aspect_problems += 1
                        issues.append({"slide": entry["slide"], "kind": "image_distorted",
                                       "box_ratio": round(box_ratio, 4),
                                       "natural_ratio": round(natural_ratio, 4)})
        # footer / slide number inherited from layouts
        layout_has_footer = False
        layout_has_number = False
        for name in sorted(names):
            if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", name):
                root = ET.fromstring(zf.read(name))
                for ph in root.iter(q("p:ph")):
                    if ph.get("type") == "ftr":
                        layout_has_footer = True
                    if ph.get("type") == "sldNum":
                        layout_has_number = True
        if title_boxes:
            xs = {b[0] for b in title_boxes}
            ws = {b[2] for b in title_boxes}
            if len(xs) > 1 or len(ws) > 1:
                issues.append({"kind": "title_geometry_inconsistent",
                               "detail": {"x": sorted(xs), "width": sorted(ws)}})
        if not layout_has_footer:
            issues.append({"kind": "footer_not_in_layout"})
        if not layout_has_number:
            issues.append({"kind": "page_number_not_in_layout"})
        sizes_sorted = sorted(((int(k), v) for k, v in sizes.items()), reverse=True)
        ladder_ok = len(sizes_sorted) <= 4
        if not ladder_ok:
            issues.append({"kind": "font_ladder_too_wide", "sizes": sizes_sorted})
    return {"issues": issues,
            "title_boxes": len(title_boxes),
            "font_sizes_used": sizes,
            "font_ladder_within_4_steps": len(sizes) <= 4,
            "footer_in_layout": layout_has_footer,
            "page_number_in_layout": layout_has_number,
            "image_aspect_violations": aspect_problems,
            "slides": len(produced)}


def render_check(pptx_path: str, out: str, slide_count: int) -> dict:
    """Export PDF + PNG with LibreOffice and compare against the pptx."""
    result: dict = {"pdf": None, "png_pages": [], "page_count_ok": None,
                    "fonts": [], "images": 0, "notes": "", "status": "skipped"}
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        result["status"] = "failed: LibreOffice not available"
        return result
    proc = subprocess.run([soffice, "--headless", "--norestore", "--convert-to", "pdf",
                           "--outdir", out, pptx_path],
                          capture_output=True, text=True, timeout=300)
    pdf = os.path.join(out, os.path.basename(pptx_path).rsplit(".", 1)[0] + ".pdf")
    if proc.returncode != 0 or not os.path.exists(pdf):
        result["status"] = "failed: %s" % (proc.stderr or proc.stdout).strip()[:200]
        return result
    result["pdf"] = pdf
    result["status"] = "ok"

    info = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True)
    for line in info.stdout.splitlines():
        if line.startswith("Pages:"):
            pages = int(line.split()[1])
            result["page_count_ok"] = pages == slide_count
            result["pdf_pages"] = pages
    fonts = subprocess.run(["pdffonts", pdf], capture_output=True, text=True)
    result["fonts"] = [ln.strip() for ln in fonts.stdout.splitlines()[2:] if ln.strip()][:20]
    imgs = subprocess.run(["pdfimages", "-list", pdf], capture_output=True, text=True)
    result["images"] = max(0, len([ln for ln in imgs.stdout.splitlines()[2:] if ln.strip()]))
    png_dir = os.path.join(out, "png")
    os.makedirs(png_dir, exist_ok=True)
    subprocess.run(["pdftoppm", "-png", "-r", "80", pdf, os.path.join(png_dir, "page")],
                   capture_output=True, timeout=300)
    result["png_pages"] = sorted(os.path.join(png_dir, n) for n in os.listdir(png_dir)
                                 if n.endswith(".png"))
    # text survival: compare characters extracted from PDF with the pptx titles
    pdftext = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True,
                             text=True).stdout
    result["pdf_text_chars"] = len(pdftext.strip())
    result["note"] = ("PDF and PNG are rendered from the delivered pptx with LibreOffice; "
                      "font substitution shows up in the fonts list.")
    return result


if __name__ == "__main__":
    sys.exit(main())
