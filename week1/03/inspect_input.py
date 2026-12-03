#!/usr/bin/env python3
"""Inspect /input and write a case manifest.

Reads case.json and task.md, lists material files, identifies PDFs, and writes
/app/work/case_manifest.json. No network, no answer generation.
"""
import argparse
import json
import os
import sys


def read_text(path):
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as fh:
                return fh.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8", errors="replace")


def is_pdf(path):
    if path.lower().endswith(".pdf"):
        return True
    try:
        with open(path, "rb") as fh:
            return fh.read(5) == b"%PDF-"
    except OSError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--work", required=True)
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    input_dir = args.input

    if not os.path.isdir(input_dir):
        print(f"ERROR: input dir not found: {input_dir}", file=sys.stderr)
        sys.exit(2)

    case_path = os.path.join(input_dir, "case.json")
    task_path = os.path.join(input_dir, "task.md")

    case_id = None
    output_contract = {}
    if os.path.isfile(case_path):
        try:
            case = json.loads(read_text(case_path))
            case_id = case.get("case_id") or case.get("id")
            oc = case.get("output_contract")
            if isinstance(oc, dict):
                output_contract = oc
            elif isinstance(oc, list):
                output_contract = {str(i): item for i, item in enumerate(oc)}
        except (json.JSONDecodeError, OSError) as exc:
            print(f"WARN: could not parse case.json: {exc}", file=sys.stderr)

    task_md = ""
    if os.path.isfile(task_path):
        task_md = read_text(task_path)

    files = []
    for name in sorted(os.listdir(input_dir)):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p) and name not in ("case.json", "task.md"):
            files.append({
                "name": name,
                "path": p,
                "type": "pdf" if is_pdf(p) else "other",
                "size": os.path.getsize(p),
            })

    manifest = {
        "case_id": case_id,
        "output_contract": output_contract,
        "input_dir": input_dir,
        "task_md_path": task_path,
        "task_md_preview": task_md[:4000],
        "files": files,
        "pdf_files": [f["path"] for f in files if f["type"] == "pdf"],
        "non_pdf_files": [f["path"] for f in files if f["type"] != "pdf"],
    }

    out = os.path.join(args.work, "case_manifest.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)

    print(json.dumps({
        "case_id": case_id,
        "output_contract_fields": list(output_contract.keys()),
        "pdf_files": manifest["pdf_files"],
        "non_pdf_files": manifest["non_pdf_files"],
        "manifest": out,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
