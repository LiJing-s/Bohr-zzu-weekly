# Page planning: roles, density, order, adaptation

## Slide roles and what each one owes the audience

| role | job on the page | typical content | visual |
|---|---|---|---|
| `title` | topic, venue, speaker | title + subtitle | none |
| `background` | why the problem matters now | 2–3 facts with sources | optional figure |
| `gap` | what existing work leaves open | 2–3 bullets contrasting prior work | optional |
| `question` | the research question in one sentence | 1 bullet + optional hypothesis | none |
| `method_overview` | the pipeline in one picture | figure of the method (Fig. 1 in most papers) | figure |
| `method_detail` | one mechanism per slide | 3–4 bullets, notation kept | equation/figure |
| `setup` | data, metrics, baselines, budget | table | table |
| `result` | one key result, the figure that proves it | 2–3 bullets + figure | figure / chart |
| `discussion` | what the results mean, agreement/disagreement with prior work | 3 bullets | none |
| `limitation` | what the evidence does not support | 2–3 bullets | none |
| `conclusion` | 2–3 take-aways tied to the question | bullets | none |
| `references` | sources actually cited on slides | ≤ 6 entries | none |
| `section` | divider between parts | one phrase | none |

A 10–12 slide talk typically needs: title, 1 background/gap, 1 question, 1 overview, 1–2 detail or
setup, 3–4 results, 1 discussion/limitation, 1 conclusion. Scale results first when the count changes.

## Density rules (what makes a page readable)

- One claim per page, stated in the title. Bullets support the claim; they do not introduce a new one.
- ≤ 4 bullets, ≤ 22 words per bullet. A figure slide carries ≤ 3 bullets.
- Numbers: keep the paper's precision and units (93.7%, 4.6 h, p < 0.01). Never round "for readability".
- Keep the paper's symbols and term names; define an abbreviation once on its first slide.
- Methods: compress to inputs → operation → output; move derivations to `notes`.
- No copied paragraphs. If a bullet is longer than two lines at 18 pt, split or cut it.

## Ordering

1. Question before method, method before results, results before interpretation.
2. Results follow the paper's argument, not its figure numbering: the headline result first, the
   evidence that supports it second, ablations later.
3. Put a figure on the slide where it is discussed; never show a figure "for later".
4. Limitations come before conclusions so the take-aways are read with their scope.
5. In edit mode keep the given order unless the instruction says to reorder; record the reorder.

## Audience and language adaptation

- Group meeting: more method detail and negative results. Reviewers/committee: question, evidence,
  limitations first; fewer implementation details. Non-specialists: one extra background slide,
  every symbol defined.
- Time budget → slide count: ~1 minute per content slide; a 10-minute talk is 8–12 slides.
- Write slide text in the case's language. Keep figure labels in the original language; translate the
  caption below the figure and say so in `uncertainty` ("caption translated, figure labels original").
- When translating terminology, use the paper's own target-language term if it gives one; otherwise
  keep the source term in parentheses on first use.
