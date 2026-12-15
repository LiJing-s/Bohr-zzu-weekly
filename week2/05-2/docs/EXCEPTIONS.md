# 异常处理

原则：识别 → 降级 → 记录。任何降级都必须在 `result.json` 的 `status`（`partial`）、`status_reason`、`uncertainty` 和 `checks.json` 中留下可读记录；不得用编造内容填补。

| 情况 | 识别方式 | 处置 | 记录位置 |
|-|-|-|-|
| 材料缺关键数值 | 抽取时找不到含数字的原句；校验 `numbers:value_not_in_quote` | 不画该数值；用带来源的定性说明代替，或缩小该面板 | `uncertainty`: "缺数值：<指标>"；面板注释 |
| 实体指代不清 / 多个名称 | 同一实体在文中名称不一致 | 保留首次出现的称谓；关系标 `evidence_status: inferred`；不合并实体 | `uncertainty`: 别名列表 |
| 关系方向原文未说明 | 找不到方向动词 | 用 `head: open` + `evidence_status: inferred`，标签写 "proposed" 或不画 | `uncertainty` |
| 文字溢出 | 渲染时自动缩字号到 9 px；仍放不下则越界 | 缩短标签、加宽元素、改 `span` | `checks.json: layout:text_fit`、`bounds:<id>` |
| 字体缺失 | `fc-match` 无精确匹配 | 回退字体栈；SVG 写入实际解析到的字体名 | `checks.json: fonts:requested_stack_resolved` |
| 画布超限 / 面板块不够 | 面板数多于网格槽位 | 调整 `grid`，或合并次要面板；不要缩小到字号 < 9 px | `checks.json: panel:<id>:slot` |
| PDF 无法解析 | `pdftotext` 无输出或乱码 | 改用用户提供的文本/表格；若都无则该面板标 `partial` | `status_reason` |
| 导出失败（无 cairosvg / rsvg） | 导出器抛错或缺失 | 保留 SVG；PNG/PDF 置 null | `checks.json: export:png/pdf`；`status: partial` |
| 规格不合法（JSON 错误、id 重复、端点缺失） | `ga_validate.py` FAIL | 修正规格后重跑；不要用 `--skip-validate` 绕过，除非在 `change_log` 写明原因 | 校验输出 |
| 运行预算将尽（Harbor：64 请求 / 900 s） | 自评 | 先用最小规格跑通并保存 `partial` 结果，再逐步补全 | `change_log` |
| 任务要求的图型不支持（3-D、地图） | 对照 METHOD.md 限制 | 用支持的近似表达并说明差异，或标 `partial` | `uncertainty` |

## status 取值

- `success`：全部检查通过，PNG/PDF 均导出。
- `partial`：有 fail 检查、导出缺失、材料缺数值或图型受限，但已产出可用的 SVG 与来源映射。
- `failed`：无法产出可编辑源文件。`result.json` 仍需写出，并说明原因。
