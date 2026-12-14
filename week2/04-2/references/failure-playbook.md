# Failure playbook

| Condition | Required handling | Final status implication |
|---|---|---|
| Required source absent | Name absent input/affected element; inventory other inputs; never infer content | Partial if useful work remains, otherwise failed |
| Component parameter/quantity not reported | Draw evidenced component; mark parameter unknown with affected element/confidence; do not merge repeated units | Partial when required information is missing |
| Process description ambiguous | List evidence-supported candidates and confidence in work/review notes; choose only under an explicit case precedence rule | Partial when ambiguity affects requested content |
| Connection/direction ambiguous | No speculative factual arrow; `unknown` is dashed without arrow and requires uncertainty | Partial when scientific content is limited |
| Interface information conflicts | Register both locators and values; record conflict and any task-authorized precedence; do not silently select | Partial when conflict affects the figure |
| Source excerpt/hash mismatch | Reopen actual source, correct register/IR, retain failed report | Do not draw until resolved |
| Unsupported/illegible input | Use provided parser/page renderer/OCR; record actual failures | Partial/failed by recovered content |
| IR validation error | Correct IDs, endpoints, ports, steps, flows, sources, or data from evidence | Do not mark completed |
| Existing SVG edit fails | Preserve original; inspect IDs; adjust only evidence-linked operation; retain before/after report | Partial if requested edit incomplete |
| Office editor unavailable | Preserve source and honest preview; do not substitute a bitmap or claim SVG editing handled Office | Partial/failed |
| Font missing/corrupted | Use provided font discovery, select an available supported font, rerender and record substitution | Partial while usability is impaired |
| PNG/PDF backend fails | Keep editable SVG/source map; try the next provided backend; for Office use office-renderer then browser automation when actually available; record attempts | Partial when required export is missing |
| Canvas overflow/label truncation | Revise ranks, paneling, node/canvas size, or wrapping; rerender; never hide critical text | Resolve before completed |
| Edge crosses unrelated node / parallel routes coincide | Change ranks/positions/lanes and regenerate; inspect arrow clarity | Resolve before completed |
| Export exists but native review unavailable | Record mechanical checks only; do not populate page-review passes | Partial |
| Repeated runs differ | Preserve hashes/diffs, remove time/cwd dependence, rerun before completion | Partial while unresolved |
| Timeout/budget pressure | Preserve validated IR, SVG, source map, export diagnostics, and partial result; stop low-value polishing | Partial with unfinished items |

Missing input, scientific ambiguity/conflict, unavailable software, and execution failure are distinct categories. Record them separately in `uncertainties` and `errors`; do not turn a renderer failure into a scientific uncertainty.
