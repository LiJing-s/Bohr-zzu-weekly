# Validation record — v2

Date: 2026-12-14  
Scope: local synthetic validation only. No official case, whiteboard, Harness execution, or comparison result was used.

## Environment actually used

- Remote Linux x86-64 sandbox
- Python 3.12.4
- CairoSVG 2.9.1 for real PNG/PDF rendering
- Poppler `pdfinfo`, `pdffonts`, `pdftotext`, and `pdftoppm`
- Deterministic generation/editing/validation scripts use the Python standard library; no runtime installer is included.

## Automated synthetic regressions

`python3 tests/run_tests.py` completed with **42 tests, 0 failures, 0 errors**. Coverage includes:

1. Case-named editable SVG, native glyphs, full source map, and evidence files.
2. Byte-identical generation across working directories and six real two-run comparisons.
3. Missing evidence, unknown endpoints, missing source files, excerpt mismatch, and stale-output cleanup.
4. Forward/reverse/bidirectional port semantics and actual rendered endpoint direction.
5. Distinct parallel/reciprocal routes and self-loop bounds.
6. Unknown-direction uncertainty, flow coverage, and annotation provenance.
7. Malicious connection/series ID containment and generated XML parsing.
8. Non-finite numbers (including `1e400`) and duplicate JSON keys.
9. Ordinary line versus trajectory semantics, grouped-bar categories, zero-height zero bars, and bar bounds.
10. Exact CSV values (including 310.5), readable ticks, and nonnumeric-data failure without imputation.
11. Existing tspan IDs/comments and non-target semantics preserved during SVG edits.
12. Drawing replacement and input/report path-alias rejection.
13. Honest unavailable-renderer and external-reference failure paths.
14. Real 300+ dpi PNG and one-page PDF validation with embedded-font inspection.
15. Native page-review/finalization gates and SVG-masquerading-as-export rejection.
16. Output-contract types/optional nulls and glyph/template synchronization.

The first expanded run had two failures: a reverse-flow test initially reused physically incompatible old ports, and `1e400` bypassed the initial non-finite-number guard. The test semantics and parser were corrected; all 42 tests then passed. No failure was hidden by removing assertions.

## Independent adversarial review and corrections

Independent read-only reviews reproduced false-completion paths with emptied source rows/review checks/reproducibility arrays, off-canvas detours, detached high-count ports, duplicate PNG `pHYs`, weak PDF checks, external CSS (including escaped `@import`), duplicate bar categories, contradictory panel membership, source-editor document-node loss, a falsified final source register, duplicated run identities, and unaudited self-loop ports. The implementation now binds the final result, source map and native review to current IR/artifacts, requires distinct two-run identities and six hash comparisons, constrains ordinary/self-loop routes and ports, replaces DPI metadata, requires measured PDF geometry, rejects external/escaped stylesheet content, validates unique categories/panels, and preserves full-document nodes. Fifteen regressions (tests 28–42) cover these findings. An end-to-end negative control also copied the completed synthetic run, emptied source bindings, substituted absent review artifacts/hashes and emptied review checks, then ran `collect` and `finalize`; finalization returned 2 with source-map and review-binding errors. The strict final evidence pipeline was rerun with current hashes; the recorded passed audit belongs only to that run.

## Real synthetic export and native review

The development run `bohrium/development/v2-final-example-run` was generated from the included synthetic IR. It is outside the Skill package.

- Direct PNG: 4688×2250 px, effective 300.032 dpi; SHA-256 `64fb10ae700f28a3b91d12e182963e9e08b4dafc349f07f1cf1b6246ac285927`.
- PDF: one page, 1125×540 pt; SHA-256 `df85749ed27f74e3ecc182e25d81ba504ad14176b6200d2185ae47acdbbfd6f5`.
- `pdffonts` reported all tested PDF fonts embedded.
- PDF was independently rasterized with `pdftoppm` and inspected separately from the direct PNG.
- Source map: 19/19 semantic elements covered; 19 pass, 0 warn, 0 fail before native-review status is applied.
- Reproducibility: six deterministic artifacts matched byte-for-byte across two independent runs.

Native review of the actual SVG, direct PNG, and PDF back-render confirmed five source-faithful entities, F1→P1→R1 material flow, T1→C1 information flow, two ordered step badges, attached arrow endpoints, visible labels, matching legends, and no clipping/overlap. No quantitative series exists in this example. The reviewed development run then passed `quality_audit.py`, `case_tool.py collect`, `finalize`, and `audit` with 15 declared artifacts and completed status.

An earlier direct-PNG inspection exposed connection labels obscured by white text stroke despite valid PDF text extraction. The renderer was changed to use real white label backgrounds and no obscuring text stroke; new PNG/PDF previews were generated and inspected. This issue is covered by the recorded development history rather than presenting first-pass output as flawless.

## Packaged examples versus development review

The packaged `.example.json` files and `output.svg` come from the actually inspected final synthetic run. Their completed status applies only to that invented example. PNG/PDF binaries are excluded from the Skill package because submitted resources must be UTF-8 text files.

## Package checks

`scripts/validate_submission.py` checks frontmatter, UTF-8 text, Python/JSON/SVG syntax, referenced resources, synthetic labeling, credentials, personal paths, caches/binaries, symlinks, file count/size, and total size. Final package results are recorded separately in the delivery report.

## Explicitly unverified or limited

- Official DeepSeek Harness, three fixed cases, repetitions, whiteboards, and quality/efficiency gains.
- Native Office internal-object editing; only SVG source-preserving editing was executed.
- Every possible renderer, operating system, font configuration, dense layout, or source-specific morphology.
- Universal scientific correctness: native judgment remains case-specific and is not replaced by the synthetic review.
