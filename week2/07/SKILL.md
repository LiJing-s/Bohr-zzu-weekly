---
name: academic-ppt-evidence
description: 用于学术 PPT、幻灯片和演示文稿的论文转 PPT、学术页面生成、内容编辑、图表插入、演示稿生成或编辑与版本迭代。把实际科研论文/研究材料组织成证据可追溯、可编辑、符合给定 master/layout 模板并具有 PDF/PNG 渲染预览的学术汇报；支持压缩、扩写、换受众、换语言和只改目标页。不用于科研绘图算法、论文文字润色、凭空生成科研数据或脱离材料的通用 PPT 美化。
---

# 学术 PPT 生成与编辑：主线、证据、模板、版本

## 1. 目标与不可违反规则

把实际输入组织成能讲、能改、能查、能回退的学术演示稿。科学内容只来自实际论文、随附数据与明确任务指令；文件名、领域标签和常识不能替代材料。

1. **先读实际文件**：`/input/case.json`、`/input/task.md`、`environment/resources.yaml`、论文、数据、模板和起始 deck。不得根据文件名猜论文内容。
2. **逐字保真**：数字、单位、术语、符号、图注和引用编号逐项来自原文。禁止按印象取整、补造 DOI/结果、将他人结果写成本文结果。
3. **图表只有原图、数据绑定重绘、文字引用三种去向**：禁止占位图、想象曲线和把示意图当实验数据。详见 `references/figure_insertion_guide.md`。
4. **模板不是装饰建议**：使用真实 master/layout/placeholder；不新建空白演示绕开模板，不覆盖母版、主题、配色或页脚。
5. **一页一主张**：标题是结论式短主张；正文至多 5 条可讲短语，不整段贴论文。备注写过渡、强调点、追问证据，不重复页面文字。
6. **局部编辑有边界**：只改明确目标页；未指定页、母版和版式不许顺手修改。每轮保留基线、逐页 diff 与回退路径。
7. **状态必须诚实**：工具缺失、材料缺失、OCR 误差、渲染失败均写入 `uncertainty`。`success` 需要全部必需检查实测通过；可编辑稿已交付但验证不完整时标 `partial`。
8. **不伪造复现**：复现哈希只证明规范化页序、主张、证据定位和版式选择在冻结输入上的一致性，不冒充科学结论或 LLM 主线理解已被重复验证。

## 2. 路径、资源与预算

- 输入：`/input/case.json`、`/input/task.md`；材料路径以 case 和 `environment/resources.yaml` 为准。
- 中间文件：`/app/work`；最终交付：`/app/output`。最终 deck 为 `/app/output/{case_id}.pptx`，PDF 为 `/app/output/{case_id}.pdf`。
- 本 Skill 安装目录记为 `SKILL_DIR`（评测通常 `/skills/weekly-skill`）。脚本使用 `$SKILL_DIR/scripts/...` 的绝对路径，不依赖调用时当前目录。
- 预装工具以 `resources.yaml` 为准：pdf-text-tool、pdf-render-tool、ocr-tool、office-renderer、font-discovery、scientific-python。Python 脚本另需 `python-pptx` 及其 Pillow 依赖。
- 预算：64 次模型请求、900 秒、每次响应不超过 16384 tokens（含推理）。大段证据和计划直接写文件，不在回复中反复粘贴。

建议分配：阶段 0–1 不超过 8 次请求，阶段 2–3 不超过 12 次，阶段 4–6 不超过 14 次，阶段 7–8 不超过 14 次，阶段 9 不超过 8 次，保留至少 8 次处理失败。通常只做一次完整渲染和一次针对性复检；每阶段立即落盘，避免末尾集中生成。

## 3. 九阶段流水线

### 阶段 0：输入契约识别

1. 读取并保存 `/app/work/input_contract.json`：`case_id`、`task_type`（generate/edit/adapt/rewrite）、论文与数据路径、模板路径、起始 deck、听众、语言、时长、页数上限、编辑指令，以及 `output_contract` 原始结构。
2. `output_contract` 的字段名、层级与类型以实际 case 为准。最终 `result.json` 必须在顶层包含全部原始字段和 `case_id`；不得改名、漏字段或只套本 Skill 默认结构。
3. 若存在 `execution-contract` 或 `interface-example`，实际文件约定优先；与本 Skill 默认冲突时记录差异并执行原契约。
4. 建 `/app/work/{figures,data,versions,checks}` 与 `/app/output`。启动 `/app/work/run_log.jsonl`，逐条记录真实阶段、命令、退出码、产物路径与限制，不预写成功。

**退出条件**：关键输入已定位并实际可读；契约字段已存档。缺论文或缺模板时不得跳到页面生成，应保存 `partial/failed` 交付说明。

### 阶段 1：材料解析与证据缓存

1. 用 pdf-text-tool 抽取全文（通常 `pdftotext -layout`），用 pdf-render-tool 渲染需要的实际 PDF 页（通常 `pdftoppm -png -r 150`）。原始 PDF 没有预抽取答案层。
2. 在 `/app/work/paper.txt` 保留分页符；记录章节、PDF 页码和原文短引。需要逐页定位时可按页抽取到 `/app/work/pages/`，避免反复解析整本论文。
3. 图内文字、扫描页与公式用 OCR 辅助；OCR 结果标 `medium/low` 置信度，不把识别曲线值当实测数据。PDF 加密或抽取失败时先渲染后 OCR，再失败则记录具体局限。
4. 数据表直接读取，数值原样保存到 `/app/work/data/`。合并论文文本和随附数据的可检索文本到 `/app/work/source_corpus.txt`，添加清晰文件/页码分隔，供最终逐字核对。
5. 建 `/app/work/evidence_catalog.json`：每条含研究问题、方法、结果或限制的内容，精确值、`source_type`、`source_ref`（原编号或章节+PDF 页）、逐字 `quote`、置信度和核对状态。

**退出条件**：主线所需证据均可定位；未能定位的内容不得进入主张。材料不足可先写诚实部分产物。

### 阶段 2：主线提取

按 `references/outline_template.json` 写 `/app/work/outline.json`，区分主结论和支撑细节，并形成 `slide_candidates`。候选页包含 `sequence`、`essential`、`priority`、页级主张、至多 5 条要点、图表模式、证据及三段备注。

叙事默认顺序是研究背景/空白 → 问题 → 方法 → 主结果 → 支撑结果/讨论 → 限制 → 结论，但按论文实际逻辑调整，不机械凑齐栏目。

- **实验论文**：明确假设、实验设计、对照/基线、指标、关键结果与统计或误差信息。
- **综述论文**：明确范围、分类或比较框架、主要共识/分歧、证据缺口；不得虚构一项新实验作为主结果。
- **理论论文**：明确假设、定义、关键推导/定理、证明思路、含义与适用条件；公式为图片时保留原编号和图像。

按听众和时长分配篇幅：评审重证据强度与公平比较，导师重研究决策和限制，同行重方法及技术结果。主结果优先于实现细节，支撑细节进入备注或附录候选。

**退出条件**：研究问题、方法、主结果和结论均有原文定位；论文明确报告的限制也有定位。材料未明确报告限制时，在 `uncertainty` 说明这一覆盖范围，不虚构作者限制。

### 阶段 3：页结构映射与确定性复现

用冻结大纲和实际模板/起始 deck 生成计划，不手工另写一份不同页序：

```bash
python $SKILL_DIR/scripts/generator_template.py plan \
  --outline /app/work/outline.json \
  --output /app/work/deck_plan.json \
  --fingerprint /app/work/plan_fingerprint_1.json
python $SKILL_DIR/scripts/generator_template.py plan \
  --outline /app/work/outline.json \
  --output /app/work/deck_plan_repeat.json \
  --fingerprint /app/work/plan_fingerprint_2.json
```

generate 按 `sequence` 排序；超页时先保留 `essential`，再按 `priority` 取舍，被裁内容写入 `planning_record.omitted_candidates`。edit/adapt/rewrite 只列明确目标页并保留真实 `page_index`，不按候选页数误判总页数。

计划 schema 见 `references/deck_plan_schema.json`。`deck_plan.json` 必须含每页 `page_index/role/claim/bullets/visual/evidence/notes/layout_name`；每页证据非空、要点不超过 5 条、备注三段非空。页数超限、缺图路径、缺 redraw 数据绑定都会使构建失败。同步从计划形成 `/app/work/evidence_map.json` 草稿：每页至少一条主 claim 记录，附加数字/图表可另列；编辑任务还需为未改页补入原有内容的证据，供阶段 8 校验。

**退出条件**：计划校验无错误；两次独立执行规划器的规范化哈希一致；证据映射草稿覆盖最终 deck 每页。若哈希不一致，保留两份计划和字段 diff，不得删除第二次运行来伪装一致。

### 阶段 4：模板与版本基线审计

```bash
python $SKILL_DIR/scripts/generator_template.py inspect \
  --input <实际模板或起始deck.pptx> \
  --output /app/work/template_profile.json
```

读取页面尺寸、真实版式、占位符 idx/type/geometry、已有页文本、形状 ID 和结构签名。规则见 `references/template_handling.md`。

- generate：确认模板示例页是否应移除；只有确认后才设置 `base.remove_template_slides=true`。版式或回退样式若需调整，在大纲冻结版上修改并重新执行阶段 3 两次。
- edit/adapt/rewrite：将当前起始稿复制为 `/app/work/versions/{case_id}_v{N-1}.pptx`，标记保留页与目标页。需操作无占位符形状时使用检查得到的真实 shape ID。
- 用 font-discovery（通常 `fc-list`）确认字体；替代字体及原因写入不确定性和变更日志。

**退出条件**：实际版式、槽位和回退样式已核实；编辑基线已保存。不得靠新建空白 PPT 解决槽位问题。

### 阶段 5：内容生成与局部编辑

```bash
python $SKILL_DIR/scripts/generator_template.py build \
  --plan /app/work/deck_plan.json \
  --output /app/output/{case_id}.pptx \
  --report /app/work/build_report_v{N}.json
```

生成器只搬运给定内容：标题/正文写入真实文本框或占位符，图片等比插入且不裁剪，图注保留原文，备注写入 notes。缺槽位时按固定边界和模板回退样式补框，并在构建报告记录。

编辑、压缩、扩写、换受众和换语言遵循 `references/editing_and_versioning.md`。任何编辑不改变数字、结论方向和证据；局部编辑不重写 master/layout。若构建报告出现 `template_structure_preserved=false` 或 `non_target_changes` 非空，该版本为失败候选，不得作为交付版；从已保存基线重新定位目标形状。

**退出条件**：PPTX 能重新打开，页数符合上限，构建安全报告为 `pass`。仅有 PPTX 不代表可以标成功。

### 阶段 6：图表插入与数据绑定

在计划构建前逐图确认模式，构建后核对实际插入：

- `original`：来自实际 PDF 渲染裁图；`path` 存在，编号、图注和 PDF 页码可追踪。
- `redraw`：`data_binding` 同时提供原始数值文件、来源定位和可复跑绘图脚本；不从位图目测取数。
- `reference_only`：位图无法取数或不宜重绘时只保留文字引用和原图信息，明确限制。
- `missing`：正文引用存在但图像件缺失，明确标「图像件缺失」，不放假占位图。

公式图片保留原始 Eq. 编号；表格数字、单位、上下标逐项核对。完整判定见 `references/figure_insertion_guide.md`。

**退出条件**：每页图的 ref/mode/source/caption 与论文一致；重绘有数据链，引用原图无裁切，缺失有明确降级记录。

### 阶段 7：版面与内容联合校验

先检查构建报告、页面文本和实际预览，不只看文件能否打开：

1. 页数、页序、每页叙事角色和备注是否齐全；是否一页一主张且不超过 5 点。
2. 标题、图注、表格与正文数字/单位/符号是否逐项与证据目录一致。
3. 文本框/图片是否越界，图片是否拉伸或裁切，长标题和图注是否可读，字体是否缺失。
4. 模板页脚、配色、母版与版式是否保持；编辑任务非目标页是否完全保留。
5. 信息过密时优先删支撑细节或拆页（页数允许时）；禁止自动缩到不可读。

发现问题时修改冻结大纲/计划或目标形状，更新版本和变更日志。不要为消除机械警告而改写科学内容。

### 阶段 8：真实导出、逐页 diff 与复现检查

将计划与阶段 3 的证据映射草稿复制到 `/app/output/deck_plan.json`、`/app/output/evidence_map.json`，然后执行：

```bash
python $SKILL_DIR/scripts/check_deck.py \
  --deck /app/output/{case_id}.pptx \
  --plan /app/output/deck_plan.json \
  --output /app/output/export_check.json \
  --evidence-map /app/output/evidence_map.json \
  --change-log /app/output/change_log.json \
  --source-text /app/work/source_corpus.txt \
  --baseline-deck <实际模板或起始deck.pptx> \
  --previous-deck <编辑或上一轮基线.pptx> \
  --repeat-plan /app/work/deck_plan_repeat.json \
  --diff-output /app/output/page_diff.json \
  --reproducibility-output /app/output/reproducibility.json \
  --preview-dir /app/output/preview
```

初次 generate 不传 `--previous-deck`；编辑和多轮迭代必须传。脚本用 LibreOffice headless 产出真实 PDF、pdftoppm 产出每页 PNG、pdffonts（或环境已有的 PyMuPDF 备用）检查字体嵌入，并将 PPTX 可见文字与 PDF 逐页回查、用 PDF bbox 检查文本行重叠。编辑模式还比较非目标页和版本差异。若另有与该 deck 对应的真实渲染 PDF，可显式传 `--pdf <路径>` 进入外部 PDF 审计，报告会记录 caller_supplied_pdf，不伪称 LibreOffice 成功。

查看关键 PNG（至少主结果页、最 dense 页、含图页和最后一页）；若发现裁切/乱码/重叠，修复后针对该版本重跑完整检查。旧预览不得当作新版本证据。

**退出条件**：`export_check.overall_status=pass` 才能进入成功交付。渲染工具缺失或失败时仍可保留 PPTX 和结构化结果，但只能 `partial/failed`，并写清未完成的 PDF/PNG/字体检查。

### 阶段 9：证据复核定稿、版本记录与契约交付

复核并定稿 `/app/output/evidence_map.json`。若阶段 8 暴露证据问题，修正后必须重跑综合校验；不得只改报告文字。每条记录必须含：

- `page_index`、`claim`、`role`、`source_type`、`source_ref`、`quote`、`confidence`、`check`。
- 每页至少一条，重要数字/图表可拆成多条；每个目标页至少一条主 claim 与 deck_plan 完全一致，附加 claim 也需独立证据。quote 逐字来自 source corpus，禁止只写「见论文」。
- 结构见 `references/evidence_map_schema.json`。不能核实的记录标 `warn/fail`，不得一律填 `pass`。

`/app/output/change_log.json` 每条含 `version/page_index/change_type/what_changed/why/rollback`，最终交付版本有明确记录。字段见 `references/change_log_schema.json`。

将实际输入契约中的字段及真实路径写入 `/app/work/result_payload.json`，至少另含：`case_id`、`status`、`artifacts`、`outline`、`deck_plan`、`evidence_map`、`export_check`、`change_log`、`version`、`uncertainty`、`sources`、`reproducibility`。`artifacts` 只列实际存在文件；运行日志复制为 `/app/output/run_log.jsonl`。随后封闭契约：

```bash
python $SKILL_DIR/scripts/finalize_result.py \
  --case /input/case.json \
  --payload /app/work/result_payload.json \
  --export-check /app/output/export_check.json \
  --output /app/output/result.json
```

`success` 要求 export check 实测通过且契约字段非空。部分完成时，缺失契约字段可显式为 `null`，但必须在 `uncertainty` 说明原因、影响和已完成部分；不得伪造路径或软件状态。最终核对 `result.json`、deck、PDF、逐页 PNG、计划、证据、导出检查、逐页 diff（适用时）、变更日志、版本源文件和运行日志可独立复核。

## 4. 异常处置

| 情况 | 处置与状态 |
|---|---|
| 论文缺图 | 按原编号文字引用并标「图像件缺失」；不放假图；`reference_only/missing` + uncertainty |
| 位图无法取数 | 引用原图或 `reference_only`，标「位图无法取数」；禁止生成数据点 |
| 图表提取失败 | 提高渲染分辨率、重新裁切并用 OCR 辅助图注；仍失败则引用编号并标限制 |
| 公式为图片 | 原图插入并保留 Eq. 编号，不强行重排 |
| PDF 加密/无法解析 | 渲染后 OCR；仍失败则 `partial/failed`，写清哪些内容不可核实 |
| 模板槽位不足 | 真实版式内补文本框并继承回退样式；构建报告记录，不改母版 |
| 字体缺失 | `fc-list` 选可嵌入替代，记录替换；PDF 用 `pdffonts` 或已有的 PyMuPDF 实测 |
| 页数超限 | 主结论优先，确定性取舍并记录被裁候选；不得静默超页 |
| 文本溢出 | 缩短、换行、有限调字号或允许时拆页；不自动缩到不可读 |
| 导出失败 | 保留 PPTX、构建报告和日志；PDF/PNG 字段如实为空，状态非 success |
| 局部编辑越界 | 构建/检查标 fail；回到基线，使用真实 shape ID 只改目标页 |

## 5. 交付前硬检查

- [ ] 可编辑 `{case_id}.pptx` 正文为真实文本框，页数/页序/角色/图注/备注完整。
- [ ] 真实 `{case_id}.pdf` 与逐页 PNG 已生成并目视检查关键页；非仅重命名或伪造预览。
- [ ] 数字、单位、方法名、图表编号和 quote 已对照原文；无取整、无占位图、无想象曲线。
- [ ] 使用给定模板，母版/版式/主题未改；字体嵌入实测，越界/裁切问题已处置。
- [ ] `deck_plan.json` 完整，两次规划哈希一致；差异（若有）未隐藏。
- [ ] `evidence_map.json` 覆盖每页，目标页 claim 一致，来源定位可复核。
- [ ] `export_check.json` 为实测结果；科学质量没有被机械检查冒充认证。
- [ ] 每个编辑/迭代轮次有 `page_diff.json`、版本源文件和含 rollback 的 `change_log.json`；非目标页未改（初次 generate 的 diff 标 not_applicable）。
- [ ] `result.json` 含原始 output_contract 全部字段、case_id、真实 artifacts、sources、uncertainty、version 和 reproducibility。
- [ ] 部分完成已说明限制；运行日志只记录真实执行。

## 6. 资源索引

- 契约：`references/outline_template.json`、`references/deck_plan_schema.json`、`references/evidence_map_schema.json`、`references/export_check_schema.json`、`references/change_log_schema.json`
- 方法：`references/template_handling.md`、`references/figure_insertion_guide.md`、`references/speaker_notes_guide.md`、`references/editing_and_versioning.md`
- 工具：`scripts/generator_template.py`、`scripts/check_deck.py`、`scripts/finalize_result.py`
- 使用与接口：`使用说明.md`、`最小调用示例.md`
