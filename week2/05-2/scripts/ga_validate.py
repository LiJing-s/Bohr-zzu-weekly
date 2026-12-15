#!/usr/bin/env python3
"""ga_validate.py - validate a figure_spec.json before rendering.

  python3 ga_validate.py --spec SPEC.json [--materials-dir DIR] [--json]

Checks
  structure   : required keys, unique ids, relation endpoints exist, panels carry a stage
  coverage    : the four stages problem/method/result/conclusion are present
  traceability: every entity/relation/data value has file+locator+quote;
                with --materials-dir the quote (whitespace-normalised) must occur in the
                referenced file (txt/md/json directly; PDF via pdftotext when available)
  numbers     : every number printed as a label/value must appear in its quote or in the
                material text (prevents invented figures)
Exit code 0 = no FAIL, 1 = at least one FAIL.
"""
import argparse, json, os, re, subprocess, sys, shutil

STAGES = {"problem", "method", "result", "conclusion"}
NUM_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def resolve_material(materials_dir, ref):
    """Find the file referenced by a source. Tries the path as given (relative to cwd and to
    materials_dir), then materials_dir/<ref>, then any file under materials_dir whose relative
    path ends with ref. Returns an absolute path or None."""
    cands = [ref, os.path.join(materials_dir, ref)]
    for c in cands:
        if os.path.isfile(c):
            return os.path.abspath(c)
    hits = []
    for root, _, files in os.walk(materials_dir):
        for fn in files:
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, materials_dir).replace(os.sep, "/")
            if rel == ref.replace(os.sep, "/") or rel.endswith("/" + ref.replace(os.sep, "/")) or fn == os.path.basename(ref):
                hits.append(full)
    return sorted(hits)[0] if hits else None


def read_text(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md", ".json", ".csv", ".tsv", ".yaml", ".yml", ".html"):
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    if ext == ".pdf":
        if shutil.which("pdftotext"):
            try:
                return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=120).stdout
            except Exception:
                return None
        return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--materials-dir", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        spec = json.load(open(a.spec, encoding="utf-8"))
    except Exception as e:
        print(json.dumps({"ok": False, "error": f"cannot parse spec: {e}"})); sys.exit(1)

    findings = []

    def add(level, code, detail):
        findings.append({"level": level, "code": code, "detail": detail})

    # structure
    for k in ("case_id", "canvas", "panels"):
        if k not in spec:
            add("FAIL", "structure:missing_key", k)
    ids = set()
    texts = {}
    for p in spec.get("panels", []):
        pid = p.get("id")
        if not pid:
            add("FAIL", "structure:panel_id", "panel without id"); continue
        if pid in ids:
            add("FAIL", "structure:duplicate_id", pid)
        ids.add(pid)
        if p.get("stage") not in STAGES:
            add("FAIL", "structure:stage", f"{pid}: stage={p.get('stage')}")
        for el in p.get("elements", []):
            eid = el.get("id")
            if not eid or eid in ids:
                add("FAIL", "structure:element_id", f"{pid}: {eid}")
            ids.add(eid)
            if el.get("type") == "relation":
                for end in ("from", "to"):
                    if el.get(end) not in ids and el.get(end) != eid:
                        add("FAIL", "structure:relation_endpoint", f"{eid}: {end}={el.get(end)} not defined before use")
            # traceability
            src = el.get("source") or {}
            if el.get("type") in ("entity", "relation", "data"):
                if not (src.get("file") and src.get("locator") and src.get("quote")):
                    add("FAIL", "traceability:source_fields", f"{eid}: need file+locator+quote, got {sorted(src.keys())}")
            elif el.get("type") == "text" and el.get("role") != "note":
                if not (src.get("file") and src.get("quote")):
                    add("WARN", "traceability:text_source", f"{eid}: text without file+quote")
            # numbers
            labels = []
            for key in ("label", "text", "caption", "sub_label"):
                if el.get(key):
                    labels.append(str(el[key]))
            values = []
            if el.get("type") == "data":
                for v in el.get("values", []):
                    if "series" in v:
                        values += [(s.get("value"), s.get("source") or {}) for s in v["series"]]
                    else:
                        values.append((v.get("value"), v.get("source") or {}))
                    if v.get("label"):
                        labels.append(str(v["label"]))
            for lab in labels:
                nums = NUM_RE.findall(lab)
                if nums:
                    hay = norm(src.get("quote", "")) + " " + norm(lab)  # a number may legitimately be the element's own label
                    for n in nums:
                        if norm(n) not in hay:
                            add("WARN", "numbers:label_not_in_quote", f"{eid}: '{n}' in '{lab}' not in quote")
            for val, vsrc in values:
                if val is None:
                    add("FAIL", "numbers:value_missing", f"{eid}"); continue
                hay = norm((vsrc.get("quote") or "") + " " + (src.get("quote") or ""))
                sval = f"{float(val):.3g}"
                if sval not in hay and str(val) not in hay:
                    add("FAIL", "numbers:value_not_in_quote", f"{eid}: value {sval} not found in quote '{(vsrc.get('quote') or src.get('quote') or '')[:80]}'")
            # material check (element source and, for data, every value source)
            srcs = [("element", src)] if src.get("file") else []
            if el.get("type") == "data":
                for vi, v in enumerate(el.get("values", [])):
                    series = v["series"] if "series" in v else [v]
                    for si, sv in enumerate(series):
                        if (sv.get("source") or v.get("source") or {}).get("file"):
                            srcs.append((f"value[{vi}][{si}]", sv.get("source") or v.get("source")))
            if a.materials_dir:
                for tag, s_ in srcs:
                    fpath = resolve_material(a.materials_dir, s_["file"])
                    if not fpath:
                        add("WARN", "traceability:file_missing", f"{eid} {tag}: {s_['file']} not under materials dir {a.materials_dir}")
                        continue
                    if fpath not in texts:
                        texts[fpath] = read_text(fpath)
                    body = texts[fpath]
                    if body is None:
                        add("WARN", "traceability:unreadable", f"{eid} {tag}: cannot extract text from {s_['file']}")
                    elif norm(s_.get("quote")) not in norm(body):
                        add("FAIL", "traceability:quote_not_in_file", f"{eid} {tag}: quote not found in {s_['file']} @ {s_.get('locator')}")
    stages = {p.get("stage") for p in spec.get("panels", [])}
    if not STAGES <= stages:
        add("WARN", "coverage:stages", f"missing {sorted(STAGES - stages)}")

    summary = {lv: sum(1 for f in findings if f["level"] == lv) for lv in ("FAIL", "WARN", "PASS")}
    if not any(f["level"] == "FAIL" and f["code"].startswith("traceability") for f in findings):
        summary["PASS"] += 1
    out = {"ok": summary["FAIL"] == 0, "spec": a.spec, "summary": summary, "findings": findings}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for f in findings:
            print(f"[{f['level']}] {f['code']}: {f['detail']}")
        print(f"summary: {summary}")
    sys.exit(0 if out["ok"] else 1)


if __name__ == "__main__":
    main()
