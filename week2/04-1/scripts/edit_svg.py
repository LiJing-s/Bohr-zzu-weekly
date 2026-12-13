#!/usr/bin/env python3
"""Apply evidence-linked edits to an existing SVG without rasterizing it.

The input is never overwritten. Operations address stable SVG element IDs and
produce a machine-readable before/after change record.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TOOL_VERSION = "1.0.0"
ALLOWED_ATTRIBUTES = {
    "fill", "stroke", "stroke-width", "stroke-dasharray", "x", "y", "x1", "x2", "y1", "y2",
    "cx", "cy", "r", "width", "height", "transform", "opacity", "d", "points", "font-size",
    "font-family", "text-anchor", "style", "viewBox",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_operations(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    operations = data.get("operations") if isinstance(data, dict) else data
    if not isinstance(operations, list) or not operations:
        raise ValueError("Edit file must contain a non-empty operations array.")
    for index, op in enumerate(operations):
        if not isinstance(op, dict):
            raise ValueError(f"Operation {index} is not an object.")
        if not op.get("source_refs") or not isinstance(op.get("source_refs"), list):
            raise ValueError(f"Operation {index} requires source_refs tied to the actual case source register.")
        if not str(op.get("rationale", "")).strip():
            raise ValueError(f"Operation {index} requires a case-specific rationale.")
    return operations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--operations", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    source, target = Path(args.input).resolve(), Path(args.output).resolve()
    report_path = Path(args.report).resolve()
    report: dict[str, Any] = {"tool": "edit_svg", "tool_version": TOOL_VERSION, "status": "failed", "input": source.name, "output": target.name, "changes": [], "errors": []}

    def finish(code: int) -> int:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return code

    if source == target:
        report["errors"].append({"code": "overwrite_refused", "message": "Input and output must differ; the original source is preserved."})
        return finish(2)
    try:
        operations = load_operations(Path(args.operations))
        for prefix, uri in ET.iterparse(source, events=("start-ns",)):
            if not prefix.startswith("ns"):
                ET.register_namespace(prefix, uri)
        xml_parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        tree = ET.parse(source, parser=xml_parser)
        root = tree.getroot()
    except (OSError, ValueError, ET.ParseError, json.JSONDecodeError) as exc:
        report["errors"].append({"code": "input_failed", "message": str(exc)})
        return finish(2)

    source_hash = sha256(source)
    report["input_sha256"] = source_hash

    def index_elements() -> dict[str, ET.Element]:
        result: dict[str, ET.Element] = {}
        for element in root.iter():
            eid = element.attrib.get("id")
            if eid:
                if eid in result:
                    raise ValueError(f"Duplicate SVG id prevents safe editing: {eid}")
                result[eid] = element
        return result

    try:
        elements = index_elements()
        for index, op in enumerate(operations):
            action = op.get("op")
            target_id = op.get("target_id")
            record: dict[str, Any] = {"index": index, "op": action, "target_id": target_id, "source_refs": op["source_refs"], "rationale": op["rationale"]}
            if action == "add_text":
                parent_id = op.get("parent_id")
                parent = elements.get(parent_id)
                if parent is None:
                    raise ValueError(f"Operation {index}: parent_id {parent_id!r} not found.")
                new_id = op.get("new_id")
                if not new_id or new_id in elements:
                    raise ValueError(f"Operation {index}: new_id must be non-empty and unique.")
                text = op.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(f"Operation {index}: add_text requires non-empty text.")
                namespace = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
                child = ET.Element(namespace + "text", {
                    "id": str(new_id), "x": str(op.get("x", 0)), "y": str(op.get("y", 0)),
                    "font-size": str(op.get("font_size", 16)), "fill": str(op.get("fill", "#172B4D")),
                })
                child.text = text
                parent.append(child)
                elements[new_id] = child
                record.update({"parent_id": parent_id, "new_id": new_id, "after": text})
            else:
                if target_id not in elements:
                    raise ValueError(f"Operation {index}: target_id {target_id!r} not found.")
                element = elements[target_id]
                if action == "set_text":
                    value = op.get("value")
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(f"Operation {index}: set_text requires non-empty value.")
                    before = "".join(element.itertext())
                    child_count = len(list(element))
                    for child in list(element):
                        element.remove(child)
                    element.text = value
                    record.update({"before": before, "after": value, "replaced_text_spans": child_count})
                elif action == "set_attribute":
                    name, value = op.get("name"), op.get("value")
                    if name not in ALLOWED_ATTRIBUTES or str(name).lower().startswith("on"):
                        raise ValueError(f"Operation {index}: attribute {name!r} is not in the safe editable allowlist.")
                    if value is None:
                        raise ValueError(f"Operation {index}: attribute value is required.")
                    before = element.attrib.get(name)
                    element.set(name, str(value))
                    record.update({"name": name, "before": before, "after": str(value)})
                elif action == "remove_element":
                    parent = next((candidate for candidate in root.iter() if element in list(candidate)), None)
                    if parent is None:
                        raise ValueError(f"Operation {index}: cannot remove the root or an orphaned element.")
                    parent.remove(element)
                    record["before"] = ET.tostring(element, encoding="unicode")[:2000]
                    record["after"] = None
                else:
                    raise ValueError(f"Operation {index}: unsupported op {action!r}.")
            report["changes"].append(record)
        # Re-indexing catches accidental duplicate IDs before any output is written.
        index_elements()
        target.parent.mkdir(parents=True, exist_ok=True)
        tree.write(target, encoding="utf-8", xml_declaration=True)
        ET.parse(target)
        if sha256(source) != source_hash:
            raise RuntimeError("Original input changed unexpectedly; output is not certified as source-preserving.")
        report["output_sha256"] = sha256(target)
        report["status"] = "success"
        report["source_preservation"] = {"input_unchanged": True, "output_remains_xml_svg": True, "rasterized": False}
        return finish(0)
    except (OSError, ValueError, RuntimeError, ET.ParseError) as exc:
        report["errors"].append({"code": "edit_failed", "message": str(exc)})
        return finish(2)


if __name__ == "__main__":
    raise SystemExit(main())
