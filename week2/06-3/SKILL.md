---
name: paper-to-academic-slides
description: Convert a research paper (PDF or text) into an editable academic presentation that follows a given PowerPoint master/layout template. Use when a task provides a paper plus a template, an audience, a time budget or a slide-count limit, and asks for slides, a deck, a PPT, speaker notes, page-level evidence mapping, or rendered previews. Builds every slide from a sourced evidence record (figure/table/section/page), keeps numbers and units verbatim, fills only template placeholders, writes notes that do not repeat slide text, exports PDF/PNG previews, and writes result.json with status, sources and uncertainty.
---

# Paper to Academic Slides

Turn a paper into a deck that can be presented, checked and edited. A paper is a continuous narrative; a deck is page-level claims. Each slide carries one claim, the claim is backed by a specific figure, table, equation or passage of the paper, and the slide must fit the template, be readable when projected, and open cleanly in PowerPoint, Keynote and LibreOffice.

The evaluation compares the deck produced with this skill against a deck produced without it, on the same paper, template, software version and slide limit. The deck wins on three things: the storyline matches the paper's own contribution; every slide traces back to the paper; the file opens, plays and stays editable. Output volume does not score.

## Inputs you must read before doing anything else

Read these files in full. Never infer their content from file names or task labels.

| Path | What it gives you |
|-|-|
| `/input/case.json` (or the case file named in the task) | `case_id`, the paper, the template, audience, time limit, slide limit, and the `output_contract` whose field names `result.json` must contain |
| `task.md` next to the case file | Organiser instructions: template, starting deck if one must be edited, slide limit, language, citation rules |
| `environment/resources.yaml` | Tools and documents actually installed; names differ per run |
| The `execution-contract` and `interface-example` documents it lists | Exact `output_contract` fields and an example of the interface |
| The template file | Layouts, placeholders, theme fonts and sizes (run `scripts/inspect_template.py`) |
| The paper PDF or text | The only source of facts (run `scripts/pdf_extract.py`) |

If `output_contract` is defined anywhere, `result.json` must contain every field it names, plus `case_id`. If a field cannot be honestly filled, set it to `null` and explain under `uncertainty` or `status`; never invent a value.

## Hard rules

1. **Evidence first.** A slide exists only if you can point to the figure, table, equation, section or page that supports its claim. Write the evidence record before the slide text.
2. **Verbatim facts.** Numbers, units, method names, dataset names and conclusions are copied exactly from the paper. Mark anything paraphrased. Never present a schematic as measured data, or another paper's result as this paper's result.
3. **One claim per slide.** Title states the claim; body holds at most 3–5 short bullets; details go to notes or backup slides.
4. **Template is fixed.** Fill existing placeholders. Do not edit the master, layouts, theme colours, footer, logo or title position. Do not insert free-floating text boxes unless the template lacks a needed placeholder; if you must, place them inside the area bounded by the layout's existing placeholders and record it in the change log.
5. **Theme fonts only.** Do not set a font family the theme does not use. Adjust size, not family. Minimum body size: the smallest size the template itself uses for body text, or 14 pt, whichever is larger.
6. **No silent overflow.** Run `scripts/check_deck.py`; any shape flagged `overflow` must be fixed by shortening text or splitting the slide, not by shrinking below the minimum size.
7. **Notes are for speaking.** Notes explain transitions, emphasis, conditions and follow-up evidence. They do not repeat the bullets.
8. **Honest status.** Partial output, skipped steps, missing tools and exceptions are written to `result.json` (`status`, `uncertainty`, `change_log`). Never fabricate software state, data or scores.

## Workflow

Work under `/app/work`. Write final deliverables to `/app/output`. Save a first complete, openable deliverable early (by the end of Stage 4 on the first pass), then improve.

### Stage 0 — Read inputs and the contract (1–2 model requests)

1. Read the files in the table above. Copy `output_contract` field names verbatim into `/app/work/contract_fields.json`.
2. Check the template and paper exist and open. Run `python3 scripts/inspect_template.py <template.pptx> --out /app/work/template_report.json` and `python3 scripts/pdf_extract.py <paper.pdf> --out /app/work/paper_index/`.
3. Decide the slide count from the task limit. If none is given, use: title 1, problem and gap 1–2, method 2–3, results 2–4 (one key figure or table each), limitations 1, conclusion 1.

### Stage 1 — Extract the storyline (2–4 model requests)

From the paper index, write `/app/work/storyline.md` with: the problem, the gap, the core idea in one sentence, 2–4 key results each tied to a figure or table, stated limitations, and the conclusion. Separate main claims from supporting details. Procedure and the pitfalls to avoid: `references/pipeline.md` §Stage 1.

### Stage 2 — Build the evidence map and page plan (3–6 model requests)

Write `/app/work/evidence_map.json` following `schemas/evidence-map.schema.json` and `templates/evidence-map-template.json`: one record per planned slide with `slide_id`, `claim`, `source_refs` (type, id, page, verbatim quote), `key_facts` (copied values with units), `figures` (file path if extracted, otherwise reference only), `notes_plan`. Validate it:

```bash
python3 scripts/pdf_extract.py <paper.pdf> --index /app/work/paper_index/paper_index.json --check-evidence /app/work/evidence_map.json
```

Every `source_ref` must resolve to a caption, heading or page in the index. Fix unresolved refs before continuing.

### Stage 3 — Write slide content (4–8 model requests)

Turn each evidence record into a slide spec in `/app/work/deck_spec.json` (`schemas/deck-spec.schema.json`): `layout_hint`, title (one claim, ≤ 2 lines at the template title size), 3–5 bullets of ≤ 12 words each, picture refs, and notes. Rules for density, bullets, figures and tables: `references/slide-design.md`. Notes rules: `references/notes-rules.md`.

### Stage 4 — Build, render and check (0 model requests, scripts)

```bash
python3 scripts/build_deck.py --spec /app/work/deck_spec.json --template <template.pptx> \
    --evidence /app/work/evidence_map.json --out /app/work/deck.pptx
python3 scripts/check_deck.py /app/work/deck.pptx --template <template.pptx> \
    --evidence /app/work/evidence_map.json --index /app/work/paper_index/paper_index.json --out /app/work/check_report.json
python3 scripts/render_preview.py /app/work/deck.pptx --out /app/work/preview/
```

Read `check_report.json`. Fix every `overflow`, `font_substituted` and `figure_ref_mismatch` item by editing `deck_spec.json` and rebuilding, within the limits in `references/template-rules.md`. Template-adaptation rules: `references/template-rules.md`; render checks: `references/render-check.md`.

### Stage 5 — Assemble outputs (1–2 model requests)

Copy to `/app/output`: the deck (`.pptx`), the PDF export and one PNG per slide under `preview/`, `evidence_map.json`, `storyline.md`, and `render_record.json` (written by `render_preview.py`). Then:

```bash
python3 scripts/make_result.py --contract /app/work/contract_fields.json --case /input/case.json \
    --evidence /app/work/evidence_map.json --check /app/work/check_report.json --render /app/work/output_render_record.json \
    --out /app/output/result.json
```

Fill the remaining text fields of `result.json` yourself (status, summary, uncertainty, change log). See `references/pipeline.md` §Stage 5 for the required wording of status values.

## Budget

The run allows 64 model requests, 900 s and 16 384 tokens per response. Scripts cost no model requests. Reserve at least 30 requests for fixing issues found in Stage 4 and repeating the build. If time is short, stop after Stage 4 with fewer result slides and record what was dropped.

## When something goes wrong

| Situation | Where to look |
|-|-|
| PDF is encrypted, or text layer is missing | `references/exceptions.md` §1–2 |
| A figure cannot be extracted, or formulas are images | `references/exceptions.md` §3–4 |
| Template has too few placeholders, or fonts are missing | `references/exceptions.md` §5–6 |
| Slide limit forces cuts | `references/exceptions.md` §7 |
| `result.json` field unknown | `references/pipeline.md` §Stage 5 |

Every exception must leave a trace: a `status` value, an entry in `change_log`, and a visible placeholder on the slide when content is missing (for example `[Figure 3 — not extractable, see paper p. 7]`).

## Scripts

| Script | Purpose | Depends on |
|-|-|-|
| `scripts/pdf_extract.py` | Page text, caption and heading index with page numbers; evidence-ref check | `pdftotext` (poppler) or `pypdf` |
| `scripts/inspect_template.py` | Layouts, placeholders, theme fonts, body size floor | `python-pptx` |
| `scripts/build_deck.py` | deck spec + template → `.pptx` with notes, using layouts and placeholders only | `python-pptx` |
| `scripts/check_deck.py` | Overflow estimate, font-size floor, figure-ref consistency, master untouched | `python-pptx` |
| `scripts/render_preview.py` | `.pptx` → PDF (LibreOffice) → PNG (pdftoppm), fonts used in the PDF | `soffice`, `pdftoppm`, `pdffonts` |
| `scripts/make_result.py` | Merge `output_contract` fields with run records into `result.json` | standard library |

Install what is missing with `python3 -m pip install -r scripts/requirements.txt`. Versions and sources: `scripts/requirements.txt` and `README.md`.

## Minimal example

`examples/minimal-example.md` shows one input, the commands, and an illustrative (not real) output.
