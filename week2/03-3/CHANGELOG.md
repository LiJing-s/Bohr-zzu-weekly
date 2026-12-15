# Changelog

## 2.1.0

- Fixed SVG/PDF font reports overwriting each other and made node-size legends show actual distinct sizes.
- Added same-compartment topological ranks, density/height guidance and scaled/custom overlap gates.
- Added relation/entity compatibility, state-parent and external-ID checks.
- Added actual input inventory SHA-256/byte manifests and primary-source integrity warnings.
- Bound final SVG/PNG/PDF and semantic JSON to their export/audit hashes; added stale-file refusal tests.
- Preserved v2.0.0 behavior through the original regression suite and added 12 targeted tests (32 total).

## 2.0.0

- Rebuilt the source-first workflow around explicit entity, relation, source-map, layout,
  export and finalization gates.
- Added deterministic editable SVG, typed endpoints, feedback routing, multi-compartment and
  membrane constraints, automatic legend generation, sourced visual encoding and two-render
  reproducibility checks.
- Added JSON Schemas, reusable style/layout/glyph assets, a synthetic minimal interface
  example, negative self-tests and text-only submission validation.
- Documentation describes actual capability boundaries and observed metrics only; no score or
  same-input baseline improvement is claimed.
