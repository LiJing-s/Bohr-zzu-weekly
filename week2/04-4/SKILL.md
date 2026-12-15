---
name: weekly-skill
description: 科研绘图 Skill：从论文方法段落、装置清单、工艺描述或数据表中生成可编辑、可追溯的实验装置图、流程图、技术路线图和数据图表。输出分层 SVG 源文件、嵌入字体的 PDF/PNG 导出件、逐元素来源记录和 result.json。适用于"画实验装置图/技术路线图/流程图/机制图/数据图"、"把方法段落整理成装置示意图"、"根据工艺描述画带编号的流程图"等任务；不用于数值拟合、实验方案合理性判断或论文排版。
---

# 科研绘图 Skill（实验装置图 · 流程图 · 技术路线图 · 数据图表）

本 Skill 把"读材料 → 抽取实体与关系 → 布局绘图 → 校验来源 → 导出"做成一条可复跑的流水线。模型只负责第 2 步"把材料抽取为中间表示（IR）"，其余步骤由 `scripts/` 下的确定性脚本完成，这样图面不会凭空出现材料里没有的部件或连接，评审也能逐元素核对来源。

## 1. 适用条件

| 适用 | 不适用 |
|---|---|
| 从方法段落、装置清单、工艺描述、技术路线文字生成装置图 / 流程图 / 技术路线图 / 机制图 | 数据分析与数值拟合（不画拟合结果之外的结论） |
| 从 CSV/表格数据生成柱状图、折线图、散点图并记录数据来源 | 判断实验方案本身的科学合理性 |
| 编辑已有 IR：增删部件、改连接方向、改标注后重新导出 | 论文排版、期刊投稿格式适配 |

## 2. 输入与运行环境

- 案例输入：`/input/case.json`（含 `case_id` 与 `output_contract`）和 `task.md`；材料文件在 `/input/` 下（txt/md/csv/pdf/docx）。实际输入文件是事实依据，先列目录、读真实内容，不按文件名猜测内容。
- 预装工具以 `environment/resources.yaml` 为准；PDF 用 `pdftotext -layout file.pdf -` 取文本；CJK 字体用 `fc-list :lang=zh family` 查看。
- 工作目录 `/app/work`，输出目录 `/app/output`。脚本路径以本 Skill 目录为准（下文用 `$SKILL_DIR` 表示，运行时替换为本 `SKILL.md` 所在目录）。
- 预算：64 次模型请求、900 s。本流程通常 6–10 次请求即可完成；先保存诚实的部分结果，再迭代改进。

## 3. 流程

### 步骤 1：读输入，建立材料文本缓存（1 次请求）

```bash
ls -R /input; cat /input/task.md; python3 -c "import json;print(json.dumps(json.load(open('/input/case.json')),ensure_ascii=False,indent=1))"
mkdir -p /app/work /app/output
for f in /input/*.pdf; do pdftotext -layout "$f" "/app/work/$(basename "${f%.pdf}").txt"; done   # 如有 PDF
```

记下 `case_id`、`output_contract` 的字段名、要求的图型（装置图 / 流程图 / 技术路线 / 图表）、目标尺寸或格式要求。`task.md` 与 `case.json` 冲突时以 `case.json` 的 `output_contract` 为准，并在 `result.json.note` 写明。

### 步骤 2：抽取中间表示 IR（2–4 次请求，核心步骤）

阅读材料原文，写 `/app/work/ir.json`。IR 的字段定义见 `references/figure_spec.md` §2，起始模板见 `templates/`。必须遵守：

1. **实体**：每个部件、步骤、阶段、里程碑、物料、产物、废料、数据记录各建一个 node。`label` 用材料中的名称（可中英对照），`params` 填材料给出的参数（温度、压力、粒径等）；材料没给的参数不填。
2. **来源**：每个 node、edge 都必须带 `source: {file, locator, quote}`。`quote` 是从材料原文**逐字复制**的短语（10–40 字，能唯一标识该元素），`locator` 写段落/页码/表格号。`scripts/validate_ir.py` 会回到材料里逐条核对，核对失败的元素会在报告中列出——这时应修正 quote 或删除该元素，不能保留。
3. **连接**：只画材料明确写出或按物理常识唯一确定的连接（如"气体经 A 进入 B"）。流向用 `kind` 区分：`material`（物料）、`energy`（能量）、`signal`（信号）、`control`（控制）、`sequence`（步骤顺序）、`dependency`（依赖）、`data`（数据）。`label` 写该连接的物料或条件名。
4. **方向**：箭头从上游指向下游；回流/循环边标 `"direction": "back"` 并写 `label`（如"未达标：返回步骤 2"）。
5. **顺序**：流程图/技术路线的步骤按正文顺序填 `order`（1..N 连续）。阶段用 `lanes`（泳道），装置图的辅助单元（加热、控温、检测）也可用泳道分行。
6. **分组**：材料明确归为一类的部件用 `groups` 圈出并写 `label`。
7. **图表**：数据来自表格时用 `kind: "chart"`，`series[].data` 逐个核对原表，`series[].source.quote` 写列名。
8. **诚实标注**：材料有歧义、参数缺失或信息冲突时，相关元素加 `"uncertain": true`，并在 `uncertainties[]` 写明 `element` 与 `issue`。不得为了图面完整补造部件、连接或数值。

IR 的 `kind` 取 `apparatus`（装置）、`process`（工艺/流程）、`technical_route`（技术路线）、`mechanism`（机制）、`chart`（图表）之一。

### 步骤 3：构建——渲染、校验、导出一次完成（1 次请求）

```bash
python3 $SKILL_DIR/scripts/build_figure.py --ir /app/work/ir.json --case /input/case.json \
  --materials /input --outdir /app/output --dpi 300 --model-requests <到目前为止的请求次数>
```

产出：`figure.svg`（分层可编辑源文件，IR 嵌入 `<metadata>`）、`figure.pdf` / `figure.png`（已解析字体并检查嵌入）、`provenance.json`（逐元素来源与核对结果）、`validation_report.json`、`export_report.json`、`layout.json`、`result.json`。

### 步骤 4：看图并修正（2–5 次请求）

用 `read_image` 查看 `/app/output/figure.png`，同时读 `validation_report.json`。逐项检查：

- 校验 `errors` 不为 0：按 `code` 修正——`quote_not_in_source` 改 quote；`numbering_not_contiguous` 改 `order`；`edge_dangling` 修 `from/to`；`node_outside_canvas` 调 `layout` 或画布。
- 图面：部件名称与数量是否与材料一致；箭头方向是否正确；编号是否连续；标签是否被线压住或超出节点；支路是否与主路径分开；图例是否与图形一致（图例由同一样式表生成，若不一致说明 IR 的 `type/kind` 填错）。
- 布局微调手段：加/改 `lanes` 分行；给节点设 `pos: [col,row]`（仅 `layout.mode = "grid"` 时生效）；设置 `max_label_width` 或 `max_lines` 控制换行；设置 `canvas.width/height`；同类节点过多时拆分为多张图。
- 每次修正后重新执行步骤 3，并在 `result.json.change_log` 追加一条 `{step, detail}`。修正不超过 3 轮；预算过半时停止迭代，保留当前结果并把 `status` 设为 `partial`。

### 步骤 5：完成 result.json（1 次请求）

`build_figure.py` 已写入 `case_id`、`artifacts`、`checks`、`sources`、`uncertainties`、`usage`。需要补齐：

- `output_contract`：按 `/input/case.json` 的字段逐个填写（文件路径、图型、来源定位等）；字段含义不明时在 `note` 说明并填最接近的产物路径。
- `status`：`complete`（校验无 error 且导出 ok）/ `partial`（有 warning、uncertain 元素或导出 partial，必须在 `note` 写明缺什么）/ `failed`（无法产出图稿，写明原因与已完成的部分）。
- `note`：一句话说明图型、主要依据段落和仍存在的限制。
- `usage.model_requests` / `runtime_s`：如实填写。

不要改写 `checks`、`sources`、`artifacts` 中的事实性内容；需要补充时加新字段。

## 4. 异常处理

| 情况 | 识别方式 | 处置 |
|---|---|---|
| 材料缺失或无法读取 | `/input` 无材料、PDF 无文本层 | `status: failed`；`note` 写明缺哪个文件；不凭记忆补材料 |
| 部件参数缺失 | 材料只给名称 | 不填 `params`，节点仍保留并带来源 |
| 工艺描述有歧义 | 同一步骤多种表述 | 选材料中首次出现的表述，元素标 `uncertain: true`，`uncertainties[]` 记录备选解释 |
| 接口/连接信息冲突 | 两处描述流向相反 | 画主要表述的流向，另一方向在 `uncertainties[]` 说明；不画双向箭头 |
| 字体缺失 | `export_report.json` 的 `fonts.missing_on_host` 非空 | 脚本自动回退到 fontconfig 可用字体并记录；在 `note` 中说明实际字体 |
| 导出失败 | `checks.export.status = export_failed` | 保留 SVG 源文件；`status: partial`；`note` 写明后端错误 |
| 画布溢出 | `node_outside_canvas` 或图中元素被裁切 | 脚本默认自动扩展画布；仍溢出时减少列数或拆图 |
| 文本重叠/标签压线 | 目检 PNG | 调 `max_label_width`、泳道或 `layout.mode`；必要时缩短 `label` 并在 `params` 保留全名 |
| 预算不足 | 请求或时间过半 | 停止迭代，保留当前产物，`status: partial` 并说明 |

更多失败模式见 `references/failure_list.md`。

## 5. 输出契约（每个案例）

`/app/output/` 必须包含：`result.json`（含 `case_id` 与 `output_contract` 全部字段）、`figure.svg`、`figure.pdf`、`figure.png`、`provenance.json`、`validation_report.json`、`export_report.json`。`result.json` 结构：

```
case_id, status, note, generated_at, renderer
inputs[]                 输入文件与哈希
output_contract{}        来自 case.json 的字段
main_result{}            kind, title, 节点/边统计
artifacts{}              各产物路径
checks{}                 validation / export / editable / unverified_sources
sources{}                元素来源计数与检索过的材料
uncertainties{}          declared[] / flagged_elements[] / validation_warnings[]
change_log[]             每轮修改记录
usage{}                  model_requests, runtime_s
```

## 6. 交付前自检

- [ ] `validation_report.json` 无 `errors`；所有 warning 已处置或在 `uncertainties[]` 说明
- [ ] 图上每个部件/步骤/连接都能在 `provenance.json` 找到已核对的来源
- [ ] 编号与正文顺序一致，回流边有标签，无断头箭头
- [ ] `export_report.json`：PDF 字体已嵌入，PNG 尺寸符合要求
- [ ] `result.json` 的 `output_contract` 字段全部填写，`status` 与实际情况一致

## 7. 禁止事项

- 不编造材料中不存在的部件、连接、参数或数据；不用"常见做法"补齐缺失单元。
- 不提交预制图稿或与本案例材料无关的示意图充当结果。
- 不在 SVG 中嵌入栅格截图代替可编辑图元。
- 不改写校验与导出报告中的事实性结果。
