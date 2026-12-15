# Page-level outline template (storyline → slide plan)

Fill one block per slide before writing `deck_spec.json`. Keep it as `storyline.md` and copy it to the output.

**Paper:** <title, authors, venue, year>
**Source file:** <paper file as named in the case>
**Template:** <template file> — layouts used: <names>
**Audience / time / slide limit:** <from task.md>
**Deck language:** <zh-CN | en | ...>

## Storyline

- **Problem:** <one sentence> — §<n>, p. <P>
- **Gap:** <one sentence> — §<n>, p. <P>
- **Core idea:** <one sentence a listener can repeat> — §<n>, p. <P>
- **Key results:**
  1. <result with value and unit> — Figure/Table <N>, p. <P> — main
  2. <result> — <label>, p. <P> — main
  3. <result> — <label>, p. <P> — support
- **Limitations (as stated by the authors):** <...> — §<n>, p. <P>
- **Conclusion (authors' claim):** <...> — §<n>, p. <P>

## Slide plan

| slide_id | role | claim (title) | evidence (label, page) | figure/table on slide | main/backup |
|-|-|-|-|-|-|
| S01 | title | | p. 1 | — | main |
| S02 | problem | | §1, p. 1 | Fig. 1 (schematic) | main |
| S03 | gap | | §2, Table 1, p. 3 | Table 1 (3 rows) | main |
| S04 | method | | §3, Fig. 2, p. 4 | Fig. 2 (pipeline) | main |
| S05 | result | | Fig. 3, p. 5 | Fig. 3 | main |
| S06 | limitation | | §6, p. 9 | — | main |
| S07 | conclusion | | §7, p. 10 | — | main |
| B01 | backup | | Table 2, p. 6 | full table | backup |

## Dropped or merged

<slides considered and not built, with the reason (slide limit, no evidence, duplicate claim)>
