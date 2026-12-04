# literature-pdf-parser

Agent-callable scientific PDF parsing Skill for complete extraction, conservative multi-column ordering, structured sections, complex-table reconstruction, formula review, scanned-page OCR and page/block-level evidence.

## Contents

- `SKILL.md`: runtime workflow, review gates, failure states and minimal invocation.
- `scripts/inspect_input.py`: validates the case and enumerates exact output fields.
- `scripts/extract_pdf.py`: Poppler native-block extraction with optional MuPDF evidence.
- `scripts/build_tables.py`: page-local table grids, Markdown, HTML and review flags.
- `scripts/ocr_pages.py`: conditional Tesseract OCR with boxes and confidence.
- `scripts/render_regions.py`: real page/table PNG rendering.
- `scripts/assemble_result.py`: baseline plus Agent-authored task-result assembly.
- `scripts/check_result.py`: case/result/evidence/artifact validation.
- `references/`: extraction, OCR and output-contract rules.
- `assets/`: explicitly synthetic interface examples.

Core dependencies are Python 3.10+ and Poppler. MuPDF and Tesseract are optional and detected at runtime; missing OCR never produces invented text.

The Skill is designed for `/input` → `/app/work` → `/app/output`, normally installed at `/skills/weekly-skill`. Start with `SKILL.md`. No official case, prepared answer, platform score or Token is included.
