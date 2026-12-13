# Bio Mechanism Pathway Skill

A reusable, source-bound Skill for creating and editing biological mechanism and pathway diagrams. It converts an evidence-reviewed JSON specification into layered, editable SVG plus real PNG/PDF previews, while retaining evidence locators, uncertainty, change records, and export checks.

The Skill is intended for scientific diagram generation and source-preserving SVG label edits. It does not perform statistical analysis, infer missing mechanisms, write papers, or create decorative illustrations detached from source material.

## Package contents

- `SKILL.md`: Agent trigger, execution procedure, failure handling, and final output rules.
- `scripts/inspect_case.py`: inventories actual inputs and discovers `output_contract` without a fixed case schema.
- `scripts/build_diagram.py`: validates the specification and writes SVG, PNG, PDF, normalized JSON, and a provenance manifest.
- `scripts/edit_svg.py`: changes one identified SVG text label, preserves the original, and verifies non-target structure.
- `scripts/export_svg.py`: exports an edited SVG with an available local backend and records file/raster checks.
- `scripts/check_result.py`: validates `result.json` against the discovered contract and checks runtime fields and artifact paths.
- `scripts/check_submission.py`: checks contest resource limits, UTF-8 text, frontmatter, syntax, caches, and tokens.
- `scripts/self_test.py`: runs synthetic positive and failure cases; it does not use official cases.
- `references/`: scientific workflow, specification, and validation scope.
- `assets/`: explicitly synthetic minimal input and interface example.

## Dependencies

Python 3 and Matplotlib are required for new diagram generation. The SVG builder otherwise uses the Python standard library. Pillow is optional for the external exporter's raster-content heuristic.

For editing an existing SVG and exporting it again, `export_svg.py` tries installed CairoSVG, `rsvg-convert`, Inkscape, LibreOffice plus `pdftoppm`, then ImageMagick. No backend is installed automatically. A missing required export is reported as partial/failed. Use `pdftotext` and `pdftoppm` for page-preserving PDF inspection when available.

All script paths are resolved relative to the installed Skill directory. Runtime inputs, work files, and outputs remain separate.

## Minimal synthetic example

The following example is **synthetic and is not an official case or a validated biological mechanism**:

```bash
python scripts/build_diagram.py \
  --spec assets/example_spec.json \
  --out /tmp/bio-mechanism-example \
  --strict
```

Expected files are `diagram_spec.json`, `mechanism.svg`, `mechanism.png`, `mechanism.pdf`, and `manifest.json`. The manifest records machine checks and uncertainty. Actual visual inspection remains necessary.

For an official runtime case, use the installed Skill path and actual input files:

```bash
python /skills/weekly-skill/scripts/inspect_case.py \
  --case /input/case.json --input-root /input \
  --out /app/work/case-inventory.json

python /skills/weekly-skill/scripts/build_diagram.py \
  --spec /app/work/diagram_spec.json --out /app/output --strict

python /skills/weekly-skill/scripts/check_result.py \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --report /app/work/result-validation.json
```

The Agent must create `/app/work/diagram_spec.json` from inspected sources and preserve every field of the actual `output_contract`; the builder does not replace scientific extraction or contract-specific result assembly. The public synthetic interface lists `case_id`, `status`, `editable_source`, `export_artifact`, `content_map`, `compliance_checks`, and `exceptions`. Also retain the task-required sources, uncertainties, and change records. Read `artifacts/figure-workorder.json` when supplied.

## Source-preserving label edit

```bash
python scripts/edit_svg.py \
  --input /app/work/original.svg \
  --output /app/output/mechanism.svg \
  --element-id entity:receptor:label \
  --new-label ReviewedLabel \
  --reason "Reason supported by the inspected material" \
  --evidence "Citation, page/figure/section, version" \
  --case-id ACTUAL_CASE_ID \
  --change-log /app/work/change.json

python scripts/export_svg.py \
  --svg /app/output/mechanism.svg \
  --out-prefix /app/output/mechanism \
  --report /app/work/export-checks.json
```

The editor is deliberately limited to one existing text label per invocation. It does not claim arbitrary graphical editing. More extensive changes should be represented in the JSON specification and regenerated, with a corresponding change record.

## Output and failure semantics

- `complete`: required exports and machine checks passed, with disclosed source-supported uncertainty where applicable.
- `partial`: usable artifacts exist, but a required export, glyph, overlap, or other quality issue remains.
- `failed`: the required result could not be produced. Preserve the specification and manifest to make the failure inspectable.

Missing material, ambiguous biology, renderer failure, and contract mismatch are reported separately. No script fabricates missing values or converts unknown direction into an arrow.

## Validation and maintenance

Run:

```bash
python scripts/self_test.py --work /tmp/bio-skill-tests
python scripts/check_submission.py .
```

The synthetic suite covers repeated generation, linear topology, branches, feedback, multiple compartments, unknown direction, ambiguous names, valid numeric encodings, mapping conflicts, missing direction, invalid targets, label editing, re-export, and result-contract pass/fail behavior. See `references/validation.md` for the authoring-time scope and limits.

When changing the schema, update the specification, synthetic example, tests, and this usage guide together. Re-run both commands above and visually inspect PNG plus a rendered PDF page before release.

## Known limits

The builder is a deterministic schematic renderer, not an automated biological knowledge base. Automatic layout requires visual review, and complex publication layouts may need explicit coordinates. File-level checks do not prove scientific correctness. Official fixed-case outcomes, baseline-relative gains, platform scores, and GitHub public-access status are not asserted by this package.
