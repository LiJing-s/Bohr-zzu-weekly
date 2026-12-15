# Slide design: from narrative to page-level claims

## One slide, one claim

The title is the claim, not the topic. "Accuracy improves to 83.4% with two-stage training" is a claim; "Experimental Results" is a topic. A listener who reads only the titles should get the paper's argument in order.

Before writing a slide, state its claim in one sentence. If you need "and" twice, split the slide.

## Storyline order

Default order when the task does not fix one:

| # | Role | Claim type | Evidence |
|-|-|-|-|
| 1 | title | paper, authors, venue, one-line takeaway | paper title page |
| 2 | problem | what the paper attacks and why it matters | §1, first figure if it frames the problem |
| 3 | gap | what prior work leaves open | §1–2, related-work table |
| 4–6 | method | core idea, then pipeline, then the one component that matters most | method figure, equations |
| 7–10 | results | one key figure or table per slide, each with the claim in the title | results figures and tables |
| 11 | limitations | what the authors say does not hold | discussion section |
| 12 | conclusion | the authors' claim, restated with the headline number | abstract or conclusion |

When the limit is lower, cut method details before results, and results before the problem and conclusion. When the limit is higher, add one slide per additional key result rather than denser slides.

## Information density

- Body: 3–5 bullets. A bullet is a phrase a speaker can say in one breath: ≤ 12 English words or ≤ 20 CJK characters.
- Never paste a paragraph. A paragraph becomes one bullet (the point) plus notes (the reasoning).
- A slide with a figure carries at most 2 bullets: what to look at, and what it means.
- A slide with a table carries at most 3 rows beyond the header when projected; larger tables go to backup slides with the key rows highlighted on the main slide.
- Numbers on a slide are the ones the claim needs. Secondary numbers go to notes.

## Writing the title

- Length: one line at the template title size, two lines maximum. Check against `template_report.json` (`title` placeholder width) and the `overflow` finding.
- Keep the paper's own terms for methods and datasets; do not invent abbreviations.
- State the direction and the magnitude when the paper gives both: "reduces error by 31%" beats "improves accuracy".

## Bullets

- Parallel grammar: all items start with the same part of speech.
- No trailing sentences like "as shown in Figure 3"; cite with the caption or the source line instead.
- Units attached to every number, written as in the paper (`12.6 meV`, not `12.6meV` or `0.0126 eV`).
- Marks: `≈` only when the paper says "approximately"; `vs.` for comparisons.

## Figures

- Prefer the paper's own figure over a redrawn one; a redrawn figure is a new claim.
- Caption format: `Fig. 3 (p. 5): <short caption>`; keep the label the paper uses so a reader can find it.
- Schematics, pipelines and architecture diagrams are labelled as such in the caption (`pipeline diagram`, `schematic`); never describe them as measurements.
- If a figure is only referenced, the slide says so: `[Fig. 4 — not extractable, see paper p. 7]` and the caption is still printed.
- Cropping: keep axis labels and legends; crop only white margins.

## Tables

- Header row from the paper; rows selected for the claim, not the whole table.
- Values copied exactly, including decimals and units; if the paper reports `83.4` and `±0.2`, write `83.4 ± 0.2`.
- Highlight the paper's own method (bold or marker) so a reader knows which row is the contribution.

## Backup slides

Backup slides hold the second-tier results, full tables, hyper-parameters and proofs. They follow the last main slide, use the same template, carry the same evidence records (`role: backup`), and do not count against the slide limit when the task allows them.

## Language

Write in the language the task names. If the paper is in English and the deck is in Chinese, keep method names, dataset names and units in their original form; translate the claim.
