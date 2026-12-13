#!/usr/bin/env python3
"""Edit one SVG text label while preserving every non-target SVG element."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def canonical(element: ET.Element, target_id: str) -> Any:
    is_target = element.attrib.get("id") == target_id
    text = "__EDITED_LABEL__" if is_target else (element.text or "")
    children = [] if is_target else [canonical(child, target_id) for child in list(element)]
    return (element.tag, tuple(sorted(element.attrib.items())), text, element.tail or "", tuple(children))


def parse_svg(path: Path) -> ET.ElementTree:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(path, parser=parser)
    for prefix, uri in [("", "http://www.w3.org/2000/svg"), ("xlink", "http://www.w3.org/1999/xlink")]:
        ET.register_namespace(prefix, uri)
    return tree


def find_target(root: ET.Element, element_id: str) -> ET.Element:
    matches = [element for element in root.iter() if element.attrib.get("id") == element_id]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one element with id={element_id!r}, found {len(matches)}")
    target = matches[0]
    if local_name(target.tag) != "text":
        descendants = [item for item in target.iter() if local_name(item.tag) == "text"]
        if len(descendants) != 1:
            raise ValueError("Target must be a text element or a group containing exactly one text element")
        target = descendants[0]
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--element-id", required=True, help="Existing SVG text id, e.g. entity:receptor:label")
    parser.add_argument("--new-label", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--evidence", required=True, help="Source citation and precise locator")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--change-log", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.input.resolve() == args.output.resolve():
            raise ValueError("Use a distinct output path; preserve the original source file")
        tree = parse_svg(args.input)
        original = copy.deepcopy(tree.getroot())
        target = find_target(tree.getroot(), args.element_id)
        before = "".join(target.itertext())
        if not before.strip():
            raise ValueError("Target label is empty; refusing an unreviewable replacement")
        for child in list(target):
            target.remove(child)
        target.text = args.new_label
        if canonical(original, args.element_id) != canonical(tree.getroot(), args.element_id):
            raise RuntimeError("Non-target SVG structure changed; output was not written")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tree.write(args.output, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
        reparsed = parse_svg(args.output)
        if canonical(original, args.element_id) != canonical(reparsed.getroot(), args.element_id):
            args.output.unlink(missing_ok=True)
            raise RuntimeError("Round-trip comparison failed; output was removed")
        record = {
            "schema_version": "1.0",
            "case_id": args.case_id,
            "operation": "replace_svg_text",
            "element_id": args.element_id,
            "before": before,
            "after": args.new_label,
            "reason": args.reason,
            "evidence": args.evidence,
            "input": {"path": args.input.name, "sha256": sha256(args.input)},
            "output": {"path": args.output.name, "sha256": sha256(args.output)},
            "non_target_structure": "preserved",
            "visual_review": "required after re-export",
        }
        args.change_log.parent.mkdir(parents=True, exist_ok=True)
        args.change_log.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": "complete", "output": str(args.output), "before": before, "after": args.new_label}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    import sys
    raise SystemExit(main())
