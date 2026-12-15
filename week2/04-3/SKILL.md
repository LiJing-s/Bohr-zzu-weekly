---
name: source-bound-scientific-diagrams
description: >-
  Create auditable scientific apparatus diagrams, experimental workflows, technical routes,
  source-data line/bar charts, and source-preserving SVG edits when every entity, connection,
  step, value and label must remain traceable to supplied papers, source files or data. Use for
  editable SVG plus real PNG/PDF delivery, not for decorative image generation, scientific
  protocol validation, curve fitting or unsupported reconstruction of missing apparatus.
license: MIT
keywords: [apparatus-diagram, technical-route, experimental-workflow, material-flow, source-provenance, editable-svg, scientific-chart, svg-editing]
---

# Source-bound scientific diagrams

把实际科研材料转换成“来源可追溯、关系可检查、图稿可编辑、导出可复核”的结果。优先正确性和可复核性，不把导出成功等同于科学正确。

## 适用边界

适用于：实验装置、装配关系、主/并行步骤、分流合流、回流与废液、技术路线阶段，以及已有 SVG 的局部文字/样式/位置修正和真实源数据折线/柱状图。

不适用于：判断实验方案本身是否合理、数值拟合、统计推断、自由补造仪器连接、无来源的装饰性科研插画。输入无法确定时保留未知项并说明，不凭领域标签或常识补齐。

## 固定运行目录

- 评测安装根目录：`/skills/weekly-skill`。以下称 `SKILL_ROOT`，应解析到本 `SKILL.md` 所在目录，不依赖当前工作目录。
- 真实输入：`/input/case.json`、`/input/task.md` 和实际材料。
- 中间文件：`/app/work`。
- 最终产物：`/app/output`。
- 先查看 `environment/resources.yaml`（若提供）及实际工具；不要虚构软件、字体或运行状态。

## 必须执行的工作流

### 1. 读取真实材料并建立证据清单

读取 case、任务书和实际论文/PDF/图像/数据/SVG。PDF 必须来自真实原文；若需 OCR 或渲染，使用环境实际提供的工具。不要根据文件名、领域标签或预先猜测的答案代替内容。

为每个来源分配稳定 `source_id`，记录相对 `/input` 的路径、版本和可定位信息。关键证据定位应能落到页码、章节、段落、表格、图号、SVG 元素 ID 或 CSV 行。

### 2. 编写来源审查后的 IR

先完整阅读 `references/ir-contract.md`。将实体、连接、步骤、阶段、数据系列、不确定性写入 `/app/work/diagram_ir.json`。每个关键对象必须有 `source_refs`。

- 若 case 已含合法 `diagram_ir` 或 `figure_ir`，仍需核对实际来源，不盲信标签。
- 若没有 IR，可先运行下方命令生成 `/app/work/diagram_ir.template.json`。退出码 2 和 `input_required` 是提示需要来源审查，不是可提交的正式结果。
- 模板中的 `TO BE FILLED`、`EVIDENCE REQUIRED`、`replace-me` 不得出现在正式图稿中。
- 已有 SVG 的局部修改使用 `edit.base_svg` 和有限编辑操作；不得覆盖原文件，必须验证 `old_text` 和目标 ID。
- 图表用 `series.data_csv` 读取真实 CSV，或用有来源的内联点；不得插值、平滑、拟合或编造数据点。

### 3. 运行生成与导出

```bash
python "$SKILL_ROOT/scripts/source_bound_diagram.py" \
  --case /input/case.json \
  --task /input/task.md \
  --ir /app/work/diagram_ir.json \
  --work /app/work \
  --out /app/output
```

脚本优先使用 CairoSVG，其次 Inkscape、rsvg-convert；ImageMagick 仅作为 PNG 降级，不会把栅格 PDF 冒充矢量 PDF。真实引擎、调用和失败原因记录在 `work/export_record.json` 与 `validation.json`。

无可用渲染器或字体时保留 SVG 和 partial 结果。若环境允许隔离安装，参考 README 的 CairoSVG 安装方式；不得执行未审查的远程安装脚本或擅自改变系统环境。

### 4. 检查真实预览，而非只看退出码

必须查看实际 `preview.png` 和 `pdf_render_check.png`（若生成）。逐项核对：

1. 实体名称、数量、接口、上下游、箭头方向和步骤编号。
2. 数值、单位、轴标签、源数据点和图例映射。
3. 中文、希腊字母、上下标、负号和特殊符号。
4. 遮挡、裁切、画布溢出、英文断词、图例重叠和不可辨识的细线。
5. 修改任务中原有的未指定元素是否保留。

按 `references/export-checks.md` 写 `/app/work/visual_review.json`，然后加 `--visual-review /app/work/visual_review.json` 重跑。脚本只如实复制该记录，不会自行宣称做过视觉审查。无法查看预览时，在 result.json 中保留 `partial` 和明确限制，不能写“视觉检查通过”。

### 5. 对账 output_contract 并最终交付

逐字段读取 case 中原始 `output_contract`。`result.json` 必须含正确 `case_id` 和原合同的全部字段。脚本会保留 `result_template`/`result` 中已有字段，并列出 `contract_coverage.unmapped_fields`。

对未知但要求的字段，只可根据真实产物进行映射；不得以 `null` 冒充完成。存在未映射字段时脚本会将状态降为 `partial`，Agent 必须修复或明确其限制。

正常输出至少包括：

| 文件 | 用途 |
|---|---|
| `result.json` | case_id、合同字段、状态、主结果、产物、来源、不确定性和检查 |
| `diagram.svg` | 真正可编辑的矢量源文件；生成图含稳定 ID 和分层结构 |
| `preview.png` | 从实际 SVG 渲染的预览 |
| `export.pdf` | 实际 PDF；优先矢量导出 |
| `pdf_render_check.png` | 从 PDF 再渲染的检查图（工具可用时） |
| `source_map.json` | 实体/关系/步骤/数据来源及修改依据 |
| `input_manifest.json` | 输入路径、版本、大小和 SHA-256 |
| `validation.json` | IR、布局、字体、PNG/PDF 和渲染检查的真实范围 |
| `change_record.json` | 原文件保护、生成器版本、编辑操作和产物哈希 |
| `chart_data.csv` | 仅图表任务：实际绘制的源数据点 |

## 状态和失败处理

- `success`：脚本的必需检查通过；仍需结合实际视觉审查判断科研语义。
- `partial`：有可保留产物，但导出、布局或合同字段仍有限制。
- `failed`：IR、来源或运行错误，不能作为正式完成结果。
- `input_required`：缺少经来源审查的 IR，只生成模板。
- 退出码：0 为脚本成功，1 为 partial，2 为需要修正的输入/IR/运行错误。

常见修复见 `references/failure-playbook.md`。材料缺失、描述歧义、接口冲突和运行失败必须分别记录；不要用“已全部完成”掩盖其中任何一种。

## 最小合成示例

示例不是官方测试答案，也不是实验建议：

```bash
python scripts/source_bound_diagram.py \
  --case examples/minimal_case.json \
  --work /tmp/source-bound-demo-work \
  --out /tmp/source-bound-demo-output
```

运行本地合成回归：`python scripts/self_test.py`。结构/资源检查：`python scripts/validate_resources.py . --json`。

## 维护与限制

详细依赖、安装、复用和维护见 `README.md`。自动布局适合中小规模结构图；复杂装置应在 IR 中提供有证据的坐标/宽高并再次视觉检查。图表当前只覆盖直接源数据折线图和分组/单系列柱状图，不扩展为未经要求的统计分析。

