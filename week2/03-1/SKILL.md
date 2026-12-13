---
name: biological-mechanism-pathway
description: Use when an Agent must create or edit an evidence-grounded biological mechanism, signaling-pathway, gene/protein interaction, compartment, or pathway-data figure and deliver editable SVG plus rendered PNG/PDF with source traceability. Particularly relevant when the input is a paper, PDF, source data, mechanism narrative, or an existing SVG requiring source-preserving edits. Do not use for differential-expression statistics, experimental design, general manuscript writing, or purely decorative illustration without mechanism claims.
---

# Evidence-grounded biological mechanism and pathway figures

Convert actual source material into a scientific figure whose entities, relations, visual encodings, and edits can be independently checked. The closest non-trigger is statistical analysis or manuscript beautification: this Skill covers the scientific content, layout, editability, and export of mechanism/pathway figures, not the analysis that produced the source data.

## Non-negotiable rules

1. Read the actual `/input/case.json`, task statement, `environment/resources.yaml`, PDFs, data files, and existing artwork before choosing content. A filename, domain label, figure number, or prior biological knowledge is not evidence for a mechanism or value.
2. Never infer a relation from noun co-occurrence. Every entity and relation needs a `source_refs` entry with a precise locator. Do not invent external IDs, quotations, source versions, measurements, or tool results.
3. Do not silently resolve ambiguous names, missing directions, contradictory data, or unknown compartments. Encode what is supported, add an uncertainty record, and use uncertain visual semantics where needed.
4. Do not submit prepared answers or formal test outputs. The bundled examples are synthetic interface examples only.
5. Save honest partial deliverables early. Distinguish `missing_material`, `unresolved_judgement`, and `execution_failure`; an export failure does not erase a valid editable source or evidence ledger.
6. Keep work in `/app/work` and final deliverables in `/app/output`. Preserve every field in the original `output_contract`, including fields that must be null with an explanation.

## Runtime procedure

Resolve `SKILL_ROOT` to the directory containing this `SKILL.md` (normally `/skills/weekly-skill` in the evaluator), not to the process working directory. Use Python 3.10+; the core scripts use only the standard library.

### 1. Establish the contract and source inventory

Read `case.json` and the task statement before drawing. Record:

- `case_id`, requested operation (create or edit), required artifacts, formats, dimensions, and every original `output_contract` field;
- input paths, file types, source versions available in the material, and hashes for primary files;
- available PDF/text/render/font tools declared in `environment/resources.yaml`;
- whether the task concerns a primary biological source for a figure, actual source data for a chart, or preservation of an existing editable artifact.

For a PDF, extract and read the relevant text and inspect the relevant rendered page when spatial relationships matter. For source data, inspect the actual rows and fields used by an encoding. Do not treat a pre-existing caption or label list as a substitute for the source when the task supplies the original source.

Create `/app/output` immediately. A useful source hash command is:

```bash
python "$SKILL_ROOT/scripts/pathway_tool.py" hash --paths /input/source.pdf /input/data.csv
```

### 2. Build the evidence-bound model

Read `references/model-spec.md` and create `/app/work/model.json`. Start with `/app/work`, never with a preconceived pathway layout.

Apply these scientific decision rules:

- Distinguish `gene`, `protein`, `complex`, `family`, `cell_type`, and `compartment` context. Do not merge a family with one measured member or a gene with its protein product.
- Preserve source wording in `label`; use `canonical_label`, aliases, species, and external IDs only when supported by the input or an available authoritative resource.
- Render genes in italics and proteins in roman type by default; do not infer species-specific capitalization conventions without evidence.
- Map activation, inhibition, binding, modification, recruitment, and transport to their explicit `relation_type`. Keep `directed`, `undirected`, and `unknown` direction distinct. Binding is undirected in this schema; unknown direction uses a dashed neutral line with `?` and no target marker, not an arrow to a guessed target.
- Preserve parallel branches, feedback loops, modification labels, and compartments required by the task. A cleaner layout is not permission to omit a supported relation.
- Unknown direction or uncertain evidence must have a matching uncertainty record and is drawn with dashed/question-mark semantics.
- Every numeric `data` value must come from the inspected source data. Declare color/size domains from the actual mapping requirement; never normalize away a stated threshold or sign.
- Give each compartment a stable ID and explicit order. Place extracellular, membrane, cytosolic, nuclear, or other entities only where the evidence supports. In a compartmentalized model, a null compartment requires an uncertainty record and is rendered in a separate `Unspecified compartment` region, never assigned to the last declared compartment.

### 3. Validate before rendering

```bash
python "$SKILL_ROOT/scripts/pathway_tool.py" check \
  --model /app/work/model.json \
  --report /app/work/validation.json
```

Fix all errors. Warnings require a scientific or engineering decision, not automatic dismissal. In particular, check duplicate labels across entity types, unsourced claims, invalid endpoints, inconsistent encodings, and missing uncertainty records.

### 4A. Create a new editable figure

```bash
python "$SKILL_ROOT/scripts/pathway_tool.py" render \
  --model /app/work/model.json \
  --out /app/output
```

The renderer writes real vector `pathway.svg`, normalized `model.json`, entity/relation/source ledgers, `legend.json`, and `validation.json`. The SVG groups compartments, edges, nodes, and legends separately. IDs such as `node-E1` and `edge-R1` are stable; text remains text, and no bitmap is embedded. Numeric values remain available as `data-value-*` attributes, element titles, and structured ledgers rather than being forced into crowded node labels.

### 4B. Preserve an existing SVG during an edit

When the task asks to edit an existing SVG, do not regenerate the whole figure from the model. Copy the source into `/app/work`, record its hash, and create an operations JSON as described in `references/model-spec.md`.

```bash
python "$SKILL_ROOT/scripts/pathway_tool.py" edit \
  --source /input/figure.svg \
  --model /app/work/model.json \
  --case /input/case.json \
  --operations /app/work/edits.json \
  --out /app/output/pathway.svg \
  --report /app/output/change_records.json
```

Only targeted IDs may change. Preserve unrelated elements, attributes, styles, mixed text whitespace, and text. The editor validates case identity and every operation's source reference, then reparses the serialized SVG and repeats the non-target diff. An edit that cannot find exactly the intended source text or target ID must fail rather than broadening its scope. If the input is not SVG, use an available declared editor/converter and document any conversion limitation; do not claim source preservation that was not achieved.

### 5. Export and inspect real renderings

Use an exporter available in the runtime. `auto` tries CairoSVG, `rsvg-convert`, Inkscape, a headless browser, and Matplotlib in that order. The Matplotlib backend parses the final SVG subset directly and therefore also preserves source edits; it requires an existing Matplotlib/NumPy installation and is not a general-purpose SVG browser. It rejects unsupported transforms, nested SVG, mixed/nested text, clipping/masks/filters, linked content, unsupported path commands, and unknown markers rather than omitting them silently.

```bash
python "$SKILL_ROOT/scripts/pathway_tool.py" export \
  --svg /app/output/pathway.svg \
  --out-dir /app/output \
  --formats png,pdf \
  --report /app/output/export_report.json
```

An explicit exporter or browser can be supplied with `--exporter` or `--browser`; never assume a personal installation path. Export failure is recorded honestly and does not delete the SVG.

Inspect the rendered PNG/PDF, not only file existence. Check:

- activation arrows, inhibition bars, binding/modification/transport semantics, direction, and feedback routing;
- compartment placement and membrane-spanning entities;
- label legibility, gene/protein typography, clipping, overlap, and line crossings;
- exact agreement between relation styles, data colors/sizes, and the generated legend;
- PDF/PNG dimensions and whether fonts were substituted or remain unverified.

If corrections are needed, change the evidence model or targeted edit operations and repeat the relevant validation/export. Do not make undocumented manual changes to only one output format.

### 6. Preserve the original output contract

Create `/app/work/contract_values.json` with a value for every original `output_contract` field. Use paths relative to `/app/output` where possible. If a requested result is genuinely unavailable, use null and explain why; never invent a value.

```bash
python "$SKILL_ROOT/scripts/pathway_tool.py" finalize \
  --model /app/work/model.json \
  --case /input/case.json \
  --contract-values /app/work/contract_values.json \
  --out /app/output \
  --allow-partial
```

`result.json` includes the contract values at top level and under `contract_results`, plus `case_id`, status, artifact hashes, source records, uncertainties, change records, validation, and export checks. For an edit-only workflow, append `--edit-report /app/output/change_records.json` so actual operations, before/after hashes, and source-preservation checks enter the final result; evidence ledgers missing from the edit output are derived from the validated model without regenerating the SVG.

The finalizer is strict by default. A `complete` status requires the formal case identity, readable contract, required non-null/non-empty fields and valid paths, real SVG, valid validation report, and verified required PNG/PDF exports. Model, SVG, edit-report, and export-artifact SHA-256 values must all bind to the current files; stale reports or previews cannot be finalized as complete. Missing reports, unresolved execution/material/export limitations, contract-key collisions, and invalid artifacts produce `partial` or retain `failed`. `--allow-partial` permits saving such an honest partial result with exit code 0; it never upgrades the status. If exports may be slow, run this command once with `--allow-partial` before export to retain an early partial result, then rerun it after successful export and inspection.

### 7. Final scientific and technical audit

Before finishing, independently compare the source, model, SVG, and preview:

- each displayed entity and edge resolves to a valid source locator;
- no unsupported aliases, IDs, directions, or numerical mappings entered the figure;
- all required branches, feedback loops, compartments, legends, and formats are present;
- every uncertainty and modification is visible in structured records;
- all original contract fields are present and paths resolve;
- no synthetic example or self-test artifact has been substituted for the actual case.

Use `complete` only when requested scientific content and exports are complete and checked. Use `partial` when a usable artifact exists but material, judgement, or export limitations remain. Use `failed` only when no usable primary result can be delivered; still retain diagnostics and the evidence ledger.

## Efficiency and repeatability

The deterministic scripts consume no model requests. The platform allows at most 64 model requests and 900 seconds per case, with 16384 tokens per response including reasoning. Prefer one well-formed model, one validation pass, one rendering pass, and targeted corrections over repeated aesthetic regeneration. Save an honest SVG/ledger/result checkpoint before potentially slow exports; external exporter attempts default to 45 seconds each. Reserve time for actual preview inspection and contract finalization. Layout is deterministic for identical model input; scientific correctness still requires source-to-figure review.
