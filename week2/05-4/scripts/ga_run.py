#!/usr/bin/env python3
"""ga_run.py - run the whole pipeline for one case: verify -> compose -> summary.

  python3 ga_run.py --input-dir /input --work /app/work --out /app/output [--notes /app/work/notes.json]

--input-dir holds case.json (required), task.md and materials/ (optional).
Expects WORK/claims.jsonl and WORK/blueprint.json to exist (produced by the agent after ga_extract.py).
Exit 0 when compose ran (status success or partial); 2 when verification failed or inputs are missing.
"""
import argparse, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    p = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", required=True); ap.add_argument("--work", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--notes", default=None); ap.add_argument("--skip-verify", action="store_true")
    ap.add_argument("--scaffold", action="store_true", help="if blueprint.json is missing, draft it from claims.jsonl with ga_scaffold.py")
    a = ap.parse_args()
    case_json = os.path.join(a.input_dir, "case.json")
    claims = os.path.join(a.work, "claims.jsonl"); bp = os.path.join(a.work, "blueprint.json")
    if a.scaffold and os.path.exists(claims) and not os.path.exists(bp):
        cid0 = None
        try:
            cj0 = json.load(open(case_json, encoding="utf-8")); cid0 = cj0.get("case_id") or cj0.get("id")
        except Exception:
            pass
        cmd = [os.path.join(HERE, "ga_scaffold.py"), "--claims", claims, "--out", a.work] + (["--case-id", str(cid0)] if cid0 else [])
        rc, out = run(cmd)
        draft = os.path.join(a.work, "blueprint.draft.json")
        if rc == 0 and os.path.exists(draft):
            bp = draft
    missing = [p for p in (case_json, claims, bp) if not os.path.exists(p)]
    if missing:
        print(json.dumps({"ok": False, "error": f"missing inputs: {missing}"})); sys.exit(2)
    case = json.load(open(case_json, encoding="utf-8"))
    b = json.load(open(bp, encoding="utf-8"))
    cid = case.get("case_id") or case.get("id")
    if cid and b.get("case_id") and str(cid) != str(b["case_id"]):
        print(json.dumps({"ok": False, "error": f"blueprint.case_id={b['case_id']} != case id {cid}"})); sys.exit(2)
    report = {"case_id": cid, "verify": None, "compose": None}
    if not a.skip_verify:
        mat = os.path.join(a.input_dir, "materials")
        mdir = mat if os.path.isdir(mat) else a.input_dir
        rc, out = run([os.path.join(HERE, "ga_verify.py"), "--claims", claims, "--blueprint", bp, "--materials-dir", mdir, "--json"])
        try:
            v = json.loads(out[out.index("{"):])
        except Exception:
            v = {"ok": False, "findings": [{"level": "FAIL", "code": "verify:crash", "detail": out[-600:]}]}
        report["verify"] = {"ok": v.get("ok"), "summary": v.get("summary"), "findings": v.get("findings", [])[:40]}
        if not v.get("ok"):
            print(json.dumps(report, ensure_ascii=False, indent=2)); sys.exit(2)
    cmd = [os.path.join(HERE, "ga_compose.py"), "--blueprint", bp, "--claims", claims, "--out", a.out, "--case-json", case_json]
    if a.notes:
        cmd += ["--notes", a.notes]
    rc, out = run(cmd)
    try:
        report["compose"] = json.loads(out[out.index("{"):out.rindex("}") + 1])
    except Exception:
        report["compose"] = {"ok": False, "error": out[-600:]}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report["compose"].get("ok") else 2)


if __name__ == "__main__":
    main()
