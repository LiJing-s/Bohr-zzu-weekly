#!/usr/bin/env python3
"""build_figure.py — one command: IR -> SVG -> validate -> PDF/PNG -> result.json.

Usage:
  python3 build_figure.py --ir work/ir.json --case /input/case.json --materials /input \
      --outdir /app/output [--status complete|partial|failed] [--note TEXT] \
      [--model-requests N] [--runtime-s T] [--dpi 300]

Writes into --outdir:
  figure.svg               editable layered master (IR embedded in <metadata>)
  figure.pdf / figure.png  export files with font check (export_report.json)
  provenance.json          every drawn element -> source file/locator/quote, verified flag
  validation_report.json   structure + traceability checks
  layout.json              node positions (for reproducibility and overlap checks)
  result.json              structured record: case_id, status, artifacts, checks,
                           uncertainties, change_log; output_contract keys are copied
                           from case.json with null values for the caller to fill.
Exit code: 0 if the figure was produced (even with warnings), 1 otherwise.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from dg_common import RENDERER_VERSION, ir_summary, load_json, write_json  # noqa: E402


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ir", required=True)
    ap.add_argument("--case", default=None, help="case.json from /input")
    ap.add_argument("--materials", default=None)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--status", default="complete", choices=["complete", "partial", "failed"])
    ap.add_argument("--note", default="")
    ap.add_argument("--model-requests", type=int, default=None)
    ap.add_argument("--runtime-s", type=float, default=None)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--canvas", default=None, help="e.g. 1600x1000; default from IR or 1600x1000")
    a = ap.parse_args()
    t0 = time.time()
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    ir = load_json(a.ir)
    case = load_json(a.case) if a.case and Path(a.case).exists() else {}
    case_id = ir.get("case_id") or case.get("case_id") or case.get("id") or Path(a.ir).stem
    ir["case_id"] = case_id
    canvas = a.canvas or f"{(ir.get('canvas') or {}).get('width', 1600)}x{(ir.get('canvas') or {}).get('height', 1000)}"
    py = sys.executable

    def run(cmd):
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode, (r.stdout + r.stderr).strip()

    steps = {}
    c, o = run([py, str(HERE / "render_diagram.py"), "--ir", a.ir, "--out", str(out / "figure.svg"),
                "--layout-out", str(out / "layout.json"), "--canvas", canvas])
    steps["render"] = {"exit": c, "output": o[-800:]}
    if c != 0:
        write_json(out / "result.json", {"case_id": case_id, "status": "failed", "stage": "render", "error": o[-2000:]})
        print(json.dumps(steps["render"])); sys.exit(1)
    vcmd = [py, str(HERE / "validate_ir.py"), "--ir", a.ir, "--layout", str(out / "layout.json"),
            "--report", str(out / "validation_report.json"), "--quiet"]
    if a.materials:
        vcmd += ["--materials", a.materials]
    c, o = run(vcmd)
    val = load_json(out / "validation_report.json")
    steps["validate"] = {"exit": c, "status": val["status"], "errors": len(val["errors"]), "warnings": len(val["warnings"])}
    ecmd = [py, str(HERE / "export_figure.py"), "--svg", str(out / "figure.svg"), "--outdir", str(out), "--dpi", str(a.dpi)]
    c, o = run(ecmd)
    exp = load_json(out / "export_report.json") if (out / "export_report.json").exists() else {"status": "export_failed", "errors": [o[-500:]]}
    steps["export"] = {"exit": c, "status": exp["status"], "errors": exp.get("errors", [])}

    # provenance: element -> source, with the validator's verdict
    bad = {(e["check"], e["detail"].split(":")[0].strip()) for e in val["errors"] if e["check"] == "source"}
    prov = []
    for kind_, items in (("node", ir.get("nodes", [])), ("edge", ir.get("edges", [])), ("lane", ir.get("lanes", [])), ("group", ir.get("groups", []))):
        for it in items:
            src = it.get("source") or {}
            prov.append({"element": it.get("id"), "element_kind": kind_, "label": it.get("label", it.get("name", "")),
                         "kind": it.get("kind", it.get("type", "")), "source": src,
                         "verified_quote": bool(src.get("quote")) and ("source", f"{kind_} {it.get('id')}") not in bad,
                         "uncertain": bool(it.get("uncertain"))})
    for s in (ir.get("chart") or {}).get("series", []):
        src = s.get("source") or {}
        prov.append({"element": s.get("id"), "element_kind": "chart_series", "label": s.get("name", ""), "source": src,
                     "verified_quote": bool(src.get("quote")) and ("source", f"chart series {s.get('id')}") not in bad, "uncertain": False})
    write_json(out / "provenance.json", {"case_id": case_id, "renderer": RENDERER_VERSION, "elements": prov})

    inputs = []
    if a.materials and Path(a.materials).is_dir():
        for p in sorted(Path(a.materials).rglob("*")):
            if p.is_file():
                inputs.append({"file": str(p.relative_to(a.materials)), "sha256_16": sha256(p), "bytes": p.stat().st_size})
    if a.case and Path(a.case).exists():
        inputs.append({"file": str(Path(a.case).name), "sha256_16": sha256(Path(a.case)), "bytes": Path(a.case).stat().st_size})
    contract = case.get("output_contract") or {}
    contract_keys = list(contract.keys()) if isinstance(contract, dict) else (contract or [])
    unverified = [p["element"] for p in prov if p["source"] and not p["verified_quote"]]
    result = {
        "case_id": case_id,
        "status": a.status,
        "note": a.note,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "renderer": RENDERER_VERSION,
        "inputs": inputs,
        "output_contract": {k: None for k in contract_keys},
        "main_result": {"kind": ir.get("kind"), "title": ir.get("title"), **ir_summary(ir)},
        "artifacts": {
            "editable_source": "figure.svg",
            "export_pdf": "figure.pdf" if exp["status"] != "export_failed" else None,
            "export_png": "figure.png" if exp["status"] != "export_failed" else None,
            "provenance": "provenance.json", "validation_report": "validation_report.json",
            "export_report": "export_report.json", "layout": "layout.json",
        },
        "checks": {
            "validation": {"status": val["status"], "errors": val["errors"], "warnings": val["warnings"]},
            "export": {"status": exp["status"], "backend": exp.get("backend"), "fonts": (exp.get("fonts") or {}).get("resolved"),
                       "pdf_fonts": ((exp.get("artifacts") or {}).get("pdf") or {}).get("fonts"), "errors": exp.get("errors", [])},
            "editable": {"text_elements": (out / "figure.svg").read_text(encoding="utf-8").count("<text"),
                         "raster_images": (out / "figure.svg").read_text(encoding="utf-8").count("<image")},
            "unverified_sources": unverified,
        },
        "sources": {"elements": len(prov), "with_source": sum(1 for p in prov if p["source"]),
                    "verified": sum(1 for p in prov if p["verified_quote"]), "materials": val["info"].get("materials_searched", [])},
        "uncertainties": {"declared": ir.get("uncertainties", []),
                          "flagged_elements": [p["element"] for p in prov if p["uncertain"]],
                          "validation_warnings": [w for w in val["warnings"]]},
        "change_log": [{"step": "build", "detail": "render+validate+export by build_figure.py"}],
        "usage": {"model_requests": a.model_requests, "runtime_s": a.runtime_s or round(time.time() - t0, 1)},
    }
    write_json(out / "result.json", result)
    print(json.dumps({"status": a.status, "validation": val["status"], "export": exp["status"],
                      "errors": len(val["errors"]), "warnings": len(val["warnings"]), "unverified_sources": unverified,
                      "out": str(out)}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
