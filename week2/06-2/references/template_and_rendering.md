# Template, editing and rendering contract

## Template inspection comes first

Before editing, render the actual template and starting deck if available. Record:

- slide aspect ratio and exact dimensions;
- master/layout names and count;
- title, body, image and footer placeholders;
- fonts, sizes, palette, package/theme identity if accessible;
- required original slides, logos, acknowledgement or attribution;
- designated software and export version.

Prefer named layouts/placeholders and non-destructive edits. Do not replace the
template by an unrelated theme. New objects should reuse its spacing and hierarchy;
retain the required title, footer, page numbering and institutional identity.

When an `edit/adapt` starting deck is supplied, determine which content must remain
before deleting or duplicating slides. Complex layouts, embedded charts, SmartArt,
animations, grouped objects or strict placeholder IDs need a designated
template-aware editor. The bundled UNO builder is a conservative fallback, not a
certification of those features.

## Layout gate

One slide communicates one claim. Prefer concise phrases over paragraphs and keep
body text readable at presentation distance. Rewriting, splitting within a hard page
cap by exchanging less important content, or changing layout is preferable to
automatic shrinking below the template's readable range.

Visual evidence deserves more area than a long explanation. Preserve figure labels,
units, legends and necessary caption conditions. Every page still needs a concise
source cue even when the detailed map is separate.

Fonts applied locally must cover their actual characters. For Chinese, inspect
titles, tables, notes, annotations and legends—not just a global sans-serif setting.
Record observed substitutions; do not promise identical cross-machine rendering.

## Required visual review

Export the final source presentation through the requested/available software and
inspect every page image. A static check can miss a slide that opens but looks
wrong. Use at least 120 DPI for review previews, zooming further for small captions.
Record per page:

- readable title and body, no clipping or overflow;
- no unintended overlaps, edge collisions or footer collisions;
- no missing glyphs or surprise font substitutions;
- source figure identity/crop and numeric/unit correctness;
- notes present and source cue visible;
- issue found, action taken and recheck state.

`passed` means these checks were actually inspected. `not_run` and `not_applicable`
are not passes. A PDF that can be parsed is not automatically visually correct.

## Editability and version record

Text should remain text, tables/charts/diagrams should remain appropriate editable
objects, and source images should remain replaceable assets. Do not present a full
slide bitmap as an editable deck. Audit notes relationships and leftover
placeholders in addition to visual output.

Record actual LibreOffice/Office or designated tool version, PDF exporter, renderer,
font inspection result, input template hash, source and exported artifact hashes,
and chronological changes. Do not record an unobserved Microsoft PowerPoint version.

