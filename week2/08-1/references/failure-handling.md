# Failure handling

Preserve usable results and distinguish these states:

- `missing`: a required source, template, figure or tool is absent.
- `undecidable`: available evidence cannot support a requested claim or choice.
- `failed`: an operation ran and failed; record the direct error.
- `partial`: some valid deliverables exist but one or more required gates fail.

## Common cases

| Condition | Required behavior |
|---|---|
| PDF page/figure unavailable | Do not invent it. Mark affected evidence and claims; retain other sourced content. |
| Low-resolution figure | Use the original where possible, disclose the limitation, avoid enlarging into illegibility. |
| Formula/symbol loss | Check against the source PDF; preserve editable text or a faithful crop and record the fallback. |
| Template/content conflict | Reduce content or select another real layout; do not hide overflow or discard the master. |
| Font missing | Inspect available fonts, use a coverage-compatible fallback and record substitution. |
| Starting deck notes cannot be preserved | Export sidecar notes, identify lost embedded notes, never claim they remain embedded. |
| LibreOffice/Poppler missing or render fails | Keep editable and evidence artifacts, write a failed `render_report.json`, return `partial`. No fake PDF/PNG. |
| Audit fails | Repair the affected component when budget permits and rerun. Otherwise keep `partial` with exact failures. |
| Timeout approaching | Preserve the latest valid partial artifacts, report completed and incomplete gates; do not start unbounded installs. |

Use isolated renderer profiles and bounded subprocesses. Avoid broad deletion,
network downloads or unreported environment changes. Never conceal a failed
operation by deleting its report or replacing its output with a placeholder.
