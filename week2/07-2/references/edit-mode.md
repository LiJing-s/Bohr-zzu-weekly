# Edit mode: changing a starting deck without breaking the rest

Use edit mode when the case provides a starting `.pptx` and an instruction (compress to N slides,
translate, re-audience, reorder, add a result slide, remove a slide, update one figure).

## 1. Read the starting deck first

`inspect_case.py` lists every slide's layout and title. Additionally dump each slide's text:

```bash
python3 - <<'EOF'
from pptx import Presentation
p = Presentation('/input/start.pptx')
for i, s in enumerate(p.slides, 1):
    print(f"--- slide {i} [{s.slide_layout.name}]")
    for sh in s.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            print("  ", repr(sh.text_frame.text.strip()[:160]))
EOF
```

Decide per slide what the instruction requires: keep, replace the content (title + bullets),
delete, or insert a new slide before/after it. Slides not named by the instruction are `keep`.

## 2. Plan with operations

```json
{"deck": {"mode": "edit", "base_deck": "/input/start.pptx", "slide_count_target": 8},
 "slides": [
  {"id": "k1", "op": "keep", "target": 1, "role": "title", "title": "", "bullets": [], "notes": "", "sources": []},
  {"id": "r2", "op": "replace", "target": 2, "role": "background", "title": "New claim",
   "bullets": ["..."], "notes": "...", "sources": [{"page": 1, "locator": "Abstract", "quote": "..."}]},
  {"id": "d5", "op": "delete", "target": 5, "role": "other", "title": "", "bullets": [], "notes": "", "sources": []},
  {"id": "n6", "op": "insert_after", "target": 3, "role": "result", "title": "...", "bullets": ["..."],
   "notes": "...", "sources": [{"page": 4, "locator": "Fig. 2", "quote": "..."}]}
 ]}
```

`target` is the **base deck** page number (1-based). `replace` rewrites the title and body text of
that slide in place, keeping its layout and run formatting; `insert_*` adds a slide using the base
deck's own layouts. Every inserted or replaced slide needs the same `sources` as in new mode — when
the instruction is "translate" or "compress", the source is the original slide text: set `page` to
the base slide number and `locator` to "base slide N".

## 3. Build, diff, verify

```bash
python3 "$SKILL_DIR/scripts/build_deck.py" --plan "$WORK/plan.json" --out "$WORK/v1/deck.pptx" --base-deck /input/start.pptx --work "$WORK"
python3 "$SKILL_DIR/scripts/render_check.py" --deck "$WORK/v1/deck.pptx" --out "$WORK/v1/render"
```

- `page_diff.md` lists, per base page: kept / replaced / deleted, and inserted pages with their new
  position. Check that every page not named by the instruction reads `kept`.
- Terminology consistency in translate/re-audience tasks: the same source term must map to one
  target term on all slides; keep symbols and citation numbers unchanged.
- Compression: delete `optional` slides first, then cut bullets; never delete the question, the
  main result and the limitation slide.

## 4. Versions and rollback

- `v1` is the first edit; each further change is `v2`, `v3` (new directory, never overwrite).
- `write_result.py` copies every `vN/deck.pptx` to `/app/output/versions/vN.pptx` and lists them in
  `result.json.versions`; the delivered deck is the last one whose render report is `ok`.
- Rollback = point `--deck` at an earlier version and re-run `write_result.py`; record
  "rolled back v3 → v2: reason" in `change_records`.
- Each `change_records` line states what changed, why (which render issue or instruction), and the
  version numbers.
