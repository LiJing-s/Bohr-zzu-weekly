#!/usr/bin/env python3
"""validate_ir.py — check a diagram IR against its source material and itself.

Usage:
  python3 validate_ir.py --ir work/ir.json --materials /input [--layout work/layout.json] \
      [--report work/validation_report.json] [--quiet]

Checks (E = error, W = warning):
  schema        required keys, known kind, unique ids, edges reference nodes, ids present
  source        every node/edge/lane/group carries source.file + source.quote (E);
                the quote is found verbatim (whitespace/dash-normalised) in the
                extracted material text (E); material files are .txt/.md/.csv,
                .pdf (pdftotext) or .docx (python-docx)
  structure     step numbering is 1..N without gaps or duplicates (E);
                isolated nodes (W); unlabelled return edges (W); duplicate edges (W);
                uncertain elements are listed for the result record
  canvas        with --layout: every node inside the canvas (E); overlapping nodes (W)
Exit code 0 = no errors, 2 = errors, 3 = could not run.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dg_common import KINDS, REQUIRED_IR_KEYS, load_json, normalize_for_match, quote_found, write_json  # noqa: E402


def read_material(path: Path, notes: list) -> str:
    ext = path.suffix.lower()
    try:
        if ext in (".txt", ".md", ".csv", ".json", ".tsv", ".yaml", ".yml"):
            return path.read_text(encoding="utf-8", errors="replace")
        if ext == ".pdf":
            if not shutil.which("pdftotext"):
                notes.append(f"{path.name}: PDF but pdftotext missing; not searched")
                return ""
            r = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=120)
            return r.stdout
        if ext == ".docx":
            try:
                import docx  # type: ignore
                d = docx.Document(str(path))
                return "\n".join(p.text for p in d.paragraphs) + "\n" + "\n".join(c.text for t in d.tables for row in t.rows for c in row.cells)
            except Exception as ex:  # noqa: BLE001
                notes.append(f"{path.name}: .docx could not be read ({ex}); not searched")
                return ""
        notes.append(f"{path.name}: unsupported type; not searched")
    except Exception as ex:  # noqa: BLE001
        notes.append(f"{path.name}: read error {ex}")
    return ""


def collect_materials(materials_dir: Path, notes: list):
    texts = {}
    if materials_dir and materials_dir.is_dir():
        for p in sorted(materials_dir.rglob("*")):
            if p.is_file() and not p.name.startswith(".") and "output" not in p.parts and "work" not in p.parts:
                t = read_material(p, notes)
                if t:
                    texts[p.name] = t
    return texts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ir", required=True)
    ap.add_argument("--materials", default=None, help="directory with the case's source files")
    ap.add_argument("--layout", default=None, help="layout.json written by render_diagram.py")
    ap.add_argument("--report", default=None)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    E, W, info = [], [], {}
    ir = load_json(a.ir)

    # ---- schema
    for k in REQUIRED_IR_KEYS:
        if k not in ir:
            E.append({"check": "schema", "code": "missing_key", "detail": f"ir.{k}"})
    kind = ir.get("kind")
    if kind not in KINDS:
        E.append({"check": "schema", "code": "unknown_kind", "detail": str(kind)})
    nodes, edges = ir.get("nodes", []), ir.get("edges", [])
    ids = [n.get("id") for n in nodes]
    dup = [k for k, c in Counter(ids).items() if c > 1]
    if dup:
        E.append({"check": "schema", "code": "duplicate_node_id", "detail": dup})
    if None in ids or "" in ids:
        E.append({"check": "schema", "code": "node_without_id", "detail": "every node needs a stable id"})
    nid = set(ids)
    for i, e in enumerate(edges):
        if not e.get("id"):
            E.append({"check": "schema", "code": "edge_without_id", "detail": f"edges[{i}] {e.get('from')}->{e.get('to')}"})
        for end in ("from", "to"):
            if e.get(end) not in nid:
                E.append({"check": "schema", "code": "edge_dangling", "detail": f"{e.get('id', i)}: {end}={e.get(end)}"})
    lane_ids = {l.get("id") for l in ir.get("lanes", [])}
    for n in nodes:
        if n.get("lane") and n["lane"] not in lane_ids:
            E.append({"check": "schema", "code": "unknown_lane", "detail": f"{n['id']} -> {n['lane']}"})
    for g in ir.get("groups", []):
        for m in g.get("members", []):
            if m not in nid:
                E.append({"check": "schema", "code": "group_member_missing", "detail": f"{g.get('id')}: {m}"})

    # ---- numbering
    orders = sorted(n["order"] for n in nodes if isinstance(n.get("order"), int))
    if orders:
        expect = list(range(1, len(orders) + 1))
        if orders != expect:
            E.append({"check": "structure", "code": "numbering_not_contiguous", "detail": f"orders={orders}"})
        info["numbering"] = {"count": len(orders), "first": orders[0], "last": orders[-1]}

    # ---- structure warnings
    deg = Counter()
    for e in edges:
        deg[e.get("from")] += 1
        deg[e.get("to")] += 1
    iso = [n["id"] for n in nodes if deg[n["id"]] == 0]
    if iso:
        W.append({"check": "structure", "code": "isolated_nodes", "detail": iso})
    for e in edges:
        if e.get("direction") == "back" and not str(e.get("label", "")).strip():
            W.append({"check": "structure", "code": "unlabelled_return_edge", "detail": e.get("id")})
    pairs = Counter((e.get("from"), e.get("to")) for e in edges)
    for (u, v), c in pairs.items():
        if c > 1:
            W.append({"check": "structure", "code": "parallel_edges", "detail": f"{u}->{v} x{c}"})
    uncertain = {"nodes": [n["id"] for n in nodes if n.get("uncertain")],
                 "edges": [e.get("id") for e in edges if e.get("uncertain")],
                 "declared": ir.get("uncertainties", [])}
    info["uncertain"] = uncertain

    # ---- sources
    notes = []
    texts = collect_materials(Path(a.materials), notes) if a.materials else {}
    if a.materials and not texts:
        W.append({"check": "source", "code": "no_readable_material", "detail": notes})
    by_file = {}
    for name, t in texts.items():
        by_file.setdefault(name, "")
        by_file[name] += "\n" + t
    all_text = "\n".join(by_file.values())

    def check_src(elem, label, required=True):
        src = elem.get("source") or {}
        q = str(src.get("quote", "")).strip()
        if not src.get("file") or not q:
            (E if required else W).append({"check": "source", "code": "missing_source", "detail": label})
            return
        hay = by_file.get(src["file"])
        if hay is None:  # tolerate path prefixes: match on basename
            cands = [k for k in by_file if Path(k).name == Path(str(src["file"])).name]
            hay = by_file[cands[0]] if cands else None
        if hay is None:
            (E if required else W).append({"check": "source", "code": "source_file_not_found",
                                           "detail": f"{label}: {src['file']}"})
            return
        if not quote_found(q, hay):
            (E if required else W).append({"check": "source", "code": "quote_not_in_source",
                                           "detail": f"{label}: \"{q[:60]}\" not in {src['file']}"})
    for n in nodes:
        check_src(n, f"node {n['id']}")
    for e in edges:
        check_src(e, f"edge {e.get('id')}")
    for l in ir.get("lanes", []):
        check_src(l, f"lane {l.get('id')}", required=False)
    for g in ir.get("groups", []):
        check_src(g, f"group {g.get('id')}", required=False)
    for s in (ir.get("chart") or {}).get("series", []):
        check_src(s, f"chart series {s.get('id')}", required=True)
    info["materials_searched"] = sorted(by_file)
    info["source_notes"] = notes

    # ---- canvas
    if a.layout:
        L = load_json(a.layout)
        Wc, Hc = L["canvas"]
        for nid_, (x, y, w, h) in L["nodes"].items():
            if x < 0 or y < 0 or x + w > Wc or y + h > Hc:
                E.append({"check": "canvas", "code": "node_outside_canvas", "detail": nid_})
        boxes = [(k, *v) for k, v in L["nodes"].items()]
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a_, b_ = boxes[i], boxes[j]
                if a_[1] < b_[1] + b_[3] and b_[1] < a_[1] + a_[3] and a_[2] < b_[2] + b_[4] and b_[2] < a_[2] + a_[4]:
                    W.append({"check": "canvas", "code": "nodes_overlap", "detail": [a_[0], b_[0]]})
        info["canvas"] = {"size": [Wc, Hc], "expanded": L.get("canvas_expanded")}

    report = {"ir": str(a.ir), "kind": kind, "nodes": len(nodes), "edges": len(edges),
              "errors": E, "warnings": W, "info": info,
              "status": "fail" if E else ("pass_with_warnings" if W else "pass")}
    if a.report:
        write_json(a.report, report)
    if not a.quiet:
        print(json.dumps({"status": report["status"], "errors": len(E), "warnings": len(W),
                          "error_codes": sorted({e["code"] for e in E}), "warning_codes": sorted({w["code"] for w in W}),
                          "numbering": info.get("numbering"), "uncertain": {k: v for k, v in uncertain.items() if k != "declared"},
                          "report": a.report}, ensure_ascii=False))
    sys.exit(2 if E else 0)


if __name__ == "__main__":
    main()
