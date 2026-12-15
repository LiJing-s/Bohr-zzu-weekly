# pages.json — the page-level spec (页级金标准)

The spec is the single source of slide content. `pg_build.py` refuses a page without
`n`, `role`, `claim`, `evidence`; `pg_verify.py` later compares the real deck to it.

```json
{
  "deck": {
    "title": "Deck title", "subtitle": "optional", "language": "en",
    "audience": "reviewers", "mode": "new",
    "template": "/input/template.pptx",        // new mode
    "base_deck": "/input/start.pptx",          // edit mode
    "slide_count": 12,                          // integer from the case, optional
    "thesis": "One sentence the whole deck argues",   // checked by coverage.main_line
    "skip_roles": false                         // true only when the case forbids question/result/limitation pages
  },
  "pages": [ { "n": 1, "...": "..." } ],
  "uncertainty": ["one concrete statement per line"]
}
```

## Page object

| field | required | content |
|---|---|---|
| `n` | yes | 1-based page number in the final deck order |
| `role` | yes | `title` `section` `background` `gap` `question` `method` `setup` `result` `discussion` `limitation` `conclusion` `references` `other` |
| `layout` | no | `title` (title + subtitle), `section`, `text` (title + bullets), `visual` (title + bullets + figure/chart/table), `blank`; default `visual` when `visual` is set, else `text` |
| `claim` | yes | the one sentence the slide argues; becomes the slide title (≤ 14 words) |
| `points` | no | 2–4 strings, ≤ 22 words each; `[]` for title/section pages |
| `evidence` | yes | list of `{"page": 5, "locator": "Sec. 3.2 / Fig. 3 / Table 1", "quote": "verbatim ≤ 200 chars"}` |
| `visual` | no | see below |
| `notes` | no | 60–120 spoken words |
| `uncertainty` | no | page-level caveats (also written into the notes) |
| `op`, `target` | edit mode | `keep` / `replace` / `delete` / `insert_before` / `insert_after`, `target` = base page number |

`replace` rewrites the title and body of the target page and **removes the page's
old pictures, charts and tables** before placing the new `visual` (if any), so no
stale figure survives an edit; the build log records `removed_visuals`.

Every base page that an edit does not change needs **no** entry: the verifier treats
all pages not named by an operation as implicit keeps and checks them against the
base deck.

## Visuals

```json
{"kind": "figure", "ref": "Figure 3", "file": "paper/figures/p005_Figure3.png",
 "caption": "<caption copied verbatim from the paper>"}
{"kind": "chart", "style": "bar", "categories": ["Base", "Ours"],
 "series": [{"name": "Accuracy (%)", "values": [81.5, 90.3]}], "caption": "Redrawn from Table 1"}
{"kind": "table", "header": ["Stage", "Acc."], "rows": [["Base", "81.5"], ["Final", "90.3"]], "caption": "From Table 1"}
```

`file` is relative to `/app/work`. Use `chart`/`table` only when every value is copied
from one table or sentence and that page is in `evidence`. The caption is drawn under
the visual with the paper page number.

## What the verifier checks against this spec

| spec field | check on the real slide |
|---|---|
| `claim` | slide title equals it (whitespace/punctuation-normalised) |
| `points` | each appears in the slide body |
| `visual.kind` | a picture / chart / table shape exists |
| `evidence` | notes contain `p.<page> <locator>` and every quote |
| numbers | every number in claim/points/caption/chart/table appears verbatim in the cited page text |
| `op: keep` (and implicit keeps) | slide text identical to the base deck |
| six elements | `coverage`: main line (thesis + question/result/limitation), page structure, figure/table citation, narrative order (question → method → result, limitation → conclusion), template integrity, export render |
