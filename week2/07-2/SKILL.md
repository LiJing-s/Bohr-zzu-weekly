---
name: weekly-skill
description: >-
  Build or edit an academic presentation (PPT / slides / 演示稿 / 幻灯片) from a research paper or
  research material and a master/layout-based template, keeping every number, figure and claim
  traceable to the source page. Use when a task asks to turn a paper, PDF, results or outline into
  slides, a deck, a talk, 组会/开题/答辩/评审 slides, to compress/translate/re-audience slide
  content, to insert paper figures or redraw a table as a chart, or to check the exported rendering
  of a deck. Produces an editable .pptx, speaker notes, a page-level evidence map, PDF/PNG
  previews, a render check report and result.json.
license: MIT
compatibility: Python 3.8+ with python-pptx and Pillow; poppler (pdftotext, pdftoppm, pdfinfo) or PyMuPDF; LibreOffice (soffice) for rendering.
metadata:
  version: "1.0.0"
  author: "weekly-skill"
  challenge: "ppt-6ad93034 academic presentation generation and editing"
---

# Academic presentation skill (paper → evidence-mapped, template-constrained deck)

You are the agent that runs this skill. The scripts do the mechanical work; you do the reading,
judging and writing. Nothing on a slide may be invented: every number, figure and claim is copied
from the actual input files and carries a page/figure/section locator.

## 0. Set up (1 shell call)

```bash
export SKILL_DIR=${PLAYGROUND_SKILL_DIR:-/skills/weekly-skill}
export WORK=/app/work OUT=/app/output
mkdir -p "$WORK" "$OUT"
python3 "$SKILL_DIR/scripts/inspect_case.py" --case /input/case.json --task /input/task.md --inputs /input --work "$WORK"
```

Read the printed intake together with `/input/task.md` and `/input/case.json` yourself. Decide:

| What the case gives | Mode | What you must honour |
|---|---|---|
| paper/material + template (.pptx with layouts), maybe a slide count / audience / duration / language | **new** | slide count target, audience, language, template masters |
| a starting deck (.pptx) + edit instruction (compress, translate, re-audience, reorder, add/remove) | **edit** | keep untouched slides byte-identical; change only what the instruction names |
| neither a readable paper nor a deck | — | stop, write an honest `failed` result (§7), never invent content |

Note the `contract_fields` list printed by step 0: `result.json` must contain every one of them.

## 1. Extract the real source (1 shell call, new mode)

```bash
python3 "$SKILL_DIR/scripts/extract_source.py" --pdf /input/<paper>.pdf --work "$WORK"
```

Output under `$WORK/source/`: `pages.jsonl` (text per page), `captions.json` (every "Figure N" /
"Table N" with page, caption text, and a cropped PNG when a crop was possible), `numbers.json`
(page + context for each number), `source_index.json` (backend, low-text pages). If the index
warns that most pages have no text, run the environment's OCR tool on those pages, keep the OCR
text in `$WORK/source/ocr/`, and mark the text as OCR-derived in `uncertainty`.

Then **read the pages** (page text + the caption list + look at 2–4 figure crops with the image
viewer). Reading is the job: the plan is written from what you read, not from the paper's title.

## 2. Plan the deck (1 model response → `$WORK/plan.json`)

Write the plan as one JSON file that follows `references/plan-schema.md`. Rules that decide quality:

- **One claim per slide.** `title` is the claim (≤ 14 words). 2–4 bullets, ≤ 22 words each, no
  paragraph pasted from the paper. Numbers are copied digit-for-digit (93.7% stays 93.7%).
- **Narrative order** for a research talk: title → background/gap → question → method overview →
  method detail / setup → results (one key result per slide, the figure that proves it) →
  discussion → limitations → conclusion → references. Adapt to the case (a review paper gets
  taxonomy slides instead of method slides; an edit case keeps the given order unless told to reorder).
- **Every slide carries `sources`**: `{page, locator, quote}` with a verbatim snippet ≤ 200 chars
  from that page. A bullet without a source is deleted, not kept.
- **Visuals**: use `figure` with the crop path from `captions.json` and the verbatim caption;
  use `chart`/`table` only when the values come from one table/sentence in the paper (copy the
  cells exactly, cite the page); never describe a figure you could not crop — cite it in text instead.
- `notes` = 60–120 spoken words per slide, in the deck language, following the bullets.
- Slide count = the case's target. If the case gives a time budget instead, assume ~1 minute per
  slide and state the assumption in `uncertainty`.
- Put anything you could not verify into top-level `uncertainty` (e.g. "Fig. 5 is a bitmap; values
  not readable, slide cites it without numbers").

Language of all slide text = the case's language; if the case is silent, the paper's language.

## 3. Build the editable deck (1 shell call)

```bash
python3 "$SKILL_DIR/scripts/build_deck.py" --plan "$WORK/plan.json" --out "$WORK/v1/deck.pptx" \
    --template /input/<template>.pptx --work "$WORK"          # new mode
python3 "$SKILL_DIR/scripts/build_deck.py" --plan "$WORK/plan.json" --out "$WORK/v1/deck.pptx" \
    --base-deck /input/<start>.pptx --work "$WORK"            # edit mode
```

The builder fills only existing placeholders of the chosen layout (title + body), inserts the
figure crop on the right half or into a second body placeholder, builds native editable charts and
tables, writes speaker notes with the evidence list, and adds a small "Source: p.N, Fig. M" line.
It never touches the slide master or theme fonts. It shrinks body text down to 12 pt before it
flags `overflow_risk`. Fix every item in `issues` before moving on.

Edit mode: the plan uses `op` = `keep | replace | delete | insert_before | insert_after` with
`target` = base page number (see `references/edit-mode.md`). The builder writes `$WORK/page_diff.md`.

**Save a partial deliverable now** (the budget may end at any time):

```bash
python3 "$SKILL_DIR/scripts/write_result.py" --case /input/case.json --work "$WORK" --output "$OUT" \
    --plan "$WORK/plan.json" --deck "$WORK/v1/deck.pptx" --status partial
```

## 4. Render and check what the audience sees (1 shell call)

```bash
python3 "$SKILL_DIR/scripts/render_check.py" --deck "$WORK/v1/deck.pptx" --out "$WORK/v1/render"
```

This converts the deck with LibreOffice to PDF, rasterises every page and reports blank pages,
ink at the slide edge (text overflow or clipped picture), shapes outside the slide, page-count
mismatch and fonts that are not installed. **Open at least the flagged previews and the figure
slides with the image viewer** and judge with your own eyes: is the text inside its box, is the
figure readable, is the caption under the figure, does the slide look like the template?

## 5. Fix and iterate (at most 2 more build/render rounds)

For each issue: shorten bullets (first choice), move detail to `notes`, drop a low-priority slide
(`priority: "optional"`), or switch `layout_hint`. Re-run steps 3–4 into `v2`, `v3`. Each round
must be summarised in `$WORK/result_extras.json`:

```json
{"status": "complete", "change_records": ["v2: slide 7 bullets 5→3 after ink_at_edge on render", "..."],
 "uncertainty": ["..."]}
```

Stop when `render_report.ok` is true and no `not_found` numbers remain in the evidence map, or when
you have used ~45 of the 64 model requests / 600 of the 900 seconds — whichever comes first.

## 6. Final result (1 shell call)

```bash
python3 "$SKILL_DIR/scripts/write_result.py" --case /input/case.json --work "$WORK" --output "$OUT" \
    --plan "$WORK/plan.json" --deck "$WORK/v<N>/deck.pptx" --render-dir "$WORK/v<N>/render" \
    --extras "$WORK/result_extras.json"
```

This writes `$OUT/result.json` (case_id + every output_contract field + status + artifacts +
uncertainty + change records), the deck `.pptx`, its PDF, `previews/*.png`, `evidence_map.json/.md`
(every slide → sources, with an automatic check that each number on the slide appears verbatim on
the cited page), `render_report.json`, `CHANGELOG.md`, `versions/`, `page_diff.md` (edit mode)
and `UNCERTAINTY.md`. Read the printed `not_available` list: if a contract field could not be
filled automatically, fill it through `result_extras.json` with the real artifact path.

## 7. Honest status rules

- `complete`: deck built from the real source, rendered, previews inspected, evidence map complete.
- `partial`: something is missing or unverified — name it in `uncertainty` (missing figure crop,
  OCR text, unverified numbers, render failure, slide count not met). A partial deck is still a
  deliverable; a fabricated number is not.
- `failed`: input unreadable or no deck could be produced — still write `result.json` with the reason.
- Never write benchmark scores, never claim a check you did not run, never put credentials in any
  file. Keep `.pptx/.pdf/.png` under `/app/output` only; the submission package is text-only.

## Budget plan (64 requests / 900 s / 16384 tokens per response)

| Step | Requests | Typical time |
|---|---|---|
| 0 intake + reading task/case | 2–3 | 20 s |
| 1 extraction + reading pages, figures | 6–12 | 120 s |
| 2 plan | 1–2 (write in chunks if long) | 60 s |
| 3 build + partial save | 2 | 20 s |
| 4 render + look at previews | 2–4 | 60 s |
| 5 fixes (≤ 2 rounds) | 6–12 | 120 s |
| 6 final result | 1–2 | 20 s |

Keep each response focused: one file or one command per turn; do not re-read the whole paper.

## References (read on demand)

- `references/plan-schema.md` — exact plan.json fields, roles, layout hints, visual objects.
- `references/page-planning.md` — slide roles, density rules, ordering, audience/language adaptation.
- `references/evidence-mapping.md` — verbatim rules, locators, uncertainty wording, numeric check.
- `references/template-rules.md` — how layouts/placeholders are chosen, what is never changed, fallbacks.
- `references/edit-mode.md` — editing a starting deck: ops, diff, versioning, rollback.
- `references/render-checklist.md` — what each render issue means and how to fix it.
- `references/troubleshooting.md` — missing figures, bitmap-only PDFs, fonts, soffice failures, budgets.
- `examples/minimal-call.md` — a complete minimal run (illustrative, not a real case).
