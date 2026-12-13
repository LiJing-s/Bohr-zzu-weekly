# Source-bound scientific workflow

## 1. Inspect the actual case

Read `/input/case.json`, `/input/task.md`, the supplied papers, figure sources, chart data, and `environment/resources.yaml` when present. Run `inspect_case.py` before drafting outputs. Preserve the discovered `output_contract` exactly. Do not assume that a filename, topic label, or figure caption contains the needed mechanism.

For PDFs, use page-preserving text extraction and render relevant pages when layout, arrows, or subcellular locations matter. Read primary biological sources for mechanism claims. For charts, locate actual source data rather than estimating values from pixels. Record tool or parsing failures separately from absent evidence.

## 2. Build an evidence ledger before drawing

Create one record per entity and relation. Resolve gene/protein nomenclature, species, aliases, complexes, family members, cell types, and compartments without merging distinct IDs. Normalize labels only when the inspected source or an authoritative nomenclature record supports the mapping; retain the original label in the ledger.

For each relation, record source entity, target entity, relation type, direction, certainty, and exact locator. Distinguish direct statements from inference. If the source lacks direction, set `direction: unknown` and `certainty: uncertain`; do not convert a biochemical association into activation or transport.

## 3. Plan topology and encoding

Place compartments before entities. Check receptor/membrane, cytosol/nucleus, branch, and feedback relationships against the evidence ledger. Use explicit coordinates when automatic layout would obscure direction or cross compartments incorrectly.

Derive color, size, and line-style mappings from declared data fields. Every encoded channel needs a matching generated legend entry. Unknown or missing values must remain visually neutral and appear in warnings. Do not introduce expression values, significance, confidence, or time points absent from the source.

## 4. Render and preserve editability

Write `diagram_spec.json` and run `build_diagram.py --strict`. Save partial outputs early. Inspect `manifest.json`, SVG XML, PNG dimensions, and PDF structure. Then actually view the PNG and a rendered PDF page: check arrow endpoints, inhibition bars, labels, font glyphs, clipping, overlap, compartments, and legend agreement.

For an existing SVG, use `edit_svg.py` with a stable element ID and precise reason/evidence. Keep the original, write a new SVG, and run `export_svg.py`. The edit script compares non-target structure; it does not establish scientific correctness or visual quality.

## 5. Final case result

Write `/app/output/result.json` with every original `output_contract` field, exact `case_id`, honest `status`, source locators, uncertainties, and change records. Use relative artifact paths under `/app/output`. Include the editable SVG and actual PNG/PDF previews even when JSON validation fails.

Run `check_result.py`. A partial result must identify exactly which materials, fields, exports, or visual checks remain unresolved. Never invent a successful render, benchmark gain, source citation, score, or comparison with the baseline Agent.

## Failure classes

- **Material missing**: identify the required absent file or statement; produce only supportable elements.
- **Scientific ambiguity**: retain separate entities or unknown relations and disclose the ambiguity.
- **Tool failure**: preserve the specification and partial manifest, report the failed command/backend, and use an already installed alternative when available.
- **Visual defect**: revise positions, labels, font candidates, or canvas size and rerender; do not mark complete solely because files exist.
- **Contract mismatch**: preserve the actual contract and repair `result.json`; do not replace it with a convenient fixed schema.
