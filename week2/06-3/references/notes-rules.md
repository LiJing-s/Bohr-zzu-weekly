# Speaker notes: say what the slide does not

Notes are read by the presenter, not the audience. They carry what the slide deliberately leaves out: why this slide comes here, what to stress, under which conditions the claim holds, and what to answer if asked.

## Structure of a note (3–6 sentences, 60–150 words)

1. **Transition** (1 sentence): connects to the previous slide. "Having seen the pipeline, here is what it buys us."
2. **Emphasis** (1–2 sentences): the one thing the audience must remember from this slide; name the number if there is one.
3. **Conditions and limits** (1–2 sentences): dataset, setting, assumptions under which the claim holds, taken from the paper.
4. **Follow-up evidence** (1 sentence): the figure, table or section to open if asked; backup slide number if one exists.

Example (illustrative):

> Transition: The previous slide showed the two-stage training; this one shows the effect. Emphasis: the headline is 83.4%, a 31% relative drop in error over the single-stage baseline. Conditions: this is on ImageNet-1K at 224 px; at 384 px the gap narrows to 18% (Table 4). Follow-up: if asked about ablations, open backup slide 14, which reproduces Table 5.

## Rules

- Never restate the bullets. If a note contains every bullet verbatim, `check_deck.py` flags `notes_repeat_bullets`; rewrite it.
- Numbers in notes carry units and the source label, exactly as in the evidence map.
- Write in the presenter's voice, in the deck language. Short sentences; no bullet symbols.
- Do not add claims that the paper does not make. A note may explain, not extend.
- Mention the figure or table by the paper's label so the presenter can find it.
- For the title slide: one sentence on why the audience cares, one on what will be shown.
- For the conclusion slide: the take-away sentence to say last, and the limitation to acknowledge first if a question comes.

## Notes for slides with no figure

When a slide only cites a reference (`[Fig. 4 — not extractable, see paper p. 7]`), the note tells the presenter what the figure shows in the paper and where to find it, so the slide can still be talked through.

## Generating notes separately from slide text

Write notes in a separate pass after the slide text is final, reading the evidence record (`notes_plan`, `source_refs`, `key_facts`) rather than the bullets. This keeps the notes from echoing the slide. `build_deck.py` uses `deck_spec.slides[].notes`; if it is empty it falls back to `evidence_map.notes_plan`, which is a plan, not a finished note — always write the finished note.

## Backup slides

Backup notes are shorter: what the slide answers and which question it belongs to.
