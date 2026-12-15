# 异常处理

原则：识别 → 降级 → 记录。任何降级都要在 `result.json` 的 `status`（`partial`）、`status_reason`、`uncertainty` 和 `checks.json` 中留下可读记录；不得用编造内容填补。

| 情况 | 识别方式 | 处置 | 记录位置 |
|-|-|-|-|
| 材料缺关键数值 | 抽取器找不到含数字的原句；或原文写 "not determined / n.d." | 不画该数值；放一条带证据的定性说明，或缩小该面板 | `uncertainty`：缺数值的指标 |
| 实体指代不清 / 多名称 | 同一实体名称不一致 | 保留首次出现的称谓；关系标 `confidence: inferred`；不合并实体 | `uncertainty`：别名列表 |
| 关系方向原文未说明 | 找不到方向动词 | `head: hypothetical` + `confidence: inferred`，标签写 "?" 或不画 | `uncertainty` |
| 候选句太多或都不相关 | 抽取器输出超过需要 | 只保留与四阶段直接相关的；其余删除而不是标 inferred | `change_log` |
| 引文与原文不一致 | 校验 `quote:not_in_material` FAIL | 重新逐字复制；不要改原文去迁就引文 | 校验输出 |
| 数值与引文不一致 | 校验 `value:not_in_quote` FAIL | 以原文为准修正 `value`，或删除该数值 | 校验输出 |
| 蓝图引用错误 | `blueprint:unknown_claim` / `blueprint:no_claim` FAIL | 修正 `claim` 字段 | 校验输出 |
| 文字溢出 | 合成时按真实字体度量缩字号到 9 px；仍放不下则越出 `at` 区域 | 缩短标签、加大区域、改 `layout`/`span` | `checks.json: layout:<item>:fit` |
| 字体缺失 | `fc-match` 无精确匹配 | 回退字体栈；checks 记录实际解析文件 | `checks.json: fonts:resolved` |
| 画布超限 / 面板过多 | 面板数多于布局槽位 | 改 `layout` 或合并次要面板；不要把字号压到 9 px 以下 | `checks.json: panel:<id>:slot` |
| PDF 无法解析 | `pdftotext` 无输出或乱码 | 改用用户提供的文本/表格；都无则该面板标 `partial` | `status_reason` |
| 导出失败（无 cairosvg / rsvg） | 导出器抛错 | 保留 SVG；PNG/PDF 置 null | `checks.json: export:*`；`status: partial` |
| 运行预算将尽（Harbor：64 请求 / 900 s） | 自评 | 先用最小蓝图跑通并保存 `partial`，再补全 | `change_log` |

## status 取值

- `success`：全部检查通过，PNG/PDF 均导出。
- `partial`：有 fail 检查、导出缺失、材料缺数值或图型受限，但已产出 SVG 与来源映射。
- `failed`：无法产出可编辑源文件；`result.json` 仍需写出并说明原因。
