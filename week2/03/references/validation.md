# Validation record and review boundaries

## Authoring-time checks

On 2026-12-13, the synthetic suite completed 19 checks with exit status matching expectation. The run used Python 3.12.4 and Matplotlib 3.10.9. Two independent runs produced identical hashes for `diagram_spec.json`, SVG, PNG, and PDF. The primary synthetic example completed with zero builder warnings.

The suite exercised:

- linear relations, a branch, a feedback inhibition edge, and four compartments;
- explicit retention of an unknown relation/direction as uncertain;
- distinct IDs carrying the same visible label, with an ambiguity warning;
- valid numeric node-color and node-size mappings;
- rejection of an absent direction, a missing target entity, and an explicit-color/data-mapping conflict;
- one SVG label replacement, unchanged original-file hash, non-target structural preservation, and re-export;
- actual case inventory, successful public-field-list contract validation, and rejection of incomplete results, a missing `content_map` field, and a declared artifact that does not exist.

SVG XML and semantic IDs, editable SVG text, PNG dimensions, and PDF header/EOF were checked. PNG and a PDF page rendered by `pdftoppm` were visually inspected. The edited SVG was exported through LibreOffice and `pdftoppm`, and the resulting PNG was visually inspected. An earlier ImageMagick export with incomplete visual content was rejected after visual review; the exporter now prefers a verified LibreOffice/PDF chain when higher-priority backends are unavailable and includes a raster-content heuristic.

## Scoring dimensions

| Dimension | Implemented evidence | Boundary |
|---|---|---|
| Actual effect | Entity/relation evidence ledger, compartment layout, generated legend, editable SVG, PNG/PDF, manifest, dynamic result-contract checks | Scientific correctness on the three official cases must be established by the platform run |
| Use gain | Repeatable command workflow and early partial artifacts | No baseline-Agent comparison or time/redraw gain is claimed |
| Innovation | Structured semantic mapping, explicit unknown direction, glyph/overlap/export checks, semantic SVG IDs, non-target edit comparison | These are implemented capabilities, not a measured leaderboard gain |
| Reliable experience | Deterministic repeat test, failure cases, partial manifest, separate ambiguity/material/tool failure rules | Official Harness stability and repeated platform runs remain unverified locally |
| Ecosystem | Usage guide, schema and method references, synthetic example, reusable scripts, self-test and package checker | Public reuse and maintenance beyond this version are not yet measured |
| GitHub addition | Package checker supports final `GITHUB_URL.txt` validation | No URL is included before the user supplies the real public repository |

## Public-resource verification

After Bohrium Vouch authorization, public dataset version 1 was downloaded. Its manifest SHA-256 is `cf70d8581bffaefe5348bb99fa1590e14e443011b7ccdcb03d8bc22dfb50fe00`, matching the challenge metadata. The inspected public files are `resources/example-input.json` and `resources/output-contract.md`.

The public interface example defines `output_contract` as the field list `case_id`, `status`, `editable_source`, `export_artifact`, `content_map`, `compliance_checks`, and `exceptions`. The synthetic example and result-path validator were aligned with this list. The result also retains sources, uncertainties, and change records required by the task statement. Actual workorders may include `artifacts/figure-workorder.json` and source data.

The public archive does not contain `environment/resources.yaml`; the task states that runtime resources are listed there. The Skill reads that file at execution time when present. Local tool checks do not constitute verification of every official runtime tool.

No official cases, whiteboards, hidden tests, benchmark scores, or native platform traces are included.
