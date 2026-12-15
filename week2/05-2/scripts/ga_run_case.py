#!/usr/bin/env python3
"""ga_run_case.py - one-shot: validate spec -> render/export -> print summary.

  python3 ga_run_case.py --input-dir /input --spec /app/work/spec.json --out /app/output [--notes /app/work/notes.json] [--skip-validate]

--input-dir must contain case.json (task.md and materials/ are optional). The materials directory
passed to the validator is <input-dir>/materials when it exists, else <input-dir> itself.
Exit code: 0 = build completed (status success or partial), 2 = could not build.
"""
import argparse, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    p = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--notes", default=None)
    ap.add_argument("--skip-validate", action="store_true")
    a = ap.parse_args()

    case_json = os.path.join(a.input_dir, "case.json")
    if not os.path.exists(case_json):
        print(json.dumps({"ok": False, "error": f"{case_json} not found"})); sys.exit(2)
    case = json.load(open(case_json, encoding="utf-8"))
    case_id = case.get("case_id") or case.get("id")
    spec = json.load(open(a.spec, encoding="utf-8"))
    if case_id and spec.get("case_id") and str(case_id) != str(spec["case_id"]):
        print(json.dumps({"ok": False, "error": f"spec.case_id={spec['case_id']} != case.json id {case_id}"})); sys.exit(2)

    report = {"case_id": case_id, "validate": None, "build": None}
    if not a.skip_validate:
        mat = os.path.join(a.input_dir, "materials")
        mdir = mat if os.path.isdir(mat) else a.input_dir
        rc, out = run([os.path.join(HERE, "ga_validate.py"), "--spec", a.spec, "--materials-dir", mdir, "--json"])
        try:
            v = json.loads(out[out.index("{"):])
        except Exception:
            v = {"ok": False, "error": out[-800:]}
        report["validate"] = {"ok": v.get("ok"), "summary": v.get("summary"), "findings": v.get("findings", [])[:50]}
        if not v.get("ok"):
            print(json.dumps(report, ensure_ascii=False, indent=2))
            print("validation FAILED - fix the spec (see findings) or pass --skip-validate only with a documented reason", file=sys.stderr)
            sys.exit(2)

    cmd = [os.path.join(HERE, "ga_build.py"), "--spec", a.spec, "--out", a.out, "--case-json", case_json]
    if a.notes:
        cmd += ["--run-notes", a.notes]
    rc, out = run(cmd)
    try:
        report["build"] = json.loads(out[out.index("{"):out.rindex("}") + 1])
    except Exception:
        report["build"] = {"ok": False, "error": out[-800:]}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report["build"].get("ok") else 2)


if __name__ == "__main__":
    main()
