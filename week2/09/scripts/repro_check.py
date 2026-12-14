#!/usr/bin/env python3
"""Compare two actual runs using canonical JSON hashes and field-level diffs."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import canonical_json_bytes, load_json, write_json  # noqa: E402

REQUIRED_FILES = ("template_spec.json", "deck_plan.json", "content_layout_map.json", "font_map.json", "evidence_map.json")


def diff_values(reference: Any, candidate: Any, path: str = "") -> list[dict[str, Any]]:
    if type(reference) is not type(candidate):
        return [{"path": path or "/", "reference": reference, "candidate": candidate}]
    if isinstance(reference, dict):
        differences = []
        for key in sorted(set(reference) | set(candidate)):
            child = path + "/" + str(key).replace("~", "~0").replace("/", "~1")
            if key not in reference:
                differences.append({"path": child, "reference": None, "candidate": candidate[key], "difference": "added"})
            elif key not in candidate:
                differences.append({"path": child, "reference": reference[key], "candidate": None, "difference": "removed"})
            else:
                differences.extend(diff_values(reference[key], candidate[key], child))
        return differences
    if isinstance(reference, list):
        differences = []
        if len(reference) != len(candidate):
            differences.append({"path": path + "/length", "reference": len(reference), "candidate": len(candidate)})
        for index, (left, right) in enumerate(zip(reference, candidate)):
            differences.extend(diff_values(left, right, f"{path}/{index}"))
        return differences
    return [] if reference == candidate else [{"path": path or "/", "reference": reference, "candidate": candidate}]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-dir", required=True)
    parser.add_argument("--candidate-dir", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    reference_dir = Path(args.reference_dir).expanduser().resolve(strict=True)
    candidate_dir = Path(args.candidate_dir).expanduser().resolve(strict=True)
    if reference_dir == candidate_dir:
        report = {"schema_version": "1.0", "status": "fail", "second_run": "not_run", "error": "reference-dir and candidate-dir must be different actual run directories", "files": [], "field_differences": []}
        write_json(args.out, report)
        print(f"fail: {args.out}")
        return 2
    files = []
    all_differences = []
    combined = hashlib.sha256()
    status = "pass"
    for name in REQUIRED_FILES:
        reference_path, candidate_path = reference_dir / name, candidate_dir / name
        record: dict[str, Any] = {"file": name, "reference_sha256": None, "candidate_sha256": None, "match": False}
        try:
            reference = load_json(reference_path)
            candidate = load_json(candidate_path)
            reference_bytes = canonical_json_bytes(reference)
            candidate_bytes = canonical_json_bytes(candidate)
            record["reference_sha256"] = hashlib.sha256(reference_bytes).hexdigest()
            record["candidate_sha256"] = hashlib.sha256(candidate_bytes).hexdigest()
            differences = diff_values(reference, candidate)
            record["match"] = not differences
            record["difference_count"] = len(differences)
            for difference in differences:
                difference["file"] = name
            all_differences.extend(differences)
            for payload in (reference_bytes, candidate_bytes):
                combined.update(len(payload).to_bytes(8, "big"))
                combined.update(payload)
        except Exception as exc:
            record["error"] = str(exc)
            record["difference_count"] = None
            status = "fail"
        if not record["match"]:
            status = "fail"
        files.append(record)
    report = {"schema_version": "1.0", "status": status, "second_run": "run", "reference_dir": str(reference_dir), "candidate_dir": str(candidate_dir), "algorithm": "sha256", "canonicalization": "UTF-8 JSON, sorted keys, compact separators, no NaN/Infinity", "files": files, "combined_sha256": combined.hexdigest(), "field_differences": all_differences, "scope": "Deterministic template parsing and frozen evidence-backed plan regeneration; scientific source interpretation is recorded in evidence_map."}
    write_json(args.out, report)
    print(f"{status}: {args.out}")
    return 0 if status == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
