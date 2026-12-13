# Validation record

Date: 2026-12-13  
Scope: local synthetic validation only. No official case, whiteboard, score, or comparison result was available or used.

## Environment actually used

- Windows 11 x64
- Python 3.12.14
- Microsoft Edge 159.0.4402.55 for the real Chromium export checks
- Poppler `pdftoppm` for rendering the exported PDF back to PNG for inspection

The deterministic scripts use the Python standard library. No package was installed for this validation.

## Automated synthetic tests

`python3 tests/run_tests.py` completed with **12 tests run, 0 failures, 0 errors**:

1. Minimal source-bound apparatus generation, layered SVG, contract placeholder, and element-to-source mapping.
2. Byte-identical SVG across repeated runs and different working directories.
3. Rejection of missing source references and unknown connection endpoints.
4. Case-ID mismatch returns nonzero while preserving an honest partial result without a fabricated figure.
5. Port ownership and direction consistency checks.
6. Recycle/cycle connections remain visible even when excluded from automatic rank assignment.
7. Existing SVG text/attribute edits preserve the original hash, XML editability, and untouched text attributes.
8. CSV extraction retains exact numeric values, including 310.5, and produces an editable two-series chart.
9. Readable 1/2/2.5/5×10ⁿ axis ticks are produced without changing source data or the data domain.
10. Missing/non-numeric table values fail without interpolation or imputation.
11. Explicitly unavailable renderer produces a nonzero exit and no fake PNG/PDF.
12. Finalization rejects `completed` when no real export/preview exists, rejects a `source_map` provenance file misrepresented as an editable master, accepts an honest partial result, and passes the subsequent audit.

These tests use temporary workspace directories and retain run artifacts for inspection. They are not official Harness runs.

## Real export and visual checks

### Synthetic apparatus example

The included `examples/minimal/output.svg` was exported with Chromium to PNG and PDF, and both were actually rendered for inspection.

- PNG: 1800 × 864 px; SHA-256 `70903f943db4b7ad592d0bfc4bff60b9d2dce6db0999abb150c10a3be65fbcaf`.
- PDF: SVG-matched 1500 × 720 px zero-margin custom page; SHA-256 `5c333e36ccb9e90da2687076dafaac01ed4c9f43d418ac4ec8f28c0fa46e7f2c`.
- PDF was rasterized with `pdftoppm` and inspected separately from the direct PNG.

The final visual review confirmed the complete title, five entities, two material connections, one information connection, two step badges, source-ID captions, legend, and synthetic-example annotation. No clipping, overlap, or truncated source caption remained in the final PNG/PDF preview.

Two defects were found and corrected during validation rather than hidden:

- Multi-source captions initially used a long prefix and were visually truncated. Captions now contain compact source IDs, and truncation produces a `source_caption_truncated` warning while full references remain in attributes/source map.
- Direct Chromium PDF printing initially cropped the wide figure on a default A4 page. The exporter now creates an SVG-sized zero-margin print page; the corrected PDF passed visual inspection.

### Chinese glyph smoke check

A separate synthetic Chinese apparatus figure was rendered at 1500 × 812 px. The title, apparatus labels, material label, source ID, and Chinese synthetic-example annotation were inspected and were readable without missing-glyph boxes. This establishes only the tested Windows/Edge rendering path, not universal font availability.

### Numeric chart smoke check

The two-series chart generated from the actual synthetic CSV arrays was rendered at 1500 × 1000 px and inspected. Both series, data points, legend, axis titles, and readable ticks (0/5/10/15/20 and 300/305/310/315/320) were visible. The plotted values remained those extracted from the CSV; no interpolation or smoothing was applied.

PNG/PDF binaries are intentionally not included in the submitted Skill resources because the contest restricts those resources to UTF-8 text files. The included SVG is a real editable example and can be independently rendered.

## Package checks

`python3 scripts/validate_submission.py --root .` checks constrained frontmatter, directory naming, UTF-8 decoding, JSON/Python/SVG syntax, missing referenced resources, synthetic-example labeling, personal absolute paths, likely token patterns, cache/binary artifacts, symlinks, file count, individual size, and total size. The final package passed these checks. `GITHUB_URL.txt` is intentionally absent until the user supplies a real public repository link.

## Explicitly unverified or out of scope

- Official DeepSeek Harness execution, the three fixed cases, official repetitions, whiteboards, quality/efficiency gains, and scores.
- Native Office internal-object editing; only SVG source-preserving editing was executed locally.
- CairoSVG, Inkscape, and rsvg-convert export paths; Chromium was the actual tested renderer.
- PDF font embedding: `pdffonts` was unavailable, so the export report records `not_checked` and no embedding claim is made.
- Universal behavior on every operating system, font configuration, dense layout, or unsupported input format.

A local successful test is evidence for the specific executed behavior only. The Skill preserves honest `partial`/`failed` states when required inputs, software, exports, or reviews are unavailable.
