# deck_plan.json 字段说明

`deck_plan.json` 是 Agent 从材料中整理出来的页级计划，是 `build_deck.py` 的唯一输入。它同时是证据映射的来源：每页的 `evidence` 原样进入 `result.json` 的 `page_evidence_mapping`。

## 顶层

```json
{
  "deck": {"title": "汇报题目", "audience": "受众", "minutes": 10},
  "uncertainty": ["材料未给出误差范围，结果页只报告点估计"],
  "status_notes": "可选：材料缺失/无法判断的说明",
  "slides": [ ... ]
}
```

| 字段 | 必需 | 说明 |
|-|-|-|
| `deck` | 是 | 整册信息；`minutes` 用于核对页数 |
| `uncertainty` | 否 | 字符串数组；写明哪些判断缺乏材料支持 |
| `status_notes` | 否 | 材料缺失、无法判断的说明，进入结果状态 |
| `slides` | 是 | 至少包含封面、主线、结果、结论、参考几类页 |

## 每页（slides[i]）

| 字段 | 必需 | 说明 |
|-|-|-|
| `kind` | 是 | `title` / `bullet` / `figure` / `two_figure` / `table` / `section` / `references` |
| `title` | 是 | 页标题，一句话主张；不超过 2 行 |
| `subtitle` | 否 | 仅 `title` 页使用 |
| `layout` | 否 | 指定模板中的版式名；不填则按 `kind` 自动选择 |
| `bullets` | 否 | 要点数组；每条一个完整陈述，建议 ≤ 60 个汉字 |
| `figures` | 否 | `[{"path": "相对路径", "caption": "图 1 ...", "source": "Sec. 3 / Fig. 1"}]` |
| `table` | 否 | `{"header": [...], "rows": [[...], ...]}` |
| `notes` | 否 | 讲稿/备注，写入幻灯片备注 |
| `evidence` | 是 | `[{"claim": "本页主张", "source": "材料章节 / 图号 / 表号 / 页码"}]` |
| `source_pages` | 否 | 材料页码数组，便于复核 |

## 写作规范

1. 数字、图号、表号、单位照抄材料；四舍五入需在 `uncertainty` 说明。
2. 一页一个主张，`title` 即主张；`bullets` 是支撑该主张的要点，不是段落搬运。
3. `evidence.source` 要能让他人翻到原处（章节号、图表号或页码），不写"见论文"这类无法定位的描述。
4. 材料缺失的内容不要补造；写进 `uncertainty` 或 `status_notes`。
5. 图表页的 `figures[].source` 与 `evidence` 一致，图注中的图号与正文引用一致。

## 示例

见 `../examples/deck_plan.example.json`（示例输出，已标注）。
