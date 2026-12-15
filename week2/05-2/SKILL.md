---
name: graphical-abstract
description: "Generate a single-page scientific Graphical Abstract (图形摘要 / graphical abstract / TOC figure / mechanism diagram / workflow flowchart / summary chart) from research materials (paper PDF, lab notes, data tables, task.md). Produces a layered, editable SVG plus 300-dpi PNG and vector PDF exports, with every entity, arrow, value and legend bound to a verbatim source quote (provenance.json) and export/layout checks (checks.json). Use when the task asks to draw, summarise or edit a research figure for a paper, grant or report, or to turn a case.json + task.md into result.json with editable figure outputs. Triggers: 图形摘要, 示意图, 机制图, 流程图, 科研绘图, graphical abstract, schematic, mechanism figure, workflow figure, result summary figure, editable SVG export."
---

# Graphical Abstract Skill（科研图形摘要）

本 Skill 把一份科研材料变成**单页、分层、可编辑、可追溯**的图形摘要：
研究问题 → 方法路线 → 核心结果 → 结论。它不是"画一张好看的图"，而是让图中每个实体、箭头、数值和图例都能回到原文核对，同样输入稳定复现，并交付可继续编辑的源文件。

## 何时使用

- 输入：论文 PDF、实验记录、数据表、研究描述，或平台给的 `case.json` + `task.md`（Harbor 运行时位于 `/input/`）。
- 任务：制作/编辑示意图、机制图、流程图或结果图表摘要，并要求可编辑源文件与导出件。
- 不适用：论文正文写作、统计分析、实验方案设计（见 docs/METHOD.md 的边界说明）。

## 目录

```
SKILL.md                      本文件
scripts/ga_run_case.py        一键：校验规格 → 渲染 → 导出 → 检查（推荐入口）
scripts/ga_validate.py        规格结构与来源可追溯性校验（可对照材料原文）
scripts/ga_build.py           规格 → 分层 SVG + PNG/PDF + provenance/checks/result.json
templates/layout_rules.json   版式规则（字号、边距、网格、字体栈、导出参数）
templates/palette_cvd.json    色盲安全调色板、阶段色、箭头语义、视觉通道规则
templates/spec_template_*.json  机制图 / 流程图 / 结果图三份规格模板（占位符）
docs/METHOD.md                方法说明：抽取规则、面板—要点映射、视觉通道映射、版面约束
docs/SPEC_SCHEMA.md           figure_spec.json 字段定义
docs/EXCEPTIONS.md            异常处理：缺数值、实体歧义、文字溢出、字体缺失、画布超限、导出失败
docs/SELF_CHECK.md            交付前自查清单
examples/minimal/             最小调用示例（合成数据，仅示意接口，不是正式案例答案）
```

依赖：Python 3.9+；导出 PNG/PDF 需要 `cairosvg`（`pip install cairosvg`），否则自动尝试 `rsvg-convert`；两者都没有时仍输出 SVG，并在 checks.json 中如实标记导出失败。字体用 `fc-match` 探测，优先 Noto Sans CJK SC / Noto Sans / DejaVu Sans。

## 工作流程（按顺序执行，每步都有产物）

设 Skill 根目录为 `$SKILL`（本文件所在目录），运行时工作目录为 `/app/work`，输出目录为 `/app/output`。

### 第 1 步：读取真实输入，不要凭标签猜测

1. 读 `/input/case.json` 与 `task.md`（或用户给的材料），列出：案例 id、任务说明、输出契约（`output_contract`）、材料文件清单、要求的图型/尺寸/格式。
2. 对每个材料文件实际解析文本：PDF 用 `pdftotext -layout`，表格直接读，图片只作辅助。把可用句子按 `文件 + 页码/章节` 建立索引，后面填 `source.quote` 时必须逐字复制。
3. 若材料缺少关键数值或实体定义，先记录到"不确定性"列表，再继续；不要补造。

### 第 2 步：抽取——形成"面板—要点"映射

按 docs/METHOD.md 的抽取规则，从材料中提取并分到四个阶段：

| 阶段 | 必须上图 | 只能进图注/说明 | 来源 |
|-|-|-|-|
| 研究问题 problem | 研究对象、要回答的问题、与已有认识的差距 | 背景综述 | 引言/摘要 |
| 方法路线 method | 样本/材料、处理、测量、分析的顺序与条件 | 仪器参数细节 | 方法 |
| 核心结果 result | 1 组最关键的数据（带单位、n、条件）、关键观察 | 次要图表 | 结果/数据表 |
| 结论 conclusion | 作者明确支持的 1–2 句结论、适用条件与限制 | 推测 | 讨论/结论 |

每个实体、关系、数值都记录：`来源文件`、`定位（页码/章节/行）`、`逐字引文`。关系的方向和箭头类型必须来自原文（激活/导致用箭头，抑制用平头，结合用菱形，推断/预测用虚线并在 `evidence_status` 标 `inferred`）。

### 第 3 步：写规格文件 `/app/work/spec.json`

复制最接近的模板（`templates/spec_template_mechanism.json` / `_flowchart.json`）到 `/app/work/spec.json`，替换全部 `<...>` 占位符。字段定义见 docs/SPEC_SCHEMA.md，关键约束：

- `case_id` 必须等于 `case.json` 中的案例 id。
- 四个阶段各一个面板，`stage` 取 `problem|method|result|conclusion`，`slot` 按阅读顺序左→右、上→下。
- 元素坐标相对于面板正文左上角（px），面板尺寸由 `layout_rules.json` 和网格决定：1800×1000 画布、2×2 网格时每个面板正文约 813×349 px。
- `data` 元素的每个数值都带 `source.quote`，且引文中必须出现该数字；`encoding.channel` 只能是 `length|area|color`，柱状图对应 `length`。
- 颜色只用 `palette:C1..C8`（Okabe-Ito）或 `#rrggbb`；每个数据颜色都要在 `legend` 中出现。

### 第 4 步：校验规格

```bash
python3 $SKILL/scripts/ga_validate.py --spec /app/work/spec.json --materials-dir /input/materials
```

有 `FAIL` 必须修正（最常见：引文与原文不一致、数值在引文中找不到、关系端点不存在）。`WARN` 需在 result.json 的 `uncertainty` 中说明。

### 第 5 步：渲染与导出

```bash
python3 $SKILL/scripts/ga_run_case.py --input-dir /input --spec /app/work/spec.json --out /app/output
```

或分步调用 `ga_build.py --spec ... --out /app/output --case-json /input/case.json --run-notes /app/work/notes.json`。产物在 `/app/output/<case_id>/`：

| 文件 | 内容 |
|-|-|
| `graphical_abstract.svg` | 可编辑源文件：`<g id="layer_title|layer_panels|layer_footer">`，每个面板 `<g id="panel_<id>" data-stage>`，每个元素 `<g id="el_<id>" data-source-file data-locator>`；文字保留为 `<text>`，可在 Illustrator / Inkscape / PowerPoint /浏览器中直接编辑 |
| `graphical_abstract.png` | 300 dpi 预览（用于自检与平台检查） |
| `graphical_abstract.pdf` | 矢量导出，字体由 cairo 嵌入 |
| `provenance.json` | 元素 → 来源（文件、定位、引文、证据状态、几何位置） |
| `checks.json` | 来源可追溯、四阶段覆盖、字体解析、调色板、文字自适应、边界、导出尺寸等检查结果 |
| `result.json` | 结构化结果：`case_id`、`status`、`outputs`、`export`、`sources`、`uncertainty`、`change_log`、原始 `output_contract` 字段 |

### 第 6 步：目视自检并迭代（至少一次）

打开 `graphical_abstract.png` 检查：阅读顺序是否 问题→方法→结果→结论；实体是否张冠李戴、箭头方向是否与原文一致；图例颜色是否与数据对应；文字是否溢出、是否过小；是否有空洞面板。发现问题改 `spec.json` 后重跑第 4–5 步，并把每次修改追加到 `/app/work/notes.json` 的 `change_log`。

`notes.json` 示例（供 `--run-notes` 使用）：

```json
{"status": "success|partial|failed", "status_reason": "...", "uncertainty": ["..."], "change_log": [{"step": "...", "detail": "..."}]}
```

### 第 7 步：如实交付

- `result.json` 的 `output_contract` 必须保留 `case.json` 中的全部原始字段；能填的填路径或值，不能填的写明原因。
- 部分完成（例如 PDF 无法解析、数值缺失）必须标 `partial` 并写明边界，不得伪装成 `success`。
- 不要编造平台评分、对照结果或软件状态。

## 预算提示（Harbor 运行时：64 次请求 / 900 s / 每次响应 16384 tokens）

先用最小规格（每面板 2–3 个元素）跑通第 4–5 步并保存一份 `partial` 结果，再逐步补全；规格文件一次写完整，避免多次重写；目视自检不要超过 3 轮。

## 异常处理速查

| 情况 | 处理 |
|-|-|
| 材料缺关键数值 | 不画该数值；在对应面板放一条带来源的定性说明，`uncertainty` 记录"缺数值：…" |
| 实体指代不清 | 保留原文称谓，加 `evidence_status: inferred`，不要自行合并实体 |
| 文字溢出 | 脚本自动缩字号到 9 px 并记录 warn；仍溢出则缩短标签或加大元素 |
| 字体缺失 | 自动回退字体栈并在 `checks.json` 记录解析结果；PDF 中不要假定字体已嵌入 |
| 画布超限 | 减少面板元素或改为 `span` 占两格；`checks.json` 的 `bounds:*` 会给出越界元素 |
| 导出失败 | 保留 SVG，`status` 标 `partial`，`export.png/pdf` 为 null 并写明渲染器错误 |

更多见 docs/EXCEPTIONS.md；交付前对照 docs/SELF_CHECK.md。

## 最小调用示例

见 `examples/minimal/README.md`（合成数据，输出标注为示例）。核心三行：

```bash
python3 $SKILL/scripts/ga_validate.py --spec examples/minimal/input/spec.json --materials-dir examples/minimal/input
python3 $SKILL/scripts/ga_build.py --spec examples/minimal/input/spec.json --out /tmp/ga-out --case-json examples/minimal/input/case.json
```

## 限制

- 图型支持：实体/关系示意图、机制图、流程图、柱状/分组柱状结果图；不支持 3-D、地图、显微图像拼接。
- 文字自适应基于近似字宽（CJK 1 em、拉丁 0.55 em），极端字体下仍可能有 1–2 px 误差，以 PNG 预览为准。
- 科学判断（实体是否正确、结论是否被数据支持）仍由阅读者/评审完成，本 Skill 只保证"每个图元有来源、可核对"。
