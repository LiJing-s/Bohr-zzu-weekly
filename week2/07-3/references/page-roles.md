# Page roles, density, order, audience

## Roles

| role | what the page owes the audience | typical visual |
|---|---|---|
| `title` | topic, venue, speaker | none |
| `section` | one phrase dividing parts | none |
| `background` | why the problem matters now, 2–3 sourced facts | optional figure |
| `gap` | what prior work leaves open | none |
| `question` | the research question in one sentence | none |
| `method` | one mechanism per page: inputs → operation → output | method figure |
| `setup` | data, metrics, baselines, budget | table |
| `result` | one key result and the figure that proves it | figure / chart |
| `discussion` | what the results mean; agreement or disagreement with prior work | none |
| `limitation` | what the evidence does not support | none |
| `conclusion` | 2–3 take-aways tied to the question | none |
| `references` | sources actually cited on slides (≤ 6) | none |

A 10–12 slide talk: title, 1–2 background/gap, question, method overview, 1–2
detail/setup, 3–4 results, discussion/limitation, conclusion. When the slide
budget shrinks, cut results pages last.

## Density

- One claim per page, written as the title. Points support it; they do not open a new claim.
- ≤ 4 points, ≤ 22 words each; a page with a visual carries ≤ 3 points.
- Keep the paper's precision: 93.7%, 4.6 h, p < 0.01. Derived numbers are labelled "derived".
- Keep the paper's symbols and terms; define an abbreviation once.
- No paragraph copied from the paper. A point longer than two lines at 18 pt is split or cut.

## Order

1. Question before method, method before results, results before interpretation.
2. Results follow the argument, not the figure numbering: headline result first, its evidence second, ablations later.
3. A figure appears on the page where it is discussed.
4. Limitations precede conclusions.
5. In edit mode keep the given order unless the instruction says to reorder; record the reorder.

## Audience and language

- Group meeting: more method detail and negative results. Reviewers / committee: question, evidence, limitations first. Non-specialists: one extra background page, every symbol defined.
- Time → pages: ~1 minute per content page (10 min ≈ 8–12 pages). State the assumption in `uncertainty` when the case gives only time.
- Slide text in the case's language. Figure labels stay in the original language; translate the caption below the figure and note it.
- Terminology: use the paper's own target-language term when it has one; otherwise keep the source term in parentheses on first use.
