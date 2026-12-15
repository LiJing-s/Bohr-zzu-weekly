# Minimal example (illustrative)

This example shows the interface and the full call sequence on one public paper and one template. The outputs quoted here are **illustrative** — they are shortened from a local script-level trial and are not formal case results.

## Input

```
input/
  case.json        {"case_id": "example-001", "paper": "paper.pdf", "template": "template.pptx",
                    "slide_limit": 5, "language": "en",
                    "output_contract": {"fields": ["pptx_path", "evidence_map_path", "render_record_path",
                                                   "status", "uncertainty", "change_log"]}}
  paper.pdf        a 15-page arXiv paper with Figures 1–5 and Tables 1–4
  template.pptx    a master/layout template with "Title Slide", "Title and Content" and "Picture with Caption" layouts
```

## Calls

```bash
python3 scripts/inspect_template.py input/template.pptx --out work/template_report.json
python3 scripts/pdf_extract.py input/paper.pdf --out work/paper_index/
# agent writes work/evidence_map.json (5 records) and work/deck_spec.json (5 slides), then:
python3 scripts/pdf_extract.py input/paper.pdf --index work/paper_index/paper_index.json --check-evidence work/evidence_map.json
python3 scripts/build_deck.py --spec work/deck_spec.json --template input/template.pptx --evidence work/evidence_map.json --out work/deck.pptx
python3 scripts/check_deck.py work/deck.pptx --template input/template.pptx --evidence work/evidence_map.json --index work/paper_index/paper_index.json --out work/check_report.json
python3 scripts/render_preview.py work/deck.pptx --template input/template.pptx --out work/preview/
python3 scripts/make_result.py --case input/case.json --contract work/contract_fields.json --evidence work/evidence_map.json --check work/check_report.json --render work/preview/render_record.json --out output/result.json
```

## Illustrative outputs

`paper_index/paper_index.json` (abridged):

```json
{"status": "ok", "pages": 15,
 "captions": [{"type": "figure", "id": "Figure 1", "page": 3}, {"type": "table", "id": "Table 2", "page": 8}]}
```

`build_deck.py` → `deck.pptx.build_log.json` (abridged):

```json
{"slides": [{"slide_id": "S03", "layout": "Picture with Caption", "placeholders_filled": ["title", "picture", "caption"],
             "title_size_pt": 20, "fit": {"title": {"ratio": 0.6}}}],
 "warnings": ["S02: title size reduced 44 -> 28 pt to fit"]}
```

`check_deck.py`:

```json
{"slides": 5, "errors": 0, "warnings": 4}
```

`render_preview.py` → `preview/render_record.json` (abridged):

```json
{"status": "ok", "pptx_slides": 5, "pdf_pages": 5, "png_count": 5,
 "pdf_fonts": ["DejaVuSans", "LiberationSans"], "theme_fonts_missing_on_host": ["Calibri"]}
```

`output/result.json` (fields filled by the agent after `make_result.py`):

```json
{"case_id": "example-001", "status": "complete",
 "pptx_path": "deck.pptx", "evidence_map_path": "evidence_map.json", "render_record_path": "preview/render_record.json",
 "uncertainty": {"fonts_substituted_on_host": ["Calibri"], "notes": "Preview rendered with substituted fonts; .pptx keeps theme fonts."},
 "change_log": [{"slide": "S02", "finding": "overflow", "fix": "title shortened, size 44->28 pt"}]}
```

## What the agent wrote by hand in this example

- `work/storyline.md` — problem, gap, core idea, key results with labels and pages, limitations, conclusion.
- `work/evidence_map.json` — one record per slide with `source_refs` and verbatim `key_facts` (for example `28.4 BLEU`, `Figure 1`, page 3).
- `work/deck_spec.json` — titles as claims, 3–5 bullets each, a picture on S03, a 4-row table on S04, notes for every slide.
- The remaining `result.json` fields: `status`, `uncertainty.notes`, `change_log`.
