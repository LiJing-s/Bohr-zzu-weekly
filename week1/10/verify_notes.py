#!/usr/bin/env python3
"""Verify a built notes_spec against the extracted PDF text.

Checks (a) completeness of the paper card and sections, (b) evidence reference
integrity, (c) whether each evidence quote actually appears in the extracted text,
(d) coverage of detected section headings, and (e) key-number grounding.

Exit 0 when verification completed (pass or warnings); exit 1 only on structural
errors (missing files / invalid JSON). Warnings are for the Agent to resolve, not
proof of failure.
"""
import argparse
import json
import re
import sys
from pathlib import Path

REQUIRED_CARD = [
    "research_question", "objectives", "data_or_material", "methods",
    "main_findings", "conclusions", "limitations", "validity_conditions",
]


def norm(text):
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def quote_coverage(quote, source):
    """Fraction of quote characters present in the source (ordered substring check)."""
    q = norm(quote)
    s = norm(source)
    if not q:
        return 0.0
    if q in s:
        return 1.0
    # Longest common subsequence approximation via longest common substring of words.
    q_words = q.split()
    if not q_words:
        return 0.0
    matched = 0
    for word in q_words:
        if word in s:
            matched += len(word)
    return matched / len(q.replace(" ", ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True, help="notes_spec.json")
    parser.add_argument("--extract-dir", required=True, help="extract_pdf.py output directory")
    parser.add_argument("--skeleton", help="optional detect_sections.py output JSON")
    parser.add_argument("--out", required=True, help="verification report output path (JSON)")
    args = parser.parse_args()

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"ERROR: cannot read notes_spec.json: {exc}") from exc
    extract = Path(args.extract_dir).resolve()
    full_text = extract / "layout-text.txt"
    report_path = extract / "extraction_report.json"
    if not full_text.is_file():
        raise SystemExit(f"ERROR: missing layout-text.txt under {extract}")
    source_text = full_text.read_text(encoding="utf-8", errors="replace")
    pages = source_text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    page_count = len(pages)
    if report_path.is_file():
        try:
            page_count = json.loads(report_path.read_text(encoding="utf-8")).get("page_count") or page_count
        except (OSError, json.JSONDecodeError):
            pass

    checks = []
    warnings = []
    fails = []

    # 1. completeness
    card = spec.get("paper_card") or {}
    for field in REQUIRED_CARD:
        value = card.get(field)
        if isinstance(value, list):
            ok = bool(value) and all(isinstance(v, str) and v.strip() for v in value)
        else:
            ok = isinstance(value, str) and bool(value.strip())
        (checks if ok else fails).append(f"paper_card.{field} present and non-empty")
    sections = spec.get("sections") or []
    if not sections:
        fails.append("sections is empty")
    else:
        checks.append(f"{len(sections)} sections present")
        for index, sec in enumerate(sections, 1):
            kps = sec.get("key_points") or []
            if not kps:
                fails.append(f"section[{index}] {sec.get('heading', '?')} has no key_points")
            elif any(kp.get("evidence") for kp in kps):
                checks.append(f"section[{index}] {sec.get('heading', '?')} key_points carry evidence")
            else:
                fails.append(f"section[{index}] {sec.get('heading', '?')} key_points lack evidence")

    # 2. evidence reference integrity
    evidence = spec.get("evidence") or []
    eids = {e.get("id") for e in evidence if isinstance(e, dict)}
    if not evidence:
        fails.append("evidence is empty")
    else:
        checks.append(f"{len(evidence)} evidence entries declared")

        def walk_refs(obj, path):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k == "evidence" and isinstance(v, list):
                        for ref in v:
                            # strings are references; dicts are the top-level evidence
                            # declaration entries and must not be treated as references.
                            if isinstance(ref, str) and ref not in eids:
                                fails.append(f"{path} references unknown evidence id {ref}")
                    else:
                        walk_refs(v, f"{path}.{k}")
            elif isinstance(obj, list):
                for i, v in enumerate(obj):
                    walk_refs(v, f"{path}[{i}]")

        walk_refs(spec, "notes_spec")
        checks.append("evidence reference integrity checked")

    # 3. quote grounding
    unverified = []
    for item in evidence:
        eid = item.get("id")
        page = item.get("page")
        quote = item.get("quote") or ""
        if page is not None and (not isinstance(page, int) or page < 1 or page > page_count):
            fails.append(f"evidence {eid} page {page} outside 1..{page_count}")
        page_text = pages[page - 1] if isinstance(page, int) and 1 <= page <= page_count else ""
        coverage = max(quote_coverage(quote, source_text), quote_coverage(quote, page_text))
        if coverage >= 0.999:
            checks.append(f"evidence {eid} quote verified (exact)")
        elif coverage >= 0.6:
            warnings.append(f"evidence {eid} quote partial match ({coverage:.0%}); confirm anchor")
        else:
            warnings.append(f"evidence {eid} quote not found in extracted text; verify or mark uncertainty")
            unverified.append(eid)
    if unverified:
        checks.append(f"{len(unverified)} evidence quotes need manual confirmation (see warnings)")

    # 4. section coverage against detected skeleton
    if args.skeleton and Path(args.skeleton).is_file():
        try:
            skeleton = json.loads(Path(args.skeleton).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            skeleton = {}

        def strip_number(heading):
            return re.sub(r"^\s*\d{1,2}(?:\.\d{1,2})*\.?\s+", "", str(heading or "")).strip()

        note_headings = {norm(strip_number(s.get("heading"))) for s in sections}
        for detected in skeleton.get("sections", []):
            if detected.get("confidence") != "high":
                continue
            heading = norm(strip_number(detected.get("heading")))
            if not heading:
                continue
            covered = heading in note_headings or any(
                heading in nh or nh in heading for nh in note_headings
            )
            if not covered:
                warnings.append(f"detected section heading '{detected.get('heading')}' not covered in notes")
        checks.append("section coverage checked against detected skeleton")

    # 5. key numbers grounding
    kp_nums = spec.get("key_numbers") or []
    ungrounded = []
    for item in kp_nums:
        value = str(item.get("value") or "")
        if value and quote_coverage(value, source_text) < 0.999:
            ungrounded.append(item.get("number_id") or item.get("metric"))
    if ungrounded:
        warnings.append(f"key_numbers values not found verbatim in source: {ungrounded}")
    else:
        checks.append(f"{len(kp_nums)} key_numbers grounded in source text")

    report = {
        "status": "ok" if not fails else "needs_fix",
        "checks": checks,
        "warnings": warnings,
        "fails": fails,
        "page_count": page_count,
        "evidence_entries": len(evidence),
        "unverified_evidence": unverified,
    }
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "checks": len(checks),
                      "warnings": len(warnings), "fails": len(fails),
                      "report": str(out)}, ensure_ascii=False, indent=2))
    if fails:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)
