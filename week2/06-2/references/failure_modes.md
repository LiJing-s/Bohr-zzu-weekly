# Failure modes and honest partial delivery

| Situation | Required handling |
| --- | --- |
| PDF encrypted or unreadable | Try only legitimately available authorized parsers; if access remains blocked, use `material_missing` or `failed` as appropriate and state which pages/claims cannot be verified. Do not bypass access controls. |
| No usable text layer | Use available page rendering/OCR, visually check pivotal content, mark OCR uncertainty, and preserve verbatim numbers only when readable. |
| Figure or formula extraction fails | Inspect the original page; retain a source-page crop if permitted. If identity or content is unclear, classify as `indeterminate`, not a generated replacement. |
| Template missing | Mark `material_missing` when required; do not substitute an unrelated design and claim compliance. If the task allows fallback, disclose the fallback. |
| Starting deck conflicts with requested page order | Preserve required content, identify the conflict, and use the case's explicit priority. Never silently discard required slides. |
| Placeholder/layout shortage | Select another actual layout or use the designated editor; if not possible, remain partial and describe the unsupported layout. |
| Required font absent | Record actual font and substitution warning, use an available compatible CJK/scientific font when allowed, then render and inspect. Do not claim exact fidelity. |
| Slide cap exceeded | Rank claims by contribution and evidence strength; merge only compatible claims or move detail into notes. Do not exceed a hard cap. |
| Export/render tool unavailable | Preserve editable work and evidence plan; set rendering state to `not_run` or result to partial. Never fabricate a PDF/preview. |
| Output contract ambiguous | Preserve all identifiable required fields, document the ambiguity, and avoid inventing replacement semantics. |
| Tool crash or time budget risk | Save a contract-complete partial result and latest valid plan/deck early; record the direct error and completed gates. |

A file's existence is not a status. Completion requires correct case identity,
validated output-contract fields, editable source, precise evidence map, actual
render/export and documented visual review. Any important unresolved item must be
named in `uncertainties` and reflected in the result status.

