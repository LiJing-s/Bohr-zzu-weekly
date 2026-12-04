#!/usr/bin/env python3
"""Validate case/result contract, evidence fields and artifact existence.

This check never estimates scientific correctness or a contest score.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from inspect_input import contract_fields  # noqa: E402


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--case",default="/input/case.json")
    ap.add_argument("--result",default="/app/output/result.json")
    ap.add_argument("--output-dir",default="/app/output")
    args=ap.parse_args()
    errors=[];warnings=[]
    try:case=json.loads(Path(args.case).read_text(encoding="utf-8"))
    except Exception as exc:print(f"ERROR: cannot read case: {exc}",file=sys.stderr);return 2
    try:result=json.loads(Path(args.result).read_text(encoding="utf-8"))
    except Exception as exc:print(f"ERROR: cannot read result: {exc}",file=sys.stderr);return 2
    expected=case.get("case_id",case.get("caseId",case.get("id","unknown")))
    if result.get("case_id")!=expected:errors.append(f"case_id mismatch: expected {expected!r}")
    contract=case.get("output_contract",case.get("outputContract",case.get("outputs",{})))
    for field in contract_fields(contract):
        if field["name"] not in result:errors.append(f"missing output_contract field: {field['name']}")
        elif isinstance(result.get("field_sources"),dict) and result["field_sources"].get(field["name"])=="generic_fallback":
            warnings.append(f"generic fallback remains in field: {field['name']}")
    for key in ("status","sources","evidence","uncertainty","change_records","artifacts"):
        if key not in result:errors.append(f"missing required key: {key}")
    status=result.get("status")
    if status not in {"success","partial","unable_to_judge","refused","failed"}:errors.append(f"invalid status: {status!r}")
    if status!="success" and not result.get("status_reason"):errors.append("non-success status lacks status_reason")
    if not isinstance(result.get("sources"),list) or not result.get("sources"):errors.append("sources must be a non-empty list")
    if not isinstance(result.get("evidence"),list):errors.append("evidence must be a list")
    else:
        for i,item in enumerate(result["evidence"]):
            if not isinstance(item,dict):errors.append(f"evidence[{i}] is not an object");continue
            for key in ("source","page","locator"):
                if key not in item:errors.append(f"evidence[{i}] lacks {key}")
            if not isinstance(item.get("page"),int) or item.get("page",0)<1:errors.append(f"evidence[{i}] has invalid physical page")
    output=Path(args.output_dir)
    if not isinstance(result.get("artifacts"),list):errors.append("artifacts must be a list")
    else:
        for rel in result["artifacts"]:
            path=Path(rel)
            if path.is_absolute() or ".." in path.parts:errors.append(f"artifact is not a safe relative path: {rel}");continue
            if not (output/path).is_file():errors.append(f"artifact does not exist: {rel}")
    if status=="success":
        for issue in result.get("validation_issues",[]):
            errors.append(f"success with unresolved issue: {issue}")
        if isinstance(result.get("field_sources"),dict):
            for name,origin in result["field_sources"].items():
                if origin=="generic_fallback":errors.append(f"success with generic fallback field: {name}")
    report={"status":"valid" if not errors else "invalid","errors":errors,"warnings":warnings,
            "note":"interface validation only; scientific content and visual table/formula review remain separate"}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 1 if errors else 0


if __name__=="__main__":sys.exit(main())
