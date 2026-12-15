# Output contract and result template

Always preserve the case's original `output_contract` field names verbatim in `result.json`.
The finalizer understands common `required`, `required_fields`, `fields` and list forms, but
the Agent must inspect and honor the actual contract rather than relying only on this generic
adapter. Keep `case_id` exact. A safe generic draft (adapt paths/fields to the case) is:

```json
{
  "case_id": "ACTUAL_CASE_ID",
  "editable_source": "ACTUAL_CASE_ID.svg",
  "exports": {"png": "ACTUAL_CASE_ID.png", "pdf": "ACTUAL_CASE_ID.pdf", "svg": "ACTUAL_CASE_ID.svg"},
  "entities": "entities.json",
  "relations": "relations.json",
  "source_map": "source_map.json",
  "audit_report": "audit_report.json",
  "export_check": "export_check.json",
  "sources": ["source_map.json"],
  "uncertainty": [],
  "change_log": [],
  "reproducibility": "reproducibility.json"
}
```

All paths in a submitted result are relative to `/app/output` unless the original contract
says otherwise. Do not declare files that do not exist. `status` is assigned from audit/export
and uncertainty evidence by the finalizer. Do not write a benchmark score, imagined certainty
or unmeasured comparison into this file.

For blocked work, use `run_state.json`, not a successful result:

```json
{
  "case_id": "ACTUAL_CASE_ID",
  "status": "blocked",
  "completed_gates": [],
  "missing_inputs": ["exact missing file or evidence"],
  "errors": ["actual observed error"],
  "partial_artifacts": ["existing relative paths"],
  "uncertainty": ["what cannot be concluded"]
}
```

`change_log.json` should contain observed records such as `entity_id`, `field`, `before`,
`after`, `reason`, `source_ids` and actual rerender/export sequence numbers. It must not claim
human review that did not occur. When no changes were needed, an empty list is honest.
