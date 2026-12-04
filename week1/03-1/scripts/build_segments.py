#!/usr/bin/env python3
"""Build logical translation segments while retaining every extracted source unit."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from prepare_source import build_translation_plan, write_json

KINDS = {
    "title",
    "author",
    "abstract",
    "body",
    "figure_caption",
    "table",
    "equation",
    "reference",
    "header_footer",
    "other",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Merge only evidence-supported contiguous units; never drop source members."
    )
    parser.add_argument("--units", default="/app/work/source_units.json")
    parser.add_argument("--annotations", default="/app/work/annotations.json")
    parser.add_argument("--out", default="/app/work/segments.json")
    parser.add_argument("--plan", default="/app/work/translation_plan.json")
    parser.add_argument("--markdown", default="", help="Defaults to segments.md beside --out")
    parser.add_argument("--batch-chars", type=int, default=6000)
    parser.add_argument("--batch-units", type=int, default=4)
    return parser.parse_args()


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def fail(message: str) -> None:
    raise ValueError(message)


def main() -> int:
    args = parse_args()
    if args.batch_chars < 1000 or args.batch_units < 1:
        print("error: invalid batch limits", file=sys.stderr)
        return 2
    units_path = Path(args.units)
    annotations_path = Path(args.annotations)
    try:
        source_document = read_json(units_path)
        annotation_document = read_json(annotations_path)
        source_units = source_document["units"]
        if not isinstance(source_units, list) or not source_units:
            fail("source units must be a non-empty array")
        if not isinstance(annotation_document, dict):
            fail("annotations must contain a JSON object")
        annotations = annotation_document.get("annotations", {})
        merges = annotation_document.get("merges", [])
        if not isinstance(annotations, dict) or not isinstance(merges, list):
            fail("annotations and merges have invalid types")
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"error: cannot load segmentation inputs: {exc}", file=sys.stderr)
        return 2

    position = {str(unit["unit_id"]): index for index, unit in enumerate(source_units)}
    if len(position) != len(source_units):
        print("error: duplicate source unit IDs", file=sys.stderr)
        return 2
    normalized_annotations: dict[str, dict[str, str]] = {}
    try:
        for unit_id, value in annotations.items():
            if unit_id not in position:
                fail(f"annotation references unknown unit {unit_id}")
            if not isinstance(value, dict):
                fail(f"annotation for {unit_id} must be an object")
            kind = value.get("kind", "body")
            section = value.get("section", "")
            if not isinstance(kind, str) or kind not in KINDS:
                fail(f"annotation for {unit_id} has unsupported kind {kind!r}")
            if not isinstance(section, str):
                fail(f"section for {unit_id} must be a string")
            normalized_annotations[unit_id] = {"kind": kind, "section": section}
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    merge_by_first: dict[str, dict[str, object]] = {}
    merged_members: set[str] = set()
    try:
        for merge_index, merge in enumerate(merges, start=1):
            if not isinstance(merge, dict):
                fail(f"merge {merge_index} must be an object")
            member_ids = merge.get("member_unit_ids")
            reason = merge.get("reason")
            joiner = merge.get("joiner", " ")
            if not isinstance(member_ids, list) or len(member_ids) < 2:
                fail(f"merge {merge_index} needs at least two member_unit_ids")
            if not all(isinstance(item, str) for item in member_ids):
                fail(f"merge {merge_index} has non-string member IDs")
            if len(set(member_ids)) != len(member_ids):
                fail(f"merge {merge_index} repeats a member")
            if not isinstance(reason, str) or not reason.strip():
                fail(f"merge {merge_index} needs an evidence-based reason")
            if joiner not in {" ", "\n\n"}:
                fail(f"merge {merge_index} joiner must be one space or a blank line")
            unknown = [item for item in member_ids if item not in position]
            if unknown:
                fail(f"merge {merge_index} references unknown units: {unknown}")
            ordered = sorted(member_ids, key=position.__getitem__)
            positions = [position[item] for item in ordered]
            if positions != list(range(positions[0], positions[-1] + 1)):
                fail(f"merge {merge_index} members are not contiguous in source order")
            documents = {source_units[position[item]]["document_id"] for item in ordered}
            if len(documents) != 1:
                fail(f"merge {merge_index} crosses documents")
            overlap = merged_members.intersection(ordered)
            if overlap:
                fail(f"merge {merge_index} reuses members: {sorted(overlap)}")
            merged_members.update(ordered)
            merge_by_first[ordered[0]] = {
                "member_unit_ids": ordered,
                "reason": reason.strip(),
                "joiner": joiner,
                "kind": merge.get("kind"),
                "section": merge.get("section"),
            }
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    logical_units: list[dict[str, object]] = []
    used_segments: set[str] = set()
    source_index = 0
    while source_index < len(source_units):
        first = source_units[source_index]
        first_id = str(first["unit_id"])
        merge = merge_by_first.get(first_id)
        if merge is None:
            member_units = [first]
            segment_id = first_id
            merge_reason = ""
            joiner = ""
        else:
            member_ids = list(merge["member_unit_ids"])
            member_units = [source_units[position[item]] for item in member_ids]
            segment_id = f"L{len(logical_units) + 1:04d}"
            merge_reason = str(merge["reason"])
            joiner = str(merge["joiner"])
            source_index += len(member_units) - 1
        if segment_id in used_segments:
            print(f"error: duplicate logical segment ID {segment_id}", file=sys.stderr)
            return 2
        used_segments.add(segment_id)
        first_annotation = normalized_annotations.get(first_id, {})
        kind = (merge or {}).get("kind") or first_annotation.get("kind", "body")
        section = (merge or {}).get("section") or first_annotation.get("section", "")
        if not isinstance(kind, str) or kind not in KINDS or not isinstance(section, str):
            print(f"error: invalid kind or section for {segment_id}", file=sys.stderr)
            return 2
        text = joiner.join(str(unit["text"]) for unit in member_units) if merge else str(first["text"])
        pages = sorted(
            {int(unit["page"]) for unit in member_units if unit.get("page") is not None}
        )
        logical_units.append(
            {
                "unit_id": segment_id,
                "document_id": first["document_id"],
                "source_path": first["source_path"],
                "source_sha256": first["source_sha256"],
                "page": pages[0] if pages else None,
                "pages": pages,
                "unit_index": len(logical_units) + 1,
                "text": text,
                "char_count": len(text),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "member_unit_ids": [unit["unit_id"] for unit in member_units],
                "members": member_units,
                "kind": kind,
                "section": section,
                "merge_reason": merge_reason,
            }
        )
        source_index += 1

    covered = [member for unit in logical_units for member in unit["member_unit_ids"]]
    if len(covered) != len(source_units) or set(covered) != set(position):
        print("error: logical segmentation does not cover every source unit exactly once", file=sys.stderr)
        return 2
    output_path = Path(args.out)
    write_json(
        output_path,
        {
            "schema_version": "logical-segments/v1",
            "source_units_sha256": hashlib.sha256(units_path.read_bytes()).hexdigest(),
            "annotations_sha256": hashlib.sha256(annotations_path.read_bytes()).hexdigest(),
            "units": logical_units,
            "coverage": {
                "source_units": len(source_units),
                "logical_segments": len(logical_units),
                "members_referenced": len(covered),
                "exactly_once": True,
            },
            "scope_note": "Contiguity and coverage are mechanical checks; merge accuracy requires PDF/visual review.",
        },
    )
    batches = build_translation_plan(logical_units, args.batch_chars, args.batch_units)
    write_json(
        Path(args.plan),
        {
            "schema_version": "translation-plan/v2",
            "segments": str(output_path.resolve()),
            "batch_count": len(batches),
            "batches": batches,
        },
    )
    markdown_lines = ["# Logical translation segments", ""]
    for unit in logical_units:
        markdown_lines.extend(
            [
                f"## {unit['unit_id']}",
                "",
                f"Kind: {unit['kind']}; section: {unit['section'] or '[unassigned]'}; pages: {unit['pages'] or '[text source]'}.",
                "",
                f"Members: {', '.join(unit['member_unit_ids'])}",
                "",
                str(unit["text"]),
                "",
            ]
        )
    markdown_path = (
        Path(args.markdown) if args.markdown else output_path.parent / "segments.md"
    )
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text("\n".join(markdown_lines), encoding="utf-8")
    summary = {
        "status": "success",
        "source_units": len(source_units),
        "logical_segments": len(logical_units),
        "merged_segments": sum(len(unit["member_unit_ids"]) > 1 for unit in logical_units),
        "kind_counts": dict(Counter(str(unit["kind"]) for unit in logical_units)),
        "batch_count": len(batches),
        "segments": str(output_path.resolve()),
        "translation_plan": str(Path(args.plan).resolve()),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
