#!/usr/bin/env python3
"""Audit the contract and canonical artifacts of an evidence-linked slide run."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import posixpath
import re
import struct
import zipfile
import xml.etree.ElementTree as ET


COMPLETE = {"completed", "complete", "success", "succeeded", "ok"}
PARTIAL = {"partial", "failed", "incomplete", "blocked"}
SCIENTIFIC = {"supported", "uncertain", "missing"}
SUPPORT = {"direct", "author_interpretation", "agent_inference"}
LOCATORS = ("page", "section", "figure", "table", "data", "locator")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path) -> object:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise json.JSONDecodeError(f"input is not valid UTF-8: {exc}", "", 0) from exc
    return json.loads(text)


def json_type_matches(value: object, expected: object) -> bool:
    if isinstance(expected, list):
        return any(json_type_matches(value, item) for item in expected)
    if expected == "string":
        return isinstance(value, str)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def contract_schema_errors(contract: object, result: dict) -> list[str]:
    """Check simple JSON-Schema type/enum declarations without dependencies."""
    if not isinstance(contract, dict) or not isinstance(contract.get("properties"), dict):
        return []
    errors = []
    for field, schema in contract["properties"].items():
        if field not in result or not isinstance(schema, dict):
            continue
        if "type" in schema and not json_type_matches(result[field], schema["type"]):
            errors.append(
                f"result field {field} does not match declared type {schema['type']}"
            )
        if isinstance(schema.get("enum"), list) and result[field] not in schema["enum"]:
            errors.append(f"result field {field} is outside the declared enum")
    return errors


def contract_fields(contract: object) -> tuple[set[str], str]:
    """Extract fields conservatively; unknown shapes require manual review."""
    if isinstance(contract, str):
        try:
            contract = json.loads(contract)
        except json.JSONDecodeError:
            return set(), "unparsed textual output_contract; manual audit required"
    if isinstance(contract, list):
        fields = set()
        for item in contract:
            if isinstance(item, str):
                fields.add(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("key") or item.get("field")
                if isinstance(name, str):
                    fields.add(name)
        return fields, "list output_contract"
    if not isinstance(contract, dict):
        return set(), "unknown output_contract shape; manual audit required"

    fields: set[str] = set()
    properties = contract.get("properties")
    if isinstance(properties, dict):
        fields.update(str(key) for key in properties)
    required = contract.get("required")
    if isinstance(required, list):
        fields.update(item for item in required if isinstance(item, str))
    raw_fields = contract.get("fields")
    if isinstance(raw_fields, dict):
        fields.update(str(key) for key in raw_fields)
    elif isinstance(raw_fields, list):
        listed, _ = contract_fields(raw_fields)
        fields.update(listed)
    if fields:
        return fields, "structured output_contract"

    metadata = {
        "type", "title", "description", "$schema", "additionalProperties",
        "required", "properties", "fields", "examples", "items",
    }
    candidate = {str(key) for key in contract if key not in metadata}
    if candidate:
        return candidate, "mapping output_contract"
    return set(), "no machine-readable fields; manual audit required"


def pptx_slide_paths(archive: zipfile.ZipFile) -> list[str]:
    presentation = "ppt/presentation.xml"
    relationships = "ppt/_rels/presentation.xml.rels"
    p_ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    root = ET.fromstring(archive.read(presentation))
    rel_root = ET.fromstring(archive.read(relationships))
    targets = {
        rel.attrib["Id"]: rel.attrib["Target"]
        for rel in rel_root.findall(f"{{{rel_ns}}}Relationship")
        if rel.attrib.get("Id") and rel.attrib.get("Target")
    }
    paths = []
    for slide_id in root.findall(f".//{{{p_ns}}}sldIdLst/{{{p_ns}}}sldId"):
        rid = slide_id.attrib[f"{{{r_ns}}}id"]
        target = targets[rid]
        if target.startswith("/"):
            path = target.lstrip("/")
        else:
            path = posixpath.normpath(posixpath.join("ppt", target))
        paths.append(path)
    return paths


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("invalid PNG signature/header")
    width, height = struct.unpack(">II", header[16:24])
    if width <= 0 or height <= 0:
        raise ValueError("invalid PNG dimensions")
    return width, height


class Audit:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.checks: dict[str, object] = {}

    def require_file(self, path: Path, label: str, minimum: int = 1) -> bool:
        if not path.is_file():
            self.errors.append(f"missing {label}: {path}")
            return False
        if path.stat().st_size < minimum:
            self.errors.append(f"empty or undersized {label}: {path}")
            return False
        return True


def perform_audit(
    case_path: Path,
    output_dir: Path,
    expected_slides: int | None,
    duration_seconds: float | None,
) -> dict:
    audit = Audit()
    case = None
    result = None
    evidence_map = None
    case_id = None

    if audit.require_file(case_path, "case JSON"):
        try:
            case = load_json(case_path)
            if not isinstance(case, dict):
                audit.errors.append("case JSON root must be an object")
                case = None
        except (OSError, json.JSONDecodeError) as exc:
            audit.errors.append(f"cannot parse case JSON: {exc}")
    if isinstance(case, dict):
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id:
            audit.errors.append("case JSON has no nonempty case_id")

    result_path = output_dir / "result.json"
    if audit.require_file(result_path, "result JSON"):
        try:
            result = load_json(result_path)
            if not isinstance(result, dict):
                audit.errors.append("result.json root must be an object")
                result = None
        except (OSError, json.JSONDecodeError) as exc:
            audit.errors.append(f"cannot parse result.json: {exc}")

    status = None
    if isinstance(result, dict) and isinstance(case, dict):
        if result.get("case_id") != case_id:
            audit.errors.append("result case_id does not match case.json")
        fields, contract_mode = contract_fields(case.get("output_contract"))
        audit.checks["contract_mode"] = contract_mode
        audit.checks["contract_fields"] = sorted(fields | {"case_id"})
        if fields:
            for field in sorted(fields | {"case_id"}):
                if field not in result:
                    audit.errors.append(f"result missing original contract field: {field}")
        else:
            audit.warnings.append("output_contract requires manual completeness review")
        audit.errors.extend(contract_schema_errors(case.get("output_contract"), result))
        raw_status = result.get("status")
        if isinstance(raw_status, str):
            status = raw_status.lower()
        if status not in COMPLETE | PARTIAL:
            audit.errors.append("result status is missing or not an honest recognized state")
        for field in ("sources", "uncertainty", "change_records"):
            if field not in result:
                audit.warnings.append(
                    f"root result lacks {field}; verify it is represented compatibly in the contract/sidecars"
                )

    slide_paths: list[str] = []
    editable = output_dir / "presentation.pptx"
    if audit.require_file(editable, "editable PPTX", minimum=100):
        if not zipfile.is_zipfile(editable):
            audit.errors.append("presentation.pptx is not a ZIP-based Office file")
        else:
            try:
                with zipfile.ZipFile(editable) as archive:
                    slide_paths = pptx_slide_paths(archive)
                    if not slide_paths:
                        audit.errors.append("PPTX presentation contains no referenced slides")
                    for slide in slide_paths:
                        if slide not in archive.namelist():
                            audit.errors.append(f"PPTX references missing slide part: {slide}")
                    text_count = sum(
                        archive.read(path).count(b"<a:t")
                        for path in slide_paths
                        if path in archive.namelist()
                    )
                    if text_count == 0:
                        audit.errors.append("PPTX has no editable slide text runs")
                    notes = [
                        name for name in archive.namelist()
                        if re.fullmatch(r"ppt/notesSlides/notesSlide\d+\.xml", name)
                    ]
                    audit.checks["embedded_notes_pages"] = len(notes)
                    if len(notes) < len(slide_paths):
                        audit.warnings.append("not every slide has an embedded notes part; sidecar notes are required")
            except (KeyError, ET.ParseError, zipfile.BadZipFile) as exc:
                audit.errors.append(f"cannot inspect PPTX structure: {exc}")

    actual_slides = len(slide_paths)
    audit.checks["pptx_slide_count"] = actual_slides
    if expected_slides is not None and actual_slides != expected_slides:
        audit.errors.append(f"expected {expected_slides} slides; PPTX has {actual_slides}")

    pdf_path = output_dir / "presentation.pdf"
    if audit.require_file(pdf_path, "rendered PDF", minimum=8):
        with pdf_path.open("rb") as handle:
            if handle.read(5) != b"%PDF-":
                audit.errors.append("presentation.pdf has an invalid signature")

    previews = sorted((output_dir / "previews").glob("slide-*.png"))
    audit.checks["preview_count"] = len(previews)
    if not previews:
        audit.errors.append("no real slide PNG previews found")
    for preview in previews:
        try:
            png_size(preview)
        except (OSError, ValueError) as exc:
            audit.errors.append(f"invalid preview {preview.name}: {exc}")
    if actual_slides and len(previews) != actual_slides:
        audit.errors.append(f"PPTX has {actual_slides} slides but {len(previews)} previews")

    render_path = output_dir / "render_report.json"
    if audit.require_file(render_path, "render report"):
        try:
            render = load_json(render_path)
            if not isinstance(render, dict) or render.get("status") != "completed":
                audit.errors.append("render report does not record completed rendering")
            elif actual_slides and render.get("page_count") != actual_slides:
                audit.errors.append("rendered PDF page count differs from PPTX slide count")
        except (OSError, json.JSONDecodeError) as exc:
            audit.errors.append(f"cannot parse render report: {exc}")

    notes_path = output_dir / "speaker_notes.md"
    if audit.require_file(notes_path, "speaker notes", minimum=20):
        try:
            notes_text = notes_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            audit.errors.append(f"speaker_notes.md is not valid UTF-8: {exc}")
            notes_text = ""
        note_pages = {
            int(value) for value in re.findall(r"^##\s+Slide\s+(\d+)\b", notes_text, re.M)
        }
        missing_notes = sorted(set(range(1, actual_slides + 1)) - note_pages)
        if missing_notes:
            audit.errors.append(f"speaker_notes.md missing page sections: {missing_notes}")

    for filename, label, minimum in (
        ("qa.md", "Q&A preparation", 40),
        ("change_log.md", "change log", 40),
    ):
        audit.require_file(output_dir / filename, label, minimum=minimum)

    evidence_path = output_dir / "evidence_map.json"
    if audit.require_file(evidence_path, "evidence map"):
        try:
            evidence_map = load_json(evidence_path)
            if not isinstance(evidence_map, dict):
                audit.errors.append("evidence_map.json root must be an object")
                evidence_map = None
        except (OSError, json.JSONDecodeError) as exc:
            audit.errors.append(f"cannot parse evidence_map.json: {exc}")

    if isinstance(evidence_map, dict):
        if case_id is not None and evidence_map.get("case_id") != case_id:
            audit.errors.append("evidence-map case_id does not match case.json")
        sources = evidence_map.get("sources")
        source_ids = set()
        if not isinstance(sources, list) or not sources:
            audit.errors.append("evidence map requires a nonempty sources list")
            sources = []
        for source in sources:
            if isinstance(source, dict) and isinstance(source.get("source_id"), str):
                source_ids.add(source["source_id"])
            else:
                audit.errors.append("each evidence source needs a source_id")
        slides = evidence_map.get("slides")
        if not isinstance(slides, list):
            audit.errors.append("evidence map slides must be a list")
            slides = []
        numbers = [item.get("slide") for item in slides if isinstance(item, dict)]
        audit.checks["evidence_slide_count"] = len(slides)
        if actual_slides and len(slides) != actual_slides:
            audit.errors.append("evidence-map row count differs from actual slide count")
        if numbers != list(range(1, len(slides) + 1)):
            audit.errors.append("evidence-map slide numbers must be contiguous and one-based")

        total_time = 0.0
        for index, slide in enumerate(slides, start=1):
            if not isinstance(slide, dict):
                audit.errors.append(f"evidence slide {index} is not an object")
                continue
            number = slide.get("slide", index)
            for field in ("title", "purpose", "claim_type", "status", "time_seconds"):
                if field not in slide:
                    audit.errors.append(f"slide {number} missing {field}")
            seconds = slide.get("time_seconds")
            if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds < 0:
                audit.errors.append(f"slide {number} has invalid time_seconds")
            else:
                total_time += float(seconds)
            claim_type = slide.get("claim_type")
            state = slide.get("status")
            items = slide.get("evidence")
            if not isinstance(items, list):
                audit.errors.append(f"slide {number} evidence must be a list")
                items = []
            if claim_type == "scientific":
                if state not in SCIENTIFIC:
                    audit.errors.append(f"scientific slide {number} has invalid status")
                if not items:
                    audit.errors.append(f"scientific slide {number} has no evidence")
            elif claim_type == "structural":
                if state != "not_applicable":
                    audit.errors.append(f"structural slide {number} must use not_applicable")
            else:
                audit.errors.append(f"slide {number} has invalid claim_type")
            if state == "uncertain" and not str(slide.get("uncertainty", "")).strip():
                audit.errors.append(f"uncertain slide {number} lacks uncertainty detail")
            if status in COMPLETE and state in {"uncertain", "missing"}:
                audit.errors.append(f"completed result contains unresolved slide {number}")
            for item in items:
                if not isinstance(item, dict):
                    audit.errors.append(f"slide {number} has a non-object evidence item")
                    continue
                source_id = item.get("source_id")
                if source_id not in source_ids:
                    audit.errors.append(f"slide {number} cites unknown source_id: {source_id}")
                if not any(item.get(locator) not in (None, "", []) for locator in LOCATORS):
                    audit.errors.append(f"slide {number} evidence lacks a specific locator")
                if item.get("support") not in SUPPORT:
                    audit.errors.append(f"slide {number} evidence has invalid support")
                if item.get("support") == "agent_inference" and not str(
                    slide.get("uncertainty", "")
                ).strip():
                    audit.warnings.append(f"slide {number} uses Agent inference without uncertainty detail")
        audit.checks["allocated_seconds"] = total_time
        if duration_seconds is not None and abs(total_time - duration_seconds) > 0.001:
            audit.errors.append(
                f"allocated time {total_time:g}s differs from required {duration_seconds:g}s"
            )

    report = {
        "ok": not audit.errors,
        "generated_at": utc_now(),
        "case": str(case_path),
        "output_dir": str(output_dir),
        "status_observed": status,
        "errors": audit.errors,
        "warnings": audit.warnings,
        "checks": audit.checks,
        "scope": "Technical and consistency checks only; not scientific or visual certification.",
    }
    report_path = output_dir / "audit_report.json"
    temporary = report_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, report_path)
    return report


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def nonnegative_float(value: str) -> float:
    parsed = float(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--expected-slides", type=positive_int)
    parser.add_argument("--duration-seconds", type=nonnegative_float)
    args = parser.parse_args()
    report = perform_audit(
        args.case.resolve(), args.output_dir.resolve(),
        args.expected_slides, args.duration_seconds,
    )
    print(json.dumps({"ok": report["ok"], "errors": len(report["errors"]), "warnings": len(report["warnings"])}, ensure_ascii=False))
    print(f"Audit report: {args.output_dir.resolve() / 'audit_report.json'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
