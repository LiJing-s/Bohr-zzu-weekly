# Exceptions: detect, handle, record

Every exception leaves three traces: a `status` in `result.json`, an entry in `change_log`, and a visible mark on the slide when content is missing. Never skip silently and never fill the gap with invented content.

## 1. PDF is encrypted or permission-restricted

**Detect** — `pdf_extract.py` returns `status: encrypted` (pdftotext reports a password, or `pypdf` cannot decrypt with an empty password); the paper file opens only with a password.

**Handle** — Try an empty password once (pypdf `decrypt("")`). If that fails, check whether the case provides a password in `task.md` or the case file. If none, do not guess: set `status: failed`, state `encrypted_pdf` under `uncertainty`, and still write `result.json` with every contract field (`null` where unknown). Do not substitute another paper.

## 2. No text layer (scanned PDF) or formulas are images

**Detect** — `paper_index.status == no_text_layer`, or page text is far shorter than the page count suggests; captions found: 0. Formulas as images: equation numbers present but no formula text around them.

**Handle** — Use the OCR tool named in `environment/resources.yaml` if one is installed (`ocr-tool`); run it per page to produce text, save to `/app/work/paper_index/ocr/`, and set `extracted_assets[].method: ocr`. Record OCR-derived text as non-verbatim in `key_facts` (`verbatim: false`, note `ocr`). If no OCR tool exists, build the storyline from the abstract, figure captions rendered as images (read them) and the case's task description; mark every claim `partial` and set `status: partial`. Equations: reference them by number and page (`Eq. 3, p. 4`) and do not retype them unless the OCR output is unambiguous.

## 3. A figure cannot be extracted

**Detect** — `pdfimages` yields nothing for the page (vector graphics), the crop is wrong, or the image is below 150 dpi at slide size.

**Handle** — Render the page at 200 dpi with `pdftoppm -f P -l P -r 200 -png` and crop the figure region; if the region cannot be located, fall back to `reference_only`: the slide prints `[Fig. N — not extractable, see paper p. P]` in the picture area and the caption underneath, and `figures[].mode: reference_only`. Record in `change_log` and `uncertainty`.

## 4. Template has too few or unsuitable placeholders

**Detect** — `template_report.json` shows no title placeholder on the chosen layout, no body, no picture placeholder, or only one body where two columns are needed.

**Handle** — Pick another layout from the same template that has what is needed (`layouts` mapping in `deck_spec`). If none exists, place the element inside the area of an existing placeholder (the scripts do this for pictures, tables and captions) and record it under `free_elements` / `free_textbox`. Do not add placeholders to the layout and do not edit the master. If a title cannot be placed, use the body's first paragraph as the claim and record `title_placeholder_missing`.

## 5. Fonts missing on the rendering host

**Detect** — `render_record.json → theme_fonts_missing_on_host` is non-empty, or `pdffonts` lists fonts that are not the theme's families.

**Handle** — Do not change the theme. The `.pptx` keeps the theme fonts so it renders correctly on a machine that has them; the PDF/PNG preview is produced with the substituted fonts and `uncertainty.fonts_substituted_on_host` lists them. If the task requires the preview to be faithful, install the fonts named in the template (if the case provides them) and re-render; record the installation in `change_log`.

## 6. Slide limit forces cuts

**Detect** — `build_deck.py` stops with `slide_limit exceeded`, or `check_deck.py` reports `slide_limit_exceeded`.

**Handle** — Cut in this order: supporting method details, secondary results, then the gap slide. Keep title, problem, core method, one result per main claim, limitations, conclusion. Move cut slides to backup (`backup: true`) when the task allows backups; otherwise drop them and list the dropped slide ids in `change_log` with the reason. Never merge two claims into one slide to fit.

## 7. Time or request budget is running out

**Detect** — Fewer than 10 requests or 120 s remain before Stage 4 finishes.

**Handle** — Save the current deck spec, build with what exists, run `check_deck.py` once, render once, write `result.json` with `status: partial`, and list the stages not completed under `uncertainty`. A complete, honest partial deliverable scores above an unfinished polished one.

## 8. `output_contract` fields are unknown or ambiguous

**Detect** — `make_result.py` prints fields under `fields_left_null`, or a field name has no counterpart in the run's artifacts.

**Handle** — Read the `execution-contract` and `interface-example` documents again for the field's definition. If still unclear, fill the field with the closest honest artifact or `null`, and describe the ambiguity under `uncertainty`. Do not drop the field.
