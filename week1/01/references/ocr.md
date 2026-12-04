# OCR decision guide

1. Use `pages.json` to identify pages with `scanned=true`. Do not OCR healthy text pages by default.
2. Check actual commands and languages through the script. Tesseract and `pdftoppm` are required; no network installation is assumed.
3. Render at 250 dpi by default. Use `--dpi 300` for small text when the remaining time and memory permit.
4. Start with `--psm 3` for automatic multi-column page segmentation. Use `--psm 6` only for a verified single uniform block; it can interleave columns.
5. Use `--lang eng` for English or an actually installed language combination such as `--lang chi_sim+eng`. Missing language data is an explicit blocker, not a reason to substitute another language silently.
6. Read `ocr_pages.json`: line text, raw words, physical page, bbox and confidence are evidence. Mean confidence below 70 or empty recognition produces a non-success page status.
7. Inspect the rendered page for low-confidence scientific notation, numbers, signs, Greek letters and table alignment. OCR text is not a verbatim source quote until checked against the image.

If the engine is unavailable, the script returns `status=unavailable` with affected pages and no fabricated text. Keep other completed pages and set the final result to `partial` or `failed`, depending on whether the missing pages are essential.
