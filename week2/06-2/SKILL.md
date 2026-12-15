---
name: paper-to-evidenced-academic-ppt
description: >-
  Convert a research paper or supplied scientific materials into an editable,
  template-faithful academic presentation with a contribution-led storyline,
  per-slide evidence mappings, separated speaker notes, and real rendering
  checks. Use for paper-to-PPT, journal-club, conference, thesis, or group-meeting
  slide tasks that require source traceability or an organizer-provided template.
  Do not use for prepared answers, unsupported paper summaries, decorative-only
  decks, scientific figure fabrication, or tasks with no presentation deliverable.
---

# Paper to evidenced academic PPT

Turn the **actual supplied scientific source** into a defensible talk, not a sequence
of copied paragraphs. The single focused problem solved here is traceable,
template-constrained paper-to-slide transformation. Downstream rendering and notes
support that problem; paper-quality judgement, new scientific figures and prose
polishing are out of scope.

## Required runtime contract

For the organizer task, read `/input/case.json` and `task.md`, plus the actual
material paths they identify. Use the actual PDF and actual master/layout-based
template or starting deck. Never infer scientific content from labels. Locate and
read `environment/resources.yaml`; use only capabilities that are actually
available and record missing ones. The evaluator installs this Skill at
`/skills/weekly-skill`.

Work under `/app/work`. Put final case outputs under `/app/output`:

- `result.json`: every original `output_contract` field, unchanged in name, plus
  the exact `case_id`; carry honest status, sources, uncertainties and changes.
- an editable presentation, normally `.pptx`;
- `evidence_map.json` and `slide_gold.json`, derived from the supplied source (not
  an organizer whiteboard);
- a rendered PDF and page-preview PNGs;
- `structure_audit.json`, `render_report.json`, `visual_review.md`, and
  `run_record.json` with actual tool/template/font/version/change details.

Output names or extra fields required by the case take precedence. Binary files are
valid **runtime outputs**, but never copy them into this text-only Skill package.

Create a contract-complete, honest partial `result.json` as soon as the input and
output contract are known; update it after verified milestones. Keep three states
distinct: `material_missing`, `indeterminate`, and `failed`. A partial result must
state precisely what is absent or unchecked. Never invent scientific data,
software state, rendering checks, comparison gains, scores or traces.

## Resource map

- Plan schema and interface: `references/slide_plan.schema.json`.
- Detailed evidence and narrative gates: `references/evidence_and_story.md`.
- Template/edit/render rules: `references/template_and_rendering.md`.
- Failure handling and partial delivery: `references/failure_modes.md`.
- Output and result contract: `references/output_contract.md`.
- Input inventory: `scripts/inspect_case.py` (Python standard library).
- Plan validation: `scripts/validate_plan.py` (standard library).
- Optional editable UNO builder: `scripts/uno_deck.py`; see its limitations below.
- PPTX structural audit: `scripts/pptx_audit.py` (standard library).
- Real PDF/PNG rendering: `scripts/render_deck.py`; requires LibreOffice/Poppler.
- Result validation: `scripts/verify_result.py` (standard library).

Read only the references needed for the current stage to conserve model requests.

## Workflow and hard gates

### 1. Inventory reality before interpretation

Run:

```bash
python3 /skills/weekly-skill/scripts/inspect_case.py \
  --input-dir /input --work-dir /app/work
```

Read `task.md`, `case.json`, `input_inventory.json`, and resources. Establish:
case ID, immutable input paths and hashes, source PDF identity, audience, talk time,
slide limit, required starting deck, template/master/layout/software requirements,
and every `output_contract` field. Record the actual model/runtime only if supplied
by the platform. Do not assume that a PDF text layer exists.

### 2. Build a source ledger, not a paper summary

Parse the actual PDF with an available layout-preserving parser and inspect the
original pages containing important figures/tables. Map PDF page indices separately
from printed page labels. For every candidate claim, capture source ID, exact
locator, figure/table/equation label, short verbatim excerpt where feasible, and
conditions affecting interpretation. Copy numbers and units as literal strings.

Classify evidence as `current_study`, `prior_work`, `schematic`, or `unclear`.
Schematics never become experimental measurements; prior work never becomes the
paper's own result. Missing or unreadable evidence is excluded or explicitly marked
uncertain, never reconstructed from expectation.

Read `references/evidence_and_story.md` before finalizing claims.

### 3. Freeze a page-level plan before deck construction

Create `/app/work/slide_plan.json` conforming to
`references/slide_plan.schema.json`. Start with the research question, contribution,
strongest supporting results and limitations; then choose page order. Do not mirror
the PDF's paragraph order. Each meaningful page has one claim, at most four concise
key points, exact evidence locators, and separate notes with transition, emphasis
and backup evidence. Stay within the organizer's fixed slide limit and audience/time.

The plan is the editable intermediate source of truth. Figure and table identities,
numbers, units, method names and qualifications must match the ledger. Every
non-title slide requires at least one precise source. A generic citation to the
whole paper is insufficient for a quantitative result.

Validate:

```bash
python3 /skills/weekly-skill/scripts/validate_plan.py \
  --plan /app/work/slide_plan.json \
  --report /app/work/plan_validation.json
```

Do not build a completed deck while errors remain. Resolve warnings or record why
they are not applicable; never silence them by deleting facts without checking the
source. Write final `/app/output/evidence_map.json` and `slide_gold.json` from the
validated plan, preserving uncertainties.

### 4. Generate inside the actual template

First render/inspect the template and starting deck and inventory slide size,
masters, layouts, placeholders, font hierarchy, palette, footer and any required
original content. Use the case-designated slide tool when present. Prefer editing
the supplied deck or template over recreating its visual system. Keep all text,
tables and diagrams editable. Reuse source figures without changing their data,
axis labels, units, cropping semantics or figure identity; disclose any crop.

Do not treat a full-slide image as an editable presentation. Do not overwrite
required master elements, footers, attribution or starting-deck content. Long
claims must be rewritten or the page redesigned; aggressive auto-shrink is not a
fix. See `references/template_and_rendering.md`.

`uno_deck.py` is a **fallback builder**, not a semantic extractor and not a universal
adapter for complex templates. It requires Python UNO and LibreOffice, supports
master retention, editable text/figures and notes, and must be tested on the actual
template before use. For an edit/adapt starting deck, complex placeholders, SmartArt,
animations or strict layout IDs, use the designated/stronger template-aware tool.
If no suitable tool exists, deliver an honest partial result instead of claiming a
compliant deck.

Fallback invocation:

```bash
/usr/bin/python3 /skills/weekly-skill/scripts/uno_deck.py \
  --plan /app/work/slide_plan.json \
  --template /actual/provided/template.pptx \
  --output /app/output/presentation.pptx \
  --work-dir /app/work/uno_profile
```

The template argument is optional only for ordinary non-template use or the labeled
minimal example; this contest requires the actual supplied template.

### 5. Audit structure and perform a real visual fix loop

Run structural audit and real rendering:

```bash
python3 /skills/weekly-skill/scripts/pptx_audit.py \
  --pptx /app/output/presentation.pptx \
  --template /actual/provided/template.pptx \
  --report /app/output/structure_audit.json

python3 /skills/weekly-skill/scripts/render_deck.py \
  --pptx /app/output/presentation.pptx \
  --output-dir /app/output/rendered \
  --report /app/output/render_report.json
```

Inspect every generated preview at readable resolution. Look specifically for
clipping, overlap, missing glyphs, font substitution, tiny citations, inaccurate
figure cropping, altered bullet layout, footer collisions and residual placeholder
text. Check Chinese text with an actual CJK-capable font across title, body, table,
notes and legend. Technical exit codes do not certify scientific correctness or
visual quality.

Perform at least one evidence/layout fix and re-verify the affected pages and final
whole deck. If the first version genuinely has no issue, record the inspected
checks rather than inventing a defect. Save per-page findings and limitations in
`visual_review.md`; distinguish `not_run` from `passed`.

### 6. Verify result and leave a reproducible record

Before completion, re-read the most direct original evidence for all pivotal numbers,
method names, conclusions and rankings. Check slide totals/grouping, slide-to-evidence
mapping, case ID, template identity and output files against the plan and source.

Run:

```bash
python3 /skills/weekly-skill/scripts/verify_result.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --artifact /app/output/presentation.pptx \
  --artifact /app/output/evidence_map.json \
  --artifact /app/output/rendered/presentation.pdf \
  --report /app/output/result_validation.json
```

Write actual runtimes, dependency and tool versions, input/output hashes, template
and font observations, edits and remaining uncertainty to `run_record.json`.
Efficiency claims require measured comparable runs. The official base-Agent versus
Skill-Agent comparison belongs to the organizer; never substitute self-authored
queries or predicted scores.

## Minimal example and package checks

`examples/` contains a synthetic, clearly labeled demonstration of the interface.
It is not an organizer case or formal output. Submission usage, self-checks and
maintenance limits are documented in `README.md`; package legality is checked by
`scripts/check_submission.py`.
