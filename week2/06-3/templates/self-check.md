# Self-check before writing result.json

Run through this list after the last rebuild. Each line maps to a finding in `check_report.json`, `render_record.json` or `evidence_check.json`, or to a file you can open.

## Storyline

- [ ] Titles read in order tell the paper's argument (open `deck.pptx` in slide sorter view or the PNGs).
- [ ] The claims match the paper's own contribution; nothing is strengthened beyond the abstract or conclusion.
- [ ] Main claims and supporting details are separated; supporting material is in notes or backup slides.

## Evidence

- [ ] `evidence_check.json` has zero errors; every slide has at least one `source_ref`.
- [ ] Every number on a slide appears in `key_facts` with `verbatim: true`, or with a `note`.
- [ ] Figure and table labels on slides match the paper's numbering (`figure_ref_mismatch` = 0).
- [ ] Schematics are captioned as schematics; no other paper's result is presented as this paper's.

## Slides

- [ ] One claim per slide; body has 3–5 bullets (≤ 2 with a figure).
- [ ] No paragraph-length bullets; no sentence copied from the paper as a bullet.
- [ ] Units attached to every number, written as in the paper.

## Template

- [ ] `master_modified` = 0: master, layouts and theme unchanged.
- [ ] `font_not_in_theme` = 0; `below_size_floor` = 0.
- [ ] Title, footer, logo and page number come from the template on every slide (check PNGs).
- [ ] `free_textbox` warnings are limited to captions and are listed in `change_log`.

## Fit and rendering

- [ ] `overflow` = 0; `tight_fit` warnings reviewed.
- [ ] `render_record.page_count_matches` = true; one PNG per slide.
- [ ] Looked at title, figure, table and conclusion PNGs: no clipped text, no distorted figure, no missing glyphs.
- [ ] Fonts substituted on this host are listed under `uncertainty` (not fixed by changing the theme).

## Notes

- [ ] Every slide has notes; `notes_repeat_bullets` = 0.
- [ ] Notes include transition, emphasis, conditions and a follow-up reference.

## Result and outputs

- [ ] `result.json` contains every `output_contract` field and `case_id`; `fields_left_null` are filled or explained.
- [ ] `status` is `complete`, `partial` or `failed` and matches reality; `uncertainty` and `change_log` are written.
- [ ] All artifact paths in `result.json` exist under `/app/output`.
- [ ] No credentials, tokens or API keys appear in any output file.
