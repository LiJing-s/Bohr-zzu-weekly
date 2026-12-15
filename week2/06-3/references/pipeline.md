# Pipeline: stage-by-stage procedure

Each stage lists what to read, what to write, the request budget, and the exit condition. Do not start a stage before the previous exit condition holds. Budgets assume the run limit of 64 model requests / 900 s; scripts cost no model requests.

## Stage 0 — Read inputs and the contract (1–2 requests)

Read: case file, `task.md`, `environment/resources.yaml`, the `execution-contract` and `interface-example` documents it lists, template, paper.

Write `/app/work/contract_fields.json`: `{"fields": [every field name in output_contract], "required": [...], "notes": "verbatim constraints from the contract"}`. Copy names exactly, including case and underscores.

Run:

```bash
python3 scripts/inspect_template.py <template.pptx> --out /app/work/template_report.json
python3 scripts/pdf_extract.py <paper.pdf> --out /app/work/paper_index/
```

Decide the deck shape. If `task.md` fixes the slide count, use it. Otherwise: title 1, problem and gap 1–2, method 2–3, results 2–4 (one key figure or table each), limitations 1, conclusion 1; backup slides after that.

Exit condition: you know the `output_contract` fields, the layouts and placeholders of the template, the body size floor, the paper's page count and caption list, and the slide limit.

## Stage 1 — Extract the storyline (2–4 requests)

Read `paper_index/text.txt` (abstract, introduction end, figure and table captions, results section openings, conclusion). Do not read the whole paper line by line; the captions and section openings carry the claims.

Write `/app/work/storyline.md` with these headings:

- **Problem** — what the paper attacks, in one sentence, with the section it is stated in.
- **Gap** — what prior work did not do, with the section or citation.
- **Core idea** — one sentence a listener can repeat.
- **Key results** — 2–4 items, each `[Result] — Figure/Table N, p. X — value verbatim`.
- **Limitations** — as stated by the authors (section/page); do not add your own.
- **Conclusion** — the authors' own claim, not a stronger one.
- **Main vs support** — mark each item `main` (goes on a main slide) or `support` (goes to notes or backup).

Exit condition: every item has a page or label; nothing is paraphrased into a stronger claim than the paper makes.

## Stage 2 — Build the evidence map and page plan (3–6 requests)

Write `/app/work/evidence_map.json` (`schemas/evidence-map.schema.json`, template in `templates/evidence-map-template.json`). One record per slide. For each record:

1. `claim`: one sentence in the deck language.
2. `source_refs`: the figure/table/equation/section/page and the PDF page. Add a `quote` ref when the claim rests on a sentence.
3. `key_facts`: every number, unit, name that will appear on the slide, copied character for character; `verbatim: false` only with a `note` (for example "rounded from 83.41%").
4. `figures`: `image` if a picture file exists under `/app/work/figures/`, else `reference_only`. Mark `is_schematic: true` for diagrams, pipelines and illustrations so they are never captioned as data.
5. `notes_plan`: what the speaker adds.

Figures: extract with `pdfimages -png -f P -l P paper.pdf /app/work/figures/figN` for raster figures, or render the page with `pdftoppm -f P -l P -r 200 -png` and crop the figure region if you can locate it. If neither works, use `reference_only` and record it.

Validate:

```bash
python3 scripts/pdf_extract.py <paper.pdf> --index /app/work/paper_index/paper_index.json --check-evidence /app/work/evidence_map.json
```

Exit condition: zero errors in `evidence_check.json`. Fix `unknown_label` by checking the paper's real numbering; fix `quote_not_found` by copying the sentence exactly.

## Stage 3 — Write slide content (4–8 model requests)

Write `/app/work/deck_spec.json` (`schemas/deck-spec.schema.json`) from the evidence map, in batches of 3–5 slides per request.

- `title`: the claim, ≤ 2 lines at the template title size (use `template_report.json` widths). Not "Results" — the result.
- `bullets`: 3–5 phrases, ≤ 12 words (≈ 20 CJK characters) each; no sentences copied from the paper.
- `picture` / `table`: from `figures` in the evidence map; `caption` keeps the paper's label and page: `Fig. 3 (p. 5): <caption, shortened>`.
- `source_line`: `Source: Fig. 3, p. 5` — goes into the body placeholder as the last paragraph if the template has no source placeholder.
- `notes`: per `notes-rules.md`.
- `layout_hint`: `title`, `section`, `content`, `two_content`, `picture`, `table`, `blank`.

Exit condition: every slide has an evidence record; counts within the limit; no bullet is a paragraph.

## Stage 4 — Build, render, check (0 requests)

```bash
python3 scripts/build_deck.py --spec /app/work/deck_spec.json --template <template.pptx> --evidence /app/work/evidence_map.json --out /app/work/deck.pptx
python3 scripts/check_deck.py /app/work/deck.pptx --template <template.pptx> --evidence /app/work/evidence_map.json --index /app/work/paper_index/paper_index.json --out /app/work/check_report.json
python3 scripts/render_preview.py /app/work/deck.pptx --template <template.pptx> --out /app/work/preview/
```

Look at two or three PNGs (title, one result, one table) to confirm what the numbers say. Fix by rule:

| Finding | Fix |
|-|-|
| `overflow` on title | Shorten to one claim; move the qualifier to the first bullet |
| `overflow` on body | Cut to 3 bullets; move the rest to notes or a backup slide |
| `tight_fit` | Shorten the longest bullet |
| `below_size_floor` | Remove the explicit small size; shorten text instead |
| `font_not_in_theme` | Remove the explicit font family so the theme applies |
| `figure_ref_mismatch` | Correct the label to the paper's numbering |
| `free_textbox` | Move the text into a placeholder if the layout has one; otherwise keep and log |
| `master_modified` | Rebuild from the template; never save from an editor that rewrites masters |

Rebuild and re-check after each fix. Exit condition: zero errors; warnings reviewed and either fixed or logged.

## Stage 5 — Assemble outputs (1–2 requests)

Copy to `/app/output`: `deck.pptx`, `preview/` (PDF + PNGs + `render_record.json`), `evidence_map.json`, `storyline.md`, `check_report.json`, `paper_index/paper_index.json`. Then:

```bash
python3 scripts/make_result.py --case <case file> --contract /app/work/contract_fields.json --evidence /app/work/evidence_map.json --check /app/work/check_report.json --render /app/work/preview/render_record.json --out /app/output/result.json
```

Fill the fields the script printed as `fields_left_null`, plus `status`, `uncertainty.notes`, `change_log`.

`status` values and when to use them:

| status | Meaning |
|-|-|
| `complete` | Deck opens, renders, passes all error checks, every slide has evidence, every contract field filled |
| `partial` | Deck opens and renders, but some checks failed, some slides lack a figure, or the slide limit forced cuts — say which |
| `failed` | No openable deck; say what blocked it |

`uncertainty` lists: estimates, non-verbatim values, figures shown by reference only, fonts substituted on this host, checks not run. `change_log` lists every rebuild with the finding that triggered it.

Exit condition: `result.json` parses, contains every contract field and `case_id`, and every artifact path in it exists under `/app/output`.
