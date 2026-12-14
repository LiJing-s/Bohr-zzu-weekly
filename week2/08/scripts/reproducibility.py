#!/usr/bin/env python3
"""Compare two actual planning passes without hiding scientific-content differences."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

VOLATILE_KEYS = {"created_at", "updated_at", "timestamp", "run_id", "random_seed", "debug"}
METHOD_SCOPES = {
    "in-session-replan": "Two planning passes in one agent session; this is not an independent agent restart.",
    "independent-agent-restart": "Two separately executed agent runs on the same frozen input; only claim this when such runs actually occurred.",
    "deterministic-materialization": "Two deterministic materializations of a fixed semantic plan; this does not test model planning variability.",
}


def normalized(value: Any, path: str = "") -> Any:
    if isinstance(value, dict):
        result = {}
        for key in sorted(value):
            if key in VOLATILE_KEYS:
                continue
            if path == "" and key == "template" and isinstance(value[key], dict):
                template = normalized(value[key], f"{path}.{key}")
                template.pop("path", None)
                result[key] = template
            else:
                result[key] = normalized(value[key], f"{path}.{key}")
        return result
    if isinstance(value, list):
        return [normalized(item, f"{path}[]") for item in value]
    return value


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(normalized(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def semantic_projection(plan: dict[str, Any]) -> dict[str, Any]:
    fields = ("case_id", "mode", "title", "goal_ref", "audience_ref", "goal_summary", "audience_summary", "slide_limit", "total_duration_seconds", "selection_log")
    result = {key: plan.get(key) for key in fields}
    result["slides"] = [
        {
            "page_index": slide.get("page_index"),
            "source_slide_index": slide.get("source_slide_index"),
            "action": slide.get("action"),
            "role": slide.get("role"),
            "claim": slide.get("claim"),
            "bullets": slide.get("bullets"),
            "evidence_ids": slide.get("evidence_ids"),
            "evidence_strength": slide.get("evidence_strength"),
            "on_slide_source": slide.get("on_slide_source"),
            "visual": {key: slide.get("visual", {}).get(key) for key in ("source_ref", "asset_path", "status")},
        }
        for slide in plan.get("slides", [])
    ]
    return normalized(result)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def diff_values(first: Any, second: Any, path: str, output: list[dict[str, Any]], limit: int) -> None:
    if len(output) >= limit:
        return
    if type(first) is not type(second):
        output.append({"path": path or "$", "first": first, "second": second})
        return
    if isinstance(first, dict):
        for key in sorted(set(first) | set(second)):
            child = f"{path}.{key}" if path else key
            if key not in first:
                output.append({"path": child, "first": None, "second": second[key], "difference": "missing_in_first"})
            elif key not in second:
                output.append({"path": child, "first": first[key], "second": None, "difference": "missing_in_second"})
            else:
                diff_values(first[key], second[key], child, output, limit)
            if len(output) >= limit:
                return
    elif isinstance(first, list):
        if len(first) != len(second):
            output.append({"path": f"{path}.length", "first": len(first), "second": len(second)})
        for index, (left, right) in enumerate(zip(first, second)):
            diff_values(left, right, f"{path}[{index}]", output, limit)
            if len(output) >= limit:
                return
    elif first != second:
        output.append({"path": path or "$", "first": first, "second": second})


def sibling_hash(plan_path: Path, name: str) -> dict[str, Any]:
    candidate = plan_path.parent / name
    if not candidate.exists():
        return {"path": None, "sha256": None, "status": "not_available"}
    value = json.loads(candidate.read_text(encoding="utf-8"))
    return {"path": str(candidate), "sha256": digest(value), "status": "available"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", required=True, type=Path)
    parser.add_argument("--second", required=True, type=Path)
    parser.add_argument("--method", required=True, choices=sorted(METHOD_SCOPES))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-diffs", type=int, default=500)
    args = parser.parse_args()
    first_path = args.first.resolve()
    second_path = args.second.resolve()
    if first_path == second_path:
        print("Refusing to count the same file as two planning passes.", file=sys.stderr)
        return 2
    first = json.loads(first_path.read_text(encoding="utf-8"))
    second = json.loads(second_path.read_text(encoding="utf-8"))
    normalized_first = normalized(first)
    normalized_second = normalized(second)
    semantic_first = semantic_projection(first)
    semantic_second = semantic_projection(second)
    differences: list[dict[str, Any]] = []
    diff_values(semantic_first, semantic_second, "", differences, args.max_diffs)
    full_differences: list[dict[str, Any]] = []
    diff_values(normalized_first, normalized_second, "", full_differences, args.max_diffs)
    goal_first = sibling_hash(first_path, "goal.json")
    goal_second = sibling_hash(second_path, "goal.json")
    audience_first = sibling_hash(first_path, "audience_profile.json")
    audience_second = sibling_hash(second_path, "audience_profile.json")
    goal_match = goal_first["sha256"] == goal_second["sha256"] if goal_first["sha256"] and goal_second["sha256"] else None
    audience_match = audience_first["sha256"] == audience_second["sha256"] if audience_first["sha256"] and audience_second["sha256"] else None
    match = not differences and goal_match is True and audience_match is True
    first_semantic_hash = hashlib.sha256(json.dumps(semantic_first, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    second_semantic_hash = hashlib.sha256(json.dumps(semantic_second, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    report = {
        "schema_version": "1.0",
        "case_id": first.get("case_id"),
        "method": args.method,
        "scope": METHOD_SCOPES[args.method],
        "match": match,
        "first": {"path": str(first_path), "normalized_sha256": digest(first), "semantic_sha256": first_semantic_hash},
        "second": {"path": str(second_path), "normalized_sha256": digest(second), "semantic_sha256": second_semantic_hash},
        "goal": {"first": goal_first, "second": goal_second, "match": goal_match},
        "audience": {"first": audience_first, "second": audience_second, "match": audience_match},
        "compared_fields": "Blocking semantic diff: goal/audience summaries and hashes, page order, claims, bullets, evidence IDs/locations, strengths, visual source refs and selection log. Full normalized diff also retained for notes, wording and layout details.",
        "difference_count_reported": len(differences),
        "differences_truncated": len(differences) >= args.max_diffs,
        "differences": differences,
        "non_blocking_full_difference_count_reported": len(full_differences),
        "non_blocking_full_differences": full_differences,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"match": match, "first_sha256": digest(first), "second_sha256": digest(second), "differences": len(differences), "output": str(args.output)}, ensure_ascii=False, indent=2))
    return 0 if match else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"reproducibility failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
