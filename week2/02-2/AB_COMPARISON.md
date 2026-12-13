# 同输入 A/B 合成产物对照

A 为第一轮 76.3333 分冻结基线，B 为第三轮最终候选。两组使用同一目录中的 CSV、图表规格、机制图规格和 SVG 编辑规格，以及相同文件布局与导出参数。全部标记为 synthetic，未使用或复制平台正式案例。

运行根目录：`development/ab-run/`。

## 数据图：误差线、显著性和样本量

输入包含 Control/Treatment 两组、A/B 两系列、来源 SE、显著性符号和样本量。A 系列 n=3，B 系列 n=4；配置相同且包含 `sample_size.display="legend"`。

| 实际检查 | A | B |
|---|---|---|
| 柱形几何和坐标尺度 | 基线 | 与 A 相同 |
| 每行来源值和 mapping marks | 基线 | 与 A 相同 |
| 图例样本量 | 仅 A、B | `A (n=3)`、`B (n=4)` |
| PNG SHA-256 | `08357ba0cb1d02b4f3ccb933e7f4e5ee740c77cc6194f617d29077eb2f67bf77` | `34c0f98fd5df0b7f6542c7bb9ea7884f7143b4b171812f97e7fc36a54d28bfae` |
| 实际 PNG/PDF 视觉检查 | 无裁切/重叠，但未显示 n | 无裁切/重叠，n 清晰可读 |
| complete result | `ok=true` | `ok=true` |

两份 `final-result-check.json` 均未发现缺失路径、越界路径或契约问题。它们不是平台正式交付成功证据。

非均匀样本量反例在写 SVG 前退出 2，失败目录没有误导性 SVG/mapping/export。

## 合成机制图

机制图含 activation、causal、inhibition 三种明确标记为合成的关系。A/B 的 PNG SHA-256 均为 `45199832ffe820e61a36445816483ab0e0d9fa569df73b52b79954d49e8e5b8c`，实际候选 PNG 和 PDF 页面中的节点、方向、端符和标签保持正确。SVG 仅有生成器版本元数据变化。

## 保源 SVG 编辑

输入含目标中文替换、目标颜色修改、原有 tspan 和非目标文字/图元。

| 实际检查 | A | B |
|---|---|---|
| 输出 SVG SHA-256 | `30d8e0cbfb723b6cba0339d1cc2952a96d62b74a8d8f8298cf30a9fbda8c4f81` | 与 A 相同 |
| `non_target_semantic_unchanged` | true | true |
| PNG 渲染器 | ImageMagick | `libreoffice-pdftoppm` |
| 实际 PNG | 非目标文本错渲为 `rKep` | 正确显示 `Keep me` |
| PDF 页面 | 正确显示 `Keep me` | 正确显示 `Keep me` |
| PNG SHA-256 | `1f07862f252c38ebba0d3a1d52d38524d8b46eb0033aa41d43a20b9369dfdefb` | `ade901431399509f4120dbbaa43d1aee1019cb5597a33fa47f1c6821fb943973` |

最终 B 的 PNG 为 960×481，导出报告和 verify 均绑定同一源 SVG 哈希；PDF 为一页，`pdfinfo` 确认可打开。

## 共同门禁与效率

- A/B 三类任务共六次自动核验均 `automated_ok=true`。
- 两组都实际生成可编辑 SVG、PNG、PDF 以及对应 mapping/changes/export 记录。
- 独立审查依据文件时间戳估计：52 项完整回归约 143 秒，最终 B 组三个生成/导出/核验流程约 82 秒；这是当前合成负载的本地测量，不是正式案例耗时保证。
- 两项可观察改善为图例 n 显示和 tspan PNG 文字正确性；其他关键指标未见回退。没有为 A/B 结果制造预测分数。
