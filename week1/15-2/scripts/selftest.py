#!/usr/bin/env python3
"""Run deterministic positive and negative tests for literature-kg-builder.

Uses only the bundled synthetic fixtures and a temporary directory. It does not
read formal cases, contact the network, or create prepared answers. An optional
JSON report records actual exit codes and assertions for the current run.

Python 3.8+; standard library only. Exit 0 only when every test passes.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
ASSETS = ROOT / "assets"


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args()
    tests = []

    def record(name, detail="passed"):
        tests.append({"name": name, "status": "passed", "detail": detail})
        print(f"[PASS] {name}: {detail}")

    def run(name, command, expected=0):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        completed = subprocess.run(
            [sys.executable] + [str(part) for part in command],
            cwd=str(ROOT), env=env, text=True, capture_output=True,
        )
        if completed.returncode != expected:
            output = (completed.stdout + completed.stderr).strip()[-3000:]
            raise AssertionError(f"{name}: exit {completed.returncode}, expected {expected}: {output}")
        return completed

    try:
        with tempfile.TemporaryDirectory(prefix="literature-kg-selftest-") as tmp:
            work = Path(tmp)
            run("resource preflight", [SCRIPTS / "check_resources.py"])
            record("resource preflight", "supported UTF-8 resources, size limits and syntax")

            paragraphs = work / "paragraphs.jsonl"
            run("prepare corpus", [
                SCRIPTS / "prepare_corpus.py",
                "--primary", ASSETS / "primary-material.example.json",
                "--secondary", ASSETS / "secondary-material.example.json",
                "--manifest", ASSETS / "corpus-manifest.example.json",
                "--out", paragraphs,
            ])
            paragraph_rows = [json.loads(line) for line in paragraphs.read_text(encoding="utf-8").splitlines() if line.strip()]
            assert len(paragraph_rows) == 19
            assert all(row["paragraph_id"] for row in paragraph_rows)
            assert len({row["source_id"] for row in paragraph_rows}) == 2
            record("paragraph indexing", "19 paragraphs, all with supplied JATS IDs")

            requests = ASSETS / "query-requests.example.json"
            queries_a = work / "queries-a.json"
            queries_b = work / "queries-b.json"
            for label, output in (("query execution A", queries_a), ("query execution B", queries_b)):
                run(label, [
                    SCRIPTS / "query_kg.py", "--graph", ASSETS / "example-corpus.json",
                    "--requests", requests, "--out", output,
                ])
            assert read_json(queries_a) == read_json(queries_b)
            record("deterministic query rerun", "4 executed queries produce identical JSON objects")

            result_path = work / "result.json"
            graph_path = work / "graph.json"
            run("finalize graph", [
                SCRIPTS / "finalize_kg.py", "--draft", ASSETS / "example-corpus.json",
                "--queries", queries_a, "--result-out", result_path, "--graph-out", graph_path,
            ])
            result = read_json(result_path)
            graph = read_json(graph_path)
            assert (len(result["entities"]), len(result["relations"]), len(result["queries"])) == (15, 10, 4)
            assert graph["case_id"] == result["case_id"]
            assert {node["id"] for node in graph["nodes"]} == {entity["id"] for entity in result["entities"]}
            assert {edge["id"] for edge in graph["edges"]} == {relation["id"] for relation in result["relations"]}
            record("graph export integrity", "15 nodes, 10 edges, 4 queries; IDs match result")

            run("validate generated result", [
                SCRIPTS / "validate_kg.py", "--result", result_path, "--graph", graph_path,
                "--paragraphs", paragraphs, "--require-executed-queries",
            ])
            run("validate bundled JSON paragraph fixture", [
                SCRIPTS / "validate_kg.py", "--result", ASSETS / "example-corpus.json",
                "--graph", ASSETS / "example-graph.json",
                "--paragraphs", ASSETS / "example-paragraphs.json", "--require-executed-queries",
            ])
            run("validate minimal result", [
                SCRIPTS / "validate_kg.py", "--result", ASSETS / "example-output.json",
                "--graph", ASSETS / "example-output-graph.json",
                "--paragraphs", ASSETS / "example-paragraphs.json", "--require-executed-queries",
            ])
            record("positive validation", "runtime JSONL and bundled JSON paragraph indexes both accepted")

            edge_requests = work / "edge-requests.json"
            write_json(edge_requests, {"requests": [
                {"id": "empty-relation", "question": "Method A2 是否优于 baseline B？", "type": "relation_between", "source_text": "Method A2", "target_text": "baseline B", "relation_types": ["outperforms"]},
                {"id": "ambiguous-entity", "question": "Method 的邻域是什么？", "type": "neighborhood", "text": "Method", "depth": 1},
                {"id": "missing-entity", "question": "No Such Entity 的邻域是什么？", "type": "neighborhood", "text": "No Such Entity", "depth": 1},
            ]})
            edge_output = work / "edge-results.json"
            run("edge queries", [
                SCRIPTS / "query_kg.py", "--graph", ASSETS / "example-corpus.json",
                "--requests", edge_requests, "--out", edge_output,
            ])
            statuses = {q["id"]: q["execution"]["status"] for q in read_json(edge_output)["queries"]}
            assert statuses == {"empty-relation": "empty", "ambiguous-entity": "ambiguous", "missing-entity": "empty"}
            record("empty and ambiguity semantics", str(statuses))

            bad_request = work / "bad-request.json"
            write_json(bad_request, {"requests": [{"id": "bad", "question": "bad", "type": "unknown"}]})
            run("malformed query rejection", [
                SCRIPTS / "query_kg.py", "--graph", ASSETS / "example-corpus.json",
                "--requests", bad_request, "--out", work / "must-not-exist.json",
            ], expected=1)
            record("malformed query rejection", "unsupported query type exits 1")

            invalid = read_json(result_path)
            invalid["relations"][1]["evidence"][0]["quote"] = "This sentence is not in the cited paragraph."
            invalid_path = work / "invalid-evidence.json"
            write_json(invalid_path, invalid)
            run("non-verbatim evidence rejection", [
                SCRIPTS / "validate_kg.py", "--result", invalid_path,
                "--paragraphs", paragraphs, "--require-executed-queries",
            ], expected=1)
            record("non-verbatim evidence rejection", "validator exits 1 for altered paragraph evidence")

            unsupported = work / "unsupported-skill"
            (unsupported / "scripts").mkdir(parents=True)
            (unsupported / "SKILL.md").write_text("---\nname: demo\ndescription: demo\n---\n", encoding="utf-8")
            (unsupported / "scripts" / "fixture.jsonl").write_text("{}\n", encoding="utf-8")
            run("unsupported resource rejection", [SCRIPTS / "check_resources.py", "--root", unsupported], expected=1)
            record("unsupported resource rejection", ".jsonl bundled resource exits 1")

        report = {"status": "success", "tests": tests, "test_count": len(tests), "formal_cases_accessed": False}
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, report)
        print(json.dumps({"status": "success", "tests": len(tests)}, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        failure = {"name": "selftest", "status": "failed", "detail": str(exc)}
        tests.append(failure)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, {"status": "error", "tests": tests, "formal_cases_accessed": False})
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
