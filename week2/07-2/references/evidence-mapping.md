# Evidence mapping: verbatim rules, locators, uncertainty

## What counts as evidence on a slide

Every bullet, number, figure and chart value must trace to a location in the real input:
`page` (1-based PDF page), `locator` (section number, figure/table label, or "Abstract"),
`quote` (a verbatim snippet ≤ 200 chars copied from that page's text in `source/pages.jsonl`).

Rules:
1. Copy numbers exactly as printed, including decimals, units and uncertainty (±, %, p-values).
2. A derived number (difference, ratio, percentage change) must be labelled as derived in the bullet
   ("+5.5 points, derived from Table 1") and the inputs must appear on the cited page.
3. Quote captions verbatim; when translating a caption, keep the original in `notes`.
4. A figure you could not crop is cited by label and page only; never describe its content beyond
   what the text says.
5. If two sources disagree, show both with their locators and add an `uncertainty` entry.

## Locator format

`"Sec. 3.2"`, `"Fig. 3"`, `"Table 2"`, `"Abstract"`, `"p. 4, col. 2"` — combine with `page` as a number.
Up to 3 sources per slide appear in the on-slide source line; all appear in the notes and the map.

## Automatic numeric check

`write_result.py` scans every number on each slide (title, bullets, caption, chart values, table
cells) and checks that the token appears verbatim in the text of the cited page(s). Output per slide:
`verified_on_cited_page / numbers` and `not_found` tokens. Treat `not_found` as a stop signal:

- Typo or rounding → fix the plan to the paper's value.
- Derived value → label it as derived (rule 2) and list it in `uncertainty`.
- Number from a figure axis (not in text) → cite the figure and note "read from Fig. N axis".
- Token written differently (e.g. "0.5" vs "50%") → use the paper's form.

The check cannot prove correctness: a number present on the page may still be attached to the wrong
claim. Reading the cited quote is still required.

## Uncertainty wording

Write uncertainty as a statement a reviewer can act on, with the slide id:

- "s07: Fig. 4 is a raster image; values read from the axis are not verifiable, bullet cites Fig. 4 without numbers."
- "s03: caption translated from English; figure labels remain in English."
- "s09: 12-slide target reduced to 11 because Fig. 8 could not be cropped (see s08)."
- "source: pages 9–10 are scanned; OCR text used, numbers on those pages were checked against the rendered page image."

Do not write generic disclaimers ("results may vary"). Do not hide a known problem behind a status of
`complete`: use `partial` and name the gap.
