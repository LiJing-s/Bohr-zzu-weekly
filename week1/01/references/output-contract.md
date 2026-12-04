# Output contract and task-result layer

## Required final object

`/app/output/result.json` contains the exact `case_id`, every top-level field named by the current `output_contract`, and:

- `status`: `success`, `partial`, `unable_to_judge`, `refused` or `failed`;
- `status_reason`: specific unresolved reasons for non-success;
- `sources`: actual PDF/task paths and tools used;
- `evidence`: objects with `source`, physical `page`, `locator`, and normally a verbatim `quote`;
- `uncertainty`: source absence, unreadable regions, OCR issues, conflicts and unresolved reviews;
- `change_records`: actual extraction, correction and review actions;
- `artifacts`: safe relative paths to files that exist under `/app/output`.

The original `output_contract` and a full `parse` object are retained for traceability. `field_sources` records whether each contract value came from the Agent, a direct automatic structure or a generic fallback.

## Why `task_result.json` is required

A generic full-document parse cannot answer arbitrary questions such as “compare the two methods” or “translate the requested section”. The Agent writes the actual values under `fields`:

```json
{
  "fields": {
    "answer": "Task-specific response with evidence IDs",
    "requested_metric": {"value": 28.4, "evidence": ["p0008-table-2"]}
  },
  "status": "success",
  "reviews": [
    {"target": "p0008-table-2", "type": "visual_table_review", "result": "checked"}
  ],
  "uncertainty": [],
  "change_records": []
}
```

These keys are illustrative. The current case determines the required fields and types. Do not add `answer` when it is not requested unless useful as a top-level summary. A direct structure such as `title`, `abstract`, `sections`, `tables`, `formulas`, `full_text` or `pages` can be assembled automatically. An unknown field falls back to `parse` only to preserve a partial checkpoint; this forces non-success until resolved.

## Review gates

Complex tables have IDs such as `p0009-table-3`. A review entry with that `target` records that the Agent actually compared the crop with the grid. Without it, the assembler keeps `partial`. Formula candidates always start with `needs_review=true`; when the task depends on a formula, record the visual check in `change_records` and keep any residual conversion uncertainty.

Use `null` only for a genuine source absence or an explicitly allowed unknown, and explain it. Do not use empty strings, `TODO`, “unknown” or plausible prose to hide an unfinished field.

## Validation

```bash
python3 "$SKILL_DIR/scripts/check_result.py" \
  --case /input/case.json --result /app/output/result.json --output-dir /app/output
```

The checker rejects mismatched case IDs, missing contract fields, invalid status/evidence and absent artifacts. A structurally valid `partial` result is preferable to a false `success`. Passing the checker is not evidence of scientific correctness or a score.
