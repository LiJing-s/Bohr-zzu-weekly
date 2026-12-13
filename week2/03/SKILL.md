---
name: bio-mechanism-pathway
description: Create or edit source-bound biological mechanism and pathway diagrams with editable SVG, real PNG/PDF previews, evidence locators, semantic interaction styles, uncertainty, and change records. Use for genes, proteins, complexes, receptors, compartments, signaling topology, pathway figures, or source-preserving SVG label edits. Do not use for statistical conclusions, experimental design, general paper writing, or decorative figures without scientific sources.
---

# Biological mechanism and pathway diagrams

Produce a reviewable mechanism statement, not merely an attractive image. The executing Agent performs source inspection and scientific judgment; scripts validate explicit decisions and render them deterministically.

## Required runtime procedure

### 1. Inspect actual inputs and preserve the contract

Read `/input/case.json`, `/input/task.md`, all supplied materials, `artifacts/figure-workorder.json` when relevant, and `environment/resources.yaml` when present. Read the actual PDF and source data rather than inferring content from labels. Use primary biological sources for mechanism claims and actual source data for charts.

Resolve the Skill directory from its installed location, normally `/skills/weekly-skill`. Run:

```bash
python /skills/weekly-skill/scripts/inspect_case.py \
  --case /input/case.json --input-root /input \
  --out /app/work/case-inventory.json
```

Preserve the discovered `output_contract` exactly. Work under `/app/work` and write final artifacts under `/app/output`. Save an honest partial `result.json` and available artifacts early, then improve them incrementally. Do not spend the budget attempting to discover hidden cases or expected answers.

For PDF sources, retain page numbers in extraction and render pages whose arrows, labels, or compartments matter. Record parsing failures separately from missing biological evidence.

### 2. Build the scientific evidence ledger

Before drawing, read `references/method.md` and `references/specification.md`. Extract:

- entity ID, exact and normalized names, aliases, species, entity type, compartment, and evidence;
- relation source, target, type, direction, certainty, and evidence;
- numeric fields and their declared visual mappings;
- required branches, feedback loops, source versions, and figure constraints.

Distinguish genes from proteins, complexes from family members, and cell types from compartments. Never merge entities solely because their labels match. Normalize a name only with source or authoritative nomenclature support and retain the original in the ledger.

Map only inspected relationships. Use `direction: unknown` with `certainty: uncertain` when direction is absent. Do not turn binding into activation, infer a receptor's transmembrane position, or invent expression, significance, confidence, or time points. Mark inference as `inferred`, not as a measured fact.

### 3. Write and validate the diagram specification

Create `/app/work/diagram_spec.json` using `references/specification.md`. Copy `case_id` exactly. Every entity and relation requires a precise evidence citation/locator. Prefer explicit normalized positions for multi-compartment or publication-sensitive layouts. Use `label_position` after visual review when an edge label conflicts with another element.

Declare numeric `node_color` or `node_size` scales and let the renderer generate the legend. Missing values remain neutral and generate warnings. Resolve any explicit-color/data-mapping conflict instead of maintaining two inconsistent encodings.

Run:

```bash
python /skills/weekly-skill/scripts/build_diagram.py \
  --spec /app/work/diagram_spec.json \
  --out /app/output --strict
```

Expected outputs are `diagram_spec.json`, `mechanism.svg`, `mechanism.png`, `mechanism.pdf`, and `manifest.json`. SVG text remains editable and semantic IDs identify entities and relations. Inspect errors, warnings, font glyph coverage, overlap checks, and export records. A partial manifest is useful evidence; never delete it to conceal a failure.

### 4. Perform scientific and visual review

Actually view the PNG and a rendered PDF page. Check:

- every entity and edge against the evidence ledger;
- direction, inhibition bars, modification labels, and transport endpoints;
- membrane, receptor, cytosolic, nuclear, branch, and feedback topology;
- generated legend against colors, line styles, sizes, and source values;
- text contrast, glyphs, clipping, overlap, and canvas readability.

Revise the specification and rerender when defects appear. XML parsing, PDF EOF, and PNG dimensions are not visual or scientific validation. Record remaining uncertainty and limitations honestly.

### 5. Preserve an existing SVG during label edits

For a source-preserving text edit, retain the original and run `edit_svg.py` with the existing semantic element ID, exact new label, reason, evidence, case ID, and change-log path. The script verifies non-target structure and records before/after values and hashes.

Then run `export_svg.py` to create new PNG/PDF files and inspect those previews. The editor handles one text label per invocation; for extensive graphical changes, edit the source-backed JSON specification and regenerate with a change record. Do not claim arbitrary source editing beyond this scope.

### 6. Assemble and validate the case result

Write `/app/output/result.json` with:

- every original `output_contract` field; the public synthetic interface lists `case_id`, `status`, `editable_source`, `export_artifact`, `content_map`, `compliance_checks`, and `exceptions`;
- exact `case_id` and honest `status`;
- main editable and exported artifacts;
- evidence/source locators and source versions;
- uncertainties and change records, using empty arrays only when accurate.

Use relative paths under `/app/output`. Follow `references/quality-checklist.md`, then run:

```bash
python /skills/weekly-skill/scripts/check_result.py \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --report /app/work/result-validation.json
```

Keep real SVG/PNG/PDF artifacts even if JSON validation fails. Repair the result against the actual contract rather than replacing it with a fixed schema.

## Failure handling

- **Missing material**: name the absent evidence and draw only supported content.
- **Biological ambiguity**: retain distinct entities or unknown relations and disclose the ambiguity.
- **Renderer/tool failure**: preserve partial outputs, report the failed backend, and try an already installed alternative without network-dependent installation.
- **Visual defect**: adjust positions, labels, fonts, or canvas and rerender; do not mark complete solely because files exist.
- **Contract mismatch**: report and repair the mismatch while preserving artifacts.

Use `complete` only when required deliverables and checks pass. Use `partial` for usable but limited results and `failed` when no required result is available. Never fabricate sources, numerical data, successful exports, baseline gains, scores, or traces.
