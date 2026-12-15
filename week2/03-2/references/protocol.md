# Evidence-to-figure protocol and gate semantics

## Phase records

Keep immutable `entities.json`, `relations.json`, `source_map.json` and `layout.json` inputs in
work storage. Every script loads them afresh. Resolved layout, generated legend, audit report,
export check and reproduction record are derived artifacts; never hand-edit these to conceal a
failure. Fix the source JSON and rerun.

## Gate A: contract and evidence

Exit when every requested source has either been parsed or explicitly listed as unreadable,
the input hashes/locators are known, and output fields/formats are recorded. Parsing success is
not scientific validation. OCR text must be checked against the page for names, signs and
numbers. `run_state.json` records unrecovered missing material.

## Gate B: naming and relation semantics

Exit only with zero `fail` issues in `audit_report.json`. Internal checks cover unique stable
IDs, allowed entity types, identity ambiguity, membrane compatibility, relation endpoint
compatibility, undirected binding, missing transport compartments, unmarked directed cycles,
source registry integrity and complete entity/relation/encoding coverage. Warnings are allowed
only for honest unresolved uncertainty and propagate to the final status.

## Gate C: layout and legend

Exit when every audited entity appears exactly once, all endpoints route to their own nodes,
feedback is visibly distinguishable without changing its semantics, every compartment and
legend item is present, and labels do not overlap in the inspected preview. Resolved
coordinates are saved for review and hash comparison. More decoration is never an exit goal.

## Gate D: editable source and exports

Exit only when SVG parses, contains semantic layers and live text, has no embedded raster
stand-in, and all requested actual exports exist and are nonempty. PNG effective resolution is
calculated from actual pixels versus source CSS dimensions and checked against the requested
DPI (normally 300). PDF must be a real PDF/vector export; available font tools must report all
fonts embedded. If an inspection tool is unavailable, the check is explicitly unverified and
the output remains at most partial.

Visual review is separate from XML/file checks. Inspect exported previews for clipping,
spelling, arrowheads, line crossings, membrane placement, Chinese glyph coverage and legend
agreement. A converter's successful exit code alone is insufficient.

## Gate E: reproducibility and result

`reproduce` performs two fresh renders in separate temporary directories and compares hashes
for canonical semantic inputs, resolved layout, generated legend and SVG. `finalize` refuses
to write `result.json` on any audit/export failure, failed reproduction, missing original
contract field, nonexistent declared file, or prohibited successful status. Warnings and
uncertainty yield `partial`; otherwise the tool writes `complete`.

If a late edit changes an entity or relation, repeat Gates B–E. If only layout changes, repeat
C–E. If only an export changes, repeat D–E. Preserve old logs outside final output; do not
report a hash or check produced for a superseded source.

## Honest efficiency evidence

Count only observed rerender/export commands, corrected entity/relation entries and actual
human interventions. Wall-clock timing, if retained, must be measured by the runtime. Do not
fabricate a no-Skill run, estimate a baseline as a measurement, or convert audit counts into a
quality score. The platform's same-input control is the evidence for comparative gains.
