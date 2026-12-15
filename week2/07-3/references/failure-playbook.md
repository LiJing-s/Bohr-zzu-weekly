# Failure playbook

## Inputs

| situation | action |
|---|---|
| `case.json` has no `output_contract` | proceed; `result.json` carries standard fields and notes the fact |
| contract field the packager cannot map (`not_available`) | write `overrides.json` `{"<field>": "<path>"}` and re-run `pg_package.py --overrides` |
| several PDFs / materials | the paper named in `task.md` / `case.json` is primary; others are cited with their own page numbers |
| scanned PDF (`index.json` warning) | OCR with the environment tool, rebuild `pages.jsonl`, mark OCR-derived pages in `uncertainty`, verify numbers against the page image |
| figure is a bitmap without a caption line | no crop possible; cite by label only if the text describes it, otherwise skip and say so |
| crop is wrong (includes text, cuts the figure) | do not use it; cite the figure in a point; record "crop unreliable for Fig. N" |
| template has no placeholders | the builder uses text boxes; record "template without placeholders" in `uncertainty` |
| starting deck unreadable | report `failed`; do not rebuild from scratch unless the task allows |

## Build / verify

| situation | action |
|---|---|
| `invalid_spec` / `invalid_edit_spec` | read `errors`: missing `n/role/claim/evidence`, bad `target` |
| `title_ok` false | the slide title differs from `claim` — usually a wrong `layout` (no title placeholder → text box); check `build_log.json` |
| `points_missing` | a point was not written (empty body placeholder chosen); set `layout` explicitly |
| `numbers_not_found` | see `evidence-rules.md` |
| `kept_unchanged` false | a kept page differs from the base deck: the build touched it — rebuild with the correct ops |
| body shrunk to 12 pt and still `body_overflow` | cut points to ≤ 3 and ≤ 16 words |
| `visual_status: missing_file` | `visual.file` does not exist under `/app/work`; re-copy the path from `figures.json` or drop the visual |
| `chart_failed` / `table_failed` | categories and series lengths must match; fall back to a table or points |

## Render

| situation | action |
|---|---|
| soffice hangs | the script uses an absolute profile path and a 240 s timeout; retry with a fresh `--out` |
| `fonts` for the template's fonts | never change fonts; record substitution and inspect glyphs |
| source line overlaps a template footer | evidence stays in the notes and the evidence map regardless; if the preview confirms a visible overlap, note it in `uncertainty` with the page id |

## Budget

| situation | action |
|---|---|
| past ~45 requests or 600 s | stop planning; build, verify, render and package the current spec with `--status partial` |
| spec too long for one response | write it in two parts and merge: `python3 -c "import json;a=json.load(open('p1.json'));b=json.load(open('p2.json'));a['pages']+=b['pages'];json.dump(a,open('pages.json','w'))"` |
| time runs out before render | package with `--status partial`; `uncertainty` must say "render check not run" |
