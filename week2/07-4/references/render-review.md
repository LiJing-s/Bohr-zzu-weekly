# Reading the render report and the previews

`pg_render.py` exports the deck with LibreOffice to `deck.pdf`, rasterises every page
to `slide-N.png` and writes `render_report.json`.

| code | meaning | fix (in the spec) |
|---|---|---|
| `render_failed` | soffice could not convert within 240 s | retry once with a fresh `--out`; otherwise deliver the `.pptx` with status `partial` and the error in `uncertainty` |
| `page_count` | PDF pages ≠ slides | rebuild; if persistent, record it |
| `blank` | a page has almost no ink | fill it or delete the page |
| `edge_ink` | > 8 % of ink within 1.5 % of the slide border: text leaving its box or a clipped picture | shorten points, move detail to notes, shrink the visual, or switch `layout` |
| `bounds` | a shape extends past the slide | fix its `layout` / points; the report names the shape |
| `fonts` | fonts named in the deck are not installed; the renderer substitutes them | keep the template's fonts; record the substitution; inspect glyphs |
| `raster_check_skipped` | Pillow failed | inspect every preview manually |

## Coverage (`page_check.json → coverage`)

| element | ok when | if not |
|---|---|---|
| `main_line` | `deck.thesis` present and the pages include a question/gap, a result and a limitation/discussion page (decks ≤ 5 pages or `skip_roles` exempt) | add the missing page or set `thesis` |
| `page_structure` | every page has a role and a claim | fix the spec |
| `figure_citation` | some page has a visual or cites a figure/table | add the figure page |
| `narrative_logic` | question/gap before method before results; limitation before conclusion | reorder pages |
| `template_constraint` | masters/layouts/theme XML identical to the template | rebuild from the untouched template; never edit masters |
| `export_render` | `render_report.json` of this deck is `ok` | fix render issues, re-run verify |

`complete_ok` = all pages pass + no element false. In edit mode `main_line` and
`narrative_logic` are `null` (judged on changed pages only).

## Look, then decide

Open the previews of every flagged page, every figure page, the title page and two
random content pages:

1. Title on one or two lines, inside its box, in the template's style.
2. Points inside the body box; the last line clear of the source line.
3. Figure readable at slide size, not stretched, caption directly under it.
4. Chart axes labelled, legend when ≥ 2 series, values as in the spec.
5. Colours and fonts look like the template (no fallback font on titles, no dark-on-dark).
6. Source line readable and not overlapping a template footer.

## Stop rule

Stop when verify is `all_pass`, render is `ok` and the visual check passes, or after two
fix rounds. Anything left goes to `uncertainty` with the page id and the preview path.
