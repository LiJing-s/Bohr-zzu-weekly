#!/usr/bin/env python3
"""Execute declarative, reproducible queries against a literature KG draft.

Input graph: a result-shaped JSON object containing entities, relations and
alignments. It may be a draft with an empty queries array.

Request file: a JSON array, or an object with a requests/queries array. Each
request has id, question and type. Supported types:
  entity_search    text (optional), types, source_id, include_relations
  relation_between source_text, target_text, relation_types, bidirectional
  alignment_check  text
  neighborhood     text, depth (1-3), direction (out|in|any), relation_types

The script returns query records with matched IDs, a result subgraph, original
evidence and explicit empty/ambiguous states. Empty and ambiguous answers are
valid scientific outcomes (exit 0); malformed input is a tool failure (exit 1).
No third-party dependencies; Python 3.8+.
"""

import argparse
import json
import sys
from collections import deque
from pathlib import Path

ENGINE = "query_kg.py/1.0"


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def norm(value):
    return " ".join(str(value or "").casefold().split())


def unique(values):
    return list(dict.fromkeys(values))


def evidence_from_mentions(entity):
    evidence = []
    for mention in entity.get("mentions") or []:
        item = {
            "source_id": mention.get("source_id"),
            "paragraph_id": mention.get("paragraph_id"),
            "quote": mention.get("quote"),
        }
        if mention.get("statement_type"):
            item["statement_type"] = mention["statement_type"]
        evidence.append(item)
    return evidence


def dedupe_evidence(items, limit=30):
    output, seen = [], set()
    truncated = False
    for item in items:
        if not item.get("source_id") or not item.get("quote"):
            continue
        key = (item.get("source_id"), item.get("paragraph_id"), item.get("quote"))
        if key in seen:
            continue
        seen.add(key)
        if len(output) >= limit:
            truncated = True
            break
        output.append(item)
    return output, truncated


class QueryEngine:
    def __init__(self, graph):
        self.graph = graph
        self.entities = graph.get("entities") or []
        self.relations = graph.get("relations") or []
        self.alignments = graph.get("alignments") or []
        self.by_id = {entity.get("id"): entity for entity in self.entities}
        self.rel_by_id = {relation.get("id"): relation for relation in self.relations}

    def search_entities(self, text=None, types=None, source_id=None):
        needle = norm(text)
        allowed_types = set(types or [])
        exact, partial = [], []
        for entity in self.entities:
            if allowed_types and entity.get("type") not in allowed_types:
                continue
            if source_id and not any(
                mention.get("source_id") == source_id
                for mention in entity.get("mentions") or []
            ):
                continue
            names = [entity.get("label")]
            names += [alias.get("text") for alias in entity.get("aliases") or []]
            normalized = [norm(name) for name in names if name]
            if not needle:
                exact.append(entity)
            elif needle in normalized:
                exact.append(entity)
            elif any(needle in name or (len(name) >= 3 and name in needle) for name in normalized if name):
                partial.append(entity)
        return exact or partial

    def resolve_one(self, text, role):
        matches = self.search_entities(text=text)
        if len(matches) == 1:
            return matches[0], None
        if not matches:
            return None, {"type": "not_reported", "detail": f"{role} 未匹配到实体：{text}"}
        return None, {
            "type": "cannot_judge",
            "detail": f"{role} 存在歧义：{text} 匹配 {', '.join(e['id'] for e in matches)}；请改用更完整名称或限定类型。",
        }

    def base_record(self, request):
        return {
            "id": request["id"],
            "question": request["question"],
            "matched_entities": [],
            "matched_relations": [],
            "subgraph": {"nodes": [], "edges": []},
            "evidence": [],
            "undetermined": [],
            "request": request,
            "execution": {"engine": ENGINE, "status": "empty", "evidence_truncated": False},
        }

    def finish(self, record, entities, relations, evidence, undetermined=None, status=None, extra=None):
        entity_ids = unique(entity["id"] for entity in entities)
        relation_ids = unique(relation["id"] for relation in relations)
        node_ids = list(entity_ids)
        for relation in relations:
            node_ids.extend([relation.get("source"), relation.get("target")])
        record["matched_entities"] = entity_ids
        record["matched_relations"] = relation_ids
        record["subgraph"] = {"nodes": unique(node_ids), "edges": relation_ids}
        record["evidence"], truncated = dedupe_evidence(evidence)
        record["undetermined"] = undetermined or []
        record["execution"]["evidence_truncated"] = truncated
        record["execution"]["status"] = status or ("matched" if entity_ids or relation_ids else "empty")
        if extra:
            record.update(extra)
        return record

    def entity_search(self, request):
        record = self.base_record(request)
        entities = self.search_entities(
            text=request.get("text"), types=request.get("types"), source_id=request.get("source_id")
        )
        entity_ids = {entity["id"] for entity in entities}
        relations = []
        if request.get("include_relations", True):
            relations = [
                relation for relation in self.relations
                if relation.get("source") in entity_ids or relation.get("target") in entity_ids
            ]
        evidence = []
        for entity in entities:
            evidence.extend(evidence_from_mentions(entity))
        for relation in relations:
            evidence.extend(relation.get("evidence") or [])
        undetermined = [] if entities else [{
            "type": "not_reported",
            "detail": "未检索到符合给定名称、类型和来源条件的实体。",
        }]
        return self.finish(record, entities, relations, evidence, undetermined)

    def relation_between(self, request):
        record = self.base_record(request)
        source, source_problem = self.resolve_one(request.get("source_text"), "source")
        target, target_problem = self.resolve_one(request.get("target_text"), "target")
        problems = [problem for problem in (source_problem, target_problem) if problem]
        if problems:
            candidates = self.search_entities(text=request.get("source_text"))
            candidates += self.search_entities(text=request.get("target_text"))
            evidence = []
            for entity in candidates:
                evidence.extend(evidence_from_mentions(entity))
            status = "ambiguous" if any("歧义" in problem["detail"] for problem in problems) else "empty"
            return self.finish(record, candidates, [], evidence, problems, status=status)

        allowed = set(request.get("relation_types") or [])
        bidirectional = bool(request.get("bidirectional", False))
        relations = []
        for relation in self.relations:
            if allowed and relation.get("relation_type") not in allowed:
                continue
            forward = relation.get("source") == source["id"] and relation.get("target") == target["id"]
            reverse = relation.get("source") == target["id"] and relation.get("target") == source["id"]
            if forward or (bidirectional and reverse):
                relations.append(relation)
        evidence = evidence_from_mentions(source) + evidence_from_mentions(target)
        for relation in relations:
            evidence.extend(relation.get("evidence") or [])
        undetermined = [] if relations else [{
            "type": "cannot_judge",
            "detail": f"图中没有从 {source['id']} 到 {target['id']} 的受控关系边；这不等于原文证明不存在该关系。",
        }]
        return self.finish(
            record, [source, target], relations, evidence, undetermined,
            status="matched" if relations else "empty",
        )

    def alignment_check(self, request):
        record = self.base_record(request)
        entities = self.search_entities(text=request.get("text"))
        entity_ids = {entity["id"] for entity in entities}
        alignments = [
            alignment for alignment in self.alignments
            if any(
                candidate.get("entity_id") in entity_ids
                for candidate in alignment.get("candidates") or []
            )
        ]
        # Include all members of a matched alignment so merge/distinct groups are visible.
        for alignment in alignments:
            for candidate in alignment.get("candidates") or []:
                entity = self.by_id.get(candidate.get("entity_id"))
                if entity:
                    entity_ids.add(entity["id"])
        # Restore stable graph order after expanding the alignment group.
        entities = [entity for entity in self.entities if entity["id"] in entity_ids]
        evidence = []
        for entity in entities:
            evidence.extend(evidence_from_mentions(entity))
        for alignment in alignments:
            evidence.extend(alignment.get("evidence") or [])
        undetermined = []
        if not entities:
            undetermined.append({"type": "not_reported", "detail": "未检索到待对齐实体。"})
        elif not alignments:
            undetermined.append({"type": "cannot_judge", "detail": "图中没有该实体的对齐记录，不能据此推定跨篇同一性。"})
        for alignment in alignments:
            if alignment.get("decision") == "undetermined":
                undetermined.append({"type": "cannot_judge", "detail": alignment.get("basis") or "对齐证据不足。"})
            elif alignment.get("decision") == "distinct":
                undetermined.append({"type": "conflict", "detail": "候选对象已判定为不同实例，不应合并：" + (alignment.get("basis") or "")})
        return self.finish(
            record, entities, [], evidence, undetermined,
            extra={"alignment_results": alignments},
        )

    def neighborhood(self, request):
        record = self.base_record(request)
        center, problem = self.resolve_one(request.get("text"), "中心实体")
        if problem:
            candidates = self.search_entities(text=request.get("text"))
            evidence = []
            for entity in candidates:
                evidence.extend(evidence_from_mentions(entity))
            status = "ambiguous" if candidates else "empty"
            return self.finish(record, candidates, [], evidence, [problem], status=status)
        depth = int(request.get("depth", 1))
        if depth < 1 or depth > 3:
            raise ValueError("neighborhood.depth must be between 1 and 3")
        direction = request.get("direction", "any")
        if direction not in {"out", "in", "any"}:
            raise ValueError("neighborhood.direction must be out, in or any")
        allowed = set(request.get("relation_types") or [])
        visited = {center["id"]}
        queue = deque([(center["id"], 0)])
        selected_relations = []
        while queue:
            current, level = queue.popleft()
            if level >= depth:
                continue
            for relation in self.relations:
                if allowed and relation.get("relation_type") not in allowed:
                    continue
                source, target = relation.get("source"), relation.get("target")
                neighbors = []
                if direction in {"out", "any"} and source == current:
                    neighbors.append(target)
                if direction in {"in", "any"} and target == current:
                    neighbors.append(source)
                if not neighbors:
                    continue
                selected_relations.append(relation)
                for neighbor in neighbors:
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append((neighbor, level + 1))
        entities = [entity for entity in self.entities if entity["id"] in visited]
        relation_ids = {relation["id"] for relation in selected_relations}
        selected_relations = [relation for relation in self.relations if relation["id"] in relation_ids]
        evidence = []
        for entity in entities:
            evidence.extend(evidence_from_mentions(entity))
        for relation in selected_relations:
            evidence.extend(relation.get("evidence") or [])
        return self.finish(record, entities, selected_relations, evidence)

    def run(self, request):
        for field in ("id", "question", "type"):
            if not request.get(field):
                raise ValueError(f"query request is missing {field}")
        query_type = request["type"]
        handlers = {
            "entity_search": self.entity_search,
            "relation_between": self.relation_between,
            "alignment_check": self.alignment_check,
            "neighborhood": self.neighborhood,
        }
        if query_type not in handlers:
            raise ValueError(f"unsupported query type: {query_type}")
        return handlers[query_type](request)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", required=True, help="result-shaped draft JSON")
    parser.add_argument("--requests", required=True, help="declarative query request JSON")
    parser.add_argument("--out", required=True, help="executed queries JSON")
    args = parser.parse_args()
    try:
        graph = read_json(args.graph)
        request_data = read_json(args.requests)
        if isinstance(request_data, list):
            requests = request_data
        else:
            requests = request_data.get("requests") or request_data.get("queries")
        if not isinstance(requests, list) or not requests:
            raise ValueError("request file must contain a non-empty requests/queries array")
        engine = QueryEngine(graph)
        records = [engine.run(request) for request in requests]
        if len({record["id"] for record in records}) != len(records):
            raise ValueError("query request IDs must be unique")
        output = {
            "schema_version": "1.0",
            "case_id": graph.get("case_id"),
            "execution_engine": ENGINE,
            "queries": records,
        }
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        counts = {status: 0 for status in ("matched", "empty", "ambiguous")}
        for record in records:
            counts[record["execution"]["status"]] += 1
        print(json.dumps({"status": "success", "queries": len(records), "results": counts, "output": str(out_path)}, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"query_kg.py: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
