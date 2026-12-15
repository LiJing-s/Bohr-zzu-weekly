# Template rules: layouts, placeholders, what is never changed

## How the builder picks a layout

`build_deck.py` matches the plan's `role` / `layout_hint` against the template's layout **names**
(case-insensitive substring match), in this order:

| plan | tries these layout names | fallback |
|---|---|---|
| `title` | "title slide", then any layout with title + subtitle | layout 0 |
| `section` | "section", "title only", "title and content" | layout 1 |
| slide with a visual, or `two_content` / `picture` | "two content", "content with caption", "picture with caption", "comparison", "title and content" | layout 1 |
| everything else | "title and content", "content", "title" | layout 1 |

When a template uses other names (e.g. "标题和内容", "Layout 3"), the fallback picks the first
layout that has a title placeholder and a body placeholder. The build report records the layout
used per slide; if a wrong layout was chosen, set `layout_hint` or rename the hint.

## What is filled, and how

- Title placeholder ← `title` (first paragraph's run formatting kept; extra paragraphs removed).
- Body placeholder ← `bullets` (first paragraph cloned per bullet so the template's bullet style,
  indentation and font carry over). Font size is reduced in 2 pt steps, to a minimum of 12 pt, only
  when the estimated text height exceeds the placeholder; the report then flags `overflow_risk`.
- Figure: inserted into a second body placeholder when the layout has one; otherwise placed on the
  right 45 % of the slide and the body placeholder narrowed to the left half. Aspect ratio is kept;
  the picture is scaled down to stay above the source line. A caption (10 pt, italic) is placed
  under the picture.
- Chart / table: right half of the slide, native and editable, theme colours, 10–11 pt text.
- Source line: 9 pt text box at the bottom-left, "Source: p.5, Fig. 3 · p.6, Table 1".
- Speaker notes: `notes` text, then "Evidence:" with every source and quote, then slide uncertainty.
- No layout with placeholders → text boxes at fixed margins (0.5 in), fonts inherited from the theme.

## What is never changed

- Slide masters, theme fonts, colour scheme, footer/header placeholders, background graphics.
- Existing slides in edit mode that are marked `keep` (not even re-saved with new text).
- The template file itself (always read-only; the deck is saved under `/app/work/vN/`).

## Fallbacks and their honest reporting

| situation | behaviour | where it is reported |
|---|---|---|
| template missing / unreadable | default python-pptx template (4:3) | `build_report.template = null`, add `uncertainty` |
| no body placeholder on the chosen layout | text box in the content area | `body_in_textbox = true` |
| figure crop missing | no placeholder drawn; cite in text | `visual_status = missing_image` |
| chart/table creation fails | slide kept without the visual | `visual_status = chart_failed` / `table_failed` |
| slide count ≠ target | deck saved | `issues` entry; fix the plan or explain in `uncertainty` |

## Font policy

Never set a font name on slide text: inherited theme fonts are the template's own choice. Only
`render_check.py` reports fonts that are not installed on the rendering machine; the fix is to
report substitution in `uncertainty`, not to change the template's fonts.
