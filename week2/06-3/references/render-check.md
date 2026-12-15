# Render checks: what the exported PDF and PNGs must show

The `.pptx` is the deliverable; the PDF and PNG previews prove that it opens and looks right on a machine other than the author's. `render_preview.py` produces them with LibreOffice and poppler and writes `render_record.json`.

## What to look at

Open at least four PNGs: the title slide, one figure slide, one table slide, the conclusion. Check:

| Check | Pass | Fail |
|-|-|-|
| Page count | `render_record.page_count_matches == true` | PDF has fewer or more pages than slides |
| Fonts | `pdf_fonts` are the theme families; `theme_fonts_missing_on_host` empty | Substituted fonts, different weights, missing glyphs (boxes) |
| Text fit | No text touching or crossing a placeholder border; no ellipsis | Overflow, clipped words, tiny auto-shrunk text |
| Template identity | Logo, footer, page number, title position and colours as in the template | Missing footer, moved title, changed palette |
| Figures | Figure fills its frame without distortion; axis labels legible at 80 dpi | Stretched, cropped labels, blurry |
| Captions | Under the figure, label and page present | Caption on top of the figure or absent |
| Bullets | Bullets from the master's list style; indentation consistent | Default round bullets when the template uses dashes, or none |
| Notes | Present in the notes pane for every slide | Empty notes pane |

## Reading `render_record.json`

- `status: ok` — PDF exported, page count matches, one PNG per slide.
- `status: partial` — exported, but page count or PNG count differs; open the PDF to see which slide is broken.
- `pdf_export_failed` / `no_libreoffice` — no preview; deliver the `.pptx` with `status: partial` and say the preview could not be produced.
- `steps[].elapsed_s` — export time; a jump between runs usually means a broken shape.

## Fonts across machines

PowerPoint on Windows/macOS, Keynote and LibreOffice each resolve missing fonts differently. The deck is therefore built without explicit font families, so every run inherits the theme's fonts. On a host that lacks them, LibreOffice substitutes; the substitution is recorded, not hidden. `pdffonts` lists the fonts actually embedded in the PDF, which is the evidence for "fonts were substituted" or "fonts were preserved".

## Re-export after every change

Any rebuild of `deck.pptx` must be followed by `render_preview.py` again; `render_record.json` carries no timestamp of its own, so the `change_log` entry for the rebuild references the new record. Delete stale PNGs from `preview/` before re-rendering when the slide count decreased.

## CJK text

Theme fonts may lack an East Asian family. If the deck language is Chinese and the theme's `ea` font is empty, the scripts still do not set a font; the renderer uses its default CJK font and `render_record.theme_fonts_missing_on_host` reports the gap. Record it under `uncertainty`; do not set a font family in the deck.
