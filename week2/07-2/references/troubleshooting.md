# Troubleshooting

## Input problems

| symptom | what to do |
|---|---|
| `/input/case.json` has no `output_contract` | proceed with the standard result fields; `write_result.py` records the fact in `uncertainty` |
| contract fields are unknown names | map them yourself in `result_extras.json` (`{"<field>": <value>}`); leave nothing `not_available` without a reason |
| several PDFs / materials in `/input` | the paper named in `task.md`/`case.json` is the primary source; others are supporting sources — cite them with their own page numbers and list them in `sources` of the result |
| PDF is scanned (`low_text_pages` covers most pages) | run the environment OCR tool (`resources.yaml` lists it) page by page into `$WORK/source/ocr/pNNN.txt`, rebuild `pages.jsonl` from the OCR text, mark text "OCR-derived" in `uncertainty`, and verify every number on a slide against the rendered page image |
| figure is a bitmap without a caption line | crop is impossible by caption; if the paper text describes it, cite by label only; otherwise skip the figure and say so |
| figure crop is wrong (includes body text, cuts the figure) | do not use it: cite the figure in a bullet; record "crop unreliable for Fig. N" |
| template has no layouts with placeholders | builder falls back to text boxes; add `uncertainty` "template without placeholders, text boxes used" |
| starting deck cannot be opened | report `failed` with the error; do not rebuild the deck from scratch unless the task allows it |

## Build problems

| symptom | what to do |
|---|---|
| `invalid_plan` | read `errors`, fix `plan.json` (missing fields, bad role, bad target) |
| text shrunk to 12 pt and still `overflow_risk` | cut bullets to ≤ 3 and ≤ 16 words; move detail to notes |
| `visual_status: missing_image` | the crop path in the plan does not exist: re-copy from `captions.json` or drop the visual |
| `visual_status: chart_failed` | check categories/series lengths match; fall back to a `table` or bullets |
| wrong layout chosen | set `layout_hint` to `title` / `section` / `content` / `two_content` / `picture` |

## Render problems

| symptom | what to do |
|---|---|
| soffice hangs | the script passes an absolute profile path and a 240 s timeout; retry with a fresh `--out` directory |
| `fonts_not_installed` for the template's fonts | do not change fonts; report substitution and inspect glyphs |
| preview shows overlapping footer | see `render-checklist.md` step 6 |

## Budget problems

| symptom | what to do |
|---|---|
| past 45 model requests or 600 s | stop planning; run steps 3 → 6 with the current plan and `status: partial` |
| `plan.json` too long for one response | write it in two files `plan_part1.json` / `plan_part2.json` and merge with a one-line python command |
| time runs out before render | deliver `.pptx` + `plan.json` + `result.json` with `uncertainty: "render check not run"` |
