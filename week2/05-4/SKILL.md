---
name: "graphical-abstract"
description: "Build a one-page scientific graphical abstract (图形摘要 / graphical abstract / TOC figure / mechanism diagram / workflow figure / results chart summary) from research materials — a paper PDF, lab notes, data tables, or a platform case (case.json + task.md). Evidence-first: mines candidate source sentences, keeps every drawn element bound to a verbatim quote (claims.jsonl), composes a layered editable SVG with real font metrics, exports 300-dpi PNG and vector PDF, and verifies quotes against the materials and numbers against their quotes. Use when asked to draw, summarise or edit a research figure, or to turn case materials into result.json with editable figure outputs. Triggers: 图形摘要, 示意图, 机制图, 流程图, 科研绘图, graphical abstract, schematic, mechanism figure, workflow figure, summary figure, editable SVG export."
---

# Graphical Abstract Skill（证据驱动的科研图形摘要）

把科研材料变成一页**可追溯、可复现、可编辑**的图形摘要：研究问题 → 方法路线 → 核心结果 → 结论。
与"直接生成一张图"不同，本 Skill 先把材料整理成证据（每条证据 = 原文逐字引文 + 定位），再用蓝图把证据放到版面上，最后由确定性脚本合成。图中任何实体、箭头、数值都必须引用一条证据，否则校验不通过。

## 何时使用

- 输入：论文 PDF、实验记录、数据表、研究描述；或平台案例 `/input/case.json` + `task.md`（含 `materials/`）。
- 任务：制作/编辑示意图、机制图、流程图或结果图表摘要，并要求可编辑源文件与导出件。
- 不适用：论文正文写作、统计分析、实验方案设计。

## 目录

```
SKILL.md                      本文件
scripts/ga_extract.py         从材料挖候选证据句 → claims.draft.jsonl + materials_index.json
scripts/ga_verify.py          校验证据与蓝图（引文对照原文、数值对照引文、引用一致性）
scripts/ga_compose.py         蓝图 + 证据 → 分层 SVG / PNG / PDF / provenance / checks / result.json
scripts/ga_scaffold.py        从审核后的证据自动生成蓝图草稿（自动排布，Agent 只需微调）
scripts/ga_pptx.py            可选：把同一版面导出为可编辑 PowerPoint（需 python-pptx）
scripts/ga_run.py             一键：verify → compose（--scaffold 可先自动生成蓝图草稿）
templates/style.json          画布、字号、字体栈、Okabe-Ito 调色板、阶段色、箭头语义、导出参数
templates/blueprint_*.json    机制图 / 流程图 / 结果图三种蓝图模板（占位符，需替换）
docs/METHOD.md                抽取规则、面板—要点映射、视觉通道、版面约束
docs/CLAIMS_AND_BLUEPRINT.md  claims.jsonl 与 blueprint.json 字段定义
docs/EXCEPTIONS.md            缺数值、实体歧义、文字溢出、字体缺失、画布超限、导出失败
docs/SELF_CHECK.md            交付前自查
examples/minimal/             合成数据示例（仅示意接口，不是正式案例或预制答案）
```

依赖：Python 3.9+；导出 PNG/PDF 需 `cairosvg`（`pip install -r requirements.txt`），否则尝试 `rsvg-convert`，再无则只输出 SVG 并标记 `partial`。PPTX 伴侣文件需 `python-pptx`（可选，缺失时 checks 记 warn）。文字度量用 PIL 读取 `fc-match` 找到的真实字体文件；无 PIL 时退回近似字宽并在 checks.json 记录。

## 工作流程

设 `$SKILL` 为本文件所在目录，运行时工作目录 `/app/work`，输出目录 `/app/output`。

### 1. 读取真实输入

读 `/input/case.json`（案例 id、任务、`output_contract`）和 `task.md`；列出材料文件。PDF 用 `pdftotext -layout` 解析。不要根据领域标签猜内容。

### 2. 挖候选证据（脚本）

```bash
python3 $SKILL/scripts/ga_extract.py --materials-dir /input/materials --out /app/work
```

得到 `claims.draft.jsonl`（按 question / relation / quantity / conclusion 分类的候选句，带文件、定位、逐字引文）和 `materials_index.json`。候选只是"可能有用"，不是答案。

### 3. 整理证据（Agent）

把草稿复制为 `/app/work/claims.jsonl`，逐条审核：

- 保留上图需要的，删除其余；修正 `kind`（`question | entity | relation | quantity | observation | conclusion | limit`）。
- 数值类证据补 `value`（数字）和 `unit`；数值必须出现在自己的 `quote` 里。
- 关系类证据写 `from` / `to`（指向实体证据 id）和 `direction`（`activate | inhibit | bind | hypothetical`）；原文是推测的标 `confidence: inferred`。
- 确认无误的把 `review` 改为 `confirmed`。引文必须是逐字复制，允许空白差异，不允许改写。

抽取规则（哪些信息必须上图、哪些只进图注、实体与关系如何取舍）见 `docs/METHOD.md`。

### 4. 写蓝图（Agent）

先用脚本生成草稿，再修改而不是从零写坐标：

```bash
python3 $SKILL/scripts/ga_scaffold.py --claims /app/work/claims.jsonl --out /app/work --case-id <case_id>
```

草稿按证据类别自动排布（问题→面板 1，实体→面板 1/2 的流程行，数值→面板 3 的柱状图与图例，结论/局限→面板 4），输出 `blueprint.draft.json` 与 `scaffold_report.json`（哪些证据已放置、哪些未使用）。复制为 `/app/work/blueprint.json` 后检查：面板标题中的 `<...>`、实体标签、箭头方向与标签、柱标签、位置；需要手动调整时参考 `templates/blueprint_*.json`。要点：

- `case_id` 与案例 id 一致；`figure.title` 可直接引用一条结论证据（`{"claim": "c0xx"}`）。
- 四个面板 `stage` = `problem | method | result | conclusion`，`layout` 默认 `2x2`。
- 每个条目 `claim` 指向证据 id；位置 `at` 为面板正文的 `[x, y, w, h]` 比例坐标（0–1），换画布尺寸自动重排。
- 图表 `bars` 中每根柱引用一条数值证据；颜色只用 `S1..S6` 或 `neutral`。
- 字段定义见 `docs/CLAIMS_AND_BLUEPRINT.md`。

### 5. 校验

```bash
python3 $SKILL/scripts/ga_verify.py --claims /app/work/claims.jsonl --blueprint /app/work/blueprint.json --materials-dir /input/materials
```

`FAIL` 必须修正；`WARN`（未审核候选、未使用证据）要在 result.json 的 `uncertainty` 中说明或清理。

### 6. 合成与导出

```bash
python3 $SKILL/scripts/ga_run.py --input-dir /input --work /app/work --out /app/output [--notes /app/work/notes.json] [--scaffold]
```

产物在 `/app/output/<case_id>/`：

| 文件 | 内容 |
|-|-|
| `graphical_abstract.svg` | 可编辑源文件：`layer_title` / `layer_panels` / `panel_<id>`（`data-stage`）/ `item_<id>`（`data-claim`、`data-kind`，内嵌 `<desc>` 来源）；文字为 `<text>`；隐藏的 `layer_sources` 列出全部证据 |
| `graphical_abstract.png` | 300 dpi 预览 |
| `graphical_abstract.pdf` | 矢量导出，字体由 cairo 嵌入 |
| `graphical_abstract.pptx` | 可选：同一版面的 PowerPoint 伴侣文件，形状与文本框按面板分组，可在 PowerPoint 中继续编辑（需 python-pptx） |
| `provenance.json` | 每个条目 → 证据 → 文件 / 定位 / 引文 / 置信度 |
| `checks.json` | 导出（PNG 墨迹占比、PDF、PPTX）、可追溯、图例覆盖系列、条目重叠、字体解析与度量、阶段覆盖检查 |
| `result.json` | `case_id`、`status`、`outputs`、`export`、`sources`、`uncertainty`、`change_log`、原始 `output_contract` |

### 7. 目视自检并迭代

打开 PNG 检查：阅读顺序、实体与箭头方向是否与原文一致、图例颜色是否与数据对应、文字是否溢出或过小、面板是否空洞。修改 `blueprint.json` 或 `claims.jsonl` 后重跑 5–6 步，把每次修改写入 `/app/work/notes.json` 的 `change_log`（`{"status", "status_reason", "uncertainty", "change_log"}`，供 `--notes` 使用）。

### 8. 如实交付

`result.json` 保留 `case.json` 的全部 `output_contract` 字段；部分完成标 `partial` 并写明边界；不编造数值、来源、平台评分或软件状态。

## 预算提示（Harbor：64 次请求 / 900 s / 每次响应 16384 tokens）

用 `--scaffold` 或每面板 2–3 个条目的最小蓝图先跑通 5–6 步并保存 `partial` 结果，再补全；目视自检不超过 3 轮；证据文件一次写完整，避免反复重写。

## 异常处理速查

| 情况 | 处理 |
|-|-|
| 材料缺关键数值 | 不画该数值；放一条带证据的定性说明，`uncertainty` 记录 |
| 实体指代不清 | 保留原文称谓，关系标 `confidence: inferred`，不合并实体 |
| 文字溢出 | 脚本按真实字体度量缩字号到 9 px 并记 warn；仍溢出则缩短标签或加大 `at` 区域 |
| 字体缺失 | 回退字体栈，checks.json 记录解析结果 |
| 画布超限 | 改 `layout`（如 `1x4`）或 `span`，不要把字号压到 9 px 以下 |
| 导出失败 | 保留 SVG，`status: partial`，`export.png/pdf` 为 null |
| 候选句太多 | 只保留与四阶段直接相关的；其余删除而不是标 inferred |

详见 `docs/EXCEPTIONS.md`；交付前对照 `docs/SELF_CHECK.md`。

## 最小调用示例

见 `examples/minimal/README.md`（合成数据，输出标注 SYNTHETIC EXAMPLE）：

```bash
python3 $SKILL/scripts/ga_run.py --input-dir $SKILL/examples/minimal/input --work $SKILL/examples/minimal/input --out /tmp/ga-example
```

## 限制

- 图型：实体/关系示意图、机制图、流程图、柱状结果图；不支持 3-D、地图、显微图拼接。
- 文字度量依赖本机字体文件与 PIL；跨机器换字体会改变换行，但不会改变结构。
- PPTX 为伴侣导出：字体、透明度与阴影按 PowerPoint 规则映射，与 SVG 可能有亚像素差异；以 SVG/PDF 为准。
- 科学判断（实体是否正确、结论是否被数据支持）仍由阅读者/评审完成；本 Skill 保证的是"每个图元有证据、可核对、可复现"。
