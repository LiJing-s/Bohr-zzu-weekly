# Template rules: fill placeholders, never rewrite the master

The organiser's template is the deliverable's frame. Its master, layouts, theme colours, fonts, logo, footer and title position are fixed; the deck must look like the institution's or conference's deck, not like a generic one.

## What `inspect_template.py` tells you

| Field | How to use it |
|-|-|
| `layouts[].name` | Names to put in `deck_spec.layouts` (hint → exact name) |
| `layouts[].placeholders` | Which idx is title, body, picture, table; their width/height in inches |
| `body_size_floor_pt` | Smallest size you may use for body text; inherited sizes are already at or above it |
| `theme_fonts` | The only font families allowed; never set another |
| `master_has_footer`, `master_has_slide_number` | Footer and numbering come from the master; do not add your own |

## Choosing a layout

Map each slide to one layout:

| Slide content | Layout to use | What goes where |
|-|-|-|
| Title slide | the template's title layout (title + subtitle placeholders) | title → title placeholder; authors/venue → subtitle |
| One claim + bullets | content layout (title + body) | claim → title; bullets → body |
| One claim + figure | picture layout if present, else content layout | figure → picture placeholder, or body area; caption under the figure; ≤ 2 bullets in the second body if the layout has one |
| One claim + table | table layout if present, else content layout | table at the content placeholder position; caption under |
| Section break | section layout | section title only |
| Backup | content layout | same rules as main slides |

If the template has a starting deck, load it with `--starting-deck` and list the slide indices to keep in `keep_existing`; new slides are appended.

## Filling placeholders

- Title placeholder: one paragraph, the claim. Do not add a second paragraph for a subtitle unless the layout has a subtitle placeholder.
- Body placeholder: one paragraph per bullet, level 0. Use level 1 only for a single sub-item under a bullet, never deeper.
- Picture placeholder: `insert_picture` keeps the frame's position, size and crop shape from the template.
- Footer, date and slide-number placeholders are not copied to slides by the scripts; they are inherited from the master at render time.

## Sizes and fonts

- Do not set font families. Sizes are inherited from the master's `titleStyle` and `bodyStyle`.
- The scripts set an explicit size only for captions and table cells, at `body_size_floor_pt`.
- If the inherited title size makes a two-line claim overflow, shorten the claim. Do not shrink the title.
- If a template uses several body sizes per level, the scripts inherit them; do not flatten them to one size.

## Long titles

1. Rewrite as one claim (≤ 2 lines). Move qualifiers ("on ImageNet-1K", "at 300 K") into the first bullet.
2. If the title still exceeds two lines, use the content layout's title placeholder and keep the title at one line plus a first bullet that completes it.

## Multiple figures side by side

- Use a layout with a picture placeholder and a second body, or two content placeholders; put one figure in each.
- If the layout has only one body, compose a single image file that stacks the figures vertically with captions (Pillow), and reference both labels in the evidence record.

## Large tables

- Select rows for the claim (≤ 8 rows, ≤ 6 columns). Full tables go to backup.
- Columns wider than the placeholder: shorten headers, keep values intact; never drop units to fit.

## Free elements (text boxes, pictures outside placeholders)

Allowed only when the layout lacks the needed placeholder. `build_deck.py` creates them only for captions under a picture or table placed inside the content placeholder area, and records each one in `build_log.json` under `free_elements`. `check_deck.py` reports them as `free_textbox` warnings. Keep the count low and list them in `result.json → change_log`.

## What counts as breaking the template

- Editing master or layout XML, theme colours or fonts (`master_modified` error).
- Setting a font family not in the theme (`font_not_in_theme` error).
- Moving or resizing the title placeholder, or adding a second title.
- Covering the logo, footer or page number with a picture or text box.
- Replacing the template's background with an image or colour.

If the task needs something the template cannot hold (for example a 12-row table on a 5-row layout), put the full version on a backup slide and say so in the change log.
