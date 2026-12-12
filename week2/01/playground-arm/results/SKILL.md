---
name: source-bound-scientific-diagram
description: >
  从科研材料（论文 PDF、数据表、草图）抽取实体与关系，生成或编辑可继续维护的
  科研示意图/机制图/流程图/图表，并真实渲染 PNG/PDF、核验导出。用于「依据给定来源
  材料绘制或修改科研关系示意图」类任务，要求每个元素可溯源、图例与数据映射一致、
  同时交付可编辑源文件与合规导出件。相邻但不适用：统计方法选择、数值计算、
  海报封面等版式设计、艺术插画与图像美化、论文正文写作与文献综述。
---

# 来源约束下的科研示意图生成与编辑（source-bound scientific diagram）

## 1. 用途与触发条件

**触发**：任务要求「读取给定论文/数据/草图 → 绘制或修改科研示意图、机制图、
关系图、流程图、层级图，或按源数据改图表」并交付可编辑源文件与 PNG/PDF 预览。

**核心目标（三个可检验点）**：
1. 图中每个科学实体、每条关系、每个数值与单位都能追溯到来源材料（文件、页码、
   表格单元格、段落或子图），不凭空添加；
2. 图例、颜色映射、标记与坐标和数据表逐项一致，改数据能同步改图；
3. 交付物同时含**可编辑源文件（SVG，文字为 `<text>` 而非路径）**与**本次源文件
   真实渲染的 PNG/PDF**。

**不适用**（不要在本 Skill 内做主任务）：统计图表数值计算与统计方法选择、海报
封面版式、艺术插画与美化、论文正文写作、文献综述。

## 2. 目录与输入输出约定（以运行时为准）

运行时固定约定（Harbor 契约）：
- 输入：`/input/case.json`（含 case_id 与 output_contract）、`/input/task.md`；
  材料（论文 PDF、数据、草图）由环境按题提供，**必须实际读取，不得按文件名或
  领域标签臆造内容**。
- 工作目录：`/app/work`（spec.json、中间文件、笔记）。
- 交付目录：`/app/output`（可编辑 SVG、渲染 PNG/PDF、来源记录、`result.json`）。
- 本 Skill 安装目录：`/skills/weekly-skill`；脚本在 `<SKILL_DIR>/scripts/`。
  若环境不同，以本 SKILL.md 所在目录为准，用其绝对路径调用脚本。

先确定 Skill 目录（取其一，能写就写进环境变量）：
```bash
SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/SKILL.md" ] || SKILL_DIR=$(dirname "$(find / -name 'svg_build.py' -path '*scripts*' 2>/dev/null | head -1)" | xargs dirname)
ls "$SKILL_DIR/scripts/"   # 应看到 grammar.py spec_validate.py svg_build.py svg_edit.py render_export.py result_build.py
```

预算约束：**最多 64 次模型请求、900 秒、单次响应（含推理）16384 tokens**。
必须尽早写出部分结果，再增量完善；不要把预算耗在反复试错与整图重画上。

## 3. 完整流程（确定性脚本优先，减少模型往返）

按顺序执行，每步用一个脚本完成并检查退出码。脚本均为非交互、失败非零退出，
路径含空格时请对参数加引号。

### 步骤 0：读输入与材料
1. 读 `/input/case.json`（拿 case_id、output_contract、材料路径提示）与 `/input/task.md`。
2. 列出并读取材料：PDF 用 `pdftotext -layout` 取文字、`pdftoppm` 取页面图；数据表用
   Python（numpy/pandas）；草图用 `pdftoppm`/`convert` 转 PNG 后查看。
3. 记录材料缺失、来源冲突、无法判断，分别处理（见 §6），不要补造。

### 步骤 1：抽取并写关系规格 spec.json
在 `/app/work/spec.json` 写实体—关系—来源规格（格式见 `references/example_spec.json`
与 `references/relationship_grammar.md`）。要点：
- 每个实体有稳定 `id`、`label`、`type`、可选的 `group`，并带 `evidence[]`；
- 每条关系有 `id`、`source`、`target`、`type`（仅允许
  activation/inhibition/causal/correlation/containment/parallel/flow/temporal/conversion），
  并带 `evidence[]`；
- `type` 的语义必须来自原文原句，不得用领域印象补方向；不能判断的进 `uncertain[]`；
- 图表类任务写 `data_mapping`，分类/颜色/标记/数值/单位必须来自实际源数据；
- **不新增来源中不存在的基因/蛋白/药物/浓度/时间点/样本量/单位/因果。**

### 步骤 2：校验规格
```bash
python3 "$SKILL_DIR/scripts/spec_validate.py" --spec /app/work/spec.json
```
退出码非 0 表示有错误：按打印的 `[code] path: message` 修正后再继续；不要带错画图。
（关系方向错、图例缺类型、数据分类与图例不符、缺证据都会在此被拦下。）

### 步骤 3：生成可编辑 SVG（新图）或保源修改（已有源文件）
新图：
```bash
python3 "$SKILL_DIR/scripts/svg_build.py" --spec /app/work/spec.json --out /app/output/figure.svg
```
生成结果保证：文字为 `<text>`（不转路径）、实体/边/图例/分组有稳定 id、
箭头为显式 polygon/line（激活=绿实心三角、抑制=红横杠、因果=灰三角、相关=灰虚线、
包含=嵌套、并列=点线、上下游=蓝三角、时序=棕三角、转化=紫双线），图例由实际
使用的类型自动生成。

修改已有 SVG（保源编辑）：只改任务要求的元素，保留其余结构/坐标/样式/ID。
```bash
cat > /app/work/patch.json <<'EOF'
{"edits": [
  {"op": "set_text", "target": "entity-e1-label", "value": "新标签"},
  {"op": "relabel_relation", "target": "r1", "type": "inhibition"},
  {"op": "remove", "target": "entity-e3"}
]}
EOF
python3 "$SKILL_DIR/scripts/svg_edit.py" --input 原.svg --patch /app/work/patch.json \
  --out /app/output/figure.svg --diff-json /app/work/diff.json --strict
```
`--strict` 下若打印「非目标元素发生改变」会非零退出——检查 diff.json，确认没有把
「局部改标签」做成「整张重画」。修改关系类型后，同步检查图例是否需要更新，必要时
再用 set_text 改图例标签。

### 步骤 4：真实渲染与导出核验
```bash
python3 "$SKILL_DIR/scripts/render_export.py" --svg /app/output/figure.svg \
  --out-dir /app/output --png-dpi 300 --verify-json /app/work/verify.json
```
脚本自动探测渲染器（cairosvg → rsvg-convert → inkscape → LibreOffice+pdftoppm →
ImageMagick），核验文件魔数、非空大小、SVG 可解析且含 `<text>`、PNG 像素尺寸、
PDF 页数与文本可选中、字体嵌入。渲染器或字体缺失时如实记录，不谎报成功。

### 步骤 5：科学图面自检（不能跳过）
渲染后**打开 PNG 预览亲自检查**，并核对：
- 实体名/方向/层级是否与 spec 和原文一致（尤其：抑制有没有画成激活、上下游有没有颠倒）；
- 图例项、分类数、颜色、标记与数据表是否逐项一致；
- 是否有实体重叠、文字溢出、箭头错接、无意义交叉、画布裁切。
发现科学错误就改 spec 或 patch 重新生成；不要用「已成功导出」替代科学正确性判断。

### 步骤 6：写 result.json（尽早写 partial，再增量完善）
先写一次部分结果，不要等全部完成才首次写输出：
```bash
python3 "$SKILL_DIR/scripts/result_build.py" \
  --case /input/case.json \
  --outputs-dir /app/output \
  --values /app/work/values.json \
  --status partial \
  --spec /app/work/spec.json \
  --verify-json /app/work/verify.json \
  --notes-file /app/work/notes.json \
  --out /app/output/result.json
```
`values.json` 的键必须是 output_contract 的**原字段名**（从 case.json 读取，不改名、
不漏字段），值为相对 `/app/output` 的交付文件路径。脚本会为每个字段补 sha256/size、
合并 case_id、来源、uncertainty、修改记录与核验报告；无法确定的字段填 null 并列入
missing_fields，不编造。逐步完善后把 `--status` 改为 success（仅当三项都通过）。

`notes.json` 结构（可选）：
```json
{"limitations": ["..."], "sources": ["..."], "uncertainty": ["..."], "change_records": ["..."]}
```

## 4. 依赖、版本探测、字体与渲染工具

- 脚本仅依赖 Python 标准库；`svg_build.py` 需要同目录 `grammar.py`、`spec_validate.py`
  （已随 Skill 一起提交，无第三方依赖）。
- 运行环境按题面声明提供：scientific-python、pdf-text-tool(pdftotext)、
  pdf-render-tool(pdftoppm)、ocr-tool、latex-compiler、office-renderer(LibreOffice)、
  browser-automation、font-discovery(fc-list)。**未声明可用的软件不要假定存在，不要
  在评测时静默联网安装。**
- 字体探测：`fc-list : family` 查看可用字体；SVG 用字体族
  `DejaVu Sans, Arial, Helvetica, sans-serif` 可替换。缺字体时保存源文件并如实说明。
- 渲染器探测由 `render_export.py` 自动完成并记录实际使用的渲染器；多渲染器回退属于
  已声明的确定性降级，回退前会记录失败原因，成功后仍做魔数/尺寸/文本核验，不算静默替换。

## 5. 科学图面检查清单（自查方法）

1. **实体溯源**：每个实体/关系在 spec 里都有 evidence（source+locator/quote）。
2. **关系方向与符号**：激活≠抑制≠因果≠相关≠包含≠并列≠上下游≠时序≠转化；
   每类有不同颜色/线型/箭头，图例与之一一对应。
3. **数据映射**：图表分类数、颜色、标记、数值、单位与源数据一致。
4. **可编辑性**：SVG 含 `<text>` 元素（`render_export.py` 会核验 text_element_count>0），
   文字未转路径、未栅格化；实体/边/图例/分组有稳定 id。
5. **导出合规**：PNG 有正确像素尺寸（矢量图无固定 DPI，不拿「设置 DPI」当质量证明）；
   PDF 页数正确、文本可选中、字体已嵌入（pdffonts）。
6. **同一次运行**：result.json 的 files[] 对每个交付文件记录 sha256，图稿/预览/记录
   指向同一批文件。

## 6. 异常处理

| 情况 | 处理 |
|-|-|
| 来源缺失 | 在 spec `uncertain[]`/notes 记录缺失项，相关元素标不确定，不补造 |
| 来源冲突 | 记录冲突点与采用依据；无法裁决时并列标注，不强行选一个 |
| 数据与图例不符 | 回改 `data_mapping` 或图例，重跑 spec_validate；不保留不一致 |
| 字体缺失 | 保留 SVG 源文件与已有导出，如实说明未完成的字体核验 |
| SVG 损坏/解析失败 | 保存原始输入与错误信息，报告 partial，不覆盖原文件 |
| 导出/渲染失败 | 回退下一渲染器；全部失败则保留 SVG 与 partial result.json，写清原因 |
| 权限不足 | 记录具体路径与错误，交付已有文件，不反复重试 |
| 路径含空格 | 所有脚本参数加引号，脚本内部按参数原样处理 |
| 预算不足 | 立即用现有文件写一次 partial result.json，再决定是否继续 |

区分四类状态：材料缺失（客观没有）、来源冲突（材料间矛盾）、无法判断（证据不足）、
工具运行失败（环境/脚本问题）——四者不得混写。

## 7. 适用范围与限制

- 负责：科研流程、结构关系、层级、机制链条、因果/时序示意图，及源数据驱动的图表
  生成与编辑；从材料到可编辑图稿到合规导出的完整链路。
- 不负责：统计方法与数值计算、版式设计、艺术插画、正文写作。
- 布局为确定性分层算法（可处理多数流程图/机制图），复杂交叉最小化与正交布线有限；
  对复杂图可人工微调坐标后仍用本流程校验与导出。
- 位图/PDF 输入中的可编辑图层无法被恢复：只区分「直接可编辑内容」与「需人工确认的
  重构内容」，不宣称恢复了原本不存在的图层。
- 本 Skill 只做真实运行与自测，不提供任何正式案例答案、隐藏测试或对照白板。

## 8. 最小调用示例（合成示例/示意）

以下为**合成示例（示意）**，不是任何真实论文或正式案例，仅演示接口与流程。
完整 spec 见 `references/example_spec.json`。

```bash
SKILL_DIR=/skills/weekly-skill
# 1) 校验合成规格
python3 "$SKILL_DIR/scripts/spec_validate.py" --spec "$SKILL_DIR/references/example_spec.json"
# 2) 生成可编辑 SVG
python3 "$SKILL_DIR/scripts/svg_build.py" --spec "$SKILL_DIR/references/example_spec.json" --out /app/output/figure.svg
# 3) 真实渲染与核验
python3 "$SKILL_DIR/scripts/render_export.py" --svg /app/output/figure.svg --out-dir /app/output --png-dpi 300
```

合成输入示意（节选，完整见 example_spec.json）：
```json
{"entities": [
  {"id":"e_signal","label":"配体 L","type":"ligand","group":"extracellular",
   "evidence":[{"source":"synthetic_example.pdf","page":1,"locator":"示例第1段","quote":"配体 L 结合受体 R（示意）"}]}
],
 "relations": [
  {"id":"r1","source":"e_signal","target":"e_receptor","type":"activation",
   "evidence":[{"source":"synthetic_example.pdf","page":1,"locator":"示例第1段"}]},
  {"id":"r5","source":"e_inhibitor","target":"e_receptor","type":"inhibition",
   "evidence":[{"source":"synthetic_example.pdf","page":2,"locator":"示例第5段"}]}
]}
```

示意输出：`figure.svg`（可编辑，文字为 text，稳定 id）、`figure.png`（≥300dpi 真实
渲染）、`figure.pdf`（文本可选中、字体嵌入）、`result.json`（case_id + 全部
output_contract 字段 + 来源/核验/校验值）。以上输出均为合成示例，不冒充正式案例结果。
