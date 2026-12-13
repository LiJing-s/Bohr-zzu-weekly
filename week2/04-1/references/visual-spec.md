# Visual and export specification

## Encoding

The default palette is color-vision-deficiency-aware and is paired with semantic labels and line styles:

| Meaning | Color | Additional encoding |
|---|---|---|
| Material | `#0072B2` | Solid directed line |
| Energy | `#D55E00` | Solid directed line |
| Information | `#009E73` | Dotted directed line |
| Sequence | `#4B5563` | Solid directed line |
| Dependency | `#CC79A7` | Solid directed line |
| Inferred/uncertain | Existing semantic color | Dashed line and text disclosure |

Entity fills distinguish apparatus, process, stage, input/output, data, decision, and terminator. Labels and legends remain editable text. Source IDs appear in small node captions and full mappings remain in `source_map.json`.

## Canvas and typography

Start from dimensions required by the case. If none are specified, the IR defaults to 1600 × 1000 and expands only to reduce crowding, recording actual output dimensions. Use a white background unless the case states otherwise. Prefer a font available in the execution environment with demonstrated support for the figure's languages; the SVG fallback list is Arial, Noto Sans CJK SC, Microsoft YaHei, sans-serif.

A font-family declaration does not prove font availability or embedding. Inspect rendered glyphs. For PDF, use `pdffonts` when available and retain its actual output. If no font inspection tool exists, report `not_checked`; never claim embedded fonts.

## Export and review

SVG is the editable master for deterministic generation. PNG defaults to 2400 px width in the export command unless the original case requires another resolution. PDF is vector when produced by CairoSVG, Inkscape, or rsvg-convert. For Chromium, the exporter uses an SVG-sized, zero-margin custom print page when dimensions are available to prevent the default A4 page from cropping wide figures; the rendered PDF still requires inspection. A valid file signature establishes file type only, not scientific or visual correctness.

Inspect a real render for:

1. missing/garbled glyphs and font substitution;
2. clipping, ellipsis on critical labels, overlap, and canvas overflow;
3. arrow endpoint/direction clarity at splits, joins, cycles, and dense crossings;
4. consistent legend colors/styles and scientific entity names;
5. chart axis labels, units, point positions, and source-data agreement;
6. requested page/canvas dimensions and usable resolution.

Record what was actually inspected. If only SVG XML was parsed and no renderer was available, state that PNG/PDF and visual glyph review were not performed. Preserve the SVG and mark the final case partial when required exports cannot be produced.
