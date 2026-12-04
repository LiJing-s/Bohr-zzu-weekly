#!/usr/bin/env python3
"""Validate the canonical extraction, independently checking evidence locations.

Usage:
  python3 validate_result.py --result extraction.json --pages pages.jsonl \
      --report validation.txt
Without --pages, structural checks still run and the missing evidence audit is
reported as an error. Exit 0 = pass; 1 = validation errors; 2 = unreadable input.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

RELATIONS = {"quantitative_result", "causal", "correlational", "comparative", "definitional", "methodological", "negative_result", "predictive", "temporal", "part_whole", "other"}
STATUSES = {"success", "partial", "unable", "refused"}
POLARITIES = {"positive", "negative"}
EVIDENCE_TYPES = {"direct", "indirect", "context"}
ROLES = {"supports", "contradicts", "defines"}
LEVELS = {"high", "medium", "low"}
ATOMICITY = {"atomic", "compound"}
UNCERTAINTIES = {"not_reported", "cannot_judge", "conflict", "missing_evidence", "out_of_scope", "ocr_limit", "contract_limit"}
ENTITY_TYPES = {"class", "individual", "method", "quantity", "other"}
TEXT_QUALITIES = {"native_text", "ocr", "mixed", "unparsed"}


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, message):
        self.errors.append(message)

    def warning(self, message):
        self.warnings.append(message)

    def text(self, count):
        lines = ["[ERROR] " + x for x in self.errors]
        lines += ["[WARN] " + x for x in self.warnings]
        lines.append("checked %d assertions; %d error(s), %d warning(s)" % (count, len(self.errors), len(self.warnings)))
        return "\n".join(lines) + "\n"


def is_pos_int_or_null(value):
    return value is None or (isinstance(value, int) and not isinstance(value, bool) and value >= 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True, type=Path)
    ap.add_argument("--pages", type=Path)
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()
    r = Report()
    try:
        data = json.loads(args.result.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level must be an object")
    except Exception as exc:
        print("ERROR: cannot read result: %s" % exc, file=sys.stderr)
        return 2

    for key in ("schema_version", "case_id", "status", "paper", "assertions", "uncertainty", "change_log"):
        if key not in data:
            r.error("missing top-level field: " + key)
    if data.get("schema_version") != "2.0":
        r.error("schema_version must be '2.0'")
    if not isinstance(data.get("case_id"), str) or not data.get("case_id"):
        r.error("case_id must be a non-empty string")
    status = data.get("status")
    if status not in STATUSES:
        r.error("status must be success|partial|unable|refused")
    if status and status != "success" and not data.get("status_reason"):
        r.error("non-success status requires status_reason")
    if status == "success" and not data.get("assertions") and not data.get("answers"):
        r.warning("success with neither assertions nor answers; confirm the requested scope")

    paper = data.get("paper") if isinstance(data.get("paper"), dict) else {}
    if not isinstance(data.get("paper"), dict):
        r.error("paper must be an object")
    if "title" not in paper:
        r.error("paper.title is required and may be null")
    if not paper.get("source_path"):
        r.error("paper.source_path is required")
    if paper.get("text_quality") not in TEXT_QUALITIES:
        r.error("paper.text_quality must be native_text|ocr|mixed|unparsed")
    if not re.fullmatch(r"[0-9a-f]{64}", paper.get("source_sha256") or ""):
        r.error("paper.source_sha256 must be the real SHA-256 of the source file")

    pages_by_number = {}
    if args.pages:
        try:
            with args.pages.open(encoding="utf-8") as f:
                for line_no, line in enumerate(f, 1):
                    if line.strip():
                        record = json.loads(line)
                        pages_by_number[record.get("page")] = record.get("text") or ""
            if not pages_by_number:
                r.error("pages file contains no records")
        except Exception as exc:
            r.error("cannot read pages: %s" % exc)
    else:
        r.error("--pages is required for evidence verification")

    assertions = data.get("assertions") if isinstance(data.get("assertions"), list) else []
    if not isinstance(data.get("assertions"), list):
        r.error("assertions must be an array")
    seen = set()
    text_seen = {}
    for i, item in enumerate(assertions):
        tag = "assertions[%d]" % i
        if not isinstance(item, dict):
            r.error(tag + " must be an object")
            continue
        aid = item.get("id")
        if not isinstance(aid, str) or not re.fullmatch(r"np-\d{4}", aid):
            r.error(tag + ".id must match np-0001 format")
        elif aid in seen:
            r.error("duplicate assertion id: " + aid)
        else:
            seen.add(aid)
        a = item.get("assertion") if isinstance(item.get("assertion"), dict) else {}
        if not a:
            r.error(tag + ".assertion must be an object")
        text = a.get("text")
        if not isinstance(text, str) or not text.strip():
            r.error(tag + ".assertion.text is required")
        else:
            key = re.sub(r"\s+", " ", text).strip().casefold()
            if key in text_seen:
                r.error("duplicate assertion text: %s and %s" % (text_seen[key], aid))
            text_seen[key] = aid
        if a.get("relation_type") not in RELATIONS:
            r.error(tag + ".assertion.relation_type outside controlled vocabulary")
        if a.get("polarity") not in POLARITIES:
            r.error(tag + ".assertion.polarity must be positive|negative")
        subject = a.get("subject")
        if not isinstance(subject, dict) or not subject.get("label"):
            r.error(tag + ".assertion.subject.label is required")
        elif subject.get("type") not in ENTITY_TYPES:
            r.error(tag + ".assertion.subject.type outside controlled vocabulary")
        obj = a.get("object")
        if obj is not None and (not isinstance(obj, dict) or not obj.get("label")):
            r.error(tag + ".assertion.object must be null or an entity with label")
        elif isinstance(obj, dict) and obj.get("type") not in ENTITY_TYPES:
            r.error(tag + ".assertion.object.type outside controlled vocabulary")

        evidence = item.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            r.error(tag + ".evidence must be non-empty; unsupported claims belong in uncertainty")
            evidence = []
        for j, ev in enumerate(evidence):
            etag = "%s.evidence[%d]" % (tag, j)
            if not isinstance(ev, dict):
                r.error(etag + " must be an object")
                continue
            quote = ev.get("quote")
            if not isinstance(quote, str) or not quote.strip():
                r.error(etag + ".quote is required")
                quote = ""
            elif len(quote) > 1500:
                r.warning(etag + ".quote exceeds 1500 characters; verify minimal sufficiency")
            if ev.get("evidence_type") not in EVIDENCE_TYPES:
                r.error(etag + ".evidence_type invalid")
            if ev.get("role") not in ROLES:
                r.error(etag + ".role invalid")
            loc = ev.get("locator") if isinstance(ev.get("locator"), dict) else {}
            for key in ("page", "paragraph", "sentence"):
                if key not in loc or not is_pos_int_or_null(loc.get(key)):
                    r.error(etag + ".locator.%s must be null or an integer >=1" % key)
            if "section" not in loc or "figure_or_table" not in loc:
                r.error(etag + ".locator requires section and figure_or_table keys (null allowed)")
            match = ev.get("match") if isinstance(ev.get("match"), dict) else {}
            if match.get("status") not in ("exact", "normalized"):
                r.error(etag + " has no successful exact/normalized bind_evidence match")
            elif not isinstance(match.get("char_start"), int) or not isinstance(match.get("char_end"), int):
                r.error(etag + " lacks unique character offsets")
            if args.pages and quote:
                page = loc.get("page")
                if page not in pages_by_number:
                    r.error(etag + " locator page is absent from extracted pages")
                elif quote not in pages_by_number[page] and match.get("status") == "exact":
                    r.error(etag + " exact quote is not present on its declared page")
                if match.get("matched_pages") != [page]:
                    r.error(etag + " match.matched_pages must equal the declared page")

        prov = item.get("provenance") if isinstance(item.get("provenance"), dict) else {}
        if not prov.get("source_id") or not prov.get("source_path"):
            r.error(tag + ".provenance requires source_id and source_path")
        if prov.get("source_sha256") != paper.get("source_sha256"):
            r.error(tag + ".provenance.source_sha256 differs from paper.source_sha256")
        confidence = prov.get("confidence") if isinstance(prov.get("confidence"), dict) else {}
        if confidence.get("level") not in LEVELS or not confidence.get("basis"):
            r.error(tag + ".provenance.confidence requires level and basis")
        if confidence.get("level") == "high" and paper.get("text_quality") in ("ocr", "unparsed"):
            r.warning(tag + " high confidence under OCR/unparsed text needs explicit justification")
        quality = item.get("quality") if isinstance(item.get("quality"), dict) else {}
        if quality.get("atomicity") not in ATOMICITY:
            r.error(tag + ".quality.atomicity must be atomic|compound")
        if quality.get("atomicity") == "compound":
            r.error(tag + " remains compound; split it before final output")
        if not isinstance(quality.get("flags"), list):
            r.error(tag + ".quality.flags must be an array")

    uncertainty = data.get("uncertainty")
    if not isinstance(uncertainty, list):
        r.error("uncertainty must be an array")
    else:
        for i, item in enumerate(uncertainty):
            if not isinstance(item, dict) or item.get("type") not in UNCERTAINTIES or not item.get("detail"):
                r.error("uncertainty[%d] requires controlled type and detail" % i)
            if isinstance(item, dict) and item.get("assertion_id") is not None and item.get("assertion_id") not in seen:
                r.error("uncertainty[%d] references unknown assertion_id" % i)
    if not isinstance(data.get("change_log"), list) or not data.get("change_log"):
        r.error("change_log must be a non-empty array of actual actions")

    answers = data.get("answers", [])
    if answers:
        if not isinstance(answers, list):
            r.error("answers must be an array")
        else:
            for i, answer in enumerate(answers):
                if not isinstance(answer, dict) or not answer.get("text"):
                    r.error("answers[%d] requires text" % i)
                for aid in answer.get("assertion_ids", []):
                    if aid not in seen:
                        r.error("answers[%d] references unknown assertion id %s" % (i, aid))

    text = r.text(len(assertions))
    print(text, end="")
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    return 1 if r.errors else 0


if __name__ == "__main__":
    sys.exit(main())
