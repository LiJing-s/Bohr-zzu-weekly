# Minimal call example — ILLUSTRATIVE ONLY

> Synthetic 2-page PDF, default python-pptx template, synthetic numbers. This is not
> one of the challenge's fixed cases and shows no real scientific content; it only
> demonstrates the interface.

## Input (illustrative)

```text
/input/case.json      {"case_id": "EXAMPLE-2", "output_contract": {"deck": "pptx path", "evidence_map": "md"},
                       "template": "template.pptx", "paper": "paper.pdf", "slide_count": 3}
/input/task.md        "Make a 3-slide deck from paper.pdf with template.pptx."
/input/paper.pdf      synthetic 2-page PDF: one figure (Figure 1), one table (Table 1)
/input/template.pptx  template with Title Slide / Title and Content / Two Content layouts
```

## Calls

```bash
export SKILL_DIR=/skills/weekly-skill WORK=/app/work OUT=/app/output
python3 $SKILL_DIR/scripts/pg_intake.py --case /input/case.json --task /input/task.md --inputs /input --work $WORK
python3 $SKILL_DIR/scripts/pg_paper.py --pdf /input/paper.pdf --work $WORK
#   -> work/paper/figures.json: {"label": "Figure 1", "page": 1, "file": "paper/figures/p001_Figure1.png", ...}
# the agent reads the pages and writes work/pages.json (3 pages, each with evidence)
python3 $SKILL_DIR/scripts/pg_build.py  --spec $WORK/pages.json --out $WORK/v1/deck.pptx --work $WORK
python3 $SKILL_DIR/scripts/pg_verify.py --spec $WORK/pages.json --deck $WORK/v1/deck.pptx --work $WORK --out $WORK/v1
python3 $SKILL_DIR/scripts/pg_render.py --deck $WORK/v1/deck.pptx --out $WORK/v1
python3 $SKILL_DIR/scripts/pg_package.py --case /input/case.json --work $WORK --output $OUT \
        --spec $WORK/pages.json --version v1 --change-log $WORK/change_log.json
```

## Output (shape only)

```text
/app/output/
├── result.json          {"case_id": "EXAMPLE-2", "status": "complete|partial", "deck": "EXAMPLE-2.pptx",
│                         "evidence_map": "evidence_map.md", "checks": {...}, "uncertainty": [...]}
├── EXAMPLE-2.pptx       editable deck: claims as titles, points, figure crop, notes with evidence, source line
├── EXAMPLE-2.pdf        LibreOffice export        ├── previews/slide-1.png …
├── pages.json           the page-level spec       ├── page_check.json   verify result per page
├── evidence_map.md      page → evidence + numbers ├── render_report.json, build_log.json, CHANGELOG.md, UNCERTAINTY.md, versions/
```

Console of the verify step on the example (synthetic values):

```json
{"all_pass": true, "summary": {"pages": 3, "passed": 3, "numbers_total": 6, "numbers_not_found": 0}, "failed_pages": []}
```
