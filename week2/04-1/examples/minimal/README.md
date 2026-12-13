# SYNTHETIC minimal example — NOT an official case result

This example demonstrates the complete interface using invented material in `material.md`. It is not one of the organizer's cases, a whiteboard, a benchmark result, or evidence of an official score.

## Input

- `case.json`: synthetic case ID and an illustrative output contract.
- `material.md`: two paragraphs describing a reservoir, pump, reactor, sensor, controller, material flow, information flow, and two operating steps.
- `ir.json`: source-bound transcription with registered paragraph locators, stable component IDs, ports, connections, and steps.

## Call

From the Skill root:

```bash
python3 scripts/diagram_tool.py run \
  --case examples/minimal/case.json \
  --ir examples/minimal/ir.json \
  --output /tmp/source-bound-minimal
```

Expected command status is `partial`, because this command creates the editable SVG and evidence bundle but does not pretend that PNG/PDF export or visual review has occurred.

## Included illustrative outputs

The following files were actually generated from the included synthetic IR by `diagram_tool.py`:

- `output.svg`: editable layered SVG with native text/shapes, separate entity and connection layers, arrow markers, source attributes, and a synthetic-example annotation.
- `result.example.json`: partial structured result with the synthetic case ID, artifacts, sources, uncertainty about pending exports, and the illustrative object-valued contract field `scientific_judgment` initialized to `{}` pending native review.
- `validation.example.json`: actual mechanical validation result; scientific semantics remain `not_determined_by_script`.
- `source_map.example.json`: actual element-to-paragraph mapping.

They are interface examples only. `result.example.json` preserves the actual run's relative artifact paths (`diagram.svg`, `source_map.json`, etc.), which resolve in the command's output directory, not beside this renamed `.example.json` copy. The packaged `output.svg` is a renamed copy of that run's `diagram.svg`; only selected illustrative outputs are included. Do not use their scientific content to answer any other case.

## Optional real export

When a supported renderer is already available:

```bash
python3 scripts/export_svg.py \
  --input /tmp/source-bound-minimal/diagram.svg \
  --output-dir /tmp/source-bound-minimal \
  --formats png,pdf --report /tmp/source-bound-minimal/export_report.json
```

No PNG/PDF binaries are included in the Skill package because submitted resources must be UTF-8 text files. Lack of included binaries is not a claim that runtime export is unnecessary.

## Finalization pattern

After real export and native source/visual review, create a result-content JSON that populates `scientific_judgment` and every other original contract field, declares the actual export/preview artifacts, and sets an evidence-supported status. Then run:

```bash
python3 scripts/case_tool.py finalize \
  --case examples/minimal/case.json \
  --output /tmp/source-bound-minimal \
  --content /tmp/source-bound-result-content.json
```

The finalizer rejects `completed` when no real export/preview is declared and present. This behavior is covered by the synthetic local tests.
