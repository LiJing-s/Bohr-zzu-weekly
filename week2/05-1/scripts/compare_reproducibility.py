#!/usr/bin/env python3
"""Compare two real runs without claiming they were independent.

Use --comparison-kind independent_extraction only when the second specification
was produced from source material without reading the first specification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

VOLATILE_KEYS = {
    "created_at", "started_at", "finished_at", "timestamp", "run_id",
    "output_dir", "runtime_seconds", "duration_seconds", "trace_path",
    "run_metadata",
}
ID_COLLECTIONS = {"entities", "relations", "data", "legend"}
CRITICAL_FIELDS = ("case_id", "title", "panels", "entities", "relations", "data", "legend", "scale")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def canonical(value: Any, key: str | None = None) -> Any:
    if isinstance(value, dict):
        return {k: canonical(v, k) for k, v in sorted(value.items()) if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        items = [canonical(v) for v in value]
        if key in ID_COLLECTIONS and all(isinstance(v, dict) and "id" in v for v in items):
            items.sort(key=lambda v: str(v["id"]))
        elif key == "uncertainty" and all(isinstance(v, str) for v in items):
            items.sort()
        return items
    return value


def digest(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def differences(a: Any, b: Any, path: str = "$", limit: int = 200) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if len(out) >= limit:
        return out
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return [{"path": path, "first": a, "second": b, "kind": "type"}]
    if isinstance(a, dict):
        for key in sorted(set(a) | set(b)):
            if key not in a:
                out.append({"path": f"{path}.{key}", "first": None, "second": b[key], "kind": "added"})
            elif key not in b:
                out.append({"path": f"{path}.{key}", "first": a[key], "second": None, "kind": "removed"})
            else:
                out.extend(differences(a[key], b[key], f"{path}.{key}", limit - len(out)))
            if len(out) >= limit:
                break
    elif isinstance(a, list):
        for index in range(max(len(a), len(b))):
            if index >= len(a):
                out.append({"path": f"{path}[{index}]", "first": None, "second": b[index], "kind": "added"})
            elif index >= len(b):
                out.append({"path": f"{path}[{index}]", "first": a[index], "second": None, "kind": "removed"})
            else:
                out.extend(differences(a[index], b[index], f"{path}[{index}]", limit - len(out)))
            if len(out) >= limit:
                break
    elif a != b:
        out.append({"path": path, "first": a, "second": b, "kind": "value"})
    return out[:limit]


def canonical_svg(path: Path) -> str:
    root = ET.parse(path).getroot()
    for element in root.iter():
        if element.text is not None:
            element.text = " ".join(element.text.split())
        if element.tail is not None:
            element.tail = ""
        element.attrib.update({k: " ".join(v.split()) for k, v in element.attrib.items()})
    return ET.tostring(root, encoding="unicode", short_empty_elements=True)


def compare_pair(name: str, first: Any, second: Any) -> dict[str, Any]:
    diffs = differences(first, second)
    return {
        "name": name,
        "identical": not diffs,
        "first_sha256": digest(first),
        "second_sha256": digest(second),
        "differences": diffs,
        "difference_count_reported": len(diffs),
        "difference_limit": 200,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-spec", type=Path, required=True)
    parser.add_argument("--second-spec", type=Path, required=True)
    parser.add_argument("--first-layout", type=Path)
    parser.add_argument("--second-layout", type=Path)
    parser.add_argument("--first-svg", type=Path)
    parser.add_argument("--second-svg", type=Path)
    parser.add_argument("--comparison-kind", choices=("independent_extraction", "repeat_generation", "combined"), default="repeat_generation")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        first_spec_raw = read_json(args.first_spec)
        second_spec_raw = read_json(args.second_spec)
        first_spec = canonical(first_spec_raw)
        second_spec = canonical(second_spec_raw)
        comparisons = [compare_pair("specification", first_spec, second_spec)]
        critical_fields = [
            compare_pair(key, canonical(first_spec_raw.get(key), key), canonical(second_spec_raw.get(key), key))
            for key in CRITICAL_FIELDS
        ]
        if bool(args.first_layout) != bool(args.second_layout) or bool(args.first_svg) != bool(args.second_svg):
            raise ValueError("Layout and SVG comparisons require both first and second paths")
        if args.first_layout:
            comparisons.append(compare_pair("layout", canonical(read_json(args.first_layout)), canonical(read_json(args.second_layout))))
        if args.first_svg:
            comparisons.append(compare_pair("svg_structure", canonical_svg(args.first_svg), canonical_svg(args.second_svg)))
        identical = all(item["identical"] for item in comparisons)
        result = {
            "schema_version": "1.1.0",
            "comparison_kind": args.comparison_kind,
            "independent_extraction_claim": args.comparison_kind == "independent_extraction",
            "status": "pass" if identical else "different",
            "specification_identical": comparisons[0]["identical"],
            "comparisons": comparisons,
            "critical_fields": critical_fields,
            "input_files": {
                "first_spec": {"path": str(args.first_spec), "sha256": file_digest(args.first_spec)},
                "second_spec": {"path": str(args.second_spec), "sha256": file_digest(args.second_spec)},
                "first_layout": {"path": str(args.first_layout), "sha256": file_digest(args.first_layout)} if args.first_layout else None,
                "second_layout": {"path": str(args.second_layout), "sha256": file_digest(args.second_layout)} if args.second_layout else None,
                "first_svg": {"path": str(args.first_svg), "sha256": file_digest(args.first_svg)} if args.first_svg else None,
                "second_svg": {"path": str(args.second_svg), "sha256": file_digest(args.second_svg)} if args.second_svg else None,
            },
            "note": "Hashes compare normalized semantic content. repeat_generation does not prove independent extraction; equality does not prove scientific correctness.",
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "out": str(args.out), "comparisons": {c["name"]: c["identical"] for c in comparisons}}, ensure_ascii=False))
        return 0 if identical else 3
    except (OSError, ValueError, json.JSONDecodeError, ET.ParseError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
