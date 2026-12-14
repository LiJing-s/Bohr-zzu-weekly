#!/usr/bin/env python3
"""Reopen and audit an adapted deck, its exports, and its render evidence.

The checker deliberately treats direct PPTX PNGs and PDF-derived PNGs as
different kinds of evidence.  It writes deterministic export_check.json and
result.json files; a partial delivery is still a successful checker invocation.
"""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import hashlib
import importlib.util
import math
import os
from pathlib import Path, PurePosixPath
import re
import sys
import unicodedata
import zipfile
from typing import Any, Iterable

from lxml import etree
from PIL import Image, ImageChops, ImageStat
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import (  # noqa: E402
    SkillError, RESULT_GENERATED_KEYS, bounds_emu, canonical_json_bytes, inspect_pptx_font_embedding, json_sha256, load_json, relative_or_absolute,
    resolve_existing, sha256_file, validate_plan, write_json, write_failure_result,
)

PIXEL_TOLERANCE = 2
MAX_MAE = 3.0
MAX_CHANGED_RATIO = 0.05
SOURCE_SUFFIXES = {
    ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg", ".emf",
    ".wmf", ".csv", ".tsv", ".txt", ".md", ".json", ".pptx", ".potx",
}
TEXT_ROLES = {
    "GEN_TITLE": "title",
    "GEN_SUBTITLE": "subtitle",
    "GEN_BODY": "body",
    "GEN_CAPTION": "caption",
    "GEN_TABLE_CAPTION": "caption",
    "GEN_MISSING_FIGURE": "caption",
    "GEN_TABLE": "table",
    "GEN_FOOTER": "footer",
    "GEN_PAGE_NUMBER": "page_number",
}
PLACEHOLDER_NAMES = {"FOOTER", "SLIDE_NUMBER", "DATE"}


def enum_name(value: Any) -> str:
    return str(getattr(value, "name", value) or "").split(" ")[0]


def normalized_text(value: Any) -> str:
    """NFC preserves scientific compatibility characters and semantic spaces."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value or "")).replace("\r\n", "\n")).strip()


def searchable_text(value: Any) -> str:
    """PDF/layout text search only: NFKC and whitespace removal aid extraction."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or ""))).casefold()


def plain_error(error: BaseException | str) -> str:
    text = re.sub(r"[\r\n]+", " | ", str(error).replace("\x00", "")).strip()
    return text or (error.__class__.__name__ if isinstance(error, BaseException) else "unknown error")


def resolved(path: str | os.PathLike[str]) -> Path:
    return Path(path).expanduser().resolve(strict=False)


def rels_name(partname: str) -> str:
    part = PurePosixPath(partname.lstrip("/"))
    return str(part.parent / "_rels" / (part.name + ".rels"))


def canonical_xml(data: bytes, relationships: bool = False) -> bytes:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True)
    root = etree.fromstring(data, parser=parser)
    if relationships:
        root[:] = sorted(
            list(root),
            key=lambda item: (
                item.get("Id", ""), item.get("Type", ""), item.get("Target", ""),
                item.get("TargetMode", ""), etree.QName(item).localname,
            ),
        )
    return etree.tostring(root, method="c14n", with_comments=False)


def shape_text(shape: Any) -> str:
    try:
        paragraphs = shape._element.xpath(".//a:p")
        return "\n".join("".join(node.text or "" for node in paragraph.xpath(".//a:t")) for paragraph in paragraphs)
    except Exception:
        return str(shape.text) if getattr(shape, "has_text_frame", False) else ""


def shape_bounds(shape: Any) -> dict[str, int] | None:
    try:
        return bounds_emu(shape)
    except Exception:
        return None


def intersection(a: dict[str, int], b: dict[str, int]) -> tuple[int, int]:
    return (
        min(a["left"] + a["width"], b["left"] + b["width"]) - max(a["left"], b["left"]),
        min(a["top"] + a["height"], b["top"] + b["height"]) - max(a["top"], b["top"]),
    )


def unique_strings(values: Iterable[Any]) -> list[str]:
    return sorted({str(value) for value in values if str(value).strip()})


class DeckChecker:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.output = resolved(args.output_dir)
        self.output.mkdir(parents=True, exist_ok=True)
        self.deck_path = resolved(args.deck)
        self.input_paths = {
            key: resolved(getattr(args, argument))
            for key, argument in (
                ("case", "case"), ("plan", "plan"), ("spec", "template_spec"),
                ("content", "content_map"), ("font", "font_map"),
                ("evidence", "evidence_map"),
            )
        }
        self.issues: list[dict[str, Any]] = []
        self.issue_keys: set[tuple[Any, ...]] = set()
        self.page_events: dict[int, list[dict[str, Any]]] = {}
        self.text_overflow_pages: set[int] = set()
        self.text_metrics_by_page: dict[int, dict[str, Any]] = {}
        self.text_metric_complete_pages: set[int] = set()
        self.image_missing_pages: set[int] = set()
        self.notes_misplaced: dict[int, bool] = {}
        self.inherited: dict[int, bool] = {}
        self.layout_names: dict[int, str] = {}
        self.prs: Any = None
        self.deck_zip_names: set[str] = set()
        self.deck_readable = False
        self.pdf_path: Path | None = None
        self.pdf_texts: list[str] = []
        self.pdf_count = 0
        self.manifest: dict[str, Any] = {}
        self.manifest_path: Path | None = None
        self.pptx_png_dir: Path | None = None
        self.pdf_png_dir: Path | None = None
        self.direct_ready = False
        self.pptx_png_pages: set[int] = set()
        self.pdf_png_pages: set[int] = set()
        self.diff_files: list[Path] = []
        self.build_manifest: dict[str, Any] = {}
        self.repro_report: Any = None
        self.repro_path: Path | None = None
        self.source_records: list[dict[str, Any]] = []
        self.reproducibility_record: dict[str, Any] = {}
        self.metrics: dict[str, Any] = {}
        self.contract_bindings: dict[str, Any] = {}
        self.final_change_log: list[dict[str, Any]] = []

        self.case = self._load_required("case", self.input_paths["case"])
        self.plan = self._load_required("plan", self.input_paths["plan"])
        self.spec = self._load_required("template_spec", self.input_paths["spec"])
        self.content_map = self._load_required("content_layout_map", self.input_paths["content"])
        self.font_map = self._load_required("font_map", self.input_paths["font"])
        self.evidence_map = self._load_required("evidence_map", self.input_paths["evidence"])
        for name, value in (
            ("case", self.case), ("deck_plan", self.plan), ("template_spec", self.spec),
            ("content_layout_map", self.content_map), ("font_map", self.font_map),
            ("evidence_map", self.evidence_map),
        ):
            if not isinstance(value, dict):
                self.issue("invalid_json_root", f"{name} must contain a JSON object", page_index=None)
        self.case = self.case if isinstance(self.case, dict) else {}
        self.plan = self.plan if isinstance(self.plan, dict) else {}
        self.spec = self.spec if isinstance(self.spec, dict) else {}
        self.content_map = self.content_map if isinstance(self.content_map, dict) else {}
        self.font_map = self.font_map if isinstance(self.font_map, dict) else {}
        self.evidence_map = self.evidence_map if isinstance(self.evidence_map, dict) else {}
        if not isinstance(self.case.get("output_contract"), dict):
            self.issue("output_contract_missing", "case.output_contract must be an object; its original keys cannot be fully preserved")
        raw_case_id = self.case.get("case_id") or self.plan.get("case_id")
        if raw_case_id is None:
            raw_case_id = self.deck_path.stem
            self.issue("case_id_fallback", "case_id was absent; the deck filename stem is used only as the result identifier")
        self.case_id = str(raw_case_id)
        self.plan_slides = self.plan.get("slides", []) if isinstance(self.plan.get("slides"), list) else []
        self.map_pages = self.content_map.get("pages", []) if isinstance(self.content_map.get("pages"), list) else []
        self.plan_by_page = self._valid_page_dicts(self.plan_slides, "deck_plan.slides")
        self.map_by_page = self._valid_page_dicts(self.map_pages, "content_layout_map.pages")
        self.bases = [
            self.input_paths["plan"].parent, self.input_paths["case"].parent,
            self.output, self.deck_path.parent, Path.cwd(),
        ]
        self.source_inventory: dict[str, Any] = {}
        inventory_candidates = []
        if getattr(args, "source_inventory", None):
            inventory_candidates.append(resolved(args.source_inventory))
        inventory_candidates += [self.output / "source_inventory.json", self.output.parent / "work" / "source_inventory.json", self.input_paths["plan"].parent / "source_inventory.json"]
        for candidate in inventory_candidates:
            if candidate.is_file():
                try:
                    value = load_json(candidate)
                    if isinstance(value, dict):
                        self.source_inventory = value
                        break
                except Exception as error:
                    self.issue("source_inventory_invalid", plain_error(error))

    def issue(
        self, code: str, message: str, severity: str = "error", page_index: int | None = None,
    ) -> None:
        if page_index is not None and (
            not isinstance(page_index, int) or isinstance(page_index, bool) or page_index < 1
        ):
            message = f"{message} (invalid source page_index={page_index!r})"
            page_index = None
        item: dict[str, Any] = {"code": code, "message": message, "severity": severity}
        key: tuple[Any, ...] = (code, message, severity, page_index)
        if key in self.issue_keys:
            return
        self.issue_keys.add(key)
        if page_index is not None:
            item["page_index"] = page_index
            self.page_events.setdefault(page_index, []).append(item)
        self.issues.append(item)

    def _load_required(self, label: str, path: Path) -> Any:
        try:
            return load_json(path)
        except Exception as error:
            self.issue("input_unreadable", f"Cannot read required {label} JSON '{path}': {plain_error(error)}")
            return {}

    def _valid_page_dicts(self, values: list[Any], label: str) -> dict[int, dict[str, Any]]:
        result: dict[int, dict[str, Any]] = {}
        for position, value in enumerate(values):
            if not isinstance(value, dict) or not isinstance(value.get("page_index"), int) or isinstance(value.get("page_index"), bool) or value["page_index"] < 1:
                self.issue("invalid_page_index", f"{label}[{position}] lacks a positive integer page_index")
                continue
            page = value["page_index"]
            if page in result:
                self.issue("duplicate_page_index", f"{label} repeats page {page}", page_index=page)
            else:
                result[page] = value
        return result

    def _path_ref(self, path: Path | None) -> str | None:
        return relative_or_absolute(path, self.output) if path is not None else None

    def _resolve_input(self, raw: Any, extra_bases: Iterable[Path] = ()) -> Path | None:
        if not isinstance(raw, (str, os.PathLike)) or not str(raw).strip():
            return None
        try:
            return resolve_existing(raw, [*extra_bases, *self.bases])
        except (SkillError, TypeError, ValueError, OSError):
            return None

    def _schema_errors(self, schema_name: str, value: Any) -> list[str]:
        try:
            import jsonschema  # type: ignore[import-not-found]
        except ImportError:
            return []
        schema_dir = Path(__file__).resolve().parent.parent / "references"
        schema_path = schema_dir / schema_name
        try:
            schema = load_json(schema_path)
            store = {}
            for path in schema_dir.glob("*_schema.json"):
                loaded = load_json(path)
                store[path.name] = loaded
                store[path.resolve().as_uri()] = loaded
            resolver = jsonschema.RefResolver(base_uri=schema_path.resolve().as_uri(), store=store)
            validator = jsonschema.Draft202012Validator(schema, resolver=resolver)
            return [f"{schema_name} {'/'.join(str(part) for part in error.absolute_path)}: {error.message}" for error in sorted(validator.iter_errors(value), key=lambda item: "/".join(str(part) for part in item.absolute_path))]
        except Exception as error:
            return [f"{schema_name} validator execution failed: {plain_error(error)}"]

    def _validate_input_schemas(self) -> None:
        if importlib.util.find_spec("jsonschema") is None:
            self.issue("schema_validator_unavailable", "jsonschema is unavailable; built-in cross-field checks ran, but external Draft 2020-12 validation is not claimed", "info")
            return
        for schema_name, value in (("template_spec_schema.json", self.spec), ("deck_plan_schema.json", self.plan), ("content_layout_map_schema.json", self.content_map), ("font_map_schema.json", self.font_map), ("evidence_map_schema.json", self.evidence_map)):
            for message in self._schema_errors(schema_name, value):
                self.issue("schema_validation", message)

    def _validate_inputs(self) -> None:
        if self.case.get("case_id") and self.plan.get("case_id") and str(self.case.get("case_id")) != str(self.plan.get("case_id")):
            self.issue("case_id_mismatch", f"case.case_id={self.case.get('case_id')!r} differs from deck_plan.case_id={self.plan.get('case_id')!r}")
        contract = self.case.get("output_contract", {}) if isinstance(self.case.get("output_contract"), dict) else {}
        for key in sorted(RESULT_GENERATED_KEYS & set(contract)):
            self.issue("output_contract_key_collision", f"Original output_contract key {key!r} collides with a required result field; original remains in output_contract and conflict list", page_index=None)
        try:
            validate_plan(self.plan)
        except Exception as error:
            self.issue("plan_contract", plain_error(error))
        expected = list(range(1, len(self.plan_slides) + 1))
        if [item.get("page_index") if isinstance(item, dict) else None for item in self.plan_slides] != expected:
            self.issue("plan_page_order", "deck_plan slide page_index values must be consecutive and one-based")
        if [item.get("page_index") if isinstance(item, dict) else None for item in self.map_pages] != expected:
            self.issue("content_map_page_order", "content_layout_map pages must exactly follow the one-based deck_plan page order")
        if self.content_map.get("coordinate_unit") != "emu":
            self.issue("content_map_units", "content_layout_map.coordinate_unit must be 'emu'")
        for plan in self.plan_slides:
            if not isinstance(plan, dict):
                continue
            page = plan.get("page_index")
            expected_source = plan.get("source_page_index", page) if self.plan.get("mode") in {"migration", "repair"} and plan.get("action") != "create" else None
            if isinstance(page, int) and self.map_by_page.get(page, {}).get("source_page_index") != expected_source:
                self.issue("source_page_mapping_mismatch", f"content_layout_map source_page_index must be {expected_source}", page_index=page)
        maximum = self.plan.get("constraints", {}).get("max_slides") if isinstance(self.plan.get("constraints"), dict) else None
        if isinstance(maximum, int) and not isinstance(maximum, bool) and len(self.plan_slides) > maximum:
            self.issue("max_slides", f"Planned page count {len(self.plan_slides)} exceeds max_slides={maximum}")
        self._check_evidence()
        self._validate_input_schemas()
        self._carry_forward_issues()

    def _check_evidence(self) -> None:
        for slide in self.plan_slides:
            if not isinstance(slide, dict):
                continue
            scientific_content = slide.get("scientific_content") is not False and (slide.get("kind") in {"problem", "methods", "results", "figure", "table", "conclusion"} or (slide.get("kind") not in {"cover", "closing"} and bool(slide.get("body") or slide.get("figures") or slide.get("tables"))))
            if scientific_content and not slide.get("evidence"):
                self.issue("missing_evidence", "Scientific body/figure/table content has no evidence entries", page_index=slide.get("page_index"))
        planned = [
            item for slide in self.plan_slides if isinstance(slide, dict)
            for item in (slide.get("evidence", []) if isinstance(slide.get("evidence"), list) else [])
        ]
        actual = self.evidence_map.get("evidence")
        if not isinstance(actual, list):
            self.issue("evidence_map_contract", "evidence_map.evidence must be an array")
            return
        if actual != planned:
            self.issue("evidence_plan_mismatch", "evidence_map.evidence is not exactly the ordered flattening of deck_plan.slides[].evidence")
            for page in sorted(set(self.plan_by_page) | {item.get("page_index") for item in actual if isinstance(item, dict) and isinstance(item.get("page_index"), int)}):
                expected_page = self.plan_by_page.get(page, {}).get("evidence", [])
                actual_page = [item for item in actual if isinstance(item, dict) and item.get("page_index") == page]
                if actual_page != expected_page:
                    self.issue("evidence_page_mismatch", "Evidence entries differ from deck_plan for this page", page_index=page)
        required = {"page_index", "claim", "source_type", "source_ref", "quote", "confidence", "check"}
        for position, item in enumerate(actual):
            if not isinstance(item, dict) or set(item) != required:
                self.issue("evidence_item_contract", f"evidence_map.evidence[{position}] must contain exactly the seven schema fields")
                continue
            page = item.get("page_index") if isinstance(item.get("page_index"), int) else None
            if page not in self.plan_by_page:
                self.issue("evidence_unknown_page", f"Evidence item {position} refers to a missing plan page", page_index=page)
            if item.get("source_type") not in {"figure", "table", "equation", "section", "data"}:
                self.issue("evidence_source_type", f"Evidence item {position} has an invalid source_type", page_index=page)
            if item.get("check") not in {"pass", "warn", "fail"}:
                self.issue("evidence_check", f"Evidence item {position} has an invalid check", page_index=page)
            elif item["check"] != "pass":
                self.issue("evidence_item_unresolved", f"Evidence item {position} is marked {item['check']}", "warning" if item["check"] == "warn" else "error", page)
        self._verify_evidence_sources()

    def _verify_evidence_sources(self) -> None:
        entries = self.evidence_map.get("evidence", []) if isinstance(self.evidence_map.get("evidence"), list) else []
        if not entries:
            return
        inputs = self.source_inventory.get("inputs", []) if isinstance(self.source_inventory.get("inputs"), list) else []
        if not inputs:
            self.issue("source_inventory_missing", "Evidence cannot be source-verified without the actual source_inventory.json")
            return

        def read_candidate(raw: Any) -> str | None:
            path = self._resolve_input(raw)
            if path is None:
                return None
            try:
                return path.read_text(encoding="utf-8-sig")
            except Exception:
                return None

        for position, item in enumerate(entries):
            if not isinstance(item, dict):
                continue
            raw_ref = str(item.get("source_ref", ""))
            ref = raw_ref.casefold()
            records = [record for record in inputs if isinstance(record, dict) and isinstance(record.get("path"), str) and record.get("role") != "template"]
            full_matches = [record for record in records if str(Path(record["path"]).resolve(strict=False)).casefold() in ref]
            if full_matches:
                matches = full_matches
            else:
                matches = []
                for record in records:
                    filename = Path(record["path"]).name.casefold()
                    if re.search(r"(?<![\w.-])" + re.escape(filename) + r"(?![\w.-])", ref):
                        matches.append(record)
            if len(matches) != 1:
                code = "evidence_source_ambiguous" if matches else "evidence_source_unresolved"
                self.issue(code, f"Evidence {position} source_ref must resolve to exactly one declared input: {raw_ref}", page_index=item.get("page_index"))
                continue
            record = matches[0]
            quote = str(item.get("quote", ""))
            if not quote and not isinstance(record.get("pdf"), dict) and Path(record["path"]).suffix.casefold() != ".pdf":
                if item.get("source_type") not in {"figure", "table", "data"}:
                    self.issue("evidence_quote_missing", "Section/equation evidence needs a verbatim short quote", "warning", item.get("page_index"))
                continue
            texts: list[str] = []
            pdf = record.get("pdf", {}) if isinstance(record.get("pdf"), dict) else {}
            if pdf:
                cited_pages: set[int] = set()
                for match in re.finditer(r"(?:\bpp?\s*\.?\s*|\bpage\s*\.?\s*|第\s*)(\d+)(?:\s*(?:[-–]|至|到)\s*(\d+))?\s*(?:页)?", ref):
                    first = int(match.group(1))
                    last = int(match.group(2)) if match.group(2) else first
                    if last < first or last - first > 20:
                        continue
                    cited_pages.update(range(first, last + 1))
                if not cited_pages:
                    self.issue("evidence_page_missing", f"PDF evidence {position} must cite an explicit source page", page_index=item.get("page_index"))
                    continue
                page_records = pdf.get("pages", []) if isinstance(pdf.get("pages"), list) else []
                selected_pages = []
                for page_number in sorted(cited_pages):
                    page_matches = [page for page in page_records if isinstance(page, dict) and page.get("page_index") == page_number]
                    if len(page_matches) != 1:
                        self.issue("evidence_page_invalid", f"Evidence {position} cited PDF page {page_number} is absent or ambiguous", page_index=item.get("page_index"))
                        continue
                    selected_pages.append(page_matches[0])
                if not quote:
                    if item.get("source_type") not in {"figure", "table", "data"}:
                        self.issue("evidence_quote_missing", "Section/equation evidence needs a verbatim short quote even with a valid cited page", "warning", item.get("page_index"))
                    continue
                for page_record in selected_pages:
                    for key in ("ocr_text_path", "text_path"):
                        text = read_candidate(page_record.get(key))
                        if text is not None:
                            texts.append(text)
                if not texts:
                    aggregate = read_candidate(pdf.get("text_path"))
                    if aggregate:
                        markers = list(re.finditer(r"===== SOURCE PAGE (\d+) =====", aggregate))
                        for index, marker in enumerate(markers):
                            if int(marker.group(1)) in cited_pages:
                                end = markers[index + 1].start() if index + 1 < len(markers) else len(aggregate)
                                texts.append(aggregate[marker.end():end])
            else:
                for key in ("ocr_text_path", "text_path"):
                    text = read_candidate(record.get(key))
                    if text is not None:
                        texts.append(text)
                raw_path = self._resolve_input(record.get("path"))
                if raw_path is not None and raw_path.suffix.casefold() in {".txt", ".md", ".csv", ".tsv", ".json"}:
                    text = read_candidate(raw_path)
                    if text is not None:
                        texts.append(text)
            if not texts:
                self.issue("evidence_text_unavailable", f"No cited-page source/OCR text is available for evidence {position}", page_index=item.get("page_index"))
            elif not any(searchable_text(quote) in searchable_text(text) for text in texts):
                self.issue("evidence_quote_mismatch", f"Evidence {position} quote is not found on the cited page(s) of the unique matched source", page_index=item.get("page_index"))

    def _carry_forward_issues(self) -> None:
        for label, value in (
            ("content_layout_map", self.content_map), ("font_map", self.font_map),
            ("evidence_map", self.evidence_map),
        ):
            for source in value.get("issues", []) if isinstance(value.get("issues"), list) else []:
                if not isinstance(source, dict):
                    continue
                severity = source.get("severity") if source.get("severity") in {"info", "warning", "error"} else "error"
                page = source.get("page_index") if isinstance(source.get("page_index"), int) else None
                code = str(source.get("code") or "upstream_issue")
                message = f"{label}: {source.get('message', code)}"
                self.issue(code, message, severity, page)
                if page is not None and severity == "error":
                    if code == "text_overflow":
                        self.text_overflow_pages.add(page)
                    if code == "image_missing":
                        self.image_missing_pages.add(page)
        for page, item in self.map_by_page.items():
            check = item.get("check")
            if check == "fail":
                self.issue("content_map_page_fail", "content_layout_map marks this page fail", page_index=page)
            elif check == "warn":
                self.issue("content_map_page_warn", "content_layout_map marks this page warn", "warning", page)
            elif check != "pass":
                self.issue("content_map_page_check", "content_layout_map page check must be pass/warn/fail", page_index=page)
            fallbacks = item.get("fallbacks", []) if isinstance(item.get("fallbacks"), list) else []
            if fallbacks and check == "pass":
                self.issue("fallback_status_mismatch", "Page has non-benign layout fallbacks but is marked pass", page_index=page)
        for contrast in self.font_map.get("color_contrast", []) if isinstance(self.font_map.get("color_contrast"), list) else []:
            if isinstance(contrast, dict) and contrast.get("check") == "fail":
                self.issue("color_contrast", f"Font color contrast failed for role {contrast.get('role')}")

    def _open_deck(self) -> None:
        if not self.deck_path.is_file():
            self.issue("pptx_missing", f"Editable PPTX does not exist: {self.deck_path}")
            return
        try:
            with zipfile.ZipFile(self.deck_path) as archive:
                bad = archive.testzip()
                if bad is not None:
                    raise SkillError(f"CRC failure in ZIP member {bad}")
                self.deck_zip_names = set(archive.namelist())
                required = {"[Content_Types].xml", "ppt/presentation.xml", "ppt/_rels/presentation.xml.rels"}
                missing = sorted(required - self.deck_zip_names)
                if missing:
                    raise SkillError(f"PPTX package lacks required parts: {missing}")
            self.prs = Presentation(str(self.deck_path))
            # Force slide, layout, and master relationship resolution now.
            for slide in self.prs.slides:
                _ = slide.slide_layout.slide_master.part.partname
            self.deck_readable = True
        except Exception as error:
            self.prs = None
            self.deck_readable = False
            self.issue("pptx_integrity", f"PPTX reopen/ZIP integrity check failed: {plain_error(error)}")
            return
        actual = len(self.prs.slides)
        if actual != len(self.plan_slides):
            self.issue("pptx_page_count", f"PPTX has {actual} slides but deck_plan has {len(self.plan_slides)}")
        if actual != len(self.map_pages):
            self.issue("content_map_page_count", f"PPTX has {actual} slides but content_layout_map has {len(self.map_pages)}")
        maximum = self.plan.get("constraints", {}).get("max_slides") if isinstance(self.plan.get("constraints"), dict) else None
        if isinstance(maximum, int) and not isinstance(maximum, bool) and actual > maximum:
            self.issue("max_slides", f"PPTX page count {actual} exceeds max_slides={maximum}")

    def _check_font_embedding(self) -> None:
        if not self.deck_readable:
            return
        try:
            actual = inspect_pptx_font_embedding(self.deck_path)
        except Exception as error:
            self.issue("font_embedding_check", plain_error(error))
            return
        claimed = self.font_map.get("embedding")
        if not isinstance(claimed, dict):
            self.issue("font_embedding_contract", "font_map.embedding is required to distinguish installed, embeddable, and actually embedded fonts")
            return
        if claimed.get("required_by_task") is True and actual.get("status") != "embedded":
            self.issue("font_embedding_required", "Task requires embedded fonts but actual PPTX package does not contain a complete embedded font list")
        if claimed.get("status") == "embedded" and actual.get("status") != "embedded":
            self.issue("font_embedding_mismatch", "font_map claims embedded fonts but package parts/relationships do not verify them")
        if claimed.get("status") == "not_embedded" and actual.get("status") != "not_embedded":
            self.issue("font_embedding_mismatch", "font_map claims not_embedded but actual package contains embedded font parts", "warning")

    def _load_render_manifest(self) -> None:
        raw = self.args.render_manifest
        candidate = resolved(raw) if raw else self.output / "render_manifest.json"
        if not candidate.is_file() and raw:
            alternate = self._resolve_input(raw, [self.output])
            candidate = alternate or candidate
        self.manifest_path = candidate
        if not candidate.is_file():
            self.issue("render_manifest_missing", "render_manifest.json is unavailable; no direct-PPTX render comparison can be claimed")
            return
        try:
            value = load_json(candidate)
            if not isinstance(value, dict):
                raise SkillError("render manifest root is not an object")
            self.manifest = value
        except Exception as error:
            self.issue("render_manifest_invalid", f"Cannot read render manifest: {plain_error(error)}")
            return
        if self.manifest.get("status") == "failed" or self.manifest.get("overall_status") == "failed":
            self.issue("render_manifest_failed", "The renderer reported failed export status")
        elif self.manifest.get("status") == "partial" or self.manifest.get("overall_status") == "partial":
            self.issue("render_manifest_partial", "The renderer reported partial export status; final delivery cannot be upgraded to success", "warning")
        for message in self.manifest.get("errors", []) if isinstance(self.manifest.get("errors"), list) else []:
            self.issue("renderer_diagnostic", f"Renderer: {message}", "warning")

    def _verify_render_provenance(self) -> None:
        if self.manifest_path is None:
            return
        for key, path in (("pptx", self.deck_path), ("pdf", self._manifest_file("pdf"))):
            if path is None or not path.is_file():
                continue
            expected = self.manifest.get(f"{key}_sha256")
            if not isinstance(expected, str):
                self.issue("render_provenance_missing", f"render_manifest lacks {key}_sha256; stale export evidence cannot be excluded")
                continue
            try:
                if sha256_file(path) != expected:
                    self.issue("render_provenance_mismatch", f"Current {key} SHA-256 differs from render_manifest; rerender is required")
            except OSError as error:
                self.issue("render_provenance_hash", plain_error(error))
        for key, directory in (("pptx_png", self._manifest_file("pptx_png_dir")), ("pdf_png", self._manifest_file("pdf_png_dir"))):
            if directory is None or not directory.is_dir():
                continue
            expected = self.manifest.get(f"{key}_sha256")
            if not isinstance(expected, dict):
                self.issue("render_provenance_missing", f"render_manifest lacks per-page {key} hashes")
                continue
            for path in sorted(directory.glob("page_*.png")):
                if expected.get(path.name) != sha256_file(path):
                    self.issue("render_provenance_mismatch", f"Current {key}/{path.name} hash differs from render_manifest")
        text_path = self._manifest_file("text_metrics")
        if text_path is not None and text_path.is_file():
            expected = self.manifest.get("text_metrics_sha256")
            if not isinstance(expected, str) or sha256_file(text_path) != expected:
                self.issue("render_provenance_mismatch", "Text metrics are missing a matching render_manifest SHA-256")

    def _load_text_metrics(self) -> None:
        path = self._manifest_file("text_metrics")
        if path is None or not path.is_file():
            self.issue("text_render_metrics_unavailable", "Actual renderer text-bound metrics are unavailable; text_overflow_basis will identify the estimator/PDF evidence", "info")
            return
        try:
            payload = load_json(path)
            entries = payload.get("metrics", []) if isinstance(payload, dict) else []
            if not isinstance(entries, list):
                raise SkillError("text metrics metrics field is not an array")
            for record in entries:
                if not isinstance(record, dict) or not isinstance(record.get("page_index"), int) or not isinstance(record.get("shape_name"), str):
                    raise SkillError("invalid text metric record")
                page = record["page_index"]
                self.text_metrics_by_page.setdefault(page, {})[record["shape_name"]] = record
                if record.get("text_overflow") is True:
                    self.text_overflow_pages.add(page)
                    self.issue("rendered_text_overflow", f"Renderer measured text overflow in {record['shape_name']}: bound={record.get('bound_width_pt')}x{record.get('bound_height_pt')} pt, available={record.get('available_width_pt')}x{record.get('available_height_pt')} pt", page_index=page)
        except Exception as error:
            self.issue("text_metrics_invalid", plain_error(error))

    def _check_text_metric_coverage(self) -> None:
        if not self.text_metrics_by_page or not self.deck_readable:
            return
        for page, slide in enumerate(self.prs.slides, start=1):
            actual = self.text_metrics_by_page.get(page, {})
            expected = set()
            table_prefixes = []
            for shape in slide.shapes:
                name = str(shape.name)
                if name.startswith("GEN_") and getattr(shape, "has_text_frame", False) and normalized_text(shape_text(shape)):
                    expected.add(name)
                if name.startswith("GEN_TABLE_") and getattr(shape, "has_table", False):
                    table_prefixes.append(name + "/R")
            missing = sorted(expected - set(actual))
            table_missing = [prefix for prefix in table_prefixes if not any(name.startswith(prefix) for name in actual)]
            if not missing and not table_missing and (expected or table_prefixes):
                self.text_metric_complete_pages.add(page)
            if missing or table_missing:
                self.issue("text_metric_coverage", f"Renderer text-bound metrics missing for {missing + table_missing}", "warning", page)

    def _manifest_file(self, key: str) -> Path | None:
        raw = self.manifest.get(key)
        if not isinstance(raw, str) or not raw:
            return None
        path = Path(raw).expanduser()
        candidates = [path] if path.is_absolute() else [
            (self.manifest_path.parent if self.manifest_path else self.output) / path,
            self.output / path, self.deck_path.parent / path,
        ]
        for candidate in candidates:
            resolved_candidate = candidate.resolve(strict=False)
            if resolved_candidate.exists():
                return resolved_candidate
        return candidates[0].resolve(strict=False)

    def _read_pdf(self) -> None:
        self.pdf_path = self._manifest_file("pdf")
        if self.pdf_path is not None and not self.pdf_path.is_file():
            self.issue("pdf_manifest_path", f"Manifest PDF does not exist: {self.pdf_path}")
            self.pdf_path = None
        if self.pdf_path is None:
            candidates = [self.output / f"{self.deck_path.stem}.pdf"]
            if self.case_id != self.deck_path.stem:
                candidates.append(self.output / f"{self.case_id}.pdf")
            candidates.append(self.deck_path.with_suffix(".pdf"))
            self.pdf_path = next((path for path in candidates if path.is_file()), None)
        if self.pdf_path is None:
            self.issue("pdf_missing", "No readable exported PDF was found")
            return
        try:
            try:
                import pymupdf as fitz  # type: ignore[import-not-found]
            except ImportError:
                import fitz  # type: ignore[import-not-found,no-redef]
            document = fitz.open(str(self.pdf_path))
            try:
                if getattr(document, "needs_pass", False):
                    raise SkillError("PDF requires a password")
                self.pdf_count = int(document.page_count)
                self.pdf_texts = [document.load_page(index).get_text("text", sort=True) for index in range(self.pdf_count)]
            finally:
                document.close()
        except Exception as error:
            self.pdf_count = 0
            self.pdf_texts = []
            self.issue("pdf_unreadable", f"Cannot reopen/read exported PDF '{self.pdf_path}': {plain_error(error)}")
            return
        if self.deck_readable and self.pdf_count != len(self.prs.slides):
            self.issue("pdf_page_count", f"PDF has {self.pdf_count} pages but PPTX has {len(self.prs.slides)}")
        if self.pdf_count != len(self.plan_slides):
            self.issue("pdf_plan_page_count", f"PDF has {self.pdf_count} pages but deck_plan has {len(self.plan_slides)}")
        manifest_count = self.manifest.get("page_count")
        if self.manifest and manifest_count != self.pdf_count:
            self.issue("render_manifest_page_count", f"render_manifest.page_count={manifest_count!r} differs from reopened PDF page count={self.pdf_count}")

    def _png_pages(self, directory: Path | None, label: str) -> set[int]:
        if directory is None or not directory.is_dir():
            return set()
        pages: set[int] = set()
        try:
            files = sorted(directory.glob("page_*.png"), key=lambda path: path.name)
        except OSError as error:
            self.issue("png_directory", f"Cannot list {label} PNGs: {plain_error(error)}")
            return set()
        for path in files:
            match = re.fullmatch(r"page_(\d+)\.png", path.name)
            if not match or int(match.group(1)) < 1:
                self.issue("png_page_name", f"Unrecognized {label} page PNG name: {path.name}")
                continue
            page = int(match.group(1))
            if page in pages:
                self.issue("png_page_duplicate", f"Multiple {label} PNG names resolve to page {page}", page_index=page)
            pages.add(page)
        return pages

    def _configure_pngs(self) -> None:
        declared_pptx = self._manifest_file("pptx_png_dir")
        self.pdf_png_dir = self._manifest_file("pdf_png_dir")
        if self.pdf_png_dir is None:
            fallback = self.output / "pdf_png"
            self.pdf_png_dir = fallback if fallback.is_dir() else None
        manifest_deck = self._manifest_file("pptx")
        manifest_pdf = self._manifest_file("pdf")
        sources_match = bool(
            manifest_deck is not None and manifest_deck.is_file()
            and manifest_deck.resolve() == self.deck_path.resolve()
            and manifest_pdf is not None and manifest_pdf.is_file()
            and self.pdf_path is not None and manifest_pdf.resolve() == self.pdf_path.resolve()
        )
        if self.manifest and not sources_match:
            self.issue("render_source_mismatch", "Manifest PPTX/PDF paths do not both resolve to the deck and PDF being checked")
        self.direct_ready = bool(
            self.manifest and self.manifest.get("direct_pptx_render") is True
            and sources_match
            and declared_pptx is not None and declared_pptx.is_dir()
            and self.pdf_png_dir is not None and self.pdf_png_dir.is_dir()
        )
        if self.direct_ready and declared_pptx.resolve() == self.pdf_png_dir.resolve():
            self.issue("render_source_alias", "pptx_png_dir and pdf_png_dir must not identify the same directory")
            self.direct_ready = False
        if self.direct_ready:
            self.pptx_png_dir = declared_pptx
        else:
            self.pptx_png_dir = None
            self.issue("direct_pptx_png_unavailable", "A complete, manifest-declared direct PPTX PNG set is unavailable; PDF PNGs are not substituted")
        if self.pdf_png_dir is None or not self.pdf_png_dir.is_dir():
            self.issue("pdf_png_unavailable", "The manifest-declared PDF PNG directory is unavailable")
        self.pptx_png_pages = self._png_pages(self.pptx_png_dir, "direct PPTX")
        self.pdf_png_pages = self._png_pages(self.pdf_png_dir, "PDF")

    def _make_page_universe(self) -> None:
        pages = set(self.plan_by_page) | set(self.map_by_page) | self.pptx_png_pages | self.pdf_png_pages
        if self.deck_readable:
            pages |= set(range(1, len(self.prs.slides) + 1))
        pages |= set(range(1, self.pdf_count + 1))
        self.pages = sorted(pages)
        if not self.pages:
            self.issue("no_pages", "No pages can be checked from PPTX, plan, map, PDF, or manifest")

    def _spec_layout(self, partname: str, name: str) -> dict[str, Any] | None:
        layouts = self.spec.get("layouts", []) if isinstance(self.spec.get("layouts"), list) else []
        matches = [item for item in layouts if isinstance(item, dict) and item.get("partname") == partname]
        if len(matches) == 1:
            return matches[0]
        # Read-only compatibility with the nested reference schema.  Current
        # inspect_template output always takes the partname branch above.
        nested = []
        masters = self.spec.get("masters", []) if isinstance(self.spec.get("masters"), list) else []
        for master_position, master in enumerate(masters):
            if not isinstance(master, dict):
                continue
            for layout in master.get("layouts", []) if isinstance(master.get("layouts"), list) else []:
                if isinstance(layout, dict) and layout.get("name") == name:
                    item = copy.deepcopy(layout)
                    item.setdefault("index", item.get("layout_index"))
                    item.setdefault("master_index", master.get("master_index", master.get("index", master_position)))
                    nested.append(item)
        return nested[0] if len(nested) == 1 else None

    def _check_layout(self, page: int, slide: Any, plan: dict[str, Any], mapped: dict[str, Any]) -> None:
        try:
            layout = slide.slide_layout
            master = layout.slide_master
            name = str(layout.name)
            self.layout_names[page] = name
            partname = str(layout.part.partname)
            layout_rels = [rel for rel in slide.part.rels.values() if rel.reltype == RT.SLIDE_LAYOUT and not rel.is_external]
            master_rels = [rel for rel in layout.part.rels.values() if rel.reltype == RT.SLIDE_MASTER and not rel.is_external]
            if len(layout_rels) != 1 or layout_rels[0].target_part != layout.part:
                self.issue("slide_layout_relationship", "Slide does not have exactly one valid internal slide-layout relationship", page_index=page)
            if len(master_rels) != 1 or master_rels[0].target_part != master.part:
                self.issue("layout_master_relationship", "Layout does not have exactly one valid internal slide-master relationship", page_index=page)
            masters = list(self.prs.slide_masters)
            master_indices = [index for index, item in enumerate(masters) if item.part == master.part]
            if len(master_indices) != 1:
                self.issue("master_membership", "Actual slide master is not present exactly once in presentation slide_masters", page_index=page)
                master_index = None
            else:
                master_index = master_indices[0]
            spec_layout = self._spec_layout(partname, name)
            if spec_layout is None:
                self.issue("layout_absent_from_spec", f"Actual layout {name} ({partname}) is absent or ambiguous in template_spec", page_index=page)
            map_layout = mapped.get("layout_used") if isinstance(mapped.get("layout_used"), dict) else {}
            if map_layout.get("name") != name:
                self.issue("layout_name_mismatch", f"Actual layout '{name}' differs from content_layout_map '{map_layout.get('name')}'", page_index=page)
            if spec_layout is not None and map_layout.get("index") != spec_layout.get("index"):
                self.issue("layout_index_mismatch", "content_layout_map layout index differs from the actual template_spec layout", page_index=page)
            if master_index is not None and map_layout.get("master_index", master_index) != master_index:
                self.issue("layout_master_mismatch", "content_layout_map master_index differs from the actual layout-master chain", page_index=page)
            requested = plan.get("layout")
            if isinstance(requested, dict):
                if requested.get("name") is not None and requested.get("name") != name:
                    self.issue("plan_layout_name", "Actual layout name differs from explicit deck_plan layout", page_index=page)
                if spec_layout is not None and requested.get("index") is not None and requested.get("index") != spec_layout.get("index"):
                    self.issue("plan_layout_index", "Actual layout index differs from explicit deck_plan layout", page_index=page)
                if master_index is not None and requested.get("master_index") is not None and requested.get("master_index") != master_index:
                    self.issue("plan_layout_master", "Actual master index differs from explicit deck_plan layout", page_index=page)
            if plan.get("action") in {"create", "migrate"} and slide._element.cSld.get("name") != plan.get("slide_id"):
                self.issue("slide_identity", "Created/migrated slide cSld name differs from deck_plan.slide_id", page_index=page)
        except Exception as error:
            self.issue("layout_resolution", f"Unable to resolve actual slide-layout-master chain: {plain_error(error)}", page_index=page)

    def _placement(self, mapped: dict[str, Any], field: str, content_path: str | None = None) -> dict[str, Any] | None:
        placements = mapped.get("placements", []) if isinstance(mapped.get("placements"), list) else []
        matches = [
            item for item in placements if isinstance(item, dict) and item.get("field") == field
            and (content_path is None or item.get("content_path") == content_path)
        ]
        return matches[0] if len(matches) == 1 else None

    def _shape_for_placement(self, slide: Any, placement: dict[str, Any] | None) -> Any | None:
        if placement is None:
            return None
        shapes = list(slide.shapes)
        matches = []
        if placement.get("target_type") == "placeholder":
            matches = [
                shape for shape in shapes if shape.is_placeholder
                and int(shape.placeholder_format.idx) == placement.get("placeholder_index")
            ]
        if not matches and placement.get("bounds") is not None:
            matches = [shape for shape in shapes if shape_bounds(shape) == placement.get("bounds")]
        return matches[0] if len(matches) == 1 else None

    def _named_shape(self, slide: Any, name: str) -> Any | None:
        matches = [shape for shape in slide.shapes if str(shape.name) == name]
        return matches[0] if len(matches) == 1 else None

    def _check_inheritance(self, page: int, slide: Any, plan: dict[str, Any], mapped: dict[str, Any]) -> None:
        claimed = mapped.get("placeholder_inherited") is True
        if mapped.get("placeholder_inherited") not in {True, False}:
            self.issue("placeholder_flag", "content_layout_map.placeholder_inherited must be boolean", page_index=page)
        valid_key_placeholder = False
        for placement in mapped.get("placements", []) if isinstance(mapped.get("placements"), list) else []:
            if not isinstance(placement, dict):
                continue
            if placement.get("target_type") != "placeholder":
                continue
            shape = self._shape_for_placement(slide, placement)
            if shape is None or not shape.is_placeholder:
                self.issue("placeholder_placement", f"Mapped placeholder {placement.get('content_path')} is absent or ambiguous", page_index=page)
                continue
            try:
                idx = int(shape.placeholder_format.idx)
                layout_indices = {int(item.placeholder_format.idx) for item in slide.slide_layout.placeholders}
                if idx not in layout_indices:
                    self.issue("placeholder_layout_link", f"Placeholder idx {idx} has no matching layout placeholder", page_index=page)
            except Exception as error:
                self.issue("placeholder_metadata", plain_error(error), page_index=page)
            if placement.get("field") in {"title", "subtitle", "body"} and normalized_text(shape_text(shape)):
                valid_key_placeholder = True
        if self.plan.get("mode") == "repair":
            actual = any(shape.is_placeholder and enum_name(shape.placeholder_format.type) in {"TITLE", "CENTER_TITLE", "SUBTITLE", "BODY", "OBJECT", "TEXT"} and normalized_text(shape_text(shape)) for shape in slide.placeholders)
        else:
            actual = claimed and valid_key_placeholder
        if claimed and not actual:
            self.issue("placeholder_inheritance_unproven", "content_layout_map claims key placeholder inheritance, but no matching populated real placeholder verifies it", page_index=page)
        if not actual:
            self.issue("placeholder_fallback", "No verified populated key placeholder inheritance is present", "warning", page)
        self.inherited[page] = bool(actual)

    def _body_shapes(self, page: int, slide: Any, mapped: dict[str, Any]) -> list[Any]:
        generated = self._named_shape(slide, f"GEN_BODY_{page:03d}")
        if generated is not None:
            return [generated]
        placed = self._shape_for_placement(slide, self._placement(mapped, "body", f"/slides/{page-1}/body"))
        if placed is not None:
            return [placed]
        title = slide.shapes.title
        result = []
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            if title is not None and shape.shape_id == title.shape_id:
                continue
            placeholder = enum_name(shape.placeholder_format.type) if shape.is_placeholder else ""
            if placeholder in PLACEHOLDER_NAMES or str(shape.name).startswith(("GEN_FOOTER_", "GEN_PAGE_NUMBER_", "GEN_CAPTION_", "GEN_TABLE_CAPTION_", "GEN_SUBTITLE_")):
                continue
            if normalized_text(shape_text(shape)):
                result.append(shape)
        return result

    def _expect_editable(self, page: int, shape: Any | None, expected: Any, label: str) -> None:
        if not normalized_text(expected):
            return
        if shape is None or not getattr(shape, "has_text_frame", False):
            self.issue("editable_text_missing", f"Planned {label} is not present in a unique editable text shape", page_index=page)
            return
        actual = shape_text(shape)
        if normalized_text(actual) != normalized_text(expected):
            self.issue("plan_text_mismatch", f"Actual editable {label} text differs from deck_plan after whitespace normalization", page_index=page)

    def _check_text(self, page: int, slide: Any, plan: dict[str, Any], mapped: dict[str, Any]) -> None:
        if self.plan.get("mode") == "repair" and plan.get("action") == "keep":
            return
        title_shape = self._named_shape(slide, f"GEN_TITLE_{page:03d}")
        if title_shape is None:
            title_shape = self._shape_for_placement(slide, self._placement(mapped, "title", f"/slides/{page-1}/title"))
        if title_shape is None:
            title_shape = slide.shapes.title
        self._expect_editable(page, title_shape, plan.get("title"), "title")
        body = plan.get("body", []) if isinstance(plan.get("body"), list) else []
        if body:
            shapes = self._body_shapes(page, slide, mapped)
            expected = "\n".join(str(item.get("text", "")) for item in body if isinstance(item, dict))
            if not shapes:
                self.issue("editable_text_missing", "Planned body has no editable text shape", page_index=page)
            else:
                actual = "\n".join(shape_text(shape) for shape in shapes)
                if normalized_text(actual) != normalized_text(expected):
                    self.issue("plan_text_mismatch", "Actual editable body text differs from ordered deck_plan body items after whitespace normalization", page_index=page)
        subtitle = self._named_shape(slide, f"GEN_SUBTITLE_{page:03d}")
        if subtitle is None:
            subtitle = self._shape_for_placement(slide, self._placement(mapped, "subtitle", f"/slides/{page-1}/subtitle"))
        self._expect_editable(page, subtitle, plan.get("subtitle"), "subtitle")
        caption_items = [(f"figure {index} caption", figure.get("caption")) for index, figure in enumerate(plan.get("figures", []) if isinstance(plan.get("figures"), list) else []) if isinstance(figure, dict)]
        caption_items += [(f"table {index} caption", table.get("caption")) for index, table in enumerate(plan.get("tables", []) if isinstance(plan.get("tables"), list) else []) if isinstance(table, dict)]
        for label, expected_caption in caption_items:
            if normalized_text(expected_caption) and not any(getattr(shape, "has_text_frame", False) and normalized_text(shape_text(shape)) == normalized_text(expected_caption) for shape in slide.shapes):
                self.issue("editable_text_missing", f"Planned {label} is not present as editable text", page_index=page)
        for table_index, table in enumerate(plan.get("tables", []) if isinstance(plan.get("tables"), list) else []):
            shape = self._named_shape(slide, f"GEN_TABLE_{page:03d}_{table_index:02d}")
            if shape is None:
                shape = self._shape_for_placement(slide, self._placement(mapped, "tables", f"/slides/{page-1}/tables/{table_index}"))
            if shape is None or not getattr(shape, "has_table", False):
                self.issue("editable_table_missing", f"Planned table {table_index} is not a real editable PPTX table", page_index=page)
                continue
            expected_rows = [table.get("headers", [])] + table.get("rows", [])
            actual_rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
            normalized_actual = [[normalized_text(cell) for cell in row] for row in actual_rows]
            normalized_expected = [[normalized_text("" if cell is None else str(cell)) for cell in row] for row in expected_rows]
            if normalized_actual != normalized_expected:
                self.issue("table_text_mismatch", f"Editable table {table_index} cells differ from deck_plan", page_index=page)

    def _check_footer_number_notes(self, page: int, slide: Any, plan: dict[str, Any], mapped: dict[str, Any]) -> None:
        if self.plan.get("mode") == "repair" and plan.get("action") == "keep":
            return
        if plan.get("footer") is not None:
            footer = self._named_shape(slide, f"GEN_FOOTER_{page:03d}")
            if footer is None:
                footer = self._shape_for_placement(slide, self._placement(mapped, "footer", f"/slides/{page-1}/footer"))
            self._expect_editable(page, footer, plan.get("footer"), "footer")
        number = plan.get("page_number")
        number_shapes = [
            shape for shape in slide.shapes
            if str(shape.name).startswith("GEN_PAGE_NUMBER_")
            or (shape.is_placeholder and enum_name(shape.placeholder_format.type) == "SLIDE_NUMBER")
        ]
        if number is not None:
            matches = [shape for shape in number_shapes if normalized_text(shape_text(shape)) == normalized_text(str(number))]
            if len(matches) != 1 or len(number_shapes) != 1:
                self.issue("page_number", f"Expected exactly one displayed page number {number}; found {len(number_shapes)} page-number shapes and {len(matches)} matching values", page_index=page)
        elif any(str(shape.name).startswith("GEN_PAGE_NUMBER_") for shape in number_shapes):
            self.issue("unexpected_page_number", "A generated page number exists although deck_plan.page_number is null", page_index=page)
        if plan.get("notes") is not None:
            try:
                actual = slide.notes_slide.notes_text_frame.text
                misplaced = normalized_text(actual) != normalized_text(plan.get("notes"))
            except Exception:
                misplaced = True
            self.notes_misplaced[page] = misplaced
            if misplaced:
                self.issue("notes_misplaced", "Editable notes differ from deck_plan.notes", "warning", page)

    def _check_bounds_and_overlaps(self, page: int, slide: Any) -> None:
        shapes = list(slide.shapes)
        boxes = {shape.shape_id: shape_bounds(shape) for shape in shapes}
        width, height = int(self.prs.slide_width), int(self.prs.slide_height)
        for shape in shapes:
            box = boxes[shape.shape_id]
            if box is None:
                self.issue("bounds_unreadable", f"Cannot read bounds for shape '{shape.name}'", page_index=page)
                continue
            if box["width"] <= 0 or box["height"] <= 0 or box["left"] < 0 or box["top"] < 0 or box["left"] + box["width"] > width or box["top"] + box["height"] > height:
                self.issue("shape_out_of_bounds", f"Shape '{shape.name}' has invalid/out-of-slide bounds {box}", page_index=page)
                if getattr(shape, "has_text_frame", False) and normalized_text(shape_text(shape)):
                    self.text_overflow_pages.add(page)
        for left_index, first in enumerate(shapes):
            first_box = boxes[first.shape_id]
            if first_box is None:
                continue
            for second in shapes[left_index + 1:]:
                second_box = boxes[second.shape_id]
                if second_box is None or not (str(first.name).startswith("GEN_") or str(second.name).startswith("GEN_")):
                    continue
                dx, dy = intersection(first_box, second_box)
                if dx <= 0 or dy <= 0:
                    continue
                generated, other = (first, second) if str(first.name).startswith("GEN_") else (second, first)
                other_empty_placeholder = bool(
                    getattr(other, "is_placeholder", False) and not normalized_text(shape_text(other))
                )
                if other_empty_placeholder and str(generated.name).startswith("GEN_FIGURE_"):
                    continue
                self.issue("gen_unexpected_overlap", f"Unexpected overlap between '{first.name}' and '{second.name}' ({dx} x {dy} EMU)", page_index=page)

    def _role_for_shape(self, shape: Any, slide: Any) -> str:
        name = str(shape.name)
        for prefix, role in sorted(TEXT_ROLES.items(), key=lambda item: -len(item[0])):
            if name.startswith(prefix + "_"):
                return role
        title = slide.shapes.title
        if title is not None and shape.shape_id == title.shape_id:
            return "title"
        if getattr(shape, "has_table", False):
            return "table"
        placeholder = enum_name(shape.placeholder_format.type) if shape.is_placeholder else ""
        if placeholder in {"FOOTER", "DATE"}:
            return "footer"
        if placeholder == "SLIDE_NUMBER":
            return "page_number"
        if placeholder == "SUBTITLE":
            return "subtitle"
        return "body"

    def _role_rule(self, page: int, role: str) -> dict[str, Any] | None:
        roles = self.font_map.get("roles", []) if isinstance(self.font_map.get("roles"), list) else []
        matches = [item for item in roles if isinstance(item, dict) and item.get("role") == role]
        specific = [item for item in matches if isinstance(item.get("page_indexes"), list) and page in item["page_indexes"]]
        if len(specific) > 1:
            self.issue("font_role_override", f"Multiple font_map {role} overrides apply to this page", page_index=page)
            return None
        return specific[0] if specific else next((item for item in matches if item.get("page_indexes") == []), None)

    def _role_minimum(self, page: int, role: str) -> float | None:
        selected = self._role_rule(page, role)
        if selected is not None:
            try:
                return float(selected["min_font_size_pt"])
            except (KeyError, TypeError, ValueError):
                self.issue("font_role_minimum", f"font_map role {role} has no valid min_font_size_pt", page_index=page)
                return None
        design = self.plan.get("design", {}) if isinstance(self.plan.get("design"), dict) else {}
        try:
            if role in {"caption", "table", "figure_label", "footer", "page_number"}:
                return float(design["min_caption_font_pt"])
            if role == "title":
                return max(float(design["min_body_font_pt"]), float(design["title_font_pt"]) - 6.0)
            return float(design["min_body_font_pt"])
        except (KeyError, TypeError, ValueError):
            return None

    def _run_override(self, page: int, role: str, text: str) -> dict[str, Any] | None:
        if role != "body" or page not in self.plan_by_page:
            return None
        for item in self.plan_by_page[page].get("body", []):
            for run in item.get("runs", []) if isinstance(item.get("runs"), list) else []:
                if run.get("text") == text:
                    return run
        return None

    @staticmethod
    def _size_from_properties(element: Any) -> float | None:
        if element is None:
            return None
        value = element.get("sz")
        if value is None:
            return None
        try:
            size = int(value) / 100.0
            return size if size > 0 else None
        except (TypeError, ValueError):
            return None

    def _size_from_style(self, style: Any, level: int) -> float | None:
        if style is None:
            return None
        for name in (f"a:lvl{level + 1}pPr", "a:defPPr"):
            paragraph = style.find(qn(name))
            if paragraph is not None:
                size = self._size_from_properties(paragraph.find(qn("a:defRPr")))
                if size is not None:
                    return size
        return None

    def _inherited_run_size(self, shape: Any, run: Any, role: str) -> float | None:
        paragraph = run.getparent()
        level = 0
        if paragraph is not None:
            properties = paragraph.find(qn("a:pPr"))
            if properties is not None:
                size = self._size_from_properties(properties.find(qn("a:defRPr")))
                if size is not None:
                    return size
                try:
                    level = max(0, min(8, int(properties.get("lvl", "0"))))
                except ValueError:
                    level = 0
        text_body = shape._element.find(qn("p:txBody"))
        if text_body is not None:
            size = self._size_from_style(text_body.find(qn("a:lstStyle")), level)
            if size is not None:
                return size
        slide = shape.part.slide
        if shape.is_placeholder:
            idx = int(shape.placeholder_format.idx)
            layout_shapes = [item for item in slide.slide_layout.placeholders if int(item.placeholder_format.idx) == idx]
            if len(layout_shapes) == 1:
                layout_body = layout_shapes[0]._element.find(qn("p:txBody"))
                if layout_body is not None:
                    size = self._size_from_style(layout_body.find(qn("a:lstStyle")), level)
                    if size is not None:
                        return size
        master = slide.slide_layout.slide_master
        styles = master.element.find(qn("p:txStyles"))
        style_name = "p:titleStyle" if role == "title" else "p:bodyStyle" if role in {"body", "subtitle"} else "p:otherStyle"
        style = styles.find(qn(style_name)) if styles is not None else None
        size = self._size_from_style(style, level)
        if size is not None:
            return size
        default_style = self.prs.part._element.find(qn("p:defaultTextStyle"))
        return self._size_from_style(default_style, level)

    def _check_font_sizes(self, page: int, slide: Any) -> None:
        plan = self.plan_by_page.get(page, {})
        skip_exact = self.plan.get("mode") == "repair" and plan.get("action") == "keep"
        for shape in slide.shapes:
            role = self._role_for_shape(shape, slide)
            minimum = self._role_minimum(page, role)
            rule = self._role_rule(page, role)
            try:
                runs = shape._element.xpath(".//a:r | .//a:fld")
            except Exception:
                runs = []
            for run in runs:
                text_node = run.find(qn("a:t"))
                if text_node is None or not normalized_text(text_node.text):
                    continue
                text = text_node.text or ""
                override = self._run_override(page, role, text)
                properties = run.find(qn("a:rPr"))
                size = self._size_from_properties(properties)
                if size is None:
                    try:
                        size = self._inherited_run_size(shape, run, role)
                    except Exception:
                        size = None
                if minimum is None:
                    self.issue("font_minimum_unknown", f"No deterministic minimum is available for {role} text", "warning", page)
                elif size is None:
                    self.issue("font_size_unresolved", f"Cannot resolve actual {role} run size along the inheritance chain", "warning", page)
                elif size + 1e-9 < minimum:
                    self.issue("font_below_minimum", f"{role} run is {size:g} pt, below required {minimum:g} pt", page_index=page)
                if not skip_exact and size is not None and role in {"title", "subtitle", "body", "table", "footer", "page_number"}:
                    expected = float(override["font_size_pt"]) if override and override.get("font_size_pt") is not None else float(rule["font_size_pt"]) if rule and rule.get("font_size_pt") is not None else None
                    if expected is not None and abs(size - expected) > 0.01:
                        self.issue("font_size_plan_mismatch", f"{role} run is {size:g} pt but font_map/plan specifies {expected:g} pt", page_index=page)
                if not skip_exact and rule is not None and properties is not None:
                    for tag, key in (("a:latin", "latin_font"), ("a:ea", "cjk_font")):
                        if tag == "a:ea" and not re.search(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
                            continue
                        expected_family = override.get(key) if override and override.get(key) else rule.get(key)
                        element = properties.find(qn(tag))
                        actual_family = element.get("typeface") if element is not None else None
                        if expected_family and actual_family and actual_family.casefold() != str(expected_family).casefold():
                            self.issue("font_family_mismatch", f"{role} {tag} family {actual_family!r} differs from mapped {expected_family!r}", page_index=page)
                        elif expected_family and actual_family is None and str(shape.name).startswith("GEN_"):
                            self.issue("font_family_unverified", f"Generated {role} run lacks explicit {tag} family", "warning", page)

    def _picture_shape(self, page: int, slide: Any, mapped: dict[str, Any], figure_index: int) -> Any | None:
        picture = self._named_shape(slide, f"GEN_FIGURE_{page:03d}_{figure_index:02d}")
        if picture is not None:
            return picture
        return self._shape_for_placement(slide, self._placement(mapped, "figures", f"/slides/{page-1}/figures/{figure_index}"))

    def _check_picture_relationship(self, page: int, slide: Any, shape: Any, planned: dict[str, Any] | None = None) -> bool:
        try:
            blips = shape._element.xpath(".//a:blip")
            if len(blips) != 1:
                raise SkillError(f"expected one a:blip, found {len(blips)}")
            relationship_id = blips[0].get(qn("r:embed"))
            if not relationship_id:
                raise SkillError("image has no embedded relationship id")
            relationship = slide.part.rels[relationship_id]
            if relationship.is_external or relationship.reltype != RT.IMAGE:
                raise SkillError("image relationship is external or has the wrong type")
            target = relationship.target_part
            if str(target.partname).lstrip("/") not in self.deck_zip_names or not target.blob:
                raise SkillError("image relationship target part is absent or empty")
            image = shape.image
            image_width, image_height = image.size
            crop = {side: float(getattr(shape, "crop_" + side)) for side in ("left", "top", "right", "bottom")}
            if any(value < 0 or value > 1 for value in crop.values()) or crop["left"] + crop["right"] >= 1 or crop["top"] + crop["bottom"] >= 1:
                raise SkillError(f"invalid crop values {crop}")
            if planned is not None and planned.get("fit") == "contain" and any(abs(value) > 1e-9 for value in crop.values()):
                raise SkillError("contain figure has nonzero crop")
            if planned is not None and planned.get("fit") == "crop":
                expected_crop = planned.get("crop", {})
                for side in ("left", "top", "right", "bottom"):
                    if abs(crop[side] - float(expected_crop.get(side, 0))) > 1e-8:
                        raise SkillError(f"actual {side} crop {crop[side]} differs from explicitly planned {expected_crop.get(side, 0)}; automatic additional crop is forbidden")
            box = shape_bounds(shape)
            if box is None:
                raise SkillError("picture bounds are unreadable")
            effective_ratio = image_width * (1.0 - crop["left"] - crop["right"]) / (image_height * (1.0 - crop["top"] - crop["bottom"]))
            shape_ratio = box["width"] / box["height"]
            if not math.isclose(effective_ratio, shape_ratio, rel_tol=0.001, abs_tol=1e-9):
                raise SkillError(f"cropped source aspect ratio {effective_ratio:.9g} differs from shape ratio {shape_ratio:.9g}")
            return True
        except Exception as error:
            self.issue("image_relationship_or_geometry", f"Picture '{shape.name}' failed relationship/crop/aspect validation: {plain_error(error)}", page_index=page)
            return False

    def _check_images(self, page: int, slide: Any, plan: dict[str, Any], mapped: dict[str, Any]) -> None:
        figures = plan.get("figures", []) if isinstance(plan.get("figures"), list) else []
        checked_shape_ids: set[int] = set()
        for figure_index, figure in enumerate(figures):
            picture = self._picture_shape(page, slide, mapped, figure_index)
            if picture is None:
                self.issue("image_missing", f"Planned figure {figure_index} has no final picture shape", page_index=page)
                self.image_missing_pages.add(page)
            else:
                checked_shape_ids.add(picture.shape_id)
                if not self._check_picture_relationship(page, slide, picture, figure if isinstance(figure, dict) else None):
                    self.image_missing_pages.add(page)
        # Validate every picture relationship, including unplanned or repaired
        # pictures, without checking a planned picture twice.
        for shape in slide.shapes:
            if shape._element.tag == qn("p:pic") and shape.shape_id not in checked_shape_ids:
                if not self._check_picture_relationship(page, slide, shape):
                    self.image_missing_pages.add(page)
        if any(str(shape.name).startswith(f"GEN_MISSING_FIGURE_{page:03d}_") for shape in slide.shapes):
            self.image_missing_pages.add(page)
            self.issue("image_missing", "Deck contains an explicit missing-figure marker", page_index=page)

    def _check_mapped_bounds(self, page: int, slide: Any, mapped: dict[str, Any]) -> None:
        for placement in mapped.get("placements", []) if isinstance(mapped.get("placements"), list) else []:
            if not isinstance(placement, dict) or placement.get("bounds") is None or placement.get("target_type") == "notes":
                continue
            shape = self._shape_for_placement(slide, placement)
            if shape is None:
                self.issue("placement_missing", f"Mapped object {placement.get('content_path')} is absent or ambiguous", page_index=page)
            elif shape_bounds(shape) != placement.get("bounds"):
                self.issue("placement_bounds", f"Actual bounds differ from content_layout_map for {placement.get('content_path')}", page_index=page)

    def _check_deck_pages(self) -> None:
        for page in self.pages:
            plan = self.plan_by_page.get(page, {})
            mapped = self.map_by_page.get(page, {})
            if not plan:
                self.issue("plan_page_missing", "No deck_plan entry corresponds to this output page", page_index=page)
            if not mapped:
                self.issue("content_map_page_missing", "No content_layout_map entry corresponds to this output page", page_index=page)
            if mapped.get("slide_id") is not None and plan.get("slide_id") is not None and mapped.get("slide_id") != plan.get("slide_id"):
                self.issue("slide_id_mismatch", "deck_plan and content_layout_map slide_id values differ", page_index=page)
            if not self.deck_readable or page > len(self.prs.slides):
                self.layout_names[page] = str(mapped.get("layout_used", {}).get("name") or "unknown") if isinstance(mapped.get("layout_used"), dict) else "unknown"
                self.inherited[page] = False
                self.issue("pptx_page_missing", "The actual editable PPTX page is unavailable", page_index=page)
                if plan.get("figures"):
                    self.image_missing_pages.add(page)
                continue
            slide = self.prs.slides[page - 1]
            self._check_layout(page, slide, plan, mapped)
            self._check_inheritance(page, slide, plan, mapped)
            self._check_text(page, slide, plan, mapped)
            self._check_footer_number_notes(page, slide, plan, mapped)
            self._check_bounds_and_overlaps(page, slide)
            self._check_font_sizes(page, slide)
            self._check_images(page, slide, plan, mapped)
            self._check_mapped_bounds(page, slide, mapped)

    def _check_batch_consistency(self) -> None:
        groups: dict[tuple[Any, ...], list[int]] = {}
        for page in sorted(self.plan_by_page):
            if not self.deck_readable or page > len(self.prs.slides) or page not in self.map_by_page:
                continue
            plan = self.plan_by_page[page]
            layout = self.map_by_page[page].get("layout_used", {})
            signature = (bool(plan.get("body")), len(plan.get("figures", [])), len(plan.get("tables", [])), plan.get("page_number") is not None, plan.get("footer") is not None)
            key = (plan.get("kind"), layout.get("master_index"), layout.get("index"), signature)
            groups.setdefault(key, []).append(page)
        for key, pages in sorted(groups.items(), key=lambda item: repr(item[0])):
            if len(pages) < 2:
                continue
            baseline_page = pages[0]
            baseline_slide = self.prs.slides[baseline_page - 1]
            for role in ("title", "body", "footer", "page_number"):
                baseline = [shape_bounds(shape) for shape in baseline_slide.shapes if self._role_for_shape(shape, baseline_slide) == role and normalized_text(shape_text(shape))]
                if len(baseline) != 1:
                    continue
                for page in pages[1:]:
                    slide = self.prs.slides[page - 1]
                    actual = [shape_bounds(shape) for shape in slide.shapes if self._role_for_shape(shape, slide) == role and normalized_text(shape_text(shape))]
                    if len(actual) != 1:
                        self.issue("batch_role_missing", f"Role {role} is absent or ambiguous within the same layout/content group as page {baseline_page}", page_index=page)
                        continue
                    if any(abs(int(actual[0][side]) - int(baseline[0][side])) > 1 for side in ("left", "top", "width", "height")):
                        self.issue("batch_bounds_inconsistent", f"Role {role} bounds differ from page {baseline_page} within identical kind/layout/content signature {key}", page_index=page)

    def _check_repair(self) -> None:
        if self.plan.get("mode") != "repair":
            return
        source_raw = self.plan.get("source_deck")
        source_path = self._resolve_input(source_raw)
        if source_path is None:
            self.issue("repair_source_missing", f"Cannot resolve repair source_deck: {source_raw}")
            for page, plan in self.plan_by_page.items():
                if plan.get("action") == "keep":
                    self.issue("repair_keep_unverified", "Non-target repair page cannot be compared without source_deck", page_index=page)
            return
        if not self.deck_readable:
            return
        try:
            source_prs = Presentation(str(source_path))
            if len(source_prs.slides) != len(self.plan_slides):
                self.issue("repair_source_page_count", "source_deck and repair deck_plan page counts differ")
            with zipfile.ZipFile(source_path) as source_zip, zipfile.ZipFile(self.deck_path) as output_zip:
                if source_zip.testzip() is not None:
                    raise SkillError("source_deck ZIP CRC check failed")
                for page, plan in sorted(self.plan_by_page.items()):
                    if plan.get("action") != "keep":
                        continue
                    if page > len(source_prs.slides) or page > len(self.prs.slides):
                        self.issue("repair_keep_missing", "Non-target repair page is absent from source or output", page_index=page)
                        continue
                    source_part = str(source_prs.slides[page - 1].part.partname).lstrip("/")
                    output_part = str(self.prs.slides[page - 1].part.partname).lstrip("/")
                    for source_name, output_name, is_rels in (
                        (source_part, output_part, False),
                        (rels_name(source_part), rels_name(output_part), True),
                    ):
                        try:
                            source_data = source_zip.read(source_name)
                        except KeyError:
                            source_data = None
                        try:
                            output_data = output_zip.read(output_name)
                        except KeyError:
                            output_data = None
                        if source_data is None or output_data is None:
                            if source_data != output_data:
                                self.issue("repair_keep_relationship", f"Non-target part presence differs: {source_name} versus {output_name}", page_index=page)
                            continue
                        if canonical_xml(source_data, is_rels) != canonical_xml(output_data, is_rels):
                            self.issue("repair_keep_modified", f"Normalized non-target XML/rels differ: {source_name}", page_index=page)
        except Exception as error:
            self.issue("repair_comparison", f"Repair non-target comparison failed: {plain_error(error)}")
            for page, plan in self.plan_by_page.items():
                if plan.get("action") == "keep":
                    self.issue("repair_keep_unverified", "Non-target page comparison did not complete", page_index=page)

    def _check_migration_objects(self) -> None:
        if self.plan.get("mode") != "migration":
            return
        source_path = self._resolve_input(self.plan.get("source_deck"))
        if source_path is None:
            self.issue("migration_source_missing", "Cannot resolve migration source_deck for object-preservation checks")
            return
        if not self.deck_readable:
            return
        try:
            source = Presentation(str(source_path))
        except Exception as error:
            self.issue("migration_source_unreadable", plain_error(error))
            return
        changes = self.plan.get("change_log", []) if isinstance(self.plan.get("change_log"), list) else []

        def documented(output_page: int, source_page: int, actions: set[str]) -> bool:
            return any(isinstance(item, dict) and item.get("action") in actions and item.get("page_index") == output_page and item.get("source_page_index", source_page) == source_page for item in changes)

        def all_shapes(shapes: Any) -> Iterable[Any]:
            for shape in shapes:
                yield shape
                if enum_name(shape.shape_type) == "GROUP":
                    yield from all_shapes(shape.shapes)

        def complex_label(shape: Any) -> str | None:
            try:
                if any(blip.get(qn("r:link")) for blip in shape._element.xpath(".//a:blip")):
                    return "linked_external_picture"
            except Exception:
                pass
            if getattr(shape, "has_table", False):
                return None
            if getattr(shape, "has_chart", False):
                return "native_chart"
            shape_type = enum_name(shape.shape_type)
            if shape_type in {"GROUP", "EMBEDDED_OLE_OBJECT", "LINKED_OLE_OBJECT", "MEDIA", "WEB_VIDEO", "LINKED_PICTURE"}:
                return shape_type.casefold()
            if shape_type == "GRAPHIC_FRAME":
                try:
                    uri = str(shape._element.graphic.graphicData.uri)
                    if "diagram" in uri:
                        return "smartart"
                    return "graphic_frame_unknown"
                except Exception:
                    return "graphic_frame_unreadable"
            return None

        mappings: dict[int, int] = {}
        for output_page, plan in self.plan_by_page.items():
            if plan.get("action") in {"migrate", "keep"}:
                source_page = int(plan.get("source_page_index", output_page))
                mappings[source_page] = output_page
        if len(mappings) != sum(plan.get("action") in {"migrate", "keep"} for plan in self.plan_by_page.values()):
            self.issue("migration_source_mapping_duplicate", "Each migration source page must map to at most one output page")
        removed_records = {int(item.get("source_page_index", item.get("page_index"))) for item in changes if isinstance(item, dict) and item.get("action") == "source_page_removed"}
        for source_page in range(1, len(source.slides) + 1):
            if source_page not in mappings and source_page not in removed_records:
                self.issue("migration_source_page_unmapped", f"Source page {source_page} is neither mapped nor explicitly removed")
        for source_page in sorted(removed_records):
            self.issue("migration_source_page_removed", f"Source page {source_page} was intentionally removed; manual review is required", "warning", mappings.get(source_page))
        for source_page, output_page in sorted(mappings.items()):
            if source_page > len(source.slides) or output_page > len(self.prs.slides):
                self.issue("migration_source_mapping_invalid", f"Invalid source {source_page} -> output {output_page} mapping", page_index=output_page)
                continue
            mapped = self.map_by_page.get(output_page, {})
            if mapped.get("source_page_index") != source_page:
                self.issue("migration_source_mapping_mismatch", f"content_layout_map source_page_index does not match deck_plan ({source_page})", page_index=output_page)
            source_slide = source.slides[source_page - 1]
            output_slide = self.prs.slides[output_page - 1]
            source_shapes = list(all_shapes(source_slide.shapes))
            output_shapes = list(all_shapes(output_slide.shapes))
            output_text = normalized_text("\n".join(shape_text(shape) for shape in output_shapes if getattr(shape, "has_text_frame", False)))
            missing_text = [normalized_text(shape_text(shape)) for shape in source_shapes if getattr(shape, "has_text_frame", False) and normalized_text(shape_text(shape)) and normalized_text(shape_text(shape)) not in output_text]
            if missing_text:
                adapted = documented(output_page, source_page, {"migration_text_adapted"})
                self.issue("migration_source_text_adapted" if adapted else "migration_source_text_missing", f"{len(missing_text)} source text object(s) are not verbatim in the mapped output", "warning" if adapted else "error", output_page)
            try:
                source_notes = normalized_text(source_slide.notes_slide.notes_text_frame.text)
                output_notes = normalized_text(output_slide.notes_slide.notes_text_frame.text)
            except Exception:
                source_notes = output_notes = None
                self.issue("migration_notes_unverified", "Source/output notes could not be compared", "warning", output_page)
            if source_notes is not None and source_notes != output_notes:
                adapted = documented(output_page, source_page, {"migration_text_adapted", "migration_notes_adapted"})
                self.issue("migration_notes_adapted" if adapted else "migration_notes_missing", "Source notes differ from mapped output notes", "warning" if adapted else "error", output_page)
            source_tables = [tuple(tuple(normalized_text(cell.text) for cell in row.cells) for row in shape.table.rows) for shape in source_shapes if getattr(shape, "has_table", False)]
            output_tables = [tuple(tuple(normalized_text(cell.text) for cell in row.cells) for row in shape.table.rows) for shape in output_shapes if getattr(shape, "has_table", False)]
            if any(matrix not in output_tables for matrix in source_tables):
                adapted = documented(output_page, source_page, {"migration_table_adapted"})
                self.issue("migration_table_adapted" if adapted else "migration_table_missing", "A source table is not preserved as an identical editable output table", "warning" if adapted else "error", output_page)
            try:
                def picture_hashes(shapes: list[Any]) -> tuple[Counter, int]:
                    hashes: Counter = Counter()
                    unavailable = 0
                    for shape in shapes:
                        if enum_name(shape.shape_type) == "GROUP":
                            continue
                        try:
                            has_blip = bool(shape._element.xpath(".//a:blip"))
                        except Exception:
                            has_blip = False
                        if not has_blip:
                            continue
                        try:
                            hashes[hashlib.sha256(shape.image.blob).hexdigest()] += 1
                        except Exception:
                            unavailable += 1
                    return hashes, unavailable
                source_images, source_unavailable = picture_hashes(source_shapes)
                output_images, _ = picture_hashes(output_shapes)
                if source_unavailable:
                    self.issue("migration_linked_image_unverified", f"{source_unavailable} linked/external/unsupported source image object(s) lack a readable embedded preview hash", "warning", output_page)
                if any(output_images[digest] < count for digest, count in source_images.items()):
                    adapted = documented(output_page, source_page, {"migration_figure_adapted"})
                    self.issue("migration_figure_adapted" if adapted else "migration_figure_missing", "Source picture binary content is not preserved in the mapped output", "warning" if adapted else "error", output_page)
            except Exception as error:
                self.issue("migration_image_verification", plain_error(error), page_index=output_page)
            complex_objects = [complex_label(shape) for shape in source_shapes]
            for label in sorted(set(filter(None, complex_objects))):
                # A change-log sentence is not proof of object preservation. Complex
                # objects always retain a manual-review warning in this rebuild path.
                self.issue("migration_complex_object_review", f"Source contains {label}; complete editable preservation requires native-object/rendering review", "warning", output_page)

    def _visible_plan_texts(self, plan: dict[str, Any]) -> list[str]:
        if self.plan.get("mode") == "repair" and plan.get("action") == "keep":
            return []
        values: list[Any] = [plan.get("title"), plan.get("subtitle"), plan.get("footer")]
        values += [item.get("text") for item in plan.get("body", []) if isinstance(item, dict)] if isinstance(plan.get("body"), list) else []
        for figure in plan.get("figures", []) if isinstance(plan.get("figures"), list) else []:
            if isinstance(figure, dict):
                values.append(figure.get("caption"))
        for table in plan.get("tables", []) if isinstance(plan.get("tables"), list) else []:
            if isinstance(table, dict):
                values += table.get("headers", []) if isinstance(table.get("headers"), list) else []
                for row in table.get("rows", []) if isinstance(table.get("rows"), list) else []:
                    values += ["" if cell is None else str(cell) for cell in row] if isinstance(row, list) else []
                values.append(table.get("caption"))
        if plan.get("page_number") is not None:
            values.append(str(plan["page_number"]))
        return [str(value) for value in values if normalized_text(value)]

    def _check_pdf_coverage(self) -> None:
        for page in self.pages:
            expected = self._visible_plan_texts(self.plan_by_page.get(page, {}))
            if not expected:
                continue
            if page > len(self.pdf_texts):
                self.issue("pdf_text_coverage", "PDF page is unavailable for planned visible-text coverage", page_index=page)
                continue
            actual = searchable_text(self.pdf_texts[page - 1])
            missing = [value for value in expected if searchable_text(value) not in actual]
            if missing:
                preview = " | ".join(missing[:3])[:500]
                self.issue("pdf_text_coverage", f"PDF page lacks {len(missing)} planned editable text item(s): {preview}", page_index=page)

    def _check_png_page_sets(self) -> None:
        expected = set(self.pages)
        for label, actual in (("direct PPTX", self.pptx_png_pages), ("PDF", self.pdf_png_pages)):
            extra = sorted(actual - expected)
            if extra:
                self.issue("png_extra_pages", f"{label} PNG set contains unexpected pages: {extra}")
        if self.deck_readable:
            deck_pages = set(range(1, len(self.prs.slides) + 1))
            if self.pptx_png_pages != deck_pages:
                self.issue("pptx_png_page_count", "Direct PPTX PNG page set does not exactly match the PPTX pages")
            if self.pdf_png_pages != deck_pages:
                self.issue("pdf_png_page_count", "PDF PNG page set does not exactly match the PPTX pages")

    def _font_substitutions(self, page: int) -> list[dict[str, Any]]:
        result = []
        substitutions = self.font_map.get("substitutions", []) if isinstance(self.font_map.get("substitutions"), list) else []
        for source in substitutions:
            if not isinstance(source, dict):
                self.issue("font_substitution_contract", "font_map.substitutions contains a non-object", page_index=page)
                continue
            pages = source.get("page_indexes")
            if not isinstance(pages, list) or (pages and page not in pages):
                continue
            item = {key: copy.deepcopy(source.get(key)) for key in ("requested_font", "replacement_font", "reason", "glyph_coverage", "embeddable")}
            valid = bool(
                isinstance(item["requested_font"], str) and item["requested_font"]
                and (item["replacement_font"] is None or isinstance(item["replacement_font"], str))
                and isinstance(item["reason"], str) and item["reason"]
                and item["glyph_coverage"] in {"full", "partial", "unknown"}
                and (item["embeddable"] is None or isinstance(item["embeddable"], bool))
            )
            if not valid:
                self.issue("font_substitution_contract", "Applicable font substitution does not match the export_check schema", page_index=page)
                continue
            result.append(item)
            check = source.get("check")
            if check == "fail" or source.get("replacement_font") is None or source.get("glyph_coverage") == "partial":
                self.issue("font_substitution_fail", f"Font substitution from {source.get('requested_font')} is unresolved or lacks glyphs", page_index=page)
            elif check == "warn" or source.get("glyph_coverage") == "unknown" or source.get("embeddable") in {None, False}:
                self.issue("font_substitution_warn", f"Font substitution from {source.get('requested_font')} retains a declared limitation", "warning", page)
            elif check != "pass":
                self.issue("font_substitution_contract", "Font substitution check must be pass/warn/fail", page_index=page)
        return result

    @staticmethod
    def _new_render_diff() -> dict[str, Any]:
        return {
            "status": "unavailable", "algorithm": "rgb_absolute_mae",
            "change_metric": "max_channel_abs_gt_tolerance", "pptx_png": None,
            "pdf_png": None, "image_width": None, "image_height": None,
            "pixel_tolerance": PIXEL_TOLERANCE, "mae": None,
            "changed_pixel_ratio": None,
        }

    def _render_diff(self, page: int) -> tuple[str, dict[str, Any]]:
        result = self._new_render_diff()
        if not self.direct_ready:
            self.issue("render_diff_unavailable", "Direct PPTX PNG versus PDF PNG comparison was not available", page_index=page)
            return "未检查", result
        pptx_png = self.pptx_png_dir / f"page_{page:03d}.png" if self.pptx_png_dir else None
        pdf_png = self.pdf_png_dir / f"page_{page:03d}.png" if self.pdf_png_dir else None
        if pptx_png is None or not pptx_png.is_file() or pdf_png is None or not pdf_png.is_file():
            self.issue("render_diff_missing_page", "One or both explicitly mapped page PNG files are missing", page_index=page)
            return "未检查", result
        result["pptx_png"] = self._path_ref(pptx_png)
        result["pdf_png"] = self._path_ref(pdf_png)
        result["pptx_png_sha256"] = sha256_file(pptx_png)
        result["pdf_png_sha256"] = sha256_file(pdf_png)
        try:
            with Image.open(pptx_png) as source:
                first = source.convert("RGB")
            with Image.open(pdf_png) as source:
                second = source.convert("RGB")
            if first.size != second.size or first.width < 1 or first.height < 1:
                self.issue("render_diff_size", f"PNG dimensions differ: direct={first.size}, PDF={second.size}; images are not stretched to force agreement", page_index=page)
                result["status"] = "error"
                return "未检查", result
            result["image_width"], result["image_height"] = first.size
            try:
                import numpy as np  # type: ignore[import-not-found]
                a = np.asarray(first, dtype=np.int16)
                b = np.asarray(second, dtype=np.int16)
                delta = np.abs(a - b)
                mae = float(delta.mean())
                changed = float(np.count_nonzero(delta.max(axis=2) > PIXEL_TOLERANCE) / (first.width * first.height))
                difference = Image.fromarray(delta.astype(np.uint8), mode="RGB")
            except ImportError:
                difference = ImageChops.difference(first, second)
                mae = float(sum(ImageStat.Stat(difference).mean) / 3.0)
                maximum = ImageChops.lighter(ImageChops.lighter(difference.getchannel("R"), difference.getchannel("G")), difference.getchannel("B"))
                mask = maximum.point(lambda value: 255 if value > PIXEL_TOLERANCE else 0)
                changed = float(mask.histogram()[255] / (first.width * first.height))
        except Exception as error:
            result["status"] = "error"
            self.issue("render_diff_decode", f"PNG comparison failed: {plain_error(error)}", page_index=page)
            return "未检查", result
        result["status"] = "compared"
        result["mae"] = round(mae, 6)
        result["changed_pixel_ratio"] = round(changed, 6)
        destination = self.output / "diff_png" / f"page_{page:03d}.png"
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Output I/O failures deliberately escape to main and return 1.
        difference.save(destination, format="PNG")
        self.diff_files.append(destination)
        result["difference_png"] = self._path_ref(destination)
        verdict = "一致" if mae <= MAX_MAE and changed <= MAX_CHANGED_RATIO else "差异"
        if verdict == "差异":
            self.issue("render_diff_threshold", f"Render difference exceeds threshold: MAE={mae:.9g}, changed_ratio={changed:.9g}", page_index=page)
        return verdict, result

    def _page_record(self, page: int) -> dict[str, Any]:
        substitutions = self._font_substitutions(page)
        verdict, render_diff = self._render_diff(page)
        text_overflow = page in self.text_overflow_pages
        image_missing = page in self.image_missing_pages
        events = self.page_events.get(page, [])
        failed = text_overflow or image_missing or verdict != "一致" or any(item["severity"] == "error" for item in events)
        warned = any(item["severity"] == "warning" for item in events) or not self.inherited.get(page, False)
        record: dict[str, Any] = {
            "page_index": page,
            "layout_used": self.layout_names.get(page) or "unknown",
            "placeholder_inherited": bool(self.inherited.get(page, False)),
            "text_overflow": bool(text_overflow),
            "text_overflow_basis": "renderer_textframe2" if page in self.text_metric_complete_pages else "deterministic_estimate_and_pdf_text_coverage",
            "font_substitution": substitutions,
            "image_missing": bool(image_missing),
            "pptx_pdf_diff": verdict,
            "render_diff": render_diff,
            "check": "fail" if failed else "warn" if warned else "pass",
        }
        if page in self.notes_misplaced:
            record["notes_misplaced"] = bool(self.notes_misplaced[page])
        uncertainty = unique_strings(item["message"] for item in events if item["severity"] != "info")
        if uncertainty:
            record["uncertainty"] = uncertainty
        return record

    def _check_contract_bindings(self) -> None:
        contract = self.case.get("output_contract", {}) if isinstance(self.case.get("output_contract"), dict) else {}
        aliases = {
            "presentation": self.deck_path, "pptx": self.deck_path, "deck": self.deck_path, "editable_deck": self.deck_path,
            "pdf": self.pdf_path, "exported_pdf": self.pdf_path,
            "previews": self.pdf_png_dir, "preview_dir": self.pdf_png_dir, "png_dir": self.pdf_png_dir, "pdf_png_dir": self.pdf_png_dir,
            "pptx_png_dir": self.pptx_png_dir, "direct_png_dir": self.pptx_png_dir,
            "report": self.output / "result.json", "result": self.output / "result.json",
        }
        self.contract_bindings = {}
        for key, original in contract.items():
            binding: dict[str, Any] = {"contract_value": copy.deepcopy(original)}
            actual = aliases.get(key)
            if actual is None:
                binding["status"] = "preserved_only" if key not in aliases else "missing_artifact"
                if key in aliases:
                    self.issue("output_contract_artifact_missing", f"Contract field {key!r} has no actual artifact")
            else:
                actual = actual.resolve(strict=False)
                binding["artifact"] = self._path_ref(actual)
                binding["status"] = "bound"
                if isinstance(original, str) and original:
                    raw = Path(original).expanduser()
                    expected = raw.resolve(strict=False) if raw.is_absolute() else (self.output / raw).resolve(strict=False)
                    if expected != actual:
                        binding["status"] = "path_mismatch"
                        self.issue("output_contract_path_mismatch", f"Contract field {key!r} expects {expected}, actual artifact is {actual}")
            self.contract_bindings[key] = binding

    def _load_build_manifest(self) -> None:
        candidates = [self.output / "build_manifest.json", self.input_paths["plan"].parent / "build_manifest.json"]
        for candidate in candidates:
            if not candidate.is_file():
                continue
            try:
                value = load_json(candidate)
                if isinstance(value, dict):
                    self.build_manifest = value
                    return
            except Exception as error:
                self.issue("build_manifest_invalid", f"Optional build manifest is unreadable: {plain_error(error)}", "warning")

    def _load_repro_report(self) -> None:
        if not self.args.repro_report:
            self.issue("repro_report_missing", "A passing actual second-run reproducibility report is required for success")
            return
        path = resolved(self.args.repro_report)
        self.repro_path = path
        try:
            self.repro_report = load_json(path)
            if not isinstance(self.repro_report, dict) or self.repro_report.get("status") != "pass" or self.repro_report.get("second_run") != "run" or self.repro_report.get("field_differences") != []:
                self.issue("repro_report_failed", "Reproducibility report is missing, failed, or contains field differences")
                return
            expected_names = ("template_spec.json", "deck_plan.json", "content_layout_map.json", "font_map.json", "evidence_map.json")
            records = self.repro_report.get("files")
            if not isinstance(records, list) or len(records) != len(expected_names) or {item.get("file") for item in records if isinstance(item, dict)} != set(expected_names):
                self.issue("repro_report_incomplete", "Reproducibility report must contain exactly five successful artifact comparisons")
                return
            candidate_dir = Path(str(self.repro_report.get("candidate_dir", ""))).expanduser().resolve(strict=True)
            reference_dir = Path(str(self.repro_report.get("reference_dir", ""))).expanduser().resolve(strict=True)
            if not candidate_dir.is_dir() or not reference_dir.is_dir() or candidate_dir == reference_dir or candidate_dir == self.output.resolve():
                self.issue("repro_report_independent_run", "Report reference/candidate directories must be distinct actual run directories")
                return
            current_values = {"template_spec.json": self.spec, "deck_plan.json": self.plan, "content_layout_map.json": self.content_map, "font_map.json": self.font_map, "evidence_map.json": self.evidence_map}
            reported = {item.get("file"): item for item in records}
            combined = hashlib.sha256()
            for name in expected_names:
                record = reported[name]
                reference_bytes = canonical_json_bytes(current_values[name])
                candidate_bytes = canonical_json_bytes(load_json(candidate_dir / name))
                reference_hash = hashlib.sha256(reference_bytes).hexdigest()
                candidate_hash = hashlib.sha256(candidate_bytes).hexdigest()
                if record.get("match") is not True or record.get("difference_count") != 0 or record.get("reference_sha256") != reference_hash:
                    self.issue("repro_report_stale", f"Reproducibility reference hash/check for {name} does not match the current artifact")
                if record.get("candidate_sha256") != candidate_hash or candidate_hash != reference_hash:
                    self.issue("repro_report_candidate_mismatch", f"Actual second-run candidate for {name} is missing or differs from the report/reference")
                for payload in (reference_bytes, candidate_bytes):
                    combined.update(len(payload).to_bytes(8, "big"))
                    combined.update(payload)
            if self.repro_report.get("combined_sha256") != combined.hexdigest():
                self.issue("repro_report_combined_hash", "Recomputed reproducibility combined SHA-256 differs from the report")
        except Exception as error:
            self.issue("repro_report_invalid", f"Cannot validate actual second-run report: {plain_error(error)}")

    def _reproducibility(self) -> dict[str, Any]:
        if isinstance(self.repro_report, dict):
            result = copy.deepcopy(self.repro_report)
        elif self.repro_report is not None:
            result = {"report_data": copy.deepcopy(self.repro_report)}
        else:
            result = {"status": "not_checked", "second_run": "not_run"}
        result["report"] = self._path_ref(self.repro_path) if self.repro_path is not None else None
        current: dict[str, Any] = {
            "algorithm": "sha256",
            "deck_plan_json_sha256": json_sha256(self.plan),
            "template_spec_json_sha256": json_sha256(self.spec),
            "content_layout_map_json_sha256": json_sha256(self.content_map),
            "pptx_sha256": sha256_file(self.deck_path) if self.deck_path.is_file() else None,
            "pdf_sha256": sha256_file(self.pdf_path) if self.pdf_path is not None and self.pdf_path.is_file() else None,
        }
        result["current"] = current
        return result

    def _source_records(self) -> list[dict[str, Any]]:
        records: dict[tuple[str, str], dict[str, Any]] = {}

        def add(role: str, raw: Any, declared_hash: str | None = None) -> None:
            if not isinstance(raw, str) or not raw.strip():
                return
            source_text = re.sub(r"#page=\d+$", "", raw)
            path = self._resolve_input(source_text)
            if path is None:
                records[(role, raw)] = {"role": role, "path": raw, "sha256": None, "status": "missing"}
                self.issue("source_missing", f"Declared {role} input cannot be resolved: {raw}")
                return
            if role == "source" and any(key[1] == str(path) and key[0] in {"template", "source_deck"} for key in records):
                return
            try:
                actual_hash = sha256_file(path)
                records[(role, str(path))] = {"role": role, "path": self._path_ref(path), "sha256": actual_hash, "status": "available"}
                if declared_hash and declared_hash != actual_hash:
                    self.issue("source_hash_mismatch", f"Actual SHA-256 differs from source_inventory for {path}")
            except OSError as error:
                records[(role, str(path))] = {"role": role, "path": str(path), "sha256": None, "status": "unverified"}
                self.issue("source_hash", f"Cannot hash {role} '{path}': {plain_error(error)}")

        inputs = self.source_inventory.get("inputs", []) if isinstance(self.source_inventory.get("inputs"), list) else []
        for record in inputs:
            if isinstance(record, dict):
                role = "source_deck" if record.get("role") == "start_deck" else record.get("role") if record.get("role") in {"source", "template"} else "source"
                add(role, record.get("path"), record.get("sha256"))
        spec_role = "source_deck" if self.plan.get("mode") == "repair" else "template"
        for raw in (self.spec.get("template_path"), self.spec.get("source_template")):
            add(spec_role, raw)
        for raw in (self.case.get("template"), self.case.get("template_path")):
            add("template", raw)
        for raw in (self.plan.get("source_deck"), self.case.get("start_deck"), self.case.get("source_deck")):
            add("source_deck", raw)

        def walk(value: Any) -> Iterable[str]:
            if isinstance(value, dict):
                for item in value.values():
                    yield from walk(item)
            elif isinstance(value, list):
                for item in value:
                    yield from walk(item)
            elif isinstance(value, str):
                yield value

        source_case = {key: value for key, value in self.case.items() if key != "output_contract"}
        for raw in walk(source_case):
            if "://" not in raw and Path(raw).suffix.lower() in SOURCE_SUFFIXES:
                add("source", raw)
        for slide in self.plan_slides:
            for figure in slide.get("figures", []) if isinstance(slide.get("figures"), list) else []:
                if isinstance(figure, dict):
                    add("source", figure.get("source"))
        return sorted(records.values(), key=lambda item: (item["role"], item["path"], item["status"]))

    def _result(self, status: str, export_path: Path) -> dict[str, Any]:
        contract = copy.deepcopy(self.case.get("output_contract", {})) if isinstance(self.case.get("output_contract"), dict) else {}
        result = copy.deepcopy(contract)
        result["output_contract"] = copy.deepcopy(contract)
        result["output_contract_conflicts"] = [{"key": key, "original_value": copy.deepcopy(contract[key])} for key in sorted(RESULT_GENERATED_KEYS & set(contract))]
        result["contract_bindings"] = copy.deepcopy(self.contract_bindings)
        artifacts = {
            "pptx": self._path_ref(self.deck_path) if self.deck_path.is_file() else None,
            "pdf": self._path_ref(self.pdf_path) if self.pdf_path is not None and self.pdf_path.is_file() else None,
            "pptx_png_dir": self._path_ref(self.pptx_png_dir) if self.direct_ready else None,
            "pdf_png_dir": self._path_ref(self.pdf_png_dir) if self.pdf_png_dir is not None and self.pdf_png_dir.is_dir() else None,
            "diff_png_dir": self._path_ref(self.output / "diff_png") if self.diff_files else None,
            "render_manifest": self._path_ref(self.manifest_path) if self.manifest_path is not None and self.manifest_path.is_file() else None,
            "text_metrics": self._path_ref(self._manifest_file("text_metrics")) if self._manifest_file("text_metrics") is not None and self._manifest_file("text_metrics").is_file() else None,
        }
        changes = self.final_change_log
        plan_uncertainty = self.plan.get("uncertainty", []) if isinstance(self.plan.get("uncertainty"), list) else []
        build_uncertainty = self.build_manifest.get("uncertainty", []) if isinstance(self.build_manifest.get("uncertainty"), list) else []
        uncertainties = unique_strings([
            *plan_uncertainty, *build_uncertainty,
            *(item["message"] for item in self.issues if item["severity"] != "info"),
        ])
        result.update({
            "case_id": self.case_id,
            "status": status,
            "artifacts": artifacts,
            "template_spec": self._path_ref(self.input_paths["spec"]),
            "deck_plan": self._path_ref(self.input_paths["plan"]),
            "content_layout_map": self._path_ref(self.input_paths["content"]),
            "font_map": self._path_ref(self.input_paths["font"]),
            "evidence_map": self._path_ref(self.input_paths["evidence"]),
            "export_check": self._path_ref(export_path),
            "uncertainty": uncertainties,
            "change_log": copy.deepcopy(changes) if isinstance(changes, list) else [],
            "reproducibility": copy.deepcopy(self.reproducibility_record),
            "metrics": copy.deepcopy(self.metrics),
            "sources": copy.deepcopy(self.source_records),
        })
        return result

    def run(self) -> int:
        self._validate_inputs()
        self._open_deck()
        self._check_font_embedding()
        self._load_render_manifest()
        self._verify_render_provenance()
        self._load_text_metrics()
        self._read_pdf()
        self._configure_pngs()
        self._check_contract_bindings()
        self._make_page_universe()
        self._check_deck_pages()
        self._check_text_metric_coverage()
        self._check_batch_consistency()
        self._check_repair()
        self._check_migration_objects()
        self._check_pdf_coverage()
        self._check_png_page_sets()
        self._load_build_manifest()
        initial_changes = self.build_manifest.get("change_log") if isinstance(self.build_manifest.get("change_log"), list) else self.plan.get("change_log", [])
        self.final_change_log = copy.deepcopy(initial_changes) if isinstance(initial_changes, list) else []
        attempted = self.manifest.get("attempted_backends", []) if isinstance(self.manifest.get("attempted_backends"), list) else []
        if len(attempted) > 1:
            self.final_change_log.append({"page_index": 0, "slide_id": "global", "action": "renderer_fallback", "reason": " -> ".join(str(item) for item in attempted) + f"; final={self.manifest.get('backend')}"})
        self._load_repro_report()
        self.source_records = self._source_records()
        self.reproducibility_record = self._reproducibility()
        pages = [self._page_record(page) for page in self.pages]
        if not pages or any(page["check"] == "fail" for page in pages) or any(item["severity"] == "error" for item in self.issues):
            overall = "fail"
        elif any(page["check"] == "warn" for page in pages) or any(item["severity"] == "warning" for item in self.issues):
            overall = "warn"
        else:
            overall = "pass"
        total = len(pages)
        pass_count = sum(page["check"] == "pass" for page in pages)
        inherited_count = sum(page["placeholder_inherited"] for page in pages)
        consistent_count = sum(page["pptx_pdf_diff"] == "一致" for page in pages)
        self.metrics = {
            "total_pages": total,
            "pass_pages": pass_count,
            "warn_pages": sum(page["check"] == "warn" for page in pages),
            "fail_pages": sum(page["check"] == "fail" for page in pages),
            "batch_consistency_pass_rate": round(pass_count / total, 6) if total else 0.0,
            "placeholder_inherited_pages": inherited_count,
            "placeholder_inheritance_rate": round(inherited_count / total, 6) if total else 0.0,
            "render_consistent_pages": consistent_count,
            "render_consistency_rate": round(consistent_count / total, 6) if total else 0.0,
            "text_overflow_pages": sum(page["text_overflow"] for page in pages),
            "image_missing_pages": sum(page["image_missing"] for page in pages),
            "manual_review_pages": total - pass_count,
            "global_review_required": any(item.get("page_index") is None and item.get("severity") != "info" for item in self.issues),
            "evidence_entries": len(self.evidence_map.get("evidence", [])) if isinstance(self.evidence_map.get("evidence"), list) else 0,
            "change_records": len(self.final_change_log),
        }
        export = {
            "artifacts": {
                "pptx": self._path_ref(self.deck_path) if self.deck_path.is_file() else None,
                "pdf": self._path_ref(self.pdf_path) if self.pdf_path is not None and self.pdf_path.is_file() else None,
                "pptx_png_dir": self._path_ref(self.pptx_png_dir) if self.direct_ready else None,
                "pdf_png_dir": self._path_ref(self.pdf_png_dir) if self.pdf_png_dir is not None and self.pdf_png_dir.is_dir() else None,
            },
            "overall_check": overall,
            "metrics": self.metrics,
            "pages": pages,
            "issues": self.issues,
        }
        export_schema_errors = self._schema_errors("export_check_schema.json", export)
        for message in export_schema_errors:
            self.issue("schema_validation", message)
        if export_schema_errors:
            overall = "fail"
            export["overall_check"] = "fail"
            self.metrics["global_review_required"] = True
        export_path = self.output / "export_check.json"
        write_json(export_path, export)
        all_compared = bool(pages) and all(page["pptx_pdf_diff"] == "一致" for page in pages)
        if not self.deck_readable:
            status = "failed"
        elif overall == "pass" and self.pdf_count > 0 and all_compared:
            status = "success"
        else:
            status = "partial"
        result = self._result(status, export_path)
        result_schema_errors = self._schema_errors("result_schema.json", result)
        if result_schema_errors:
            for message in result_schema_errors:
                self.issue("schema_validation", message)
            status = "failed" if not self.deck_readable else "partial"
            export["overall_check"] = "fail"
            self.metrics["global_review_required"] = True
            write_json(export_path, export)
            result = self._result(status, export_path)
        write_json(self.output / "result.json", result)
        print(f"{status}: {self.output / 'result.json'}")
        return 0 if status in {"success", "partial"} else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", required=True, help="Final editable CASE.pptx")
    parser.add_argument("--case", required=True, help="Actual runtime case.json")
    parser.add_argument("--plan", required=True, help="deck_plan.json")
    parser.add_argument("--template-spec", required=True, help="template_spec.json")
    parser.add_argument("--content-map", required=True, help="content_layout_map.json")
    parser.add_argument("--font-map", required=True, help="font_map.json")
    parser.add_argument("--evidence-map", required=True, help="evidence_map.json")
    parser.add_argument("--render-manifest", help="render_manifest.json; without it no render diff can pass")
    parser.add_argument("--source-inventory", help="Actual source_inventory.json used for evidence verification")
    parser.add_argument("--output-dir", required=True, help="Directory for export_check.json, result.json, and diff_png")
    parser.add_argument("--repro-report", help="Actual second-run report; a passing current report is required for final success")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return DeckChecker(args).run()
    except Exception as error:
        print(f"check_deck.py: severe I/O or checker failure: {plain_error(error)}", file=sys.stderr)
        try:
            case = load_json(args.case) if args.case else {}
            plan = load_json(args.plan) if args.plan else None
            write_failure_result(args.output_dir, case if isinstance(case, dict) else {}, plain_error(error), "check", plan if isinstance(plan, dict) else None)
        except Exception as failure_error:
            print(f"check_deck.py: unable to write failed result: {plain_error(failure_error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
