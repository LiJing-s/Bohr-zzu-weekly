# Render checklist: reading `render_report.json`

`render_check.py` converts the real deck with LibreOffice, rasterises every page to
`render/slide-N.png` and writes `render_report.json`. Issues carry a `code`; fix in this order.

| code | meaning | fix |
|---|---|---|
| `render_failed` | soffice could not convert | retry once with a fresh `--out`; if it persists, deliver the `.pptx` with `status: partial` and the error text in `uncertainty` |
| `page_count_mismatch` | PDF pages ≠ slides (hidden/ corrupt slide) | rebuild; if persistent, note it |
| `blank_page` | a page has almost no ink | fill or delete the slide (`priority: optional` first) |
| `ink_at_edge` | > 8 % of ink within 1.5 % of the slide border: text runs out of its box or a picture is clipped | open the preview; shorten bullets, move detail to `notes`, shrink the figure, or change `layout_hint` |
| `shape_out_of_slide` | a shape extends past the slide | resize/move (the builder reports the shape name) |
| `fonts_not_installed` | fonts named in the deck are missing on the render machine → substitution | keep the template's fonts; record the substitution in `uncertainty` and inspect the preview for glyph loss |
| `build_issue` | an issue inherited from `build_report.json` (overflow risk, missing figure, slide count) | see `template-rules.md` fallbacks |

## Look, then decide (the script cannot see)

Open the previews of: every flagged slide, every figure slide, the title slide, and two random
content slides. Confirm with your eyes:

1. Title on one or two lines, inside the title box, same style as the template.
2. Bullets inside the body box; last line not touching the source line.
3. Figure readable at slide size (not a thin sliver, not stretched), caption directly under it.
4. Chart axes labelled, legend present when ≥ 2 series, values match the plan.
5. Colours and fonts look like the template (no black-on-dark, no fallback font on titles).
6. Source line present and readable (9 pt is small on purpose; it must not overlap the footer).

If the template has its own footer/page-number placeholder, make sure the source line does not sit
on top of it: move the source line up by editing `source_line` top offset only if the preview shows
overlap, and record the change.

## Stop rule

Stop iterating when `ok` is true and your visual check passes, or after two fix rounds. Remaining
issues go to `uncertainty` with the slide id and the preview path.
