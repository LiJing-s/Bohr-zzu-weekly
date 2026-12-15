#!/usr/bin/env python3
"""Deterministic, standard-library core for source-bound biological diagrams."""
from __future__ import annotations

import copy
import hashlib
import html
import json
import math
import re
import shutil
import struct
import subprocess
import tempfile
import textwrap
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

TOOL_VERSION = "2.1.0"
ROOT = Path(__file__).resolve().parents[1]
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
ENTITY_TYPES = {"gene", "protein", "complex", "family", "cell_type", "compartment", "process", "ligand", "rna", "other"}
RELATION_TYPES = {"activation", "inhibition", "binding", "association", "phosphorylation", "ubiquitination", "recruitment", "transport", "translocation", "expression", "modification", "unknown"}
DIRECTED_TYPES = RELATION_TYPES - {"binding", "association", "unknown"}
CHECKS = {"pass", "warn", "fail"}
CONFIDENCE = {"low", "medium", "high"}
SVG_NS = "http://www.w3.org/2000/svg"


def load_json(path):
    path = Path(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def file_sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def esc(value):
    return html.escape(str(value), quote=True)


def case_id(case):
    return case.get("case_id") or case.get("id") or ""


def palette():
    return load_json(ROOT / "assets" / "palette.json")


def _schema_issues(kind, document):
    """Optional JSON Schema validation; internal scientific checks are always run."""
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return []
    schema_name = {"entities": "entities", "relations": "relations", "source_map": "source_map", "layout": "layout"}[kind]
    schema = load_json(ROOT / "schemas" / f"{schema_name}.schema.json")
    validator = jsonschema.Draft202012Validator(schema)
    issues = []
    for error in sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path)):
        location = "/".join(str(x) for x in error.absolute_path) or "root"
        issues.append(("fail", "SCHEMA_INVALID", f"{kind}/{location}: {error.message}", location))
    return issues


def _bands(layout):
    canvas = layout.get("canvas", {})
    width = float(canvas.get("width", 1200))
    height = float(canvas.get("height", 800))
    top = 94.0
    legend_h = 170.0
    available = max(120.0, height - top - legend_h)
    comps = layout.get("compartments", [])
    membrane_count = sum(1 for c in comps if c.get("kind") == "membrane" or c.get("id") == "membrane")
    membrane_h = 74.0 if membrane_count else 0.0
    other_count = max(1, len(comps) - membrane_count)
    other_h = max(70.0, (available - membrane_h * membrane_count) / other_count)
    result = []
    y = top
    for comp in comps:
        is_membrane = comp.get("kind") == "membrane" or comp.get("id") == "membrane"
        h = membrane_h if is_membrane else other_h
        result.append({"id": comp.get("id"), "label": comp.get("label", comp.get("id")), "kind": comp.get("kind", "other"), "x": 45.0, "y": y, "width": width - 90.0, "height": h})
        y += h
    return result


def _topology_ranks(group, relations):
    """Longest-path ranks within one compartment; marked feedback is routed separately."""
    node_ids = {entity["id"] for entity in group}
    adjacency = defaultdict(list)
    indegree = {eid: 0 for eid in node_ids}
    for relation in relations:
        if not isinstance(relation, dict) or relation.get("direction") != "directed" or relation.get("feedback"):
            continue
        source, target = relation.get("source"), relation.get("target")
        if source in node_ids and target in node_ids and source != target:
            adjacency[source].append(target)
            indegree[target] += 1
    ranks = {eid: 0 for eid in node_ids}
    ready = sorted(eid for eid, degree in indegree.items() if degree == 0)
    visited = set()
    while ready:
        node = ready.pop(0)
        visited.add(node)
        for target in sorted(adjacency[node]):
            ranks[target] = max(ranks[target], ranks[node] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort()
    # Audit rejects unmarked cycles. This is a defensive deterministic fallback.
    for eid in sorted(node_ids - visited):
        ranks[eid] = max(ranks.values(), default=0) + 1
    return ranks


def _node_size_ceiling(layout, group=None):
    ceiling = 1.0
    for encoding in layout.get("visual_encodings", []) or []:
        if isinstance(encoding, dict) and encoding.get("channel") == "node_size":
            if group is not None and not any(_measurement(entity, encoding.get("measurement_field")) for entity in group):
                continue
            values = [float(x) for x in encoding.get("range", []) if isinstance(x, (int, float)) and not isinstance(x, bool)]
            if values:
                ceiling = max(ceiling, max(values))
    return ceiling


def _topology_plan(group, relations, band, layout):
    ranks = _topology_ranks(group, relations)
    scale = _node_size_ceiling(layout, group)
    max_fit = max(1, int(band["width"] // (190 * scale)))
    is_membrane = band.get("kind") == "membrane" or band.get("id") == "membrane"
    dense_reason = None
    if is_membrane and len(group) > max_fit:
        dense_reason = f"membrane has {len(group)} nodes but only {max_fit} fit without overlap at the selected scale"
    if is_membrane and 62 * scale + 12 > band["height"]:
        dense_reason = (dense_reason + "; " if dense_reason else "") + f"scaled membrane nodes need {62 * scale + 12:.0f}px vertically but only {band['height']:.0f}px are available"
    grouped = defaultdict(list)
    for entity in group:
        grouped[0 if is_membrane else ranks[entity["id"]]].append(entity)
    rows = []
    for rank in sorted(grouped):
        ordered = sorted(grouped[rank], key=lambda e: e["id"])
        for start in range(0, len(ordered), max_fit):
            rows.append({"rank": rank, "entities": ordered[start:start + max_fit]})
    required_height = band["height"] if is_membrane else max(70.0, 56 + len(rows) * 88 * scale)
    return {"ranks": ranks, "rows": rows, "max_fit": max_fit, "node_size_ceiling": scale, "required_height": required_height, "dense_reason": dense_reason}


def _refresh_audit(audit):
    counts = Counter(issue["severity"] for issue in audit["issues"])
    audit["summary"]["pass"] = counts["pass"]
    audit["summary"]["warn"] = counts["warn"]
    audit["summary"]["fail"] = counts["fail"]
    audit["status"] = "fail" if counts["fail"] else "warn" if counts["warn"] else "pass"


def _geometry_gate(nodes, bands, audit):
    band_by_id = {band["id"]: band for band in bands}
    bounds = {}
    for eid, node in nodes.items():
        band = band_by_id[node["compartment"]]
        left, right = node["x"] - node["width"] / 2, node["x"] + node["width"] / 2
        top, bottom = node["y"] - node["height"] / 2, node["y"] + node["height"] / 2
        if node["entity"].get("state"):
            bottom += 15
        bounds[eid] = (left, top, right, bottom)
        if left < band["x"] or right > band["x"] + band["width"] or top < band["y"] or bottom > band["y"] + band["height"]:
            audit["issues"].append({"severity": "fail", "code": "NODE_OUTSIDE_COMPARTMENT", "message": f"Scaled/custom geometry for {eid} crosses its declared compartment boundary.", "element_id": eid})
    ordered = [nodes[eid] for eid in sorted(nodes)]
    for index, left in enumerate(ordered):
        for right in ordered[index + 1:]:
            ll, lt, lr, lb = bounds[left["entity_id"]]
            rl, rt, rr, rb = bounds[right["entity_id"]]
            overlap_x = min(lr, rr) - max(ll, rl)
            overlap_y = min(lb, rb) - max(lt, rt)
            if overlap_x > 0.5 and overlap_y > 0.5:
                audit["issues"].append({"severity": "fail", "code": "NODE_OVERLAP", "message": f"Nodes {left['entity_id']} and {right['entity_id']} overlap by {overlap_x:.1f}×{overlap_y:.1f} px; increase spacing/canvas or split a panel.", "element_id": left["entity_id"]})
    _refresh_audit(audit)


def audit_bundle(case, entities_doc, relations_doc, source_map, layout):
    issues = []

    def add(severity, code, message, element_id=None):
        issues.append({"severity": severity, "code": code, "message": message, "element_id": element_id})

    cid = case_id(case)
    if not cid:
        add("fail", "CASE_ID_MISSING", "The actual case has no case_id or id.")
    for kind, doc in (("entities", entities_doc), ("relations", relations_doc), ("source_map", source_map), ("layout", layout)):
        for severity, code, message, element in _schema_issues(kind, doc):
            add(severity, code, message, element)
        if doc.get("case_id") != cid:
            add("fail", "CASE_ID_MISMATCH", f"{kind}.case_id does not match the actual case_id {cid!r}.", kind)

    entities = entities_doc.get("entities", [])
    relations = relations_doc.get("relations", [])
    if not isinstance(entities, list) or not entities:
        add("fail", "ENTITIES_EMPTY", "At least one evidenced entity is required.")
        entities = []
    if not isinstance(relations, list):
        add("fail", "RELATIONS_INVALID", "relations must be an array.")
        relations = []

    comps = layout.get("compartments", []) if isinstance(layout.get("compartments", []), list) else []
    comp_ids = [c.get("id") for c in comps if isinstance(c, dict)]
    if not comps:
        add("fail", "COMPARTMENTS_MISSING", "layout.compartments must define the semantic drawing regions.")
    for comp in comp_ids:
        if comp_ids.count(comp) != 1:
            add("fail", "COMPARTMENT_DUPLICATE", f"Compartment {comp!r} is declared more than once.", comp)
    comp_set = set(comp_ids)

    entity_map = {}
    typed_names = defaultdict(list)
    measurement_fields = {}
    for index, entity in enumerate(entities):
        if not isinstance(entity, dict):
            add("fail", "ENTITY_INVALID", f"Entity index {index} is not an object.")
            continue
        eid = entity.get("id", f"entity[{index}]")
        if not isinstance(eid, str) or not ID_RE.match(eid):
            add("fail", "ENTITY_ID_INVALID", f"Invalid stable entity ID {eid!r}; use letters, digits, _ and -.", eid)
        if eid in entity_map:
            add("fail", "ENTITY_DUPLICATE", f"Duplicate entity ID {eid!r}.", eid)
        else:
            entity_map[eid] = entity
        for field in ("name", "source_name", "species", "compartment"):
            if not isinstance(entity.get(field), str) or not entity.get(field).strip():
                add("fail", "ENTITY_FIELD_MISSING", f"Entity {eid} needs nonempty {field}.", eid)
        etype = entity.get("entity_type")
        if etype not in ENTITY_TYPES:
            add("fail", "ENTITY_TYPE_INVALID", f"Entity {eid} has unsupported type {etype!r}.", eid)
        if entity.get("compartment") not in comp_set:
            add("fail", "ENTITY_COMPARTMENT_UNKNOWN", f"Entity {eid} refers to undeclared compartment {entity.get('compartment')!r}.", eid)
        if bool(entity.get("membrane_spanning")) and entity.get("compartment") != "membrane":
            add("fail", "MEMBRANE_ENTITY_MISPLACED", f"Transmembrane entity {eid} must use the membrane compartment, not {entity.get('compartment')!r}.", eid)
        if entity.get("compartment") == "membrane" and etype not in {"protein", "complex", "family", "other"}:
            add("fail", "MEMBRANE_TYPE_INVALID", f"Membrane entity {eid} has incompatible type {etype!r}.", eid)
        if entity.get("state") and not entity.get("state_of"):
            add("fail", "STATE_PARENT_MISSING", f"State entity {eid} must identify its unmodified/canonical entity with state_of.", eid)
        if entity.get("state_of") == eid:
            add("fail", "STATE_PARENT_SELF", f"State entity {eid} cannot be its own state_of parent.", eid)
        if entity.get("state_of") and not entity.get("state"):
            add("warn", "STATE_LABEL_MISSING", f"Entity {eid} has state_of but no concise state label.", eid)
        external_ids = entity.get("external_ids", [])
        if not isinstance(external_ids, list):
            add("fail", "EXTERNAL_IDS_INVALID", f"Entity {eid} external_ids must be an array.", eid)
            external_ids = []
        seen_external = set()
        for external in external_ids:
            if not isinstance(external, dict) or not external.get("authority") or not external.get("id"):
                add("fail", "EXTERNAL_ID_INCOMPLETE", f"Entity {eid} external IDs need authority and id.", eid)
                continue
            key = (external["authority"], external["id"])
            if key in seen_external:
                add("fail", "EXTERNAL_ID_DUPLICATE", f"Entity {eid} repeats external ID {key}.", eid)
            seen_external.add(key)
            if not external.get("version"):
                add("warn", "AUTHORITY_VERSION_MISSING", f"Entity {eid} external ID {key} has no authority version/release.", eid)
        if etype == "compartment" and entity.get("compartment") in {"membrane", "cytoplasm", "nucleus", "extracellular"}:
            add("warn", "COMPARTMENT_AS_ENTITY", f"Entity {eid} is a compartment; ensure it is not confused with a cell type or molecular state.", eid)
        typed_names[(entity.get("name"), entity.get("species"))].append(entity)
        fields = set()
        measurements = entity.get("measurements", [])
        if not isinstance(measurements, list):
            add("fail", "MEASUREMENTS_INVALID", f"Entity {eid} measurements must be an array.", eid)
            measurements = []
        for measurement in measurements:
            if not isinstance(measurement, dict):
                add("fail", "MEASUREMENT_INVALID", f"Entity {eid} has a non-object measurement.", eid)
                continue
            field = measurement.get("field")
            fields.add(field)
            if not field or "value" not in measurement:
                add("fail", "MEASUREMENT_INCOMPLETE", f"Entity {eid} measurement needs field and value.", eid)
            if not measurement.get("source_ids"):
                add("fail", "UNSOURCED_MEASUREMENT", f"Entity {eid} measurement {field!r} is forbidden without source_ids.", eid)
        measurement_fields[eid] = fields

    for (name, species), group in typed_names.items():
        if len(group) < 2:
            continue
        types = {e.get("entity_type") for e in group}
        states = {e.get("state") for e in group}
        if name and len(types) > 1:
            add("fail", "ENTITY_IDENTITY_AMBIGUOUS", f"Name/species {name!r}/{species!r} spans types {sorted(types)}; resolve gene/protein/complex/family ambiguity.", group[0].get("id"))
        elif len(group) > 1 and (len(states) < len(group) or None in states):
            add("fail", "ENTITY_STATE_AMBIGUOUS", f"Repeated entity name {name!r} needs distinct explicit state labels for each state node.", group[0].get("id"))

    relation_map = {}
    for index, relation in enumerate(relations):
        if not isinstance(relation, dict):
            add("fail", "RELATION_INVALID", f"Relation index {index} is not an object.")
            continue
        rid = relation.get("id", f"relation[{index}]")
        if not isinstance(rid, str) or not ID_RE.match(rid):
            add("fail", "RELATION_ID_INVALID", f"Invalid relation ID {rid!r}.", rid)
        if rid in relation_map:
            add("fail", "RELATION_DUPLICATE", f"Duplicate relation ID {rid!r}.", rid)
        relation_map[rid] = relation
        source, target = relation.get("source"), relation.get("target")
        if source not in entity_map or target not in entity_map:
            add("fail", "RELATION_ENDPOINT_MISSING", f"Relation {rid} endpoints must both exist: {source!r} -> {target!r}.", rid)
            continue
        if source == target and not relation.get("self_interaction"):
            add("fail", "SELF_INTERACTION_UNEXPLAINED", f"Self relation {rid} requires explicit self_interaction: true.", rid)
        rtype = relation.get("type")
        direction = relation.get("direction")
        if rtype not in RELATION_TYPES:
            add("fail", "RELATION_TYPE_INVALID", f"Relation {rid} has unsupported type {rtype!r}.", rid)
            continue
        if rtype in DIRECTED_TYPES and direction != "directed":
            add("fail", "DIRECTION_SEMANTICS", f"{rtype} relation {rid} must be directed; it cannot silently become binding/unknown.", rid)
        if rtype in {"binding", "association"} and direction != "undirected":
            add("fail", "BINDING_DIRECTION", f"{rtype} relation {rid} must be undirected; use activation/recruitment if the source states directed regulation.", rid)
        if rtype == "unknown" and (direction != "uncertain" or relation.get("confidence") != "low"):
            add("fail", "UNKNOWN_NOT_FLAGGED", f"Unknown relation {rid} requires direction=uncertain and confidence=low.", rid)
        if direction == "uncertain" and rtype != "unknown":
            add("fail", "UNCERTAIN_TYPED_EDGE", f"Relation {rid} has uncertain direction but a specific type; use type=unknown.", rid)
        if relation.get("feedback") and direction != "directed":
            add("fail", "FEEDBACK_NOT_DIRECTED", f"Feedback relation {rid} must be a directed regulatory relation, not binding/unknown.", rid)
        target_type = entity_map[target].get("entity_type")
        if rtype in {"phosphorylation", "ubiquitination"} and target_type in {"gene", "cell_type", "compartment", "process"}:
            add("fail", "RELATION_ENTITY_INCOMPATIBLE", f"{rtype} relation {rid} cannot target {target_type} {target}; use the actual protein/complex/metabolite state supported by evidence.", rid)
        if rtype == "expression" and target_type in {"cell_type", "compartment", "process"}:
            add("fail", "RELATION_ENTITY_INCOMPATIBLE", f"Expression relation {rid} cannot target {target_type} {target}; model the expressed gene/RNA/protein state explicitly.", rid)
        if relation.get("evidence") not in {"direct", "indirect", "inferred", "unknown"}:
            add("fail", "EVIDENCE_INVALID", f"Relation {rid} has invalid evidence {relation.get('evidence')!r}.", rid)
        if relation.get("confidence") not in CONFIDENCE:
            add("fail", "CONFIDENCE_INVALID", f"Relation {rid} needs qualitative confidence low/medium/high, not an invented number.", rid)
        if relation.get("evidence") in {"unknown", "inferred"}:
            add("warn", "EVIDENCE_LIMITATION", f"Relation {rid} is {relation.get('evidence')}; retain this limitation in result uncertainty.", rid)
        if rtype in {"transport", "translocation"}:
            start, end = relation.get("from_compartment"), relation.get("to_compartment")
            if not start or not end or start == end:
                add("fail", "TRANSPORT_COMPARTMENTS", f"Transport relation {rid} requires distinct from_compartment and to_compartment.", rid)
            else:
                if start != entity_map[source].get("compartment"):
                    add("fail", "TRANSPORT_SOURCE_MISMATCH", f"Transport {rid} start compartment does not match source entity {source}.", rid)
                if end != entity_map[target].get("compartment"):
                    add("fail", "TRANSPORT_TARGET_MISMATCH", f"Transport {rid} end compartment does not match target entity {target}; use an explicit target state node.", rid)

    # A hidden unmarked directed cycle would be silently broken by layout.
    adjacency = defaultdict(list)
    for relation in relations:
        if isinstance(relation, dict) and relation.get("direction") == "directed" and relation.get("source") in entity_map and relation.get("target") in entity_map:
            adjacency[relation["source"]].append((relation["target"], relation["id"]))
    state, stack, cycle_signatures = {}, [], set()

    def visit(node):
        state[node] = 1
        stack.append(node)
        for target, rid in adjacency[node]:
            if state.get(target, 0) == 0:
                visit(target)
            elif state.get(target) == 1:
                path = stack[stack.index(target):] + [target]
                edge_ids = []
                for left, right in zip(path, path[1:]):
                    candidates = [relation_map[eid] for tgt, eid in adjacency[left] if tgt == right]
                    edge_ids.extend(candidates)
                signature = tuple(sorted({e["id"] for e in edge_ids}))
                if signature not in cycle_signatures and not any(e.get("feedback") for e in edge_ids):
                    cycle_signatures.add(signature)
                    add("fail", "FEEDBACK_UNMARKED", f"Directed cycle involves {', '.join(signature)}; mark a source-supported feedback edge rather than hiding the cycle.", signature[0] if signature else None)
        stack.pop()
        state[node] = 2

    for node in list(adjacency):
        if not state.get(node):
            visit(node)

    sources = source_map.get("sources", []) if isinstance(source_map.get("sources", []), list) else []
    source_registry = {}
    for source in sources:
        if not isinstance(source, dict):
            add("fail", "SOURCE_INVALID", "Source registry entries must be objects.")
            continue
        sid = source.get("source_id")
        if not sid or sid in source_registry:
            add("fail", "SOURCE_ID_INVALID", f"Missing or duplicate source_id {sid!r}.", sid)
        source_registry[sid] = source
        for field in ("file", "kind", "version", "locator"):
            if source.get(field) in (None, "", [], {}):
                add("fail", "SOURCE_PROVENANCE_INCOMPLETE", f"Source {sid} needs real {field}.", sid)
        if source.get("kind") != "authority" and not source.get("quote"):
            add("warn", "SOURCE_QUOTE_MISSING", f"Primary source {sid} has no evidence excerpt; retain a short exact excerpt when available.", sid)
        if source.get("kind") != "authority":
            digest = source.get("sha256")
            if not digest:
                add("warn", "SOURCE_HASH_MISSING", f"Primary source {sid} lacks its actual input SHA-256; generate it with the inventory command.", sid)
            elif not re.match(r"^[0-9a-f]{64}$", str(digest)):
                add("fail", "SOURCE_HASH_INVALID", f"Primary source {sid} has invalid SHA-256 syntax.", sid)
            size = source.get("bytes")
            if size is None:
                add("warn", "SOURCE_BYTES_MISSING", f"Primary source {sid} lacks its actual byte count; generate it with the inventory command.", sid)
            elif not isinstance(size, int) or isinstance(size, bool) or size < 0:
                add("fail", "SOURCE_BYTES_INVALID", f"Primary source {sid} has invalid byte count.", sid)

    map_entries = source_map.get("elements", []) if isinstance(source_map.get("elements", []), list) else []
    mapped = {}
    map_counts = Counter()
    for entry in map_entries:
        if not isinstance(entry, dict):
            add("fail", "SOURCE_MAP_ENTRY_INVALID", "Source map element entries must be objects.")
            continue
        key = (entry.get("kind"), entry.get("element_id"))
        if key in mapped:
            add("fail", "SOURCE_MAP_DUPLICATE", f"Duplicate source map entry {key}.", entry.get("element_id"))
        mapped[key] = entry
        check = entry.get("check")
        map_counts[check] += 1
        if check not in CHECKS or entry.get("confidence") not in CONFIDENCE:
            add("fail", "SOURCE_MAP_CHECK_INVALID", f"Element {entry.get('element_id')} needs valid check and qualitative confidence.", entry.get("element_id"))
        if check == "fail":
            add("fail", "SOURCE_MARKED_FAIL", f"Source map marks {entry.get('element_id')} as failed: {entry.get('note', '')}", entry.get("element_id"))
        elif check == "warn":
            add("warn", "SOURCE_MARKED_WARN", f"Source map warns {entry.get('element_id')}: {entry.get('note', '')}", entry.get("element_id"))
        if not entry.get("source_ids"):
            add("fail", "SOURCE_LINK_MISSING", f"Source map element {entry.get('element_id')} has no source IDs.", entry.get("element_id"))
        for sid in entry.get("source_ids", []):
            if sid not in source_registry:
                add("fail", "SOURCE_ID_UNKNOWN", f"Element {entry.get('element_id')} refers to unknown source {sid!r}.", entry.get("element_id"))

    def require_map(kind, element_id):
        if (kind, element_id) not in mapped:
            add("fail", "SOURCE_MAP_COVERAGE", f"No source_map entry for {kind} {element_id}.", element_id)

    for eid in entity_map:
        require_map("entity", eid)
    for rid in relation_map:
        require_map("relation", rid)
    expected_keys = {("entity", x) for x in entity_map} | {("relation", x) for x in relation_map}

    # Sourced visual encoding is checked against both measurements and the legend map.
    encodings = layout.get("visual_encodings", []) if isinstance(layout.get("visual_encodings", []), list) else []
    channels = set()
    for encoding in encodings:
        if not isinstance(encoding, dict):
            add("fail", "ENCODING_INVALID", "visual_encodings entries must be objects.")
            continue
        enc_id = encoding.get("id")
        require_map("legend", enc_id)
        expected_keys.add(("legend", enc_id))
        channel = encoding.get("channel")
        if channel not in {"fill", "stroke_width", "node_size"} or encoding.get("scale") != "linear":
            add("fail", "ENCODING_UNSUPPORTED", f"Encoding {enc_id} has unsupported channel/scale; use a supported rule without faking it.", enc_id)
        if channel in channels:
            add("fail", "ENCODING_CHANNEL_DUPLICATE", f"Only one rule per visual channel is deterministic; duplicate {channel}.", enc_id)
        channels.add(channel)
        domain, value_range = encoding.get("domain", []), encoding.get("range", [])
        if len(domain) != 2 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in domain) or domain[0] >= domain[1]:
            add("fail", "ENCODING_DOMAIN", f"Encoding {enc_id} needs an increasing numeric two-value domain.", enc_id)
        if len(value_range) != 2:
            add("fail", "ENCODING_RANGE", f"Encoding {enc_id} needs a two-value range.", enc_id)
        if channel == "fill" and (len(value_range) != 2 or not all(re.match(r"^#[0-9A-Fa-f]{6}$", str(x)) for x in value_range)):
            add("fail", "ENCODING_COLOR_RANGE", f"Fill encoding {enc_id} needs two #RRGGBB colors.", enc_id)
        if channel in {"stroke_width", "node_size"} and (len(value_range) != 2 or not all(isinstance(x, (int, float)) and x > 0 for x in value_range)):
            add("fail", "ENCODING_NUMERIC_RANGE", f"Encoding {enc_id} needs positive numeric range values.", enc_id)
        for sid in encoding.get("source_ids", []):
            if sid not in source_registry:
                add("fail", "SOURCE_ID_UNKNOWN", f"Encoding {enc_id} refers to unknown source {sid!r}.", enc_id)
        field = encoding.get("measurement_field")
        for eid, entity in entity_map.items():
            values = [m for m in entity.get("measurements", []) if isinstance(m, dict) and m.get("field") == field]
            if len(values) > 1:
                add("fail", "MEASUREMENT_DUPLICATE", f"Entity {eid} has duplicate field {field!r}; encoding is ambiguous.", eid)
            for measurement in values:
                value = measurement.get("value")
                if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
                    add("fail", "ENCODING_NOT_NUMERIC", f"Entity {eid} field {field!r} is not finite numeric data.", eid)
                elif len(domain) == 2 and all(isinstance(x, (int, float)) for x in domain) and not domain[0] <= value <= domain[1]:
                    add("fail", "ENCODING_OUT_OF_DOMAIN", f"Entity {eid} value {value} for {field!r} lies outside legend domain {domain}; fix the domain rather than clipping silently.", eid)

    for key in sorted(set(mapped) - expected_keys):
        add("warn", "SOURCE_MAP_EXTRA", f"Source map entry {key} does not correspond to a current entity/relation/encoding.", key[1])

    nodes = layout.get("nodes", []) if isinstance(layout.get("nodes", []), list) else []
    if len({n.get("entity_id") for n in nodes if isinstance(n, dict)}) != len(nodes):
        add("fail", "LAYOUT_NODE_DUPLICATE", "layout.nodes contains duplicate entity_id entries.")
    for node in nodes:
        if not isinstance(node, dict) or node.get("entity_id") not in entity_map:
            add("fail", "LAYOUT_ENTITY_UNKNOWN", f"Layout node {node} does not match a current entity.")
    bands = _bands(layout)
    band_by_id = {b["id"]: b for b in bands}
    entities_by_compartment = defaultdict(list)
    for entity in entity_map.values():
        entities_by_compartment[entity.get("compartment")].append(entity)
    for comp in comps:
        if not isinstance(comp, dict) or comp.get("id") not in band_by_id:
            continue
        group = entities_by_compartment.get(comp.get("id"), [])
        band = band_by_id[comp["id"]]
        plan = _topology_plan(group, relations, band, layout)
        if plan["dense_reason"]:
            add("fail", "LAYOUT_DENSE", f"Compartment {comp.get('id')}: {plan['dense_reason']}.", comp.get("id"))
        if plan["required_height"] > band["height"] + 0.5:
            deficit = math.ceil(plan["required_height"] - band["height"])
            add("fail", "LAYOUT_DENSE", f"Compartment {comp.get('id')} needs about {plan['required_height']:.0f}px for {len(plan['rows'])} topology rows at the selected scale, but has {band['height']:.0f}px. Increase canvas height by at least {deficit}px or split a meaningful panel; do not overlap nodes.", comp.get("id"))
    for node in nodes:
        if not isinstance(node, dict) or node.get("entity_id") not in entity_map or "x" not in node or "y" not in node:
            continue
        entity = entity_map[node["entity_id"]]
        band = band_by_id.get(entity.get("compartment"), {"x": 0, "y": 0, "width": 0, "height": 0})
        if not (band["x"] <= float(node["x"]) <= band["x"] + band["width"] and band["y"] <= float(node["y"]) <= band["y"] + band["height"]):
            add("fail", "CUSTOM_POSITION_COMPARTMENT", f"Custom position for {node['entity_id']} lies outside its declared compartment {entity.get('compartment')}.", node["entity_id"])

    issue_counts = Counter(issue["severity"] for issue in issues)
    overall = "fail" if issue_counts["fail"] else "warn" if issue_counts["warn"] else "pass"
    return {
        "schema_version": "sourcebound-audit/v1",
        "tool_version": TOOL_VERSION,
        "case_id": cid,
        "status": overall,
        "summary": {
            "pass": issue_counts["pass"], "warn": issue_counts["warn"], "fail": issue_counts["fail"],
            "entities": len(entity_map), "relations": len(relation_map),
            "source_map": {key: map_counts.get(key, 0) for key in ("pass", "warn", "fail")},
            "source_coverage_expected": len(expected_keys), "source_coverage_actual": len(expected_keys & set(mapped)),
        },
        "issues": issues,
    }


def _measurement(entity, field):
    for measurement in entity.get("measurements", []):
        if isinstance(measurement, dict) and measurement.get("field") == field:
            return measurement
    return None


def _hex_mix(left, right, fraction):
    a = tuple(int(left[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(right[i:i + 2], 16) for i in (1, 3, 5))
    rgb = tuple(round(x + (y - x) * fraction) for x, y in zip(a, b))
    return "#%02X%02X%02X" % rgb


def _fraction(value, domain):
    return (float(value) - float(domain[0])) / (float(domain[1]) - float(domain[0]))


def _encoding_value(encoding, value):
    f = _fraction(value, encoding["domain"])
    channel, value_range = encoding["channel"], encoding["range"]
    if channel == "fill":
        return _hex_mix(value_range[0], value_range[1], f)
    result = float(value_range[0]) + (float(value_range[1]) - float(value_range[0])) * f
    return round(result, 4)


def _wrap_lines(label, width, font_size):
    count = max(6, int((width - 18) / (font_size * 0.62)))
    lines = textwrap.wrap(str(label), width=count, break_long_words=True, break_on_hyphens=False) or [""]
    if len(lines) > 3:
        lines = lines[:2] + [" ".join(lines[2:])]
    return lines


def _node_geometry(node, legend=False):
    x, y, w, h = node["x"], node["y"], node["width"], node["height"]
    left, top, right, bottom = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    shape, fill, stroke, sw = node["shape"], node["fill"], node["stroke"], node["stroke_width"]
    common = f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"'
    parts = []
    if shape == "hexagon":
        points = f"{left + w * .16},{top} {right - w * .16},{top} {right},{y} {right - w * .16},{bottom} {left + w * .16},{bottom} {left},{y}"
        parts.append(f'<polygon points="{points}" {common}/>')
    elif shape == "ellipse":
        parts.append(f'<ellipse cx="{x}" cy="{y}" rx="{w / 2}" ry="{h / 2}" {common}/>')
    elif shape == "diamond":
        parts.append(f'<polygon points="{x},{top} {right},{y} {x},{bottom} {left},{y}" {common}/>')
    elif shape == "wave":
        parts.append(f'<rect x="{left}" y="{top}" width="{w}" height="{h}" rx="{h / 4}" {common}/>')
        parts.append(f'<path d="M {left + 8} {y} q {w / 8} {-h / 3} {w / 4} 0 t {w / 4} 0 t {w / 4} 0" fill="none" stroke="{stroke}" stroke-width="1.2" opacity="0.65"/>')
    else:
        radius = 4 if shape == "gene" else 2 if shape == "rectangle" else min(14, h / 4)
        parts.append(f'<rect x="{left}" y="{top}" width="{w}" height="{h}" rx="{radius}" {common}/>')
        if shape == "double":
            parts.append(f'<rect x="{left + 5}" y="{top + 5}" width="{w - 10}" height="{h - 10}" rx="{max(1, min(10, (h - 10) / 4))}" fill="none" stroke="{stroke}" stroke-width="1"/>')
    if not legend:
        entity = node["entity"]
        font_size = node["font_size"]
        lines = _wrap_lines(entity["name"], w, font_size)
        line_h = font_size * 1.15
        start_y = y - (len(lines) - 1) * line_h / 2 + font_size * .35
        style = ' font-style="italic"' if entity["entity_type"] == "gene" else ""
        parts.append(f'<text x="{x}" y="{start_y}" text-anchor="middle" font-size="{font_size}"{style}>')
        for index, line in enumerate(lines):
            dy = 0 if index == 0 else line_h
            parts.append(f'<tspan x="{x}" dy="{dy}">{esc(line)}</tspan>')
        parts.append('</text>')
        if entity.get("state"):
            parts.append(f'<text x="{x}" y="{bottom + 14}" text-anchor="middle" font-size="11" fill="#5B6575">{esc(entity["state"])}</text>')
    return "".join(parts)


def _boundary(node, toward_x, toward_y):
    dx, dy = toward_x - node["x"], toward_y - node["y"]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return node["x"], node["y"]
    tx = (node["width"] / 2) / abs(dx) if abs(dx) > 1e-9 else float("inf")
    ty = (node["height"] / 2) / abs(dy) if abs(dy) > 1e-9 else float("inf")
    t = min(tx, ty)
    return node["x"] + dx * t, node["y"] + dy * t


def _marker_defs(relations, styles):
    parts = []
    needed = {r.get("type") for r in relations}
    for rtype in sorted(needed):
        color = styles["relation_types"].get(rtype, styles["relation_types"]["unknown"])["color"]
        if rtype in {"binding", "association", "unknown"}:
            for suffix in ("start", "end"):
                parts.append(f'<marker id="marker-{rtype}-{suffix}" markerWidth="9" markerHeight="9" refX="4.5" refY="4.5" orient="auto"><circle cx="4.5" cy="4.5" r="3.5" fill="#FFFFFF" stroke="{color}" stroke-width="1.2"/></marker>')
        elif rtype == "inhibition":
            parts.append(f'<marker id="marker-{rtype}-end" markerWidth="10" markerHeight="14" refX="2" refY="7" orient="auto"><path d="M2,0 L2,14" stroke="{color}" stroke-width="2.6"/></marker>')
        else:
            parts.append(f'<marker id="marker-{rtype}-end" markerWidth="11" markerHeight="9" refX="10" refY="4.5" orient="auto"><path d="M0,0 L11,4.5 L0,9 Z" fill="{color}"/></marker>')
    return "".join(parts)


def _terminal_svg(rtype, color, start, end, draw_start=None):
    """Explicit vector terminals survive renderers that ignore SVG marker elements."""
    x1, y1 = start
    x2, y2 = end
    if rtype in {"binding", "association", "unknown"}:
        circle_start = draw_start if draw_start is not None else start
        return (
            f'<g class="relation-terminal {esc(rtype)}" fill="#FFFFFF" stroke="{color}" stroke-width="1.4">'
            f'<circle cx="{circle_start[0]:.2f}" cy="{circle_start[1]:.2f}" r="4"/><circle cx="{x2:.2f}" cy="{y2:.2f}" r="4"/></g>'
        )
    angle = math.atan2(y2 - y1, x2 - x1)
    if rtype == "inhibition":
        dx, dy = -math.sin(angle) * 7, math.cos(angle) * 7
        return f'<line class="relation-terminal inhibition" x1="{x2 - dx:.2f}" y1="{y2 - dy:.2f}" x2="{x2 + dx:.2f}" y2="{y2 + dy:.2f}" stroke="{color}" stroke-width="2.7"/>'
    length, half = 12.0, 5.0
    base_x, base_y = x2 - math.cos(angle) * length, y2 - math.sin(angle) * length
    perp_x, perp_y = -math.sin(angle) * half, math.cos(angle) * half
    points = f"{x2:.2f},{y2:.2f} {base_x + perp_x:.2f},{base_y + perp_y:.2f} {base_x - perp_x:.2f},{base_y - perp_y:.2f}"
    return f'<polygon class="relation-terminal {esc(rtype)}" points="{points}" fill="{color}"/>'


def build_render(case, entities_doc, relations_doc, source_map, layout):
    """Audit and return deterministic SVG plus actual resolved layout and legend."""
    audit = audit_bundle(case, entities_doc, relations_doc, source_map, layout)
    if audit["summary"]["fail"]:
        return {"audit": audit, "svg": None, "layout": None, "legend": None}
    styles = palette()
    entities_doc = copy.deepcopy(entities_doc)
    relations_doc = copy.deepcopy(relations_doc)
    layout = copy.deepcopy(layout)
    cid = case_id(case)
    canvas = layout["canvas"]
    width, height = float(canvas["width"]), float(canvas["height"])
    font_family = canvas.get("font_family", "Arial,DejaVu Sans,sans-serif")
    font_size = float(canvas.get("font_size", 16))
    bands = _bands(layout)
    band_by_id = {b["id"]: b for b in bands}
    entity_map = {e["id"]: e for e in entities_doc["entities"]}
    explicit = {n["entity_id"]: n for n in layout.get("nodes", [])}
    by_compartment = defaultdict(list)
    for entity in entities_doc["entities"]:
        by_compartment[entity["compartment"]].append(entity)

    nodes = {}
    for comp in layout["compartments"]:
        group = by_compartment.get(comp["id"], [])
        band = band_by_id[comp["id"]]
        is_membrane = comp.get("kind") == "membrane" or comp["id"] == "membrane"
        plan = _topology_plan(group, relations_doc["relations"], band, layout)
        rows = plan["rows"]
        for row_index, row in enumerate(rows):
            ordered = sorted(row["entities"], key=lambda e: (explicit.get(e["id"], {}).get("order", 10 ** 6), e["id"]))
            columns = len(ordered)
            for col, entity in enumerate(ordered):
                eid = entity["id"]
                default_x = band["x"] + (col + 1) * band["width"] / (columns + 1)
                if is_membrane:
                    default_y = band["y"] + band["height"] / 2
                else:
                    row_step = max(1, band["height"] - 56) / max(1, len(rows))
                    default_y = band["y"] + 42 + (row_index + .5) * row_step
                override = explicit.get(eid, {})
                base_style = styles["entity_types"][entity["entity_type"]]
                node = {
                    "entity_id": eid, "entity": entity,
                    "x": float(override.get("x", default_x)), "y": float(override.get("y", default_y)),
                    "width": float(override.get("width", 170)), "height": float(override.get("height", 62)),
                    "shape": base_style["shape"], "fill": base_style["fill"], "stroke": base_style["stroke"],
                    "stroke_width": 2.0, "font_size": font_size, "compartment": entity["compartment"],
                    "topology_rank": plan["ranks"][eid], "topology_row": row_index,
                    "encodings": [], "missing_measurements": [],
                }
                for encoding in layout.get("visual_encodings", []):
                    measurement = _measurement(entity, encoding["measurement_field"])
                    if measurement is None:
                        node["missing_measurements"].append(encoding["measurement_field"])
                        continue
                    value = _encoding_value(encoding, measurement["value"])
                    if encoding["channel"] == "fill":
                        node["fill"] = value
                    elif encoding["channel"] == "stroke_width":
                        node["stroke_width"] = value
                    elif encoding["channel"] == "node_size":
                        node["width"] *= value
                        node["height"] *= value
                    node["encodings"].append({"id": encoding["id"], "value": measurement["value"], "mapped": value})
                nodes[eid] = node

    _geometry_gate(nodes, bands, audit)
    if audit["summary"]["fail"]:
        return {"audit": audit, "svg": None, "layout": None, "legend": None}

    relation_parts, resolved_edges = [], []
    for relation in relations_doc["relations"]:
        rid = relation["id"]
        source, target = nodes[relation["source"]], nodes[relation["target"]]
        rtype = relation["type"]
        style = styles["relation_types"][rtype]
        dash = styles["evidence"][relation["evidence"]].get("dash_override", style["dash"])
        feedback = bool(relation.get("feedback"))
        if source["entity_id"] == target["entity_id"]:
            x1, y1 = source["x"] + source["width"] * .2, source["y"] - source["height"] / 2
            x2, y2 = source["x"] + source["width"] * .45, source["y"] - source["height"] / 2 + 3
            terminal_start = (x2, y2 - 65)
            path = f"M {x1:.2f} {y1:.2f} C {x1:.2f} {y1 - 65:.2f} {x2:.2f} {y2 - 65:.2f} {x2:.2f} {y2:.2f}"
            label_x, label_y = (x1 + x2) / 2, min(y1, y2) - 68
        elif feedback:
            x1, y1 = source["x"] + source["width"] / 2, source["y"]
            x2, y2 = target["x"] + target["width"] / 2, target["y"]
            gutter = min(width - 30, max(x1, x2) + 65)
            terminal_start = (gutter, y2)
            path = f"M {x1:.2f} {y1:.2f} C {gutter:.2f} {y1:.2f} {gutter:.2f} {y2:.2f} {x2:.2f} {y2:.2f}"
            label_x, label_y = gutter - 4, (y1 + y2) / 2 - 7
        else:
            x1, y1 = _boundary(source, target["x"], target["y"])
            x2, y2 = _boundary(target, source["x"], source["y"])
            terminal_start = (x1, y1)
            path = f"M {x1:.2f} {y1:.2f} L {x2:.2f} {y2:.2f}"
            label_x, label_y = (x1 + x2) / 2, (y1 + y2) / 2 - 7
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        label = relation.get("label") or {"phosphorylation": "P", "ubiquitination": "Ub", "unknown": "?", "transport": "transport", "translocation": "translocation"}.get(rtype, "")
        if feedback:
            label = (label + " · " if label else "") + "feedback"
        if relation.get("site"):
            label = (label + " " if label else "") + str(relation["site"])
        title = f"{rid}: {relation['source']} {rtype} {relation['target']}; evidence={relation['evidence']}; sources={','.join(relation.get('source_ids', []))}"
        terminal = _terminal_svg(rtype, style["color"], terminal_start, (x2, y2), (x1, y1))
        relation_parts.append(f'<g id="relation-{esc(rid)}" data-relation-type="{esc(rtype)}" data-evidence="{esc(relation["evidence"])}"><title>{esc(title)}</title><path d="{path}" fill="none" stroke="{style["color"]}" stroke-width="2.5"{dash_attr}/>' + terminal)
        if label:
            relation_parts.append(f'<rect x="{label_x - max(12, len(label) * 3.5):.2f}" y="{label_y - 12:.2f}" width="{max(24, len(label) * 7):.2f}" height="16" rx="3" fill="#FFFFFF" opacity="0.90"/><text x="{label_x:.2f}" y="{label_y:.2f}" text-anchor="middle" font-size="11" fill="{style["color"]}">{esc(label)}</text>')
        relation_parts.append('</g>')
        resolved_edges.append({"id": rid, "source": source["entity_id"], "target": target["entity_id"], "path": path, "type": rtype, "direction": relation["direction"], "evidence": relation["evidence"], "feedback": feedback, "dash": dash, "label": label, "terminal_svg": terminal})

    # Generate legend entries from exactly what is on canvas.
    legend_entries = []
    for rtype in sorted({e["entity_type"] for e in entities_doc["entities"]}):
        style = styles["entity_types"][rtype]
        legend_entries.append({"kind": "entity_type", "key": rtype, "label": style["label"], "style": style, "style_source": f"assets/palette.json@{styles['version']}#entity_types.{rtype}"})
    for rtype in sorted({r["type"] for r in relations_doc["relations"]}):
        style = styles["relation_types"][rtype]
        legend_entries.append({"kind": "relation_type", "key": rtype, "label": style["label"], "style": style, "style_source": f"assets/palette.json@{styles['version']}#relation_types.{rtype}"})
    for evidence in sorted({r["evidence"] for r in relations_doc["relations"]}):
        style = styles["evidence"][evidence]
        legend_entries.append({"kind": "evidence", "key": evidence, "label": style["label"], "style": style, "style_source": f"assets/palette.json@{styles['version']}#evidence.{evidence}"})
    for encoding in layout.get("visual_encodings", []):
        domain = encoding["domain"]
        stops = []
        for label, value in (("min", domain[0]), ("mid", sum(domain) / 2), ("max", domain[1])):
            stops.append({"label": label, "value": value, "mapped": _encoding_value(encoding, value)})
        legend_entries.append({"kind": "data_encoding", "key": encoding["id"], "label": f"{encoding['measurement_field']} → {encoding['channel']}", "channel": encoding["channel"], "source_ids": encoding["source_ids"], "domain": domain, "range": encoding["range"], "stops": stops})
    if any(node["missing_measurements"] for node in nodes.values()):
        legend_entries.append({"kind": "missing_data", "key": "no_data", "label": "No data (default style; not zero)", "style": {"fill": "#F0F2F5", "stroke": "#596579"}})

    legend_parts = ['<g id="legend" aria-label="Generated legend"><text x="55" y="%s" font-size="15" font-weight="700">Legend</text>' % (height - 153)]
    base_entries = [e for e in legend_entries if e["kind"] not in {"data_encoding"}]
    data_entries = [e for e in legend_entries if e["kind"] == "data_encoding"]
    columns = min(4, max(1, len(base_entries)))
    cell_w = (width - 100) / columns
    for index, entry in enumerate(base_entries):
        col, row = index % columns, index // columns
        x, y = 55 + col * cell_w, height - 126 + row * 27
        entry["position"] = {"x": x, "y": y}
        legend_parts.append(f'<g id="legend-{esc(entry["kind"])}-{esc(entry["key"])}">')
        if entry["kind"] == "entity_type":
            mini = {"x": x + 13, "y": y - 4, "width": 26, "height": 18, "shape": entry["style"]["shape"], "fill": entry["style"]["fill"], "stroke": entry["style"]["stroke"], "stroke_width": 1.2}
            legend_parts.append(_node_geometry(mini, legend=True))
        elif entry["kind"] == "relation_type":
            rtype, style = entry["key"], entry["style"]
            dash = f' stroke-dasharray="{style["dash"]}"' if style["dash"] else ""
            legend_parts.append(f'<line x1="{x}" y1="{y}" x2="{x + 30}" y2="{y}" stroke="{style["color"]}" stroke-width="2"{dash}/>')
            legend_parts.append(_terminal_svg(rtype, style["color"], (x, y), (x + 26, y)))
        else:
            style = entry["style"]
            dash = f' stroke-dasharray="{style.get("dash_override", "")}"' if style.get("dash_override") else ""
            legend_parts.append(f'<line x1="{x}" y1="{y}" x2="{x + 30}" y2="{y}" stroke="#586579" stroke-width="2"{dash}/>')
        legend_parts.append(f'<text x="{x + 37}" y="{y + 4}" font-size="11.5">{esc(entry["label"])}</text></g>')
    data_start = height - 126 + math.ceil(len(base_entries) / columns) * 27
    for index, entry in enumerate(data_entries):
        x, y = 55, data_start + index * 27
        entry["position"] = {"x": x, "y": y}
        legend_parts.append(f'<g id="legend-data_encoding-{esc(entry["key"])}"><text x="{x}" y="{y + 4}" font-size="11.5">{esc(entry["label"])}</text>')
        for stop_index, stop in enumerate(entry["stops"]):
            sx = x + 340 + stop_index * 120
            mapped = stop["mapped"]
            if entry["channel"] == "fill":
                legend_parts.append(f'<rect x="{sx}" y="{y - 10}" width="24" height="14" fill="{mapped}" stroke="#586579"/>')
            elif entry["channel"] == "node_size":
                glyph_w, glyph_h = 24 * float(mapped), 14 * float(mapped)
                legend_parts.append(f'<rect class="legend-node-size-stop" data-scale="{mapped}" x="{sx + 12 - glyph_w / 2}" y="{y - 3 - glyph_h / 2}" width="{glyph_w}" height="{glyph_h}" rx="3" fill="#DCEEFF" stroke="#2166AC"/>')
            else:
                sample_y = y - 4
                legend_parts.append(f'<line class="legend-stroke-width-stop" data-width="{mapped}" x1="{sx}" y1="{sample_y}" x2="{sx + 24}" y2="{sample_y}" stroke="#2166AC" stroke-width="{mapped}"/>')
            legend_parts.append(f'<text x="{sx + 29}" y="{y + 3}" font-size="10.5">{esc(stop["value"])}</text>')
        legend_parts.append('</g>')
    legend_parts.append('</g>')

    background = [f'<rect width="{width}" height="{height}" fill="{styles["canvas"]["background"]}"/>']
    compartment_parts = []
    for band in bands:
        style = styles["compartments"].get(band["kind"], styles["compartments"]["other"])
        label_y = band["y"] - 7 if band["kind"] == "membrane" or band["id"] == "membrane" else band["y"] + 23
        compartment_parts.append(f'<g id="compartment-{esc(band["id"])}" data-compartment-kind="{esc(band["kind"])}"><rect x="{band["x"]}" y="{band["y"]}" width="{band["width"]}" height="{band["height"]}" rx="10" fill="{style["fill"]}" stroke="{style["stroke"]}" stroke-width="1"/><text x="{band["x"] + 12}" y="{label_y}" font-size="14" font-weight="700" fill="#4A5568">{esc(band["label"])}</text>')
        if band["kind"] == "membrane" or band["id"] == "membrane":
            middle = band["y"] + band["height"] / 2
            compartment_parts.append(f'<line x1="{band["x"]}" y1="{middle - 22}" x2="{band["x"] + band["width"]}" y2="{middle - 22}" stroke="{style["stroke"]}" stroke-width="4"/><line x1="{band["x"]}" y1="{middle + 22}" x2="{band["x"] + band["width"]}" y2="{middle + 22}" stroke="{style["stroke"]}" stroke-width="4"/>')
        compartment_parts.append('</g>')
    entity_parts = []
    for eid in sorted(nodes):
        node = nodes[eid]
        entity = node["entity"]
        entity_parts.append(f'<g id="entity-{esc(eid)}" data-entity-type="{esc(entity["entity_type"])}" data-compartment="{esc(entity["compartment"])}"><title>{esc(eid)} | {esc(entity["source_name"])} | {esc(entity["compartment"])}</title>{_node_geometry(node)}</g>')
    note_parts = []
    for index, note in enumerate(layout.get("notes", [])):
        note_parts.append(f'<text x="55" y="{65 + index * 18}" font-size="12" fill="#5B6575">{esc(note)}</text>')
    svg = (
        f'<svg xmlns="{SVG_NS}" width="{int(width)}" height="{int(height)}" viewBox="0 0 {int(width)} {int(height)}" role="img" aria-labelledby="diagram-title diagram-desc" data-case-id="{esc(cid)}" data-tool-version="{TOOL_VERSION}">'
        f'<title id="diagram-title">{esc(layout["title"])}</title><desc id="diagram-desc">Source-bound editable biological mechanism diagram. Entities, relations and sources are available in companion JSON files.</desc>'
        f'<defs>{_marker_defs(relations_doc["relations"], styles)}</defs>'
        f'<g id="background" font-family="{esc(font_family)}" fill="{styles["canvas"]["text"]}">{"".join(background)}</g>'
        f'<g id="compartments" font-family="{esc(font_family)}">{"".join(compartment_parts)}</g>'
        f'<g id="relations" font-family="{esc(font_family)}" fill="{styles["canvas"]["text"]}">{"".join(relation_parts)}</g>'
        f'<g id="entities" font-family="{esc(font_family)}" fill="{styles["canvas"]["text"]}">{"".join(entity_parts)}</g>'
        f'<g id="annotations" font-family="{esc(font_family)}" fill="{styles["canvas"]["text"]}"><text x="55" y="42" font-size="23" font-weight="700">{esc(layout["title"])}</text>{"".join(note_parts)}</g>'
        f'<g font-family="{esc(font_family)}" fill="{styles["canvas"]["text"]}">{"".join(legend_parts)}</g></svg>'
    )
    resolved_nodes = []
    for eid in sorted(nodes):
        node = nodes[eid]
        resolved_nodes.append({k: v for k, v in node.items() if k != "entity"})
    resolved = {
        "schema_version": "sourcebound-layout-resolved/v1", "tool_version": TOOL_VERSION, "case_id": cid,
        "template": layout["template"], "canvas": canvas, "compartments": bands,
        "nodes": resolved_nodes, "edges": resolved_edges,
    }
    legend = {"schema_version": "sourcebound-legend/v1", "tool_version": TOOL_VERSION, "case_id": cid, "entries": legend_entries}
    return {"audit": audit, "svg": svg, "layout": resolved, "legend": legend}


def render_package(case, entities_doc, relations_doc, source_map, layout, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = build_render(case, entities_doc, relations_doc, source_map, layout)
    write_json(out_dir / "audit_report.json", result["audit"])
    if result["svg"] is None:
        return result
    cid = case_id(case)
    svg_path = out_dir / f"{cid}.svg"
    svg_path.write_text(result["svg"] + "\n", encoding="utf-8")
    write_json(out_dir / "layout_resolved.json", result["layout"])
    write_json(out_dir / "legend.json", result["legend"])
    write_json(out_dir / "semantic_hashes.json", semantic_hashes(case, entities_doc, relations_doc, source_map, layout, result))
    result["svg_path"] = svg_path
    return result


def semantic_hashes(case, entities_doc, relations_doc, source_map, layout, rendered=None):
    values = {"case": case, "entities": entities_doc, "relations": relations_doc, "source_map": source_map, "layout": layout}
    if rendered:
        values.update({"resolved_layout": rendered["layout"], "legend": rendered["legend"]})
    return {name: hashlib.sha256(canonical(value).encode("utf-8")).hexdigest() for name, value in values.items()}


def _png_size(path):
    data = Path(path).read_bytes()[:33]
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a PNG file")
    return struct.unpack(">II", data[16:24])


def _pdf_font_check(path):
    program = shutil.which("pdffonts")
    if not program:
        return {"status": "not_verified", "reason": "pdffonts is unavailable", "all_embedded": None, "fonts": []}
    proc = subprocess.run([program, str(path)], capture_output=True, text=True, timeout=45)
    if proc.returncode:
        return {"status": "fail", "reason": proc.stderr.strip() or proc.stdout.strip(), "all_embedded": False, "fonts": []}
    lines = proc.stdout.splitlines()[2:]
    fonts = []
    for line in lines:
        match = re.search(r"\s+(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
        if match:
            fonts.append({"embedded": match.group(1) == "yes", "subset": match.group(2) == "yes", "unicode": match.group(3) == "yes"})
    all_embedded = bool(fonts) and all(f["embedded"] for f in fonts)
    status = "pass" if all_embedded else "fail"
    reason = "all detected PDF fonts embedded" if all_embedded else "no fonts detected (possibly rasterized/outlined) or at least one font is not embedded"
    return {"status": status, "reason": reason, "all_embedded": all_embedded, "fonts": fonts}


def _svg_font_check(root, all_text):
    program = shutil.which("fc-match")
    has_cjk = bool(re.search(r"[\u3400-\u9fff]", all_text))
    requested = []
    for element in root.iter():
        for family_list in [element.get("font-family", "")]:
            for family in family_list.split(","):
                family = family.strip().strip("'\"")
                if family and family not in requested:
                    requested.append(family)
    if not program:
        return {"status": "not_verified", "reason": "fc-match is unavailable; inspect actual glyph coverage", "requested": requested, "resolved": [], "cjk_text": has_cjk}
    resolved = []
    for family in requested[:12]:
        try:
            proc = subprocess.run([program, "-f", "%{family}\n%{file}\n", family], capture_output=True, text=True, timeout=20)
            lines = proc.stdout.splitlines()
            resolved.append({"requested": family, "resolved_family": lines[0] if lines else None, "font_file": lines[1] if len(lines) > 1 else None, "returncode": proc.returncode})
        except (OSError, subprocess.TimeoutExpired) as exc:
            resolved.append({"requested": family, "error": str(exc)})
    cjk_families = []
    if has_cjk and shutil.which("fc-list"):
        try:
            proc = subprocess.run([shutil.which("fc-list"), ":lang=zh", "family"], capture_output=True, text=True, timeout=30)
            cjk_families = sorted({line.strip() for line in proc.stdout.splitlines() if line.strip()})
        except (OSError, subprocess.TimeoutExpired):
            cjk_families = []
    status = "fail" if has_cjk and not cjk_families else "pass"
    reason = "CJK text exists but no Chinese-capable font was discovered" if status == "fail" else "fontconfig resolution recorded; inspect actual exported glyphs"
    return {"status": status, "reason": reason, "requested": requested, "resolved": resolved, "cjk_text": has_cjk, "cjk_capable_families": cjk_families[:20]}


def inspect_exports(svg_path, png_path, pdf_path, dpi=300, renderer=None, renderer_version=None):
    svg_path, png_path, pdf_path = Path(svg_path), Path(png_path), Path(pdf_path)
    issues, files = [], {}

    def add(severity, code, message):
        issues.append({"severity": severity, "code": code, "message": message})

    for kind, path in (("svg", svg_path), ("png", png_path), ("pdf", pdf_path)):
        if not path.is_file() or path.stat().st_size == 0:
            add("fail", "EXPORT_MISSING", f"Required {kind} file is missing or empty: {path}")
        else:
            files[kind] = {"path": str(path), "bytes": path.stat().st_size, "sha256": file_sha256(path)}

    width = height = None
    svg_cid = None
    svg_check = {"parsed": False, "live_text": False, "semantic_groups": 0, "raster_images": 0}
    svg_font_check = {"status": "not_verified", "reason": "SVG not parsed"}
    if svg_path.is_file():
        try:
            root = ET.parse(svg_path).getroot()
            width, height = float(root.get("width")), float(root.get("height"))
            svg_cid = root.get("data-case-id")
            groups = root.findall(f".//{{{SVG_NS}}}g[@id]")
            texts = root.findall(f".//{{{SVG_NS}}}text")
            images = root.findall(f".//{{{SVG_NS}}}image")
            svg_font_check = _svg_font_check(root, "".join(root.itertext()))
            svg_check = {"parsed": True, "live_text": bool(texts), "semantic_groups": len(groups), "raster_images": len(images), "width": width, "height": height}
            if not texts or len(groups) < 4:
                add("fail", "SVG_NOT_EDITABLE", "SVG must contain live text and at least four named semantic groups.")
            if images:
                add("fail", "SVG_RASTER_STANDIN", "Editable SVG must not use an embedded raster image as the figure stand-in.")
            if svg_font_check["status"] == "fail":
                add("fail", "FONT_CJK_MISSING", svg_font_check["reason"])
        except (OSError, ValueError, ET.ParseError) as exc:
            add("fail", "SVG_INVALID", f"SVG parse/size inspection failed: {exc}")

    png_check = {}
    if png_path.is_file():
        try:
            pw, ph = _png_size(png_path)
            png_check = {"width": pw, "height": ph}
            if width and height:
                effective_x, effective_y = pw * 96 / width, ph * 96 / height
                png_check.update({"effective_dpi_x": round(effective_x, 2), "effective_dpi_y": round(effective_y, 2), "requested_dpi": dpi})
                if min(effective_x, effective_y) + 0.01 < dpi:
                    add("fail", "PNG_DPI_LOW", f"PNG effective resolution {effective_x:.1f}x{effective_y:.1f} dpi is below requested {dpi} dpi.")
        except (OSError, ValueError) as exc:
            add("fail", "PNG_INVALID", f"PNG inspection failed: {exc}")

    pdf_check = {}
    if pdf_path.is_file():
        data = pdf_path.read_bytes()
        if not data.startswith(b"%PDF-"):
            add("fail", "PDF_INVALID", "PDF does not have a PDF header.")
        else:
            pdf_font_check = _pdf_font_check(pdf_path)
            has_vector_text = b"/Font" in data
            pdf_check = {"header": True, "vector_text_observed": has_vector_text, "fonts": pdf_font_check}
            if not has_vector_text:
                add("fail", "PDF_NOT_VECTOR", "No PDF font/vector text resource was detected; PDF must not be only a raster preview.")
            if pdf_font_check["status"] == "fail":
                add("fail", "PDF_FONTS", f"PDF font check failed: {pdf_font_check['reason']}")
            elif pdf_font_check["status"] == "not_verified":
                add("warn", "PDF_FONTS_UNVERIFIED", pdf_font_check["reason"])

    fail_count = sum(i["severity"] == "fail" for i in issues)
    warn_count = sum(i["severity"] == "warn" for i in issues)
    return {
        "schema_version": "sourcebound-export-check/v1", "tool_version": TOOL_VERSION,
        "case_id": svg_cid, "status": "fail" if fail_count else "warn" if warn_count else "pass",
        "renderer": renderer, "renderer_version": renderer_version, "requested_dpi": dpi,
        "files": files, "checks": {"svg": svg_check, "svg_fonts": svg_font_check, "png": png_check, "pdf": pdf_check, "visual_preview": "Agent must inspect real SVG/PNG/PDF previews; file checks do not replace scientific visual judgment."},
        "issues": issues,
    }


def _version(program, args=("--version",)):
    try:
        proc = subprocess.run([program, *args], capture_output=True, text=True, timeout=30)
        return (proc.stdout or proc.stderr).splitlines()[0].strip()
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return "unknown"


def export_svg_file(svg, out_dir, dpi=300, renderer="auto", base_name=None):
    """Export an existing SVG, including a source-preserving edited SVG."""
    svg = Path(svg)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        root = ET.parse(svg).getroot()
        width, height = float(root.get("width")), float(root.get("height"))
    except (OSError, ValueError, ET.ParseError) as exc:
        raise ValueError(f"Cannot export SVG with invalid source dimensions: {exc}") from exc
    basename = base_name or root.get("data-case-id") or svg.stem
    png, pdf = out_dir / f"{basename}.png", out_dir / f"{basename}.pdf"
    out_w, out_h = round(width * dpi / 96), round(height * dpi / 96)
    selected = renderer
    version = None
    error = None
    try:
        if renderer == "auto":
            try:
                import cairosvg  # noqa: F401
                selected = "cairosvg-module"
            except ImportError:
                if shutil.which("cairosvg"):
                    selected = "cairosvg"
                elif shutil.which("rsvg-convert"):
                    selected = "rsvg-convert"
                elif shutil.which("inkscape"):
                    selected = "inkscape"
                elif shutil.which("convert"):
                    selected = "imagemagick"
                else:
                    raise RuntimeError("No supported SVG renderer found; use declared Office/browser tools and inspect-export.")
        if selected in {"cairosvg-module", "cairosvg"}:
            import cairosvg  # type: ignore
            version = getattr(cairosvg, "__version__", "unknown")
            cairosvg.svg2png(url=str(svg), write_to=str(png), output_width=out_w, output_height=out_h)
            cairosvg.svg2pdf(url=str(svg), write_to=str(pdf))
            selected = "cairosvg-module"
        elif selected == "rsvg-convert":
            program = shutil.which("rsvg-convert")
            if not program:
                raise RuntimeError("rsvg-convert not found")
            version = _version(program)
            subprocess.run([program, "-w", str(out_w), "-h", str(out_h), "-f", "png", "-o", str(png), str(svg)], check=True, capture_output=True, timeout=120)
            subprocess.run([program, "-f", "pdf", "-o", str(pdf), str(svg)], check=True, capture_output=True, timeout=120)
        elif selected == "inkscape":
            program = shutil.which("inkscape")
            if not program:
                raise RuntimeError("Inkscape not found")
            version = _version(program)
            subprocess.run([program, str(svg), f"--export-filename={png}", "--export-type=png", f"--export-dpi={dpi}"], check=True, capture_output=True, timeout=120)
            subprocess.run([program, str(svg), f"--export-filename={pdf}", "--export-type=pdf", "--export-text-to-path=false"], check=True, capture_output=True, timeout=120)
        elif selected == "imagemagick":
            program = shutil.which("convert")
            if not program:
                raise RuntimeError("ImageMagick convert not found")
            version = _version(program, ("-version",))
            subprocess.run([program, "-background", "white", str(svg), "-resize", f"{out_w}x{out_h}!", "-units", "PixelsPerInch", "-density", str(dpi), f"PNG32:{png}"], check=True, capture_output=True, timeout=120)
            subprocess.run([program, "-background", "white", str(svg), f"PDF:{pdf}"], check=True, capture_output=True, timeout=120)
        else:
            raise RuntimeError(f"Unsupported renderer {selected!r}; choose auto, cairosvg-module, rsvg-convert, inkscape or imagemagick.")
    except (ImportError, OSError, RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        error = str(exc)
        if isinstance(exc, subprocess.CalledProcessError):
            error += "; " + (exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else str(exc.stderr or ""))
    check = inspect_exports(svg, png, pdf, dpi=dpi, renderer=selected, renderer_version=version)
    if error:
        check["issues"].append({"severity": "fail", "code": "RENDERER_FAILED", "message": error})
        check["status"] = "fail"
    check["export_method"] = {"selected": selected, "png_pixels": [out_w, out_h], "fallback_required": check["status"] == "fail"}
    write_json(out_dir / "export_check.json", check)
    return check


def export_package(case, entities_doc, relations_doc, source_map, layout, out_dir, dpi=300, renderer="auto"):
    result = render_package(case, entities_doc, relations_doc, source_map, layout, out_dir)
    if result["svg"] is None:
        check = {"schema_version": "sourcebound-export-check/v1", "case_id": case_id(case), "status": "fail", "renderer": None, "renderer_version": None, "requested_dpi": dpi, "files": {}, "checks": {}, "issues": [{"severity": "fail", "code": "AUDIT_GATE", "message": "Export refused because the scientific audit has fail issues."}]}
        write_json(Path(out_dir) / "export_check.json", check)
        return check
    return export_svg_file(result["svg_path"], out_dir, dpi=dpi, renderer=renderer, base_name=case_id(case))


def reproduce_bundle(case, entities_doc, relations_doc, source_map, layout, out_path):
    records = []
    with tempfile.TemporaryDirectory(prefix="sourcebound-repro-") as temp:
        for run in (1, 2):
            out = Path(temp) / f"run-{run}"
            rendered = render_package(case, entities_doc, relations_doc, source_map, layout, out)
            svg = out / f"{case_id(case)}.svg"
            records.append({
                "run": run, "audit_status": rendered["audit"]["status"],
                "semantic_hashes": semantic_hashes(case, entities_doc, relations_doc, source_map, layout, rendered),
                "svg_sha256": file_sha256(svg) if svg.exists() else None,
            })
    matching = {}
    for key in sorted(set(records[0]["semantic_hashes"]) | {"svg_sha256"}):
        first = records[0]["svg_sha256"] if key == "svg_sha256" else records[0]["semantic_hashes"][key]
        second = records[1]["svg_sha256"] if key == "svg_sha256" else records[1]["semantic_hashes"][key]
        matching[key] = {"run_1": first, "run_2": second, "match": first is not None and first == second}
    passed = all(v["match"] for v in matching.values()) and all(r["audit_status"] != "fail" for r in records)
    report = {"schema_version": "sourcebound-reproducibility/v1", "tool_version": TOOL_VERSION, "case_id": case_id(case), "passed": passed, "method": "Two actual fresh renders in separate temporary directories; no timestamps or random identifiers are used in semantic output.", "runs": records, "comparison": matching}
    write_json(out_path, report)
    return report


def required_contract_fields(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, list):
        return [x.get("name") if isinstance(x, dict) else x for x in contract]
    if not isinstance(contract, dict):
        return []
    for key in ("required_fields", "required"):
        value = contract.get(key)
        if isinstance(value, list):
            return [x.get("name") if isinstance(x, dict) else x for x in value]
    fields = contract.get("fields")
    if isinstance(fields, dict):
        return list(fields)
    if isinstance(fields, list):
        return [x.get("name") if isinstance(x, dict) else x for x in fields]
    return []


def _uncertain(value):
    if value in (None, "", [], {}, "none", "None"):
        return False
    return True


def _verify_output_bindings(case, result, audit, export_check, output_dir, declared):
    problems = []
    resolved = {}
    for relative in declared:
        path = Path(relative)
        target = path if path.is_absolute() else output_dir / path
        resolved[str(relative)] = target
    export_files = export_check.get("files", {})
    for kind in ("svg", "png", "pdf"):
        record = export_files.get(kind)
        if not isinstance(record, dict) or not record.get("path") or not record.get("sha256"):
            problems.append(f"Export check lacks a hashed {kind} file record.")
            continue
        basename = Path(record["path"]).name
        candidates = [target for target in resolved.values() if target.name == basename]
        if not candidates:
            problems.append(f"Result omits the checked {kind} file {basename}.")
        elif not any(target.is_file() and file_sha256(target) == record["sha256"] for target in candidates):
            problems.append(f"Declared {kind} file {basename} differs from the hash recorded during export inspection.")
    if audit.get("schema_version") == "sourcebound-svg-edit/v1":
        source = result.get("editable_source")
        target = resolved.get(source) if isinstance(source, str) else None
        if not target or not audit.get("edited_sha256") or file_sha256(target) != audit["edited_sha256"]:
            problems.append("Editable SVG differs from the source-preserving edit report hash.")
    semantic_path = output_dir / "semantic_hashes.json"
    if semantic_path.is_file():
        expected = load_json(semantic_path)
        for field in ("entities", "relations", "source_map"):
            relative = result.get(field)
            if not isinstance(relative, str):
                continue
            target = resolved.get(relative)
            if target is None:
                path = Path(relative)
                target = path if path.is_absolute() else output_dir / path
            if field not in expected:
                problems.append(f"Semantic hash manifest has no {field} record.")
            elif not target.is_file():
                problems.append(f"Semantic JSON is missing: {relative}.")
            elif hashlib.sha256(canonical(load_json(target)).encode("utf-8")).hexdigest() != expected[field]:
                problems.append(f"Declared {field} JSON differs from the audited/rendered semantic hash.")
    return problems


def finalize_result(case, draft, audit, export_check, reproducibility, output_dir):
    output_dir = Path(output_dir)
    problems = []
    if audit.get("case_id") != case_id(case) or audit.get("summary", {}).get("fail", 1):
        problems.append("Scientific audit is failing or belongs to another case.")
    if export_check.get("status") not in {"pass", "warn"} or (export_check.get("case_id") not in (None, case_id(case))):
        problems.append("Export check is failing or belongs to another case.")
    if audit.get("schema_version") == "sourcebound-svg-edit/v1" and not audit.get("source_preservation", {}).get("passed"):
        problems.append("Source-preserving SVG edit has not passed its preservation gate.")
    if not reproducibility.get("passed") or reproducibility.get("case_id") != case_id(case):
        problems.append("The actual two-render reproduction check did not pass for this case.")
    missing = [field for field in required_contract_fields(case) if not field or field not in draft]
    if missing:
        problems.append("Missing original output_contract fields: " + ", ".join(str(x) for x in missing))
    if problems:
        raise ValueError("Finalization refused: " + " ".join(problems))
    result = copy.deepcopy(draft)
    result["case_id"] = case_id(case)
    has_warning = audit.get("status") == "warn" or export_check.get("status") == "warn" or _uncertain(result.get("uncertainty"))
    result["status"] = "partial" if has_warning else "complete"
    result["reproducibility"] = result.get("reproducibility", "reproducibility.json")

    declared = []
    for key in ("editable_source", "audit_report", "export_check", "reproducibility"):
        if isinstance(result.get(key), str):
            declared.append(result[key])
    exports = result.get("exports", {})
    if isinstance(exports, dict):
        declared.extend(x for x in exports.values() if isinstance(x, str))
    elif isinstance(exports, list):
        declared.extend(x.get("path") for x in exports if isinstance(x, dict) and isinstance(x.get("path"), str))
    missing_files = []
    for relative in declared:
        path = Path(relative)
        if path.is_absolute():
            target = path
        else:
            target = output_dir / path
        if not target.is_file() or target.stat().st_size == 0:
            missing_files.append(str(relative))
    if missing_files:
        raise ValueError("Finalization refused; declared files do not exist or are empty: " + ", ".join(missing_files))
    binding_problems = _verify_output_bindings(case, result, audit, export_check, output_dir, declared)
    if binding_problems:
        raise ValueError("Finalization refused; output binding failed: " + " ".join(binding_problems))
    result["verification"] = {"audit": "passed" if audit["status"] == "pass" else "warnings", "export": export_check["status"], "two_render_reproducibility": "passed", "generated_by": f"sourcebound-biological-diagrams/{TOOL_VERSION}"}
    write_json(output_dir / "result.json", result)
    return result
