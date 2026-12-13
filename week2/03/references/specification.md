# Diagram specification

`build_diagram.py` accepts one UTF-8 JSON object. All coordinates are normalized to the main drawing area, with the origin at the lower left. Scientific content comes from the executing Agent's source-bound extraction; the renderer does not infer biological facts.

## Required structure

- `case_id`: copy exactly from the actual case.
- `title`: concise figure title.
- `entities`: non-empty array of biological entities.
- `relations`: array of interactions; use an empty array only for an explicitly source-bound entity map.
- `compartments`: optional array of normalized regions.
- `canvas`: optional `width_px` (default 1400), `height_px` (900), `dpi` (160), `background`, and `font_candidates`.
- `uncertainties` and `change_records`: arrays; keep them empty only when none exist.

## Entities

Required fields are `id`, `label`, `entity_type`, and `evidence`. `compartment`, `position`, `layout_rank`, `color`, `border_color`, aliases, species and numeric data fields are optional.

Use stable, unique, machine-readable IDs. The same visible label may occur for a gene and its protein only when their IDs and `entity_type` values remain distinct. `entity_type` has built-in styles for `gene`, `protein`, `receptor`, `complex`, `metabolite`, `cell_type`, and `other`.

`evidence` is either a precise source string or an object with `citation`, `locator`, and optional `version`. A locator should identify a PDF page, figure, table, section, data field, or JSON pointer. Do not cite a source that was not inspected.

Positions are `[x, y]` in `[0,1]`. Prefer explicit positions for publication-sensitive layouts. If omitted, entities are grouped by compartment and arranged by topology-derived `layout_rank`; inspect the resulting warning list and preview. A receptor is not automatically inferred to be transmembrane: its compartment and position must come from the source or be disclosed as uncertain.

## Compartments

Each compartment requires unique `id`, `label`, and `bounds: [x, y, width, height]`. Bounds must remain within the main drawing area. `color` and `evidence` are optional. Compartments are drawn in decreasing area order. Explicit entity positions outside their declared compartment generate a warning and must be corrected or explained.

## Relations

Required fields:

- `id`, `source`, `target`: stable relation ID and existing entity IDs.
- `type`: `activation`, `inhibition`, `binding`, `phosphorylation`, `ubiquitination`, `recruitment`, `transport`, `modification`, or `unknown`.
- `direction`: `source_to_target`, `bidirectional`, `undirected`, or `unknown`.
- `certainty`: `certain`, `inferred`, or `uncertain`; defaults to `certain` only when explicitly reviewed.
- `evidence`: precise citation and locator.

Optional fields are `label`, `label_position: [x, y]`, `feedback`, `curvature`, and `allow_self_loop`. Use `label_position` after visual review to move a label away from nodes or other edges. `P` and `Ub` labels are generated for phosphorylation and ubiquitination unless a source-supported label is supplied. Unknown direction must have `certainty: uncertain`. Uncertain relations are dashed and marked `?`. Binding is not automatically treated as directed.

## Data mappings and legend

The legend is generated from the actual entity and relation styles. Do not add a separate decorative legend that can diverge from the drawing.

`data_mapping.node_color` and `data_mapping.node_size` support numeric encodings:

```json
{
  "data_mapping": {
    "node_color": {"field": "expression", "label": "Expression (a.u.)", "vmin": 0, "vmax": 10, "cmap": "viridis"},
    "node_size": {"field": "confidence", "label": "Evidence confidence", "vmin": 0, "vmax": 1}
  }
}
```

Every mapped value must be finite and inside the declared range. Missing values use the default style and generate warnings. An explicit entity color combined with a mapped value is rejected as a legend conflict. Node size increases monotonically with the mapped value. These visual scales do not calculate statistics or establish scientific significance.

## Outputs and status

The builder writes `diagram_spec.json`, `mechanism.svg`, `mechanism.png`, `mechanism.pdf`, and `manifest.json`. SVG text remains editable and entities/relations receive semantic IDs. The manifest records evidence, uncertainty, source hashes, export checks, font glyph coverage, node overlap checks, and warnings.

`complete` means required files and machine checks passed. `partial` means usable artifacts exist but unresolved quality issues or failed exports remain. `failed` means the build could not produce the required export set. Machine checks never replace Agent visual review of the rendered PNG and PDF.
