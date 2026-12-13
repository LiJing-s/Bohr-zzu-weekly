---
name: source-bound-scientific-diagrams
description: >-
  Create or edit source-grounded experimental apparatus diagrams, laboratory workflows, material-flow maps, technical-route figures, and data-bound scientific charts from papers, case materials, editable SVG/Office sources, or tabular data. Use when every scientific entity, connection, step, arrow, label, and data mapping must remain traceable to actual input evidence and the delivery must include editable sources plus real rendered exports. Especially suited to apparatus_and_technical_route workorders, figure reconstruction, and source-preserving diagram edits.
---

# Source-bound scientific diagrams

Produce a usable scientific figure **and its editable, reproducible evidence trail**. Do not substitute a textual description, a raster screenshot, or an attractive but unsupported schematic for the requested work.

## Scope and non-triggers

Use this Skill for experimental setups, process/sequence diagrams, material/energy/information flows, research technical routes, source-preserving figure edits, and charts based on supplied source data.

Do not use it merely to analyze numerical results, judge whether an experimental design is scientifically sound, write a paper, or adapt journal layout. Do not change scientific meaning to improve aesthetics. Native scientific judgment remains necessary; a schema/export pass is not proof of scientific correctness.

## Runtime contract takes precedence

Read the actual `/input/case.json`, `/input/task.md`, all supplied materials, and the accessible `environment/resources.yaml` before choosing a method. The original task and its `output_contract` define requested content, formats, dimensions, fields, and constraints. Copy `case_id` exactly. Never infer source content from a filename, topic label, or this Skill's synthetic example.

The evaluator may provide PDFs, images, Office files, existing SVGs, notebooks, CSV/JSON/NPZ data, or combinations. Inspect their real content with the listed tools. For PDFs, parse the actual PDF and render relevant pages when layout matters; do not assume an answer layer exists. Record actual source versions when supplied, otherwise use `null` or "not supplied" rather than inventing one.

Use `/app/work` for intermediate files and `/app/output` for final artifacts. Resolve Skill resources relative to `/skills/weekly-skill`, not the current directory. All scripts use Python's standard library unless an optional renderer is explicitly detected.

## Save an honest partial result first

Run:

```bash
python3 /skills/weekly-skill/scripts/case_tool.py init \
  --case /input/case.json --input-root /input --output /app/output
```

This creates `case_brief.json`, inventories actual inputs, observes the original contract fields, and saves a partial `result.json`. Replace the initial placeholders during finalization. If later work fails, update the partial result with the actual limitation instead of leaving a misleading success state.

Work within the case budgets. Spend model calls on source interpretation and visual/scientific review, not repeated boilerplate. Save validated IR and editable SVG before optional exports or refinements.

## Choose the actual work mode

| Evidence in the case | Required approach |
|---|---|
| New apparatus/workflow/route from text, PDF, or images | Extract a source-bound IR, validate it, render layered SVG, export and inspect |
| Existing SVG edit | Preserve the input, address stable element IDs, apply evidence-linked operations with `edit_svg.py`, render the edited SVG |
| Existing Office/slide/diagram source | Use the provided compatible editor/renderer; preserve native objects and text, save a new editable file and PDF/PNG previews. Do not claim the SVG-only script edited it |
| Chart from source data | Read the actual table/array; retain exact values and field mappings; generate data-series IR and an editable chart |
| Mixed apparatus and chart | Use distinct entity and chart layers with a shared source register; do not imply a quantitative mapping unsupported by data |

If the requested mode is ambiguous, follow the strongest explicit statement in `case.json`/`task.md` and disclose remaining ambiguity. Do not ask for missing scientific facts that can only be known by the case authors; mark them unknown and continue with an honest partial figure.

## Build the evidence model before drawing

Create `/app/work/ir.json` following `references/ir-schema.json` and the conventions in `references/method.md`.

1. Register each actual source once with a stable `id`, file path, precise locator, short evidence excerpt where useful, and supplied version.
2. Extract entities with source terminology and distinguish repeated components by their actual identifiers. Record interfaces/ports when the material supports them.
3. Record connections exactly as evidenced. `from` and `to` identify described endpoints; `direction=forward` means from→to and `reverse` means to→from. Use `unknown` rather than guessing an arrow. Dashed non-explicit relations require disclosure in `uncertainties`.
4. Record step order separately for each branch. Represent parallel branches explicitly and retain recycle/loop relations as connections; do not renumber them into a false linear sequence.
5. Put actual plotted numeric values in `data_series[].x/y`; they must be finite JSON numbers, never strings or null. Record axis labels/units, source fields, and any transformation actually performed. The renderer does not invent, interpolate, smooth, or silently transform data.
6. Link every entity, connection, step, and series to `source_refs`. A source mapping is not a license to infer missing connections.

For CSV/JSON tables, `table_to_series.py` can construct a numeric series fragment without retyping values. For NPZ or scientific arrays, use the available scientific Python environment and save the actual extraction/mapping script in `/app/work` for reproducibility.

## Validate, render, and preserve provenance

For a new diagram run:

```bash
python3 /skills/weekly-skill/scripts/diagram_tool.py run \
  --case /input/case.json --ir /app/work/ir.json --output /app/output
```

The command writes `validation.json`, `ir.validated.json`, `source_map.json`, `diagram.svg`, `render_report.json`, `changes.json`, and a partial `result.json`. It returns nonzero for missing evidence references, unknown endpoints, incompatible port directions, duplicate branch order, inconsistent chart axes, nonnumeric data, or case-ID mismatch. Correct the IR based on evidence; never silence an error by deleting an uncertain scientific relation without recording the change.

The SVG keeps text as text, native shapes as shapes, and separate title/connection/entity/annotation/chart/legend layers. `data-element-id`, connection IDs, and source references support later edits. The renderer may expand a crowded canvas and records this in `render_report.json`; it does not certify all semantic or visual judgments.

For an existing SVG, create `/app/work/edits.json` using actual source references and run:

```bash
python3 /skills/weekly-skill/scripts/edit_svg.py \
  --input /app/work/original.svg --operations /app/work/edits.json \
  --output /app/output/edited.svg --report /app/output/changes.json
```

Keep a copy of the original in `/app/output` when requested or useful for review. The editor refuses in-place overwrite and records before/after values. Unsupported native Office objects require the actual Office toolchain, not conversion to a bitmap.

## Export and inspect real artifacts

Detect an available renderer and request only formats required by the case:

```bash
python3 /skills/weekly-skill/scripts/export_svg.py \
  --input /app/output/diagram.svg --output-dir /app/output \
  --formats png,pdf --png-width 2400 --report /app/output/export_report.json
```

A missing renderer or failed export returns nonzero and writes an honest report. Never rename another file to `.png`/`.pdf`, paste base64 into JSON, or claim font embedding without evidence. `pdffonts` results are recorded when available. Plain SVG fonts are references, not embedded glyphs.

Inspect the actual rendered PNG, or render the PDF to PNG with the supplied PDF tool and inspect that. Check at minimum:

- exact entity names/counts and interface correspondences;
- upstream/downstream order, arrow direction, split/join, recycle paths, and termination;
- numeric labels and chart points against source data;
- legend style/color versus the actual marks;
- clipped/truncated text, overlaps, arrow ambiguity, blank canvas, Chinese glyph corruption, and requested dimensions/resolution.

If visual inspection reveals an error, modify the IR or evidence-linked edit operations, rerun validation/export, and append a truthful change record. Limit refinement to high-impact corrections within budget. Mechanical validation and scientific/native visual judgment are separate records.

## Finalize the original output contract

Prepare `/app/work/result-content.json` with the real `case_id`, `status`, `primary_result`, artifact list, sources, uncertainties, change records, and **every original `output_contract` field**. Add case-specific scientific judgment as a concise native assessment tied to the evidence; do not replace it with a literal source quote or "export passed". Then run:

```bash
python3 /skills/weekly-skill/scripts/case_tool.py finalize \
  --case /input/case.json --output /app/output --content /app/work/result-content.json
python3 /skills/weekly-skill/scripts/case_tool.py audit \
  --case /input/case.json --output /app/output
```

Use these status rules:

- `completed`: requested editable source and real required exports/previews exist, artifacts were inspected, all contract fields are populated, and no unresolved errors remain.
- `partial`: some useful artifacts exist but content, scientific certainty, editing capability, export, or review remains limited. Name each limitation and affected artifact.
- `failed`: no usable requested figure could be produced. Preserve diagnostics and explain the concrete blocker.

Declare artifacts by relative paths inside `/app/output`. Include at least the editable source, export/preview when available, source map or equivalent provenance, validation/render reports, and change records. A partial result with existing editable SVG is stronger and more honest than a false completed status.

## Failure handling

Follow `references/failure-playbook.md`. Distinguish missing material, ambiguous material, conflicting material, unavailable software, and execution failure. Do not collapse them into one generic warning. Keep unsupported elements out of the factual drawing or visibly mark them unknown and disclose them; never silently "complete" apparatus connections.

## Response

Briefly state the produced files, actual status, important uncertainties, and checks performed. Do not claim a benchmark score, official comparison gain, or successful official Harness run. The files under `/app/output`, not the response prose, are the case deliverable.
