# plan.json schema (v1)

The plan is the only place where slide content is written. `build_deck.py` validates it and refuses
to run on a missing `id`, `role`, `title`, `notes` or `sources`.

## Top level

```json
{
  "deck": {
    "title": "Deck title (title slide)",
    "subtitle": "One line under the title (optional)",
    "thesis": "One sentence the whole deck argues (used as result summary)",
    "language": "en | zh | ...",
    "audience": "e.g. group meeting / reviewers / defense committee",
    "mode": "new | edit",
    "template": "/input/template.pptx",       // new mode, optional
    "base_deck": "/input/start.pptx",         // edit mode
    "slide_count_target": 12                  // integer from the case, optional
  },
  "slides": [ ... ],
  "uncertainty": ["anything not verified, one item per line"]
}
```

## Slide object

| field | required | content |
|---|---|---|
| `id` | yes | `s01`, `s02`, … unique |
| `role` | yes | `title` `section` `background` `gap` `question` `method_overview` `method_detail` `setup` `result` `discussion` `limitation` `conclusion` `references` `other` |
| `title` | yes | the page claim, ≤ 14 words, no trailing period |
| `bullets` | no | 2–4 strings, ≤ 22 words each; `[]` for title/section slides |
| `layout_hint` | no | `title` `section` `content` `two_content` `picture` `blank` — a hint; the builder picks the nearest template layout |
| `visual` | no | one of the objects below, or `null` |
| `notes` | yes | 60–120 spoken words |
| `sources` | yes | list of `{"page": 5, "locator": "Sec. 3.2 / Fig. 3 / Table 1", "quote": "verbatim snippet ≤ 200 chars"}` |
| `priority` | no | `must` (default) or `optional` — optional slides are trimmed first |
| `claim` | no | free-text restatement used only in the evidence map |
| `uncertainty` | no | slide-level caveats, copied into notes and result |
| `op`, `target` | edit mode only | see `edit-mode.md` |

## Visual objects

**Figure crop** (preferred when `captions.json` has an `image` for the figure):

```json
{"type": "figure", "ref": "Figure 3", "image": "source/figures/p005_Figure3.png",
 "caption": "<caption text copied verbatim from the paper>",
 "source": {"page": 5, "locator": "Fig. 3"}}
```

`image` is relative to `/app/work`. If the figure has no crop (`image` is `null`), do **not**
write a figure object: cite it in a bullet ("Fig. 5 shows …") and add an `uncertainty` entry.

**Native chart** (only when the values are copied from one table/sentence):

```json
{"type": "chart", "chart": "bar | line", "title": "Accuracy (%)",
 "categories": ["Baseline", "Ours"],
 "series": [{"name": "Accuracy (%)", "values": [88.2, 93.7]}],
 "caption": "Redrawn from Table 1", "source": {"page": 6, "locator": "Table 1"}}
```

**Table** (≤ 6 rows, ≤ 5 columns):

```json
{"type": "table", "header": ["Method", "Acc.", "Hours"],
 "rows": [["Baseline", "88.2", "—"], ["Ours", "93.7", "4.6"]],
 "source": {"page": 6, "locator": "Table 1"}}
```

Keep values as strings exactly as printed (units, %, decimals). The numeric check compares each
number on the slide (title, bullets, caption, chart values, table cells) with the text of the cited
page; a mismatch is listed in `evidence_map.md` and must be fixed or explained.
