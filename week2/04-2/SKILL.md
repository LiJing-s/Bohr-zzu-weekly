---
name: source-bound-scientific-diagrams
description: >-
  Create or edit source-grounded experimental apparatus diagrams, laboratory workflows, material-flow maps, biological mechanism schematics, technical-route figures, and data-bound scientific charts from papers, case materials, editable SVG/Office sources, or tabular data. Use for apparatus_and_technical_route workorders, figure reconstruction, source-preserving edits, and any task requiring an entity-connection-step-flow IR, editable layered SVG, real PNG/PDF exports, element-level provenance, and independently inspectable results.
---

# Source-bound scientific diagrams

Produce the requested scientific figure, editable master, real exports, and an inspectable evidence chain. Mechanical validity is not scientific correctness; native source interpretation and visual review remain mandatory.

## Scope and triggers

Use for experimental setups, assembly/interface diagrams, process sequences, material/energy/information flows, biological mechanism diagrams supported by primary sources, research technical routes, source-preserving SVG edits, and charts from supplied data. Do not use merely to analyze results, judge experimental soundness, write a paper, or adapt journal layout. Never infer scientific content from a filename, topic label, this synthetic example, or a generic glyph.

## Stage 0 — Identify the actual contract

Read `/input/case.json`, `/input/task.md`, all supplied materials, and accessible `environment/resources.yaml`. The actual case and original `output_contract` override examples and defaults. Copy `case_id` exactly. Work in `/app/work`; deliver in `/app/output`; resolve Skill resources relative to `/skills/weekly-skill`.

Save an honest partial result and input inventory before detailed analysis:

```bash
python3 /skills/weekly-skill/scripts/case_tool.py init \
  --case /input/case.json --input-root /input --output /app/output
```

Use provided PDF text, page-rendering, and OCR tools on the actual PDF/pages. Cache extracted text/page images in `/app/work`; do not repeatedly parse the same source or assume a pre-extracted answer layer. Record source versions only when supplied.

## Stage 1 — Parse materials and register evidence

Register each actual source once in `source_register[]`: stable `id`, actual `file`, precise `locator`/page, supplied `version`, and optional SHA-256/extraction method. A short `excerpt` for text formats must be an exact whitespace-normalized quotation. Relative source paths resolve from the case file directory, then `/input`.

For primary biological figures, distinguish what the paper establishes about identity, localization, molecular direction, activation/inhibition, and uncertainty. A glyph is only an abstraction; it cannot establish identity, morphology, quantity, or mechanism.

## Stage 2 — Build the entity–connection–step–flow IR

Create `/app/work/ir.json` using `references/ir-schema.json` and `references/method.md`. All four sections `entities[]`, `connections[]`, `steps[]`, and `flows[]` must be present, even when empty.

- **Entities:** preserve source names, repeated-component IDs, positive `quantity`, supported parameters/units, interfaces, and `source_refs`. Use `panels[]` for source-supported stages, compartments, or local regions.
- **Connections:** record exact endpoints and `direction`. `forward` means from→to; `reverse` means to→from. Use `unknown` without an arrow when evidence is insufficient. Mark `role` as `feed`, `split`, `join`, `recycle`, `waste`, or `discharge` only when supported.
- **Steps:** retain `order` within each `branch`, dependencies, labels, and milestones. Do not force parallel branches or loops into a false linear sequence.
- **Flows:** group every material/energy/information connection into a `flows[]` entry with matching kind and source references. Keep sequence/dependency relations distinct from physical flows.
- **Data:** put exact finite numeric values in `data_series[].x/y`, with source fields and axis units. No interpolation, smoothing, silent sorting, or imputation. Use `trajectory` when path order is meaningful; ordinary line charts require increasing x.

Inferred/uncertain edges and unknown directions must identify the affected element in `uncertainties[].affected_elements`. Do not silently complete unreported connections. Exit only after validation passes.

## Stage 3–5 — Map layout, encode visuals, generate editable SVG

Choose `layout_template` from `assets/layout_templates.json`; optional source-supported glyphs are listed in `assets/glyph_library.json`. Color and line style jointly encode relation kinds; inhibition uses a T-bar. Text remains text, shapes remain vector objects, and title/panel/connection/entity/annotation/chart/legend layers retain stable IDs.

```bash
python3 /skills/weekly-skill/scripts/diagram_tool.py run \
  --case /input/case.json --ir /app/work/ir.json --output /app/output
```

This writes `validation.json`, `ir.validated.json`, `source_map.json`, `{case_id}.svg`, compatibility copy `diagram.svg`, `render_report.json`, `changes.json`, and a partial `result.json`. Missing files/excerpts, bad endpoints/ports, duplicate orders, incomplete flow mappings, nonnumeric data, and case-ID mismatch return nonzero without publishing a new figure. Correct the IR from evidence; do not suppress an error by deleting an uncertain relation.

The source map covers entities, ports, connections, steps, flows, panels, annotations, and series with coverage/pass/warn/fail counts. The render report records node boxes and actual edge routes, directions, markers, and unrelated-node collisions. Critical truncation or collisions must be corrected before completion.

### Source-preserving SVG edit mode

Inspect actual stable IDs, copy the original into `/app/work`, and prepare evidence-linked operations. Never edit in place:

```bash
python3 /skills/weekly-skill/scripts/edit_svg.py \
  --input /app/work/original.svg --operations /app/work/edits.json \
  --output /app/output/edited.svg --report /app/output/changes.json
```

The editor preserves original bytes, existing text/tspan IDs, comments/PIs, and non-target semantics. It refuses drawing replacement through `set_text`, detached targets, unsafe CSS/references, and input/output/report aliases. Existing output requires an intentional `--overwrite`. Native Office objects require the actual Office editor/renderer; do not claim this SVG script edited them.

## Stage 6 — Export and audit real artifacts

```bash
python3 /skills/weekly-skill/scripts/export_svg.py \
  --input /app/output/{case_id}.svg --output-dir /app/output \
  --formats png,pdf --dpi 300 --report /app/output/export_check.json
```

Replace `{case_id}` with the actual safe master filename. Automatic mode probes CairoSVG, Inkscape, rsvg-convert, then Chromium-family browsers without installing anything. A failed backend is reported and the next available backend is tried. PNG width is increased when necessary to achieve at least 300 effective dpi; the exporter validates complete PNG chunks/IEND, PDF parse/EOF/page count, hashes, geometry, and `pdffonts` embedding when available. Plain SVG font declarations are not embedded glyphs.

Create source-derived review targets and blank page records:

```bash
python3 /skills/weekly-skill/scripts/review_template.py \
  --case /input/case.json --ir /app/output/ir.validated.json --output /app/output
python3 /skills/weekly-skill/scripts/repro_check.py \
  --case /input/case.json --ir /app/work/ir.json \
  --output /app/output/reproducibility.json
```

`gold_standard.json` is a source-derived review target, **not** an organizer whiteboard. Independently run the same input twice; retain actual hashes/diffs. Do not claim efficiency or quality gains without a fair recorded comparison.

## Native scientific and page-level review

Inspect the actual SVG, direct PNG, and PDF rendered back to an image. Populate `page_review.json` and `deviation_log.json` truthfully. For each page check:

1. entity names/counts, ports/interfaces, and panel membership;
2. step numbering/order, split/join/recycle/waste paths, arrow/T-bar direction, and attached endpoints;
3. numeric values/units and source-data agreement;
4. legend color/line-style mapping and uncertain-relation disclosure;
5. glyph/font integrity, clipping, ellipsis, overlap, detached arrows, and canvas overflow;
6. SVG/PNG/PDF consistency and editable text/layers.

Record observed evidence and every deviation by page/element with expected, observed, severity, resolution, and `resolved`. If a defect remains, revise IR/edit operations, rerun generation/export/reproducibility, and update review records. Do not mark a page passed without inspecting it.

Run:

```bash
python3 /skills/weekly-skill/scripts/quality_audit.py \
  --case /input/case.json --output /app/output
```

The audit checks six delivery elements, full source-map coverage, node/edge geometry, parallel/reciprocal routes, truncation, current export hashes, 300 dpi, two-run reproducibility, and native page review. It cannot replace scientific judgment.

## Stage 7 — Finalize the original output contract

Prepare `/app/work/result-content.json` from the partial result. Populate every original `output_contract` field with truthful case-specific content, including native scientific judgment rather than a literal source quote or “export passed”. Set `reproducibility.status` and `page_review.status` from actual records. After the real evidence exists, `case_tool.py collect` can gather it and compute artifact hashes; optional `--overrides` supplies remaining case-specific contract fields:

```bash
python3 /skills/weekly-skill/scripts/case_tool.py collect \
  --case /input/case.json --output /app/output --status completed \
  --overrides /app/work/result-overrides.json \
  --content-output /app/work/result-content.json
```

Omit `--overrides` when no additional fields are needed, or request `partial`. Collection does not certify completion.

Declare relative artifact paths and hashes for the editable master, PNG/PDF exports, validated IR, `source_map.json`, `validation.json`, `render_report.json`, `export_check.json`, `gold_standard.json`, `page_review.json`, `deviation_log.json`, `reproducibility.json`, `changes.json`, and `quality_audit.json` as applicable.

```bash
python3 /skills/weekly-skill/scripts/case_tool.py finalize \
  --case /input/case.json --output /app/output --content /app/work/result-content.json
python3 /skills/weekly-skill/scripts/case_tool.py audit \
  --case /input/case.json --output /app/output
```

- `completed`: all required source/edit/export work, contract fields, two-run evidence, six-element/geometry audit, and native SVG/PNG/PDF reviews pass; no unresolved errors/deviations.
- `partial`: useful artifacts exist but scientific certainty, content, editing, export, reproducibility, or review remains limited; name each limitation and affected artifact.
- `failed`: no usable requested figure could be produced; preserve concrete diagnostics.

A false `completed` is rejected. An honest partial editable SVG is preferable to a fabricated export or review.

## Failure handling and response

Follow `references/failure-playbook.md`. Distinguish missing material, ambiguity, conflict, unavailable software, and execution failure. Font discovery/substitution and renderer fallback must be recorded; never claim unavailable Office editing or font embedding. Preserve validated IR/SVG/source map/partial result under budget pressure.

Respond briefly with produced files, actual status, important uncertainties, and checks performed. Do not claim official Harness execution, whiteboard comparison, benchmark gains, or scores unless actually supplied by the platform.
