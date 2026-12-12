#!/usr/bin/env python3
"""Apply source-preserving, ID-addressed edits to an existing SVG."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

ALLOWED_ATTRIBUTES = {
    "fill", "stroke", "stroke-width", "x", "y", "width", "height", "transform",
    "font-size", "font-family", "opacity", "display", "visibility", "d", "points",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def parse_svg(path: Path) -> ET.ElementTree:
    for event, item in ET.iterparse(path, events=("start-ns",)):
        ET.register_namespace(item[0], item[1])
    tree = ET.parse(path)
    root = tree.getroot()
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError("input root is not SVG")
    return tree


def index_ids(root: ET.Element) -> dict[str, ET.Element]:
    result = {}
    for element in root.iter():
        eid = element.get("id")
        if not eid:
            continue
        if eid in result:
            raise ValueError(f"duplicate SVG id: {eid}")
        result[eid] = element
    return result


def source_ok(value: object) -> bool:
    return isinstance(value, dict) and all(isinstance(value.get(k), str) and value[k].strip() for k in ("file", "locator"))


def compare_trees(original: ET.Element, edited: ET.Element, targets: dict[str, set[str]], path: str, errors: list[str]) -> None:
    if original.tag != edited.tag:
        errors.append(f"{path}: tag changed")
        return
    eid = original.get("id")
    operations = targets.get(eid, set()) if eid else set()
    if not operations:
        if original.attrib != edited.attrib:
            errors.append(f"{path}: non-target attributes changed")
        if original.text != edited.text:
            errors.append(f"{path}: non-target text changed")
    else:
        allowed_attributes = {op.split(":", 1)[1] for op in operations if op.startswith("attribute:")}
        for key in set(original.attrib) | set(edited.attrib):
            if key not in allowed_attributes and original.get(key) != edited.get(key):
                errors.append(f"{path}: disallowed attribute change {key}")
        if "text" not in operations and original.text != edited.text:
            errors.append(f"{path}: text changed without set_text")
    if original.tail != edited.tail:
        errors.append(f"{path}: trailing text changed")
    if len(original) != len(edited):
        errors.append(f"{path}: child count changed")
        return
    for index, (left, right) in enumerate(zip(original, edited)):
        compare_trees(left, right, targets, f"{path}/{left.tag.rsplit('}', 1)[-1]}[{index}]", errors)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--operations", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--force", action="store_true", help="replace generated output and report only")
    args = parser.parse_args()
    report = {"status": "failed", "changes": [], "errors": []}
    try:
        resolved = {args.input.resolve(), args.operations.resolve()}
        if args.out.resolve() in resolved or args.report.resolve() in resolved:
            raise ValueError("refusing to overwrite the source SVG or operations file")
        if args.out.resolve() == args.report.resolve():
            raise ValueError("SVG output and edit report must differ")
        for path in (args.out, args.report):
            if path.exists() and not args.force:
                raise FileExistsError(f"refusing to overwrite {path}; use --force")
        payload = json.loads(args.operations.read_text(encoding="utf-8"))
        operations = payload.get("operations") if isinstance(payload, dict) else None
        if not isinstance(operations, list) or not operations:
            raise ValueError("operations must be a non-empty array")
        tree = parse_svg(args.input)
        original = copy.deepcopy(tree.getroot())
        targets: dict[str, set[str]] = {}
        for index, operation in enumerate(operations):
            if not isinstance(operation, dict):
                raise ValueError(f"operations[{index}] must be an object")
            target_id = operation.get("target_id")
            if not isinstance(target_id, str) or not target_id:
                raise ValueError(f"operations[{index}].target_id is required")
            if not source_ok(operation.get("evidence")):
                raise ValueError(f"operations[{index}].evidence requires file and locator")
            elements = [e for e in tree.getroot().iter() if e.get("id") == target_id]
            if len(elements) != 1:
                raise ValueError(f"target id must resolve exactly once: {target_id}")
            element = elements[0]
            kind = operation.get("op")
            if kind == "set_text":
                if len(element):
                    raise ValueError(f"set_text target {target_id} must be a text/tspan leaf")
                new_text = operation.get("value")
                if not isinstance(new_text, str) or not new_text.strip():
                    raise ValueError(f"operations[{index}].value must be non-empty text")
                old_text = element.text or ""
                if "expected" in operation and old_text != operation["expected"]:
                    raise ValueError(f"expected text mismatch at {target_id}")
                element.text = new_text
                targets.setdefault(target_id, set()).add("text")
                report["changes"].append({"target_id": target_id, "op": kind, "before": old_text, "after": new_text,
                                          "evidence": operation["evidence"]})
            elif kind == "set_attribute":
                name, value = operation.get("name"), operation.get("value")
                if name not in ALLOWED_ATTRIBUTES:
                    raise ValueError(f"attribute is not allowed: {name}")
                if not isinstance(value, (str, int, float)):
                    raise ValueError(f"operations[{index}].value must be scalar")
                value = str(value)
                old_value = element.get(name)
                if "expected" in operation and old_value != str(operation["expected"]):
                    raise ValueError(f"expected attribute mismatch at {target_id}:{name}")
                element.set(name, value)
                targets.setdefault(target_id, set()).add(f"attribute:{name}")
                report["changes"].append({"target_id": target_id, "op": kind, "name": name,
                                          "before": old_value, "after": value, "evidence": operation["evidence"]})
            else:
                raise ValueError(f"unsupported operation: {kind}")
        compare_trees(original, tree.getroot(), targets, "/svg", report["errors"])
        index_ids(tree.getroot())
        if report["errors"]:
            raise ValueError("source-preservation comparison failed")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        tree.write(args.out, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
        parse_svg(args.out)
        report.update(status="success", input_sha256=sha256(args.input), output_sha256=sha256(args.out),
                      operations_sha256=sha256(args.operations), changed_target_ids=sorted(targets),
                      preservation="Only requested target text/attributes changed in the parsed XML comparison; serialization is not byte-identical.")
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}")
        try:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except Exception as report_exc:
            print(f"could not write report: {report_exc}", file=sys.stderr)
        print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
