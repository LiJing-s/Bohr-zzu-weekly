# Evidence and storyline gates

## The source ledger

Use one stable `source_id` per supplied document. Record both the PDF page index
(1-based physical page) and printed locator where available. Do not confuse them.
For every important item record:

- research question, method or result supported;
- exact section heading, figure/table/equation identifier and caption context;
- verbatim number/unit strings, comparison direction, sample/condition and
  statistical qualifier;
- `current_study`, `prior_work`, `schematic`, or `unclear` provenance;
- unresolved OCR, image extraction or interpretation uncertainty.

Short excerpts are evidence anchors, not material to be dumped onto a slide. When a
PDF has no usable text layer, use an available visual/OCR capability and mark low
confidence. A parser's output is not proof that text or fonts rendered correctly.

## Narrative order

Build the talk around the paper's own contribution:

1. unresolved problem and why it matters;
2. the precise gap or hypothesis;
3. method designed to close that gap;
4. strongest results in comparison-to-claim order;
5. limitations, scope and defensible conclusion.

This is a default logic, not a mandatory list of pages. Respect a fixed starting
deck, required sections, page cap and requested emphasis. Avoid background sections
that consume time without helping interpret a result. Do not upgrade association to
causation or a toy result to a general scientific law.

## Page-level gold and evidence map

For each slide, the gold representation is the **intended claim plus its supporting
source locators and allowed uncertainty**, not a screenshot of the generated slide.
It should make these checks possible independently:

- Does the visible title/claim match the supported contribution?
- Are number and unit literals unchanged?
- Does the figure/table label identify the intended source object?
- Are method names, groups, conditions and comparison direction retained?
- Is the point from this paper, prior work, a schematic, or uncertain?
- Does the speaker note add transition/emphasis/backup rather than repeat text?

Use `slide_gold.json` for this compact standard and `evidence_map.json` for detailed
page mappings. They are derived from current source material and must not be called
organizer whiteboards.

## Numeric and visual integrity

Copy numerical values, signs, precision and units literally into the ledger before
condensing prose. A rounded displayed value is allowed only if the exact value is
retained in notes/map and the rounding is not misleading. Never silently convert
percent to percentage points, change denominators or infer omitted sample sizes.

Preserve axis ranges and group labels when cropping source figures. Do not beautify
source data, regenerate plausible bars/points, or combine panels in a way that
changes meaning. A crop or omitted panel must be disclosed in the page/map. If only
a low-resolution figure is available, state the limitation instead of hallucinating
detail.

## Speaker notes

Notes should contain three useful elements:

- `transition`: why this page follows the previous one;
- `emphasis`: what the audience should notice and how to phrase the claim safely;
- `backup`: conditions, extra evidence, caveats or likely questions omitted visually.

Do not copy the title and bullets into all three fields. Notes must not introduce
new unsourced facts. Explicitly flag unknown answers rather than drafting a
confident response.

