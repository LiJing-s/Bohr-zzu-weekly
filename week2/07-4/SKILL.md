---
name: weekly-skill
description: >-
  Turn a research paper, PDF or research material into an editable academic
  presentation (PPT / slides / 演示稿 / 幻灯片 / 学术汇报) that follows a given
  master/layout template, where every claim, number and figure on a slide is
  traceable to a page of the source. Also edits an existing deck (compress,
  translate, re-audience, reorder, add/remove slides) without touching the
  slides the instruction does not name. Use for tasks about making slides, a
  deck or a talk from a paper (组会、开题、答辩、评审), inserting paper figures or
  redrawing a table as a chart, or checking that an exported deck renders
  without overflow or clipping. Produces the .pptx, speaker notes, a page-level
  spec and evidence map, an automatic spec-vs-deck verification, PDF/PNG
  previews, a render report, page diff and result.json.
license: MIT
compatibility: "Python 3.8+ with python-pptx and Pillow; poppler (pdftotext, pdftoppm, pdfinfo); LibreOffice (soffice) for rendering. No network access needed."
metadata:
  version: "1.1.0"
  author: "weekly-skill"
  challenge: "ppt-6ad93034 academic presentation generation and editing"
---

# Academic presentation skill: spec-driven, evidence-mapped, template-bound

You are the agent running this skill. Six small scripts do the mechanical work;
you read the real inputs, write the page-level spec, judge the previews and
keep the record honest. Nothing on a slide may be invented.

## Core idea

1. You write a **page-level spec** (`pages.json`): for each slide its narrative
   role, one claim, 2–4 points, the evidence behind them (paper page, figure /
   table / section, verbatim quote), the visual and the speaker notes.
2. `pg_build.py` realises the spec **inside the template's own placeholders**
   (masters, theme fonts and footers untouched) and records which spec page
   became which slide.
3. `pg_verify.py` compares the **real .pptx with the spec**: title == claim,
   every point present, the visual exists, notes carry the evidence, every
   number on the slide appears verbatim on the cited paper page, kept pages in
   edit mode are unchanged. It also checks the **six elements the challenge
   scores** (main line, page structure, figure citation, narrative order,
   template constraint, export) and proves **template integrity** (masters,
   layouts and theme XML identical to the case template). `pg_render.py` exports
   the deck and checks what an audience would see. `pg_package.py` writes
   `result.json` with every `output_contract` field.

A slide that fails verification is fixed in the spec and rebuilt — never patched
by hand in the .pptx, so the spec, deck and evidence map always agree.

## 0. Intake (1 call)

```bash
export SKILL_DIR=${PLAYGROUND_SKILL_DIR:-/skills/weekly-skill} WORK=/app/work OUT=/app/output
mkdir -p "$WORK" "$OUT"
python3 "$SKILL_DIR/scripts/pg_intake.py" --case /input/case.json --task /input/task.md --inputs /input --work "$WORK"
```

Read `/input/task.md` and `/input/case.json` yourself. Note `contract_fields`
(result.json must contain them). Decide the mode from what the case provides:

| case provides | mode | must honour |
|---|---|---|
| paper/material + template (.pptx), maybe slide count / audience / time / language | **new** | slide count, audience, language, template masters |
| a starting deck + edit instruction (compress, translate, re-audience, reorder, add/remove) | **edit** | slides not named by the instruction stay identical |
| no readable paper and no deck | — | write an honest `failed` result (§7) |

## 1. Read the source (1 call + reading)

```bash
python3 "$SKILL_DIR/scripts/pg_paper.py" --pdf /input/<paper>.pdf --work "$WORK"
```

Outputs in `$WORK/paper/`: `pages.jsonl` (text per page), `figures.json` (every
Figure/Table caption with page, caption text and a cropped PNG of the picture
above the caption when it could be isolated), `numbers.json` (numbers with page
and context), `index.json`. If `index.json` warns that most pages have no text,
run the environment OCR tool (see `environment/resources.yaml`), rebuild
`pages.jsonl` from the OCR text, mark the text OCR-derived in `uncertainty`.

Then **read**: page text, the caption list, and 2–4 figure crops in the image
viewer. Only what you read goes into the spec.

## 2. Write the page-level spec (1–2 responses → `$WORK/pages.json`)

Format: `references/spec-format.md`. Rules that decide quality:

- One claim per slide (`claim`, ≤ 14 words). 2–4 `points`, ≤ 22 words each.
  Numbers copied digit-for-digit (93.7% stays 93.7%, never "about 94%").
- Every page carries `evidence`: `{"page": 5, "locator": "Fig. 3", "quote": "…"}` with a
  verbatim snippet (≤ 200 chars) from that page. A point without evidence is deleted.
- `visual.kind` = `figure` only with a crop file from `figures.json`; `chart` / `table`
  only with values copied from one table or sentence of the paper, with that page
  cited. A figure without a crop is cited in a point, never described from memory.
- `notes`: 60–120 spoken words following the points, deck language.
- Slide count = the case's target. If the case gives only a time budget, assume
  ~1 minute per slide and say so in `uncertainty`.
- Narrative order and roles: `references/page-roles.md`. Edit mode ops: `references/editing.md`.
- Put anything you could not verify into top-level `uncertainty`.

## 3. Build, verify, render (3 calls)

```bash
python3 "$SKILL_DIR/scripts/pg_build.py"   --spec "$WORK/pages.json" --out "$WORK/v1/deck.pptx" --work "$WORK"
python3 "$SKILL_DIR/scripts/pg_verify.py"  --spec "$WORK/pages.json" --deck "$WORK/v1/deck.pptx" --work "$WORK" --out "$WORK/v1"
python3 "$SKILL_DIR/scripts/pg_render.py"  --deck "$WORK/v1/deck.pptx" --out "$WORK/v1"
```

(`--template` / `--base-deck` are read from `pages.json → deck`.) The verify
step exits 1 and lists failed pages; its `coverage` block names the element that
is missing (`main_line`, `narrative_logic`, …) and `template_integrity.ok` must
be true. Run verify once more after rendering so `export_render` is judged from
the real report. The render step reports blank pages, ink at the slide edge
(overflow / clipping), shapes outside the slide and missing fonts.
**Open the flagged previews and the figure slides in the image viewer** and judge
with your eyes — the scripts cannot see.

Save a partial deliverable now (the budget can end at any time):

```bash
python3 "$SKILL_DIR/scripts/pg_package.py" --case /input/case.json --work "$WORK" --output "$OUT" --spec "$WORK/pages.json" --version v1 --status partial
```

## 4. Fix (≤ 2 rounds)

Fix the **spec**, never the deck: shorten points, move detail to `notes`, drop an
optional page, change `layout` (`title | section | text | visual | blank`), or
replace an unusable figure with a text citation. Rebuild as `v2`, `v3`; re-run
verify + render. Record each round in `$WORK/change_log.json` (list of strings:
"v2: page 7 points 5→3 after edge_ink; page 9 figure crop replaced by citation").
Stop when verify is `all_pass` and render `ok`, or at ~45 of 64 requests / 600 s.

## 5. Package (1 call)

```bash
python3 "$SKILL_DIR/scripts/pg_package.py" --case /input/case.json --work "$WORK" --output "$OUT" \
    --spec "$WORK/pages.json" --version v2 --change-log "$WORK/change_log.json"
```

Before packaging, write `$WORK/budget.json` with your honest request tally, e.g.
`{"model_requests": {"intake": 2, "source_reading": 8, "spec": 2, "build_verify_render": 4, "fix": 4, "package": 1}, "wall_seconds": 420}`;
it is copied into `result.json.run` as the efficiency record. `pg_package.py`
sets `complete` only when verify `complete_ok` (pages + six elements + template
integrity) and render `ok` hold with no uncertainty left.

Writes `$OUT/result.json` (case_id, status, every output_contract field,
artifacts, checks, coverage, template integrity, run/budget, uncertainty, change records), the deck + PDF + previews,
`pages.json` (the page-level spec), `page_check.json`, `evidence_map.md`,
`build_log.json`, `render_report.json`, `page_diff.md`, `CHANGELOG.md`,
`UNCERTAINTY.md`, `versions/`. If a contract field shows as `not_available`, point it at the real artifact with
`--overrides "$WORK/overrides.json"` (`{"<field>": "<path or value>"}`) and re-run.

## 6. Budget plan (64 requests / 900 s / 16384 tokens per response)

| step | requests | time |
|---|---|---|
| intake + reading task/case | 2–3 | 20 s |
| source extraction + reading pages/figures | 6–12 | 120 s |
| spec | 1–2 | 60 s |
| build + verify + render + partial save | 4 | 60 s |
| fixes (≤ 2 rounds) | 6–10 | 120 s |
| package | 1 | 10 s |

One file or one command per response; do not re-read the whole paper.

## 7. Honest status

- `complete`: verify `all_pass`, render `ok`, previews inspected.
- `partial`: anything missing or unverified (uncropped figure, OCR text, numbers
  not found, font substitution, slide count not met) — named in `uncertainty`.
- `failed`: input unreadable or no deck produced — still write `result.json`.
- Never write benchmark scores, never claim a check you did not run, never put
  credentials in a file. Binary artefacts stay under `/app/output` only.

## References

- `references/spec-format.md` — pages.json fields, evidence, visuals, layouts.
- `references/page-roles.md` — roles, density, ordering, audience/language.
- `references/evidence-rules.md` — verbatim rules, derived numbers, OCR, uncertainty wording.
- `references/editing.md` — edit ops, implicit keeps, diff, versions, rollback.
- `references/render-review.md` — reading render reports, coverage and previews; when to stop.
- `references/failure-playbook.md` — scanned PDFs, missing figures, fonts, soffice, budgets.
- `examples/minimal.md` — a complete illustrative run (synthetic, not a real case).
