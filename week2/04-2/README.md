# Source-bound Scientific Diagrams Skill

Reusable Skill for `challenge-9034312d` (Experimental Setup and Research Workflow Diagrams). It converts actual case materials into an entity–connection–step–flow intermediate representation (IR), editable layered SVG, real PNG/PDF exports, source mappings, page-level review records, and reproducibility evidence.

## What is new in v2

- Explicit `flows[]`, feed/split/join/recycle/waste roles, panel/stage modeling, quantities, and source-bound parameters.
- Source-file existence, hash, and exact text-excerpt checks.
- Direction-aware port validation, distinct parallel/reciprocal routes, obstacle-tested edge routing, endpoint/marker geometry checks, and critical-truncation failures.
- Native-vector apparatus/biological glyph library and machine-readable layout templates.
- Real 300+ dpi PNG export, complete PNG/PDF validation, renderer fallback/version records, and PDF font inspection when available.
- Source-preserving edits with existing tspan/comment/PI retention, non-target semantic comparison, and path-alias protection.
- Full `source_map.json` coverage counts, source-derived review targets, SVG/PNG/PDF page review/deviation logs, six-element/rigor audit, and two-run hash/diff evidence.
- Stronger output-contract type checks and rejection of SVG masquerading as a rendered export.

These are software capabilities demonstrated on synthetic local tests, not official-case quality gains or scores.

## Requirements

- Python 3.10+; deterministic generation/editing/validation use only the standard library.
- PNG/PDF export requires an already available backend: CairoSVG, Inkscape, rsvg-convert, or a Chromium-family browser. Nothing is installed at evaluation runtime.
- `pdfinfo` is required to certify PDF page count and SVG-matched geometry; `pdftoppm` supports the required PDF back-render review. `pdffonts` is recommended for measured embedded-font checks.
- Native scientific and visual review by the Agent is required; no script certifies scientific semantics.

## Directory guide

- `SKILL.md`: operating procedure and stage exit conditions.
- `references/ir-schema.json`: entity–connection–step–flow IR contract.
- `references/method.md`, `visual-spec.md`, `failure-playbook.md`: scientific, visual, and failure rules.
- `references/source-map-schema.json`, `export-check-schema.json`, `page-review-schema.json`: evidence formats.
- `assets/glyph_library.json`, `layout_templates.json`: reusable native-vector glyphs and layout semantics.
- `scripts/diagram_tool.py`: validate IR, generate SVG/evidence bundle.
- `scripts/edit_svg.py`: evidence-linked source-preserving SVG edits.
- `scripts/export_svg.py`: real 300+ dpi PNG/PDF export and verification.
- `scripts/table_to_series.py`: exact numeric table-to-series extraction.
- `scripts/review_template.py`: source-derived review target and blank per-page records.
- `scripts/repro_check.py`: independent two-run hash/diff comparison.
- `scripts/quality_audit.py`: six-element, geometry, provenance, export, reproducibility, and native-review audit.
- `scripts/case_tool.py`: early partial result, evidence/hash collection, finalization, and result audit.
- `scripts/validate_submission.py`: offline Skill package validator.
- `examples/minimal/`: explicitly synthetic end-to-end interface example.
- `tests/run_tests.py`: 42 synthetic regression tests, including evidence-tampering and geometry/export/editor negative controls.

## Minimal invocation

From the Skill root:

```bash
python3 scripts/diagram_tool.py run \
  --case examples/minimal/case.json \
  --ir examples/minimal/ir.json \
  --output /tmp/source-bound-v2
python3 scripts/export_svg.py \
  --input /tmp/source-bound-v2/synthetic-minimal-001.svg \
  --output-dir /tmp/source-bound-v2 \
  --formats png,pdf --dpi 300 \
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

The generation command intentionally returns a partial result. Actual native review of the three artifacts must be recorded before a completed result can be finalized. See `examples/minimal/README.md` for the full interface and included illustrative files.

## Reproduce local validation

```bash
python3 tests/run_tests.py
python3 scripts/validate_submission.py --root .
```

The tests use invented materials only. They do not run the official DeepSeek Harness, fixed cases, repetitions, or whiteboard comparisons.

## Reuse and maintenance

Add a glyph only as a generic abstraction with a clear scientific boundary; synchronize `assets/glyph_library.json`, `GLYPH_NAMES`, and `glyph_definitions()`, then add a render/edit/export test. Add layout semantics without embedding case-specific entities. When changing the IR, bump its schema/version, update the minimal example and all evidence generators, and run tests from two working directories. Keep source facts out of templates and never include official answers, binaries, caches, credentials, or personal paths in the Skill package.

## Limitations

The deterministic renderer is suited to clear schematic/layout generation, not exact redrawing of complex source-specific morphology. Native review must decide whether a generic glyph is adequate. Native Office internal-object editing is outside the SVG editor. Automatic geometry checks cannot prove that a route expresses the intended science. Export font checks depend on available tools, and cross-platform byte identity is claimed only for the deterministic IR/SVG evidence runs actually compared.
