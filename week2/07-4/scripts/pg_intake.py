#!/usr/bin/env python3
"""pg_intake.py - read the real case and list what the run has to work with.

Prints: case id, output_contract field names, every input file, and for each
.pptx its layouts (name + placeholder types) and slides. Nothing is inferred.

usage: pg_intake.py [--case /input/case.json] [--task /input/task.md]
                    [--inputs /input] [--work /app/work]
"""
import argparse
import hashlib
import json
import os
import re
import zipfile


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pptx_summary(path):
    from pptx import Presentation
    prs = Presentation(path)
    layouts = []
    for lay in prs.slide_layouts:
        layouts.append({"name": lay.name,
                        "placeholders": [[p.placeholder_format.idx, str(p.placeholder_format.type).split(".")[0]] for p in lay.placeholders]})
    slides = []
    for i, s in enumerate(prs.slides, 1):
        title = s.shapes.title.text_frame.text.strip() if s.shapes.title is not None and s.shapes.title.has_text_frame else ""
        slides.append({"n": i, "layout": s.slide_layout.name, "title": title[:80], "shapes": len(s.shapes)})
    fonts = set()
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.startswith("ppt/theme/") and name.endswith(".xml"):
                fonts.update(re.findall(r'typeface="([^"]+)"', z.read(name).decode("utf-8", "ignore")))
    return {"slides": len(prs.slides), "size_in": [round(prs.slide_width / 914400, 2), round(prs.slide_height / 914400, 2)],
            "layouts": layouts, "slide_list": slides, "theme_fonts": sorted(f for f in fonts if not f.startswith("+"))}


def contract_names(case):
    c = case.get("output_contract") or case.get("outputContract") or case.get("outputs")
    if c is None:
        return None
    if isinstance(c, dict):
        c = c.get("fields", c)
        return sorted(c.keys()) if isinstance(c, dict) else contract_names({"o": c})
    if isinstance(c, list):
        out = []
        for it in c:
            out.append(it if isinstance(it, str) else (it.get("name") or it.get("field") or it.get("id")))
        return [x for x in out if x]
    return [str(c)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--inputs", default="/input")
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    out = {"status": "ok"}
    if os.path.isfile(a.case):
        case = json.load(open(a.case, encoding="utf-8"))
        out.update(case_id=case.get("case_id") or case.get("id"), case_keys=sorted(case.keys()) if isinstance(case, dict) else None,
                   output_contract=case.get("output_contract") if isinstance(case, dict) else None,
                   contract_fields=contract_names(case) if isinstance(case, dict) else None,
                   case_sha256=sha256(a.case))
    else:
        out.update(status="case_missing", error=f"{a.case} not found")
    if os.path.isfile(a.task):
        out["task_md"] = {"chars": len(open(a.task, encoding="utf-8", errors="replace").read()), "sha256": sha256(a.task)}
    files = []
    if os.path.isdir(a.inputs):
        for dp, _, fs in os.walk(a.inputs):
            for f in sorted(fs):
                p = os.path.join(dp, f)
                e = {"path": os.path.relpath(p, a.inputs), "bytes": os.path.getsize(p)}
                if f.lower().endswith((".pptx", ".potx")):
                    try:
                        e["pptx"] = pptx_summary(p)
                    except Exception as ex:
                        e["pptx_error"] = f"{type(ex).__name__}: {ex}"
                files.append(e)
    out["inputs"] = files
    json.dump(out, open(os.path.join(a.work, "intake.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
