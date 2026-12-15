#!/usr/bin/env python3
"""Shared, standard-library checks for evidence and visual encoding.

The checks compare machine-readable SVG structure with spec.json.  They do not
prove that the source interpretation or the scientific claim is correct.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

PALETTE = {
    "blue": "#0072B2", "orange": "#E69F00", "green": "#009E73",
    "vermillion": "#D55E00", "purple": "#CC79A7", "sky_blue": "#56B4E9",
}
SCIENTIFIC_PREFIXES = ("node-", "edge-", "data-", "legend-")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def slug(value: str) -> str:
    import hashlib
    out = re.sub(r"[^A-Za-z0-9_-]+", "-", value).strip("-")
    return out or hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]


def make_source_ref(evidence: dict[str, Any]) -> str:
    explicit = str(evidence.get("source_ref") or "").strip()
    if explicit:
        return explicit
    source = str(evidence.get("source_file") or "").strip()
    locators = []
    if evidence.get("page") not in (None, ""):
        locators.append(f"page={evidence['page']}")
    if evidence.get("line") not in (None, ""):
        locators.append(f"line={evidence['line']}")
    return source + ("#" + "&".join(locators) if locators else "")


def build_coverage(records: list[dict[str, Any]]) -> dict[str, Any]:
    unanchored = []
    for record in records:
        status = record.get("evidence_status", "anchored")
        check = record.get("check", "fail")
        if status != "anchored" or check != "pass":
            unanchored.append({
                "element_id": record.get("element_id"),
                "evidence_status": status,
                "check": check,
                "confidence": record.get("confidence"),
                "source_ref": record.get("source_ref") or make_source_ref(record),
            })
    return {
        "anchored": sum(r.get("evidence_status", "anchored") == "anchored" for r in records),
        "low_confidence": sum(r.get("evidence_status") == "low_confidence" for r in records),
        "missing": sum(r.get("evidence_status") == "missing" for r in records),
        "pass": sum(r.get("check") == "pass" for r in records),
        "warn": sum(r.get("check") == "warn" for r in records),
        "fail": sum(r.get("check") == "fail" for r in records),
        "total": len(records),
        "unanchored_elements": unanchored,
    }


def coverage_report(source_map: dict[str, Any]) -> dict[str, Any]:
    records = source_map.get("records", []) if isinstance(source_map, dict) else []
    if not isinstance(records, list):
        records = []
    actual = build_coverage(records)
    declared = source_map.get("coverage", {}) if isinstance(source_map, dict) else {}
    issues = []
    for record in records:
        eid = record.get("element_id")
        if record.get("check") not in ("pass", "warn", "fail"):
            issues.append({"element_id": eid, "issue": "invalid check status"})
        if record.get("evidence_status") not in ("anchored", "low_confidence", "missing"):
            issues.append({"element_id": eid, "issue": "invalid evidence_status"})
        confidence = record.get("confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            issues.append({"element_id": eid, "issue": "confidence must be numeric in [0,1]"})
        if not str(record.get("source_file") or "").strip() or not str(record.get("quote") or "").strip():
            issues.append({"element_id": eid, "issue": "source_file and quote are required; use an explicit not-reported quote when absent"})
        if not str(record.get("source_ref") or "").strip():
            issues.append({"element_id": eid, "issue": "source_ref missing"})
        if not record.get("page") and not record.get("line"):
            issues.append({"element_id": eid, "issue": "page or line/record locator missing"})
        if record.get("evidence_status") == "anchored" and isinstance(confidence, (int, float)) and confidence < 0.8:
            issues.append({"element_id": eid, "issue": "anchored evidence cannot have confidence <0.8"})
    count_keys = ("anchored", "low_confidence", "missing", "pass", "warn", "fail", "total")
    mismatches = {
        key: {"declared": declared.get(key), "actual": actual[key]}
        for key in count_keys if declared.get(key) != actual[key]
    }
    declared_unanchored = declared.get("unanchored_elements")
    declared_ids = sorted(str(v.get("element_id")) for v in declared_unanchored or [] if isinstance(v, dict))
    actual_ids = sorted(str(v["element_id"]) for v in actual["unanchored_elements"])
    list_matches = declared_ids == actual_ids
    if not list_matches:
        mismatches["unanchored_elements"] = {"declared_ids": declared_ids, "actual_ids": actual_ids}
    if mismatches:
        issues.append({"issue": "declared coverage differs from records", "mismatches": mismatches})
    failed = bool(issues or actual["fail"])
    warned = bool(actual["warn"] or actual["low_confidence"] or actual["missing"])
    return {
        "status": "fail" if failed else ("warn" if warned else "pass"),
        "counts": {key: actual[key] for key in count_keys},
        "role_counts": dict(sorted(Counter(str(r.get("role")) for r in records).items())),
        "unanchored_elements": actual["unanchored_elements"],
        "declared_counts_match": not mismatches,
        "issues": issues,
        "note": "Coverage measures machine-checkable evidence states, not scientific truth.",
    }


def _evidence_items(spec: dict[str, Any]):
    for collection in ("entities", "relations", "data", "legend"):
        for item in spec.get(collection, []) or []:
            yield collection, item, item.get("evidence", {})
    if spec.get("scale"):
        yield "scale", spec["scale"], spec["scale"].get("evidence", {})


def _decimal_equal(raw: Any, value: Any) -> bool:
    try:
        return Decimal(str(raw)) == Decimal(str(value))
    except (InvalidOperation, ValueError):
        return False


def evidence_semantics(spec: dict[str, Any]) -> dict[str, Any]:
    numeric_issues, numeric_checked, numeric_total, legacy_unchecked = [], 0, 0, []
    strict_numeric = spec.get("spec_version") == "1.1.0"
    for datum in spec.get("data", []) or []:
        value = datum.get("value")
        if value is None:
            continue
        numeric_total += 1
        did = datum.get("id")
        raw = datum.get("verbatim")
        evidence = datum.get("evidence", {})
        quote = " ".join(str(evidence.get("quote", "")).split())
        if not isinstance(raw, dict):
            if strict_numeric:
                numeric_issues.append({"data_id": did, "issue": "verbatim object required for numeric source transcription"})
            else:
                legacy_unchecked.append(did)
            continue
        numeric_checked += 1
        fields = [("value", value), ("error", datum.get("error")), ("lower", datum.get("lower")),
                  ("upper", datum.get("upper")), ("sample_size", datum.get("sample_size"))]
        for key, number in fields:
            if number is None:
                continue
            text = raw.get(key)
            if text in (None, ""):
                numeric_issues.append({"data_id": did, "field": key, "issue": "verbatim source text missing"})
            elif not _decimal_equal(text, number):
                numeric_issues.append({"data_id": did, "field": key, "issue": "numeric value differs from verbatim source", "verbatim": text, "value": number})
            elif str(text) not in quote:
                numeric_issues.append({"data_id": did, "field": key, "issue": "verbatim text is not present in the evidence quote", "verbatim": text})
        unit = raw.get("unit")
        if not unit or unit != datum.get("unit"):
            numeric_issues.append({"data_id": did, "issue": "verbatim unit differs from displayed unit", "verbatim": unit, "unit": datum.get("unit")})
        elif str(unit) not in quote:
            numeric_issues.append({"data_id": did, "issue": "verbatim unit is not present in the evidence quote", "verbatim": unit})
    figure_issues, figure_checked = [], 0
    schematic_items = []
    for collection, item, evidence in _evidence_items(spec):
        iid = item.get("id", "scale")
        if evidence.get("figure_ref"):
            figure_checked += 1
            if not evidence.get("text_ref"):
                figure_issues.append({"id": iid, "issue": "figure_ref requires a正文 text_ref locator"})
            if evidence.get("figure_text_consistent") is not True:
                figure_issues.append({"id": iid, "issue": "figure/body-text cross-check was not explicitly confirmed"})
        if evidence.get("evidence_kind") == "schematic":
            schematic_items.append(iid)
    notes = " ".join(spec.get("display_notes", []) or []).lower()
    schematic_labeled = any(token in notes for token in ("示意图", "schematic"))
    schematic_issues = [] if not schematic_items or schematic_labeled else [{
        "issue": "source material marked schematic requires a figure-level 示意图/Schematic display note",
        "items": schematic_items,
    }]
    issues = numeric_issues + figure_issues + schematic_issues
    return {
        "status": "fail" if issues else "pass",
        "numeric_transcription": {"status": "fail" if numeric_issues else ("pass" if numeric_checked else ("not_checked" if legacy_unchecked else "not_applicable")), "checked": numeric_checked, "total_numeric": numeric_total, "legacy_unchecked": legacy_unchecked, "issues": numeric_issues},
        "figure_text_crosscheck": {"status": "fail" if figure_issues else ("pass" if figure_checked else "not_checked"), "checked": figure_checked, "issues": figure_issues},
        "schematic_label": {"status": "fail" if schematic_issues else ("pass" if schematic_items else "not_applicable"), "items": schematic_items, "issues": schematic_issues},
    }


def _line_style(group: ET.Element) -> dict[str, Any]:
    lines = [e for e in list(group) if local(e.tag) == "line"]
    main = lines[0] if lines else None
    def number(value: Any) -> float | None:
        try:
            return round(float(value), 4)
        except (TypeError, ValueError):
            return None
    return {
        "stroke": (main.get("stroke", "").upper() if main is not None else None),
        "stroke_width": number(main.get("stroke-width")) if main is not None else None,
        "dasharray": main.get("stroke-dasharray", "") if main is not None else "",
        "marker_end": bool(main is not None and main.get("marker-end")),
        "marker_start": bool(main is not None and main.get("marker-start")),
        "terminal_stroke": lines[1].get("stroke", "").upper() if len(lines) > 1 else None,
        "terminal_width": number(lines[1].get("stroke-width")) if len(lines) > 1 else None,
    }


def _expected_relation_style(rtype: str) -> dict[str, Any]:
    return {
        "stroke": "#333333", "stroke_width": 3.0,
        "dasharray": "9,7" if rtype in ("association", "condition") else "",
        "marker_end": rtype != "inhibition", "marker_start": rtype == "reversible",
        "terminal_stroke": "#D55E00" if rtype == "inhibition" else None,
        "terminal_width": 4.0 if rtype == "inhibition" else None,
    }


def _norm_dash(value: str) -> str:
    return re.sub(r"[\s,;]+", ",", value.strip()).strip(",")


def _target_group(groups: dict[str, ET.Element], target: str) -> ET.Element | None:
    if target in groups:
        return groups[target]
    for prefix in ("node-", "edge-", "data-"):
        if prefix + target in groups:
            return groups[prefix + target]
    return None


def legend_consistency(svg_path: Path, spec: dict[str, Any]) -> dict[str, Any]:
    root = ET.parse(svg_path).getroot()
    parents = {child: parent for parent in root.iter() for child in parent}
    groups = {e.get("id"): e for e in root.iter() if local(e.tag) == "g" and e.get("id")}
    legend_ids = {eid for eid in groups if eid.startswith("legend-")}
    handled, issues, items = set(), [], []
    channels = Counter()
    relation_types = sorted({str(r.get("type")) for r in spec.get("relations", []) or []})
    for rtype in relation_types:
        lid = f"legend-rel-{rtype}"
        handled.add(lid)
        expected = _expected_relation_style(rtype)
        actual_ids = sorted(eid for eid, group in groups.items() if eid.startswith("edge-") and group.get("data-relation-type") == rtype)
        if lid not in groups:
            issues.append({"legend_id": lid, "issue": "missing relation legend item"})
            continue
        observed = [(lid, _line_style(groups[lid]))] + [(eid, _line_style(groups[eid])) for eid in actual_ids]
        mismatches = []
        for eid, style in observed:
            style = dict(style)
            style["dasharray"] = _norm_dash(style["dasharray"])
            if style != expected:
                mismatches.append({"element_id": eid, "expected": expected, "actual": style})
        if not actual_ids:
            mismatches.append({"element_id": lid, "issue": "legend has no corresponding edge"})
        issues.extend(mismatches)
        items.append({"legend_id": lid, "kind": "relation", "relation_type": rtype, "actual_elements": actual_ids, "mismatches": mismatches})
        channels.update(("line_color", "line_style", "stroke_width", "endpoint"))
    data_group_names = sorted({str(d.get("group", "未分组")) for d in spec.get("data", []) or []})
    data_records = {str(d.get("id")): d for d in spec.get("data", []) or []}
    for group_name in data_group_names:
        lid = f"legend-group-{slug(group_name)}"
        handled.add(lid)
        actual_ids = sorted(eid for eid, group in groups.items() if eid.startswith("data-") and group.get("data-group") == group_name)
        if lid not in groups:
            issues.append({"legend_id": lid, "issue": "missing data-group legend item"})
            continue
        legend_rect = next((e for e in groups[lid] if local(e.tag) == "rect"), None)
        legend_color = legend_rect.get("fill", "").upper() if legend_rect is not None else None
        mismatches, size_checks = [], []
        for eid in actual_ids:
            group = groups[eid]
            rect = next((e for e in group if local(e.tag) == "rect"), None)
            color = rect.get("fill", "").upper() if rect is not None else None
            if color != legend_color:
                mismatches.append({"element_id": eid, "channel": "color", "legend": legend_color, "actual": color})
            datum = data_records.get(eid[5:])
            chart = parents.get(group)
            value = datum.get("value") if datum else None
            if value is None or chart is None:
                continue
            try:
                chart_width = float(chart.get("data-chart-width", ""))
                minimum = float(chart.get("data-min", ""))
                maximum = float(chart.get("data-max", ""))
                width = float(rect.get("width", ""))
                expected_width = abs(float(value)) / (maximum - minimum) * chart_width
                size_ok = math.isclose(width, expected_width, abs_tol=0.06)
                size_checks.append({"element_id": eid, "actual_width": width, "expected_width": round(expected_width, 4), "pass": size_ok})
                if not size_ok:
                    mismatches.append({"element_id": eid, "channel": "size/length", "expected": expected_width, "actual": width})
                if datum.get("unit") != chart.get("data-unit"):
                    mismatches.append({"element_id": eid, "channel": "unit", "spec": datum.get("unit"), "actual": chart.get("data-unit")})
            except (TypeError, ValueError, ZeroDivisionError):
                mismatches.append({"element_id": eid, "channel": "size/length", "issue": "machine-readable chart scale or bar geometry missing"})
        issues.extend(mismatches)
        items.append({"legend_id": lid, "kind": "data_group", "group": group_name, "color": legend_color, "actual_elements": actual_ids, "size_checks": size_checks, "mismatches": mismatches})
        channels.update(("color", "size_length", "unit"))
    for custom in spec.get("legend", []) or []:
        lid = f"legend-{custom['id']}"
        handled.add(lid)
        if lid not in groups:
            issues.append({"legend_id": lid, "issue": "custom legend item missing"})
            continue
        targets = custom.get("target_ids") or []
        color = PALETTE.get(custom.get("color", ""))
        mismatches = []
        if (color or targets) and not targets:
            mismatches.append({"issue": "encoded custom legend requires target_ids"})
        for target in targets:
            group = _target_group(groups, str(target))
            if group is None:
                mismatches.append({"target_id": target, "issue": "target not found"})
                continue
            if color:
                channel = custom.get("target_channel") or ("stroke" if group.get("id", "").startswith(("node-", "edge-")) else "fill")
                shape = next((e for e in group.iter() if local(e.tag) in ("rect", "ellipse", "line")), None)
                actual = shape.get(channel, "").upper() if shape is not None else None
                if actual != color:
                    mismatches.append({"target_id": target, "channel": channel, "expected": color, "actual": actual})
        issues.extend(mismatches)
        items.append({"legend_id": lid, "kind": "custom", "target_ids": targets, "mismatches": mismatches})
        if color or targets:
            channels.update(("custom_color", "custom_target"))
    orphans = sorted(legend_ids - handled)
    for eid in orphans:
        issues.append({"legend_id": eid, "issue": "orphan legend item is not derived from a declared encoding"})
    return {
        "status": "fail" if issues else "pass",
        "checked_channels": dict(sorted(channels.items())),
        "items": items,
        "orphan_legend_items": orphans,
        "issue_count": len(issues),
        "issues": issues,
        "note": "Legend swatches are categorical samples; numeric bar length is checked against each chart scale, not the fixed swatch size.",
    }


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--source-map", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        spec = load_json(args.spec)
        source_map = load_json(args.source_map)
        result = {
            "schema_version": "1.0.0",
            "coverage_report": coverage_report(source_map),
            "legend_consistency": legend_consistency(args.svg, spec),
            "evidence_semantics": evidence_semantics(spec),
        }
        statuses = [v["status"] for v in result.values() if isinstance(v, dict) and "status" in v]
        result["status"] = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "out": str(args.out)}, ensure_ascii=False))
        return 1 if result["status"] == "fail" else 0
    except (OSError, ValueError, KeyError, ET.ParseError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
