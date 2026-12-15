#!/usr/bin/env python3
"""Deterministic template application and render gates for academic decks.

The agent authors deck_plan.json from the actual sources. This program never
invents scientific content and never performs network access.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

try:
    from PIL import Image
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.oxml.ns import qn
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Inches, Pt
except ImportError as exc:  # fail early and honestly
    raise SystemExit(
        "Missing python-pptx runtime. Use environment/resources.yaml; "
        "do not install packages implicitly. Original error: " + str(exc)
    ) from exc

ROOT = Path(__file__).resolve().parents[1]
RULES = json.loads((ROOT / "resources" / "layout_rules.json").read_text(encoding="utf-8"))
TYPEGRAPHY = json.loads((ROOT / "resources" / "typography.json").read_text(encoding="utf-8"))
EMU_PER_INCH = 914400
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".emf", ".wmf"}
SOURCE_SUFFIXES = {".pdf", ".txt", ".md", ".csv", ".tsv", ".json", ".pptx"}
LATENT_TYPES = {"DATE", "FOOTER", "SLIDE_NUMBER"}


class AdapterError(RuntimeError):
    pass


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def canonical_hash(value) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_id(value: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "case")).strip("-.")
    if not clean:
        raise AdapterError("case_id is empty after sanitization")
    return clean


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "")
    return re.sub(r"\s+", "", value).casefold()


def run_command(args: list[str], *, timeout: int = 120, cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdapterError(f"Command could not run: {args[0]}: {exc}") from exc


def walk_named_strings(value, prefix=""):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk_named_strings(child, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_named_strings(child, f"{prefix}.{index}")
    elif isinstance(value, str):
        yield prefix.lower(), value


def resolve_existing(raw: str, roots: list[Path]) -> Path | None:
    if not raw or re.match(r"^[a-z]+://", raw, re.I):
        return None
    candidate = Path(raw)
    candidates = [candidate] if candidate.is_absolute() else [root / candidate for root in roots]
    for item in candidates:
        try:
            item = item.resolve()
        except OSError:
            continue
        if item.is_file():
            return item
    return None


def case_files(case: dict, roots: list[Path]):
    found = []
    for key, raw in walk_named_strings(case):
        suffix = Path(raw).suffix.lower()
        if suffix not in SOURCE_SUFFIXES | IMAGE_SUFFIXES:
            continue
        path = resolve_existing(raw, roots)
        if path:
            found.append({"key": key, "raw": raw, "path": path, "suffix": suffix})
    unique = []
    seen = set()
    for item in found:
        token = (item["key"], str(item["path"]))
        if token not in seen:
            seen.add(token)
            unique.append(item)
    return unique


def theme_details(template: Path) -> dict:
    result = {"major_latin": "", "minor_latin": "", "major_east_asian": "", "minor_east_asian": "", "colors": {}}
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    with zipfile.ZipFile(template) as archive:
        names = sorted(name for name in archive.namelist() if re.fullmatch(r"ppt/theme/theme\d+\.xml", name))
        if not names:
            return result
        root = ET.fromstring(archive.read(names[0]))
        for role, tag in (("major", "majorFont"), ("minor", "minorFont")):
            font = root.find(f".//a:{tag}", ns)
            if font is not None:
                latin = font.find("a:latin", ns)
                east_asian = font.find("a:ea", ns)
                result[f"{role}_latin"] = latin.get("typeface", "") if latin is not None else ""
                result[f"{role}_east_asian"] = east_asian.get("typeface", "") if east_asian is not None else ""
        scheme = root.find(".//a:clrScheme", ns)
        if scheme is not None:
            for child in list(scheme):
                color = list(child)[0] if list(child) else None
                if color is not None:
                    result["colors"][child.tag.rsplit("}", 1)[-1]] = color.get("val") or color.get("lastClr") or ""
    return result


def bounds(shape) -> dict:
    return {
        "left": round(shape.left / EMU_PER_INCH, 4),
        "top": round(shape.top / EMU_PER_INCH, 4),
        "width": round(shape.width / EMU_PER_INCH, 4),
        "height": round(shape.height / EMU_PER_INCH, 4),
    }


def placeholder_type(shape) -> str:
    return str(shape.placeholder_format.type).split()[0].upper()


def inspect_template(template: Path) -> dict:
    prs = Presentation(str(template))
    masters = []
    for master_index, master in enumerate(prs.slide_masters):
        layouts = []
        for layout_index, layout in enumerate(master.slide_layouts):
            placeholders = []
            for shape in layout.placeholders:
                placeholders.append({
                    "idx": shape.placeholder_format.idx,
                    "type": placeholder_type(shape),
                    "name": shape.name,
                    "bounds": bounds(shape),
                })
            layouts.append({
                "key": f"{master_index}:{layout_index}:{layout.name}",
                "name": layout.name,
                "master_index": master_index,
                "layout_index": layout_index,
                "placeholders": placeholders,
            })
        masters.append({"index": master_index, "name": master.name, "layouts": layouts})
    with zipfile.ZipFile(template) as archive:
        embedded_fonts = sorted(name for name in archive.namelist() if name.startswith("ppt/fonts/") and name.endswith(".fntdata"))
    return {
        "schema_version": 1,
        "template_path": str(template),
        "template_sha256": file_hash(template),
        "slide_size_inches": {"width": round(prs.slide_width / EMU_PER_INCH, 4), "height": round(prs.slide_height / EMU_PER_INCH, 4)},
        "template_slide_count": len(prs.slides),
        "masters": masters,
        "theme": theme_details(template),
        "embedded_font_parts": embedded_fonts,
        "inheritance_policy": "Presentation(template) -> slides.add_slide(existing_layout); remove source slides only",
    }


def extract_material(item: dict, work: Path) -> dict:
    source = item["path"]
    record = {k: v for k, v in item.items() if k != "path"}
    record.update({"path": str(source), "sha256": file_hash(source), "bytes": source.stat().st_size, "extraction": "none"})
    suffix = source.suffix.lower()
    digest = record["sha256"][:16]
    text_out = work / "materials" / f"{digest}.txt"
    text_out.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".pdf":
        proc = run_command(["pdftotext", "-layout", str(source), str(text_out)])
        if proc.returncode == 0:
            record.update({"extraction": "pdftotext-layout", "text_cache": str(text_out)})
        else:
            record.update({"extraction": "failed", "warning": proc.stderr.strip()[:1000]})
    elif suffix in {".txt", ".md", ".csv", ".tsv", ".json"}:
        shutil.copyfile(source, text_out)
        record.update({"extraction": "utf8-copy", "text_cache": str(text_out)})
    elif suffix == ".pptx":
        prs = Presentation(str(source))
        lines = []
        for page, slide in enumerate(prs.slides, 1):
            lines.append(f"\n--- slide {page} ---\n")
            lines.extend(shape.text for shape in slide.shapes if hasattr(shape, "text_frame") and shape.has_text_frame)
        text_out.write_text("\n".join(lines), encoding="utf-8")
        record.update({"extraction": "python-pptx-text", "text_cache": str(text_out)})
    return record


def command_prepare(args) -> None:
    work, output = Path(args.work).resolve(), Path(args.output).resolve()
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    case_path, task_path = Path(args.case).resolve(), Path(args.task).resolve()
    case = load_json(case_path)
    roots = [case_path.parent, Path("/input"), work]
    case_id = safe_id(case.get("case_id") or case.get("id") or case.get("challenge_id") or "case")
    files = case_files(case, roots)
    templates = [x for x in files if x["suffix"] == ".pptx" and "template" in x["key"]]
    if not templates:
        pptx_files = [x for x in files if x["suffix"] == ".pptx"]
        if len(pptx_files) == 1:
            templates = pptx_files
    if not templates:
        raise AdapterError("No declared PPTX template resolved from case.json")
    template = templates[0]["path"]
    template_spec = inspect_template(template)
    if not template_spec["masters"] or not any(m["layouts"] for m in template_spec["masters"]):
        raise AdapterError("Template has no readable slide layouts; generation is blocked")
    source_items, seen = [], {str(template)}
    for item in files:
        if str(item["path"]) in seen:
            continue
        seen.add(str(item["path"]))
        role = "starting_deck" if item["suffix"] == ".pptx" else ("source_material" if item["suffix"] in SOURCE_SUFFIXES else "figure")
        source_items.append({**item, "role": role})
    materials = [extract_material(item, work) for item in source_items]
    context = {
        "schema_version": 1,
        "case_id": case_id,
        "case_path": str(case_path),
        "task_path": str(task_path),
        "case_dir": str(case_path.parent),
        "template_path": str(template),
        "materials": materials,
        "output_contract": case.get("output_contract", {}),
    }
    write_json(work / "run_context.json", context)
    write_json(work / "template_spec.json", template_spec)
    write_json(work / "input_manifest.json", {"case_id": case_id, "case_sha256": file_hash(case_path), "task_sha256": file_hash(task_path), "materials": materials})
    write_json(work / "result.partial.json", {"case_id": case_id, "status": "prepared", "next": "Author work/deck_plan.json from actual materials", "uncertainty": [m["warning"] for m in materials if "warning" in m]})
    print(json.dumps({"case_id": case_id, "template_spec": str(work / "template_spec.json"), "materials": len(materials), "next": str(work / "deck_plan.json")}, ensure_ascii=False))


def fontconfig(request: str) -> dict:
    proc = run_command(["fc-match", "-f", "%{family}\n%{file}\n", request or "sans-serif"])
    lines = proc.stdout.strip().splitlines() if proc.returncode == 0 else []
    family = lines[0].split(",")[0].strip() if lines else "unknown"
    font_file = lines[1].strip() if len(lines) > 1 else ""
    requested_head = (request or "sans-serif").split(",")[0].strip().casefold()
    substituted = False if request.startswith(":") else (bool(requested_head and requested_head not in family.casefold()) if family != "unknown" else None)
    return {"requested": request, "resolved": family, "file": font_file, "substituted": substituted, "discovery": "fc-match" if lines else "unavailable"}


def sfnt_embedding(font_file: str) -> dict:
    if not font_file or not Path(font_file).is_file():
        return {"sfnt_fstype": None, "editable_embedding_allowed": None}
    try:
        data = Path(font_file).read_bytes()
        if data[:4] == b"ttcf":
            offset = struct.unpack_from(">I", data, 12)[0]
        else:
            offset = 0
        num_tables = struct.unpack_from(">H", data, offset + 4)[0]
        for index in range(num_tables):
            entry = offset + 12 + index * 16
            tag, _, table_offset, _ = struct.unpack_from(">4sIII", data, entry)
            if tag == b"OS/2":
                fs_type = struct.unpack_from(">H", data, table_offset + 8)[0]
                return {
                    "sfnt_fstype": fs_type,
                    "editable_embedding_allowed": not bool(fs_type & 0x0002) and not bool(fs_type & 0x0004),
                }
    except (OSError, struct.error, IndexError):
        pass
    return {"sfnt_fstype": None, "editable_embedding_allowed": None}


def make_font_map(theme: dict, template: Path, output_pptx: Path | None = None) -> dict:
    major = theme.get("major_latin") or TYPEGRAPHY["latin_fallbacks"][0]
    minor = theme.get("minor_latin") or TYPEGRAPHY["latin_fallbacks"][0]
    east_asian = theme.get("minor_east_asian") or ":lang=zh-cn"
    roles = {"title": major, "body": minor, "caption": minor, "footer": minor, "east_asian": east_asian, "monospace": TYPEGRAPHY["monospace_fallbacks"][0]}
    mapped = {}
    for role, request in roles.items():
        record = fontconfig(request)
        record.update(sfnt_embedding(record["file"]))
        mapped[role] = record
    embedded = []
    embedded_typefaces = []
    target = output_pptx or template
    with zipfile.ZipFile(target) as archive:
        embedded = sorted(name for name in archive.namelist() if name.startswith("ppt/fonts/") and name.endswith(".fntdata"))
        if "ppt/presentation.xml" in archive.namelist():
            presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
            ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
            embedded_typefaces = sorted({node.get("typeface", "") for node in presentation.findall(".//p:embeddedFont/p:font", ns) if node.get("typeface")})
    used_roles = {"title", "body", "caption", "footer", "east_asian"}
    used_typefaces = {mapped[role]["resolved"] for role in used_roles if mapped[role]["resolved"] != "unknown"}
    return {
        "roles": mapped,
        "theme": theme,
        "embedding": {
            "font_parts_in_output": embedded,
            "embedded_typefaces": embedded_typefaces,
            "embedded_in_output": bool(embedded),
            "used_typefaces": sorted(used_typefaces),
            "all_used_roles_embedded": bool(used_typefaces) and used_typefaces.issubset(set(embedded_typefaces)),
            "claim_policy": "Only actual ppt/fonts/*.fntdata parts count as embedded; a preference flag does not.",
        },
    }


def choose_layout(prs: Presentation, spec: dict, kind: str, requested: str | None):
    layouts = []
    for master_index, master in enumerate(prs.slide_masters):
        for layout_index, layout in enumerate(master.slide_layouts):
            layouts.append((f"{master_index}:{layout_index}:{layout.name}", master_index, layout_index, layout))
    if requested:
        exact = [x for x in layouts if x[0] == requested or x[3].name == requested]
        if not exact:
            raise AdapterError(f"Requested layout not found: {requested}")
        return exact[0][3]
    for preferred in RULES["layout_preferences"].get(kind, RULES["layout_preferences"]["content"]):
        matches = [x for x in layouts if x[3].name.casefold() == preferred.casefold()]
        if matches:
            return matches[0][3]
    def score(item):
        layout = item[3]
        types = [placeholder_type(p) for p in layout.placeholders]
        value = 10 * int("TITLE" in types or "CENTER_TITLE" in types)
        value += 4 * int(any(t in {"BODY", "OBJECT", "PICTURE"} for t in types))
        value -= len(types) * 0.1
        return (-value, item[1], item[2], layout.name)
    return sorted(layouts, key=score)[0][3]


def set_run_font(run, size_pt: float, latin: str, east_asian: str, bold=False, theme_color=None):
    run.font.name = latin
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    if theme_color is not None:
        run.font.color.theme_color = theme_color
    rpr = run._r.get_or_add_rPr()
    for tag, face in (("a:ea", east_asian), ("a:cs", latin)):
        element = rpr.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            rpr.append(element)
        element.set("typeface", face)


def set_bullet(paragraph, kind: str | None):
    if kind is None:
        return
    ppr = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for old in ppr.findall(qn(tag)):
            ppr.remove(old)
    if kind == "none":
        bullet = OxmlElement("a:buNone")
        # A body layout can retain hanging list indents even when bullets are off.
        ppr.set("marL", "0")
        ppr.set("indent", "0")
    elif kind == "bullets":
        bullet = OxmlElement("a:buChar")
        bullet.set("char", "•")
    else:
        bullet = OxmlElement("a:buAutoNum")
        bullet.set("type", "arabicPeriod")
    ppr.insert_element_before(bullet, "a:defRPr", "a:extLst")


def text_units(text: str) -> float:
    return sum(1.0 if unicodedata.east_asian_width(char) in {"W", "F"} else 0.55 for char in text)


def fitted_size(paragraphs: list[dict], shape, ladder: list[int], minimum: int) -> float:
    width_pt = max(1, shape.width / EMU_PER_INCH * 72 - 10)
    height_pt = max(1, shape.height / EMU_PER_INCH * 72 - 8)
    for size in ladder:
        lines = 0
        for para in paragraphs:
            capacity = max(1.0, width_pt / size)
            lines += max(1, math.ceil(text_units(para["text"]) / capacity))
        required = lines * size * RULES["line_spacing"] + len(paragraphs) * size * RULES["paragraph_space_factor"]
        if required <= height_pt:
            return float(size)
    sample = " | ".join(p["text"] for p in paragraphs)[:240]
    raise AdapterError(f"Content cannot fit at >= {minimum}pt; split or tighten deck_plan. Content: {sample}")


def put_text(shape, paragraphs: list[dict], size: float, font_map: dict, *, fallback=False):
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    if fallback:
        tf.margin_left = tf.margin_right = Inches(0.05)
        tf.margin_top = tf.margin_bottom = Inches(0.03)
    for index, item in enumerate(paragraphs):
        paragraph = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        paragraph.level = item.get("level", 0)
        paragraph.line_spacing = RULES["line_spacing"]
        paragraph.space_after = Pt(size * RULES["paragraph_space_factor"])
        set_bullet(paragraph, item.get("bullet", "none"))
        run = paragraph.add_run()
        run.text = item["text"]
        set_run_font(
            run,
            size,
            font_map["roles"]["body"]["resolved"] if not item.get("title") else font_map["roles"]["title"]["resolved"],
            font_map["roles"]["east_asian"]["resolved"],
            bold=item.get("bold", False),
            theme_color=MSO_THEME_COLOR.TEXT_1 if fallback else None,
        )


def remove_shape(shape):
    element = shape._element
    element.getparent().remove(element)


def body_paragraphs(blocks: list[dict]) -> list[dict]:
    paragraphs = []
    for block in blocks:
        kind = block["type"]
        if kind == "figure":
            continue
        if block.get("label"):
            paragraphs.append({"text": block["label"], "bold": True, "bullet": "none"})
        if kind in {"bullets", "numbered"}:
            for text in block.get("items", []):
                paragraphs.append({"text": text, "bullet": kind})
        elif block.get("text"):
            paragraphs.append({"text": block["text"], "bold": kind == "stat" and not block.get("label"), "bullet": "none"})
    return paragraphs


def content_placeholder(layout, used: set, allowed=("BODY", "OBJECT")):
    candidates = [p for p in layout.placeholders if placeholder_type(p) in allowed and p.placeholder_format.idx not in used]
    return sorted(candidates, key=lambda p: (p.left, p.top, p.placeholder_format.idx))[0] if candidates else None


def picture_contain(path: Path, slide, rect: dict, fit: str, caption: str, font_map: dict):
    with Image.open(path) as image:
        source_width, source_height = image.size
    if not source_width or not source_height:
        raise AdapterError(f"Invalid image dimensions: {path}")
    x, y, w, h = [Inches(rect[key]) for key in ("left", "top", "width", "height")]
    source_ratio = source_width / source_height
    target_ratio = rect["width"] / rect["height"]
    crop = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
    if fit == "crop":
        pic = slide.shapes.add_picture(str(path), x, y, w, h)
        if source_ratio > target_ratio:
            crop["left"] = crop["right"] = (1 - target_ratio / source_ratio) / 2
        else:
            crop["top"] = crop["bottom"] = (1 - source_ratio / target_ratio) / 2
        pic.crop_left, pic.crop_right = crop["left"], crop["right"]
        pic.crop_top, pic.crop_bottom = crop["top"], crop["bottom"]
    else:
        scale = min(rect["width"] / source_width, rect["height"] / source_height)
        actual_w, actual_h = source_width * scale, source_height * scale
        x = Inches(rect["left"] + (rect["width"] - actual_w) / 2)
        y = Inches(rect["top"] + (rect["height"] - actual_h) / 2)
        pic = slide.shapes.add_picture(str(path), x, y, Inches(actual_w), Inches(actual_h))
    if caption:
        box = slide.shapes.add_textbox(Inches(rect["left"]), Inches(rect["top"] + rect["height"] + 0.03), Inches(rect["width"]), Inches(0.28))
        put_text(box, [{"text": caption}], 10, font_map, fallback=True)
    return {"path": str(path), "fit": fit, "source_pixels": [source_width, source_height], "crop": crop, "missing": False, "picture_shape": pic.name}


def figure_grid(rect: dict, count: int) -> list[dict]:
    columns = 1 if count == 1 else 2
    rows = math.ceil(count / columns)
    gap = RULES["minimum_gap_inches"]
    cell_w = (rect["width"] - gap * (columns - 1)) / columns
    cell_h = (rect["height"] - gap * (rows - 1)) / rows
    result = []
    for index in range(count):
        col, row = index % columns, index // columns
        result.append({"left": rect["left"] + col * (cell_w + gap), "top": rect["top"] + row * (cell_h + gap), "width": cell_w, "height": cell_h})
    return result


def layout_entry(slide, layout, shape, role: str, inherited=True, geometry_override=False):
    return {
        "role": role,
        "shape": shape.name,
        "layout_used": layout.name,
        "layout_part": str(layout.part.partname),
        "master_part": str(layout.slide_master.part.partname),
        "layout_inherited": slide.slide_layout.part.partname == layout.part.partname,
        "placeholder_inherited": bool(inherited and shape.is_placeholder),
        "placeholder_type": placeholder_type(shape) if shape.is_placeholder else None,
        "placeholder_idx": shape.placeholder_format.idx if shape.is_placeholder else None,
        "geometry_override": geometry_override,
        "bounds": bounds(shape),
    }


def validate_plan(plan: dict, context: dict):
    if plan.get("case_id") != context["case_id"]:
        raise AdapterError("deck_plan case_id does not match case.json")
    slides = plan.get("slides")
    if not isinstance(slides, list) or not slides:
        raise AdapterError("deck_plan requires at least one slide")
    maximum = int(plan.get("max_slides") or RULES["default_max_slides"])
    if len(slides) > maximum:
        raise AdapterError(f"Slide count {len(slides)} exceeds max_slides={maximum}")
    evidence_ids = [item["id"] for item in plan.get("evidence", [])]
    if len(evidence_ids) != len(set(evidence_ids)):
        raise AdapterError("Duplicate evidence id")
    known = set(evidence_ids)
    for index, slide in enumerate(slides, 1):
        if not slide.get("title") or not isinstance(slide.get("blocks"), list):
            raise AdapterError(f"Slide {index} needs title and blocks")
        refs = list(slide.get("evidence_refs", []))
        for block in slide["blocks"]:
            if block.get("type") not in {"text", "bullets", "numbered", "figure", "stat"}:
                raise AdapterError(f"Unsupported block type on slide {index}: {block.get('type')}")
            refs += list(block.get("evidence_refs", []))
        unknown = sorted(set(refs) - known)
        if unknown:
            raise AdapterError(f"Unknown evidence refs on slide {index}: {unknown}")
        if slide.get("kind", "content") not in {"cover", "section", "closing"} and not refs:
            raise AdapterError(f"Evidence-bearing slide {index} needs at least one evidence_ref")
    return maximum


def verify_evidence(plan: dict, context: dict, work: Path) -> dict:
    materials = {m["path"]: m for m in context.get("materials", [])}
    roots = [Path(context["case_dir"]), Path("/input"), work]
    records = []
    cache = {}
    for evidence in plan.get("evidence", []):
        source = resolve_existing(evidence["source"], roots)
        record = dict(evidence)
        record.update({"source_resolved": str(source) if source else None, "source_exists": bool(source), "quote_found": None})
        if source and evidence.get("quote"):
            material = materials.get(str(source), {})
            text_path = Path(material["text_cache"]) if material.get("text_cache") else None
            if text_path is None and source.suffix.lower() in {".txt", ".md", ".csv", ".tsv", ".json"}:
                text_path = source
            if str(text_path) not in cache:
                try:
                    cache[str(text_path)] = text_path.read_text(encoding="utf-8", errors="replace") if text_path and text_path.is_file() else ""
                except OSError:
                    cache[str(text_path)] = ""
            haystack = normalize_text(cache[str(text_path)])
            record["quote_found"] = normalize_text(evidence["quote"]) in haystack
        record["verified"] = bool(source) and record["quote_found"] is not False
        record["referenced_by"] = []
        for slide in plan["slides"]:
            if evidence["id"] in slide.get("evidence_refs", []) or any(evidence["id"] in b.get("evidence_refs", []) for b in slide["blocks"]):
                record["referenced_by"].append(slide["id"])
        records.append(record)
    return {"schema_version": 1, "evidence": records, "all_verified": all(x["verified"] for x in records)}


def command_build(args) -> None:
    work, output = Path(args.work).resolve(), Path(args.output).resolve()
    context = load_json(work / "run_context.json")
    template_spec = load_json(work / "template_spec.json")
    if not template_spec.get("masters"):
        raise AdapterError("template_spec incomplete")
    plan_path = work / "deck_plan.json"
    if not plan_path.is_file():
        raise AdapterError("Author deck_plan.json from source evidence before build")
    plan = load_json(plan_path)
    validate_plan(plan, context)
    template = Path(context["template_path"])
    prs = Presentation(str(template))
    # Delete source slides and their relationships, preserving masters/layouts/theme.
    for slide_id in list(prs.slides._sldIdLst):
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)
    font_map = make_font_map(template_spec["theme"], template)
    slide_records = []
    used_evidence = set()
    for page, slide_plan in enumerate(plan["slides"], 1):
        kind = slide_plan.get("kind") or ("mixed" if any(b["type"] == "figure" for b in slide_plan["blocks"]) else "content")
        layout = choose_layout(prs, template_spec, kind, slide_plan.get("layout"))
        slide = prs.slides.add_slide(layout)
        record = {"page": page, "id": slide_plan["id"], "layout_used": layout.name, "layout_part": str(layout.part.partname), "master_part": str(layout.slide_master.part.partname), "placeholders": [], "figures": [], "text_overflow": False, "font_sizes": {}}
        used_placeholder_ids = set()
        title = slide.shapes.title
        title_fallback = title is None
        if title_fallback:
            title = slide.shapes.add_textbox(Inches(RULES["safe_margin_inches"]), Inches(0.35), prs.slide_width - Inches(2 * RULES["safe_margin_inches"]), Inches(0.85))
        title_paras = [{"text": slide_plan["title"], "title": True, "bold": True}]
        title_size = fitted_size(title_paras, title, RULES["title_ladder_pt"], RULES["minimum_title_pt"])
        put_text(title, title_paras, title_size, font_map, fallback=title_fallback)
        if not title_fallback:
            used_placeholder_ids.add(title.placeholder_format.idx)
        record["placeholders"].append(layout_entry(slide, layout, title, "title", not title_fallback))
        record["font_sizes"]["title"] = title_size
        subtitle_text = slide_plan.get("subtitle", "")
        subtitle = next((p for p in slide.placeholders if placeholder_type(p) == "SUBTITLE"), None)
        if subtitle_text:
            subtitle_fallback = subtitle is None
            if subtitle_fallback:
                subtitle = slide.shapes.add_textbox(Inches(0.75), Inches(2.0), prs.slide_width - Inches(1.5), Inches(0.8))
            paras = [{"text": subtitle_text}]
            size = fitted_size(paras, subtitle, RULES["body_ladder_pt"], RULES["minimum_body_pt"])
            put_text(subtitle, paras, size, font_map, fallback=subtitle_fallback)
            if not subtitle_fallback:
                used_placeholder_ids.add(subtitle.placeholder_format.idx)
            record["placeholders"].append(layout_entry(slide, layout, subtitle, "subtitle", not subtitle_fallback))
            record["font_sizes"]["subtitle"] = size
        body_blocks = [b for b in slide_plan["blocks"] if b["type"] != "figure"]
        figures = [b for b in slide_plan["blocks"] if b["type"] == "figure"]
        paragraphs = body_paragraphs(body_blocks)
        content_shapes = [p for p in slide.placeholders if placeholder_type(p) in {"BODY", "OBJECT", "PICTURE"}]
        content_shapes.sort(key=lambda p: (p.left, p.top, p.placeholder_format.idx))
        body_shape = next((p for p in content_shapes if placeholder_type(p) in {"BODY", "OBJECT"}), None)
        target_shape = next((p for p in content_shapes if body_shape is None or p.placeholder_format.idx != body_shape.placeholder_format.idx), None)
        geometry_override = False
        if figures and paragraphs and body_shape is not None:
            if target_shape is None:
                original = bounds(body_shape)
                gap = RULES["minimum_gap_inches"]
                left_width = (original["width"] - gap) / 2
                body_shape.width = Inches(left_width)
                geometry_override = True
                target_rect = {"left": original["left"] + left_width + gap, "top": original["top"], "width": left_width, "height": max(0.5, original["height"] - 0.35)}
            else:
                target_rect = bounds(target_shape)
                target_rect["height"] = max(0.5, target_rect["height"] - 0.35)
        elif figures:
            target_shape = body_shape or target_shape or (content_shapes[0] if content_shapes else None)
            target_rect = bounds(target_shape) if target_shape is not None else {"left": 0.65, "top": 1.35, "width": prs.slide_width / EMU_PER_INCH - 1.3, "height": prs.slide_height / EMU_PER_INCH - 2.15}
            target_rect["height"] = max(0.5, target_rect["height"] - 0.35)
            body_shape = None
        else:
            target_rect = {}
        if paragraphs:
            body_fallback = body_shape is None
            if body_fallback:
                body_shape = slide.shapes.add_textbox(Inches(0.65), Inches(1.35), prs.slide_width - Inches(1.3), prs.slide_height - Inches(2.15))
            size = fitted_size(paragraphs, body_shape, RULES["body_ladder_pt"], RULES["minimum_body_pt"])
            put_text(body_shape, paragraphs, size, font_map, fallback=body_fallback)
            if not body_fallback:
                used_placeholder_ids.add(body_shape.placeholder_format.idx)
            record["placeholders"].append(layout_entry(slide, layout, body_shape, "body", not body_fallback, geometry_override))
            record["font_sizes"]["body"] = size
        if figures:
            if target_shape is not None:
                record["placeholders"].append({"role": "figure_geometry", "source_placeholder": target_shape.name, "placeholder_type": placeholder_type(target_shape), "geometry_inherited": True, "shape_replaced_by_editable_picture": True})
                remove_shape(target_shape)
            roots = [Path(context["case_dir"]), Path("/input"), work]
            cells = figure_grid(target_rect, len(figures))
            for block, cell in zip(figures, cells):
                path = resolve_existing(block.get("path", ""), roots)
                if path is None:
                    raise AdapterError(f"Figure not found on slide {page}: {block.get('path')}")
                caption = block.get("caption", "")
                cell = dict(cell)
                cell["height"] = max(0.4, cell["height"] - (0.32 if caption else 0))
                fit = block.get("fit", RULES["default_figure_fit"])
                if fit not in RULES["permitted_figure_fits"]:
                    raise AdapterError(f"Unsupported figure fit: {fit}")
                record["figures"].append(picture_contain(path, slide, cell, fit, caption, font_map))
        # Remove unused prompts; latent date/footer/slide-number placeholders are handled separately.
        for shape in list(slide.placeholders):
            kind_name = placeholder_type(shape)
            if kind_name in LATENT_TYPES or shape.placeholder_format.idx in used_placeholder_ids:
                continue
            if kind_name not in {"TITLE", "CENTER_TITLE"} and not (hasattr(shape, "text") and shape.text.strip()):
                remove_shape(shape)
        footer_text = plan.get("footer") or plan.get("title") or context["case_id"]
        if footer_text:
            footer = slide.shapes.add_textbox(Inches(0.55), prs.slide_height - Inches(0.35), prs.slide_width - Inches(1.55), Inches(0.22))
            put_text(footer, [{"text": footer_text}], 9, font_map, fallback=True)
            record["footer"] = "fallback_textbox"
        if plan.get("show_page_numbers", True):
            number = slide.shapes.add_textbox(prs.slide_width - Inches(0.85), prs.slide_height - Inches(0.35), Inches(0.3), Inches(0.22))
            put_text(number, [{"text": str(page)}], 9, font_map, fallback=True)
            record["page_number"] = "editable_textbox"
        notes = slide_plan.get("speaker_notes", "")
        refs = list(slide_plan.get("evidence_refs", []))
        used_evidence.update(refs)
        if notes or refs:
            try:
                slide.notes_slide.notes_text_frame.text = notes + ("\nEvidence: " + ", ".join(refs) if refs else "")
            except (AttributeError, NotImplementedError):
                record.setdefault("warnings", []).append("Speaker notes API unavailable; evidence remains in evidence_map.json")
        record["placeholder_inherited"] = any(x.get("placeholder_inherited") for x in record["placeholders"])
        slide_records.append(record)
    output.mkdir(parents=True, exist_ok=True)
    pptx_path = output / f"{context['case_id']}.pptx"
    prs.save(str(pptx_path))
    reopened = Presentation(str(pptx_path))
    if len(reopened.slides) != len(plan["slides"]):
        raise AdapterError("Saved PPTX slide count mismatch")
    font_map = make_font_map(template_spec["theme"], template, pptx_path)
    write_json(output / "template_spec.json", template_spec)
    write_json(output / "deck_plan.json", plan)
    write_json(output / "content_layout_map.json", {"case_id": context["case_id"], "slides": slide_records, "template_slides_removed": template_spec["template_slide_count"], "source_slides_replaced": True})
    write_json(output / "font_map.json", font_map)
    evidence_map = verify_evidence(plan, context, work)
    write_json(output / "evidence_map.json", evidence_map)
    write_json(work / "result.partial.json", {"case_id": context["case_id"], "status": "built", "pptx": str(pptx_path), "uncertainty": plan.get("uncertainty", [])})
    print(json.dumps({"pptx": str(pptx_path), "slides": len(reopened.slides), "evidence_all_verified": evidence_map["all_verified"], "next": "export"}, ensure_ascii=False))


def pdf_page_count(pdf: Path) -> int:
    proc = run_command(["pdfinfo", str(pdf)])
    if proc.returncode == 0:
        match = re.search(r"^Pages:\s+(\d+)", proc.stdout, re.M)
        if match:
            return int(match.group(1))
    proc = run_command(["pdftotext", str(pdf), "-"])
    if proc.returncode != 0:
        raise AdapterError("Cannot determine PDF page count")
    return max(1, len(proc.stdout.split("\f")) - 1)


def command_export(args) -> None:
    work, output = Path(args.work).resolve(), Path(args.output).resolve()
    context = load_json(work / "run_context.json")
    case_id = context["case_id"]
    pptx_path, pdf_path = output / f"{case_id}.pptx", output / f"{case_id}.pdf"
    if not pptx_path.is_file():
        raise AdapterError("Build the PPTX before export")
    profile = work / "libreoffice-profile"
    profile.mkdir(parents=True, exist_ok=True)
    log_path = work / "export.log"
    command = ["soffice", f"-env:UserInstallation={profile.as_uri()}", "--headless", "--convert-to", "pdf:impress_pdf_Export", "--outdir", str(output), str(pptx_path)]
    proc = run_command(command, timeout=int(args.timeout))
    log_path.write_text("COMMAND: " + " ".join(command[:-1] + ["<case.pptx>"]) + "\nSTDOUT:\n" + proc.stdout + "\nSTDERR:\n" + proc.stderr, encoding="utf-8")
    if proc.returncode != 0 or not pdf_path.is_file():
        raise AdapterError(f"LibreOffice export failed; see {log_path}. Use an office-compatible renderer, not an HTML substitute")
    count = pdf_page_count(pdf_path)
    prs = Presentation(str(pptx_path))
    if count != len(prs.slides):
        raise AdapterError(f"PDF/PPTX page count mismatch: {count} vs {len(prs.slides)}")
    pages_dir = output / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    for old in pages_dir.glob(f"{case_id}-*.png"):
        old.unlink()
    prefix = pages_dir / case_id
    proc = run_command(["pdftoppm", "-png", "-r", str(args.dpi), str(pdf_path), str(prefix)], timeout=int(args.timeout))
    if proc.returncode != 0:
        raise AdapterError("PDF rasterization failed: " + proc.stderr[:1000])
    generated = sorted(pages_dir.glob(f"{case_id}-*.png"), key=lambda p: int(re.search(r"-(\d+)\.png$", p.name).group(1)))
    if len(generated) != count:
        raise AdapterError("PNG/PDF page count mismatch")
    page_paths = []
    for index, source in enumerate(generated, 1):
        target = pages_dir / f"{case_id}-{index:03d}.png"
        if source != target:
            source.replace(target)
        page_paths.append(target)
    layout_map = load_json(output / "content_layout_map.json")
    font_map = load_json(output / "font_map.json")
    substituted = [{"role": role, "requested": f["requested"], "resolved": f["resolved"]} for role, f in font_map["roles"].items() if f.get("substituted")]
    page_records = []
    for index, (slide, png, mapped) in enumerate(zip(prs.slides, page_paths, layout_map["slides"]), 1):
        proc = run_command(["pdftotext", "-f", str(index), "-l", str(index), str(pdf_path), "-"])
        if proc.returncode != 0:
            raise AdapterError(f"Cannot extract rendered text from page {index}")
        rendered = normalize_text(proc.stdout)
        expected = [line.strip() for shape in slide.shapes if hasattr(shape, "text_frame") and shape.has_text_frame for line in shape.text.splitlines() if line.strip()]
        found = [text for text in expected if normalize_text(text) in rendered]
        coverage = len(found) / len(expected) if expected else 1.0
        pictures = [shape for shape in slide.shapes if shape.shape_type == MSO_SHAPE_TYPE.PICTURE]
        image_missing = len(pictures) < len(mapped.get("figures", [])) or any(f.get("missing") for f in mapped.get("figures", []))
        auto_check = coverage >= float(args.text_coverage) and not image_missing and not mapped.get("text_overflow", False) and png.stat().st_size > 1000
        page_records.append({
            "page": index,
            "png": str(png),
            "layout_used": mapped["layout_used"],
            "placeholder_inherited": mapped.get("placeholder_inherited", False),
            "text_overflow": mapped.get("text_overflow", False),
            "font_substitution": substituted,
            "image_missing": bool(image_missing),
            "pptx_pdf_diff": {"method": "saved PPTX -> LibreOffice PDF -> per-page PNG and PDF text comparison", "text_coverage": round(coverage, 4), "expected_text_shapes": len(expected), "matched_text_shapes": len(found), "pixel_diff": None, "visual_match": None},
            "auto_check": bool(auto_check),
            "check": False,
            "visual_review": "pending",
        })
    result = {"case_id": case_id, "pptx": str(pptx_path), "pdf": str(pdf_path), "page_count": count, "export_command_log": str(log_path), "pages": page_records, "all_auto_checks_pass": all(p["auto_check"] for p in page_records), "all_pages_pass": False, "status": "pending_visual_review", "limitation": "Pixel diff is not claimed between independent renderers; an agent must inspect every PNG and compare it with the saved PPTX before finalization."}
    write_json(output / "export_check.json", result)
    write_json(work / "result.partial.json", {"case_id": case_id, "status": "exported_pending_visual_review", "pptx": str(pptx_path), "pdf": str(pdf_path), "pages_dir": str(pages_dir), "uncertainty": ["Final result.json is gated on work/visual_review.json"]})
    print(json.dumps({"pdf": str(pdf_path), "pages": len(page_paths), "all_auto_checks_pass": result["all_auto_checks_pass"], "next": str(work / "visual_review.json")}, ensure_ascii=False))


def contract_fields(contract) -> list[str]:
    if isinstance(contract, list):
        return [x if isinstance(x, str) else x.get("name", "") for x in contract]
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"])
        if isinstance(contract.get("required"), list) and all(isinstance(x, str) for x in contract["required"]):
            return list(contract["required"])
        if isinstance(contract.get("fields"), list):
            return contract_fields(contract["fields"])
        if isinstance(contract.get("fields"), dict):
            return list(contract["fields"])
        return [key for key in contract if key not in {"description", "version", "type", "required"}]
    return []


def expand_result_value(value, aliases: dict):
    if isinstance(value, str):
        return aliases.get(value, value.format_map(_SafeFormat(aliases)))
    if isinstance(value, list):
        return [expand_result_value(x, aliases) for x in value]
    if isinstance(value, dict):
        return {k: expand_result_value(v, aliases) for k, v in value.items()}
    return value


class _SafeFormat(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def command_finalize(args) -> None:
    work, output = Path(args.work).resolve(), Path(args.output).resolve()
    context = load_json(work / "run_context.json")
    plan = load_json(work / "deck_plan.json")
    export = load_json(output / "export_check.json")
    review_path = work / "visual_review.json"
    if not review_path.is_file():
        raise AdapterError("Final gate: visually inspect every page and write work/visual_review.json")
    review = load_json(review_path)
    reviews = {int(p["page"]): p for p in review.get("pages", [])}
    for page in export["pages"]:
        seen = reviews.get(page["page"])
        valid = bool(seen and seen.get("checked") is True and seen.get("pptx_pdf_match") is True and all(item.get("resolved") is True for item in seen.get("issues", [])))
        page["visual_review"] = "pass" if valid else "failed_or_missing"
        page["pptx_pdf_diff"]["visual_match"] = valid
        page["check"] = bool(page["auto_check"] and valid)
    export["all_pages_pass"] = all(p["check"] for p in export["pages"])
    export["status"] = "pass" if export["all_pages_pass"] else "failed"
    write_json(output / "export_check.json", export)
    if not export["all_pages_pass"]:
        raise AdapterError("Export or visual checks failed; result.json was not written")
    font_map = load_json(output / "font_map.json")
    if plan.get("font_embedding_required") and not font_map["embedding"].get("all_used_roles_embedded", False):
        raise AdapterError("case requires font embedding, but actual embedded typefaces do not cover all used roles; result.json was not written")
    evidence = load_json(output / "evidence_map.json")
    layout_map = load_json(output / "content_layout_map.json")
    page_paths = [p["png"] for p in export["pages"]]
    aliases = {
        "case_id": context["case_id"],
        "pptx": str(output / f"{context['case_id']}.pptx"),
        "pdf": str(output / f"{context['case_id']}.pdf"),
        "pages_dir": str(output / "pages"),
        "page_count": export["page_count"],
    }
    sources = [{"path": m["path"], "sha256": m["sha256"], "role": m["role"]} for m in context.get("materials", [])]
    uncertainty = list(plan.get("uncertainty", []))
    if not evidence["all_verified"]:
        uncertainty.append("One or more evidence quotes could not be verified against extracted source text")
    if any(f.get("discovery") != "fc-match" for f in font_map["roles"].values()):
        uncertainty.append("Font discovery was unavailable or incomplete; inspect actual substitutions in font_map.json")
    fallbacks = [{"page": p["page"], "role": ph.get("role"), "bounds": ph.get("bounds")} for p in layout_map["slides"] for ph in p["placeholders"] if ph.get("placeholder_inherited") is False or ph.get("geometry_override")]
    result = {
        "case_id": context["case_id"],
        "status": "complete",
        "sources": sources,
        "uncertainty": uncertainty,
        "artifacts": {"pptx": aliases["pptx"], "pdf": aliases["pdf"], "pages": page_paths, "template_spec": str(output / "template_spec.json"), "deck_plan": str(output / "deck_plan.json"), "content_layout_map": str(output / "content_layout_map.json"), "font_map": str(output / "font_map.json"), "evidence_map": str(output / "evidence_map.json"), "export_check": str(output / "export_check.json")},
        "change_log": [{"type": "template_slides_removed_master_preserved", "count": layout_map["template_slides_removed"]}, {"type": "layout_or_geometry_fallbacks", "items": fallbacks}, {"type": "font_substitutions", "items": [{"role": role, "requested": f["requested"], "resolved": f["resolved"]} for role, f in font_map["roles"].items() if f.get("substituted")]}],
        "reproducibility": {"template_spec_sha256": canonical_hash(load_json(output / "template_spec.json")), "deck_plan_sha256": canonical_hash(plan), "template_file_sha256": file_hash(Path(context["template_path"])), "pipeline": ["prepare", "agent-authored evidence-bound deck_plan", "build", "export", "per-page visual_review", "finalize"]},
    }
    fields = contract_fields(context.get("output_contract", {}))
    for key, value in plan.get("result_fields", {}).items():
        result[key] = expand_result_value(value, aliases)
    for field in fields:
        if field in result:
            continue
        lowered = field.casefold()
        if "pptx" in lowered or lowered in {"presentation", "presentation_path"}:
            result[field] = aliases["pptx"]
        elif "pdf" in lowered:
            result[field] = aliases["pdf"]
        elif lowered in {"page_count", "slide_count"}:
            result[field] = aliases["page_count"]
        else:
            result[field] = None
    missing = [field for field in fields if result.get(field) is None]
    if missing:
        result["status"] = "partial"
        result["uncertainty"].append("output_contract fields need explicit evidence-backed result_fields: " + ", ".join(missing))
    result["result_contract_fields"] = fields
    write_json(output / "result.json", result)
    print(json.dumps({"result": str(output / "result.json"), "status": result["status"], "output_contract_fields": fields, "missing_fields": missing}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare", help="Resolve case, cache materials and inspect template")
    prepare.add_argument("--case", default="/input/case.json")
    prepare.add_argument("--task", default="/input/task.md")
    prepare.set_defaults(func=command_prepare)
    build = sub.add_parser("build", help="Apply deck_plan to real template layouts")
    build.set_defaults(func=command_build)
    export = sub.add_parser("export", help="Export PDF/PNG and run automatic per-page checks")
    export.add_argument("--dpi", type=int, default=120)
    export.add_argument("--timeout", type=int, default=120)
    export.add_argument("--text-coverage", type=float, default=0.85)
    export.set_defaults(func=command_export)
    finalize = sub.add_parser("finalize", help="Apply visual gate and output_contract, then write result.json")
    finalize.set_defaults(func=command_finalize)
    args = parser.parse_args()
    try:
        args.func(args)
    except (AdapterError, KeyError, ValueError, OSError, zipfile.BadZipFile) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
