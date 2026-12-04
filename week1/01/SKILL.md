---
name: literature-pdf-parser
description: Parse scientific PDFs into task-specific, structured, page-verifiable results. Use for literature extraction, multi-column reading order, section hierarchies, complex tables, formulas/special characters, scanned pages, literature QA and evidence-grounded translation. Preserves raw text, coordinates, confidence and failure states; does not invent missing content.
---

# Scientific PDF parser with page-level evidence

## 1. Runtime contract

Read `/input/case.json`, `/input/task.md` and the actual attachments before parsing. The source materials and the current `output_contract` define the answer; filenames, examples and domain priors do not.

- Work directory: `/app/work`; final directory: `/app/output`.
- Installed Skill directory is normally `/skills/weekly-skill`; set `SKILL_DIR` to the actual directory.
- Use physical PDF page numbers starting at 1. Add section/table/equation number and block bbox in `locator`.
- Keep intermediate raw text and normalized text. Never silently replace one with the other.
- Save an honest partial result early, then refine it within the runtime budget.
- `result.json` must contain exact `case_id`, every original `output_contract` field, `status`, `sources`, `evidence`, `uncertainty`, `change_records` and `artifacts`. Non-success status requires `status_reason`.

Do not fetch or invent hidden cases, reference answers, scores or execution logs. Do not claim OCR, visual review, rendering or validation that did not run.

## 2. Standard workflow

### Step A — inspect the real case

```bash
export SKILL_DIR=/skills/weekly-skill
mkdir -p /app/work /app/output
python3 "$SKILL_DIR/scripts/inspect_input.py" --input /input --work /app/work
```

Read `case_manifest.json`, the complete `task.md` and `task_result.template.json`. Make a checklist of every required field and the requested language/type. If `case.json` is missing or invalid, stop rather than guessing the case. If a required PDF is missing, report material absence.

For several PDFs, create a separate work directory per document. Do not overwrite one document's `pages.json` with another's. Run the extraction steps per document, then synthesize the task-level fields across all of them.

### Step B — extract native blocks and reading order

Use the actual PDF path printed by the inspector:

```bash
python3 "$SKILL_DIR/scripts/extract_pdf.py" /input/ACTUAL.pdf --work /app/work
```

Principal outputs:

- `pages.json`: native flows/blocks/lines/words, raw and normalized text, page-local images/rulings, tags and table candidates;
- `segments.json`: ordered block evidence with physical page and bbox;
- `text/ACTUAL.txt`: readable block-order text;
- `diagnostics.json`: selected pages, scanned pages, tool use and warnings.

The parser preserves Poppler `-bbox-layout` block order. It splits a native block only when separated, vertically overlapping line groups prove mixed columns. `column_order_regions` and `mixed_column_sources` record this intervention. Inspect these regions on the rendered page; do not assume either native order or the split is universally correct.

For a large document or a small remaining budget, `--pages 1,3-5` limits extraction. `--no-mutool` disables optional font/image/ruling enrichment when `mutool` is unavailable; core text and coordinates still work with Poppler.

### Step C — reconstruct tables, OCR and render evidence

```bash
python3 "$SKILL_DIR/scripts/build_tables.py" --work /app/work
python3 "$SKILL_DIR/scripts/ocr_pages.py" --work /app/work
python3 "$SKILL_DIR/scripts/render_regions.py" --work /app/work --pages 1 --tables
```

`tables.json` contains cells, raw text, row/column positions, multi-row headers, HTML colspan hints, Markdown and confidence. `renders/` contains real PNG pages/crops. Add physical pages containing important formulas, figures or uncertain reading order to `--pages`, for example `--pages 1,4-6,9`.

OCR runs only for pages with little/no text unless `--pages` is supplied. Default Tesseract segmentation is `--psm 3`; use `--psm 6` only after verifying a single uniform text block. Select an installed language with `--lang`, such as `--lang eng` or `--lang chi_sim+eng`. If the engine or language data is absent, `ocr_pages.json` reports `unavailable`; no OCR text is invented. See [references/ocr.md](references/ocr.md).

### Step D — save the baseline before semantic work

```bash
python3 "$SKILL_DIR/scripts/assemble_result.py" --work /app/work --output /app/output
```

This writes `document.md`, `tables.md`, `parse.json`, `evidence.json`, `validation_report.json` and a structurally complete `result.json`. Without `task_result.json`, the status remains `partial`. This is a checkpoint, not the final answer.

### Step E — perform the actual task and visual checks

Read the task again, then inspect the generated document/evidence and the relevant rendered images. The Agent, not the generic mapper, must produce task-specific answers, translations, comparisons or requested syntheses.

- **Reading order:** check mixed-column regions, cross-page paragraph continuations, full-width captions/formulas, margin notes and footnotes. Do not move every full-width line to the page top.
- **Structure:** verify title, author/affiliation blocks, abstract boundaries, numbered section levels and references. Figure labels are not sections.
- **Tables:** compare every requested table against its crop. Check column ownership, multi-level headers, blank cells, merged cells, superscripts and continued tables. A blank cell is not a missing value to fill. Record any correction and its evidence.
- **Formula/special characters:** compare raw and normalized text with the image. Check Greek letters, sub/superscripts, radicals, stacked expressions, operators and equation numbers. Automatic formula candidates always require review before claiming glyph-complete LaTeX; retain the image/bbox when conversion is uncertain.
- **OCR:** inspect low-confidence words and page segmentation. Distinguish source absence, unreadable text and OCR uncertainty.
- **Evidence:** each key conclusion needs a verbatim quote and physical-page locator. Conflicting source statements remain separate.

Detailed decision rules are in [references/method.md](references/method.md).

### Step F — write task-specific results and reviews

Create `/app/work/task_result.json`; do not copy the template unchanged:

```json
{
  "fields": {
    "answer": "The actual response requested by this case, with evidence IDs."
  },
  "status": "success",
  "answer": "The same task-level answer when output_contract contains answer.",
  "reviews": [
    {"target": "p0008-table-2", "type": "visual_table_review", "result": "checked against the rendered region"}
  ],
  "uncertainty": [],
  "change_records": [
    {"type": "agent_review", "detail": "Describe checks and corrections actually performed."}
  ]
}
```

`fields` must use the current case's exact names; the example's `answer` is only an interface illustration. Keep a source-backed `null` when the document genuinely does not report an item, and explain it in `uncertainty`. Review targets come from table/evidence IDs in `parse.json`.

### Step G — final assembly and validation

```bash
python3 "$SKILL_DIR/scripts/assemble_result.py" --work /app/work --output /app/output
python3 "$SKILL_DIR/scripts/check_result.py" \
  --case /input/case.json --result /app/output/result.json --output-dir /app/output
```

Fix actual files or task results if validation fails. The checker verifies interface and artifact integrity, not scientific correctness or a contest score. See [references/output-contract.md](references/output-contract.md).

## 3. Status and failure rules

- `success`: all requested task fields are answered at the required type, necessary visual/OCR reviews are complete, and no unresolved generic fallback remains.
- `partial`: useful parsing exists but a required field, table review, OCR page or source region remains unresolved.
- `unable_to_judge`: available materials cannot support the requested judgment.
- `failed`: input or extraction failure prevents a useful result.
- `refused`: the request itself is impermissible; do not use this for an unreadable PDF.

Encrypted/damaged PDFs, absent OCR, font garbling, low-confidence regions and budget exhaustion must identify affected pages and preserve completed work. Never convert an empty extraction into a plausible answer.

## 4. Dependencies and minimal example

Core: Python 3.10+ standard library and Poppler (`pdfinfo`, `pdftotext`, `pdftoppm`). Optional: MuPDF `mutool` for font/image/vector evidence; Tesseract with installed language data for OCR. No network installation is assumed.

`assets/example_case.json` and `assets/example_task_result.json` are explicitly synthetic interface fixtures, not paper findings. Given a suitable local PDF and directories, the minimal sequence is:

```bash
python3 "$SKILL_DIR/scripts/inspect_input.py" --input /tmp/example/input --work /tmp/example/work
python3 "$SKILL_DIR/scripts/extract_pdf.py" /tmp/example/input/paper.pdf --work /tmp/example/work
python3 "$SKILL_DIR/scripts/build_tables.py" --work /tmp/example/work
python3 "$SKILL_DIR/scripts/ocr_pages.py" --work /tmp/example/work
python3 "$SKILL_DIR/scripts/assemble_result.py" --work /tmp/example/work --output /tmp/example/output
```

The resulting baseline is expected to be `partial` until the current task and reviews are completed.
