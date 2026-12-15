# Source-bound Biological Diagrams Skill

Version 2.1.0 adds topology-aware rows, geometry/density gates, actual input integrity
manifests (`diagram_tool.py inventory`), distinct node-size legends, independent SVG/PDF font
reports, and final-result hash binding. See CHANGELOG.md for the focused fixes.

## What it provides

A reusable Agent workflow plus a deterministic, standard-library Python renderer for
biological mechanisms and pathways. It adds five practical controls that ad-hoc drawing often
lacks: typed entity/identity normalization, typed relation endpoints, compartment-constrained
layout, source-derived data/legend encodings, and auditable editable SVG/export/reproducibility
records. These are capabilities and checks, not claimed benchmark gains.

## Dependency and path policy

- Python 3.9+ for the audits, SVG generation, integrity checks and self-tests. No pip install
  is needed for these operations.
- Export uses a real installed renderer: CairoSVG (command or module), `rsvg-convert`,
  Inkscape, or ImageMagick. The tool prints the selected implementation and actual errors.
- `pdffonts`, `pdfinfo` and `fc-match` are optional inspection aids. Absence is recorded, not
  converted into a successful check. Use runtime-provided Office/browser rendering as a
  fallback, followed by `inspect-export`.
- Resolve every resource relative to the installed Skill directory. No author-home paths,
  private files, downloads or implicit network calls are used.

## Minimal call

From the installed Skill root:

```bash
python scripts/diagram_tool.py render \
  --case examples/minimal/case.json \
  --entities examples/minimal/entities.json \
  --relations examples/minimal/relations.json \
  --source-map examples/minimal/source_map.json \
  --layout examples/minimal/layout.json \
  --out-dir /tmp/sourcebound-demo
```

Expected illustrative files: `synthetic-minimal-001.svg`, `layout_resolved.json`,
`legend.json` and `audit_report.json`. These are generated example outputs, not biological
conclusions or official case results. Export and reproduce by replacing `render` with `export`
or `reproduce` as shown in SKILL.md. `export` uses `--out-dir` and `--dpi`; `reproduce` uses
`--out /tmp/sourcebound-demo/reproducibility.json`.

For a real case, the Agent reads the work order and evidence and creates the five JSON inputs;
the example is only an interface demonstration. Never copy its DEMO entities into a real case.

## Input and output overview

| File | Responsibility |
|---|---|
| `entities.json` | Stable ID, canonical/original names, type, species, compartment, aliases, authority IDs, states and sourced measurements |
| `relations.json` | Source/target, exact relation semantics, direction, evidence, feedback and transport compartments |
| `source_map.json` | Source registry plus entity/relation/legend element coverage, locators, versions, checks, confidence and notes |
| `layout.json` | Canvas, ordered compartments, automatic/custom layout constraints and source-backed visual encodings |
| `{case_id}.svg` | Deterministic, semantic, layered vector source with editable text |
| `layout_resolved.json` | Actual coordinates, dimensions and styles used in the SVG |
| `legend.json` | Actual entity/relation/evidence/data styles represented on the canvas |
| `audit_report.json` | Machine-readable pass/warn/fail issues and source coverage |
| `export_check.json` | Renderer/version, output hashes, dimensions, effective DPI, vector/font checks and limitations |
| `reproducibility.json` | Hash comparison from two actual fresh renders |
| `result.json` | Original output contract fields plus evidence, actual outputs, status, uncertainty and change/reproduction records |

The JSON Schema files describe the authoring contract. The internal validator also performs
cross-file checks that JSON Schema alone cannot: source coverage, measurement attribution,
transport compartment matching, membrane placement, feedback cycles, legend references and
two-run hashes.

## Editing rules

For a source-preserving edit, inspect the supplied SVG/draw.io/Office file first. Preserve its
identifiers and unrelated layers/text. Make requested text or relation changes in the editable
source, record before/after values in `change_log.json`, rerender actual PNG/PDF previews, and
run export checks. If an input format cannot be safely edited with available tools, keep the
original untouched and report the unsupported operation rather than claiming preservation.

For SVG text changes, `diagram_tool.py edit-svg` enforces this branch mechanically: it takes
`--source`, `--edits`, `--source-map`, `--out-svg`, `--edit-report` and `--reproducibility`.
Use `schemas/svg_edit.schema.json` for the work order. The original is never overwritten;
unique text matches, source IDs, all named IDs and non-text geometry/styles are checked, and
two real edits must produce identical hashes. Run `export-svg --svg EDITED.svg --out-dir DIR`
for the edited source. Pass the resulting `edit_report.json` as the specialized `--audit`
input to `finalize`. Geometry/arrow edits and non-SVG documents need an appropriate native
editor plus explicit before/after evidence; do not pretend the text-edit gate covers them.

## Scope and limits

This package validates internal consistency and evidence coverage; it does not prove a
biological mechanism is true. Native scientific judgment remains responsible for choosing the
correct entities, interpreting relation language and resolving source conflicts. Built-in
automatic layout is intentionally conservative. Complex bespoke illustrations may require
manual coordinates and a real visual inspection. External identifiers must be looked up and
cited in the case source map, not guessed. No baseline score, accuracy gain or efficiency gain
is asserted by this repository; same-input comparisons belong to the evaluation platform.

## Maintenance

1. Keep changes standard-library compatible and deterministic; no timestamps or random IDs in
   SVG or resolved layout.
2. Add unit coverage for each new scientific audit rule and include a negative example.
3. Run `self_test.py`, a real export inspection when a renderer is available, and
   `check_submission.py` before archiving.
4. Update `CHANGELOG.md`, style/template versions and examples together.
5. Never add official test cases, generated formal answers, traces containing credentials,
   binary documents, caches or symlinks to the Skill resources.
