# Visual and export specification

## Encoding

The default color-vision-deficiency-aware palette is paired with semantic labels and line styles:

| Meaning | Color | Additional encoding |
|---|---|---|
| Material | `#0072B2` | Solid directed line |
| Energy | `#D55E00` | Solid directed line |
| Information | `#009E73` | Dotted directed line |
| Sequence | `#4B5563` | Solid directed line |
| Dependency | `#CC79A7` | Solid directed line |
| Activation | `#009E73` | Directed arrow |
| Inhibition | `#D55E00` | Terminal T-bar |
| Association | `#6B7280` | Direction only when supported |
| Inferred/uncertain | Semantic color | Dashed line and text disclosure |

Entity fills distinguish apparatus, process, stage, input/output, data, decision, sample/waste, milestone, molecule, cell, organelle, and compartment. Labels and legends remain editable text. Source IDs appear in node captions; complete mappings and versions remain in `source_map.json`.

## Canvas and typography

Start from case-required dimensions. Otherwise the IR defaults to 1600×1000 and expands to reduce crowding. Actual node boxes, routes, and canvas dimensions are recorded. Use a white background unless specified. Prefer a demonstrated font supporting the figure languages; fallbacks are Arial, Noto Sans CJK SC, Microsoft YaHei, sans-serif.

A font-family declaration does not prove availability or embedding. Inspect rendered glyphs. For PDF use `pdffonts` when available and retain actual output. If unavailable report `not_checked`; never claim embedded fonts. Plain SVG text references fonts rather than embedding glyphs.

## Export

The editable master is `{case_id}.svg`. Request only case-required formats; this challenge normally requires PNG and PDF. `--dpi 300` computes the minimum pixel width from SVG dimensions and increases the requested width if needed. The exporter writes PNG pHYs metadata without altering rendered pixels and measures effective dpi. It replaces existing PNG `pHYs` blocks with one correct block, validates unique chunk structure/CRC/IEND, and requires `pdfinfo` to measure one unrotated PDF page whose dimensions match the SVG. If this verification software is unavailable, preserve the artifact and report partial rather than certifying PDF completion.

Automatic mode tries available CairoSVG, Inkscape, rsvg-convert, and Chromium backends without installation. Chromium uses an SVG-sized zero-margin custom print page. External/active SVG references are rejected. A file signature alone is not visual or scientific correctness.

## Required page review

Inspect direct PNG and PDF rendered back to an image in addition to SVG:

1. missing/garbled glyphs and font substitution;
2. clipping, critical ellipsis, overlap, detached labels/arrows, and canvas overflow;
3. arrow/T-bar direction, attached endpoints, split/join/recycle/waste paths, and dense crossings;
4. legend colors/styles, entity names/counts, panels, and step order;
5. chart axes, units, point positions, zero bars, and source-data agreement;
6. requested dimensions, effective resolution, and SVG/PNG/PDF consistency.

Record actual observations and page/element deviations. If only XML/signature checks ran, mark visual review pending and the result partial.
