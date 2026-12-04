#!/usr/bin/env python3
"""Prepare a paragraph-level evidence index from two paper materials.

The index preserves the supplied JATS paragraph identifiers. It never invents
page numbers or paragraph identifiers. Missing identifiers stay null and retain
an ordinal for human inspection.

Supported material forms:
  * UTF-8 text: blank-line-separated blocks become paragraphs.
  * JSON: nested objects containing a non-empty text/content/value string and,
    when available, id/paragraph_id/paragraphId/jats_id/xml:id.

Usage:
  python3 prepare_corpus.py \
    --primary /input/primary-material.json \
    --secondary /input/secondary-material.json \
    --manifest /input/corpus-manifest.json \
    --out /app/work/paragraphs.jsonl

Source IDs can be supplied explicitly with --primary-source-id and
--secondary-source-id when the manifest layout is not recognized. Exit code is
nonzero on unreadable input, missing source IDs, empty output, or conflicting
paragraph IDs. Python 3.8+; standard library only.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ID_KEYS = ("paragraph_id", "paragraphId", "jats_id", "xml:id", "id")
TEXT_KEYS = ("text", "content", "value")
ROLE_KEYS = ("primary", "secondary")
CONTAINER_KEYS = (
    "documents", "papers", "sources", "items", "materials", "corpus",
    "paragraphs", "sections", "body", "content", "children",
)


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def walk_objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_objects(child)


def source_id_from_manifest(manifest_path, role):
    if not manifest_path:
        return None
    data = read_json(manifest_path)
    if isinstance(data, dict) and isinstance(data.get(role), dict):
        candidate = data[role]
        for key in ("source_id", "sourceId", "id"):
            if candidate.get(key):
                return str(candidate[key])
    # Fallback: find an object explicitly tagged with this role.
    for obj in walk_objects(data):
        role_value = obj.get("role") or obj.get("material_role") or obj.get("position")
        if str(role_value).lower() == role:
            for key in ("source_id", "sourceId", "id"):
                if obj.get(key):
                    return str(obj[key])
    return None


def paragraph_id(obj):
    for key in ID_KEYS:
        value = obj.get(key)
        if value is not None and str(value).strip():
            return str(value)
    return None


def paragraph_text(obj):
    for key in TEXT_KEYS:
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def section_name(obj, inherited=None):
    for key in ("section", "section_title", "title"):
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return inherited


def extract_json_paragraphs(data):
    """Return (paragraph_id, section, text) candidates in document order."""
    found = []

    def visit(value, inherited_section=None):
        if isinstance(value, dict):
            current_section = section_name(value, inherited_section)
            text = paragraph_text(value)
            if text is not None:
                found.append((paragraph_id(value), current_section, text))
                # A paragraph's inline content must not be emitted twice.
                return
            for key in CONTAINER_KEYS:
                if key in value:
                    visit(value[key], current_section)
            # Also support unknown wrappers without re-traversing known keys.
            known = set(CONTAINER_KEYS) | set(ID_KEYS) | set(TEXT_KEYS)
            known |= {"section", "section_title", "title"}
            for key, child in value.items():
                if key not in known and isinstance(child, (dict, list)):
                    visit(child, current_section)
        elif isinstance(value, list):
            for child in value:
                visit(child, inherited_section)

    visit(data)
    return found


def extract_text_paragraphs(text):
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    return [(None, None, block) for block in blocks]


def normalize_material(path, source_id):
    material_path = Path(path)
    if material_path.suffix.lower() == ".json":
        candidates = extract_json_paragraphs(read_json(material_path))
    else:
        candidates = extract_text_paragraphs(material_path.read_text(encoding="utf-8"))
    records = []
    for ordinal, (pid, section, text) in enumerate(candidates, 1):
        records.append({
            "source_id": source_id,
            "paragraph_id": pid,
            "section": section,
            "ordinal": ordinal,
            "text": text,
        })
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", required=True)
    parser.add_argument("--secondary", required=True)
    parser.add_argument("--manifest")
    parser.add_argument("--primary-source-id")
    parser.add_argument("--secondary-source-id")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    try:
        primary_id = args.primary_source_id or source_id_from_manifest(args.manifest, "primary")
        secondary_id = args.secondary_source_id or source_id_from_manifest(args.manifest, "secondary")
        if not primary_id or not secondary_id:
            raise ValueError(
                "cannot determine both source IDs; supply --primary-source-id and "
                "--secondary-source-id explicitly"
            )
        if primary_id == secondary_id:
            raise ValueError("primary and secondary source IDs must differ")
        records = normalize_material(args.primary, primary_id)
        records += normalize_material(args.secondary, secondary_id)
        if not records:
            raise ValueError("no paragraphs were extracted from either material")

        seen = {}
        for record in records:
            pid = record["paragraph_id"]
            if pid is None:
                continue
            key = (record["source_id"], pid)
            if key in seen and seen[key] != record["text"]:
                raise ValueError(f"conflicting text for paragraph {key[0]}:{key[1]}")
            seen[key] = record["text"]

        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        identified = sum(record["paragraph_id"] is not None for record in records)
        print(json.dumps({
            "status": "success",
            "output": str(output),
            "paragraphs": len(records),
            "identified_paragraphs": identified,
            "unidentified_paragraphs": len(records) - identified,
            "source_ids": [primary_id, secondary_id],
        }, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"prepare_corpus.py: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
