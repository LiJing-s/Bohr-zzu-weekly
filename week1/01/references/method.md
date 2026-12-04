# Extraction and verification method

## 1. Evidence model

Coordinates are PDF points with a top-left origin. Pages are physical and 1-based; printed page numbers are separate labels. Every native block retains `page`, `block_index`, `flow_index`, `loc`, `raw_text`, normalized `text` and a structural tag. `raw_text` follows native word order and is the verbatim text-layer evidence. Normalization may join lines, repair an end-line hyphen or annotate likely sub/superscripts; it never replaces the raw channel.

Evidence IDs have forms such as `p0008-b004`, `p0008-table-2` and `p0001-ocr-l003`. A key conclusion should cite an ID whose evidence object contains `source`, `page`, `locator` and a verbatim `quote`. OCR locators also carry line confidence. A source-backed absence is not an extraction failure; an unreadable source region is not a source-backed absence.

## 2. Reading order and structure

Poppler `-bbox-layout` supplies flows, blocks and lines. This avoids reclustering all page words by y coordinate, which can interleave columns and scramble prose. Native order is retained unless a block satisfies all of these mixed-column conditions:

1. at least two line groups with distinct horizontal starts;
2. adjacent column starts separated by at least 80 points;
3. each group covers a substantial portion of the block's vertical range.

The block is split by its existing lines. Only the contiguous affected region is ordered by column and then y. A large vertical gap, non-body block or new heading stops the region. Original mixed-block raw text is retained in `mixed_column_sources`; the intervention is recorded in `column_order_regions`.

Section headings require a numeric pattern with a textual title or a known section word. Large text alone is insufficient because scientific figures contain large labels. A numeric heading block can be paired with a title on the same baseline. Page numbers, running headers/footers, margin notes and footnotes remain in evidence but do not silently enter the main narrative.

Cross-page paragraph merging is intentionally not automatic. Merge only when the ending and beginning are syntactically continuous, no heading/caption interrupts, and both page locators are retained. Full-width figures, formulas and captions stay at their actual y positions.

## 3. Table reconstruction

Candidates are bounded by real table captions on the same physical page. A sentence such as “Table 2 summarizes …” is not a caption. When caption and table share one native block, the caption prefix is separated from table lines. Ruling lines are extracted per page, preventing cross-page phantom tables. Two vertical strokes alone may bound a merged blank cell and are not treated as a complete grid.

For text-only scientific tables, the method combines:

- the richest pre-data header/subheader rows as column anchors;
- repeated horizontal gaps between native lines on the same baseline;
- data rows to recover a blank corner-header anchor;
- whole native-line segments, rather than individual small superscript words, for cell assignment.

The grid retains raw cell text, normalized cell text, row/column indices and bboxes. Multi-row headers are flattened for Markdown and retained as rows/colspan hints in HTML. Long prose crossing several columns produces a merge candidate; unresolved blanks are marked, not automatically filled or merged. `confidence` is a heuristic review priority, not a probability of correctness. `needs_review=true` requires visual inspection before final success.

Continued tables require explicit evidence such as “continued”, repeated headers and compatible columns. Preserve `continues_from`/page locators when merging them in the task-specific layer. Do not merge unrelated same-numbered references to a table.

## 4. Formula and character fidelity

Likely scripts are annotated only for short/math bases with smaller, vertically displaced neighboring tokens. Raw text remains available. Radicals, stacked fractions, equations split across blocks, embedded font maps and Greek glyphs can be incomplete or ambiguous. All automatic formula candidates therefore have `needs_review=true` and `latex=null` until an Agent verifies the image.

A correct review records the physical page, block bbox and equation number. If LaTeX conversion is uncertain, provide raw text plus the region locator instead of guessing a semantically plausible equation. Keep superscript footnote markers distinct from exponents.

## 5. Scanned pages and OCR

A low character count marks `scanned=true`, meaning “little/no text layer”, not “OCR completed”. Rendering uses `pdftoppm`; OCR uses installed Tesseract language data and TSV output. TSV preserves block/paragraph/line order, word boxes and confidence. Automatic page segmentation (`psm 3`) is the default for multi-column scans. Low-confidence pages remain partial even when text was produced.

If OCR is unavailable, record the affected pages and continue with native pages. A scanned page with no OCR cannot support a verbatim quotation. Do not infer its content from surrounding pages.

## 6. Scope and limitations

- The generic assembler handles one extracted PDF per work directory. For multiple documents, use separate directories and synthesize the current task fields explicitly.
- Automatic table reconstruction is strongest for caption-bounded scientific tables with repeated rows. Borderless irregular layouts, nested tables and image-only tables need visual/manual correction.
- Figure captions and image boxes are evidence links, not figure understanding. Interpret a figure only after viewing it.
- Reference parsing preserves entries and locations; it does not verify external bibliographic metadata.
- Interface validation, compilation and public/synthetic tests do not establish hidden-case accuracy or a platform score.
