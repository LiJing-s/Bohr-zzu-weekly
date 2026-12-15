# Story design and review guide

## Start from the communication contract

Write four explicit constraints before selecting slides:

| Constraint | Required decision |
|---|---|
| Objective | What should the audience understand, accept or decide? |
| Audience | Prior knowledge, likely objections, terminology to explain. |
| Time | Seconds per page, transitions and whether Q&A is included. |
| Evidence | Which claims are decisive, merely contextual or unsupported? |

Use the audience and objective to choose the spine. Suitable spines include
problem → approach → decisive evidence → boundary, or current progress →
evidence → risk → next decision. Do not force one universal order.

## Page-plan record

Create this table in `/app/work` before editing the deck:

| Slide | Purpose | One main claim | Evidence locator | Layout | Seconds | Notes role |
|---|---|---|---|---|---|---|
| 1 | Orientation | Talk-specific, bounded claim | Source/N/A | Actual layout ID | 30 | Define the question |

Rules:

1. Use conclusion-oriented titles rather than “Results 1” or “Methods”.
2. One page may have several evidence items, but they must support the same main
   claim. Split unrelated claims only when the fixed page budget permits;
   otherwise select the more decision-relevant one and record the omission.
3. Ensure the figure on a page is the figure that supports its title. Preserve
   panel labels, units, sample sizes and comparison direction.
4. Use exact constraints as hard limits. Treat title/section/thanks pages as part
   of the required count unless the case explicitly excludes them.
5. Allocate time to transitions and high-evidence pages deliberately. Do not give
   every page equal time by default.
6. Explain terminology only where the audience needs it. Avoid reconstructing the
   entire paper background.

## Claim strength

Use the evidence map's `support` values consistently:

- `direct`: directly shown by source data, figure, table or explicit text.
- `author_interpretation`: an interpretation stated by the source authors.
- `agent_inference`: a cautious synthesis by the Agent; label it on the page or
  in notes and never present it as a source conclusion.

Numbers and units must match the source. Preserve whether results are absolute or
relative, group direction, denominator and uncertainty. Do not call a difference
statistically significant unless the source supplies appropriate evidence.

## Speaker notes

Notes should carry the talk, not duplicate the slide. Include:

- the point the audience should retain;
- one useful explanation, definition or qualification;
- the transition to the next page;
- time allocation and evidence-map reference;
- a caution when a question could overextend the result.

## Q&A rehearsal

Cover at least the categories relevant to the source: methods, data quality,
controls/baselines, statistics, alternative explanations, limitations and next
steps. For each question record a concise answer, linked slide, exact source
locator and unresolved uncertainty. An honest “the provided material does not
answer this” is preferable to a fabricated answer.

## Visual and content review

Prioritize scientific communication over decoration. Verify reading order,
contrast, visual hierarchy and accessibility within the supplied master. Do not
change the template merely to demonstrate variety. Inspect full-resolution pages
for collisions and readability, and compare every key number/citation against the
evidence map after visual fixes.
