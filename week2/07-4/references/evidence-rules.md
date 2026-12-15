# Evidence rules

## What a slide may claim

Every claim, point, number, figure and chart value traces to the real input through
`evidence`: `page` (1-based PDF page), `locator` (section, figure/table label or
"Abstract"), `quote` (verbatim snippet ≤ 200 chars copied from `paper/pages.jsonl`).

1. Copy numbers exactly as printed, with decimals, units and uncertainty (±, %, p).
2. A derived number (difference, ratio, change) is labelled "derived" in the point and its
   inputs must appear on the cited page.
3. Captions are quoted verbatim; a translated caption keeps the original in `notes`.
4. A figure without a crop is cited by label and page only; its content is described only
   as far as the paper's text describes it.
5. Conflicting sources are shown together with locators and listed in `uncertainty`.

## The automatic number check

`pg_verify.py` extracts every number from claim, points, caption, chart values and
table cells, and checks that it appears verbatim in the text of the cited page(s).
Result per page: `numbers_total`, `numbers_not_found`. A `not_found` token is a stop
signal:

| cause | fix |
|---|---|
| typo or rounding | correct the spec to the paper's value |
| derived value | label as derived, keep inputs on the cited page, list in `uncertainty` |
| read from a figure axis | cite the figure and note "value read from Fig. N axis, not in text" |
| different notation (0.5 vs 50%) | use the paper's form |

The check cannot prove that a number belongs to the right claim — read the quote.

## OCR sources

When `paper/index.json` warns of a scanned PDF, OCR the pages with the environment tool,
rebuild `pages.jsonl`, and in `uncertainty` write which pages are OCR-derived and that
numbers from those pages were checked against the page image.

## Writing uncertainty

One concrete, actionable statement per line, with the page id:

- "p. 7: Figure 4 is a raster image; its values are not readable, the page cites Fig. 4 without numbers."
- "p. 3: caption translated to Chinese; figure labels remain in English."
- "p. 9: 12-page target reduced to 11 because Figure 8 could not be cropped (see p. 8)."
- "source: pages 9–10 are scanned; OCR text used, numbers verified against the page image."

No generic disclaimers. A known gap means status `partial`, never `complete`.
