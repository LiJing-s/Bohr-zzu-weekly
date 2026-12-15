# Editing a starting deck

Use edit mode when the case provides a starting `.pptx` and an instruction:
compress to N slides, translate, change audience, reorder, add a result page,
remove a page, update one figure.

## 1. Read the starting deck

`pg_intake.py` lists every slide's layout and title. Dump the text as well:

```bash
python3 - <<'EOF'
from pptx import Presentation
for i, s in enumerate(Presentation('/input/start.pptx').slides, 1):
    print(f"--- slide {i} [{s.slide_layout.name}]")
    for sh in s.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip():
            print("  ", repr(sh.text_frame.text.strip()[:160]))
EOF
```

Decide per slide what the instruction requires: `keep`, `replace` (rewrite title and
points in place, keeping layout and run formatting; the page's old pictures/charts/tables
are removed and a new `visual` is placed if the spec has one), `delete`, or insert a new page
`insert_before` / `insert_after` it. Pages the instruction does not name need no entry.

## 2. Spec with operations

```json
{"deck": {"title": "Edited deck", "mode": "edit", "base_deck": "/input/start.pptx", "slide_count": 8},
 "pages": [
  {"n": 1, "op": "replace", "target": 2, "role": "background", "layout": "text", "claim": "New claim",
   "points": ["..."], "evidence": [{"page": 2, "locator": "base slide 2", "quote": "<original text>"}], "notes": "..."},
  {"n": 2, "op": "insert_after", "target": 3, "role": "result", "layout": "visual", "claim": "...", "points": ["..."],
   "visual": {"kind": "figure", "ref": "Fig. 2", "file": "paper/figures/p004_Figure2.png", "caption": "..."},
   "evidence": [{"page": 4, "locator": "Fig. 2", "quote": "..."}], "notes": "..."},
  {"n": 3, "op": "delete", "target": 5, "role": "other", "claim": "", "points": [], "evidence": [], "notes": ""}
 ]}
```

`target` is the **base** page number. For translate / compress / re-audience tasks the
evidence of a replaced page is the original slide text (`locator: "base slide N"`,
`page: N`); when new content is added it needs paper evidence like new mode.
Inserted pages use the base deck's own layouts.

## 3. Build, verify, render

```bash
python3 "$SKILL_DIR/scripts/pg_build.py"  --spec "$WORK/pages.json" --out "$WORK/v1/deck.pptx" --work "$WORK"
python3 "$SKILL_DIR/scripts/pg_verify.py" --spec "$WORK/pages.json" --deck "$WORK/v1/deck.pptx" --work "$WORK" --out "$WORK/v1"
python3 "$SKILL_DIR/scripts/pg_render.py" --deck "$WORK/v1/deck.pptx" --out "$WORK/v1"
```

- `page_diff.md` (in `$WORK`, copied to the output) lists, per base page: kept / replaced /
  deleted, and inserted pages with their new position.
- The verifier checks every `keep` page **and every base page no operation names** against
  the base deck (`kept_unchanged`); a changed kept page fails verification.
- Terminology: in translate / re-audience tasks one source term maps to one target term on
  all pages; symbols and citation numbers stay as they are.
- Compression: delete `optional` pages first, then cut points; never remove the question,
  the main result and the limitation page.

## 4. Versions and rollback

- Each round is a new directory (`v1`, `v2`, …); nothing is overwritten.
- `pg_package.py` copies every `vN/deck.pptx` to `versions/` and lists them in `result.json`.
- Rollback: deliver an earlier version with `--version vN` and record
  "rolled back v3 → v2: <reason>" in `change_log.json`.
- Each `change_log.json` line states what changed, why (which verify/render issue or
  instruction) and the versions involved.
