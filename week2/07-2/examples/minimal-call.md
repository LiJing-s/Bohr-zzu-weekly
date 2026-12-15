# Minimal call example — ILLUSTRATIVE ONLY

> This example uses a **synthetic** paper and the default python-pptx template. It is not one of
> the challenge's fixed cases and shows no real scientific content. It only demonstrates the
> interface: input → commands → output files.

## Input (illustrative)

```text
/input/case.json      {"case_id": "EXAMPLE-001", "output_contract": {"deck": "pptx path", "evidence_map": "json"},
                       "template": "template.pptx", "paper": "paper.pdf", "slide_count": 4}
/input/task.md        "Make a 4-slide deck from paper.pdf with template.pptx."
/input/paper.pdf      a 1-page synthetic PDF with one figure
/input/template.pptx  a template with Title Slide / Title and Content / Two Content layouts
```

## Calls

```bash
export SKILL_DIR=/skills/weekly-skill WORK=/app/work OUT=/app/output
python3 $SKILL_DIR/scripts/inspect_case.py --case /input/case.json --task /input/task.md --inputs /input --work $WORK
python3 $SKILL_DIR/scripts/extract_source.py --pdf /input/paper.pdf --work $WORK
#   -> work/source/captions.json: {"label": "Figure 1", "page": 1, "image": "source/figures/p001_Figure1.png", ...}
# the agent reads the page text and writes work/plan.json (4 slides, every slide with sources)
python3 $SKILL_DIR/scripts/build_deck.py --plan $WORK/plan.json --out $WORK/v1/deck.pptx --template /input/template.pptx --work $WORK
python3 $SKILL_DIR/scripts/render_check.py --deck $WORK/v1/deck.pptx --out $WORK/v1/render
python3 $SKILL_DIR/scripts/write_result.py --case /input/case.json --work $WORK --output $OUT \
        --plan $WORK/plan.json --deck $WORK/v1/deck.pptx --render-dir $WORK/v1/render --status complete
```

## Output (shape only; values are synthetic)

```text
/app/output/
├── result.json          {"case_id": "EXAMPLE-001", "status": "complete", "deck": "EXAMPLE-001.pptx",
│                         "evidence_map": "evidence_map.json", "artifacts": [...], "uncertainty": [...]}
├── EXAMPLE-001.pptx     editable deck: 4 slides, speaker notes with evidence, source line per slide
├── EXAMPLE-001.pdf      LibreOffice export
├── previews/slide-1.png … slide-4.png
├── evidence_map.json / evidence_map.md   slide → sources, numeric check (e.g. 11/11 verified)
├── render_report.json   {"ok": true, "pages_rendered": 4, "fonts_missing": ["Calibri"], "issues": [...]}
├── CHANGELOG.md, UNCERTAINTY.md, plan.json, source_index.json, versions/v1.pptx
```

Typical console output of the builder on this example:

```json
{"status": "ok", "mode": "new", "slide_count": 4, "issues": [], "sha256": "..."}
```
