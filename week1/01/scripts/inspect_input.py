#!/usr/bin/env python3
"""Inspect the original case and create an exact output-field work list.

Read-only on --input. Writes case_manifest.json and task_result.template.json under --work.
Exit 2 for a missing/unreadable case.json; no source content is guessed.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def read_text(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def contract_fields(contract):
    """Return ordered [{name, spec}] without inventing fields."""
    if isinstance(contract, dict):
        # Some cases wrap the actual mapping in fields/properties.
        if isinstance(contract.get("fields"), dict):
            contract = contract["fields"]
        elif isinstance(contract.get("properties"), dict):
            contract = contract["properties"]
        return [{"name": str(k), "spec": v} for k, v in contract.items()]
    if isinstance(contract, list):
        out = []
        for i, item in enumerate(contract):
            if isinstance(item, dict):
                name = item.get("name") or item.get("key") or item.get("field") or item.get("id")
                if name:
                    out.append({"name": str(name), "spec": item})
            elif isinstance(item, str):
                out.append({"name": item, "spec": "string"})
            else:
                out.append({"name": f"field_{i+1}", "spec": item})
        return out
    if isinstance(contract, str) and contract.strip():
        names = [x.strip() for x in re.split(r"[,;\n]+", contract) if x.strip()]
        return [{"name": x, "spec": "string"} for x in names]
    return []


def pdf_metadata(path):
    try:
        p = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return {}
    if p.returncode:
        return {"pdfinfo_error": p.stderr.strip()[:300]}
    meta = {}
    for line in p.stdout.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            if k.strip().lower() in {"pages", "encrypted", "page size", "title", "author"}:
                meta[k.strip().lower()] = v.strip()
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()
    inp, work = Path(args.input), Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    case_path = inp / "case.json"
    if not case_path.is_file():
        print(f"ERROR: missing {case_path}", file=sys.stderr)
        return 2
    try:
        case = json.loads(read_text(case_path))
    except Exception as exc:
        print(f"ERROR: cannot parse {case_path}: {exc}", file=sys.stderr)
        return 2

    contract = case.get("output_contract", case.get("outputContract", case.get("outputs", {})))
    fields = contract_fields(contract)
    case_id = case.get("case_id", case.get("caseId", case.get("id", "unknown")))
    task_path = inp / "task.md"
    task = read_text(task_path) if task_path.is_file() else ""
    files, pdfs = [], []
    for root, _dirs, names in os.walk(inp):
        for name in sorted(names):
            p = Path(root) / name
            rel = str(p.relative_to(inp))
            item = {"path": rel, "size": p.stat().st_size}
            files.append(item)
            if p.suffix.lower() == ".pdf":
                pdfs.append({"path": rel, "absolute_path": str(p), "size": p.stat().st_size,
                             "metadata": pdf_metadata(p)})
    manifest = {
        "case_id": case_id, "output_contract": contract, "contract_fields": fields,
        "task_path": str(task_path), "task": task, "files": files, "pdfs": pdfs,
    }
    (work / "case_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    template = {
        "fields": {},
        "status": "partial",
        "answer": "",
        "uncertainty": [],
        "change_records": [],
        "_instructions": [
            "Replace this work file with task_result.json; _instructions is never copied to result.json.",
            "Put every requested output_contract field under fields with its real task-specific value.",
            "Use null only when the source genuinely does not report the item and explain it in uncertainty.",
            "Do not copy this template unchanged; final assembly marks unfilled contract fields as partial.",
        ],
        "required_fields": [f["name"] for f in fields],
    }
    (work / "task_result.template.json").write_text(json.dumps(template, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "ok", "case_id": case_id,
                      "required_fields": [f["name"] for f in fields],
                      "pdfs": pdfs, "task_chars": len(task),
                      "manifest": str(work / "case_manifest.json")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
