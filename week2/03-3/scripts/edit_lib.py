#!/usr/bin/env python3
"""Constrained, source-preserving SVG text edits with deterministic evidence records."""
from __future__ import annotations

import copy
import hashlib
import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from diagram_lib import SVG_NS, canonical, file_sha256, write_json


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _text(element):
    return "".join(element.itertext())


def _namespaces(source):
    for _, item in ET.iterparse(source, events=("start-ns",)):
        prefix, uri = item
        try:
            ET.register_namespace(prefix or "", uri)
        except ValueError:
            pass


def _structure(root):
    """Non-text geometry and attributes must remain exactly unchanged."""
    return [
        (element.tag, sorted(element.attrib.items()))
        for element in root.iter()
        if _local(element.tag) not in {"text", "tspan", "title", "desc"}
    ]


def edit_svg(source_path, edit_document, source_map):
    source_path = Path(source_path)
    cid = edit_document.get("case_id")
    operations = edit_document.get("operations")
    if not cid:
        raise ValueError("Edit document needs the actual case_id")
    if source_map.get("case_id") != cid:
        raise ValueError("Edit document case_id does not match source_map.case_id")
    if not isinstance(operations, list) or not operations:
        raise ValueError("Source-preserving edit needs at least one explicit text operation")
    source_ids = {s.get("source_id") for s in source_map.get("sources", []) if isinstance(s, dict)}
    for source in source_map.get("sources", []):
        if not isinstance(source, dict) or any(source.get(field) in (None, "", {}, []) for field in ("source_id", "file", "kind", "version", "locator")):
            raise ValueError("Edit source_map has a source with incomplete identity/version/locator")
    _namespaces(source_path)
    tree = ET.parse(source_path)
    root = tree.getroot()
    if _local(root.tag) != "svg":
        raise ValueError("Only an actual SVG source can be edited by this gate")
    before_structure = _structure(root)
    before_ids = Counter(element.get("id") for element in root.iter() if element.get("id"))
    before_other_text = [_text(e) for e in root.iter() if _local(e.tag) in {"title", "desc"}]
    edited = set()
    records = []

    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise ValueError(f"Edit operation {index} is not an object")
        opid = operation.get("operation_id") or f"EDIT_{index + 1}"
        if opid in edited:
            raise ValueError(f"Duplicate operation_id {opid}")
        edited.add(opid)
        old, new = operation.get("match_text"), operation.get("new_text")
        if not isinstance(old, str) or not old or not isinstance(new, str) or (not new and not operation.get("allow_empty")):
            raise ValueError(f"Edit {opid} needs nonempty match_text and new_text (or explicit allow_empty)")
        linked_sources = operation.get("source_ids", [])
        if not linked_sources or any(sid not in source_ids for sid in linked_sources):
            raise ValueError(f"Edit {opid} must reference existing source_map source_ids")
        target_id = operation.get("target_id")
        parents = [root]
        if target_id:
            parents = [e for e in root.iter() if e.get("id") == target_id]
            if len(parents) != 1:
                raise ValueError(f"Edit {opid} target_id {target_id!r} must identify exactly one SVG element")
        candidates = []
        for parent in parents:
            candidates.extend(e for e in parent.iter() if _local(e.tag) == "text" and _text(e) == old)
        # Nested candidates are not expected; de-duplicate by object identity.
        unique = {id(element): element for element in candidates}
        candidates = list(unique.values())
        if len(candidates) != 1:
            raise ValueError(f"Edit {opid} match_text must be unique within target scope; found {len(candidates)}")
        target = candidates[0]
        descendants = list(target.iter())[1:]
        removed_ids = [e.get("id") for e in descendants if e.get("id")]
        collapsed_tspans = sum(_local(e.tag) == "tspan" for e in descendants)
        if removed_ids:
            raise ValueError(f"Edit {opid} would remove named child text IDs {removed_ids}; use a format-aware manual edit")
        for child in list(target):
            target.remove(child)
        target.text = new
        records.append({"operation_id": opid, "target_id": target_id or target.get("id"), "before": old, "after": new, "reason": operation.get("reason", "case-requested text edit"), "source_ids": linked_sources, "collapsed_unnamed_tspans": collapsed_tspans})

    after_ids = Counter(element.get("id") for element in root.iter() if element.get("id"))
    if before_ids != after_ids:
        raise ValueError("Source preservation failed: named SVG IDs changed")
    if before_structure != _structure(root):
        raise ValueError("Source preservation failed: geometry, styles or non-text attributes changed")
    after_other_text = [_text(e) for e in root.iter() if _local(e.tag) in {"title", "desc"}]
    if before_other_text != after_other_text:
        raise ValueError("Source preservation failed: unrelated title/description changed")
    svg_text = ET.tostring(root, encoding="unicode", short_empty_elements=True) + "\n"
    report = {
        "schema_version": "sourcebound-svg-edit/v1", "case_id": cid,
        "status": "pass", "summary": {"pass": len(records), "warn": 0, "fail": 0, "edit_operations": len(records)},
        "source_file": str(source_path), "source_sha256": file_sha256(source_path),
        "source_preservation": {"passed": True, "named_ids_preserved": sum(before_ids.values()), "geometry_and_styles_unchanged": True, "unrelated_title_description_unchanged": True},
        "operations": records,
    }
    return svg_text, report


def reproduce_edit(source_path, edit_document, source_map, out_path):
    outputs = [edit_svg(source_path, copy.deepcopy(edit_document), source_map) for _ in range(2)]
    hashes = [hashlib.sha256(svg.encode("utf-8")).hexdigest() for svg, _ in outputs]
    report_hashes = [hashlib.sha256(canonical(report["operations"]).encode("utf-8")).hexdigest() for _, report in outputs]
    passed = hashes[0] == hashes[1] and report_hashes[0] == report_hashes[1]
    report = {
        "schema_version": "sourcebound-reproducibility/v1", "case_id": edit_document.get("case_id"),
        "passed": passed, "method": "Two actual in-memory source-preserving SVG edits; compared complete SVG and operation-record hashes.",
        "runs": [{"run": 1, "svg_sha256": hashes[0], "operations_sha256": report_hashes[0]}, {"run": 2, "svg_sha256": hashes[1], "operations_sha256": report_hashes[1]}],
    }
    write_json(out_path, report)
    return report
