#!/usr/bin/env python3
"""Stage 0 - Intake: read the real case files and summarise what the run must do.

Never guesses case content: everything printed comes from /input/case.json,
/input/task.md and the files actually present under the input directory.

Usage:
  python3 inspect_case.py [--case /input/case.json] [--task /input/task.md]
                          [--inputs /input] [--work /app/work]
"""
import argparse
import hashlib
import json
import os
import re
import sys

KEYWORDS = ("slide", "template", "deck", "audience", "duration", "minute", "time",
            "language", "lang", "pdf", "paper", "material", "figure", "output",
            "contract", "edit", "instruction", "limit", "count", "style", "font")

PPTX_EXT = (".pptx", ".potx")
DOC_EXT = (".pdf", ".docx", ".md", ".txt", ".json", ".csv", ".xlsx", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bib")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory(root):
    items = []
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            p = os.path.join(dirpath, name)
            ext = os.path.splitext(name)[1].lower()
            entry = {"path": os.path.relpath(p, root), "ext": ext,
                     "bytes": os.path.getsize(p)}
            if ext in PPTX_EXT:
                entry.update(describe_pptx(p))
            items.append(entry)
    items.sort(key=lambda e: e["path"])
    return items


def describe_pptx(path):
    info = {}
    try:
        from pptx import Presentation
        prs = Presentation(path)
        info["slide_count"] = len(prs.slides)
        info["size_in"] = [round(prs.slide_width / 914400, 2), round(prs.slide_height / 914400, 2)]
        layouts = []
        for lay in prs.slide_layouts:
            phs = []
            for ph in lay.placeholders:
                phs.append({"idx": ph.placeholder_format.idx, "type": str(ph.placeholder_format.type).split(".")[0]})
            layouts.append({"name": lay.name, "placeholders": phs})
        info["layouts"] = layouts
        titles = []
        for s in prs.slides:
            t = ""
            if s.shapes.title is not None and s.shapes.title.has_text_frame:
                t = s.shapes.title.text_frame.text.strip().replace("\n", " / ")[:80]
            titles.append({"index": len(titles), "layout": s.slide_layout.name, "title": t,
                           "shapes": len(s.shapes)})
        info["slides"] = titles
        fonts = set()
        import zipfile
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.startswith("ppt/theme/") and n.endswith(".xml"):
                    data = z.read(n).decode("utf-8", "ignore")
                    fonts.update(re.findall(r'<a:(?:majorFont|minorFont)>\s*<a:latin typeface="([^"]+)"', data))
        info["theme_fonts"] = sorted(fonts)
    except Exception as e:  # report, never hide
        info["error"] = f"{type(e).__name__}: {e}"
    return info


def find_keys(obj, path="$"):
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if any(kw in k.lower() for kw in KEYWORDS):
                hits.append({"key": p, "value": v if not isinstance(v, (dict, list)) or len(json.dumps(v)) < 400 else "<large>"})
            hits.extend(find_keys(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:50]):
            hits.extend(find_keys(v, f"{path}[{i}]"))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_JSON", "/input/case.json"))
    ap.add_argument("--task", default=os.environ.get("TASK_MD", "/input/task.md"))
    ap.add_argument("--inputs", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    out = {"status": "ok", "case_path": args.case, "task_path": args.task}

    case = None
    if os.path.isfile(args.case):
        try:
            with open(args.case, "r", encoding="utf-8") as f:
                case = json.load(f)
            out["case_id"] = case.get("case_id") or case.get("id") or case.get("name")
            out["case_top_keys"] = sorted(case.keys()) if isinstance(case, dict) else "<list>"
            out["output_contract"] = case.get("output_contract") if isinstance(case, dict) else None
            out["contract_fields"] = contract_fields(case)
            out["keyword_hits"] = find_keys(case)
            out["case_sha256"] = sha256(args.case)
        except Exception as e:
            out["status"] = "case_unreadable"
            out["case_error"] = f"{type(e).__name__}: {e}"
    else:
        out["status"] = "case_missing"
        out["case_error"] = f"{args.case} not found"

    if os.path.isfile(args.task):
        with open(args.task, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        out["task_md_chars"] = len(text)
        out["task_md_sha256"] = sha256(args.task)
    else:
        out["task_md"] = None
        out["task_md_error"] = f"{args.task} not found"

    if os.path.isdir(args.inputs):
        out["input_files"] = inventory(args.inputs)
    else:
        out["input_files"] = []
        out["input_dir_error"] = f"{args.inputs} not a directory"

    out["next_step"] = ("Read task.md and case.json yourself. Decide: NEW deck from template, or EDIT of a "
                        "starting deck. Fix slide count / audience / language from the case, not from assumptions.")
    with open(os.path.join(args.work, "intake.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def contract_fields(case):
    """Return the list of output_contract field names, whatever the contract shape."""
    if not isinstance(case, dict):
        return None
    c = case.get("output_contract") or case.get("outputContract") or case.get("outputs")
    if c is None:
        return None
    if isinstance(c, dict):
        if "fields" in c and isinstance(c["fields"], (list, dict)):
            c = c["fields"]
        if isinstance(c, dict):
            return sorted(c.keys())
    if isinstance(c, list):
        names = []
        for item in c:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                names.append(item.get("name") or item.get("field") or item.get("id") or json.dumps(item)[:40])
        return names
    return [str(c)]


if __name__ == "__main__":
    sys.exit(main())
