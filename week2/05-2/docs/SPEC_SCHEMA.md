# figure_spec.json 字段定义

规格文件是 Skill 的"可编辑中间表示"：Agent 负责从材料中抽取并填写，脚本负责确定性地渲染。所有坐标单位为 px，相对于所在面板正文的左上角。

```json
{
  "case_id": "必须与 case.json 的案例 id 一致",
  "canvas": {
    "width": 1800, "height": 1000,
    "language": "zh | en",
    "title": "一句话研究结论或问题",
    "subtitle": "体系 / 模型 / 队列 + 条件",
    "footer": "来源论文标识 · 生成说明",
    "background": "#ffffff"
  },
  "grid": {"cols": 2, "rows": 2},
  "panels": [
    {
      "id": "p_problem", "stage": "problem | method | result | conclusion",
      "slot": [0, 0], "span": [1, 1], "title": "面板标题（可省略，默认阶段名）",
      "elements": [ ... ]
    }
  ]
}
```

面板尺寸由画布、网格与 `layout_rules.json` 决定：1800×1000、2×2 时每个面板约 849×415 px，正文约 813×349 px。

## 元素类型

### `entity` 实体

| 字段 | 必填 | 说明 |
|-|-|-|
| `id` | 是 | 全局唯一，建议 `e_<name>` |
| `type` | 是 | `"entity"` |
| `shape` | 否 | `rounded_box`(默认) / `rect` / `circle` / `cell` / `tissue` / `material`(六边形) / `device` / `sample` |
| `x`,`y`,`w`,`h` | 是 | 位置与尺寸（px，相对面板正文） |
| `label` | 是 | 实体名称，用原文称谓 |
| `sub_label` | 否 | 实体下方的小字（如浓度、基因型） |
| `fill`,`stroke` | 否 | `palette:C1..C8/T1..T3` 或 `#rrggbb` |
| `font_size` | 否 | 默认 14 |
| `source` | 是 | `{"file","locator","quote"}`，quote 为逐字引文 |
| `evidence_status` | 否 | `established`(默认) / `inferred` |

### `relation` 关系（箭头）

| 字段 | 必填 | 说明 |
|-|-|-|
| `id`,`type="relation"` | 是 | — |
| `from`,`to` | 是 | 已定义的 entity id |
| `head` | 否 | `arrow`(默认，促进/导致) / `inhibit`(抑制) / `diamond`(结合) / `open`(假设/部分) / `none` |
| `label` | 否 | 箭头上的条件或作用词 |
| `waypoints` | 否 | `[[x,y],...]` 拐点（相对面板正文），用于绕开其他元素；路径会从实体朝向拐点的一侧正交引出 |
| `bidirectional` | 否 | 两端都加箭头 |
| `evidence_status` | 否 | `inferred` 时自动虚线 |
| `stroke`,`stroke_width`,`font_size` | 否 | — |
| `source` | 是 | 同上 |

### `data` 数据图

| 字段 | 必填 | 说明 |
|-|-|-|
| `id`,`type="data"` | 是 | — |
| `kind` | 否 | `bar`(默认) / `grouped_bar` |
| `x`,`y`,`w`,`h` | 是 | 图区（含坐标轴与图例） |
| `unit` | 否 | 纵轴单位，显示在轴上方 |
| `encoding` | 是 | `{"channel":"length","field":"value"}`；channel 仅允许 `length/area/color` |
| `values` | 是 | 柱：`{"label","value","fill","source"}`；分组柱：`{"label","series":[{...}]}` |
| `legend` | 否 | `[{"label","fill"}]`，分组柱自动从 series 生成 |
| `caption` | 否 | n、条件、误差定义 |
| `source` | 是 | 数据整体的来源 |

### `text` 文本

| 字段 | 必填 | 说明 |
|-|-|-|
| `id`,`type="text"` | 是 | — |
| `role` | 否 | `headline`(16 px 粗) / `caption`(12) / `note`(13) / `label`(14) |
| `x`,`y`,`w`,`h` | 是 | 文本框；自动换行与缩字号 |
| `text` | 是 | 内容 |
| `source` | 非注释必填 | `{"file","locator","quote"}` |

## 命名与可复现约定

- id 只用小写字母、数字、下划线；同一实体在不同面板复用同一 id 前缀。
- 不写时间戳、随机数、绝对路径。
- 颜色只引用调色板 id，便于全局替换。
