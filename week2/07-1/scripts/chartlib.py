#!/usr/bin/env python3
"""Native, editable PowerPoint charts bound to explicit CSV/JSON values.

No bitmap digitization or scientific inference is performed. The supported
category charts (line/column/bar) retain categories, series names and numeric
values in both chart caches and the embedded workbook.
"""
from __future__ import annotations

import csv
import io
import json
import math
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Emu, Pt

from decklib import DeckInputError, canonical_hash, sha256_bytes, sha256_file

CHART_TYPES = {
    "line": XL_CHART_TYPE.LINE,
    "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "bar": XL_CHART_TYPE.BAR_CLUSTERED,
}


def _number(value, context):
    if isinstance(value, bool) or value is None:
        raise DeckInputError(f"{context}: expected a finite numeric value, got {value!r}")
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise DeckInputError(f"{context}: expected a finite numeric value, got {value!r}") from exc
    if not math.isfinite(number):
        raise DeckInputError(f"{context}: NaN/Infinity is not allowed")
    return number


def validate_binding(binding, require_files=True):
    errors = []
    if not isinstance(binding, dict):
        return ["data_binding must be an object"]
    for field in ("source_ref", "values_path", "redraw_script", "chart_type", "x_field", "series", "title"):
        if field not in binding:
            errors.append(f"data_binding.{field} is required")
    for field in ("source_ref", "values_path", "redraw_script", "x_field"):
        if not str(binding.get(field, "")).strip():
            errors.append(f"data_binding.{field} cannot be empty")
    if binding.get("chart_type") not in CHART_TYPES:
        errors.append(f"data_binding.chart_type must be one of {sorted(CHART_TYPES)}")
    series = binding.get("series")
    if not isinstance(series, list) or not series:
        errors.append("data_binding.series must be a non-empty array")
    else:
        if len(series) > 26:
            errors.append("data_binding.series supports at most 26 series for workbook cell verification")
        names = set()
        for index, item in enumerate(series, 1):
            if not isinstance(item, dict):
                errors.append(f"data_binding.series[{index}] must be an object")
                continue
            name = str(item.get("name", "")).strip()
            field = str(item.get("field") or item.get("y_field") or "").strip()
            if not name or not field:
                errors.append(f"data_binding.series[{index}] needs non-empty name and field")
            if name in names:
                errors.append(f"data_binding.series has duplicate name {name!r}")
            names.add(name)
    for field in ("values_path", "redraw_script"):
        value = binding.get(field)
        if value and require_files and not Path(value).is_file():
            errors.append(f"data_binding.{field} does not exist: {value}")
    if not str(binding.get("x_axis_title", "")).strip():
        errors.append("data_binding.x_axis_title is required; include units where applicable")
    if not str(binding.get("y_axis_title", "")).strip():
        errors.append("data_binding.y_axis_title is required; include units where applicable")
    return errors


def _records(path):
    path = Path(path)
    if path.suffix.casefold() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise DeckInputError(f"values CSV has no header: {path}")
            records = list(reader)
    elif path.suffix.casefold() == ".json":
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        records = value.get("records") if isinstance(value, dict) else value
    else:
        raise DeckInputError(f"values_path must be CSV or JSON: {path}")
    if not isinstance(records, list) or not records:
        raise DeckInputError(f"values file contains no records: {path}")
    if any(not isinstance(item, dict) for item in records):
        raise DeckInputError("every values record must be an object")
    return records


def load_values(binding):
    errors = validate_binding(binding, require_files=True)
    if errors:
        raise DeckInputError("invalid chart data binding:\n- " + "\n- ".join(errors))
    records = _records(binding["values_path"])
    x_field = binding["x_field"]
    categories = []
    for index, record in enumerate(records, 1):
        if x_field not in record or not str(record[x_field]).strip():
            raise DeckInputError(f"values record {index}: missing category {x_field!r}")
        categories.append(str(record[x_field]))
    series = []
    for spec in binding["series"]:
        field = spec.get("field") or spec.get("y_field")
        values = [_number(record.get(field), f"values record {index}, field {field}") for index, record in enumerate(records, 1)]
        series.append({
            "name": str(spec["name"]),
            "field": field,
            "unit": spec.get("unit"),
            "values": values,
        })
    normalized = {
        "chart_type": binding["chart_type"],
        "x_field": x_field,
        "categories": categories,
        "series": series,
        "x_axis_title": binding["x_axis_title"],
        "y_axis_title": binding["y_axis_title"],
    }
    return normalized


def binding_report(binding):
    normalized = load_values(binding)
    return {
        "source_ref": binding["source_ref"],
        "values_path": str(Path(binding["values_path"]).resolve()),
        "values_sha256": sha256_file(binding["values_path"]),
        "redraw_script": str(Path(binding["redraw_script"]).resolve()),
        "redraw_script_sha256": sha256_file(binding["redraw_script"]),
        "normalized_data_sha256": canonical_hash(normalized),
        "normalized_data": normalized,
    }


def add_native_chart(slide, binding, box):
    normalized = load_values(binding)
    data = CategoryChartData()
    data.categories = normalized["categories"]
    for series in normalized["series"]:
        data.add_series(series["name"], series["values"])
    x, y, w, h = (Emu(int(value)) for value in box[:4])
    frame = slide.shapes.add_chart(CHART_TYPES[binding["chart_type"]], x, y, w, h, data)
    chart = frame.chart
    family = binding.get("font_family")
    if family:
        chart.font.name = str(family)
        chart.font.size = Pt(float(binding.get("font_size_pt", 10)))
        for axis in (chart.category_axis, chart.value_axis):
            axis.tick_labels.font.name = str(family)
    chart.has_legend = bool(binding.get("show_legend", len(normalized["series"]) > 1))
    if chart.has_legend and family:
        chart.legend.font.name = str(family)
    if binding.get("title"):
        chart.has_title = True
        chart.chart_title.text_frame.text = str(binding["title"])
    for axis, field in ((chart.category_axis, "x_axis_title"), (chart.value_axis, "y_axis_title")):
        axis.has_title = True
        axis.axis_title.text_frame.text = str(binding[field])
    if family:
        frames = [axis.axis_title.text_frame for axis in (chart.category_axis, chart.value_axis)]
        if chart.has_title:
            frames.append(chart.chart_title.text_frame)
        for text_frame in frames:
            for paragraph in text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.name = str(family)
                    run.font.size = Pt(float(binding.get("font_size_pt", 10)))
    return frame, normalized


def _close(left, right, tolerance=1e-9):
    try:
        return math.isclose(float(left), float(right), rel_tol=tolerance, abs_tol=tolerance)
    except (TypeError, ValueError):
        return False


def _workbook_cells(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root:
                shared.append("".join(node.text or "" for node in item.iter() if node.tag.rsplit("}", 1)[-1] == "t"))
        sheets = sorted(name for name in archive.namelist() if name.startswith("xl/worksheets/sheet") and name.endswith(".xml"))
        if not sheets:
            raise DeckInputError("embedded chart workbook has no worksheet")
        root = ET.fromstring(archive.read(sheets[0]))
        cells = {}
        for cell in (node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "c"):
            reference = cell.attrib.get("r")
            if not reference:
                continue
            kind = cell.attrib.get("t")
            values = [node for node in cell if node.tag.rsplit("}", 1)[-1] == "v"]
            if kind == "inlineStr":
                value = "".join(node.text or "" for node in cell.iter() if node.tag.rsplit("}", 1)[-1] == "t")
            elif not values:
                continue
            else:
                value = values[0].text or ""
                if kind == "s":
                    value = shared[int(value)]
            cells[reference] = value
        return cells


def verify_native_chart(shape, binding):
    """Return measured chart/workbook agreement; never infer values from a bitmap."""
    problems = []
    if not getattr(shape, "has_chart", False):
        return {"status": "fail", "problems": ["planned native chart is not a PowerPoint chart shape"]}
    normalized = load_values(binding)
    chart = shape.chart
    try:
        categories = [str(item) for item in chart.plots[0].categories]
        if categories != normalized["categories"]:
            problems.append({"field": "chart.categories", "expected": normalized["categories"], "actual": categories})
    except Exception as exc:
        problems.append(f"chart categories could not be read: {exc}")
    try:
        actual_series = list(chart.series)
        if len(actual_series) != len(normalized["series"]):
            problems.append({"field": "chart.series_count", "expected": len(normalized["series"]), "actual": len(actual_series)})
        for index, expected in enumerate(normalized["series"]):
            if index >= len(actual_series):
                break
            actual = actual_series[index]
            if str(actual.name) != expected["name"]:
                problems.append({"field": f"series[{index}].name", "expected": expected["name"], "actual": str(actual.name)})
            values = list(actual.values)
            if len(values) != len(expected["values"]) or any(not _close(a, b) for a, b in zip(values, expected["values"])):
                problems.append({"field": f"series[{index}].values", "expected": expected["values"], "actual": values})
    except Exception as exc:
        problems.append(f"chart series could not be read: {exc}")
    workbook_blob = None
    for rel in chart.part.rels.values():
        if rel.reltype.endswith("/package"):
            workbook_blob = rel.target_part.blob
            break
    workbook_verified = False
    if not workbook_blob:
        problems.append("native chart has no embedded workbook")
    else:
        try:
            cells = _workbook_cells(workbook_blob)
            expected_cells = {}
            for column, series in enumerate(normalized["series"], 2):
                letter = chr(ord("A") + column - 1)
                expected_cells[f"{letter}1"] = series["name"]
            for row, category in enumerate(normalized["categories"], 2):
                expected_cells[f"A{row}"] = category
            for column, series in enumerate(normalized["series"], 2):
                letter = chr(ord("A") + column - 1)
                for row, value in enumerate(series["values"], 2):
                    expected_cells[f"{letter}{row}"] = value
            for reference, expected in expected_cells.items():
                actual = cells.get(reference)
                if isinstance(expected, (float, int)):
                    if not _close(actual, expected):
                        problems.append({"field": f"workbook.{reference}", "expected": expected, "actual": actual})
                elif str(actual) != str(expected):
                    problems.append({"field": f"workbook.{reference}", "expected": expected, "actual": actual})
            workbook_verified = not any(isinstance(item, dict) and str(item.get("field", "")).startswith("workbook.") for item in problems)
        except Exception as exc:
            problems.append(f"embedded workbook could not be verified: {exc}")
    return {
        "status": "fail" if problems else "pass",
        "problems": problems,
        "chart_values_sha256": canonical_hash(normalized),
        "workbook_sha256": sha256_bytes(workbook_blob) if workbook_blob else None,
        "workbook_cells_verified": workbook_verified,
    }
