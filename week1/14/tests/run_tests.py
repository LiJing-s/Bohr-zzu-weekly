#!/usr/bin/env python3
"""Self-contained synthetic regression tests. No formal case or third-party package."""
import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def invoke(args, expected=0):
    proc = subprocess.run([sys.executable] + [str(x) for x in args], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != expected:
        raise AssertionError("expected exit %s, got %s\nCommand: %s\n%s" % (expected, proc.returncode, args, proc.stdout))
    return proc.stdout


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    tests = []

    def passed(name):
        tests.append(name)
        print("PASS", name)

    with tempfile.TemporaryDirectory(prefix="nanopub-skill-test-") as tmp:
        tmp = Path(tmp)
        work = tmp / "work"
        invoke([SCRIPTS / "extract_pages.py", "--source", ROOT / "assets/example-paper.txt", "--work", work])
        example = ROOT / "assets/example-output.json"
        invoke([SCRIPTS / "validate_result.py", "--result", example, "--pages", work / "pages.jsonl"])
        passed("valid example and exact page binding")

        normalized = copy.deepcopy(load(example))
        normalized["assertions"][0]["evidence"][0]["quote"] = "Compound X increased activity Y\nfrom 1.0 to 1.4 arbitrary units under hypoxia."
        normalized["assertions"][0]["evidence"][0]["match"] = {}
        dump(tmp / "normalized.json", normalized)
        out = invoke([SCRIPTS / "bind_evidence.py", "--result", tmp / "normalized.json", "--pages", work / "pages.jsonl", "--output", tmp / "normalized-bound.json"])
        assert '"normalized": 1' in out
        invoke([SCRIPTS / "validate_result.py", "--result", tmp / "normalized-bound.json", "--pages", work / "pages.jsonl"])
        passed("whitespace-only normalization is accepted with explicit audit")

        bad = copy.deepcopy(load(example))
        bad["assertions"][0]["evidence"][0]["quote"] = "Compound X doubled activity Y."
        bad["assertions"][0]["evidence"][0]["match"] = {}
        dump(tmp / "bad.json", bad)
        invoke([SCRIPTS / "bind_evidence.py", "--result", tmp / "bad.json", "--pages", work / "pages.jsonl", "--output", tmp / "bad-bound.json"], expected=1)
        invoke([SCRIPTS / "validate_result.py", "--result", tmp / "bad-bound.json", "--pages", work / "pages.jsonl"], expected=1)
        passed("paraphrase/nonverbatim evidence is rejected")

        wrong = copy.deepcopy(load(example))
        wrong["assertions"][0]["evidence"][0]["locator"]["page"] = 2
        wrong["assertions"][0]["evidence"][0]["match"] = {}
        dump(tmp / "wrong-page.json", wrong)
        out = invoke([SCRIPTS / "bind_evidence.py", "--result", tmp / "wrong-page.json", "--pages", work / "pages.jsonl", "--output", tmp / "wrong-bound.json"], expected=1)
        assert '"page_mismatch": 1' in out
        passed("wrong evidence page is rejected")

        compound = copy.deepcopy(load(example))
        compound["assertions"][0]["quality"]["atomicity"] = "compound"
        dump(tmp / "compound.json", compound)
        invoke([SCRIPTS / "validate_result.py", "--result", tmp / "compound.json", "--pages", work / "pages.jsonl"], expected=1)
        passed("compound assertion is rejected")

        case = {"case_id": "synthetic-demo", "nested": {"output_contract": {"type": "object", "required": ["case_id", "status", "assertions"]}}}
        dump(tmp / "case.json", case)
        invoke([SCRIPTS / "check_contract.py", "--case", tmp / "case.json", "--result", example])
        missing = copy.deepcopy(load(example))
        del missing["status"]
        dump(tmp / "missing.json", missing)
        invoke([SCRIPTS / "check_contract.py", "--case", tmp / "case.json", "--result", tmp / "missing.json"], expected=1)
        passed("nested output contract and missing required field checks")

        input_dir = tmp / "input"
        input_dir.mkdir()
        dump(input_dir / "case.json", case)
        (input_dir / "task.md").write_text("Synthetic task", encoding="utf-8")
        (input_dir / "paper.txt").write_text("Synthetic material", encoding="utf-8")
        invoke([SCRIPTS / "inspect_case.py", "--input", input_dir, "--work", tmp / "inspect"])
        plan = load(tmp / "inspect/case-plan.json")
        assert plan["case_id"] == "synthetic-demo" and len(plan["materials"]) == 1 and len(plan["output_contract_occurrences"]) == 1
        passed("real input inventory discovers nested contract and material hash")

        invoke([SCRIPTS / "export_nanopub.py", "--result", example, "--out-dir", tmp / "export"])
        lines = (tmp / "export/nanopubs.jsonl").read_text(encoding="utf-8").splitlines()
        assert len(lines) == 3 and all(loads.get("nanopub_id") for loads in map(json.loads, lines))
        trig = (tmp / "export/nanopubs.trig").read_text(encoding="utf-8")
        assert "http://www.nanopub.org/nschema#Nanopublication" in trig and "http://www.w3.org/ns/prov#wasDerivedFrom" in trig
        passed("deterministic JSONL and four-graph TriG export")

    print("ALL %d SYNTHETIC TESTS PASSED" % len(tests))
    return 0


if __name__ == "__main__":
    sys.exit(main())
