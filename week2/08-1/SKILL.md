---
name: evidence-linked-academic-slides
description: >-
  Organize existing papers and research materials into editable academic slide
  decks with audience/time-aware narration, one traceable claim per slide,
  speaker notes, Q&A preparation and rendered QA. Use for journal clubs,
  progress meetings, defenses, conference talks or review presentations where
  source fidelity, template constraints and page-level evidence matter.
---

# Evidence-linked academic slides

## Scope

Turn **existing scientific content** into a talk whose claims, figures, notes and
uncertainties can be independently traced and checked. Optimize the narrative for
the specified audience, objective, duration and slide count rather than copying
the paper's section order.

Do not fabricate data, write a paper, generate new scientific results, or treat
visual polish as scientific validation. If the task lacks an academic-report
organization component, do not trigger this Skill merely because a PPTX exists.

## Required inputs and runtime

At official execution time, read the real files:

- `/input/case.json`: case identifier, original `output_contract`, constraints.
- `/input/task.md`: audience, objective, duration, exact slide count and sources.
- Actual PDFs/materials, master/layout template and starting deck when supplied.
- `environment/resources.yaml`: available parsers, Office tools and renderers.

Work under `/app/work`; deliver under `/app/output`. Read actual source content,
not labels or assumed pre-extracted answers. Preserve the original contract above
all canonical sidecar conventions in this Skill.

## Fixed outputs

Write an honest `/app/output/result.json` early and improve it incrementally. It
must contain `case_id`, all original output-contract fields, status, sources,
uncertainty and change records in the contract-compatible representation.

Unless the case explicitly requires other names, also produce:

- `presentation.pptx`: editable deck based on the actual template/starting deck.
- `presentation.pdf` and `previews/slide-*.png`: real rendered inspection copies.
- `evidence_map.json`: every slide, claim, time allocation and source locator.
- `speaker_notes.md`: export of embedded notes or an explicitly recorded fallback.
- `qa.md`: likely questions, bounded answers, linked slides and evidence.
- `change_log.md`: source/template versions, decisions, revisions and checks.
- `render_report.json` and `audit_report.json`: actual tool results, not claims.

A missing required artifact means `partial` or `failed`, never `completed`.

## Execution loop

### 1. Freeze the contract and save a partial result

1. Record `case_id`, all output-contract fields, fixed slide count and duration.
2. Inventory real inputs, templates, starting decks, tools and missing resources.
3. Calculate hashes for primary sources/templates when practical.
4. Save `result.json`, `change_log.md` and `evidence_map.json` skeletons before
   expensive parsing or rendering. Mark unfinished items and uncertainty honestly.
5. Read `references/output-contract.md` before constructing these files.

Gate: no scientific claim enters a slide plan without a real source locator or an
explicit `uncertain`/`missing` status.

### 2. Build the evidence set, then the story

1. Extract research question, method, decisive results, limitations and stated
   conclusions from the actual materials. Preserve page/section/figure/table/data
   locators and exact values/units.
2. Separate direct observations, author interpretations and Agent inferences.
   Never strengthen association into causation or silence into significance.
3. Write one sentence describing what this audience should understand, believe or
   decide after the talk. Use it to choose and order content.
4. Read `references/story-design.md` and create the page plan before editing the
   deck. Allocate all required minutes and slides exactly.
5. Prefer original figures/tables with faithful crops. Do not redraw numbers,
   invent error bars or substitute unsupported visuals.

Gate: every content slide has a single main claim, direct supporting evidence and
a reason for its position. Structural slides use `not_applicable`, not fake proof.

### 3. Edit the real template and bind notes

1. Render/inspect the template and starting deck before editing. Map each planned
   page to an actual master/layout and retain theme, aspect ratio and typography.
2. Perform slide duplication, deletion and reordering before detailed text edits;
   preserve relationships, notes and media. Remove unused placeholders and groups.
3. Keep text, charts and shapes editable. Never replace an entire content slide by
   a flattened screenshot. Avoid distortion, tiny body text and unsupported style
   changes. If a long passage does not fit, revise the narrative rather than hide
   overflow.
4. Use a conclusion-oriented title, one dominant visual and only page-relevant
   text. Include a concise on-slide source locator for every scientific claim.
5. Add speaker notes that explain, qualify and transition instead of repeating the
   visible bullets. Include per-slide timing and links to the evidence map.
6. Prefer embedded notes and also export `speaker_notes.md`. If the available
   editor cannot preserve embedded notes, document that limitation explicitly.

### 4. Prepare bounded Q&A

Anticipate questions on mechanism, data, controls, statistics, alternatives and
limitations. Each answer must cite a slide/source and use the same claim strength
as the deck. If the source cannot answer, say so and suggest what evidence would
be required. Respect exact slide-count limits: use `qa.md` or notes for extra Q&A
unless the case explicitly permits backup slides.

### 5. Render, inspect, repair and audit

Use available tools; the bundled scripts need Python 3 plus LibreOffice and
Poppler for actual rendering:

```bash
python /skills/weekly-skill/scripts/render_preview.py \
  --editable /app/output/presentation.pptx \
  --output-dir /app/output --work-dir /app/work \
  --expected-slides <exact-count>

python /skills/weekly-skill/scripts/audit_output.py \
  --case /input/case.json --output-dir /app/output \
  --expected-slides <exact-count> --duration-seconds <exact-duration>
```

Inspect the rendered pages, not only XML or extracted text. Look for overlap,
clipping, font/formula substitution, stale placeholders, distorted figures,
incorrect chart references and speaker-note mismatches. After a substantive fix,
rerender affected outputs and rerun the audit. Do not invent an issue merely to
satisfy a repair quota; do not claim success after only technical file checks.

Read `references/failure-handling.md` when inputs or tools fail. A partial result
must identify completed components, missing components and the direct cause.

## Completion gates

- Original `output_contract` fields and `case_id` are present and type-compatible.
- Actual slide count and evidence-map rows match the fixed count.
- Time allocations total the specified talk duration; Q&A does not silently add
  slides or minutes.
- Every scientific slide has specific evidence or an honest unresolved status.
- Page text, notes, Q&A and evidence mapping do not contradict one another.
- Editable source, real PDF and real PNG previews exist and were inspected.
- Status, sources, uncertainties and change records describe the actual run.

## Resources

- `references/story-design.md`: narrative, page-plan and Q&A rules.
- `references/output-contract.md`: sidecar schemas and validation semantics.
- `references/failure-handling.md`: partial/failure behavior and recovery.
- `scripts/render_preview.py`: isolated real PDF/PNG rendering with stale-output
  protection and a machine-readable report.
- `scripts/audit_output.py`: contract, deck, evidence, timing and artifact audit.
- `examples/`: synthetic interface demonstration only, never official answers.
