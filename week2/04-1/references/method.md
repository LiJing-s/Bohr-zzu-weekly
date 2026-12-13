# Method and intermediate representation

## Evidence boundary

The IR is a transcription and structuring layer, not a source of scientific facts. Every factual entity, interface, relation, step, and data series must resolve to an actual input source. A user instruction can be registered as the source of requested labels, layout, or export parameters. It cannot establish an unreported physical connection.

Use `explicit` only when the material directly establishes the relation and direction. Use `inferred` for a native scientific interpretation supported by cited evidence, and `uncertain` when the material is insufficient or conflicting. Inferred/uncertain edges are dashed and must be disclosed. When the task demands a factual diagram with no speculative overlay, omit the unsupported edge and record the omission instead.

## Stable identity and locators

Use the original component/sample/stage identifier as `id` when available; otherwise create a short stable ID tied to a registered source, not to drawing order. IDs remain stable across revisions. Do not replace two same-type components with one generic box.

Good locators include `page 4, Methods, paragraph 2`, `Figure 2a, upper-left branch`, `sheet calibration, columns time_s and temp_C`, or `SVG element id=valve-label`. For a modified source, record both the original file hash when available and the before/after operation.

## Relations and direction

- `from`/`to`: endpoints as described in the evidence.
- `forward`: arrow from `from` to `to`.
- `reverse`: arrow from `to` to `from`; use only if this representation is clearer than swapping endpoints.
- `bidirectional`: supported exchange in both directions, not a substitute for unknown direction.
- `none`: supported association without a directed arrow.
- `unknown`: direction is not established; no arrow is drawn and an uncertainty is required.

`material`, `energy`, `information`, `sequence`, and `dependency` are semantically distinct. Color and line style both encode connection kind. Do not use a material arrow to show a merely spatial attachment.

Ports are optional but useful when the material specifies interfaces. An outgoing connection must use an `out`, `bidirectional`, or explicitly `unknown` source port; the target must use `in`, `bidirectional`, or `unknown`. A mismatch is an error, not something to hide by deleting the port.

## Steps, branches, and cycles

`order` is unique within a `branch`. Give parallel branches distinct branch names while retaining their actual synchronization/dependency connections. Represent recycle or iterative loops as explicit connections; do not add fictitious duplicate terminal steps just to make the layout acyclic. The renderer excludes cycle-closing edges from automatic rank assignment but keeps them visible.

## Layout

Explicit positions are honored when every entity has one. Otherwise, a deterministic layered layout ranks upstream nodes before downstream nodes where possible. Crowded canvases may expand; the actual size is recorded in `render_report.json`. Native review must still check whether line crossings or grouping obscure the science.

Keep label wording faithful. Long labels may be visually truncated with an ellipsis; the complete label remains in IR, source map, and SVG title. Prefer revising canvas/layout over accepting truncated critical labels. Do not reduce font size below legibility to conceal overflow.

## Quantitative charts

`x` and `y` are the exact numeric values to plot. The renderer does not apply `transform`; that field documents a transformation already performed by a reproducible extraction step. Save that step in the work/output evidence when a transformation was required. Do not estimate values from a figure unless the task explicitly requests digitization; then mark values as estimates, record the digitization method, and include uncertainty.

All series in one deterministic panel must share axis semantics and units. Use separate panels for incompatible axes. Bar and line/scatter modes are not mixed by the deterministic renderer. Data provenance must name the actual columns/fields, not merely the file.

`table_to_series.py` accepts CSV, arrays of JSON row objects, `{"rows": [...]}`, and equal-length JSON column arrays. Example:

```bash
python3 scripts/table_to_series.py \
  --input /input/measurements.csv --x time_s \
  --series temperature=temp_C --label 'temperature=Temperature' \
  --x-label 'Time (s)' --y-label 'Temperature (°C)' \
  --source-id src-measurements --locator 'CSV columns time_s and temp_C' \
  --output /app/work/series-fragment.json
```

Merge the returned source entry and series into the case IR. Missing/non-numeric values cause failure instead of silent interpolation.

## Source-preserving edit operations

`edit_svg.py` supports `set_text`, safe `set_attribute`, `remove_element`, and `add_text`. Each operation requires source references and a rationale. Example:

```json
{
  "operations": [
    {
      "op": "set_text",
      "target_id": "valve-label",
      "value": "Valve V2",
      "source_refs": ["src-method-p3"],
      "rationale": "The actual Methods paragraph identifies this valve as V2."
    }
  ]
}
```

The input is never overwritten. Text, shapes, and unrelated layers remain XML/SVG objects. `set_text` replaces child tspans in the targeted text element but preserves its other attributes; the change report records this. Native Office editing is outside this SVG script and must use the provided Office tools.
