# Output contract mapping

Read the original case rather than relying on field names in this guide. The guide
uses common names only for explanation.

## `result.json`

Keep every original `output_contract` field and the exact `case_id`. Do not rename
fields to match this Skill. Preserve requested value shapes and enumerations.
Supply at least the following information in the case-designated fields or clearly
labeled supplementary fields:

- `status`: completed, partial or failed according to actual verification;
- main result/artifact references, all relative to `/app/output` when possible;
- sources with stable document IDs and exact page/figure/table/section locators;
- uncertainties and unavailable checks;
- changes made during template adaptation and fix-and-recheck cycles;
- actual versions and runtime identity only when observed.

Use `verify_result.py` to catch missing contract keys and absent required artifacts;
that check does not score scientific correctness.

## Supporting artifacts

- `evidence_map.json`: ordered slide records with source IDs, locators, support
  relation, provenance, visual asset/crop and uncertainty.
- `slide_gold.json`: compact page-level intended claim and evidence standard derived
  from the actual input. It is not an organizer whiteboard.
- editable deck and actual PDF/PNG preview files;
- `structure_audit.json`: package/slide/geometry/notes/font/static-source checks;
- `render_report.json`: commands, actual versions, PDF pages and generated previews;
- `visual_review.md`: per-page human/agent visual inspection and rechecks;
- `run_record.json`: source/template hashes, tool/font details, timings if measured,
  modifications and limits.

When the case provides fixed output file names, follow them. Never add a hidden-test
answer layer or package case outputs as part of the Skill installation.

