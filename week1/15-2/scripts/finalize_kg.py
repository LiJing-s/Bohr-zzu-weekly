#!/usr/bin/env python3
"""Merge executed queries into a KG result and export a standalone graph.json.

This deterministic step prevents hand-written query claims from diverging from
query_kg.py output and keeps graph_export counts synchronized with the arrays.

Usage:
  python3 finalize_kg.py \
    --draft /app/work/kg-draft.json \
    --queries /app/work/queries.executed.json \
    --result-out /app/output/result.json \
    --graph-out /app/output/graph.json

Python 3.8+; standard library only. Exits nonzero on inconsistent input.
"""

import argparse
import json
import sys
from pathlib import Path


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, data):
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--queries", required=True)
    parser.add_argument("--result-out", required=True)
    parser.add_argument("--graph-out", required=True)
    args = parser.parse_args()
    try:
        result = read_json(args.draft)
        executed = read_json(args.queries)
        queries = executed.get("queries")
        if not isinstance(queries, list) or len(queries) < 3:
            raise ValueError("at least three executed query records are required")
        for query in queries:
            execution = query.get("execution") or {}
            if execution.get("engine") != "query_kg.py/1.0":
                raise ValueError(f"query {query.get('id')} lacks query_kg.py execution provenance")
            if execution.get("status") not in {"matched", "empty", "ambiguous"}:
                raise ValueError(f"query {query.get('id')} has invalid execution status")
        if executed.get("case_id") != result.get("case_id"):
            raise ValueError("executed queries and draft have different case_id values")

        entities = result.get("entities") or []
        relations = result.get("relations") or []
        entity_ids = {entity.get("id") for entity in entities}
        for relation in relations:
            if relation.get("source") not in entity_ids or relation.get("target") not in entity_ids:
                raise ValueError(f"relation {relation.get('id')} references an unknown entity")

        result["queries"] = queries
        result["graph_export"] = {
            "format": "json",
            "file": Path(args.graph_out).name,
            "node_count": len(entities),
            "edge_count": len(relations),
        }
        graph = {
            "schema_version": "1.0",
            "case_id": result.get("case_id"),
            "nodes": [
                {
                    "id": entity.get("id"),
                    "label": entity.get("label"),
                    "type": entity.get("type"),
                    "aliases": [alias.get("text") for alias in entity.get("aliases") or []],
                    "mentions": entity.get("mentions") or [],
                }
                for entity in entities
            ],
            "edges": [
                {
                    "id": relation.get("id"),
                    "source": relation.get("source"),
                    "target": relation.get("target"),
                    "relation_type": relation.get("relation_type"),
                    "scope": relation.get("scope"),
                    "evidence": relation.get("evidence") or [],
                }
                for relation in relations
            ],
        }
        write_json(args.result_out, result)
        write_json(args.graph_out, graph)
        print(json.dumps({
            "status": "success",
            "result": args.result_out,
            "graph": args.graph_out,
            "nodes": len(entities),
            "edges": len(relations),
            "queries": len(queries),
        }, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"finalize_kg.py: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
