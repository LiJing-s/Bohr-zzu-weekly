# SYNTHETIC minimal example — NOT an official case result

This example uses invented material to demonstrate the v2 interface. It is not an organizer case, whiteboard, benchmark, or official result.

## Input

- `case.json`: synthetic case ID and illustrative JSON-Schema output contract.
- `material.md`: two paragraphs describing a reservoir, pump, reactor, sensor, controller, material/information flows, and two operating steps.
- `ir.json`: entity–connection–step–flow transcription with exact paragraph excerpts, stable IDs, ports, quantities, glyphs, and source references.

## Generate

From the Skill root:

```bash
python3 scripts/diagram_tool.py run \
  --case examples/minimal/case.json \
  --ir examples/minimal/ir.json \
  --output /tmp/source-bound-v2
```

The command returns a partial result and writes `synthetic-minimal-001.svg` plus a compatibility `diagram.svg`. It checks actual source-file existence and excerpts, IR relations, ports, steps, and flow coverage.

## Included illustrative text outputs

These files were produced by real synthetic runs and renamed as examples:

- `output.svg`: editable layered native-vector master with separate editable text, stable IDs, reusable glyphs, arrows, and source attributes.
- `result.example.json`: actual completed synthetic result with hash-bound artifacts and native scientific judgment.
- `source_map.example.json`: full entity/port/connection/step/flow/annotation mapping with coverage counts and SVG IDs.
- `validation.example.json`, `render_report.example.json`: source/mechanical checks and actual node/edge geometry.
- `export_check.example.json`: real CairoSVG 300+ dpi PNG/PDF export measurements and hashes. PNG/PDF binaries are deliberately excluded from the text-only Skill package, so the recorded paths resolve only in the original run directory.
- `gold_standard.example.json`: source-derived synthetic review target, not an organizer whiteboard.
- `page_review.example.json`, `deviation_log.example.json`: actual native inspection of this synthetic SVG/direct PNG/PDF back-render; no official review is claimed.
- `reproducibility.example.json`: real two-run comparisons across six deterministic artifacts.
- `quality_audit.example.json`: actual passed synthetic audit after native review.

Only selected text outputs are included. Artifact paths in renamed `.example.json` files refer to the command output directory, not to neighboring example files. The validation example's resolved source path is normalized to the package-relative synthetic material path. Do not use this scientific content to answer another case.

## Real export and evidence

```bash
python3 scripts/export_svg.py \
  --input /tmp/source-bound-v2/synthetic-minimal-001.svg \
  --output-dir /tmp/source-bound-v2 --formats png,pdf --dpi 300 \
  --report /tmp/source-bound-v2/export_check.json
python3 scripts/review_template.py \
  --case examples/minimal/case.json \
  --ir /tmp/source-bound-v2/ir.validated.json \
  --output /tmp/source-bound-v2
python3 scripts/repro_check.py \
  --case examples/minimal/case.json \
  --ir examples/minimal/ir.json \
  --output /tmp/source-bound-v2/reproducibility.json
```

No renderer is installed by the Skill. If none is available, preserve the SVG and partial status.

## Native review and finalization

Inspect actual SVG, direct PNG, and PDF rendered back to PNG. Populate `page_review.json`, `deviation_log.json`, and every original output-contract field with truthful case-specific observations. Then:

```bash
python3 scripts/quality_audit.py \
  --case examples/minimal/case.json --output /tmp/source-bound-v2
python3 scripts/case_tool.py collect \
  --case examples/minimal/case.json --output /tmp/source-bound-v2 \
  --status completed --content-output /tmp/source-bound-result-content.json
python3 scripts/case_tool.py finalize \
  --case examples/minimal/case.json \
  --output /tmp/source-bound-v2 \
  --content /tmp/source-bound-result-content.json
```

The finalizer rejects completed status for missing evidence, false PNG/PDF declarations, stale reproducibility, geometry errors, or incomplete native page review. The packaged completed example applies only to the actually inspected synthetic material.
