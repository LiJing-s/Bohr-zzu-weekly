# claims.jsonl 与 blueprint.json 字段定义

## claims.jsonl（证据，每行一条 JSON）

```json
{"id": "c100", "kind": "quantity", "review": "confirmed",
 "file": "notes.md", "locator": "Results", "quote": "The (110) peak intensity was 1250 counts for films annealed at 100 °C",
 "text": "1250 counts at 100 °C", "value": 1250, "unit": "counts"}
```

| 字段 | 必填 | 说明 |
|-|-|-|
| `id` | 是 | 唯一；建议 `c` + 三位序号 |
| `kind` | 是 | `question` / `entity` / `relation` / `quantity` / `observation` / `conclusion` / `limit` |
| `review` | 否 | `candidate`（抽取器输出，待审核）/ `confirmed`；未 confirmed 的被使用时校验 WARN |
| `file` | 实体/关系/数值/结论必填 | 材料文件相对 `materials/` 的路径 |
| `locator` | 同上 | 页码/章节/句子号，如 `p.3 sent.12`、`Results` |
| `quote` | 同上 | 逐字引文（空白可差异）；校验器在原文中查找 |
| `text` | 否 | 给人看的短表述；蓝图未写 `label`/`text` 时用作图中文字 |
| `value` / `unit` | 数值必填 | 数字与单位；数值必须出现在 `quote` 或 `text` 中 |
| `from` / `to` | 关系必填 | 指向实体证据 id |
| `direction` | 关系建议 | `activate` / `inhibit` / `bind` / `hypothetical`；蓝图的 `head` 可覆盖 |
| `confidence` | 否 | `established`（默认）/ `inferred`（合成时箭头虚线） |

## blueprint.json（版面）

```json
{
  "case_id": "EXAMPLE-annealing",
  "figure": {"width": 1800, "height": 1000, "language": "en",
             "title": {"claim": "c011"}, "subtitle": {"text": "..."}, "footer": "..."},
  "layout": "2x2",
  "panels": [
    {"id": "result", "stage": "result", "title": {"text": "Key result"}, "slot": [0, 1], "span": [1, 1],
     "items": [
       {"item": "chart", "id": "chart", "claim": "c100", "at": [0, 0.04, 0.6, 0.78], "unit": "counts",
        "bars": [{"claim": "c100", "series": "S6", "label": "100 °C"}, {"claim": "c150", "series": "S2", "label": "150 °C"}],
        "caption": "n = 3 films"},
       {"item": "legend", "id": "lg", "at": [0.02, 0.86, 0.5, 0.1], "entries": [{"label": "100 °C", "series": "S6"}]}
     ]}
  ]
}
```

| 字段 | 说明 |
|-|-|
| `figure.title` | 字符串，或 `{"claim": id}`（取该证据文本），或 `{"text": ...}` |
| `figure.subtitle` / `footer` | 字符串或 `{"text"}` / `{"claim"}` |
| `layout` | `2x2` / `1x4` / `4x1`（列×行） |
| `panels[].stage` | `problem` / `method` / `result` / `conclusion` |
| `panels[].slot` / `span` | 可选；`[col,row]` / `[cols,rows]`，不写则按顺序自动分配 |
| `items[].at` | 面板正文内的 `[x, y, w, h]` 比例坐标（0–1） |
| `items[].claim` | 条目引用的证据 id；`legend` 可不填 |

### 条目类型

| `item` | 必填字段 | 可选字段 | 说明 |
|-|-|-|-|
| `text` | `claim`, `at` | `role`（`headline` / `note` / `label`）, `text`, `size` | 文本块；`text` 缺省取证据 `text` |
| `entity` | `claim`, `at`, `id` | `label`, `shape`（`box` / `cell` / `circle` / `sample` / `material` / `tissue` / `device`）, `fill`, `stroke`（`S1..S6` / `neutral` / `#rrggbb`） | 实体；`id` 供箭头引用 |
| `arrow` | `from`, `to`, `claim`, `id` | `head`（`activate` / `inhibit` / `bind` / `hypothetical`）, `label`, `via`（拐点比例坐标）, `dashed`, `bidirectional`, `stroke`, `width` | 箭头；两端实体须先绘制 |
| `chart` | `claim`, `at`, `bars[]` | `unit`, `caption` | 柱状图；每根柱引用一条数值证据 |
| `legend` | `at`, `entries[]` | — | 图例；`entries[].series` 对应柱的 `series` |

## 约定

- `id` 只用小写字母、数字、下划线；同一实体在不同面板复用同一 id 前缀。
- 不写时间戳、随机数、绝对路径。
- 颜色只引用 `S1..S6` / `neutral`，便于全局替换。
