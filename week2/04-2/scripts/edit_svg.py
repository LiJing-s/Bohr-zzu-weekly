#!/usr/bin/env python3
"""Evidence-linked, source-preserving SVG edits with atomic publication."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TOOL_VERSION = "2.0.0"
ALLOWED_ATTRIBUTES = {
    "fill", "stroke", "stroke-width", "stroke-dasharray", "x", "y", "x1", "x2", "y1", "y2",
    "cx", "cy", "r", "width", "height", "transform", "opacity", "d", "points", "font-size",
    "font-family", "text-anchor", "style", "viewBox",
}
SAFE_STYLE_PROPERTIES = {"fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "font-size", "font-family", "text-anchor"}
ID_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def same_file(a: Path, b: Path) -> bool:
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1].lower() if isinstance(element.tag, str) else ""


def safe_paint(value: str) -> bool:
    if "url(" in value.lower():
        return bool(re.fullmatch(r"url\(#[A-Za-z_][A-Za-z0-9_.-]*\)", value.strip(), flags=re.I))
    return not bool(re.search(r"(?:https?:|file:|javascript:|@import|expression\s*\()", value, flags=re.I))


def load_operations(path: Path) -> list[dict[str, Any]]:
    def reject(value: str) -> None:
        raise ValueError(f"Non-finite JSON number: {value}")
    data = json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=reject)
    operations = data.get("operations") if isinstance(data, dict) else data
    if not isinstance(operations, list) or not operations:
        raise ValueError("Edit file must contain a non-empty operations array")
    for index, op in enumerate(operations):
        if not isinstance(op, dict):
            raise ValueError(f"Operation {index} is not an object")
        if not isinstance(op.get("source_refs"), list) or not op["source_refs"] or not all(isinstance(r, str) and r.strip() for r in op["source_refs"]):
            raise ValueError(f"Operation {index} requires non-empty string source_refs")
        if not str(op.get("rationale", "")).strip():
            raise ValueError(f"Operation {index} requires a case-specific rationale")
    return operations


def split_document(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8-sig")
    opening = re.search(r"<(?:(?:[A-Za-z_][\w.-]*):)?svg\b", text)
    closings = list(re.finditer(r"</(?:(?:[A-Za-z_][\w.-]*):)?svg\s*>", text))
    if not opening or not closings:
        raise ValueError("Only explicit non-self-closing SVG roots are supported for full-document preservation")
    end = closings[-1].end()
    return text[:opening.start()], text[end:]


def parse_source(path: Path) -> tuple[ET.ElementTree, ET.Element]:
    for prefix, uri in ET.iterparse(path, events=("start-ns",)):
        if not prefix.startswith("ns"):
            ET.register_namespace(prefix, uri)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    tree = ET.parse(path, parser=parser)
    return tree, tree.getroot()


def canonical_outside(root: ET.Element, modes: dict[str, str]) -> str:
    """Canonicalize the document while skipping or marking authorized subtrees."""
    def encode(element: ET.Element) -> Any:
        eid = element.attrib.get("id") if isinstance(element.tag, str) else None
        if eid in modes:
            if modes[eid] == "skip":
                return None
            return {"authorized_subtree": eid}
        children = [encoded for child in list(element) if (encoded := encode(child)) is not None]
        tag = element.tag if isinstance(element.tag, str) else repr(element.tag)
        return [tag, sorted(element.attrib.items()), element.text or "", element.tail if (element.tail or "").strip() else "", children]
    return json.dumps(encode(root), ensure_ascii=False, sort_keys=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--operations", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--overwrite", action="store_true", help="Atomically replace an existing edited output")
    args = parser.parse_args()
    source, target = Path(args.input).resolve(), Path(args.output).resolve()
    operations_path, report_path = Path(args.operations).resolve(), Path(args.report).resolve()
    report: dict[str, Any] = {"tool": "edit_svg", "tool_version": TOOL_VERSION, "status": "failed", "input": source.name, "output": target.name, "changes": [], "errors": []}

    def write_report() -> None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".edit-report-", dir=report_path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(name, report_path)

    def finish(code: int) -> int:
        write_report()
        print(json.dumps(report, ensure_ascii=False))
        return code

    paths = (source, target, operations_path, report_path)
    if any(a == b or same_file(a, b) for i, a in enumerate(paths) for b in paths[i + 1:]):
        print(json.dumps({"status": "failed", "error": "Input, operations, output, and report paths must be distinct and not hard-link aliases."}), file=sys.stderr)
        return 2
    if target.exists() and not args.overwrite:
        report["errors"].append({"code": "output_exists", "message": "Refusing to overwrite an existing output without --overwrite"})
        return finish(2)
    try:
        operations = load_operations(operations_path)
        source_hash = sha256(source)
        prolog, epilog = split_document(source)
        tree, root = parse_source(source)
    except (OSError, ValueError, ET.ParseError, json.JSONDecodeError) as exc:
        report["errors"].append({"code": "input_failed", "message": str(exc)})
        return finish(2)
    report["input_sha256"] = source_hash
    parent_map = {child: parent for parent in root.iter() for child in list(parent)}
    authorized_modes: dict[str, str] = {}
    for op in operations:
        if op.get("op") == "remove_element":
            target_id = str(op.get("target_id"))
            target_element = next((e for e in root.iter() if e.attrib.get("id") == target_id), None)
            parent = parent_map.get(target_element) if target_element is not None else None
            if parent is not None and parent.attrib.get("id"):
                # Mixed text/tail migration is part of the authorized removal.
                authorized_modes[parent.attrib["id"]] = "placeholder"
            else:
                authorized_modes[target_id] = "skip"
        elif op.get("op") == "add_text":
            authorized_modes[str(op.get("parent_id"))] = "placeholder"
        else:
            authorized_modes[str(op.get("target_id"))] = "placeholder"
    before_outside = canonical_outside(root, authorized_modes)

    def index_elements() -> dict[str, ET.Element]:
        result: dict[str, ET.Element] = {}
        for element in root.iter():
            eid = element.attrib.get("id")
            if eid:
                if eid in result:
                    raise ValueError(f"Duplicate SVG id prevents safe editing: {eid}")
                result[eid] = element
        return result

    def update_provenance(element: ET.Element, refs: list[str]) -> None:
        if "data-source-refs" in element.attrib:
            element.set("data-source-refs", ",".join(refs))

    temp_name: str | None = None
    try:
        elements = index_elements()
        namespace = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
        for index, op in enumerate(operations):
            action = op.get("op")
            target_id = op.get("target_id")
            record: dict[str, Any] = {"index": index, "op": action, "target_id": target_id, "source_refs": op["source_refs"], "rationale": op["rationale"]}
            if action == "add_text":
                parent = elements.get(op.get("parent_id"))
                if parent is None:
                    raise ValueError(f"Operation {index}: parent_id not found or detached")
                new_id = op.get("new_id")
                if not isinstance(new_id, str) or not ID_PATTERN.fullmatch(new_id) or new_id in elements:
                    raise ValueError(f"Operation {index}: new_id must be a unique valid XML ID")
                text = op.get("text")
                if not isinstance(text, str) or not text.strip():
                    raise ValueError("add_text requires non-empty text")
                x, y, size = op.get("x", 0), op.get("y", 0), op.get("font_size", 16)
                if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for v in (x, y, size)) or size <= 0:
                    raise ValueError("add_text coordinates/font size must be finite and size positive")
                fill = str(op.get("fill", "#172B4D"))
                if not safe_paint(fill):
                    raise ValueError("Unsafe fill value")
                child = ET.Element(namespace + "text", {"id": new_id, "x": str(x), "y": str(y), "font-size": str(size), "fill": fill, "data-source-refs": ",".join(op["source_refs"])})
                child.text = text
                parent.append(child)
                update_provenance(child, op["source_refs"])
                record.update({"parent_id": op["parent_id"], "new_id": new_id, "after": text})
            else:
                element = elements.get(target_id)
                if element is None:
                    raise ValueError(f"Operation {index}: target_id {target_id!r} not found or detached")
                if action == "set_text":
                    if local_name(element) not in {"text", "tspan"}:
                        raise ValueError("set_text is restricted to SVG text/tspan elements; drawings cannot be replaced")
                    value = op.get("value")
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError("set_text requires non-empty value")
                    before = "".join(element.itertext())
                    lines = value.split("\n")
                    tspans = [child for child in list(element) if local_name(child) == "tspan"] if local_name(element) == "text" else []
                    if local_name(element) == "tspan" or not tspans:
                        element.text = value
                    else:
                        for t_index, tspan in enumerate(tspans):
                            tspan.text = lines[t_index] if t_index < len(lines) else ""
                        for extra_index in range(len(tspans), len(lines)):
                            clone = copy.deepcopy(tspans[-1])
                            old_id = clone.attrib.get("id", f"{target_id}-line")
                            clone.set("id", f"{old_id}-{extra_index + 1}")
                            if clone.attrib["id"] in elements:
                                raise ValueError("Could not allocate a unique tspan id")
                            clone.text = lines[extra_index]
                            element.append(clone)
                    update_provenance(element, op["source_refs"])
                    record.update({"before": before, "after": value, "text_spans_preserved": len(tspans)})
                elif action == "set_attribute":
                    name, value = op.get("name"), op.get("value")
                    if name not in ALLOWED_ATTRIBUTES or str(name).lower().startswith("on"):
                        raise ValueError(f"Attribute {name!r} is not in the safe editable allowlist")
                    if value is None:
                        raise ValueError("Attribute value is required")
                    value = str(value)
                    if name in {"fill", "stroke", "style"} and not safe_paint(value):
                        raise ValueError("External or active CSS/paint references are forbidden")
                    if name == "style":
                        declarations = []
                        for declaration in value.split(";"):
                            if not declaration.strip():
                                continue
                            prop, sep, val = declaration.partition(":")
                            if not sep or prop.strip().lower() not in SAFE_STYLE_PROPERTIES or not safe_paint(val):
                                raise ValueError("Unsafe or unsupported CSS declaration")
                            declarations.append(f"{prop.strip().lower()}:{val.strip()}")
                        value = ";".join(declarations)
                    before = element.attrib.get(name)
                    element.set(name, value)
                    update_provenance(element, op["source_refs"])
                    record.update({"name": name, "before": before, "after": value})
                elif action == "remove_element":
                    parent = parent_map.get(element)
                    if parent is None:
                        raise ValueError("Cannot remove the root or a detached element")
                    siblings = list(parent)
                    position = siblings.index(element)
                    if element.tail:
                        if position > 0:
                            siblings[position - 1].tail = (siblings[position - 1].tail or "") + element.tail
                        else:
                            parent.text = (parent.text or "") + element.tail
                    record["before"] = ET.tostring(element, encoding="unicode")[:3000]
                    parent.remove(element)
                    record["after"] = None
                else:
                    raise ValueError(f"Unsupported op {action!r}")
            report["changes"].append(record)
            elements = index_elements()
            parent_map = {child: parent for parent in root.iter() for child in list(parent)}
        after_outside = canonical_outside(root, authorized_modes)
        differences = [] if before_outside == after_outside else [{"code": "unauthorized_semantic_change", "message": "Content outside authorized target subtrees changed"}]
        if differences:
            raise ValueError(differences[0]["message"])
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".edited-", suffix=".svg", dir=target.parent)
        with os.fdopen(fd, "wb") as handle:
            document = prolog + ET.tostring(root, encoding="unicode") + epilog
            handle.write(document.encode("utf-8"))
        check_tree, check_root = parse_source(Path(temp_name))
        check_prolog, check_epilog = split_document(Path(temp_name))
        if (check_prolog, check_epilog) != (prolog, epilog):
            raise ValueError("Serialized output changed prolog/epilog comments or processing instructions")
        if canonical_outside(check_root, authorized_modes) != before_outside:
            raise ValueError("Serialized output changed non-target semantics")
        if sha256(source) != source_hash:
            raise RuntimeError("Original input changed unexpectedly")
        os.replace(temp_name, target)
        temp_name = None
        report.update({
            "output_sha256": sha256(target), "status": "success", "non_target_semantic_changes": [],
            "source_preservation": {"input_unchanged": True, "output_remains_xml_svg": True, "rasterized": False, "comments_and_processing_instructions_preserved": True, "existing_text_span_ids_preserved": True},
        })
        return finish(0)
    except (OSError, ValueError, RuntimeError, ET.ParseError) as exc:
        if temp_name:
            Path(temp_name).unlink(missing_ok=True)
        report["errors"].append({"code": "edit_failed", "message": str(exc)})
        return finish(2)


if __name__ == "__main__":
    raise SystemExit(main())
