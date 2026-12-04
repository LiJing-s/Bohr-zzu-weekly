#!/usr/bin/env python3
"""Validate translation coverage and build source-anchored bilingual artifacts."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

ALLOWED_STATUSES = {"translated", "partial", "needs_review", "untranslatable", "untranslated"}
INCOMPLETE_STATUSES = {"partial", "needs_review", "untranslatable", "untranslated"}
VERIFICATION_FIELDS = (
    "numbers",
    "units",
    "citations",
    "figrefs",
    "negation",
    "qualifiers",
    "referents",
    "causality",
)
VERIFICATION_VALUES = {"ok", "warn", "na", "not_checked"}
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:[eE][-+]?\d+)?(?:\s*(?:%|‰))?"
)
CITATION_RE = re.compile(r"\[(?:\d+(?:\s*(?:,|[-–—])\s*\d+)*)\]")
MATH_RE = re.compile(
    r"\$\$.*?\$\$|(?<!\$)\$[^$\n]+\$(?!\$)|\\\(.*?\\\)|\\\[.*?\\\]",
    re.DOTALL,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check real translation records; this script does not judge scientific truth."
    )
    parser.add_argument("--units", default="/app/work/source_units.json")
    parser.add_argument("--translations", default="/app/work/translations.jsonl")
    parser.add_argument("--glossary", default="/app/work/glossary.csv")
    parser.add_argument(
        "--scope",
        default="",
        help="Optional UTF-8 file containing exactly the in-scope unit IDs, one per line",
    )
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--report", default="/app/work/translation_check.json")
    return parser.parse_args()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def load_scope(path: Path, valid_ids: set[str]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    seen: set[str] = set()
    scope: list[str] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        unit_id = line.strip()
        if not unit_id or unit_id.startswith("#"):
            continue
        if unit_id not in valid_ids:
            errors.append(f"Scope line {line_number}: unknown unit_id {unit_id}")
        if unit_id in seen:
            errors.append(f"Scope line {line_number}: duplicate unit_id {unit_id}")
        if unit_id not in seen:
            scope.append(unit_id)
            seen.add(unit_id)
    if not scope:
        errors.append("Scope file contains no unit IDs")
    return scope, errors


def load_records(path: Path) -> tuple[dict[str, dict[str, object]], list[str]]:
    records: dict[str, dict[str, object]] = {}
    errors: list[str] = []
    if not path.is_file():
        return records, [f"Translation file does not exist: {path}"]
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"Translation line {line_number}: invalid JSON: {exc.msg}")
            continue
        if not isinstance(value, dict):
            errors.append(f"Translation line {line_number}: expected a JSON object")
            continue
        unit_id = value.get("unit_id")
        if not isinstance(unit_id, str) or not unit_id.strip():
            errors.append(f"Translation line {line_number}: missing unit_id")
            continue
        if unit_id in records:
            errors.append(f"Translation line {line_number}: duplicate unit_id {unit_id}")
            continue
        records[unit_id] = value
    return records, errors


def load_glossary(path: Path) -> tuple[list[dict[str, str]], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    entries: list[dict[str, str]] = []
    if not path.is_file():
        return entries, [f"Glossary file does not exist: {path}"], warnings
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not {"source", "target"}.issubset(reader.fieldnames):
            return entries, ["Glossary must contain source and target columns"], warnings
        form_targets: dict[str, str] = {}
        for row_number, row in enumerate(reader, start=2):
            source = (row.get("source") or "").strip()
            target = (row.get("target") or "").strip()
            aliases = [
                item.strip()
                for item in (row.get("aliases") or "").split("|")
                if item.strip()
            ]
            if not source and not target and not aliases:
                continue
            if not source or not target:
                errors.append(f"Glossary row {row_number}: source and target are required")
                continue
            forms = [source] + [alias for alias in aliases if alias.casefold() != source.casefold()]
            for form in forms:
                folded = form.casefold()
                if folded in form_targets and form_targets[folded] != target:
                    errors.append(
                        f"Glossary row {row_number}: conflicting target for {form}"
                    )
                form_targets[folded] = target
            entries.append(
                {
                    "source": source,
                    "target": target,
                    "aliases": "|".join(aliases),
                    "note": (row.get("note") or "").strip(),
                }
            )
    if not entries:
        warnings.append("Glossary contains no locked terms")
    return entries, errors, warnings


def source_contains(text: str, term: str) -> bool:
    if re.search(r"[A-Za-z0-9]", term):
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
        return re.search(pattern, text, flags=re.IGNORECASE) is not None
    return term in text


def normalize_number(token: str) -> str:
    return re.sub(r"\s+", "", token.replace(",", ""))


def normalize_citation(token: str) -> str:
    return re.sub(r"\s+", "", token).replace("–", "-").replace("—", "-")


def counter_difference(left: Counter[str], right: Counter[str]) -> dict[str, int]:
    return dict((left - right).most_common())


def compare_protected_content(
    source: str, translation: str
) -> tuple[list[str], list[dict[str, object]]]:
    errors: list[str] = []
    details: list[dict[str, object]] = []

    source_numbers = Counter(normalize_number(item) for item in NUMBER_RE.findall(source))
    target_numbers = Counter(normalize_number(item) for item in NUMBER_RE.findall(translation))
    missing_numbers = counter_difference(source_numbers, target_numbers)
    extra_numbers = counter_difference(target_numbers, source_numbers)
    if missing_numbers or extra_numbers:
        details.append(
            {
                "check": "numbers",
                "severity": "warning",
                "missing": missing_numbers,
                "extra": extra_numbers,
            }
        )

    source_citations = Counter(normalize_citation(item) for item in CITATION_RE.findall(source))
    target_citations = Counter(
        normalize_citation(item) for item in CITATION_RE.findall(translation)
    )
    missing_citations = counter_difference(source_citations, target_citations)
    extra_citations = counter_difference(target_citations, source_citations)
    if missing_citations:
        errors.append(f"Missing bracketed citation markers: {missing_citations}")
        details.append(
            {
                "check": "citations",
                "severity": "error",
                "missing": missing_citations,
                "extra": extra_citations,
            }
        )
    elif extra_citations:
        details.append(
            {
                "check": "citations",
                "severity": "warning",
                "missing": {},
                "extra": extra_citations,
            }
        )

    source_math = [re.sub(r"\s+", "", item) for item in MATH_RE.findall(source)]
    target_math = [re.sub(r"\s+", "", item) for item in MATH_RE.findall(translation)]
    if Counter(source_math) != Counter(target_math):
        details.append(
            {
                "check": "math_spans",
                "severity": "warning",
                "source": source_math,
                "translation": target_math,
            }
        )
    return errors, details


def main() -> int:
    args = parse_args()
    errors: list[str] = []
    warnings: list[str] = []
    try:
        units_document = load_json(Path(args.units))
        units = units_document["units"]
        if not isinstance(units, list) or not all(isinstance(item, dict) for item in units):
            raise ValueError("source_units.json has an invalid units array")
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"error: cannot load source units: {exc}", file=sys.stderr)
        return 2

    unit_by_id = {str(unit["unit_id"]): unit for unit in units}
    if len(unit_by_id) != len(units):
        print("error: source units contain duplicate unit_id values", file=sys.stderr)
        return 2
    if args.scope:
        try:
            required_ids, scope_errors = load_scope(Path(args.scope), set(unit_by_id))
            errors.extend(scope_errors)
        except OSError as exc:
            print(f"error: cannot load scope: {exc}", file=sys.stderr)
            return 2
    else:
        required_ids = [str(unit["unit_id"]) for unit in units]
    required_set = set(required_ids)

    records, record_errors = load_records(Path(args.translations))
    errors.extend(record_errors)
    glossary, glossary_errors, glossary_warnings = load_glossary(Path(args.glossary))
    errors.extend(glossary_errors)
    warnings.extend(glossary_warnings)

    for unit_id in sorted(set(records) - set(unit_by_id)):
        errors.append(f"Unknown translation unit_id: {unit_id}")
    for unit_id in sorted(set(records) & set(unit_by_id) - required_set):
        warnings.append(f"Out-of-scope translation record was omitted: {unit_id}")

    check_details: dict[str, list[dict[str, object]]] = {}
    review_items: list[dict[str, object]] = []
    seen_translations: dict[str, str] = {}
    status_counts = {status: 0 for status in sorted(ALLOWED_STATUSES)}
    status_counts["missing"] = 0
    output_records: list[dict[str, object]] = []

    for unit_id in required_ids:
        unit = unit_by_id[unit_id]
        source = str(unit["text"])
        record = records.get(unit_id)
        if record is None:
            errors.append(f"Missing translation record: {unit_id}")
            status_counts["missing"] += 1
            output_records.append(
                {
                    **unit,
                    "translation": "",
                    "status": "missing",
                    "rationale": "",
                    "uncertainty": ["No translation record was supplied"],
                    "verification": {field: "not_checked" for field in VERIFICATION_FIELDS},
                    "sentence_map": [],
                }
            )
            continue
        if unit_id not in required_set:
            continue
        translation = record.get("translation")
        status = record.get("status")
        rationale = record.get("rationale")
        uncertainty = record.get("uncertainty")
        if not isinstance(translation, str):
            errors.append(f"{unit_id}: translation must be a string")
            translation = ""
        if not isinstance(status, str) or status not in ALLOWED_STATUSES:
            errors.append(f"{unit_id}: invalid status {status!r}")
            status = "partial"
        if not isinstance(rationale, str) or not rationale.strip():
            errors.append(f"{unit_id}: rationale must explain the translation basis")
            rationale = ""
        if not isinstance(uncertainty, list) or not all(
            isinstance(item, str) for item in uncertainty
        ):
            errors.append(f"{unit_id}: uncertainty must be an array of strings")
            uncertainty = []
        if status == "translated" and not translation.strip():
            errors.append(f"{unit_id}: translated record has empty translation")
        if status in INCOMPLETE_STATUSES and not uncertainty:
            errors.append(f"{unit_id}: {status} record must state uncertainty")

        verification = record.get("verification")
        if not isinstance(verification, dict):
            errors.append(f"{unit_id}: verification must be an object with all required checks")
            verification = {}
        for field in VERIFICATION_FIELDS:
            value = verification.get(field)
            if value not in VERIFICATION_VALUES:
                errors.append(f"{unit_id}: verification.{field} has invalid value {value!r}")
                continue
            if status == "translated" and value == "not_checked":
                errors.append(f"{unit_id}: translated record has unchecked {field}")
            if value == "warn":
                review_items.append(
                    {
                        "unit_id": unit_id,
                        "check": field,
                        "reason": "; ".join(uncertainty) or "No reason supplied",
                    }
                )
        if any(verification.get(field) == "warn" for field in VERIFICATION_FIELDS) and not uncertainty:
            errors.append(f"{unit_id}: verification warnings require uncertainty")

        sentence_map = record.get("sentence_map", [])
        if not isinstance(sentence_map, list):
            errors.append(f"{unit_id}: sentence_map must be an array")
            sentence_map = []
        for sentence_index, sentence in enumerate(sentence_map, start=1):
            if not isinstance(sentence, dict):
                errors.append(f"{unit_id}: sentence_map item {sentence_index} must be an object")
                continue
            if not isinstance(sentence.get("source"), str) or not sentence["source"].strip():
                errors.append(f"{unit_id}: sentence_map item {sentence_index} needs source text")
            if not isinstance(sentence.get("translation"), str) or not sentence["translation"].strip():
                errors.append(f"{unit_id}: sentence_map item {sentence_index} needs translation text")
            if not isinstance(sentence.get("note", ""), str):
                errors.append(f"{unit_id}: sentence_map item {sentence_index} note must be a string")
        status_counts[str(status)] += 1

        protected_errors, details = compare_protected_content(source, translation)
        errors.extend(f"{unit_id}: {message}" for message in protected_errors)
        if details:
            check_details[unit_id] = details
            for detail in details:
                if detail["severity"] == "warning":
                    warnings.append(f"{unit_id}: {detail['check']} requires manual review")
        for entry in glossary:
            source_forms = [entry["source"]] + [
                item for item in entry.get("aliases", "").split("|") if item
            ]
            matched_form = next(
                (form for form in source_forms if source_contains(source, form)), None
            )
            if matched_form and entry["target"].casefold() not in translation.casefold():
                errors.append(
                    f"{unit_id}: glossary target {entry['target']!r} missing for {matched_form!r}"
                )
        if status == "translated" and len(source) >= 40 and source == translation:
            warnings.append(f"{unit_id}: source and translation are identical; confirm target language")
        folded_translation = translation.strip().casefold()
        if len(folded_translation) >= 40:
            if folded_translation in seen_translations and source.strip().casefold() != str(
                unit_by_id[seen_translations[folded_translation]]["text"]
            ).strip().casefold():
                warnings.append(
                    f"{unit_id}: translation duplicates {seen_translations[folded_translation]}"
                )
            else:
                seen_translations[folded_translation] = unit_id
        output_records.append(
            {
                **unit,
                "translation": translation,
                "status": status,
                "rationale": rationale,
                "uncertainty": uncertainty,
                "verification": verification,
                "sentence_map": sentence_map,
            }
        )

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        output_dir / "bilingual.json",
        {
            "schema_version": "bilingual-translation/v2",
            "records": output_records,
            "validation_report": "validation_report.json",
        },
    )
    markdown = [
        "# Source-anchored bilingual translation",
        "",
        "Statuses and uncertainties are reported per source unit. Missing or partial units are not represented as complete translations.",
        "",
    ]
    for record in output_records:
        if record.get("pages"):
            locator = ", pages " + ",".join(str(page) for page in record["pages"])
        else:
            locator = f", page {record['page']}" if record["page"] is not None else ""
        markdown.extend(
            [
                f"## {record['unit_id']}",
                "",
                f"**Source locator:** `{record['source_path']}`{locator}; unit {record['unit_index']}.",
                "",
                "**Source**",
                "",
                str(record["text"]),
                "",
                "**Translation**",
                "",
                str(record["translation"]) or "[Not translated]",
                "",
                f"**Status:** {record['status']}",
                "",
                f"**Translation basis:** {record['rationale'] or '[Not supplied]'}",
                "",
                "**Uncertainty:** "
                + ("; ".join(record["uncertainty"]) if record["uncertainty"] else "None recorded"),
                "",
                "**Verification:** "
                + ", ".join(
                    f"{field}={record['verification'].get(field, 'missing')}"
                    for field in VERIFICATION_FIELDS
                ),
                "",
                "**Source members:** " + ", ".join(record.get("member_unit_ids", [record["unit_id"]])),
                "",
            ]
        )
    (output_dir / "bilingual.md").write_text("\n".join(markdown), encoding="utf-8")
    if Path(args.glossary).is_file():
        shutil.copyfile(args.glossary, output_dir / "glossary.csv")

    report = {
        "schema_version": "translation-check/v2",
        "status": "failed" if errors else ("passed_with_warnings" if warnings else "passed"),
        "required_units": len(required_ids),
        "records_read": len(records),
        "status_counts": status_counts,
        "glossary_entries": len(glossary),
        "kind_counts": dict(Counter(str(unit_by_id[unit_id].get("kind", "unspecified")) for unit_id in required_ids)),
        "errors": errors,
        "warnings": warnings,
        "review_items": review_items,
        "warning_resolutions_required": bool(warnings),
        "protected_content_details": check_details,
        "artifacts": ["bilingual.json", "bilingual.md", "glossary.csv", "validation_report.json"],
        "scope_note": "Mechanical checks do not establish semantic or scientific correctness.",
    }
    write_json(Path(args.report), report)
    write_json(output_dir / "validation_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
