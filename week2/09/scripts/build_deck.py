#!/usr/bin/env python3
"""Deterministically map an evidence-backed deck plan onto real PPTX layouts."""
from __future__ import annotations

import argparse
import copy
import io
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unicodedata
import uuid
from typing import Any, Iterable

from PIL import Image, ImageFont, ImageOps
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Emu, Pt

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import (  # noqa: E402
    EMU_PER_INCH, EMU_PER_POINT, FontResolver, SkillError, aggregate_status, bounds_emu,
    contains_cjk, contrast_ratio, glyph_coverage, hex_rgb, inspect_pptx_font_embedding, json_sha256, load_json,
    relative_or_absolute, resolve_existing, safe_basename, theme_color, validate_plan,
    write_json, write_failure_result,
)
from scripts.inspect_template import inspect_template  # noqa: E402

TITLE_TYPES = {"TITLE", "CENTER_TITLE"}
SUBTITLE_TYPES = {"SUBTITLE"}
BODY_TYPES = {"BODY", "OBJECT", "TEXT"}
PICTURE_TYPES = {"PICTURE"}
TABLE_TYPES = {"TABLE"}
FOOTER_TYPES = {"FOOTER", "SLIDE_NUMBER", "DATE"}


def enum_name(value: Any) -> str:
    return str(getattr(value, "name", value) or "")


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(hex_rgb(value).lstrip("#"))


def all_layouts(prs: Any) -> list[Any]:
    return [layout for master in prs.slide_masters for layout in master.slide_layouts]


def remove_all_slides(prs: Any) -> None:
    """Remove template example slides while retaining masters, layouts, and theme parts."""
    slide_id_list = prs.slides._sldIdLst
    for slide_id in list(slide_id_list):
        relationship_id = slide_id.rId
        slide_id_list.remove(slide_id)
        prs.part.drop_rel(relationship_id)


def shape_has_type(shape: Any, names: set[str]) -> bool:
    return bool(shape.is_placeholder and enum_name(shape.placeholder_format.type).split(" ")[0] in names)


def placeholder_type(shape: Any) -> str:
    if not shape.is_placeholder:
        return ""
    return enum_name(shape.placeholder_format.type).split(" ")[0]


def layout_spec_index(spec: dict[str, Any], partname: str) -> int:
    for layout in spec.get("layouts", []):
        if layout.get("partname") == partname:
            return int(layout["index"])
    raise SkillError(f"Actual layout is absent from template_spec: {partname}")


def layout_by_spec(prs: Any, spec: dict[str, Any], index: int) -> Any:
    matches = [item for item in spec.get("layouts", []) if int(item["index"]) == int(index)]
    if len(matches) != 1:
        raise SkillError(f"Unknown or ambiguous layout index: {index}")
    partname = matches[0]["partname"]
    actual = [layout for layout in all_layouts(prs) if str(layout.part.partname) == partname]
    if len(actual) != 1:
        raise SkillError(f"Layout part is not present exactly once: {partname}")
    return actual[0]


def choose_layout(prs: Any, spec: dict[str, Any], slide_plan: dict[str, Any]) -> tuple[Any, str]:
    """Resolve an explicit layout or apply a fixed structural preference tuple."""
    requested = slide_plan.get("layout")
    if requested:
        matches = list(spec.get("layouts", []))
        if requested.get("index") is not None:
            matches = [item for item in matches if int(item["index"]) == int(requested["index"])]
        if requested.get("name") is not None:
            matches = [item for item in matches if item.get("name") == requested["name"]]
        if requested.get("master_index") is not None:
            matches = [item for item in matches if int(item.get("master_index", -1)) == int(requested["master_index"])]
        if len(matches) != 1:
            raise SkillError(f"Layout selection is missing or ambiguous at page {slide_plan['page_index']}: {requested}")
        return layout_by_spec(prs, spec, int(matches[0]["index"])), "explicit"

    kind = slide_plan.get("kind", "other")
    has_body = bool(slide_plan.get("body"))
    figure_count = len(slide_plan.get("figures", []))
    table_count = len(slide_plan.get("tables", []))
    has_subtitle = bool(slide_plan.get("subtitle"))
    scored = []
    for item in spec.get("layouts", []):
        types = {str(p.get("placeholder_type") or "").split(" ")[0] for p in item.get("placeholders", [])}
        name = item.get("name", "")
        folded = name.casefold()
        title_ok = bool(types & TITLE_TYPES)
        body_slots = len([p for p in item.get("placeholders", []) if str(p.get("placeholder_type") or "").split(" ")[0] in BODY_TYPES | PICTURE_TYPES | TABLE_TYPES])
        missing = 0 if title_ok or not slide_plan.get("title") else 1
        missing += 1 if has_subtitle and not types & SUBTITLE_TYPES | BODY_TYPES else 0
        missing += 1 if has_body and body_slots == 0 else 0
        missing += max(0, figure_count + table_count - body_slots) if (figure_count or table_count) else 0
        blank_penalty = 1 if not item.get("placeholders") or "blank" in folded or "空白" in folded else 0
        affinity = 4
        if kind == "cover":
            affinity = 0 if types & {"CENTER_TITLE"} or "title slide" in folded or "封面" in folded else 2
        elif kind == "section":
            affinity = 0 if "section" in folded or "节" in folded else 2
        elif figure_count + table_count >= 2:
            affinity = 0 if body_slots >= 2 or "two content" in folded or "comparison" in folded else 2
        elif has_body or figure_count or table_count:
            affinity = 0 if body_slots else 3
        else:
            affinity = 0 if title_ok and body_slots == 0 else 1
        scored.append((missing, blank_penalty, affinity, -body_slots, int(item.get("master_index", 0)), int(item["index"]), name, item))
    if not scored:
        raise SkillError("Template has no real slide layouts")
    best = min(scored, key=lambda value: value[:-1])
    return layout_by_spec(prs, spec, int(best[-1]["index"])), "deterministic_auto"


def find_placeholders(slide: Any, types: set[str], exclude: Iterable[int] = ()) -> list[Any]:
    excluded = set(exclude)
    result = [shape for shape in slide.placeholders if shape.shape_id not in excluded and placeholder_type(shape) in types]
    return sorted(result, key=lambda shape: (int(shape.placeholder_format.idx), shape.shape_id))


def remove_placeholder(shape: Any) -> None:
    element = shape._element
    element.getparent().remove(element)


def set_shape_name(shape: Any, name: str, alt_text: str | None = None) -> None:
    shape.name = name
    if alt_text:
        try:
            c_nv_pr = shape._element.xpath(".//p:cNvPr")[0]
            c_nv_pr.set("descr", alt_text)
        except (IndexError, AttributeError):
            pass


def set_run_style(run: Any, size_pt: float, latin_font: str, cjk_font: str, bold: bool = False, color: str | None = None, italic: bool = False) -> None:
    run.font.name = latin_font
    run.font.size = Pt(size_pt)
    run.font.bold = bool(bold)
    run.font.italic = bool(italic)
    if color:
        run.font.color.rgb = rgb(color)
    r_pr = run._r.get_or_add_rPr()
    r_pr.set("lang", "en-US")
    r_pr.set("altLang", "zh-CN")
    for tag, family in (("a:latin", latin_font), ("a:ea", cjk_font), ("a:cs", latin_font)):
        element = r_pr.find(tag, r_pr.nsmap)
        if element is None:
            element = OxmlElement(tag)
            r_pr.append(element)
        element.set("typeface", family)


def set_bullet(paragraph: Any, enabled: bool, level: int) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont", "a:buSzPct"):
        for element in list(p_pr.findall(tag, p_pr.nsmap)):
            p_pr.remove(element)
    if enabled:
        p_pr.set("marL", str(int((0.22 + 0.22 * level) * EMU_PER_INCH)))
        p_pr.set("indent", str(int(-0.16 * EMU_PER_INCH)))
        bullet = OxmlElement("a:buChar")
        bullet.set("char", "•" if level == 0 else "–")
        p_pr.append(bullet)
    else:
        p_pr.set("marL", "0")
        p_pr.set("indent", "0")
        p_pr.append(OxmlElement("a:buNone"))


def _tokens(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+(?:[._%±+\-/][A-Za-z0-9]+)*|\s+|.", text, flags=re.DOTALL)


class TextMeasurer:
    def __init__(self, face: dict[str, Any] | None) -> None:
        self.path = face.get("path") if face else None
        self.cache: dict[int, Any] = {}

    def font(self, size_pt: float) -> Any:
        key = max(4, int(round(size_pt * 4)))
        if key not in self.cache:
            if self.path:
                try:
                    self.cache[key] = ImageFont.truetype(self.path, key)
                except OSError:
                    self.cache[key] = ImageFont.load_default(size=key)
            else:
                self.cache[key] = ImageFont.load_default(size=key)
        return self.cache[key]

    def width(self, text: str, size_pt: float) -> float:
        return float(self.font(size_pt).getlength(text)) / 4.0

    def wrapped_lines(self, text: str, size_pt: float, width_pt: float) -> int:
        if width_pt <= 2:
            return 999
        total = 0
        for explicit in text.split("\n"):
            lines, current = 1, ""
            for token in _tokens(explicit):
                if token.isspace() and not current:
                    continue
                candidate = current + token
                if current and self.width(candidate, size_pt) > width_pt:
                    lines += 1
                    current = token.lstrip()
                else:
                    current = candidate
                # A single long token is wrapped deterministically by character.
                while self.width(current, size_pt) > width_pt and len(current) > 1:
                    cut = len(current) - 1
                    while cut > 1 and self.width(current[:cut], size_pt) > width_pt:
                        cut -= 1
                    lines += 1
                    current = current[cut:]
            total += lines
        return max(1, total)

    def required_height(self, items: list[dict[str, Any]], size_pt: float, width_pt: float, line_spacing: float, space_after: float) -> float:
        height = 0.0
        for item in items:
            level = int(item.get("level", 0))
            indent = (0.22 + 0.22 * level) * 72 if item.get("bullet", True) else 0
            lines = self.wrapped_lines(item["text"], size_pt, max(1.0, width_pt - indent))
            height += lines * size_pt * 1.20 * line_spacing + space_after
        return max(0.0, height - (space_after if items else 0.0))

    def fit(self, items: list[dict[str, Any]], width_emu: int, height_emu: int, start: float, minimum: float, margins_emu: dict[str, int]) -> dict[str, Any]:
        width_pt = max(1.0, (width_emu - margins_emu.get("left", 0) - margins_emu.get("right", 0)) / EMU_PER_POINT)
        height_pt = max(1.0, (height_emu - margins_emu.get("top", 0) - margins_emu.get("bottom", 0)) / EMU_PER_POINT)
        sizes = [float(start)]
        while sizes[-1] > float(minimum) + 1e-9:
            sizes.append(max(float(minimum), sizes[-1] - 1.0))
        for size in sizes:
            for line_spacing in (1.15, 1.10, 1.00):
                for space_after in (6.0, 4.0, 2.0, 0.0):
                    needed = self.required_height(items, size, width_pt, line_spacing, space_after)
                    if needed <= height_pt + 0.1:
                        return {"font_size_pt": size, "line_spacing": line_spacing, "space_after_pt": space_after, "overflow": False, "estimated_height_pt": round(needed, 3), "available_height_pt": round(height_pt, 3)}
        needed = self.required_height(items, float(minimum), width_pt, 1.0, 0.0)
        return {"font_size_pt": float(minimum), "line_spacing": 1.0, "space_after_pt": 0.0, "overflow": True, "estimated_height_pt": round(needed, 3), "available_height_pt": round(height_pt, 3)}


def write_text_frame(shape: Any, items: list[dict[str, Any]], fit: dict[str, Any], fonts: dict[str, str], default_color: str | None, accent_color: str, margins_inches: float = 0.06, vertical_anchor: Any = MSO_ANCHOR.TOP) -> None:
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = vertical_anchor
    frame.margin_left = frame.margin_right = Emu(int(margins_inches * EMU_PER_INCH))
    frame.margin_top = frame.margin_bottom = Emu(int(margins_inches * EMU_PER_INCH))
    for index, item in enumerate(items):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.level = int(item.get("level", 0))
        paragraph.line_spacing = float(fit["line_spacing"])
        paragraph.space_after = Pt(fit["space_after_pt"])
        paragraph.alignment = PP_ALIGN.LEFT
        set_bullet(paragraph, bool(item.get("bullet", False)), int(item.get("level", 0)))
        runs = item.get("runs") or [{"text": item["text"]}]
        for spec in runs:
            run = paragraph.add_run()
            run.text = spec.get("text", "")
            use_accent = bool(spec.get("accent", item.get("accent", False)))
            color = accent_color if use_accent else default_color
            set_run_style(
                run,
                float(spec.get("font_size_pt", fit["font_size_pt"])),
                spec.get("latin_font", fonts["latin_font"]),
                spec.get("cjk_font", fonts["cjk_font"]),
                bool(spec.get("bold", item.get("bold", False))),
                color,
                bool(spec.get("italic", False)),
            )


def text_item(text: str, bold: bool = False, bullet: bool = False) -> dict[str, Any]:
    return {"text": text, "level": 0, "bullet": bullet, "bold": bold, "accent": False}


def set_notes(slide: Any, notes: str | None) -> None:
    if notes is None:
        return
    try:
        slide.notes_slide.notes_text_frame.text = notes
    except (AttributeError, ValueError) as exc:
        raise SkillError(f"Unable to write editable notes: {exc}") from exc


def add_slide_number(slide: Any, number: int, box: dict[str, int], fonts: dict[str, str], color: str, size: float, name: str) -> Any:
    shape = slide.shapes.add_textbox(box["left"], box["top"], box["width"], box["height"])
    set_shape_name(shape, name)
    frame = shape.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.RIGHT
    field = OxmlElement("a:fld")
    field.set("id", "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, name + ":" + str(number))).upper() + "}")
    field.set("type", "slidenum")
    r_pr = OxmlElement("a:rPr")
    r_pr.set("lang", "en-US")
    r_pr.set("sz", str(int(round(size * 100))))
    latin = OxmlElement("a:latin")
    latin.set("typeface", fonts["latin_font"])
    r_pr.append(latin)
    solid = OxmlElement("a:solidFill")
    srgb = OxmlElement("a:srgbClr")
    srgb.set("val", hex_rgb(color).lstrip("#"))
    solid.append(srgb)
    r_pr.append(solid)
    field.append(r_pr)
    text = OxmlElement("a:t")
    text.text = str(number)
    field.append(text)
    paragraph._p.insert_element_before(field, "a:endParaRPr")
    return shape


def image_dimensions(path: Path) -> tuple[int, int]:
    if path.suffix.lower() == ".svg":
        import xml.etree.ElementTree as ET
        root = ET.parse(path).getroot()
        view_box = root.get("viewBox")
        if view_box:
            values = [float(value) for value in re.split(r"[ ,]+", view_box.strip())]
            return max(1, int(round(values[2] * 100))), max(1, int(round(values[3] * 100)))
        def units(value: str | None) -> float:
            match = re.match(r"([0-9.]+)", value or "")
            return float(match.group(1)) if match else 100.0
        return max(1, int(units(root.get("width")) * 100)), max(1, int(units(root.get("height")) * 100))
    with Image.open(path) as image:
        return image.size


def contain_box(source_size: tuple[int, int], container: dict[str, int]) -> dict[str, int]:
    iw, ih = source_size
    scale = min(container["width"] / iw, container["height"] / ih)
    width = max(1, int(round(iw * scale)))
    height = max(1, int(round(ih * scale)))
    return {"left": int(container["left"] + (container["width"] - width) // 2), "top": int(container["top"] + (container["height"] - height) // 2), "width": width, "height": height}


def crop_values(source_size: tuple[int, int], container: dict[str, int], initial: dict[str, Any]) -> dict[str, float]:
    iw, ih = source_size
    left, top = float(initial.get("left", 0)), float(initial.get("top", 0))
    right, bottom = float(initial.get("right", 0)), float(initial.get("bottom", 0))
    effective_ratio = (iw * (1 - left - right)) / (ih * (1 - top - bottom))
    target_ratio = container["width"] / container["height"]
    if effective_ratio > target_ratio:
        additional = (1 - left - right) * (1 - target_ratio / effective_ratio) / 2
        left += additional
        right += additional
    elif effective_ratio < target_ratio:
        additional = (1 - top - bottom) * (1 - effective_ratio / target_ratio) / 2
        top += additional
        bottom += additional
    return {"left": left, "top": top, "right": right, "bottom": bottom}


class DeckBuilder:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.case = load_json(args.case) if args.case else {}
        self.plan = load_json(args.plan)
        validate_plan(self.plan)
        if self.case.get("case_id") and self.plan.get("case_id") and str(self.case["case_id"]) != str(self.plan["case_id"]):
            raise SkillError(f"case_id mismatch: case={self.case['case_id']!r}, plan={self.plan['case_id']!r}")
        self.case_id = safe_basename(self.plan.get("case_id") or self.case.get("case_id"))
        self.work = Path(args.work).expanduser().resolve(strict=False)
        self.output = Path(args.output).expanduser().resolve(strict=False)
        self.work.mkdir(parents=True, exist_ok=True)
        self.output.mkdir(parents=True, exist_ok=True)
        self.bases = [Path(args.plan).expanduser().resolve().parent]
        if args.case:
            self.bases.append(Path(args.case).expanduser().resolve().parent)
        self.bases += [self.work, Path("/input")] if Path("/input").is_dir() else [self.work]
        self.template_path = resolve_existing(args.template or self.case.get("template"), self.bases)
        if args.template_spec:
            self.spec = load_json(args.template_spec)
        else:
            self.spec = inspect_template(self.template_path, self.work / "template_spec.json")
        self.target_template_spec: dict[str, Any] | None = None
        self.font_resolver = FontResolver()
        self.issues: list[dict[str, Any]] = []
        self.changes: list[dict[str, Any]] = list(self.plan.get("change_log", []))
        self.pages: list[dict[str, Any]] = []
        self.actual_sizes: dict[str, dict[int, float]] = {}
        self.font_substitutions: list[dict[str, Any]] = []
        self.prepared = self.work / "prepared_images"
        self.prepared.mkdir(parents=True, exist_ok=True)
        self.design = self.plan["design"]
        self.theme = self.spec.get("theme", [{}])[0] if isinstance(self.spec.get("theme"), list) else None
        self.background = theme_color(self.theme, "lt1", "#FFFFFF")
        self.text_color = theme_color(self.theme, "dk1", "#000000")
        latin_requested = self.design.get("latin_font") or (self.theme or {}).get("minor", {}).get("latin")
        cjk_requested = self.design.get("cjk_font") or (self.theme or {}).get("minor", {}).get("ea")
        all_text = self._all_plan_text()
        latin_text = "".join(char for char in all_text if not contains_cjk(char) and unicodedata.east_asian_width(char) not in {"W", "F"})
        cjk_text = "".join(char for char in all_text if contains_cjk(char) or unicodedata.east_asian_width(char) in {"W", "F"})
        latin, self.latin_face, latin_sub = self.font_resolver.choose(latin_requested, False, latin_text)
        cjk, self.cjk_face, cjk_sub = self.font_resolver.choose(cjk_requested, True, cjk_text)
        self.fonts = {"latin_font": latin, "cjk_font": cjk}
        self.font_substitutions = [item for item in (latin_sub, cjk_sub) if item]
        for font_name, face, subset, script in ((latin, self.latin_face, latin_text, "Latin"), (cjk, self.cjk_face, cjk_text, "CJK")):
            coverage = glyph_coverage(face.get("path") if face else None, subset)
            self.issue("font_glyph_coverage", f"{script} font {font_name}: {coverage} coverage for {len(set(subset))} unique applicable characters", "info" if coverage == "full" else "error" if coverage == "partial" else "warning")
        for substitution in self.font_substitutions:
            replacement = substitution.get("replacement_font")
            face = self.font_resolver.find(replacement)
            subset = cjk_text if substitution is cjk_sub else latin_text
            substitution["glyph_coverage"] = glyph_coverage(face.get("path") if face else None, subset or "")
            if substitution["glyph_coverage"] == "partial":
                substitution["check"] = "fail"
            self.record_change(0, "global", "font_substitution", f"{substitution['requested_font']} -> {substitution.get('replacement_font')}: {substitution['reason']}")
        self._resolve_run_fonts()
        self.measurer = TextMeasurer(self.cjk_face or self.latin_face)
        requested_accent = hex_rgb(self.design["accent_color"])
        self.accent = requested_accent
        if contrast_ratio(requested_accent, self.background) < 4.5:
            alternatives = [self.text_color, "#000000", "#FFFFFF"]
            self.accent = next((color for color in alternatives if contrast_ratio(color, self.background) >= 4.5), requested_accent)
            if self.accent != requested_accent:
                self.changes.append({"page_index": 0, "slide_id": "global", "action": "accent_text_color_fallback", "reason": f"{requested_accent} contrast against {self.background} was below 4.5; text emphasis uses {self.accent}; plan accent remains unchanged"})
        contract = self.case.get("output_contract", {}) if isinstance(self.case.get("output_contract"), dict) else {}
        contract_deck = next((contract.get(key) for key in ("presentation", "pptx", "deck", "editable_deck") if isinstance(contract.get(key), str) and contract.get(key).lower().endswith(".pptx")), None)
        if contract_deck:
            relative = Path(contract_deck)
            if relative.is_absolute() or ".." in relative.parts:
                raise SkillError(f"output_contract presentation must be a safe path relative to output: {contract_deck}")
            self.deck_path = (self.output / relative).resolve(strict=False)
            if self.output not in self.deck_path.parents:
                raise SkillError("output_contract presentation escapes the output directory")
        else:
            self.deck_path = self.output / f"{self.case_id}.pptx"

    def _all_plan_text(self) -> str:
        pieces = []
        for slide in self.plan["slides"]:
            pieces += [slide.get("title") or "", slide.get("subtitle") or "", slide.get("footer") or "", slide.get("notes") or ""]
            pieces += [item.get("text", "") for item in slide.get("body", [])]
            pieces += [figure.get("caption", "") for figure in slide.get("figures", [])]
            for table in slide.get("tables", []):
                pieces += table.get("headers", []) + [str(cell or "") for row in table.get("rows", []) for cell in row] + [table.get("caption", "")]
        return "\n".join(pieces)

    def issue(self, code: str, message: str, severity: str = "warning", page_index: int | None = None) -> None:
        item: dict[str, Any] = {"code": code, "message": message, "severity": severity}
        if page_index is not None:
            item["page_index"] = page_index
        self.issues.append(item)

    def record_change(self, page: int, slide_id: str, action: str, reason: str) -> None:
        item = {"page_index": page, "slide_id": slide_id, "action": action, "reason": reason}
        if item not in self.changes:
            self.changes.append(item)

    def _resolve_run_fonts(self) -> None:
        for slide in self.plan["slides"]:
            for item in slide.get("body", []):
                for run in item.get("runs", []):
                    text = run.get("text", "")
                    for key, is_cjk in (("latin_font", False), ("cjk_font", True)):
                        requested = run.get(key)
                        if not requested:
                            continue
                        chosen, face, substitution = self.font_resolver.choose(requested, is_cjk, text)
                        if chosen != requested:
                            run[key] = chosen
                            self.record_change(slide["page_index"], slide["slide_id"], "run_font_substitution", f"{requested} -> {chosen}")
                        if substitution:
                            substitution = copy.deepcopy(substitution)
                            substitution["page_indexes"] = [slide["page_index"]]
                            self.font_substitutions.append(substitution)
                        self.issue("run_font_mapping", f"Page {slide['page_index']} run uses {key}={chosen}; coverage={glyph_coverage(face.get('path') if face else None, text)}", "info" if face else "error", slide["page_index"])

    def record_size(self, role: str, page: int, size: float) -> None:
        self.actual_sizes.setdefault(role, {})[page] = size
        expected = {"title": float(self.design["title_font_pt"]), "subtitle": max(float(self.design["body_font_pt"]), float(self.design["title_font_pt"]) - 4), "body": float(self.design["body_font_pt"]), "caption": max(float(self.design["min_caption_font_pt"]), float(self.design["body_font_pt"]) - 2), "table": max(float(self.design["min_caption_font_pt"]), min(16.0, float(self.design["body_font_pt"]) - 2))}.get(role)
        if expected is not None and size < expected - 0.01:
            self.record_change(page, self.plan["slides"][page - 1]["slide_id"], "font_size_step", f"{role}: {expected:g} pt -> {size:g} pt within the permitted minimum")

    def new_page(self, slide_plan: dict[str, Any], layout: Any, reason: str) -> dict[str, Any]:
        index = layout_spec_index(self.spec, str(layout.part.partname))
        master_index = next(int(item.get("master_index", 0)) for item in self.spec["layouts"] if int(item["index"]) == index)
        source_page_index = slide_plan.get("source_page_index", slide_plan["page_index"]) if self.plan.get("mode") in {"migration", "repair"} and slide_plan.get("action") != "create" else None
        return {"page_index": slide_plan["page_index"], "slide_id": slide_plan["slide_id"], "source_page_index": source_page_index, "layout_used": {"name": layout.name, "index": index, "master_index": master_index}, "placeholder_inherited": False, "placements": [], "fallbacks": [], "check": "pass", "_selection_reason": reason, "_overflow": False, "_image_missing": False}

    def placement(self, page: dict[str, Any], field: str, path: str, target: str, shape: Any | None, style: str, placeholder_index: int | None = None) -> None:
        page["placements"].append({"field": field, "content_path": path, "target_type": target, "placeholder_index": placeholder_index if target == "placeholder" else None, "bounds": bounds_emu(shape) if shape is not None else None, "style_source": style})

    def fallback(self, page: dict[str, Any], field: str, path: str, reason: str, strategy: str) -> None:
        page["fallbacks"].append({"field": field, "content_path": path, "reason": reason, "strategy": strategy, "theme_style_preserved": True})
        self.record_change(page["page_index"], page["slide_id"], "layout_fallback", f"{field}: {reason}; {strategy}")

    def content_regions(self, slide: Any, title: Any | None, subtitle: Any | None) -> list[Any]:
        excluded = [shape.shape_id for shape in (title, subtitle) if shape is not None]
        return find_placeholders(slide, BODY_TYPES | PICTURE_TYPES | TABLE_TYPES, excluded)

    def safe_region(self, slide: Any, title: Any | None, regions: list[Any]) -> dict[str, int]:
        if regions:
            left = min(int(shape.left) for shape in regions)
            top = min(int(shape.top) for shape in regions)
            right = max(int(shape.left + shape.width) for shape in regions)
            bottom = max(int(shape.top + shape.height) for shape in regions)
            return {"left": left, "top": top, "width": right - left, "height": bottom - top}
        width, height = int(self.spec["slide_width_emu"]), int(self.spec["slide_height_emu"])
        left = int(width * 0.05)
        top = int(title.top + title.height + height * 0.03) if title is not None else int(height * 0.20)
        bottom = int(height * 0.90)
        return {"left": left, "top": top, "width": width - 2 * left, "height": max(1, bottom - top)}

    def add_title_and_subtitle(self, slide: Any, slide_plan: dict[str, Any], page: dict[str, Any]) -> tuple[Any | None, Any | None]:
        title_shape = slide.shapes.title
        if title_shape is None:
            candidates = find_placeholders(slide, TITLE_TYPES)
            title_shape = candidates[0] if candidates else None
        title_text = slide_plan.get("title")
        used_key_placeholder = False
        if title_text:
            if title_shape is None:
                layout_shapes = [shape for shape in slide.slide_layout.shapes if shape_has_type(shape, TITLE_TYPES)]
                if layout_shapes:
                    box = bounds_emu(layout_shapes[0])
                else:
                    box = {"left": int(self.spec["slide_width_emu"] * 0.05), "top": int(self.spec["slide_height_emu"] * 0.05), "width": int(self.spec["slide_width_emu"] * 0.90), "height": int(self.spec["slide_height_emu"] * 0.14)}
                title_shape = slide.shapes.add_textbox(**box)
                set_shape_name(title_shape, f"GEN_TITLE_{slide_plan['page_index']:03d}")
                self.fallback(page, "title", f"/slides/{page['page_index']-1}/title", "selected real layout has no title placeholder", "added a theme-styled text box without altering the master")
                target, style, idx = "text_box", "explicit_fallback", None
            else:
                target, style, idx = "placeholder", "inherited_placeholder", int(title_shape.placeholder_format.idx)
                used_key_placeholder = True
            set_shape_name(title_shape, f"GEN_TITLE_{slide_plan['page_index']:03d}")
            size = float(self.design["title_font_pt"] if slide_plan.get("kind") != "cover" else max(float(self.design["title_font_pt"]), 32.0))
            minimum = max(float(self.design["min_body_font_pt"]), size - 6)
            margins = {"left": 0, "right": 0, "top": 0, "bottom": 0}
            fit = self.measurer.fit([text_item(title_text, True)], int(title_shape.width), int(title_shape.height), size, minimum, margins)
            write_text_frame(title_shape, [text_item(title_text, True)], fit, self.fonts, None, self.accent, 0.0, MSO_ANCHOR.MIDDLE)
            self.record_size("title", page["page_index"], fit["font_size_pt"])
            page["_overflow"] |= fit["overflow"]
            self.placement(page, "title", f"/slides/{page['page_index']-1}/title", target, title_shape, style, idx)
        elif title_shape is not None:
            remove_placeholder(title_shape)
            title_shape = None

        subtitle_shape = None
        subtitle_text = slide_plan.get("subtitle")
        subtitle_candidates = find_placeholders(slide, SUBTITLE_TYPES)
        if subtitle_candidates:
            subtitle_shape = subtitle_candidates[0]
        if subtitle_text:
            if subtitle_shape is None and title_shape is not None and slide_plan.get("kind") == "cover":
                body = self.content_regions(slide, title_shape, None)
                if body:
                    subtitle_shape = body[0]
            if subtitle_shape is None:
                top = int(title_shape.top + title_shape.height) if title_shape is not None else int(self.spec["slide_height_emu"] * 0.25)
                box = {"left": int(self.spec["slide_width_emu"] * 0.10), "top": top, "width": int(self.spec["slide_width_emu"] * 0.80), "height": int(self.spec["slide_height_emu"] * 0.16)}
                subtitle_shape = slide.shapes.add_textbox(**box)
                self.fallback(page, "subtitle", f"/slides/{page['page_index']-1}/subtitle", "no subtitle placeholder", "added a theme-styled subtitle text box")
                target, style, idx = "text_box", "explicit_fallback", None
            else:
                target, style, idx = "placeholder", "inherited_placeholder", int(subtitle_shape.placeholder_format.idx)
                used_key_placeholder = True
            set_shape_name(subtitle_shape, f"GEN_SUBTITLE_{page['page_index']:03d}")
            size = max(float(self.design["body_font_pt"]), float(self.design["title_font_pt"]) - 4)
            fit = self.measurer.fit([text_item(subtitle_text)], int(subtitle_shape.width), int(subtitle_shape.height), size, float(self.design["min_body_font_pt"]), {"left": 0, "right": 0, "top": 0, "bottom": 0})
            write_text_frame(subtitle_shape, [text_item(subtitle_text)], fit, self.fonts, None, self.accent, 0.0, MSO_ANCHOR.TOP)
            self.record_size("subtitle", page["page_index"], fit["font_size_pt"])
            page["_overflow"] |= fit["overflow"]
            self.placement(page, "subtitle", f"/slides/{page['page_index']-1}/subtitle", target, subtitle_shape, style, idx)
        elif subtitle_shape is not None:
            remove_placeholder(subtitle_shape)
        page["placeholder_inherited"] = used_key_placeholder
        return title_shape, subtitle_shape

    def add_body(self, slide: Any, slide_plan: dict[str, Any], page: dict[str, Any], region: dict[str, int], placeholder: Any | None = None) -> Any:
        items = slide_plan.get("body", [])
        if not items:
            return None
        shape = placeholder
        if shape is None:
            shape = slide.shapes.add_textbox(**region)
            self.fallback(page, "body", f"/slides/{page['page_index']-1}/body", "no compatible body placeholder or shared visual region", "added an editable text box using theme fonts and fixed bounds")
            target, style, idx = "text_box", "explicit_fallback", None
        else:
            target, style, idx = "placeholder", "inherited_placeholder", int(shape.placeholder_format.idx)
            page["placeholder_inherited"] = True
        set_shape_name(shape, f"GEN_BODY_{page['page_index']:03d}")
        start = float(self.design["body_font_pt"])
        minimum = float(self.design["min_body_font_pt"])
        margins = {"left": int(0.06 * EMU_PER_INCH), "right": int(0.06 * EMU_PER_INCH), "top": int(0.06 * EMU_PER_INCH), "bottom": int(0.06 * EMU_PER_INCH)}
        fit = self.measurer.fit(items, int(shape.width), int(shape.height), start, minimum, margins)
        write_text_frame(shape, items, fit, self.fonts, None if target == "placeholder" else self.text_color, self.accent)
        self.record_size("body", page["page_index"], fit["font_size_pt"])
        page["_overflow"] |= fit["overflow"]
        self.placement(page, "body", f"/slides/{page['page_index']-1}/body", target, shape, style, idx)
        return shape

    def prepare_image(self, raw_source: str, figure_index: int, page_index: int) -> tuple[Path, dict[str, Any]]:
        source_text = raw_source
        page_number = 1
        match = re.match(r"^(.*)#page=(\d+)$", raw_source)
        if match:
            source_text, page_number = match.group(1), int(match.group(2))
        path = resolve_existing(source_text, self.bases)
        metadata: dict[str, Any] = {"original_source": str(path), "conversion": None, "page_number": page_number}
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            import fitz
            document = fitz.open(path)
            try:
                if page_number < 1 or page_number > document.page_count:
                    raise SkillError(f"PDF page is out of range: {raw_source}")
                pix = document.load_page(page_number - 1).get_pixmap(matrix=fitz.Matrix(192 / 72, 192 / 72), alpha=False)
                destination = self.prepared / f"page_{page_index:03d}_figure_{figure_index:02d}_p{page_number:03d}.png"
                pix.save(destination)
                metadata["conversion"] = "PDF page rasterized at 192 DPI; no scientific elements redrawn"
                path = destination
            finally:
                document.close()
        elif suffix == ".svg":
            destination = self.prepared / f"page_{page_index:03d}_figure_{figure_index:02d}_svg192.png"
            try:
                import cairosvg  # type: ignore[import-not-found]
                cairosvg.svg2png(url=str(path), write_to=str(destination), dpi=192)
                metadata["conversion"] = "SVG rasterized by CairoSVG at 192 DPI because python-pptx cannot embed SVG; no scientific elements redrawn"
                path = destination
            except ImportError:
                converter = shutil.which("rsvg-convert")
                inkscape = shutil.which("inkscape")
                if converter:
                    subprocess.run([converter, "--dpi-x", "192", "--dpi-y", "192", "--output", str(destination), str(path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    metadata["conversion"] = "SVG rasterized by rsvg-convert at 192 DPI; no scientific elements redrawn"
                    path = destination
                elif inkscape:
                    subprocess.run([inkscape, str(path), "--export-type=png", "--export-dpi=192", f"--export-filename={destination}"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    metadata["conversion"] = "SVG rasterized by Inkscape at 192 DPI; no scientific elements redrawn"
                    path = destination
                else:
                    raise SkillError("SVG source requires CairoSVG, rsvg-convert, or Inkscape; no converter is available and no substitute figure was fabricated")
        elif suffix in {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp"}:
            with Image.open(path) as image:
                orientation = image.getexif().get(274, 1)
                if orientation != 1 or image.mode not in {"RGB", "RGBA"}:
                    normalized = ImageOps.exif_transpose(image)
                    destination = self.prepared / f"page_{page_index:03d}_figure_{figure_index:02d}_normalized.png"
                    normalized.save(destination)
                    metadata["conversion"] = f"EXIF orientation/mode normalized from orientation={orientation}, mode={image.mode}"
                    path = destination
        return path, metadata

    def add_figure(self, slide: Any, figure: dict[str, Any], figure_index: int, page: dict[str, Any], region: dict[str, int], picture_placeholder: Any | None = None) -> None:
        page_index = page["page_index"]
        path_pointer = f"/slides/{page_index-1}/figures/{figure_index}"
        caption = figure.get("caption", "")
        caption_height = int(min(region["height"] * 0.22, 0.52 * EMU_PER_INCH)) if caption else 0
        image_region = dict(region)
        image_region["height"] = max(1, region["height"] - caption_height)
        try:
            source, metadata = self.prepare_image(figure["source"], figure_index, page_index)
            size = image_dimensions(source)
            fit_mode = figure.get("fit", "contain")
            crop = {key: 0.0 for key in ("left", "top", "right", "bottom")}
            if fit_mode == "crop":
                crop = {side: float(figure.get("crop", {}).get(side, 0)) for side in ("left", "top", "right", "bottom")}
                cropped_size = (max(1.0, size[0] * (1 - crop["left"] - crop["right"])), max(1.0, size[1] * (1 - crop["top"] - crop["bottom"])))
                # Apply only the explicitly planned source crop, then contain the
                # effective region. Never add an automatic cover crop that could
                # remove axes, legends, or data points.
                box = contain_box(cropped_size, image_region)
                if any(crop.values()):
                    self.record_change(page_index, page["slide_id"], "explicit_source_crop", f"figure {figure_index}: {crop}; no additional automatic crop")
            else:
                box = contain_box(size, image_region)
            if picture_placeholder is not None and placeholder_type(picture_placeholder) == "PICTURE":
                picture = picture_placeholder.insert_picture(str(source))
                picture.left, picture.top, picture.width, picture.height = box["left"], box["top"], box["width"], box["height"]
            else:
                picture = slide.shapes.add_picture(str(source), **box)
            for side, value in crop.items():
                setattr(picture, "crop_" + side, float(value))
            set_shape_name(picture, f"GEN_FIGURE_{page_index:03d}_{figure_index:02d}", figure.get("source_ref", ""))
            effective_width = size[0] * (1 - crop["left"] - crop["right"])
            effective_height = size[1] * (1 - crop["top"] - crop["bottom"])
            ppi = min(effective_width / (picture.width / EMU_PER_INCH), effective_height / (picture.height / EMU_PER_INCH))
            if ppi < 150:
                self.issue("low_effective_ppi", f"Figure {figure_index} has effective PPI {ppi:.1f}", "warning", page_index)
            if metadata.get("conversion"):
                self.changes.append({"page_index": page_index, "slide_id": page["slide_id"], "action": "image_normalized", "reason": metadata["conversion"]})
            self.placement(page, "figures", path_pointer, "picture", picture, "inherited_placeholder_geometry" if picture_placeholder is not None else "explicit_fallback")
        except Exception as exc:
            page["_image_missing"] = True
            self.issue("image_missing", f"{figure.get('source_ref')}: {exc}", "error", page_index)
            placeholder = slide.shapes.add_textbox(**image_region)
            set_shape_name(placeholder, f"GEN_MISSING_FIGURE_{page_index:03d}_{figure_index:02d}")
            fit = {"font_size_pt": float(self.design["min_body_font_pt"]), "line_spacing": 1.0, "space_after_pt": 0.0}
            write_text_frame(placeholder, [text_item(f"[图像缺失：{figure.get('source_ref', figure['source'])}]")], fit, self.fonts, self.text_color, self.accent, 0.08, MSO_ANCHOR.MIDDLE)
            self.fallback(page, "figures", path_pointer, str(exc), "explicit missing-source marker; no data or image fabricated")
        if caption:
            caption_box = {"left": region["left"], "top": region["top"] + region["height"] - caption_height, "width": region["width"], "height": caption_height}
            caption_shape = slide.shapes.add_textbox(**caption_box)
            set_shape_name(caption_shape, f"GEN_CAPTION_{page_index:03d}_{figure_index:02d}")
            size = max(float(self.design["min_caption_font_pt"]), float(self.design["body_font_pt"]) - 2)
            fit = self.measurer.fit([text_item(caption)], caption_shape.width, caption_shape.height, size, float(self.design["min_caption_font_pt"]), {"left": 0, "right": 0, "top": 0, "bottom": 0})
            write_text_frame(caption_shape, [text_item(caption)], fit, self.fonts, self.text_color, self.accent, 0.0, MSO_ANCHOR.TOP)
            page["_overflow"] |= fit["overflow"]
            self.record_size("caption", page_index, fit["font_size_pt"])
            self.placement(page, "figures", path_pointer + "/caption", "text_box", caption_shape, "theme")

    def add_table(self, slide: Any, table_plan: dict[str, Any], table_index: int, page: dict[str, Any], region: dict[str, int]) -> None:
        page_index = page["page_index"]
        caption = table_plan.get("caption", "")
        caption_height = int(0.35 * EMU_PER_INCH) if caption else 0
        table_region = dict(region)
        table_region["height"] = max(1, region["height"] - caption_height)
        rows = 1 + len(table_plan.get("rows", []))
        columns = len(table_plan.get("headers", []))
        shape = slide.shapes.add_table(rows, columns, **table_region)
        set_shape_name(shape, f"GEN_TABLE_{page_index:03d}_{table_index:02d}")
        table = shape.table
        size = max(float(self.design["min_caption_font_pt"]), min(16.0, float(self.design["body_font_pt"]) - 2))
        minimum = float(self.design["min_caption_font_pt"])
        estimated = rows * (size * 1.35 + 6)
        while size > minimum and estimated > table_region["height"] / EMU_PER_POINT:
            size -= 1
            estimated = rows * (size * 1.35 + 6)
        if estimated > table_region["height"] / EMU_PER_POINT + 0.1:
            page["_overflow"] = True
        for row_index in range(rows):
            values = table_plan["headers"] if row_index == 0 else table_plan["rows"][row_index - 1]
            for column_index, value in enumerate(values):
                cell = table.cell(row_index, column_index)
                cell.margin_left = cell.margin_right = Emu(int(0.04 * EMU_PER_INCH))
                cell.margin_top = cell.margin_bottom = Emu(int(0.025 * EMU_PER_INCH))
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(self.accent if row_index == 0 else self.background)
                item = text_item("" if value is None else str(value), bold=row_index == 0)
                foreground = "#FFFFFF" if row_index == 0 and contrast_ratio("#FFFFFF", self.accent) >= contrast_ratio("#000000", self.accent) else "#000000" if row_index == 0 else self.text_color
                fit = {"font_size_pt": size, "line_spacing": 1.0, "space_after_pt": 0.0}
                write_text_frame(cell, item and [item], fit, self.fonts, foreground, self.accent, 0.0, MSO_ANCHOR.MIDDLE)
        self.record_size("table", page_index, size)
        self.placement(page, "tables", f"/slides/{page_index-1}/tables/{table_index}", "table", shape, "theme")
        if caption:
            caption_shape = slide.shapes.add_textbox(region["left"], region["top"] + region["height"] - caption_height, region["width"], caption_height)
            set_shape_name(caption_shape, f"GEN_TABLE_CAPTION_{page_index:03d}_{table_index:02d}")
            fit = {"font_size_pt": max(minimum, float(self.design["body_font_pt"]) - 2), "line_spacing": 1.0, "space_after_pt": 0.0}
            write_text_frame(caption_shape, [text_item(caption)], fit, self.fonts, self.text_color, self.accent, 0.0)
            self.placement(page, "tables", f"/slides/{page_index-1}/tables/{table_index}/caption", "text_box", caption_shape, "theme")

    def add_footer_and_number(self, slide: Any, slide_plan: dict[str, Any], page: dict[str, Any]) -> None:
        page_index = page["page_index"]
        width, height = int(self.spec["slide_width_emu"]), int(self.spec["slide_height_emu"])
        size = max(float(self.design["min_caption_font_pt"]), float(self.design["body_font_pt"]) - 4)
        if slide_plan.get("footer") is not None:
            existing = find_placeholders(slide, {"FOOTER"})
            shape = existing[0] if existing else slide.shapes.add_textbox(int(width * 0.05), int(height * 0.935), int(width * 0.72), int(height * 0.04))
            set_shape_name(shape, f"GEN_FOOTER_{page_index:03d}")
            fit = {"font_size_pt": size, "line_spacing": 1.0, "space_after_pt": 0.0}
            write_text_frame(shape, [text_item(slide_plan["footer"])], fit, self.fonts, self.text_color, self.accent, 0.0, MSO_ANCHOR.MIDDLE)
            self.placement(page, "footer", f"/slides/{page_index-1}/footer", "placeholder" if existing else "footer", shape, "inherited_placeholder" if existing else "theme", int(shape.placeholder_format.idx) if existing else None)
        number = slide_plan.get("page_number")
        if number is not None:
            existing = find_placeholders(slide, {"SLIDE_NUMBER"})
            if existing:
                shape = existing[0]
                shape.text_frame.text = str(number)
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        set_run_style(run, size, self.fonts["latin_font"], self.fonts["cjk_font"], color=self.text_color)
                set_shape_name(shape, f"GEN_PAGE_NUMBER_{page_index:03d}")
                self.placement(page, "page_number", f"/slides/{page_index-1}/page_number", "placeholder", shape, "inherited_placeholder", int(shape.placeholder_format.idx))
            else:
                shape = add_slide_number(slide, int(number), {"left": int(width * 0.86), "top": int(height * 0.925), "width": int(width * 0.09), "height": int(height * 0.05)}, self.fonts, self.text_color, size, f"GEN_PAGE_NUMBER_{page_index:03d}")
                self.placement(page, "page_number", f"/slides/{page_index-1}/page_number", "page_number", shape, "theme")

    def build_created_slide(self, prs: Any, slide_plan: dict[str, Any]) -> None:
        layout, reason = choose_layout(prs, self.spec, slide_plan)
        slide = prs.slides.add_slide(layout)
        slide._element.cSld.set("name", slide_plan["slide_id"])
        page = self.new_page(slide_plan, layout, reason)
        title, subtitle = self.add_title_and_subtitle(slide, slide_plan, page)
        regions = self.content_regions(slide, title, subtitle)
        region = self.safe_region(slide, title, regions)
        body = slide_plan.get("body", [])
        figures = slide_plan.get("figures", [])
        tables = slide_plan.get("tables", [])
        body_region = dict(region)
        visual_region = dict(region)
        body_placeholder = regions[0] if regions and body else None
        if body and (figures or tables):
            if len(regions) >= 2:
                body_placeholder = regions[0]
                body_region = bounds_emu(regions[0])
                visual_region = bounds_emu(regions[1])
                visual_placeholder = regions[1]
            else:
                body_placeholder = None
                body_region["width"] = int(region["width"] * 0.40)
                visual_region["left"] = body_region["left"] + body_region["width"] + int(region["width"] * 0.03)
                visual_region["width"] = region["left"] + region["width"] - visual_region["left"]
                visual_placeholder = None
        else:
            visual_placeholder = regions[0] if regions else None
            if body_placeholder is not None:
                body_region = bounds_emu(body_placeholder)
        if body:
            self.add_body(slide, slide_plan, page, body_region, body_placeholder if not (figures or tables) or len(regions) >= 2 else None)
        visual_count = len(figures) + len(tables)
        if visual_count and not regions:
            if figures:
                self.fallback(page, "figures", f"/slides/{page['page_index']-1}/figures/0", "no compatible figure/content placeholder exists", "used synthesized safe-region geometry with contain fitting")
            if tables:
                self.fallback(page, "tables", f"/slides/{page['page_index']-1}/tables/0", "no compatible table/content placeholder exists", "used synthesized safe-region geometry for a native editable table")
        if visual_count:
            columns = 1 if visual_count == 1 else 2
            rows = int(math.ceil(visual_count / columns))
            gap = int(self.spec["slide_width_emu"] * 0.018)
            cell_width = int((visual_region["width"] - gap * (columns - 1)) / columns)
            cell_height = int((visual_region["height"] - gap * (rows - 1)) / rows)
            visual_index = 0
            for figure_index, figure in enumerate(figures):
                row, column = divmod(visual_index, columns)
                cell = {"left": visual_region["left"] + column * (cell_width + gap), "top": visual_region["top"] + row * (cell_height + gap), "width": cell_width, "height": cell_height}
                placeholder = visual_placeholder if visual_count == 1 else None
                self.add_figure(slide, figure, figure_index, page, cell, placeholder)
                visual_index += 1
            for table_index, table in enumerate(tables):
                row, column = divmod(visual_index, columns)
                cell = {"left": visual_region["left"] + column * (cell_width + gap), "top": visual_region["top"] + row * (cell_height + gap), "width": cell_width, "height": cell_height}
                self.add_table(slide, table, table_index, page, cell)
                visual_index += 1
        # Remove only unused slide-level empty placeholders after visual insertion;
        # layout and master definitions are never altered.
        used_ids = {shape.shape_id for shape in slide.shapes if shape.name.startswith("GEN_")}
        for placeholder_shape in list(self.content_regions(slide, title, subtitle)):
            has_text = placeholder_shape.has_text_frame and bool(placeholder_shape.text_frame.text)
            if placeholder_shape.shape_id not in used_ids and not has_text:
                remove_placeholder(placeholder_shape)
        set_notes(slide, slide_plan.get("notes"))
        self.placement(page, "notes", f"/slides/{page['page_index']-1}/notes", "notes", None, "theme")
        self.add_footer_and_number(slide, slide_plan, page)
        if page["_overflow"]:
            self.issue("text_overflow", "Text remains above its deterministic container estimate at the minimum permitted size", "error", page["page_index"])
        if not page["placeholder_inherited"]:
            self.issue("placeholder_fallback", "No populated key placeholder was available; actual layout inheritance is retained but content uses explicit fallback objects", "warning", page["page_index"])
        if page["fallbacks"]:
            self.issue("layout_fallback", f"{len(page['fallbacks'])} non-benign layout fallback(s) require review", "warning", page["page_index"])
        page["check"] = "fail" if page["_overflow"] or page["_image_missing"] else "warn" if page["fallbacks"] or not page["placeholder_inherited"] else "pass"
        page.pop("_overflow"), page.pop("_image_missing"), page.pop("_selection_reason")
        self.pages.append(page)

    def repair_slide(self, prs: Any, slide_plan: dict[str, Any]) -> None:
        slide = prs.slides[slide_plan["page_index"] - 1]
        layout = slide.slide_layout
        page = self.new_page(slide_plan, layout, "existing_slide_layout")
        title = slide.shapes.title
        populated_key = [shape for shape in slide.placeholders if placeholder_type(shape) in TITLE_TYPES | SUBTITLE_TYPES | BODY_TYPES and shape.has_text_frame and shape.text_frame.text.strip()]
        page["placeholder_inherited"] = bool(populated_key)
        existing_pictures = [shape for shape in slide.shapes if shape._element.tag.endswith("}pic")]
        if slide_plan["action"] == "keep":
            for index, figure in enumerate(slide_plan.get("figures", [])):
                if index < len(existing_pictures):
                    self.placement(page, "figures", f"/slides/{page['page_index']-1}/figures/{index}", "picture", existing_pictures[index], "layout")
        if slide_plan["action"] == "repair":
            for shape in slide.shapes:
                if not shape.has_text_frame:
                    continue
                role = "title" if title is not None and shape.shape_id == title.shape_id else "footer" if placeholder_type(shape) in FOOTER_TYPES else "body"
                start = float(self.design["title_font_pt"] if role == "title" else self.design["body_font_pt"] if role == "body" else max(self.design["min_caption_font_pt"], float(self.design["body_font_pt"]) - 4))
                minimum = float(self.design["min_body_font_pt"] if role in {"title", "body"} else self.design["min_caption_font_pt"])
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        current = run.font.size.pt if run.font.size is not None else start
                        if current < minimum or role == "title":
                            set_run_style(run, max(minimum, min(start, current)), self.fonts["latin_font"], self.fonts["cjk_font"], bool(run.font.bold), None, bool(run.font.italic))
                shape.text_frame.word_wrap = True
                sizes = [run.font.size.pt for paragraph in shape.text_frame.paragraphs for run in paragraph.runs if run.font.size is not None]
                if sizes and max(sizes) - min(sizes) < 0.01:
                    self.record_size(role, page["page_index"], sizes[0])
                if role == "body" and sizes:
                    items = [{"text": paragraph.text, "level": paragraph.level, "bullet": True, "bold": False, "accent": False} for paragraph in shape.text_frame.paragraphs if paragraph.text]
                    if items:
                        fit = self.measurer.fit(items, shape.width, shape.height, max(sizes), minimum, {"left": int(shape.text_frame.margin_left), "right": int(shape.text_frame.margin_right), "top": int(shape.text_frame.margin_top), "bottom": int(shape.text_frame.margin_bottom)})
                        page["_overflow"] |= fit["overflow"]
            if title is not None and slide_plan.get("title") is not None:
                items = [text_item(slide_plan["title"], True)]
                fit = self.measurer.fit(items, title.width, title.height, float(self.design["title_font_pt"]), max(float(self.design["min_body_font_pt"]), float(self.design["title_font_pt"]) - 6), {"left": 0, "right": 0, "top": 0, "bottom": 0})
                write_text_frame(title, items, fit, self.fonts, None, self.accent, 0.0, MSO_ANCHOR.MIDDLE)
                self.record_size("title", page["page_index"], fit["font_size_pt"])
                page["_overflow"] |= fit["overflow"]
            for index, figure in enumerate(slide_plan.get("figures", [])):
                old_picture = existing_pictures[index] if index < len(existing_pictures) else None
                region = bounds_emu(old_picture) if old_picture is not None else self.safe_region(slide, title, self.content_regions(slide, title, None))
                if old_picture is None:
                    self.fallback(page, "figures", f"/slides/{page['page_index']-1}/figures/{index}", "target source picture is absent", "used synthesized safe-region geometry for the planned actual figure")
                self.add_figure(slide, figure, index, page, region)
                if old_picture is not None and not page["_image_missing"]:
                    old_picture._element.getparent().remove(old_picture._element)
                    for shape in list(slide.shapes):
                        if shape.has_text_frame and figure.get("caption") and shape.text_frame.text == figure["caption"] and not shape.name.startswith(f"GEN_CAPTION_{page['page_index']:03d}_{index:02d}"):
                            shape._element.getparent().remove(shape._element)
                    self.record_change(page["page_index"], page["slide_id"], "picture_replacement", f"Replaced source picture index {index} without retaining a duplicate")
            set_notes(slide, slide_plan.get("notes"))
            self.record_change(page["page_index"], page["slide_id"], "targeted_format_repair", "Only requested slide objects were adjusted; non-target slides were not edited by the builder")
        self.placement(page, "notes", f"/slides/{page['page_index']-1}/notes", "notes", None, "inherited_placeholder")
        page["check"] = "fail" if page["_overflow"] or page["_image_missing"] else "warn" if page["fallbacks"] or not page["placeholder_inherited"] else "pass"
        page.pop("_overflow"), page.pop("_image_missing"), page.pop("_selection_reason")
        self.pages.append(page)

    def font_map(self) -> dict[str, Any]:
        design = self.design
        defaults = {
            "title": (float(design["title_font_pt"]), max(float(design["min_body_font_pt"]), float(design["title_font_pt"]) - 6), True, self.text_color),
            "subtitle": (max(float(design["body_font_pt"]), float(design["title_font_pt"]) - 4), float(design["min_body_font_pt"]), False, self.text_color),
            "body": (float(design["body_font_pt"]), float(design["min_body_font_pt"]), False, self.text_color),
            "caption": (max(float(design["min_caption_font_pt"]), float(design["body_font_pt"]) - 2), float(design["min_caption_font_pt"]), False, self.text_color),
            "table": (max(float(design["min_caption_font_pt"]), min(16.0, float(design["body_font_pt"]) - 2)), float(design["min_caption_font_pt"]), False, self.text_color),
            "figure_label": (max(float(design["min_caption_font_pt"]), float(design["body_font_pt"]) - 2), float(design["min_caption_font_pt"]), False, self.text_color),
            "footer": (max(float(design["min_caption_font_pt"]), float(design["body_font_pt"]) - 4), float(design["min_caption_font_pt"]), False, self.text_color),
            "page_number": (max(float(design["min_caption_font_pt"]), float(design["body_font_pt"]) - 4), float(design["min_caption_font_pt"]), False, self.text_color),
            "notes": (float(design["body_font_pt"]), float(design["min_body_font_pt"]), False, self.text_color),
        }
        roles = []
        for role, (size, minimum, bold, color) in defaults.items():
            roles.append({"role": role, "page_indexes": [], "latin_font": self.fonts["latin_font"], "cjk_font": self.fonts["cjk_font"], "font_size_pt": size, "min_font_size_pt": minimum, "bold": bold, "color": color})
            for page, actual in sorted(self.actual_sizes.get(role, {}).items()):
                if abs(actual - size) > 0.01:
                    roles.append({"role": role, "page_indexes": [page], "latin_font": self.fonts["latin_font"], "cjk_font": self.fonts["cjk_font"], "font_size_pt": actual, "min_font_size_pt": minimum, "bold": bold, "color": color})
        contrasts = []
        for role in ("title", "body", "caption", "accent"):
            foreground = self.accent if role == "accent" else self.text_color
            threshold = 3.0 if role == "title" else 4.5
            ratio = contrast_ratio(foreground, self.background)
            contrasts.append({"role": role, "foreground": foreground, "background": self.background, "min_ratio": threshold, "actual_ratio": round(ratio, 6), "check": "pass" if ratio + 1e-12 >= threshold else "fail"})
        embedding = inspect_pptx_font_embedding(self.deck_path)
        embedding["required_by_task"] = bool(self.plan.get("require_font_embedding", self.case.get("require_font_embedding", False)))
        missing_typefaces = sorted({self.fonts["latin_font"], self.fonts["cjk_font"]} - set(embedding["typefaces"]))
        embedding["missing_typefaces"] = missing_typefaces
        if missing_typefaces and embedding["status"] == "embedded":
            embedding["status"] = "partial"
        embedding["check"] = "pass" if embedding["status"] == "embedded" and not missing_typefaces else "fail" if embedding["required_by_task"] else "warn" if embedding["status"] == "partial" else "info"
        issues = [item for item in self.issues if item["code"].startswith("font_") or item["code"] == "color_contrast"]
        issues.append({"code": "font_embedding", "message": f"Package font embedding status={embedding['status']}; required_by_task={embedding['required_by_task']}; scope=package parts/relationships", "severity": "error" if embedding["check"] == "fail" else "warning" if embedding["check"] == "warn" else "info"})
        return {"latin_font": self.fonts["latin_font"], "cjk_font": self.fonts["cjk_font"], "accent_color": hex_rgb(design["accent_color"]), "roles": roles, "color_contrast": contrasts, "substitutions": self.font_substitutions, "embedding": embedding, "issues": issues}

    def build(self) -> dict[str, Any]:
        mode = self.plan["mode"]
        source_deck = self.plan.get("source_deck")
        if mode in {"migration", "repair"}:
            if not source_deck:
                raise SkillError(f"{mode} requires deck_plan.source_deck")
            source_path = resolve_existing(source_deck, self.bases)
        else:
            source_path = None
        base_path = source_path if mode == "repair" else self.template_path
        if mode == "migration":
            source_for_mapping = Presentation(str(source_path))
            mapped_sources = [int(slide.get("source_page_index", slide["page_index"])) for slide in self.plan["slides"] if slide.get("action") in {"migrate", "keep"}]
            if len(mapped_sources) != len(set(mapped_sources)) or any(page < 1 or page > len(source_for_mapping.slides) for page in mapped_sources):
                raise SkillError("Migration source_page_index values must be unique and within the actual source deck")
            removed = {int(item.get("source_page_index", item.get("page_index"))) for item in self.plan.get("change_log", []) if isinstance(item, dict) and item.get("action") == "source_page_removed"}
            unmapped = sorted(set(range(1, len(source_for_mapping.slides) + 1)) - set(mapped_sources) - removed)
            if unmapped:
                raise SkillError(f"Migration source pages {unmapped} are neither mapped nor explicitly recorded as source_page_removed")
        if mode == "repair":
            self.target_template_spec = copy.deepcopy(self.spec)
            self.spec = inspect_template(source_path, self.work / "template_spec.json")
            if self.target_template_spec.get("template_sha256") != self.spec.get("template_sha256"):
                self.issue("repair_source_spec", "Repair layout metadata is bound to the actual source deck; target template metadata is retained separately", "info")
            if (self.target_template_spec.get("slide_width_emu"), self.target_template_spec.get("slide_height_emu")) != (self.spec.get("slide_width_emu"), self.spec.get("slide_height_emu")):
                self.issue("repair_template_size_differs", "Repair keeps source slide size and layouts; target template dimensions are not imposed", "warning")
        prs = Presentation(str(base_path))
        if int(prs.slide_width) != int(self.spec["slide_width_emu"]) or int(prs.slide_height) != int(self.spec["slide_height_emu"]):
            if mode == "repair":
                self.issue("repair_template_size_differs", "Repair keeps the source deck slide size; template dimensions are not imposed", "warning")
            else:
                raise SkillError("Template dimensions changed after opening; regeneration would not be deterministic")
        if mode == "repair":
            if len(prs.slides) != len(self.plan["slides"]):
                raise SkillError("Repair plan must list every source slide exactly once as keep or repair")
        else:
            remove_all_slides(prs)
        for slide_plan in self.plan["slides"]:
            if mode == "repair":
                self.repair_slide(prs, slide_plan)
            else:
                self.build_created_slide(prs, slide_plan)
        prs.core_properties.title = self.case_id
        prs.core_properties.subject = "Academic presentation adapted to the supplied template"
        prs.core_properties.author = ""
        prs.core_properties.last_modified_by = ""
        prs.core_properties.comments = "Generated from actual input sources; see evidence_map.json and uncertainty records."
        self.deck_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(self.deck_path)
        # Reopening is a required integrity and editability check.
        reopened = Presentation(str(self.deck_path))
        if len(reopened.slides) != len(self.plan["slides"]):
            raise SkillError("Saved PPTX slide count differs from deck_plan")
        content_issues = [item for item in self.issues if not item["code"].startswith("font_")]
        content_map = {"coordinate_unit": "emu", "pages": self.pages, "issues": content_issues}
        evidence = [copy.deepcopy(item) for slide in self.plan["slides"] for item in slide.get("evidence", [])]
        evidence_issues = []
        for slide in self.plan["slides"]:
            scientific_content = slide.get("scientific_content") is not False and (slide.get("kind") in {"problem", "methods", "results", "figure", "table", "conclusion"} or (slide.get("kind") not in {"cover", "closing"} and bool(slide.get("body") or slide.get("figures") or slide.get("tables"))))
            if scientific_content and not slide.get("evidence"):
                evidence_issues.append({"code": "missing_evidence", "message": "Scientific content page has no evidence entries", "severity": "error", "page_index": slide["page_index"]})
        evidence_map = {"evidence": evidence, "issues": evidence_issues}
        font_map = self.font_map()
        write_json(self.work / "deck_plan.json", self.plan)
        write_json(self.output / "deck_plan.json", self.plan)
        write_json(self.output / "template_spec.json", self.spec)
        if self.target_template_spec is not None:
            write_json(self.output / "target_template_spec.json", self.target_template_spec)
        for name, value in (("content_layout_map.json", content_map), ("font_map.json", font_map), ("evidence_map.json", evidence_map)):
            write_json(self.work / name, value)
            write_json(self.output / name, value)
        status_inputs = ["fail" if issue["severity"] == "error" else "warn" if issue["severity"] == "warning" else "pass" for issue in self.issues + evidence_issues] + [sub["check"] for sub in self.font_substitutions]
        build_status = aggregate_status(status_inputs) if status_inputs else "pass"
        manifest = {"case_id": self.case_id, "status": "success" if build_status == "pass" else "partial", "pptx": str(self.deck_path), "template_sha256": self.spec.get("template_sha256"), "deck_plan_sha256": json_sha256(self.plan), "content_layout_map_sha256": json_sha256(content_map), "uncertainty": list(self.plan.get("uncertainty", [])) + [issue["message"] for issue in self.issues + evidence_issues if issue["severity"] != "info"], "change_log": self.changes}
        write_json(self.work / "build_manifest.json", manifest)
        write_json(self.output / "build_manifest.json", manifest)
        return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="Evidence-backed deck_plan.json")
    parser.add_argument("--template", help="Actual PPTX/POTX template; defaults to case.template")
    parser.add_argument("--case", help="Runtime case.json")
    parser.add_argument("--template-spec", help="Previously generated template_spec.json")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        manifest = DeckBuilder(args).build()
        print(f"{manifest['status']}: {manifest['pptx']}")
        return 0
    except Exception as exc:
        print(f"build_deck.py: {exc}", file=sys.stderr)
        try:
            case = load_json(args.case) if args.case else {}
            plan = load_json(args.plan) if args.plan else None
            failure_path = write_failure_result(args.output, case if isinstance(case, dict) else {}, exc, "build", plan if isinstance(plan, dict) else None)
            print(f"failed result preserved: {failure_path}", file=sys.stderr)
        except Exception as failure_error:
            print(f"build_deck.py: unable to write failed result: {failure_error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
