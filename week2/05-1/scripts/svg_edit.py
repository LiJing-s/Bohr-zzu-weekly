#!/usr/bin/env python3
"""Apply minimal, logged edits to an existing SVG while preserving other elements."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
from quality_checks import build_coverage, make_source_ref

SVG = "http://www.w3.org/2000/svg"
FONT = "Noto Sans CJK SC, DejaVu Sans, Arial, sans-serif"
ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
ALLOWED_COLORS = {
    "#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9",
    "#FFFFFF", "#1A1A1A", "#333333", "#666666", "#B3B3B3", "#E6E6E6",
    "#F5F5F5", "#E5F1F7", "#FBF1DC", "#E2F2EC", "#F5E8F0",
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def direct_signature(element: ET.Element) -> dict[str, Any]:
    return {"tag": element.tag, "attributes": dict(element.attrib), "own_text": " ".join((element.text or "").split())}


def id_signatures(root: ET.Element) -> dict[str, dict[str, Any]]:
    return {e.get("id"): direct_signature(e) for e in root.iter() if e.get("id")}


def find_id(root: ET.Element, element_id: str) -> ET.Element:
    if root.get("id") == element_id:
        return root
    for element in root.iter():
        if element.get("id") == element_id:
            return element
    raise ValueError(f"Target ID not found: {element_id}")


def parent_map(root: ET.Element) -> dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in parent}


def color(value: str) -> str:
    if value == "none":
        return value
    if value.upper() not in ALLOWED_COLORS:
        raise ValueError(f"Color outside fixed palette: {value}")
    return value.upper()


def add_text(parent: ET.Element, op: dict[str, Any]) -> None:
    size = float(op.get("font_size", 18))
    if size * (96 / 72 if op.get("font_unit") == "pt" else 1) < 10.6667:
        raise ValueError("New text would be smaller than 8 pt")
    attrs = {
        "id": op["id"], "x": str(float(op["x"])), "y": str(float(op["y"])),
        "font-family": FONT, "font-size": str(size), "fill": color(op.get("fill", "#1A1A1A")),
    }
    if op.get("anchor"):
        attrs["text-anchor"] = op["anchor"]
    element = ET.SubElement(parent, f"{{{SVG}}}text", attrs)
    element.text = str(op["text"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--operations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-map-in", type=Path)
    parser.add_argument("--source-map-out", type=Path, required=True)
    parser.add_argument("--change-log-out", type=Path, required=True)
    parser.add_argument("--case-id")
    args = parser.parse_args()
    try:
        original_bytes = args.input.read_bytes()
        for event, ns in ET.iterparse(args.input, events=("start-ns",)):
            prefix, uri = ns
            ET.register_namespace(prefix or "", uri)
        parser_xml = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        original = ET.fromstring(original_bytes, parser=parser_xml)
        root = copy.deepcopy(original)
        before = id_signatures(original)
        config = json.loads(args.operations.read_text(encoding="utf-8"))
        operations = config.get("operations")
        if not isinstance(operations, list):
            raise ValueError("operations must be a JSON array")
        existing_ids = set(before)
        changes, touched = [], set()

        for index, op in enumerate(operations):
            name = op.get("op")
            target_id = op.get("id") or op.get("parent")
            if name in ("update_text", "set_attribute", "remove_element", "add_text", "add_annotation"):
                if not target_id:
                    raise ValueError(f"Operation {index} lacks target id")
            if name == "update_text":
                target = find_id(root, op["id"])
                if target.tag.rsplit("}", 1)[-1] != "text":
                    raise ValueError(f"update_text target is not <text>: {op['id']}")
                old = "".join(target.itertext())
                for child in list(target):
                    target.remove(child)
                target.text = str(op["text"])
                touched.add(op["id"])
                changes.append({"index": index, "op": name, "id": op["id"], "old": old, "new": op["text"]})
            elif name == "set_attribute":
                target = find_id(root, op["id"])
                attr_name = op["name"]
                if attr_name in ("href", "{http://www.w3.org/1999/xlink}href"):
                    raise ValueError("Editing image references is not a source-preserving vector operation")
                if attr_name == "id":
                    raise ValueError("Stable element IDs cannot be renamed during source-preserving edits")
                value = color(str(op["value"])) if attr_name in ("fill", "stroke", "color") else str(op["value"])
                old = target.get(attr_name)
                target.set(attr_name, value)
                touched.add(op["id"])
                changes.append({"index": index, "op": name, "id": op["id"], "attribute": attr_name, "old": old, "new": value})
            elif name in ("add_text", "add_annotation"):
                parent = find_id(root, op["parent"])
                new_id = op["id"]
                if not ID_RE.fullmatch(new_id) or new_id in existing_ids:
                    raise ValueError(f"New ID is duplicate or invalid: {new_id}")
                if name == "add_text":
                    add_text(parent, op)
                else:
                    group = ET.SubElement(parent, f"{{{SVG}}}g", {"id": new_id})
                    x, y = float(op["x"]), float(op["y"])
                    width, height = float(op.get("width", 180)), float(op.get("height", 70))
                    ET.SubElement(group, f"{{{SVG}}}rect", {"x": str(x), "y": str(y), "width": str(width), "height": str(height), "rx": "10", "fill": color(op.get("fill", "#FFFFFF")), "stroke": color(op.get("stroke", "#0072B2")), "stroke-width": "2"})
                    add_text(group, {"id": f"text-{new_id}", "x": x + width / 2, "y": y + height / 2, "text": op["label"], "font_size": op.get("font_size", 18), "anchor": "middle"})
                existing_ids.add(new_id)
                if name == "add_annotation":
                    existing_ids.add(f"text-{new_id}")
                touched.add(new_id)
                changes.append({"index": index, "op": name, "id": new_id, "parent": op["parent"], "new": op})
            elif name == "remove_element":
                target = find_id(root, op["id"])
                if target is root:
                    raise ValueError("Cannot remove SVG root")
                parents = parent_map(root)
                parents[target].remove(target)
                touched.add(op["id"])
                changes.append({"index": index, "op": name, "id": op["id"], "old_sha256": hashlib.sha256(ET.tostring(target)).hexdigest()})
            else:
                raise ValueError(f"Unsupported operation: {name}")

        after = id_signatures(root)
        changed_existing = sorted(eid for eid in set(before) & set(after) if before[eid] != after[eid])
        removed = sorted(set(before) - set(after))
        unexpected = sorted(eid for eid in changed_existing if eid not in touched)
        if unexpected:
            raise ValueError("Unexpected changes to preserved elements: " + ", ".join(unexpected))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        ET.ElementTree(root).write(args.output, encoding="utf-8", xml_declaration=True, short_empty_elements=True)

        if args.source_map_in:
            source_map = json.loads(args.source_map_in.read_text(encoding="utf-8"))
        else:
            source_map = {"schema_version": "1.1.0", "case_id": args.case_id or args.output.stem, "records": []}
        records = source_map.setdefault("records", [])
        records[:] = [record for record in records if record.get("element_id") not in set(removed)]
        additions = config.get("source_map_additions", [])
        if not isinstance(additions, list):
            raise ValueError("source_map_additions must be an array")
        for record in additions:
            required = {"element_id", "role", "label", "source_file", "quote", "confidence", "check"}
            if not required.issubset(record):
                raise ValueError(f"Incomplete source_map addition: {record.get('element_id')}")
            records[:] = [old for old in records if old.get("element_id") != record["element_id"]]
            records.append(record)
        for record in records:
            record["source_ref"] = make_source_ref(record)
            confidence = record.get("confidence")
            if record.get("evidence_status") not in ("anchored", "low_confidence", "missing"):
                record["evidence_status"] = "low_confidence" if isinstance(confidence, (int, float)) and confidence < 0.8 else "anchored"
            if record["evidence_status"] != "anchored" and record.get("check") == "pass":
                record["check"] = "warn"
        records.sort(key=lambda r: r.get("element_id", ""))
        source_map["schema_version"] = "1.1.0"
        source_map["coverage"] = build_coverage(records)
        args.source_map_out.parent.mkdir(parents=True, exist_ok=True)
        args.source_map_out.write_text(json.dumps(source_map, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        change_log = {
            "schema_version": "1.0.0",
            "input": str(args.input), "output": str(args.output),
            "input_sha256": hashlib.sha256(original_bytes).hexdigest(), "output_sha256": digest(args.output),
            "operations": changes,
            "preservation": {"changed_existing_ids": changed_existing, "removed_ids": removed, "unexpected_changes": unexpected, "unchanged_existing_ids": sorted(set(before) & set(after) - set(changed_existing))},
        }
        args.change_log_out.parent.mkdir(parents=True, exist_ok=True)
        args.change_log_out.write_text(json.dumps(change_log, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": "success", "output": str(args.output), "operations": len(changes), "unexpected_changes": unexpected}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, ET.ParseError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
