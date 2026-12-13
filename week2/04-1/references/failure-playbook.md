# Failure playbook

| Condition | Required handling | Final status implication |
|---|---|---|
| Required source file absent | Name the absent input and affected requested element; inventory other actual inputs; do not infer its content | Partial if another useful artifact can be made, otherwise failed |
| Component parameter not reported | Draw the evidenced component without inventing the parameter; attach an uncertainty to the element | May be completed only if the parameter was not required and all requested work is otherwise satisfied |
| Connection/direction ambiguous | Use no speculative factual arrow; `unknown` has no arrow and is dashed/disclosed, or omit the relation if speculation is prohibited | Partial when the ambiguity prevents requested scientific content |
| Sources conflict | Register both locators, summarize the conflict, avoid silently choosing one; make a choice only when the original task supplies a precedence rule | Partial if the conflict affects the requested conclusion |
| Unsupported/illegible input format | Try an actually provided parser/OCR/renderer; record failures; never claim successful extraction | Partial/failed according to recovered content |
| IR validation error | Correct endpoints, IDs, source references, steps, ports, or data based on evidence; retain the failed report in work files | Do not mark completed until resolved |
| Existing SVG operation fails | Preserve original; inspect stable IDs; adjust only the evidence-linked operation; retain before/after report | Partial if the requested edit was not completed |
| Office editor unavailable | Do not substitute a rasterized screenshot or claim the SVG editor handled Office; preserve source and any honest preview | Partial/failed |
| PNG/PDF renderer unavailable | Keep editable SVG and validation/source map; record `renderer_unavailable`; try another provided renderer if budget permits | Partial when required export is missing |
| Font missing or Chinese glyphs corrupted | Select an available supported font and rerender; if unresolved, disclose affected labels | Partial when usability is impaired |
| Canvas overflow/label truncation | Revise ranks, canvas, wrapping, or grouping; rerender and inspect; do not merely hide overflow | Resolve before completed when critical content is affected |
| Export exists but visual review unavailable | Record exactly which signature/XML checks ran and that visual review was not performed | Partial when inspection is required to establish usability |
| Timeout/budget pressure | Preserve validated IR, SVG, source map, and partial result before optional refinements; stop low-value polishing | Partial with explicit unfinished items |

Do not turn a missing input into an execution error or a renderer failure into a scientific uncertainty. These categories support different corrective actions and must remain distinct in `uncertainties` and `errors`.
