#!/usr/bin/env python3
"""Validate a literature-kg-builder result.json (and optionally graph.json).

Checks (no third-party dependencies, Python 3.8+):
  1. Structure: required fields, enum values, identifier format/uniqueness.
  2. Reference integrity: every relation source/target exists in entities.
  3. Evidence verbatim match: every evidence.quote (and alias/mention quote)
     must occur in the cited paragraph when --paragraphs is supplied, or in the
     corresponding whole-paper text when --papers is supplied.
  4. Query count >= 3, graph_export counts match, and optionally machine
     execution provenance via --require-executed-queries.

Usage:
  python3 validate_kg.py --result /app/output/result.json \
      [--graph /app/output/graph.json] \
      [--paragraphs /app/work/paragraphs.jsonl] \
      [--papers /app/work/papers_dir] [--require-executed-queries] \
      [--report report.txt]

Exit code: 0 when no errors (warnings allowed); 1 when any error is found.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ENTITY_TYPES = {"researcher", "material", "method", "task", "metric", "conclusion", "document", "other"}
RELATION_TYPES = {
    "uses", "compares", "outperforms", "supports", "contradicts",
    "reports", "evaluates", "measures", "other",
}
STATUS_VOCAB = {"success", "partial", "unable", "refused"}
STATEMENT_VOCAB = {"self_stated", "paraphrased"}
STRENGTH_VOCAB = {"direct", "indirect", "context"}
ALIGN_KIND_VOCAB = {"merge", "distinct", "undetermined"}
ALIGN_DECISION_VOCAB = {"merged", "distinct", "undetermined"}
UNCERTAINTY_TYPE_VOCAB = {
    "not_reported", "cannot_judge", "conflict", "missing_evidence", "out_of_scope",
}
QUERY_UNDET_VOCAB = {"cannot_judge", "not_reported", "conflict"}
EXECUTION_STATUS_VOCAB = {"matched", "empty", "ambiguous"}
PARAGRAPHS = {}
PARAGRAPH_TEXT_BY_SOURCE = {}


def normalize(text: str) -> str:
    t = re.sub(r"-\s*\n\s*", "", text)
    t = re.sub(r"\s+", " ", t)
    return t.strip().lower()


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_papers(path):
    """Load a mapping source_id -> normalized text.

    Accepts a JSON file {"source_id": "text"} or a directory of *.txt files
    whose filename (without .txt) is the source_id.
    """
    p = Path(path)
    papers = {}
    if p.is_dir():
        for f in sorted(p.glob("*.txt")):
            papers[f.stem] = normalize(f.read_text(encoding="utf-8", errors="replace"))
    else:
        data = load_json(p)
        for k, v in data.items():
            papers[k] = normalize(str(v))
    return papers


def load_paragraphs(path):
    """Load runtime JSONL or a bundled JSON fixture and index exact evidence.

    JSON may be an array of records or an object with a records/paragraphs
    array. JSONL remains the runtime interchange format under /app/work; the
    JSON wrapper exists because .jsonl is not a supported bundled Skill type.
    """
    source_path = Path(path)
    if source_path.suffix.lower() == ".json":
        data = load_json(source_path)
        if isinstance(data, dict):
            records = data.get("records") or data.get("paragraphs")
        else:
            records = data
        if not isinstance(records, list):
            raise ValueError("JSON paragraph index must be an array or contain records/paragraphs")
    else:
        records = []
        with source_path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"invalid JSONL at line {line_number}: {exc}") from exc

    paragraphs, by_source = {}, {}
    for index, record in enumerate(records, 1):
        if not isinstance(record, dict):
            raise ValueError(f"invalid paragraph record at position {index}")
        source_id = record.get("source_id")
        text = record.get("text")
        if not source_id or not isinstance(text, str):
            raise ValueError(f"invalid paragraph record at position {index}")
        pid = record.get("paragraph_id")
        if pid is not None:
            key = (source_id, str(pid))
            if key in paragraphs and paragraphs[key] != text:
                raise ValueError(f"conflicting paragraph text for {source_id}:{pid}")
            paragraphs[key] = text
        by_source.setdefault(source_id, []).append(text)
    if not records:
        raise ValueError("paragraph index is empty")
    return paragraphs, {source: normalize("\n".join(texts)) for source, texts in by_source.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True, type=Path)
    ap.add_argument("--papers", type=Path, default=None)
    ap.add_argument("--paragraphs", type=Path, default=None)
    ap.add_argument("--graph", type=Path, default=None, help="standalone graph.json to cross-check")
    ap.add_argument("--require-executed-queries", action="store_true")
    ap.add_argument("--report", type=Path, default=None)
    args = ap.parse_args()

    errors, warnings, lines = [], [], []

    def emit(kind, msg):
        (errors if kind == "error" else warnings).append(msg)
        lines.append(f"[{kind.upper()}] {msg}")

    try:
        data = load_json(args.result)
    except Exception as e:  # noqa: BLE001
        emit("error", f"cannot parse result.json: {e}")
        return _finish(args.report, lines, 1)

    # Top-level
    for key in ("schema_version", "case_id", "status", "corpus", "entities",
                "relations", "alignments", "queries", "uncertainty", "change_log", "graph_export"):
        if key not in data:
            emit("error", f"missing top-level field: {key}")
    if not data.get("case_id"):
        emit("error", "case_id is empty")
    if data.get("status") not in STATUS_VOCAB:
        emit("error", f"status must be one of {sorted(STATUS_VOCAB)}")
    if data.get("status") != "success" and not data.get("status_reason"):
        emit("warning", "status is not 'success' but status_reason is empty")

    # Corpus
    corpus = data.get("corpus") or {}
    source_ids = set()
    for role in ("primary", "secondary"):
        pm = corpus.get(role) or {}
        sid = pm.get("source_id")
        if not sid:
            emit("error", f"corpus.{role}.source_id is empty")
        else:
            source_ids.add(sid)
        if not pm.get("title"):
            emit("warning", f"corpus.{role}.title is empty")
    if len(source_ids) != 2:
        emit("error", "corpus primary and secondary must have two distinct source_id values")

    papers = {}
    if args.papers is not None:
        try:
            papers = load_papers(args.papers)
        except Exception as e:  # noqa: BLE001
            emit("error", f"cannot read papers: {e}")
    if args.paragraphs is not None:
        try:
            paragraph_index, paragraph_sources = load_paragraphs(args.paragraphs)
            PARAGRAPHS.update(paragraph_index)
            PARAGRAPH_TEXT_BY_SOURCE.update(paragraph_sources)
        except Exception as e:  # noqa: BLE001
            emit("error", f"cannot read paragraphs: {e}")

    # Entities
    entities = data.get("entities")
    if not isinstance(entities, list):
        emit("error", "entities must be an array")
        entities = []
    entity_ids = set()
    for idx, ent in enumerate(entities):
        tag = f"entities[{idx}]"
        if not isinstance(ent, dict):
            emit("error", f"{tag} is not an object")
            continue
        eid = ent.get("id")
        if not isinstance(eid, str) or not re.fullmatch(r"e\d{4}", eid):
            emit("error", f"{tag}.id must match e\\d{{4}} (got {eid!r})")
        else:
            if eid in entity_ids:
                emit("error", f"duplicate entity id: {eid}")
            entity_ids.add(eid)
        if not ent.get("label"):
            emit("error", f"{tag}.label is empty")
        if ent.get("type") not in ENTITY_TYPES:
            emit("error", f"{tag}.type {ent.get('type')!r} not in controlled vocabulary")
        if not isinstance(ent.get("mentions"), list) or not ent.get("mentions"):
            emit("error", f"{tag}.mentions must be a non-empty array")
        for m_idx, m in enumerate(ent.get("mentions") or []):
            mtag = f"{tag}.mentions[{m_idx}]"
            if m.get("statement_type") not in STATEMENT_VOCAB:
                emit("error", f"{mtag}.statement_type must be self_stated or paraphrased")
            _check_evidence_like(emit, m, mtag, source_ids, papers, require_strength=False)
        for a_idx, a in enumerate(ent.get("aliases") or []):
            _check_evidence_like(emit, a, f"{tag}.aliases[{a_idx}]", source_ids, papers, require_strength=False)

    # Every supplied paper must have its own document node.
    for sid in source_ids:
        if not any(
            entity.get("type") == "document"
            and any(mention.get("source_id") == sid for mention in entity.get("mentions") or [])
            for entity in entities
        ):
            emit("error", f"missing document entity for source_id {sid}")

    # Relations
    relations = data.get("relations")
    if not isinstance(relations, list):
        emit("error", "relations must be an array")
        relations = []
    relation_ids = set()
    for idx, rel in enumerate(relations):
        tag = f"relations[{idx}]"
        if not isinstance(rel, dict):
            emit("error", f"{tag} is not an object")
            continue
        rid = rel.get("id")
        if not isinstance(rid, str) or not re.fullmatch(r"r\d{4}", rid):
            emit("error", f"{tag}.id must match r\\d{{4}} (got {rid!r})")
        else:
            if rid in relation_ids:
                emit("error", f"duplicate relation id: {rid}")
            relation_ids.add(rid)
        for end in ("source", "target"):
            if not rel.get(end):
                emit("error", f"{tag}.{end} is empty")
            elif entity_ids and rel[end] not in entity_ids:
                emit("error", f"{tag}.{end} {rel[end]!r} does not reference an entity id")
        if rel.get("relation_type") not in RELATION_TYPES:
            emit("error", f"{tag}.relation_type {rel.get('relation_type')!r} not in controlled vocabulary")
        if rel.get("relation_type") == "reports":
            source_entity = next((entity for entity in entities if entity.get("id") == rel.get("source")), {})
            if source_entity.get("type") != "document":
                emit("error", f"{tag}.reports source must be a document entity")
        evs = rel.get("evidence")
        if not isinstance(evs, list) or not evs:
            emit("error", f"{tag}.evidence must be a non-empty array")
            evs = []
        for e_idx, ev in enumerate(evs):
            _check_evidence_like(emit, ev, f"{tag}.evidence[{e_idx}]", source_ids, papers, require_strength=True)

    # Alignments
    alignments = data.get("alignments")
    if not isinstance(alignments, list):
        emit("error", "alignments must be an array")
        alignments = []
    for idx, al in enumerate(alignments):
        tag = f"alignments[{idx}]"
        if al.get("kind") not in ALIGN_KIND_VOCAB:
            emit("error", f"{tag}.kind must be merge|distinct|undetermined")
        if al.get("decision") not in ALIGN_DECISION_VOCAB:
            emit("error", f"{tag}.decision must be merged|distinct|undetermined")
        cands = al.get("candidates")
        if not isinstance(cands, list) or len(cands) < 2:
            emit("error", f"{tag}.candidates must be an array of at least 2 candidate objects")
        else:
            for c_idx, c in enumerate(cands):
                if not isinstance(c, dict):
                    emit("error", f"{tag}.candidates[{c_idx}] is not an object")
                    continue
                eid = c.get("entity_id")
                if not eid:
                    emit("error", f"{tag}.candidates[{c_idx}].entity_id is empty")
                elif entity_ids and eid not in entity_ids:
                    emit("error", f"{tag}.candidates[{c_idx}].entity_id {eid!r} unknown")
                if not c.get("source_id"):
                    emit("error", f"{tag}.candidates[{c_idx}].source_id is empty")
        if al.get("kind") == "merge" and al.get("decision") != "merged":
            emit("error", f"{tag}.kind=merge requires decision=merged")
        if al.get("kind") in {"distinct", "undetermined"} and al.get("decision") != al.get("kind"):
            emit("error", f"{tag}.kind and decision are inconsistent")
        if al.get("decision") == "merged":
            if not al.get("canonical_id"):
                emit("error", f"{tag}.canonical_id is required for a merge")
            elif entity_ids and al["canonical_id"] not in entity_ids:
                emit("error", f"{tag}.canonical_id {al['canonical_id']!r} unknown")
        elif al.get("canonical_id") is not None:
            emit("error", f"{tag}.canonical_id must be null unless decision=merged")
        if not al.get("basis"):
            emit("error", f"{tag}.basis is empty")

    # Queries
    queries = data.get("queries")
    if not isinstance(queries, list):
        emit("error", "queries must be an array")
        queries = []
    if len(queries) < 3:
        emit("error", f"queries must contain at least 3 entries (got {len(queries)})")
    for idx, q in enumerate(queries):
        tag = f"queries[{idx}]"
        if not q.get("question"):
            emit("error", f"{tag}.question is empty")
        if not isinstance(q.get("matched_entities"), list) or not isinstance(q.get("matched_relations"), list):
            emit("error", f"{tag}.matched_entities/matched_relations must be arrays")
        sub = q.get("subgraph") or {}
        if not isinstance(sub.get("nodes"), list) or not isinstance(sub.get("edges"), list):
            emit("error", f"{tag}.subgraph.nodes/edges must be arrays")
        else:
            for eid in sub["nodes"]:
                if entity_ids and eid not in entity_ids:
                    emit("error", f"{tag}.subgraph references unknown entity {eid!r}")
            for rid in sub["edges"]:
                if relation_ids and rid not in relation_ids:
                    emit("error", f"{tag}.subgraph references unknown relation {rid!r}")
        for eid in q.get("matched_entities") or []:
            if entity_ids and eid not in entity_ids:
                emit("error", f"{tag}.matched_entities references unknown entity {eid!r}")
        for rid in q.get("matched_relations") or []:
            if relation_ids and rid not in relation_ids:
                emit("error", f"{tag}.matched_relations references unknown relation {rid!r}")
        if args.require_executed_queries:
            execution = q.get("execution") or {}
            if execution.get("engine") != "query_kg.py/1.0":
                emit("error", f"{tag}.execution.engine must be query_kg.py/1.0")
            if execution.get("status") not in EXECUTION_STATUS_VOCAB:
                emit("error", f"{tag}.execution.status must be matched|empty|ambiguous")
        for u_idx, undetermined in enumerate(q.get("undetermined") or []):
            if undetermined.get("type") not in QUERY_UNDET_VOCAB:
                emit("error", f"{tag}.undetermined[{u_idx}].type is invalid")
            if not undetermined.get("detail"):
                emit("error", f"{tag}.undetermined[{u_idx}].detail is empty")
        evs = q.get("evidence")
        if not isinstance(evs, list):
            emit("error", f"{tag}.evidence must be an array")
            evs = []
        elif not evs and (q.get("matched_entities") or q.get("matched_relations")):
            emit("warning", f"{tag}.evidence is empty but query has matched entities/relations")
        for e_idx, ev in enumerate(evs):
            _check_evidence_like(emit, ev, f"{tag}.evidence[{e_idx}]", source_ids, papers, require_strength=False)

    # Uncertainty
    uncertainty = data.get("uncertainty")
    if not isinstance(uncertainty, list):
        emit("error", "uncertainty must be an array")
        uncertainty = []
    for idx, u in enumerate(uncertainty):
        if u.get("type") not in UNCERTAINTY_TYPE_VOCAB:
            emit("error", f"uncertainty[{idx}].type not in controlled vocabulary")
        if not u.get("detail"):
            emit("error", f"uncertainty[{idx}].detail is empty")

    # graph_export
    ge = data.get("graph_export") or {}
    if ge.get("format") != "json":
        emit("error", "graph_export.format must be 'json'")
    if not ge.get("file"):
        emit("error", "graph_export.file is empty")
    if ge.get("node_count") != len(entities):
        emit("error", f"graph_export.node_count {ge.get('node_count')} != len(entities) {len(entities)}")
    if ge.get("edge_count") != len(relations):
        emit("error", f"graph_export.edge_count {ge.get('edge_count')} != len(relations) {len(relations)}")

    # Optional standalone graph cross-check: detect stale or hand-edited exports.
    if args.graph is not None:
        try:
            graph = load_json(args.graph)
            expected_nodes = [
                {
                    "id": entity.get("id"), "label": entity.get("label"),
                    "type": entity.get("type"),
                    "aliases": [alias.get("text") for alias in entity.get("aliases") or []],
                    "mentions": entity.get("mentions") or [],
                }
                for entity in entities
            ]
            expected_edges = [
                {
                    "id": relation.get("id"), "source": relation.get("source"),
                    "target": relation.get("target"),
                    "relation_type": relation.get("relation_type"),
                    "scope": relation.get("scope"),
                    "evidence": relation.get("evidence") or [],
                }
                for relation in relations
            ]
            if graph.get("schema_version") != data.get("schema_version"):
                emit("error", "graph.json schema_version differs from result.json")
            if graph.get("case_id") != data.get("case_id"):
                emit("error", "graph.json case_id differs from result.json")
            if graph.get("nodes") != expected_nodes:
                emit("error", "graph.json nodes differ from result entities")
            if graph.get("edges") != expected_edges:
                emit("error", "graph.json edges differ from result relations")
            if ge.get("file") != args.graph.name:
                emit("error", f"graph_export.file {ge.get('file')!r} does not match {args.graph.name!r}")
        except Exception as exc:  # noqa: BLE001
            emit("error", f"cannot validate graph.json: {exc}")

    summary = f"checked {len(entities)} entities, {len(relations)} relations, {len(queries)} queries; {len(errors)} error(s), {len(warnings)} warning(s)"
    lines.append(summary)
    print(summary)
    for m in lines[:-1]:
        print(m)
    return _finish(args.report, lines, 1 if errors else 0)


def _check_evidence_like(emit, obj, tag, source_ids, papers, require_strength):
    if not isinstance(obj, dict):
        emit("error", f"{tag} is not an object")
        return
    if not obj.get("source_id"):
        emit("error", f"{tag}.source_id is empty")
    elif source_ids and obj["source_id"] not in source_ids:
        emit("error", f"{tag}.source_id {obj['source_id']!r} not in corpus source_ids")
    if not obj.get("quote"):
        emit("error", f"{tag}.quote is empty")
    if require_strength and obj.get("evidence_strength") not in STRENGTH_VOCAB:
        emit("error", f"{tag}.evidence_strength must be direct|indirect|context")
    # Verbatim match, preferring the exact cited paragraph over whole-paper text.
    sid = obj.get("source_id")
    pid = obj.get("paragraph_id")
    quote = obj.get("quote") or ""
    qn = normalize(quote)
    if not qn:
        return
    if PARAGRAPHS and pid is not None:
        key = (sid, str(pid))
        if key not in PARAGRAPHS:
            emit("error", f"{tag}.paragraph_id {pid!r} is absent from the paragraph index for {sid}")
        elif qn not in normalize(PARAGRAPHS[key]):
            emit("error", f"{tag}.quote is not a verbatim substring of paragraph {sid}:{pid}")
    elif PARAGRAPH_TEXT_BY_SOURCE and sid in PARAGRAPH_TEXT_BY_SOURCE:
        if qn not in PARAGRAPH_TEXT_BY_SOURCE[sid]:
            emit("error", f"{tag}.quote is not a verbatim substring of paper {sid}")
    elif papers and sid in papers:
        if qn not in papers[sid]:
            emit("error", f"{tag}.quote is not a verbatim substring of paper {sid}")


def _finish(report, lines, code):
    if report is not None:
        report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
