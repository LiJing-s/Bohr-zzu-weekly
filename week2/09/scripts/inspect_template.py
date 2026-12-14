#!/usr/bin/env python3
"""Inspect the real master/layout/theme structure of a PPTX or POTX template.

The public :func:`inspect_template` function returns a JSON-serializable dict and
can optionally write it as deterministic UTF-8 JSON.  The command-line interface
writes the same JSON to stdout, or to the path supplied with ``--out``.

Only python-pptx, its lxml dependency, and the Python standard library are used.
No timestamps or environment-dependent values are included in the output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

import pptx
from lxml import etree
from pptx import Presentation
from pptx.dml.color import ColorFormat
from pptx.enum.dml import MSO_COLOR_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn


SCHEMA_VERSION = "1.0"
EMU_PER_INCH = 914400
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_A = {"a": _A_NS}
_COLOR_SCHEME_ORDER = (
    "dk1",
    "lt1",
    "dk2",
    "lt2",
    "accent1",
    "accent2",
    "accent3",
    "accent4",
    "accent5",
    "accent6",
    "hlink",
    "folHlink",
)
_CLR_MAP_ORDER = (
    "bg1",
    "tx1",
    "bg2",
    "tx2",
    "accent1",
    "accent2",
    "accent3",
    "accent4",
    "accent5",
    "accent6",
    "hlink",
    "folHlink",
)


class TemplateInspectionError(RuntimeError):
    """Raised when a template cannot be read or inspected reliably."""


def _inches(value_emu: int | None) -> float | None:
    """Convert EMU to inches with stable, human-readable precision."""

    if value_emu is None:
        return None
    value = round(int(value_emu) / EMU_PER_INCH, 6)
    return 0.0 if value == 0 else value


def _enum_name(value: Any) -> str | None:
    """Return a stable enum name rather than a version-specific repr."""

    if value is None:
        return None
    name = getattr(value, "name", None)
    return str(name) if name is not None else str(value)


def _json_scalar(value: Any) -> Any:
    """Convert simple python-pptx values to JSON-safe values."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    enum = getattr(value, "name", None)
    if enum is not None:
        return str(enum)
    return str(value)


def _partname(part: Any) -> str:
    return str(part.partname)


def _color_summary(color: ColorFormat) -> dict[str, Any] | None:
    """Summarize direct color formatting without asking for inapplicable values."""

    color_type = color.type
    if color_type is None:
        return None

    result: dict[str, Any] = {"type": _enum_name(color_type)}
    if color_type == MSO_COLOR_TYPE.RGB:
        rgb = color.rgb
        result["rgb"] = str(rgb) if rgb is not None else None
        result["brightness"] = color.brightness
    elif color_type == MSO_COLOR_TYPE.SCHEME:
        result["theme_color"] = _enum_name(color.theme_color)
        result["brightness"] = color.brightness

    # Other color types (for example preset colors) do not expose brightness or
    # RGB/theme accessors in python-pptx; their type is still faithfully recorded.
    return result


def _font_summary(font: Any) -> dict[str, Any]:
    size = font.size
    return {
        "name": font.name,
        "size_pt": float(size.pt) if size is not None else None,
        "bold": font.bold,
        "italic": font.italic,
        "underline": _json_scalar(font.underline),
        "color": _color_summary(font.color),
    }


def _spacing_summary(value: Any, *, line_spacing: bool = False) -> Any:
    if value is None:
        return None
    if line_spacing and isinstance(value, float):
        return {"kind": "multiple", "value": value}
    try:
        return {"kind": "points", "value": float(value.pt)}
    except (AttributeError, TypeError, ValueError):
        # This fallback also handles numeric multiples returned by older
        # python-pptx versions while remaining deterministic.
        if line_spacing and isinstance(value, (int, float)):
            return {"kind": "multiple", "value": float(value)}
        return {"kind": "unknown", "value": str(value)}


def _paragraph_summary(paragraph: Any, index: int) -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    for run_index, run in enumerate(paragraph.runs):
        runs.append(
            {
                "index": run_index,
                "text_length": len(run.text),
                "font": _font_summary(run.font),
            }
        )

    return {
        "index": index,
        "level": int(paragraph.level),
        "alignment": _enum_name(paragraph.alignment),
        "line_spacing": _spacing_summary(
            paragraph.line_spacing, line_spacing=True
        ),
        "space_before": _spacing_summary(paragraph.space_before),
        "space_after": _spacing_summary(paragraph.space_after),
        "font": _font_summary(paragraph.font),
        "runs": runs,
    }


def _empty_text_style() -> dict[str, Any]:
    return {
        "margins_emu": {"left": None, "right": None, "top": None, "bottom": None},
        "margins_inches": {
            "left": None,
            "right": None,
            "top": None,
            "bottom": None,
        },
        "vertical_anchor": None,
        "word_wrap": None,
        "auto_size": None,
        "paragraphs": [],
    }


def _text_style_summary(shape: Any, context: str, warnings: set[str]) -> dict[str, Any] | None:
    """Return direct text-frame, paragraph, default-font, and run formatting."""

    if not shape.has_text_frame:
        return None

    try:
        text_frame = shape.text_frame
        margins_emu = {
            "left": int(text_frame.margin_left),
            "right": int(text_frame.margin_right),
            "top": int(text_frame.margin_top),
            "bottom": int(text_frame.margin_bottom),
        }
        result = {
            "margins_emu": margins_emu,
            "margins_inches": {
                key: _inches(value) for key, value in margins_emu.items()
            },
            "vertical_anchor": _enum_name(text_frame.vertical_anchor),
            "word_wrap": text_frame.word_wrap,
            "auto_size": _enum_name(text_frame.auto_size),
            "paragraphs": [
                _paragraph_summary(paragraph, index)
                for index, paragraph in enumerate(text_frame.paragraphs)
            ],
        }
        return result
    except Exception as exc:
        warnings.add(f"{context}: unable to read complete text style: {exc}")
        # Preserve shape inventory even when a non-conforming text body cannot
        # be interpreted by python-pptx.
        return _empty_text_style()


def _bounds(shape: Any, context: str, warnings: set[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        values = {
            "left": int(shape.left) if shape.left is not None else None,
            "top": int(shape.top) if shape.top is not None else None,
            "width": int(shape.width) if shape.width is not None else None,
            "height": int(shape.height) if shape.height is not None else None,
        }
    except Exception as exc:
        warnings.add(f"{context}: unable to read shape bounds: {exc}")
        values = {"left": None, "top": None, "width": None, "height": None}
    return values, {key: _inches(value) for key, value in values.items()}


def _shape_summary(shape: Any, z_index: int, context: str, warnings: set[str]) -> dict[str, Any]:
    """Describe one shape; placeholder type/idx are taken from its real p:ph."""

    shape_context = f"{context}/shape[{z_index}]"
    is_placeholder = bool(shape.is_placeholder)
    placeholder_idx: int | None = None
    placeholder_type: str | None = None
    if is_placeholder:
        try:
            placeholder_idx = int(shape.placeholder_format.idx)
            placeholder_type = _enum_name(shape.placeholder_format.type)
        except Exception as exc:
            warnings.add(f"{shape_context}: unable to read placeholder metadata: {exc}")

    shape_type = _enum_name(shape.shape_type)
    bounds_emu, bounds_inches = _bounds(shape, shape_context, warnings)
    try:
        has_text_frame = bool(shape.has_text_frame)
    except Exception as exc:
        warnings.add(f"{shape_context}: unable to determine text-frame presence: {exc}")
        has_text_frame = False

    return {
        "index": z_index,
        "shape_id": int(shape.shape_id),
        "idx": placeholder_idx,
        "type": placeholder_type if is_placeholder else shape_type,
        "shape_type": shape_type,
        "placeholder_type": placeholder_type,
        "is_placeholder": is_placeholder,
        "name": str(shape.name),
        "bounds_emu": bounds_emu,
        "bounds_inches": bounds_inches,
        "has_text_frame": has_text_frame,
        "text_style": _text_style_summary(shape, shape_context, warnings)
        if has_text_frame
        else None,
    }


def _shape_inventory(container: Any, context: str, warnings: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    shapes = [
        _shape_summary(shape, index, context, warnings)
        for index, shape in enumerate(container.shapes)
    ]
    placeholders = [shape for shape in shapes if shape["is_placeholder"]]
    placeholders.sort(
        key=lambda shape: (
            shape["idx"] is None,
            shape["idx"] if shape["idx"] is not None else -1,
            shape["index"],
        )
    )
    return shapes, placeholders


def _xml_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "on"}:
        return True
    if normalized in {"0", "false", "off"}:
        return False
    return default


def _typeface(font_group: Any, tag: str) -> str | None:
    element = font_group.find(f"a:{tag}", namespaces=_A)
    return element.get("typeface") if element is not None else None


def _supplemental_fonts(font_group: Any) -> list[dict[str, str | None]]:
    fonts = []
    for element in font_group.findall("a:font", namespaces=_A):
        fonts.append({"script": element.get("script"), "typeface": element.get("typeface")})
    fonts.sort(key=lambda font: (font["script"] or "", font["typeface"] or ""))
    return fonts


def _font_group(font_scheme: Any, tag: str, warnings: set[str], theme_context: str) -> dict[str, Any]:
    font_group = font_scheme.find(f"a:{tag}", namespaces=_A)
    if font_group is None:
        warnings.add(f"{theme_context}: missing a:{tag} in the theme font scheme")
        return {"latin": None, "ea": None, "cs": None, "supplemental_fonts": []}
    return {
        "latin": _typeface(font_group, "latin"),
        "ea": _typeface(font_group, "ea"),
        "cs": _typeface(font_group, "cs"),
        "supplemental_fonts": _supplemental_fonts(font_group),
    }


def _color_value(color_element: Any) -> dict[str, Any]:
    value_elements = list(color_element)
    if not value_elements:
        return {"type": None, "value": None, "transforms": []}

    value_element = value_elements[0]
    value_type = etree.QName(value_element).localname
    result: dict[str, Any] = {
        "type": value_type,
        "value": value_element.get("val"),
    }
    if value_element.get("lastClr") is not None:
        result["last_clr"] = value_element.get("lastClr")

    transforms = []
    for transform in value_element:
        item: dict[str, Any] = {"name": etree.QName(transform).localname}
        for key, value in sorted(transform.attrib.items()):
            item[key] = value
        transforms.append(item)
    result["transforms"] = transforms
    return result


def _color_scheme(theme_elements: Any, warnings: set[str], theme_context: str) -> dict[str, Any]:
    color_scheme = theme_elements.find("a:clrScheme", namespaces=_A)
    if color_scheme is None:
        warnings.add(f"{theme_context}: missing a:clrScheme")
        return {"name": None, "colors": {}}

    colors: dict[str, Any] = {}
    for name in _COLOR_SCHEME_ORDER:
        element = color_scheme.find(f"a:{name}", namespaces=_A)
        if element is not None:
            colors[name] = _color_value(element)

    # Preserve non-standard scheme entries as well; standard entries above are
    # explicitly enumerated to make accidental omissions visible.
    for element in color_scheme:
        name = etree.QName(element).localname
        if name not in colors:
            colors[name] = _color_value(element)

    missing = [name for name in _COLOR_SCHEME_ORDER if name not in colors]
    if missing:
        warnings.add(
            f"{theme_context}: color scheme lacks entries: {', '.join(missing)}"
        )
    return {"name": color_scheme.get("name"), "colors": colors}


def _master_clr_map(master: Any) -> dict[str, str | None]:
    clr_map = master.element.find(qn("p:clrMap"))
    if clr_map is None:
        return {name: None for name in _CLR_MAP_ORDER}
    result = {name: clr_map.get(name) for name in _CLR_MAP_ORDER}
    for key, value in clr_map.attrib.items():
        if key not in result:
            result[key] = value
    return result


def _theme_relationship(master: Any, master_index: int) -> Any | None:
    relationships = [
        relationship
        for relationship in master.part.rels.values()
        if relationship.reltype == RT.THEME and not relationship.is_external
    ]
    relationships.sort(key=lambda relationship: relationship.rId)
    if not relationships:
        return None
    if len(relationships) > 1:
        ids = ", ".join(relationship.rId for relationship in relationships)
        raise TemplateInspectionError(
            f"Master {master_index} has multiple internal theme relationships ({ids}); "
            "the theme is ambiguous"
        )
    return relationships[0]


def _theme_for_master(master: Any, master_index: int, warnings: set[str]) -> dict[str, Any]:
    """Resolve theme through this master's relationship, never by filename."""

    relationship = _theme_relationship(master, master_index)
    base: dict[str, Any] = {
        "master_index": master_index,
        "relationship_id": relationship.rId if relationship is not None else None,
        "partname": None,
        "name": None,
        "font_scheme_name": None,
        "major": {"latin": None, "ea": None, "cs": None, "supplemental_fonts": []},
        "minor": {"latin": None, "ea": None, "cs": None, "supplemental_fonts": []},
        "color_scheme": {"name": None, "colors": {}},
        "clrMap": _master_clr_map(master),
    }
    if relationship is None:
        warnings.add(f"Master {master_index}: no internal theme relationship found")
        return base

    try:
        theme_part = relationship.target_part
        partname = _partname(theme_part)
        base["partname"] = partname
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        root = etree.fromstring(theme_part.blob, parser=parser)
    except Exception as exc:
        raise TemplateInspectionError(
            f"Unable to read theme related to master {master_index}: {exc}"
        ) from exc

    theme_context = f"Master {master_index} theme {partname}"
    if etree.QName(root).localname != "theme" or etree.QName(root).namespace != _A_NS:
        raise TemplateInspectionError(
            f"{theme_context}: relationship target is not a DrawingML theme"
        )
    base["name"] = root.get("name")

    theme_elements = root.find("a:themeElements", namespaces=_A)
    if theme_elements is None:
        warnings.add(f"{theme_context}: missing a:themeElements")
        return base

    font_scheme = theme_elements.find("a:fontScheme", namespaces=_A)
    if font_scheme is None:
        warnings.add(f"{theme_context}: missing a:fontScheme")
    else:
        base["font_scheme_name"] = font_scheme.get("name")
        base["major"] = _font_group(font_scheme, "majorFont", warnings, theme_context)
        base["minor"] = _font_group(font_scheme, "minorFont", warnings, theme_context)

    base["color_scheme"] = _color_scheme(theme_elements, warnings, theme_context)
    return base


def _build_spec(prs: Any, template_path: Path, digest: str) -> dict[str, Any]:
    warnings: set[str] = set()
    masters: list[dict[str, Any]] = []
    layouts: list[dict[str, Any]] = []
    layout_indices_by_partname: dict[str, int] = {}

    slide_masters = list(prs.slide_masters)
    if not slide_masters:
        raise TemplateInspectionError("Template contains no slide masters")

    for master_index, master in enumerate(slide_masters):
        master_partname = _partname(master.part)
        context = f"master[{master_index}] ({master_partname})"
        master_shapes, master_placeholders = _shape_inventory(master, context, warnings)
        layout_indices: list[int] = []

        for layout in master.slide_layouts:
            layout_partname = _partname(layout.part)
            existing_index = layout_indices_by_partname.get(layout_partname)
            if existing_index is not None:
                layout_indices.append(existing_index)
                warnings.add(
                    f"Layout {layout_partname} is related more than once; reusing index "
                    f"{existing_index}"
                )
                continue

            layout_index = len(layouts)
            layout_indices_by_partname[layout_partname] = layout_index
            layout_indices.append(layout_index)
            layout_context = f"layout[{layout_index}] ({layout_partname})"
            layout_shapes, layout_placeholders = _shape_inventory(
                layout, layout_context, warnings
            )
            layouts.append(
                {
                    "index": layout_index,
                    "name": str(layout.name),
                    "partname": layout_partname,
                    "master_index": master_index,
                    "matching_name": layout.element.get("matchingName"),
                    "show_master_shapes": _xml_bool(
                        layout.element.get("showMasterSp"), True
                    ),
                    "placeholders": layout_placeholders,
                    "shapes": layout_shapes,
                }
            )

        masters.append(
            {
                "index": master_index,
                "name": str(master.name),
                "partname": master_partname,
                "shapes": master_shapes,
                "placeholders": master_placeholders,
                "layouts": layout_indices,
                "theme_index": master_index,
            }
        )

    themes = [
        _theme_for_master(master, master_index, warnings)
        for master_index, master in enumerate(slide_masters)
    ]

    width = int(prs.slide_width)
    height = int(prs.slide_height)
    return {
        "schema_version": SCHEMA_VERSION,
        "template_path": str(template_path),
        "template_sha256": digest,
        "slide_width_emu": width,
        "slide_height_emu": height,
        "slide_width_inches": _inches(width),
        "slide_height_inches": _inches(height),
        "masters": masters,
        "layouts": layouts,
        "theme": themes,
        "existing_slide_count": len(prs.slides),
        "extraction": {
            "library": "python-pptx",
            "library_version": str(pptx.__version__),
            "warnings": sorted(warnings),
        },
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise TemplateInspectionError(f"Unable to read template '{path}': {exc}") from exc
    return digest.hexdigest()


def _json_text(spec: dict[str, Any]) -> str:
    return json.dumps(
        spec,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
    ) + "\n"


def inspect_template(
    template_path: str | os.PathLike[str],
    output_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Inspect *template_path* and optionally write deterministic JSON.

    Args:
        template_path: Existing PPTX/POTX file to parse.
        output_path: Optional JSON destination.  No file is written when omitted.

    Returns:
        A JSON-serializable dictionary describing real package relationships.

    Raises:
        TemplateInspectionError: If the input cannot be read/parsed, its theme
            relationships are invalid, or the requested output cannot be written.
    """

    try:
        path = Path(template_path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise TemplateInspectionError(
            f"Template path cannot be resolved: {template_path!r}: {exc}"
        ) from exc
    if not path.is_file():
        raise TemplateInspectionError(f"Template is not a regular file: '{path}'")

    digest = _sha256(path)
    try:
        prs = Presentation(str(path))
        spec = _build_spec(prs, path, digest)
        serialized = _json_text(spec)
    except TemplateInspectionError:
        raise
    except Exception as exc:
        raise TemplateInspectionError(
            f"Unable to inspect template '{path}': {exc}"
        ) from exc

    if output_path is not None:
        destination = Path(output_path).expanduser()
        try:
            with destination.open("w", encoding="utf-8", newline="\n") as stream:
                stream.write(serialized)
        except (OSError, UnicodeError) as exc:
            raise TemplateInspectionError(
                f"Unable to write template specification '{destination}': {exc}"
            ) from exc

    return spec


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Inspect PPTX/POTX masters, layouts, placeholders, and related themes; "
            "emit deterministic JSON."
        )
    )
    parser.add_argument("template", help="path to the PPTX or POTX template")
    parser.add_argument(
        "--out",
        metavar="TEMPLATE_SPEC_JSON",
        help="write JSON to this path instead of stdout",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _argument_parser().parse_args(argv)
    try:
        if args.out:
            inspect_template(args.template, args.out)
        else:
            spec = inspect_template(args.template)
            sys.stdout.write(_json_text(spec))
    except TemplateInspectionError as exc:
        print(f"inspect_template.py: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
