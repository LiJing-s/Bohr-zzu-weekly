#!/usr/bin/env python3
"""Export a validated canonical result as JSONL and deterministic RDF TriG.

Labels and relation types remain explicit literals/local nodes: no DOI, entity URI,
external identifier or source metadata is invented. Standard library only.
"""
import argparse
import json
import sys
import uuid
from pathlib import Path

NP = "http://www.nanopub.org/nschema#"
NPX = "https://w3id.org/nanopub-assertion-extractor/vocab/"
DCT = "http://purl.org/dc/terms/"
PROV = "http://www.w3.org/ns/prov#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"


def literal(value):
    text = str(value)
    out = []
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 32:
            out.append("\\u%04X" % code)
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def uid(*parts):
    name = "https://w3id.org/nanopub-assertion-extractor/" + "/".join(str(x) for x in parts)
    return "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, name))


def uri(value):
    return "<" + value + ">"


def triple(subject, predicate, obj):
    return "  %s %s %s .\n" % (uri(subject), uri(predicate), obj)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args()
    try:
        data = json.loads(args.result.read_text(encoding="utf-8"))
        assertions = data["assertions"]
        paper = data["paper"]
        source_hash = paper["source_sha256"]
        case_id = data["case_id"]
    except Exception as exc:
        print("ERROR: invalid canonical input: %s" % exc, file=sys.stderr)
        return 2
    args.out_dir.mkdir(parents=True, exist_ok=True)
    prefix = (
        "@prefix np: <%s> .\n@prefix npx: <%s> .\n@prefix dct: <%s> .\n"
        "@prefix prov: <%s> .\n@prefix rdfs: <%s> .\n\n" % (NP, NPX, DCT, PROV, RDFS)
    )
    trig = [prefix]
    records = []
    for item in assertions:
        aid = item["id"]
        np_id = uid(source_hash, case_id, aid)
        a_graph = np_id + "#assertion"
        p_graph = np_id + "#provenance"
        i_graph = np_id + "#pubinfo"
        a_node = uid(np_id, "statement")
        head = triple(np_id, NP + "hasAssertion", uri(a_graph))
        head += triple(np_id, NP + "hasProvenance", uri(p_graph))
        head += triple(np_id, NP + "hasPublicationInfo", uri(i_graph))
        trig.append(uri(np_id) + " {\n" + triple(np_id, "http://www.w3.org/1999/02/22-rdf-syntax-ns#type", uri(NP + "Nanopublication")) + head + "}\n\n")

        a = item["assertion"]
        body = triple(a_node, NPX + "assertionText", literal(a["text"]))
        body += triple(a_node, NPX + "subjectLabel", literal(a["subject"]["label"]))
        body += triple(a_node, NPX + "relationType", literal(a["relation_type"]))
        if a.get("relation_label"):
            body += triple(a_node, NPX + "relationLabel", literal(a["relation_label"]))
        if a.get("object") is not None:
            body += triple(a_node, NPX + "objectLabel", literal(a["object"]["label"]))
        body += triple(a_node, NPX + "polarity", literal(a["polarity"]))
        for key in ("scope", "hedges", "quantities"):
            if a.get(key):
                body += triple(a_node, NPX + key, literal(json.dumps(a[key], ensure_ascii=False, sort_keys=True)))
        trig.append(uri(a_graph) + " {\n" + body + "}\n\n")

        prov = item["provenance"]
        pbody = triple(a_node, NPX + "extractionMethod", literal(prov.get("method") or "not specified"))
        pbody += triple(a_node, NPX + "confidenceLevel", literal(prov["confidence"]["level"]))
        pbody += triple(a_node, NPX + "confidenceBasis", literal(prov["confidence"]["basis"]))
        for j, ev in enumerate(item["evidence"]):
            ev_node = uid(np_id, "evidence", str(j))
            pbody += triple(a_node, PROV + "wasDerivedFrom", uri(ev_node))
            pbody += triple(ev_node, NPX + "quote", literal(ev["quote"]))
            pbody += triple(ev_node, NPX + "evidenceType", literal(ev["evidence_type"]))
            pbody += triple(ev_node, NPX + "role", literal(ev["role"]))
            pbody += triple(ev_node, NPX + "locator", literal(json.dumps(ev["locator"], ensure_ascii=False, sort_keys=True)))
            pbody += triple(ev_node, NPX + "match", literal(json.dumps(ev["match"], ensure_ascii=False, sort_keys=True)))
        trig.append(uri(p_graph) + " {\n" + pbody + "}\n\n")

        ibody = triple(np_id, NPX + "caseId", literal(case_id))
        ibody += triple(np_id, NPX + "sourcePath", literal(paper["source_path"]))
        ibody += triple(np_id, NPX + "sourceSha256", literal(source_hash))
        if paper.get("title"):
            ibody += triple(np_id, DCT + "title", literal(paper["title"]))
        if paper.get("doi"):
            ibody += triple(np_id, DCT + "source", uri("https://doi.org/" + paper["doi"]))
        if paper.get("year") is not None:
            ibody += triple(np_id, DCT + "date", literal(paper["year"]))
        trig.append(uri(i_graph) + " {\n" + ibody + "}\n\n")

        record = dict(item)
        record["nanopub_id"] = np_id
        record["case_id"] = case_id
        records.append(record)

    (args.out_dir / "nanopubs.trig").write_text("".join(trig), encoding="utf-8")
    with (args.out_dir / "nanopubs.jsonl").open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    print(json.dumps({"assertions_exported": len(records), "trig": str(args.out_dir / "nanopubs.trig"), "jsonl": str(args.out_dir / "nanopubs.jsonl")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
