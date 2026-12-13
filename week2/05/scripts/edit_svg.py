#!/usr/bin/env python3
"""Apply source-preserving local edits to SVG and verify non-target elements stay unchanged."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"


def sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def register_namespaces(path: Path) -> None:
    for _, namespace in ET.iterparse(path, events=("start-ns",)):
        prefix, uri = namespace
        try:
            ET.register_namespace(prefix or "", uri)
        except ValueError:
            continue


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def signature(element: ET.Element) -> tuple[Any, ...]:
    """Capture the element itself and direct-child identities, not descendant content."""
    return (
        element.tag,
        tuple(sorted(element.attrib.items())),
        element.text or "",
        element.tail or "",
        tuple((child.tag, child.attrib.get("id")) for child in list(element)),
    )


def id_signatures(root: ET.Element) -> dict[str, tuple[Any, ...]]:
    return {
        element.attrib["id"]: signature(element)
        for element in root.iter()
        if "id" in element.attrib
    }


def find_by_id(root: ET.Element, element_id: str) -> ET.Element | None:
    matches = [element for element in root.iter() if element.attrib.get("id") == element_id]
    if len(matches) > 1:
        raise ValueError(f"Duplicate SVG id prevents safe editing: {element_id}")
    return matches[0] if matches else None


def validate_sources(operation: dict[str, Any], index: int) -> None:
    sources = operation.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError(f"Operation {index} requires source evidence.")
    for source in sources:
        if not isinstance(source, dict) or not source.get("file") or not source.get("locator"):
            raise ValueError(f"Operation {index} sources require file and locator.")


def apply_operations(root: ET.Element, operations: list[Any]) -> list[dict[str, Any]]:
    applied: list[dict[str, Any]] = []
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict):
            raise ValueError(f"Operation {index} must be an object.")
        action = operation.get("op")
        target_id = operation.get("target_id")
        if action not in {"set_text", "set_attribute"}:
            raise ValueError(f"Operation {index} has unsupported op: {action}")
        if not isinstance(target_id, str) or not target_id:
            raise ValueError(f"Operation {index} requires target_id.")
        if not isinstance(operation.get("reason"), str) or not operation["reason"].strip():
            raise ValueError(f"Operation {index} requires a reason.")
        validate_sources(operation, index)
        target = find_by_id(root, target_id)
        if target is None:
            raise ValueError(f"Operation {index} target not found: {target_id}")
        record: dict[str, Any] = {
            "op": action,
            "target_id": target_id,
            "reason": operation["reason"],
            "sources": operation["sources"],
        }
        if action == "set_text":
            if local_name(target.tag) != "text":
                raise ValueError(f"set_text target must be an SVG text element: {target_id}")
            value = operation.get("value")
            if not isinstance(value, str):
                raise ValueError(f"Operation {index} value must be text.")
            old_value = "".join(target.itertext())
            for child in list(target):
                target.remove(child)
            target.text = value
            record["old_value"] = old_value
            record["new_value"] = value
        else:
            name = operation.get("name")
            value = operation.get("value")
            if not isinstance(name, str) or not name or name == "id" or name.startswith("on"):
                raise ValueError(f"Operation {index} attribute name is not editable safely: {name}")
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                raise ValueError(f"Operation {index} attribute value must be scalar.")
            record["name"] = name
            record["old_value"] = target.attrib.get(name)
            record["new_value"] = str(value)
            target.attrib[name] = str(value)
        applied.append(record)
    return applied


def non_target_changes(
    before: dict[str, tuple[Any, ...]], after: dict[str, tuple[Any, ...]], targets: set[str]
) -> list[str]:
    changes = []
    for element_id in sorted(set(before) | set(after)):
        if element_id in targets:
            continue
        if before.get(element_id) != after.get(element_id):
            changes.append(element_id)
    return changes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--patch", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    resolved = {name: getattr(args, name).resolve() for name in ("input", "patch", "output", "report")}
    if resolved["output"] in {resolved["input"], resolved["patch"]}:
        parser.error("--output must not overwrite input SVG or patch")
    if resolved["report"] in {resolved["input"], resolved["patch"], resolved["output"]}:
        parser.error("--report must be a separate file")
    if not args.overwrite:
        existing = [str(path) for path in (args.output, args.report) if path.exists()]
        if existing:
            print(f"Refusing to overwrite existing outputs without --overwrite: {existing}", file=sys.stderr)
            return 1
    try:
        register_namespaces(args.input)
        tree = ET.parse(args.input)
        root = tree.getroot()
        if local_name(root.tag) != "svg":
            raise ValueError("Input root is not SVG.")
        with args.patch.open("r", encoding="utf-8-sig") as handle:
            patch = json.load(handle)
        operations = patch.get("operations") if isinstance(patch, dict) else patch
        if not isinstance(operations, list) or not operations:
            raise ValueError("Patch must contain a non-empty operations list.")
        before = id_signatures(root)
        applied = apply_operations(root, operations)
        targets = {operation["target_id"] for operation in operations}
        after = id_signatures(root)
        changes = non_target_changes(before, after, targets)
        if changes:
            raise RuntimeError(f"Non-target elements changed before serialization: {changes}")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tree.write(args.output, encoding="utf-8", xml_declaration=True)
        reparsed = ET.parse(args.output)
        serialized_after = id_signatures(reparsed.getroot())
        changes = non_target_changes(before, serialized_after, targets)
        status = "complete" if not changes else "failed"
        report = {
            "status": status,
            "input": str(args.input),
            "input_sha256": sha256_file(args.input),
            "patch": str(args.patch),
            "patch_sha256": sha256_file(args.patch),
            "output": str(args.output),
            "output_sha256": sha256_file(args.output),
            "operations": applied,
            "target_ids": sorted(targets),
            "non_target_changed_ids": changes,
            "unchanged_id_count": len((set(before) & set(serialized_after)) - targets),
            "source_preservation": "pass" if not changes else "fail",
            "editable_text_elements": sum(1 for element in reparsed.getroot().iter() if local_name(element.tag) == "text"),
            "embedded_raster_images": sum(1 for element in reparsed.getroot().iter() if local_name(element.tag) == "image"),
            "note": "XML formatting may be normalized; non-target element structure, attributes, text, coordinates, styles and IDs are compared explicitly.",
        }
        write_json(args.report, report)
        print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stdout if not changes else sys.stderr)
        return 0 if not changes else 3
    except (OSError, UnicodeError, json.JSONDecodeError, ET.ParseError, ValueError, RuntimeError) as exc:
        failure = {
            "status": "failed",
            "error": str(exc),
            "input": str(args.input),
            "output": str(args.output),
        }
        try:
            write_json(args.report, failure)
        except OSError:
            pass
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
