# Source-Bound Scientific Diagrams

A reusable Agent Skill for source-grounded experimental apparatus diagrams, workflows, material/energy/information flows, research technical routes, source-preserving SVG edits, and charts generated from actual tabular data.

The central contract is: **no unsupported scientific entities or relations, editable masters rather than screenshots, real exports rather than renamed files, and evidence sufficient for independent review.**

## Package map

- `SKILL.md`: trigger conditions, runtime sequence, scientific judgment, and status rules.
- `references/ir-schema.json`: documented IR shape.
- `references/method.md`: evidence, identity, direction, branches, chart, and edit conventions.
- `references/visual-spec.md`: visual encoding, typography, export, and review rules.
- `references/failure-playbook.md`: distinct handling for missing, ambiguous, conflicting, unavailable, and failed operations.
- `scripts/diagram_tool.py`: IR validation, deterministic layered SVG/chart generation, source map, and partial case bundle.
- `scripts/edit_svg.py`: non-destructive, evidence-linked edits to existing SVG element IDs.
- `scripts/table_to_series.py`: exact numeric extraction from CSV/JSON into chart-series fragments.
- `scripts/export_svg.py`: optional real PNG/PDF export and signature/font checks.
- `scripts/case_tool.py`: early partial result, final contract audit, and artifact existence checks.
- `scripts/validate_submission.py`: frontmatter, UTF-8, path, resource-limit, and package checks.
- `examples/minimal/`: explicitly synthetic end-to-end invocation and generated SVG/result evidence.
- `tests/run_tests.py`: local synthetic smoke and failure-path tests.

## Requirements and installation

Python 3.10 or later is sufficient for IR validation, SVG generation/editing, table extraction, and JSON audits. These functions use only the Python standard library and need no network access.

PNG/PDF export requires one renderer already present in the execution environment: CairoSVG, Inkscape, rsvg-convert, or a Chromium-family browser. `pdffonts` is optional for PDF font-inspection output. The Skill does not install these dependencies and never reports an unavailable renderer as successful.

For the contest runtime, the organizer installs the package at `/skills/weekly-skill`; no separate installation command is required. For another Agent runtime, copy the complete directory into that runtime's Skill scan location and load `SKILL.md`. Keep internal relative paths intact. No machine-specific paths or credentials are required.

## Invocation

After loading the Skill, ask the Agent to create or edit the desired source-bound figure and provide the actual source files. A representative request is:

> Read the supplied Methods PDF and apparatus list. Create the specified apparatus and material-flow figure, preserve every reported component and direction, provide editable SVG plus PNG/PDF, and map key elements to source pages.

A source-preserving edit request is:

> Change only the labels and arrow attributes supported by the supplied revision note in the existing SVG. Preserve the original and other layers, and provide a before/after record plus rendered previews.

A nearby request that should **not** trigger this Skill is:

> Fit these measurements and decide whether the proposed reactor design is scientifically valid.

That request is data analysis/experimental evaluation rather than source-bound drawing.

## Minimal executable example

From the Skill root:

```bash
python3 scripts/diagram_tool.py run \
  --case examples/minimal/case.json \
  --ir examples/minimal/ir.json \
  --output /tmp/source-bound-minimal
```

The example material and all values are synthetic and are not an official case or benchmark result. See `examples/minimal/README.md` for inputs, outputs, and export/finalization commands.

## Runtime outputs

A new-diagram run writes an honest partial bundle first:

| File | Purpose |
|---|---|
| `diagram.svg` | Layered editable master with stable IDs and source-reference attributes |
| `ir.validated.json` | Exact IR used for rendering |
| `source_map.json` | Element-to-source mapping and registered evidence |
| `validation.json` | Mechanical consistency results; scientific semantics explicitly remain native review |
| `render_report.json` | Actual canvas, layout, editability, font status, and render warnings |
| `changes.json` | Generation/edit records |
| `result.json` | Case ID, truthful status, primary result, artifacts, sources, uncertainties, changes, and original contract fields |

After real export and visual/native scientific review, populate all original contract fields and use `case_tool.py finalize`. `completed` requires both an editable source and a real export/preview; otherwise use `partial` and name the limitation.

## Method summary

1. Inventory and read actual inputs; observe the original task/output contract.
2. Save a partial result early.
3. Register sources and construct the entity–port–connection–step–data IR.
4. Validate source references, endpoints, port directions, branch order, and numeric arrays.
5. Generate layered SVG or apply non-destructive source edits.
6. Export with an actually available renderer and inspect real previews.
7. Correct high-impact scientific/visual defects, preserve change records, and audit the final contract.

This fixed sequence reduces omitted provenance, unsupported connections, missing editable masters, and false export claims. Any quality/efficiency gain must be measured on actual comparable runs; no official gain is asserted by this package.

## Limitations

- The deterministic editor handles SVG, not native Office internals. Office tasks require the runtime's compatible Office editor/renderer.
- Automatic layout is intentionally simple and deterministic; complex dense graphs may need evidence-preserving manual rank/position adjustments.
- One chart panel requires shared axis semantics. Bar and line/scatter series cannot be mixed by the deterministic renderer.
- SVG font-family declarations do not embed fonts. Availability and rendering must be checked in the target environment.
- Mechanical checks do not establish scientific correctness. Native source interpretation and visual review remain required.
- The official DeepSeek Harness, hidden cases, whiteboards, and official comparison runs are not included and are not executed by local tests.

## Maintenance and independent self-check

Keep `SKILL.md`, references, examples, and scripts synchronized. Preserve stable IR schema semantics and output IDs. Add regression tests for every corrected script defect. Use only synthetic or authorized examples in the package; never add formal case answers or hidden-test artifacts.

Run:

```bash
python3 tests/run_tests.py
python3 scripts/validate_submission.py --root .
```

Tests use temporary directories, return nonzero on failure, and do not contact the platform. `VALIDATION.md` records the actual local test scope and known unverified conditions for the packaged version.
