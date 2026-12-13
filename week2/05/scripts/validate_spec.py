#!/usr/bin/env python3
"""Validate an editable relationship-schematic specification without guessing content."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "editable-relationship-spec/v1"
RELATION_TYPES = {
    "activation",
    "inhibition",
    "causal",
    "correlation",
    "contains",
    "parallel",
    "upstream",
    "temporal",
}
MARKERS = {"circle", "square", "triangle", "diamond", "cross"}
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def resolve_inside(root: Path, value: str) -> Path:
    candidate = Path(value)
    resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"path escapes source root: {value}") from exc
    return resolved


class Validator:
    def __init__(self, source_root: Path | None = None) -> None:
        self.source_root = source_root.resolve() if source_root else None
        self.errors: list[dict[str, str]] = []
        self.warnings: list[dict[str, str]] = []
        self.checked_files: set[Path] = set()

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def warn(self, code: str, path: str, message: str) -> None:
        self.warnings.append({"code": code, "path": path, "message": message})

    def check_id(self, value: Any, path: str, seen: set[str]) -> bool:
        if not isinstance(value, str) or not ID_RE.fullmatch(value):
            self.error(
                "invalid_id",
                path,
                "ID must match [A-Za-z][A-Za-z0-9_.-]{0,63}.",
            )
            return False
        if value in seen:
            self.error("duplicate_id", path, f"Duplicate element ID: {value}")
            return False
        seen.add(value)
        return True

    def check_file(
        self, value: str, path: str, expected_sha256: str | None = None
    ) -> Path | None:
        if not self.source_root:
            return None
        try:
            resolved = resolve_inside(self.source_root, value)
        except ValueError as exc:
            self.error("source_outside_root", path, str(exc))
            return None
        if not resolved.is_file():
            self.error("material_missing", path, f"Source file does not exist: {value}")
            return None
        if expected_sha256:
            if not SHA256_RE.fullmatch(expected_sha256):
                self.error("invalid_sha256", path, "SHA-256 must contain 64 hex digits.")
            else:
                actual = sha256_file(resolved)
                if actual.lower() != expected_sha256.lower():
                    self.error(
                        "source_hash_mismatch",
                        path,
                        f"SHA-256 mismatch for {value}: actual {actual}.",
                    )
        self.checked_files.add(resolved)
        return resolved

    def check_sources(self, obj: Any, path: str) -> None:
        if not isinstance(obj, dict):
            return
        sources = obj.get("sources")
        if not isinstance(sources, list) or not sources:
            self.error(
                "missing_sources",
                f"{path}.sources",
                "A non-empty source list with file and locator is required.",
            )
            return
        for index, source in enumerate(sources):
            item_path = f"{path}.sources[{index}]"
            if not isinstance(source, dict):
                self.error("invalid_source", item_path, "Source must be an object.")
                continue
            file_value = source.get("file")
            locator = source.get("locator")
            if not isinstance(file_value, str) or not file_value.strip():
                self.error("invalid_source", f"{item_path}.file", "Source file is required.")
            if not isinstance(locator, str) or not locator.strip():
                self.error(
                    "invalid_source",
                    f"{item_path}.locator",
                    "A page, paragraph, table/cell, or other locator is required.",
                )
            if isinstance(file_value, str) and file_value.strip():
                expected = source.get("sha256")
                if expected is not None and not isinstance(expected, str):
                    self.error("invalid_sha256", f"{item_path}.sha256", "SHA-256 must be text.")
                    expected = None
                self.check_file(file_value, f"{item_path}.file", expected)

    def check_data_mapping(
        self, mapping: dict[str, Any], path: str, entity_ids: set[str]
    ) -> None:
        file_value = mapping.get("file")
        column = mapping.get("category_column")
        categories = mapping.get("categories")
        if not isinstance(file_value, str) or not file_value.strip():
            self.error("invalid_data_mapping", f"{path}.file", "CSV data file is required.")
        if not isinstance(column, str) or not column.strip():
            self.error(
                "invalid_data_mapping",
                f"{path}.category_column",
                "Category column is required.",
            )
        if not isinstance(categories, list) or not categories:
            self.error(
                "invalid_data_mapping",
                f"{path}.categories",
                "At least one category-to-legend mapping is required.",
            )
            return
        expected_values: set[str] = set()
        colors: set[str] = set()
        markers: set[str] = set()
        for index, category in enumerate(categories):
            item_path = f"{path}.categories[{index}]"
            if not isinstance(category, dict):
                self.error("invalid_data_mapping", item_path, "Category must be an object.")
                continue
            value = category.get("value")
            label = category.get("label")
            color = category.get("color")
            marker = category.get("marker")
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                self.error("invalid_data_mapping", f"{item_path}.value", "Category value is required.")
                continue
            value_text = str(value)
            if value_text in expected_values:
                self.error("duplicate_category", item_path, f"Duplicate category: {value_text}")
            expected_values.add(value_text)
            if not isinstance(label, str) or not label.strip():
                self.error("invalid_data_mapping", f"{item_path}.label", "Legend label is required.")
            if not isinstance(color, str) or not COLOR_RE.fullmatch(color):
                self.error("invalid_color", f"{item_path}.color", "Use #RRGGBB color.")
            elif color.lower() in colors:
                self.error("ambiguous_legend", f"{item_path}.color", "Category colors must be unique.")
            else:
                colors.add(color.lower())
            if marker not in MARKERS:
                self.error(
                    "invalid_marker",
                    f"{item_path}.marker",
                    f"Marker must be one of {sorted(MARKERS)}.",
                )
            elif marker in markers:
                self.error("ambiguous_legend", f"{item_path}.marker", "Category markers must be unique.")
            else:
                markers.add(marker)
        target_ids = mapping.get("target_ids", [])
        if not isinstance(target_ids, list):
            self.error("invalid_data_mapping", f"{path}.target_ids", "target_ids must be a list.")
        else:
            for target in target_ids:
                if target not in entity_ids:
                    self.error(
                        "unknown_data_target",
                        f"{path}.target_ids",
                        f"Unknown target entity: {target}",
                    )
        self.check_sources(mapping, path)
        if not self.source_root:
            self.warn(
                "data_file_not_checked",
                path,
                "CSV-to-legend equality was not checked; provide --source-root for a real run.",
            )
            return
        if not isinstance(file_value, str) or not isinstance(column, str):
            return
        csv_path = self.check_file(file_value, f"{path}.file")
        if not csv_path:
            return
        try:
            with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                if not reader.fieldnames or column not in reader.fieldnames:
                    self.error(
                        "missing_data_column",
                        f"{path}.category_column",
                        f"Column {column!r} is absent from {file_value}.",
                    )
                    return
                rows = list(reader)
        except (OSError, UnicodeError, csv.Error) as exc:
            self.error("data_read_failed", f"{path}.file", str(exc))
            return
        if not rows:
            self.error("empty_source_data", f"{path}.file", "CSV contains no data rows.")
            return
        actual_values = {str(row.get(column, "")) for row in rows if str(row.get(column, "")) != ""}
        missing = sorted(actual_values - expected_values)
        unused = sorted(expected_values - actual_values)
        if missing or unused:
            self.error(
                "data_legend_mismatch",
                f"{path}.categories",
                f"CSV/legend mismatch; unmapped data values={missing}, unused legend values={unused}.",
            )


def validate_spec(spec: Any, source_root: Path | None = None) -> dict[str, Any]:
    validator = Validator(source_root)
    seen_ids: set[str] = set()
    if not isinstance(spec, dict):
        validator.error("invalid_spec", "$", "Specification must be a JSON object.")
        return {"status": "invalid", "errors": validator.errors, "warnings": validator.warnings}
    if spec.get("schema_version") != SCHEMA_VERSION:
        validator.error(
            "invalid_schema_version",
            "$.schema_version",
            f"Expected {SCHEMA_VERSION}.",
        )
    if not isinstance(spec.get("case_id"), str) or not spec.get("case_id", "").strip():
        validator.error("missing_case_id", "$.case_id", "Use the actual case identifier.")
    if not isinstance(spec.get("title"), str) or not spec.get("title", "").strip():
        validator.error("missing_title", "$.title", "Figure title is required.")
    canvas = spec.get("canvas", {"width": 1200, "height": 700})
    if not isinstance(canvas, dict):
        validator.error("invalid_canvas", "$.canvas", "Canvas must be an object.")
        canvas = {}
    for dimension, minimum in (("width", 300), ("height", 240)):
        value = canvas.get(dimension, 1200 if dimension == "width" else 700)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not minimum <= value <= 10000:
            validator.error(
                "invalid_canvas",
                f"$.canvas.{dimension}",
                f"Dimension must be numeric and between {minimum} and 10000.",
            )
    entities = spec.get("entities")
    entity_ids: set[str] = set()
    if not isinstance(entities, list) or not entities:
        validator.error("missing_entities", "$.entities", "At least one entity is required.")
        entities = []
    for index, entity in enumerate(entities):
        path = f"$.entities[{index}]"
        if not isinstance(entity, dict):
            validator.error("invalid_entity", path, "Entity must be an object.")
            continue
        entity_id = entity.get("id")
        if validator.check_id(entity_id, f"{path}.id", seen_ids):
            entity_ids.add(entity_id)
        if not isinstance(entity.get("label"), str) or not entity.get("label", "").strip():
            validator.error("missing_label", f"{path}.label", "Entity label is required.")
        validator.check_sources(entity, path)
        attributes = entity.get("attributes", [])
        if not isinstance(attributes, list):
            validator.error("invalid_attributes", f"{path}.attributes", "Attributes must be a list.")
            continue
        for attr_index, attribute in enumerate(attributes):
            attr_path = f"{path}.attributes[{attr_index}]"
            if not isinstance(attribute, dict):
                validator.error("invalid_attribute", attr_path, "Attribute must be an object.")
                continue
            if not isinstance(attribute.get("name"), str) or not attribute.get("name", "").strip():
                validator.error("invalid_attribute", f"{attr_path}.name", "Attribute name is required.")
            if "value" not in attribute:
                validator.error("invalid_attribute", f"{attr_path}.value", "Attribute value is required.")
            value = attribute.get("value")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                if not isinstance(attribute.get("unit"), str) or not attribute.get("unit", "").strip():
                    validator.error(
                        "missing_unit",
                        f"{attr_path}.unit",
                        "Numeric attributes require the source unit.",
                    )
            validator.check_sources(attribute, attr_path)
    relations = spec.get("relations", [])
    if not isinstance(relations, list):
        validator.error("invalid_relations", "$.relations", "Relations must be a list.")
        relations = []
    for index, relation in enumerate(relations):
        path = f"$.relations[{index}]"
        if not isinstance(relation, dict):
            validator.error("invalid_relation", path, "Relation must be an object.")
            continue
        validator.check_id(relation.get("id"), f"{path}.id", seen_ids)
        relation_type = relation.get("type")
        if relation_type not in RELATION_TYPES:
            validator.error(
                "invalid_relation_type",
                f"{path}.type",
                f"Use one of {sorted(RELATION_TYPES)}; generic arrows are not accepted.",
            )
        for endpoint in ("from", "to"):
            if relation.get(endpoint) not in entity_ids:
                validator.error(
                    "unknown_endpoint",
                    f"{path}.{endpoint}",
                    f"Unknown entity endpoint: {relation.get(endpoint)}",
                )
        if relation.get("from") == relation.get("to") and relation_type in {"correlation", "parallel"}:
            validator.error("invalid_self_relation", path, f"Self {relation_type} is not meaningful.")
        validator.check_sources(relation, path)
    groups = spec.get("groups", [])
    if not isinstance(groups, list):
        validator.error("invalid_groups", "$.groups", "Groups must be a list.")
        groups = []
    for index, group in enumerate(groups):
        path = f"$.groups[{index}]"
        if not isinstance(group, dict):
            validator.error("invalid_group", path, "Group must be an object.")
            continue
        validator.check_id(group.get("id"), f"{path}.id", seen_ids)
        if not isinstance(group.get("label"), str) or not group.get("label", "").strip():
            validator.error("missing_label", f"{path}.label", "Group label is required.")
        members = group.get("members")
        if not isinstance(members, list) or not members:
            validator.error("invalid_group", f"{path}.members", "Group members are required.")
        else:
            if len(set(members)) != len(members):
                validator.error("duplicate_group_member", f"{path}.members", "Duplicate member.")
            for member in members:
                if member not in entity_ids:
                    validator.error("unknown_group_member", f"{path}.members", f"Unknown entity: {member}")
        validator.check_sources(group, path)
    mappings = spec.get("data_mappings", [])
    if not isinstance(mappings, list):
        validator.error("invalid_data_mappings", "$.data_mappings", "Data mappings must be a list.")
        mappings = []
    for index, mapping in enumerate(mappings):
        path = f"$.data_mappings[{index}]"
        if not isinstance(mapping, dict):
            validator.error("invalid_data_mapping", path, "Data mapping must be an object.")
            continue
        validator.check_id(mapping.get("id"), f"{path}.id", seen_ids)
        validator.check_data_mapping(mapping, path, entity_ids)
    uncertainties = spec.get("uncertainties", [])
    if not isinstance(uncertainties, list):
        validator.error("invalid_uncertainties", "$.uncertainties", "Uncertainties must be a list.")
        uncertainties = []
    for index, uncertainty in enumerate(uncertainties):
        path = f"$.uncertainties[{index}]"
        if not isinstance(uncertainty, dict) or not isinstance(uncertainty.get("message"), str):
            validator.error("invalid_uncertainty", path, "Uncertainty message is required.")
            continue
        for element_id in uncertainty.get("element_ids", []):
            if element_id not in seen_ids:
                validator.error("unknown_uncertainty_target", path, f"Unknown element: {element_id}")
    provenance = spec.get("provenance", {})
    if provenance is not None and not isinstance(provenance, dict):
        validator.error("invalid_provenance", "$.provenance", "Provenance must be an object.")
        provenance = {}
    inputs = provenance.get("inputs", []) if isinstance(provenance, dict) else []
    if not isinstance(inputs, list):
        validator.error("invalid_provenance", "$.provenance.inputs", "Inputs must be a list.")
        inputs = []
    for index, item in enumerate(inputs):
        path = f"$.provenance.inputs[{index}]"
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            validator.error("invalid_provenance", path, "Input path is required.")
            continue
        digest = item.get("sha256")
        if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            validator.error("invalid_sha256", f"{path}.sha256", "Input SHA-256 is required.")
            digest = None
        validator.check_file(item["path"], f"{path}.path", digest)
    if not source_root:
        validator.warn(
            "source_files_not_checked",
            "$",
            "Source structure was checked, but file existence/hashes require --source-root.",
        )
    return {
        "status": "valid" if not validator.errors else "invalid",
        "schema_version": spec.get("schema_version"),
        "case_id": spec.get("case_id"),
        "counts": {
            "entities": len(entities),
            "relations": len(relations),
            "groups": len(groups),
            "data_mappings": len(mappings),
            "uncertainties": len(uncertainties),
        },
        "checked_file_count": len(validator.checked_files),
        "errors": validator.errors,
        "warnings": validator.warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report and args.report.resolve() == args.spec.resolve():
        parser.error("--report must not overwrite --spec")
    try:
        spec = load_json(args.spec)
        report = validate_spec(spec, args.source_root)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report = {"status": "invalid", "errors": [{"code": "read_failed", "path": "$", "message": str(exc)}], "warnings": []}
    if args.report:
        try:
            write_json(args.report, report)
        except OSError as exc:
            print(f"Failed to write report: {exc}", file=sys.stderr)
            return 1
    stream = sys.stdout if report["status"] == "valid" else sys.stderr
    print(json.dumps(report, ensure_ascii=False, indent=2), file=stream)
    return 0 if report["status"] == "valid" else 2


if __name__ == "__main__":
    raise SystemExit(main())
