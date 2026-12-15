# Evidence-linked academic slides

Reusable Skill for **challenge-20870c35** (academic presentation organization).
It turns supplied scientific materials into an editable, audience-aware and
time-bounded presentation with page-level source mappings, notes, Q&A and real
rendered inspection copies.

This repository does **not** contain official test cases, whiteboards, benchmark
scores or pre-generated formal answers. The included example uses synthetic
content solely to demonstrate the interface.

## Package layout

- `SKILL.md`: Agent trigger, execution workflow and completion gates.
- `references/story-design.md`: narrative and Q&A method.
- `references/output-contract.md`: evidence/result/sidecar conventions.
- `references/failure-handling.md`: honest partial and failure behavior.
- `scripts/render_preview.py`: actual PDF/PNG exporting.
- `scripts/audit_output.py`: deterministic presentation/output audit.
- `examples/`: clearly labelled synthetic interface example.
- `tests/test_tools.py`: standard-library unit tests using toy artifacts.
- `VALIDATION.md`: actual authoring-time checks and their limits.

## Requirements

- An Agent runtime capable of loading `SKILL.md` and reading/editing the supplied
  PDF, Office template and starting deck.
- Python 3.10+ for the bundled scripts; only Python's standard library is used.
- LibreOffice (`soffice` or `libreoffice`) plus Poppler (`pdftoppm`) for real
  rendering. `pdfinfo` is recommended for page-count verification.
- A suitable Office/PDF editor already provided by the runtime. The scripts do
  not silently install scientific or Office dependencies.

There are no downloaded models, external APIs, private files or runtime network
requirements in the bundled helpers.

## Official invocation

1. Install/copy this Skill at `/skills/weekly-skill` with `SKILL.md` at its root.
2. Provide the original `/input/case.json`, `/input/task.md` and real materials.
3. Ask the Agent to complete the academic presentation task using this Skill.
4. The Agent reads `environment/resources.yaml`, works under `/app/work`, and
   writes actual results under `/app/output`.
5. The original case `output_contract` always takes precedence over sidecar names
   and examples. In particular, `result.json` must retain every original field
   and the correct `case_id`.

Canonical generated artifacts are:

```text
/app/output/
├── presentation.pptx
├── presentation.pdf
├── previews/slide-001.png        # one real preview per page
├── evidence_map.json
├── speaker_notes.md
├── qa.md
├── change_log.md
├── render_report.json
├── audit_report.json
└── result.json
```

Other names are allowed only when compatible with the case contract and the
audit invocation is adjusted accordingly. Runtime Office/PDF/PNG files are not
part of this text-only Skill package.

## Deterministic helper usage

Render first, replacing `<N>` with the exact case slide count:

```bash
python /skills/weekly-skill/scripts/render_preview.py \
  --editable /app/output/presentation.pptx \
  --output-dir /app/output \
  --work-dir /app/work \
  --expected-slides <N>
```

Then audit, replacing `<N>` and `<T>` with the exact page count and duration in
seconds:

```bash
python /skills/weekly-skill/scripts/audit_output.py \
  --case /input/case.json \
  --output-dir /app/output \
  --expected-slides <N> \
  --duration-seconds <T>
```

The audit exits zero only when its technical/consistency checks pass. A passing
audit does not certify scientific correctness or visual quality; inspect the
actual rendered pages. A failing audit leaves a real `audit_report.json` with
direct errors and warnings.

## Minimal example

`examples/task.md` contains a two-slide synthetic request. Its source excerpt,
case interface and illustrative JSON outputs show the expected data flow.
Run the workflow against that material to produce new artifacts; do not copy the
illustrative JSON as an execution result.

Example command using a newly generated demo deck and an arbitrary work area:

```bash
python scripts/render_preview.py \
  --editable /tmp/demo-output/presentation.pptx \
  --output-dir /tmp/demo-output --work-dir /tmp/demo-work \
  --expected-slides 2
```

## Verification and maintenance

Run the tests from the Skill root:

```bash
python -m unittest discover -s tests -v
python -m py_compile scripts/render_preview.py scripts/audit_output.py
```

For a full functional check, generate an editable toy deck from the synthetic
example, render it with LibreOffice, then run the complete output audit. Keep the
resulting Office/PDF/PNG artifacts outside the Skill resource package.

When changing the workflow, update `SKILL.md`, the relevant references, examples,
tests and this README together. Record actual tool versions and observed limits
in validation records; never substitute planned commands for executed tests.

## Boundaries

- Source scientific correctness is limited to the supplied materials; this Skill
  does not independently validate the study.
- Automated checks cannot prove correct visual hierarchy, audience fit or sound
  scientific interpretation. Human/Agent inspection remains a completion gate.
- Embedded notes, chart editability and exact template fidelity depend on the
  Office editing tools supplied by the runtime. Limitations must be disclosed.
- Missing sources, undecidable claims and failed operations are different states
  and must not be collapsed into a generic success or generic failure.

## GitHub publication note

The pre-publication package intentionally omits `GITHUB_URL.txt` rather than
using a fake address. Before formal submission, put the real public repository
URL on its first line; optionally put the work's relative path on line two. Check
the public URL without login and rerun package validation after this change.
