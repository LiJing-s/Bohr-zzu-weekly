# deck_plan.json 字段说明

页级计划是 Agent 从材料整理出的中间产物，是构建的唯一内容输入，也是证据映射的来源：每页 `evidence` 原样进入 `result.json` 的 `page_evidence_mapping`。`plan_check.py` 在构建前校验本文件。

## 顶层

```json
{
  "deck": {"title": "汇报题目", "audience": "受众", "minutes": 10},
  "uncertainty": ["材料未给出误差范围，结果页只报告点估计"],
  "status_notes": "可选：材料缺失或无法判断的说明",
  "slides": [ ... ]
}
```

| 字段 | 必需 | 说明 |
|-|-|-|
| `deck` | 是 | 整册信息 |
| `uncertainty` | 否 | 字符串数组：哪些判断缺少材料支持 |
| `status_notes` | 否 | 材料缺失、无法判断的说明 |
| `slides` | 是 | 建议含封面、主线、结果、结论、参考等页型 |

## 每页

| 字段 | 必需 | 说明 |
|-|-|-|
| `kind` | 是 | `title` / `bullet` / `figure` / `two_figure` / `table` / `section` / `references` |
| `title` | 是 | 一句话主张；18 pt 下不超过 2 行 |
| `subtitle` | 否 | 仅 `title` 页 |
| `layout` | 否 | 指定模板中的版式名；不填按 `kind` 选择 |
| `bullets` | 视 kind | `bullet`/`references` 必填；每条一个完整陈述，建议 ≤ 60 个汉字 |
| `figures` | 视 kind | `figure`/`two_figure` 必填：`[{"path": "相对 --figures 的路径", "caption": "图 1 ...", "source": "Sec. 3 / Fig. 1"}]`；`two_figure` 恰好 2 张 |
| `table` | 视 kind | `table` 必填：`{"header": [...], "rows": [[...]]}` |
| `notes` | 否 | 讲稿，写入幻灯片备注 |
| `evidence` | 是 | `[{"claim": "本页主张", "source": "材料章节 / 图号 / 表号 / 页码"}]`，每条必须有 `source` |
| `source_pages` | 否 | 材料页码数组 |

## 写作规范

1. 数字、图号、表号、单位照抄材料；四舍五入在 `uncertainty` 说明。
2. 一页一个主张；`bullets` 是支撑要点，不是段落搬运。
3. `evidence.source` 要能翻到原处，不写"见论文"。
4. 材料缺失的内容不补造，写进 `uncertainty` 或 `status_notes`。
5. 图号按首次出现顺序编号；同一图重复出现沿用原图号；`figures[].source` 与 `evidence` 一致。

## plan_check 的判定

- 错误（必须改）：kind 非法、缺标题、标题超 2 行、缺 `evidence` 或 `source`、该有 bullets/figures/table 而没有、图缺 `source`、图号错序。
- 材料缺失（可继续）：图片文件找不到。
- 警告：要点超过 90 字、缺封面/主线/分节页、缺 `deck.title`。

示例见 `../examples/deck_plan.example.json`（示例，已标注）。
