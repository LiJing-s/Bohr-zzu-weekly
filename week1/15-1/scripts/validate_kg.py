#!/usr/bin/env python3
"""Validate a literature-kg-builder result.json (and optionally graph.json).

Checks (no third-party dependencies, Python 3.8+):
  1. Structure: required fields, enum values, identifier format/uniqueness.
  2. Reference integrity: every relation source/target exists in entities.
  3. Evidence verbatim match: every evidence.quote (and alias/mention quote)
     must occur as a substring of the corresponding paper text when --papers
     is given (whitespace-normalized).
  4. Query count >= 3 and graph_export counts match.

Usage:
  python3 validate_kg.py --result /app/output/result.json \
      [--papers /app/work/papers_dir] [--report report.txt]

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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True, type=Path)
    ap.add_argument("--papers", type=Path, default=None)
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

    papers = {}
    if args.papers is not None:
        try:
            papers = load_papers(args.papers)
        except Exception as e:  # noqa: BLE001
            emit("error", f"cannot read papers: {e}")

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
        for m_idx, m in enumerate(ent.get("mentions") or []):
            mtag = f"{tag}.mentions[{m_idx}]"
            if m.get("statement_type") not in STATEMENT_VOCAB:
                emit("error", f"{mtag}.statement_type must be self_stated or paraphrased")
            _check_evidence_like(emit, m, mtag, source_ids, papers, require_strength=False)
        for a_idx, a in enumerate(ent.get("aliases") or []):
            _check_evidence_like(emit, a, f"{tag}.aliases[{a_idx}]", source_ids, papers, require_strength=False)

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
        if al.get("decision") == "merged" and al.get("canonical_id"):
            if entity_ids and al["canonical_id"] not in entity_ids:
                emit("error", f"{tag}.canonical_id {al['canonical_id']!r} unknown")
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
    # Verbatim match
    sid = obj.get("source_id")
    quote = obj.get("quote") or ""
    if papers and sid in papers and quote:
        qn = normalize(quote)
        if qn and qn not in papers[sid]:
            emit("error", f"{tag}.quote is not a verbatim substring of paper {sid}")


def _finish(report, lines, code):
    if report is not None:
        report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
