# Authoring-time validation

Date: 2026-12-15 (Asia/Shanghai)

This file records checks actually executed on the authored Skill. It is not an
official-case result, benchmark score, baseline comparison or claim of scientific
validation.

## Environment used for authoring tests

- Python 3.12.4
- LibreOffice 24.2.7.2
- Poppler `pdftoppm` 24.02.0 and `pdfinfo`
- Linux x86_64 workspace

## Passed checks

1. Both scripts and the test module compiled with `python -m py_compile`.
2. Five standard-library unit tests passed:
   - valid toy contract technical audit;
   - scientific evidence without a specific locator is rejected;
   - an omitted original contract field is rejected;
   - mapping-style contract fields are preserved;
   - a declared field type mismatch is rejected.
3. A real two-slide synthetic FODP fixture was converted to editable PPTX using
   LibreOffice, then rendered by the bundled script to a two-page PDF and two
   real 120-DPI PNG previews.
4. The full audit passed with zero errors: contract fields, case ID, PPTX slide
   references, two evidence rows, 120 allocated seconds, PDF/PNGs, notes, Q&A,
   change log and render report were present and consistent.
5. Visual inspection identified that the first slide-2 draft did not label A/B
   values separately. The fixture was corrected to show A=10 and B=12, converted
   and rendered again. Both final preview pages were inspected; the revised text
   was readable without observed clipping or overlap. The audit was rerun and
   remained at zero errors.
6. A missing-input rendering test returned exit code 1 and `status: failed` at
   `input inventory`. It produced neither a fake PDF nor fake PNG previews.
7. The Skill passed the creator's structural validator, UTF-8/JSON parsing,
   resource-count/size and no-symlink checks.

## Observed limitation

The deliberately simple smoke deck has sidecar notes for both pages but no
embedded PowerPoint notes parts. The audit therefore reports one explicit warning.
This is disclosed rather than counted as proof that embedded notes work. Official
runs must use available Office tooling to preserve/embed notes where possible or
honestly report the fallback.

## Scope not covered

- No official fixed case or whiteboard was accessed or run.
- No official score, quality gain or efficiency gain was measured.
- Technical/render checks do not certify scientific correctness, audience fit or
  visual quality for future cases.
- Template fidelity and embedded-note preservation still depend on actual case
  materials and runtime Office tools.
