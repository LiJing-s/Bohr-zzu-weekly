# Method and intermediate representation

## Evidence boundary

The IR structures actual evidence; it is not a source of scientific facts. Every factual entity, interface, relation, step, flow, panel, annotation, and data series must resolve to an actual input source. User instructions can establish requested labels, layout, and export parameters, not an unreported physical connection or biological mechanism.

Use `explicit` only when material directly establishes the relation and direction. Use `inferred` for disclosed native interpretation and `uncertain` for insufficient/conflicting evidence. Inferred/uncertain relations are dashed. `unknown` direction has no arrow. Each such connection ID must appear in `uncertainties[].affected_elements`.

## Stable identity, quantities, and locators

Use original component/sample/stage identifiers where available. Do not merge same-type components. `quantity` is a positive integer supported by evidence; distinct interfaces or repeated units remain distinct entities/ports. Parameters preserve source names, values, and units without converting a schematic annotation into experimental data.

Good locators include `page 4, Methods, paragraph 2`, `Figure 2a, upper-left branch`, `sheet calibration, columns time_s and temp_C`, or `SVG element id=valve-label`. Text excerpts are exact whitespace-normalized quotations. For modified sources record original hash and before/after operation.

## Relations, ports, and flows

- `from`/`to` are evidence-described endpoints.
- `forward`: from→to; `reverse`: to→from.
- `bidirectional`: evidence-supported exchange in both directions, requiring bidirectional/unknown ports when ports are specified.
- `none`: supported association without a directed arrow.
- `unknown`: unsupported direction; no arrow and mandatory uncertainty.

Forward ports require from=out and to=in; reverse swaps these requirements. Material, energy, information, sequence, dependency, activation, inhibition, and association are distinct. Inhibition uses a T-bar. Spatial attachment alone is not material flow.

Every material/energy/information connection belongs to at least one `flows[]` entry of the same kind. Use connection `role` for evidence-supported `feed`, `split`, `join`, `recycle`, `waste`, or `discharge`. Do not infer a waste outlet merely to balance a diagram.

## Steps, branches, panels, and cycles

`order` is unique within a `branch`. Give parallel branches distinct names and retain dependencies/synchronization. `depends_on` references real step IDs. Panels represent source-supported stages, compartments, or local regions and have their own sources. Recycle/iterative loops remain explicit connections; automatic ranking may exclude cycle-closing edges without hiding them.

## Layout and geometry

Select `layout_template` from `assets/layout_templates.json`. Explicit positions are honored when every entity has one. Otherwise deterministic ranks place upstream entities before downstream where possible. Technical-route templates use step order; mechanism panels use panel order. Canvas/node height expands for wrapped labels, and actual geometry is recorded.

Connections receive deterministic lanes. Reciprocal/parallel routes must differ. Orthogonal candidates are tested against unrelated entity boxes; remaining collisions and any critical truncation block the quality audit. Native review still checks edge crossings, label placement, grouping, and whether visual grouping misrepresents science.

Glyphs in `assets/glyph_library.json` are generic editable vector abstractions. They do not establish identity, localization, morphology, quantity, or mechanism. Use source-specific drawing instead when faithful morphology is required.

## Quantitative charts

`x` and `y` are exact finite values to plot. `transform` documents a transformation already performed by a retained reproducible extraction script. Do not estimate values from a figure unless digitization is requested; then label estimates and uncertainty.

All series in one deterministic panel share axis semantics/units. Ordinary line charts require strictly increasing x. Use `trajectory` for meaningful non-monotonic path order. Grouped bars require identical x categories; zero values have zero-height bars. The renderer does not interpolate, smooth, impute, or silently reorder data.

`table_to_series.py` accepts CSV, arrays of JSON row objects, `{"rows": [...]}`, and equal-length JSON column arrays. Missing/non-numeric values fail rather than being imputed.

## Source-preserving edits

`edit_svg.py` supports `set_text` on text/tspan, safe `set_attribute`, `remove_element`, and `add_text`, each with source references and rationale. Existing tspans and their IDs are retained; unrelated semantic content is compared before/after. Original bytes are never overwritten. Structural operations re-index targets, and output/report aliases are refused.

## Review targets versus whiteboards

`gold_standard.json` is generated from the validated IR to support native checking. It is not an organizer whiteboard or hidden answer. `page_review.json` records actual observations on SVG, PNG, and PDF pages; `deviation_log.json` records expected/observed differences and resolution. `reproducibility.json` binds the exact case/IR/generator hashes and compares two independent runs. These records must describe real work, never a planned or assumed pass.
