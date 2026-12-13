# Final case checklist

Use this checklist for every runtime case; record failures instead of silently omitting them.

## Scientific content

- Every entity has a unique ID, reviewed type, exact label, and inspected evidence locator.
- Gene/protein, complex/family, alias, species, and compartment distinctions remain explicit.
- Every edge has source, target, relation type, direction, certainty, and evidence.
- Unknown direction uses `unknown` plus `uncertain`; no arrow is invented.
- Primary biological sources support mechanism claims; chart values come from actual source data.
- Branches, feedback loops, parallel entities, and all required figure regions are represented.

## Visual and data encoding

- Compartment and membrane positions match the evidence or are disclosed as presentational/uncertain.
- Activation, inhibition, binding, modification, recruitment, and transport remain visually distinguishable.
- Generated legend entries match the actual line styles, colors, entity types, and numeric mappings.
- No explicit color conflicts with a numeric color mapping.
- Text has adequate contrast and glyph coverage; labels, arrows, nodes, and legend do not overlap or clip.
- PNG and a rendered PDF page have both been viewed, not merely parsed.

## Editability and provenance

- SVG contains editable text and stable semantic entity/relation IDs.
- The original input and normalized specification are preserved.
- Every edit has before/after values, reason, evidence, and output file hash.
- Source-preserving editing leaves non-target structure unchanged.
- Manifest and result status reflect unresolved defects honestly.

## Contract and delivery

- `/app/output/result.json` includes every original `output_contract` field and exact `case_id`.
- Status, sources, uncertainties, and change records are present, using empty arrays only when accurate.
- Referenced artifacts are relative paths and exist under `/app/output`.
- Editable SVG and real PNG/PDF previews are present, or limitations are explicitly identified.
- `check_result.py` passes; visual review is recorded separately.
- No formal answers, credentials, caches, invented comparisons, or scores enter the Skill submission.
