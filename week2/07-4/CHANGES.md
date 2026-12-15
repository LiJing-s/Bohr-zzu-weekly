# Changes

## 1.1.0 (v2) — 2026-12-15

- `pg_verify.py`: new `coverage` block checking the six elements the challenge scores
  (main line, page structure, figure/table citation, narrative order, template
  constraint, export render) and a `template_integrity` check that compares the deck's
  slide masters, layouts and theme XML byte-for-byte with the case template;
  `complete_ok` = pages pass + no element false. Edit mode judges main line and order on
  the changed pages only.
- `pg_build.py`: `replace` now removes the page's old pictures/charts/tables before
  placing the new visual (`removed_visuals` in the build log); layout fallback by
  placeholder composition when template layout names do not match the hints.
- `pg_package.py`: `result.json` carries `checks.coverage`, `checks.template_integrity`
  and `run` (stage timestamps + the agent's `budget.json` request tally); `complete`
  requires `complete_ok` and render `ok`.
- Docs: SKILL.md (coverage step, budget.json, version 1.1.0), spec-format.md
  (`deck.thesis`, `deck.skip_roles`, replace semantics), editing.md, render-review.md
  (coverage table), README.md.

## 1.0.0 (v1)

- First spec-driven version: pages.json spec, build / verify / render / package scripts.
