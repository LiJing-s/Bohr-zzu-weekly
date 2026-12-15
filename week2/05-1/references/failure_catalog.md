# 失败目录与恢复策略

本目录用于复用排错经验，不包含正式测试输出。`self_test.py` 会在包外实际注入图例颜色不一致、source map 缺记录和原文数字不一致三类失败。

| 失败/异常 | 怎样发现 | 必须保留的证据 | 恢复与状态 |
|---|---|---|---|
| 数值、误差或样本量未报告 | 来源缺字段或原文写 not reported | `value: null`、缺失状态、未决说明 | 占位并降置信；不得插补；影响主结论时 partial |
| 数值/单位被改写 | `evidence_semantics.numeric_transcription=fail` | 原文 `verbatim`、数字等价与 quote 子串差异 | 回到原文修正；图面显示 verbatim，不去零、不取整 |
| 图号与正文不一致 | `figure_text_crosscheck=fail` | `figure_ref`、`text_ref`、核对状态 | 重新打开图注与正文；未确认前不得标 pass |
| 示意图冒充实测 | `schematic_label` 或人工来源核查 | `evidence_kind`、`display_notes` | 明示“示意图/Schematic”；不得写成实验结果 |
| 实体歧义或类型混用 | 上下文不能唯一确定基因/蛋白/细胞等 | 候选、判别证据、置信度 | 选最优项并降置信；仍不唯一则请求确认 |
| 通路方向或因果升级 | 逐边核对主语/宾语与证据类型 | 原文短引文、关系类型 | 反向错误立即修；只有关联时用虚线 association |
| 图例与图面不一致 | `legend_consistency=fail` | 图例项、实际图元、颜色/线型/端点/柱长差异 | 从规格重生成；不得只改图例遮掩图面错误 |
| source map 缺项或计数失真 | `source_map_complete` / `coverage_report=fail` | 缺失 ID、声明/实算计数、未锚定清单 | 补真实锚点并重新计算 coverage；不手改计数掩盖 |
| 文字溢出或字号过小 | 换行计算、浏览器 getBBox（可用时）、最小字号检查 | 文字、bbox、调整记录 | 先换行/重排，再适度缩版；不得静默裁切或低于 8 pt |
| 字体缺失/中文显示异常 | `pdffonts`、PDF 对象检查、实际预览 | 原字体、替代、嵌入状态、后端 | 使用实际可用的 Noto Sans CJK SC 等字体；换后端重导并复查 |
| 画布超限或元素过多 | 面板容量、图表高度和版面检查 | 超限对象、面板、必需内容清单 | 分层/分区/放大框或压缩次要叙事；不删除关键证据 |
| 输入数据与图示矛盾 | 数据、图注和正文交叉核对 | 双方位置与原文 | 以来源原文为准并记录冲突；未裁决项标不确定 |
| 双跑结构差异 | `reproducibility.status=different` | 关键字段/layout/SVG diff 和两次输入哈希 | 移除随机/时间戳/未记录编辑后重跑；不声称复现通过 |
| PDF 成功但 PNG 失败 | `export_check.attempts` | 退出码、后端、短错误 | 用 `pdftoppm` 按目标像素生成 PNG；不得用旧 PNG |
| 主渲染后端缺失 | attempts 为空或全部失败 | 环境探测和真实错误 | scientific-python → browser → LibreOffice+Poppler → 可用的既有 LaTeX 工作流；不静默安装 |
| 包内出现缓存或正式输出 | `check_skill.py` | 文件名、大小、文本约束 | 删除 `__pycache__`、`.pyc`、`result.json` 等生成物后重新打包 |

任何后期手工修改都回到最早受影响阶段，重新生成 source map、导出件、复现比较和效率记录。负向测试“被拦截”只证明对应规则生效，不证明其他科学错误不存在。
