#!/usr/bin/env python3
"""Shared deterministic helpers for the academic PPT adaptation Skill."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import posixpath
import shutil
import subprocess
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from typing import Any, Iterable

EMU_PER_INCH = 914400
EMU_PER_POINT = 12700
PASS = "pass"
WARN = "warn"
FAIL = "fail"
RESULT_GENERATED_KEYS = frozenset({
    "case_id", "status", "artifacts", "template_spec", "deck_plan", "content_layout_map", "font_map", "evidence_map",
    "export_check", "uncertainty", "change_log", "reproducibility", "metrics", "sources", "output_contract",
    "output_contract_conflicts", "contract_bindings", "failure",
})


class SkillError(RuntimeError):
    """An input, contract, or execution error that must be reported honestly."""


def load_json(path: str | os.PathLike[str]) -> Any:
    source = Path(path).expanduser().resolve(strict=True)
    try:
        return json.loads(source.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise SkillError(f"Invalid UTF-8 JSON: {source}: {exc}") from exc


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def write_json(path: str | os.PathLike[str], value: Any) -> Path:
    destination = Path(path).expanduser().resolve(strict=False)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    return destination


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with Path(path).expanduser().resolve(strict=True).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_sha256(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def safe_basename(value: Any, fallback: str = "adapted_deck") -> str:
    text = str(value or fallback).strip()
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")
    if not text:
        text = fallback
    return text[:120]


def resolve_existing(raw: str | os.PathLike[str], bases: Iterable[Path] = ()) -> Path:
    path = Path(raw).expanduser()
    candidates = [path] if path.is_absolute() else [base / path for base in [Path.cwd(), *bases]]
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if resolved.is_file():
            return resolved
    raise SkillError(f"Input file cannot be resolved: {raw}; searched {[str(c) for c in candidates]}")


def relative_or_absolute(path: str | os.PathLike[str] | None, root: Path) -> str | None:
    if path is None:
        return None
    resolved = Path(path).expanduser().resolve(strict=False)
    try:
        return resolved.relative_to(root.resolve(strict=False)).as_posix()
    except ValueError:
        return str(resolved)


def bounds_emu(shape: Any) -> dict[str, int]:
    return {"left": int(shape.left), "top": int(shape.top), "width": int(shape.width), "height": int(shape.height)}


def normalize_text(value: Any) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or ""))).casefold()


def contains_cjk(text: str) -> bool:
    return any("\u3400" <= char <= "\u9fff" or "\u3040" <= char <= "\u30ff" or "\uac00" <= char <= "\ud7af" for char in text)


def normalize_family(value: str | None) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value or "")).strip().casefold()


def hex_rgb(value: str, default: str = "#000000") -> str:
    text = str(value or "").strip().upper()
    return text if re.fullmatch(r"#[0-9A-F]{6}", text) else default


def relative_luminance(value: str) -> float:
    color = hex_rgb(value).lstrip("#")
    channels = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(foreground: str, background: str) -> float:
    a, b = relative_luminance(foreground), relative_luminance(background)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def theme_color(theme: dict[str, Any] | None, key: str, default: str) -> str:
    if not theme:
        return default
    color = theme.get("color_scheme", {}).get("colors", {}).get(key, {})
    value = color.get("value") if isinstance(color, dict) else None
    if color.get("type") == "sysClr":
        value = color.get("last_clr") or value
    if isinstance(value, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", value):
        return "#" + value.upper()
    return default


def discover_font_faces() -> list[dict[str, Any]]:
    """Discover real font files; no installation or availability is inferred from names."""
    faces: dict[str, dict[str, Any]] = {}
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            completed = subprocess.run(
                [fc_list, "-f", "%{file}\t%{family}\t%{style}\n"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False,
            )
            for line in completed.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) < 2:
                    continue
                file_path, families = parts[0], parts[1]
                style = parts[2] if len(parts) > 2 else ""
                path = Path(file_path)
                if not path.is_file():
                    continue
                for family in families.split(","):
                    key = str(path.resolve()) + "|" + normalize_family(family) + "|" + style
                    faces[key] = {"family": family.strip(), "path": str(path.resolve()), "style": style.strip()}
        except (OSError, subprocess.SubprocessError):
            pass
    if os.name == "nt":
        try:
            from PIL import ImageFont
            windows_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
            for path in sorted(windows_fonts.glob("*"), key=lambda p: p.name.casefold()):
                if path.suffix.lower() not in {".ttf", ".otf", ".ttc"}:
                    continue
                try:
                    font = ImageFont.truetype(str(path), 16)
                    family, style = font.getname()
                    key = str(path.resolve()) + "|" + normalize_family(family) + "|" + style
                    faces[key] = {"family": family, "path": str(path.resolve()), "style": style or ""}
                except (OSError, ValueError):
                    continue
        except ImportError:
            pass
    return sorted(faces.values(), key=lambda f: (normalize_family(f["family"]), f["path"], f["style"]))


class FontResolver:
    def __init__(self, faces: list[dict[str, Any]] | None = None) -> None:
        self.faces = faces if faces is not None else discover_font_faces()
        self.by_family: dict[str, list[dict[str, Any]]] = {}
        for face in self.faces:
            self.by_family.setdefault(normalize_family(face["family"]), []).append(face)

    def find(self, family: str | None) -> dict[str, Any] | None:
        matches = self.by_family.get(normalize_family(family), [])
        if not matches:
            return None
        return sorted(matches, key=lambda f: (0 if "regular" in f.get("style", "").casefold() else 1, f["path"], f["style"]))[0]

    def choose(self, requested: str | None, cjk: bool = False, text: str = "") -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
        candidates = [requested]
        if cjk:
            candidates += ["Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "DengXian", "SimSun", "Arial Unicode MS"]
        else:
            candidates += ["Arial", "Liberation Sans", "DejaVu Sans", "Noto Sans", "Calibri"]
        rejected: list[str] = []
        for candidate in candidates:
            face = self.find(candidate)
            if face is None:
                continue
            coverage = glyph_coverage(face["path"], text)
            if coverage == "partial":
                missing = missing_glyphs(face["path"], text) or []
                rejected.append(f"{candidate}: missing {''.join(missing[:20])}")
                continue
            if coverage == "unknown" and normalize_family(candidate) != normalize_family(requested):
                rejected.append(f"{candidate}: glyph coverage unknown")
                continue
            substitution = None
            if normalize_family(candidate) != normalize_family(requested) or rejected:
                substitution = {"requested_font": requested or "theme default", "replacement_font": face["family"], "reason": "; ".join(rejected) or "requested font was not discovered in the runtime", "page_indexes": [], "glyph_coverage": coverage, "embeddable": font_embedding_permission(face["path"]), "check": "warn"}
            return face["family"], face, substitution
        return requested or ("Noto Sans CJK SC" if cjk else "Arial"), None, {"requested_font": requested or "theme default", "replacement_font": None, "reason": "no installed candidate has confirmed required glyph coverage; " + "; ".join(rejected), "page_indexes": [], "glyph_coverage": "unknown", "embeddable": None, "check": "fail"}


def font_embedding_permission(path: str | None) -> bool | None:
    if not path:
        return None
    try:
        from fontTools.ttLib import TTFont
        font = TTFont(path, fontNumber=0, lazy=True)
        try:
            if "OS/2" not in font:
                return None
            fs_type = int(font["OS/2"].fsType)
            if fs_type & 0x0002 or fs_type & 0x0200:
                return False
            return True
        finally:
            font.close()
    except Exception:
        return None


def missing_glyphs(path: str | None, text: str) -> list[str] | None:
    if not path:
        return None
    try:
        from fontTools.ttLib import TTFont
        font = TTFont(path, fontNumber=0, lazy=True)
        try:
            cmap = font.getBestCmap() or {}
            return sorted({char for char in text if not char.isspace() and ord(char) not in cmap})
        finally:
            font.close()
    except Exception:
        return None


def glyph_coverage(path: str | None, text: str) -> str:
    if not path:
        return "unknown"
    if not text:
        return "full"
    missing = missing_glyphs(path, text)
    if missing is None:
        return "unknown"
    return "partial" if missing else "full"


def inspect_pptx_font_embedding(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Verify actual presentation embeddedFont relationships and font parts."""
    p_ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
        relationships = ET.fromstring(archive.read("ppt/_rels/presentation.xml.rels"))
        rel_targets = {rel.get("Id"): rel.get("Target") for rel in relationships.findall(f"{{{rel_ns}}}Relationship")}
        typefaces = []
        missing_parts = []
        font_parts = sorted(name for name in names if name.startswith("ppt/fonts/") and not name.endswith("/"))
        for embedded in presentation.findall(f".//{{{p_ns}}}embeddedFont"):
            font = embedded.find(f"{{{p_ns}}}font")
            typeface = font.get("typeface") if font is not None else None
            if typeface:
                typefaces.append(typeface)
            for style in ("regular", "bold", "italic", "boldItalic"):
                node = embedded.find(f"{{{p_ns}}}{style}")
                if node is None:
                    continue
                rel_id = node.get(f"{{{r_ns}}}id")
                target = rel_targets.get(rel_id)
                if not target:
                    missing_parts.append(f"{typeface}:{style}:missing_relationship")
                    continue
                normalized = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("ppt", target))
                if normalized not in names:
                    missing_parts.append(f"{typeface}:{style}:{normalized}")
        status = "partial" if typefaces and missing_parts else "embedded" if typefaces and font_parts else "not_embedded"
        return {"status": status, "typefaces": sorted(set(typefaces)), "font_parts": font_parts, "missing_parts": sorted(missing_parts), "verified_scope": "package_parts_and_relationships"}


def aggregate_status(statuses: Iterable[str]) -> str:
    values = list(statuses)
    if any(value == FAIL for value in values):
        return FAIL
    if any(value == WARN for value in values):
        return WARN
    return PASS if values else WARN


def write_failure_result(output_dir: str | os.PathLike[str], case: dict[str, Any], error: Any, stage: str, plan: dict[str, Any] | None = None) -> Path:
    """Persist the hard result contract even when an early stage fails."""
    output = Path(output_dir).expanduser().resolve(strict=False)
    output.mkdir(parents=True, exist_ok=True)
    contract = copy.deepcopy(case.get("output_contract", {})) if isinstance(case.get("output_contract"), dict) else {}
    conflicts = [{"key": key, "original_value": copy.deepcopy(contract[key])} for key in sorted(RESULT_GENERATED_KEYS & set(contract))]
    case_id = str(case.get("case_id") or (plan or {}).get("case_id") or "unknown_case")
    result = copy.deepcopy(contract)
    deck = output / f"{safe_basename(case_id)}.pptx"
    pdf = output / f"{safe_basename(case_id)}.pdf"
    result.update({
        "case_id": case_id,
        "status": "failed",
        "output_contract": copy.deepcopy(contract),
        "output_contract_conflicts": conflicts,
        "artifacts": {"pptx": deck.name if deck.is_file() else None, "pdf": pdf.name if pdf.is_file() else None, "pptx_png_dir": None, "pdf_png_dir": None},
        "template_spec": "template_spec.json" if (output / "template_spec.json").is_file() else None,
        "deck_plan": "deck_plan.json" if (output / "deck_plan.json").is_file() else None,
        "content_layout_map": "content_layout_map.json" if (output / "content_layout_map.json").is_file() else None,
        "font_map": "font_map.json" if (output / "font_map.json").is_file() else None,
        "evidence_map": "evidence_map.json" if (output / "evidence_map.json").is_file() else None,
        "export_check": "export_check.json" if (output / "export_check.json").is_file() else None,
        "uncertainty": [f"{stage}: {error}"],
        "change_log": copy.deepcopy((plan or {}).get("change_log", [])),
        "reproducibility": {"status": "not_checked", "second_run": "not_run"},
        "metrics": {"total_pages": 0, "pass_pages": 0, "warn_pages": 0, "fail_pages": 0, "batch_consistency_pass_rate": 0.0, "placeholder_inherited_pages": 0, "placeholder_inheritance_rate": 0.0, "render_consistent_pages": 0, "render_consistency_rate": 0.0, "text_overflow_pages": 0, "image_missing_pages": 0, "manual_review_pages": 0, "global_review_required": True, "evidence_entries": 0, "change_records": 0},
        "sources": [],
        "failure": {"stage": stage, "error": str(error)},
    })
    declared: list[dict[str, Any]] = []
    for key in ("template", "template_path", "start_deck", "source_deck"):
        if isinstance(case.get(key), str):
            declared.append({"role": "source_deck" if "deck" in key else "template", "path": case[key], "sha256": None, "status": "unverified"})
    raw_sources = case.get("sources", [])
    if isinstance(raw_sources, list):
        for item in raw_sources:
            if isinstance(item, str):
                declared.append({"role": "source", "path": item, "sha256": None, "status": "unverified"})
            elif isinstance(item, dict) and isinstance(item.get("path"), str):
                declared.append({"role": "source", "path": item["path"], "sha256": None, "status": "unverified"})
    result["sources"] = declared
    result["metrics"]["change_records"] = len(result["change_log"])
    return write_json(output / "result.json", result)


def validate_plan(plan: dict[str, Any]) -> None:
    if plan.get("mode") not in {"from_scratch", "migration", "repair"}:
        raise SkillError("deck_plan.mode must be from_scratch, migration, or repair")
    constraints, design = plan.get("constraints"), plan.get("design")
    if not isinstance(constraints, dict) or not isinstance(design, dict):
        raise SkillError("deck_plan.constraints and design must be objects")
    required_design = ["min_body_font_pt", "min_caption_font_pt", "body_font_pt", "title_font_pt", "latin_font", "cjk_font", "accent_color"]
    missing = [key for key in required_design if key not in design]
    if missing:
        raise SkillError(f"deck_plan.design missing fields: {missing}")
    if not (float(design["title_font_pt"]) >= float(design["body_font_pt"]) >= float(design["min_body_font_pt"]) >= float(design["min_caption_font_pt"]) > 0):
        raise SkillError("Font sizes must satisfy title >= body >= min_body >= min_caption > 0")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(design["accent_color"])):
        raise SkillError("design.accent_color must be #RRGGBB")
    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        raise SkillError("deck_plan.slides must be a non-empty array")
    if len(slides) > int(constraints.get("max_slides", 0)):
        raise SkillError("deck_plan exceeds constraints.max_slides")
    indices = [slide.get("page_index") for slide in slides]
    if indices != list(range(1, len(slides) + 1)):
        raise SkillError("slides.page_index must be consecutive and one-based")
    slide_ids = [slide.get("slide_id") for slide in slides]
    if any(not isinstance(value, str) or not value for value in slide_ids) or len(set(slide_ids)) != len(slide_ids):
        raise SkillError("slides.slide_id must be non-empty and unique")
    allowed_actions = {"from_scratch": {"create"}, "migration": {"create", "migrate", "keep"}, "repair": {"repair", "keep"}}
    for slide in slides:
        if slide.get("action") not in allowed_actions[plan["mode"]]:
            raise SkillError(f"Invalid action {slide.get('action')} for mode {plan['mode']} at page {slide.get('page_index')}")
        if plan["mode"] == "repair" and slide.get("source_page_index", slide.get("page_index")) != slide.get("page_index"):
            raise SkillError("Repair source_page_index must equal page_index; non-target reordering is not permitted")
        for item in slide.get("body", []):
            if not item.get("text"):
                raise SkillError(f"Empty body item at page {slide['page_index']}")
            if "runs" in item and "".join(run.get("text", "") for run in item["runs"]) != item["text"]:
                raise SkillError(f"runs do not concatenate to body text at page {slide['page_index']}")
        for figure in slide.get("figures", []):
            crop = figure.get("crop", {})
            values = [float(crop.get(key, -1)) for key in ("left", "top", "right", "bottom")]
            if any(value < 0 or value > 1 for value in values) or values[0] + values[2] >= 1 or values[1] + values[3] >= 1:
                raise SkillError(f"Invalid crop at page {slide['page_index']}")
            if figure.get("fit") == "contain" and any(values):
                raise SkillError("contain figures must have zero crop")
        if len(slide.get("figures", [])) + len(slide.get("tables", [])) > 4:
            raise SkillError(f"More than four visual objects at page {slide['page_index']}; split at a semantic boundary before generation")
        for table in slide.get("tables", []):
            if any(len(row) != len(table.get("headers", [])) for row in table.get("rows", [])):
                raise SkillError(f"Table row width mismatch at page {slide['page_index']}")
        for evidence in slide.get("evidence", []):
            if evidence.get("page_index") != slide["page_index"]:
                raise SkillError(f"Evidence page mismatch at page {slide['page_index']}")
