---
name: sourcebound-biological-diagrams
description: >-
  Create, edit, audit, render and export evidence-bound biological mechanism diagrams,
  signaling pathways, gene/protein interaction figures, transmembrane and multi-compartment
  mechanisms, feedback or branching pathways, and source-preserving SVG figure edits. Use for
  生物机制图、通路图、信号转导图、分子相互作用图、细胞区室图、图例/箭头修订、可编辑 SVG 重绘,
  PDF/PNG/SVG export, and when entities, relations, source traceability or legend consistency
  must be independently checked. Do not use for decorative art, unsupported numerical claims,
  statistical analysis, or unverified mechanism inference.
license: MIT
version: 2.1.0
---

# Source-bound biological mechanism and pathway diagrams

Turn the **actual case materials** into an editable scientific statement, not a decorative
network. Work evidence-first: name and relation gates precede layout; export and reproduction
gates precede `result.json`. Never use filenames as scientific evidence and never guess a
direction, compartment, identifier, value or citation.

## Inputs, outputs and tools

- Read `/input/case.json`, `/input/task.md`, every declared material, and `output_contract`.
  Their names or locations may vary in another harness; discover actual files instead of
  assuming this exact layout. Cache PDF text/render/OCR results under `/app/work/cache/`.
- Put intermediates under `/app/work/` and actual deliverables under `/app/output/`.
- Write `/app/output/run_state.json` immediately with `case_id`, `status: in_progress`, the
  detected inputs and `missing_inputs`. Update it after each gate. On a blocked run, preserve
  this file and all valid partial artifacts; do not fabricate a successful `result.json`.
- Use the native PDF text/render/OCR, font discovery, inspection and Office/browser render
  tools declared by the runtime. Read `environment/resources.yaml` if present. Do not install
  or claim unavailable tools. Python scripts below require only the standard library;
  `jsonschema` and export programs are optional accelerators, never silent requirements.
- Resolve `TOOL` as `scripts/diagram_tool.py` relative to this SKILL.md, not the current
  directory. Read `references/protocol.md`, `references/scientific-rules.md` and
  `references/output-contract.md` before interpreting a nontrivial case.

The normal output set is `entities.json`, `relations.json`, `source_map.json`,
`layout_resolved.json`, `legend.json`, `{case_id}.svg`, `{case_id}.png`, `{case_id}.pdf`,
`audit_report.json`, `export_check.json`, `reproducibility.json`, `change_log.json`, and
`result.json`. The case contract takes precedence over extra files and field names.

## Mandatory workflow and exit gates

### 0. Identify the actual contract

Record the exact `case_id`, diagram/edit mode, source paths, requested dimensions/formats and
every original `output_contract` field. For an edit, copy the supplied source to work storage
and preserve its existing layer IDs, text and semantics unless the work order requests a
change. Never replace a source-preserving edit with a newly inferred diagram.
For this mode, use the **Source-preserving SVG edit branch** below for changed text; do not
regenerate unrelated geometry just to satisfy the new-diagram commands.

### 1. Extract evidence once

Inspect all textual, figure, table and supplementary evidence relevant to requested elements.
Register exact file, page/line/table/figure/region locator, source version and short evidence
excerpt in `source_map.json`. Use an authority only for naming or identity normalization, not
to invent a relation absent from the case. Separate source support from inference.

### 2. Normalize entities; stop on identity errors

Write `entities.json` using `schemas/entities.schema.json`. Distinguish `gene`, `protein`,
`complex`, `family`, `cell_type`, `compartment`, `process` and other supported types. Genes are
italic in SVG; proteins are not. Preserve original names, aliases, species and authority IDs.
Use separate state nodes for one molecule in two compartments and explain the `state` field.
Every numerical measurement needs its own real `source_ids`; otherwise omit the number.

### 3. Normalize relations; stop on semantic errors

Write `relations.json` using `schemas/relations.schema.json`. Use distinct semantics for
activation, inhibition, binding, phosphorylation, ubiquitination, recruitment,
transport/translocation, expression and modification. `binding` is not activation. Keep the
source-to-target direction stated by the evidence. Missing direction becomes
`type: unknown`, `direction: uncertain`, low confidence and a warning; never complete an
unknown edge by choosing a plausible arrow. Transport requires distinct `from_compartment`
and `to_compartment`. Explicitly mark a true directed feedback edge with `feedback: true`.

### 4. Build the complete evidence map and audit

Write `source_map.json` using `schemas/source_map.schema.json`, covering **every entity, every
relation and every custom visual encoding**. Then choose a layout from
`assets/layout_templates.json` and write `layout.json`. Run from the Skill root:

```bash
python scripts/diagram_tool.py audit \
  --case /input/case.json --entities /app/work/entities.json \
  --relations /app/work/relations.json --source-map /app/work/source_map.json \
  --layout /app/work/layout.json --out /app/work/audit_report.json
```

Do not enter layout while any `fail` issue remains. A `warn` issue must remain visible in
uncertainty and normally makes the final status `partial`.

### 5. Layout with biological constraints

Use explicit compartment IDs and let the renderer constrain nodes to their bands. Membrane
spanning receptors straddle the membrane; soluble proteins do not. Keep source→target flow,
parallel branches and marked feedback routes legible. Prefer fewer meaningful elements over
unsupported decoration. For dense figures, split meaningful modules, add a detail panel or
increase canvas size; never hide required entities or overlap labels.

Do not manually encode a number with color, size or stroke width unless a matching
`visual_encodings` rule, source-backed measurements and generated legend entries exist. The
legend is generated from actual entities/relations/encodings so it cannot silently drift.

### 6. Generate editable SVG, then real exports

```bash
python scripts/diagram_tool.py render \
  --case /input/case.json --entities /app/work/entities.json \
  --relations /app/work/relations.json --source-map /app/work/source_map.json \
  --layout /app/work/layout.json --out-dir /app/output
```

The SVG contains semantic `<g id>` layers, live `<text>` labels, named entity/relation groups,
and no rasterized stand-in. Inspect the text spelling, placement, relation endpoints, arrows,
compartments, branches, feedback and generated legend in a real preview before export.

```bash
python scripts/diagram_tool.py export \
  --case /input/case.json --entities /app/work/entities.json \
  --relations /app/work/relations.json --source-map /app/work/source_map.json \
  --layout /app/work/layout.json --out-dir /app/output --dpi 300
```

The exporter detects actual CairoSVG, rsvg-convert, Inkscape or ImageMagick availability and
records what happened. If none works, use a declared native Office/browser renderer on the
generated SVG, then run `inspect-export` with those real files. Do not claim success from an
SVG alone. PNG must provide effective resolution of at least the requested 300 dpi; PDF/SVG
must remain vector and PDF font embedding must be detected honestly.

```bash
python scripts/diagram_tool.py inspect-export \
  --svg /app/output/CASE_ID.svg --png /app/output/CASE_ID.png \
  --pdf /app/output/CASE_ID.pdf --dpi 300 --renderer 'native renderer NAME+VERSION' \
  --out /app/output/export_check.json
```

### 7. Prove reproducibility, then finalize

Run a fresh second render into temporary directories and write the actual hash comparison:

```bash
python scripts/diagram_tool.py reproduce \
  --case /input/case.json --entities /app/work/entities.json \
  --relations /app/work/relations.json --source-map /app/work/source_map.json \
  --layout /app/work/layout.json --out /app/output/reproducibility.json
```

Record only observed changes, rerenders, exports and human edits in `change_log.json`; do not
invent time savings or same-input baseline gains. Prepare `result.draft.json` with **all
original contract fields**, `case_id`, source/edit output paths, `sources`, `uncertainty`,
`change_log`, and no unverified status claim. Finalize only after export passes:

```bash
python scripts/diagram_tool.py finalize \
  --case /input/case.json --draft /app/work/result.draft.json \
  --audit /app/work/audit_report.json --export-check /app/output/export_check.json \
  --reproducibility /app/output/reproducibility.json \
  --output-dir /app/output
```

Copy the audited working `entities.json`, `relations.json` and `source_map.json` to output
without changing them. Confirm that all reported paths exist and inspect the final SVG, PNG
and PDF together. Report any residual limitation rather than passing it off as complete.

## Source-preserving SVG edit branch

Use this branch only for an actual editable SVG work order. Keep the original file untouched,
inspect its layers/text and write a source map for the evidence supporting each requested edit.
Create `edits.json` using `schemas/svg_edit.schema.json`. Each operation identifies one unique
current text string, optional containing `target_id`, replacement, reason and real source IDs.
The tool does not infer scientific wording; the Agent remains responsible for the correction.

```bash
python scripts/diagram_tool.py edit-svg \
  --source /app/work/original.svg --edits /app/work/edits.json \
  --source-map /app/work/source_map.json \
  --out-svg /app/output/CASE_ID.svg --edit-report /app/output/edit_report.json \
  --reproducibility /app/output/reproducibility.json
python scripts/diagram_tool.py export-svg --svg /app/output/CASE_ID.svg \
  --out-dir /app/output --dpi 300
```

The edit gate verifies exact case identity, registered evidence, unique matches, preservation
of all named IDs, non-text geometry/styles and unrelated title/description, then performs two
actual edits for hash comparison. Named child text IDs are never collapsed. If the file is not
SVG, or the requested geometry/arrow change exceeds this constrained branch, use a suitable
native editable-document tool and document a separate before/after structural comparison; if
preservation cannot be demonstrated, return partial rather than claiming this gate passed.

For this branch pass `--audit /app/output/edit_report.json` to `finalize`; its edit-operation
summary is the specialized audit. Export with `export-svg`, or use a declared native renderer
plus `inspect-export`. All other uncertainty, output-contract and file-existence gates remain.

## Failure handling

- **Missing material or direction:** state exactly what is missing, use uncertain placeholders
  only when useful, lower confidence and return partial work; never infer the missing claim.
- **Entity ambiguity:** list candidate types/IDs, evidence and confidence; do not collapse a
  gene, protein, complex, family, cell type and compartment into one convenient node.
- **Source/figure conflict:** preserve the source-supported interpretation, identify the
  conflict with locators and request confirmation instead of silently reconciling it.
- **Fonts/glyphs missing:** discover and record actual fallbacks; keep text editable. Chinese
  headings, legends and notes require a Chinese-capable font across every rendering path.
- **Export failure:** retain SVG and audit files, record the actual error, then try a declared
  alternate renderer and `inspect-export`. Never fabricate PDF/PNG or font-check results.
- **Unreadable density:** increase spacing/canvas, use modules or a magnified detail; run the
  same audits again. Do not drop branches or relabel relations just to make the figure neat.

## Reuse and self-check

`README.md` documents installation-free usage and maintenance. `examples/minimal/` is a
synthetic interface fixture, **not a scientific mechanism or official test answer**. Run:

```bash
python scripts/self_test.py
python scripts/check_submission.py --root . --stage A
```

Version: 2.1.0. Style sources and reusable defaults are in `assets/`; no network access,
private files, hidden tests, precomputed official answers or binary resources are required.
