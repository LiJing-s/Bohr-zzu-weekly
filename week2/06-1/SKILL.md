---
name: paper-to-academic-ppt
description: 将真实论文、研究材料或既有演示稿生成或编辑为证据可追溯的学术汇报 PPT、幻灯片、演示文稿；适用于论文转 PPT、按指定母版/版式制作学术演示、edit/adapt 保留页修改、论文图表页级引用、speaker notes、可编辑 PPTX 与 PDF/PNG 渲染复核。不用于单纯论文精读问答、论文润色、审稿、单张科研绘图或没有演示交付物的普通学术写作。
---

# 论文转学术 PPT：主线、断言证据与可交付闭环

## 目标与硬约束

围绕论文实际贡献组织演示，而非按段落切分。必须交付贡献主线、页级主张、原文图表定位、独立讲解备注、模板版式和真实 PDF/PNG。技术通过不能替代科学审阅；缺证据、缺工件或未复核时保留诚实的 partial/failed，而不是删除问题。

先读 `references/scientific_evidence.md`。运行时先读实际 `/input/case.json`、`/input/task.md`、实际 `environment/resources.yaml`、论文/数据和模板；edit-adapt 另读起始 deck。文件名或领域标签不能提供科学事实。工作文件放 `/app/work`，交付放 `/app/output`，不得覆盖模板或起始 deck。

- 一页一个主张、至多 5 个页面要点；保留必要限定、限制和归属，不能为压缩数字而舍入或外推。
- `source_id` 用来源的绝对路径，`pdf_page` 用从 1 开始的实际 PDF 页序；跨文献不回退找引文。
- 新建页使用实际 master/layout/placeholder，标题正文可编辑，不能用全页截图规避模板。
- `check=pass` 必须有实际原文、数值单位、归属、图面核对；未看真实 PNG 不得记视觉通过。
- 原始 `output_contract` 的字段、固定字面量和类型必须保留；空字段、未知嵌套字段和占位符不能静默通过。
- 输入错误先修最早阶段；真实计划校验 `fail` 后不得生成。测试和示例不得进入实际科学结论。

## 时限与保底交付

```bash
export PAP_DEADLINE_EPOCH=$(( $(date +%s) + 780 ))
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
mkdir -p /app/work /app/output
```

保留 120 秒给最终封装。普通案例以不超过 40 次模型请求为目标；分页文本与模板结构只读一次并缓存。科学错误、模板错误、渲染失败要分开处理，不因命令调用失败重复整条流水线。

| 时间 | 必达结果 |
|---|---|
| 0–90 秒 | 输入、契约与渲染能力预检；**立即写首个 partial result** |
| 90–240 秒 | 分页来源、贡献主线与逐页证据方案；更新 partial |
| 240–450 秒 | 模板解析、完整计划、门禁与可编辑 PPTX |
| 450–660 秒 | 检查、真实 PDF/PNG、逐页科学和视觉复核 |
| 660–780 秒 | 最终契约与结果封装；有余量再做独立第二规划 |

渲染器未在预检发现时，立即读取资源清单并实际测试受支持的渲染命令，不要等到最后。若到时只能完成部分内容，优先保住完整核心证据链、真实 PPTX、PDF/PNG 和透明 limitations，再写清缺项。

## 阶段 0：输入盘点、契约预检与即时 checkpoint

```bash
python "$SKILL_DIR/scripts/preflight_runtime.py" \
  --resources /app/environment/resources.yaml --out /app/work/runtime_preflight.json
python "$SKILL_DIR/scripts/inspect_inputs.py" \
  --input-dir /input --work-dir /app/work
python "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output \
  --input-inventory /app/work/input_inventory.json \
  --status partial --failed-reason "Checkpoint before narrative generation"
```

`--resources` 只在实际文件存在时传入；脚本也会找约定位置。预检返回 `warn` 表示仍有缺少工具或渲染器，不是执行成功的证明。从 `/app/work/input_inventory.json` 的 `safe_case_id` 取名，不要拼接未清洗的原始 `case_id`。

立即解析任务模式、听众、时长、模板和起始 deck 的实际角色。页数写为：

```json
"slide_count_rule": {"mode":"exact 或 maximum 的实际一值","value":4,"title_closing_counted":true,"source_field":"实际 task/case 字段"}
```

`max_slides` 与 `slide_count_rule.value` 需一致。读取首次 `result.json.contract_compliance`：嵌套契约用 JSON Pointer 写入 `/app/work/contract_values.json`，例如 `/files/pptx_path`，不要假定输出合同永远是平铺字典。无法映射的必需字段在生成前解决；内容性备注只填实际值或明确“不适用”的理由。

## 阶段 1：分页提取与来源隔离

每份 PDF 单独运行并保存其实际报告路径：

```bash
python "$SKILL_DIR/scripts/extract_pdf.py" \
  --pdf /input/ACTUAL.pdf --out /app/work/paper_main --render --dpi 120
# 实际报告是 /app/work/paper_main/extraction_report.json
```

读全文尤其方法、结果、图注、结论、反对证据与限制；不仅读摘要。引文保留连续原句，必要时 `context` 补同页完整条件。原图裁剪须保留主张所需的图号、panel、坐标轴、单位、图例、误差含义和条件。公式图片保留原始编号，不把 OCR 结果冒充可编辑公式。数据表直接读真实单元格。

无文本层、OCR、加密 PDF、来源不完整和异常图注按 `references/scientific_evidence.md` 处理；OCR 缺工具、版本、区域图、bbox、实际区域复核时不能通过。

## 阶段 2：贡献主线与页面覆盖

按 `assets/outline_template.json` 写 `/app/work/outline.json`。研究问题、中心贡献、各叙事环节及限制都要有 `target_pages`，指向最终保留页面。论证顺序服务听众与核心贡献，不按论文段落顺序搬运。

最低科学覆盖是 question、method、result、conclusion、limitation，角色可为 background 辅助。页数很紧时允许合并，但要在 `coverage_notes` 中指定实际合并页、显示的限制/结论及不削弱原文强度的理由。宁可合并非核心背景，不能静默丢限制或把示意图当定量结果。

每生成或修改 outline 后，复制一份到 `/app/output/outline.json`；必要时以 `--outline` 传入 finalizer 更新 checkpoint。

## 阶段 3：页计划和证据粒度

按 `assets/deck_plan_schema.json` 写 `/app/work/deck_plan.json`。`schema_version=1.1`，`outline_path` 必须与接下来验证的 outline 一致。每页包括连续 `page_index`、page_kind/role、claim/title、真实 layout、bullets、sources、visuals、speaker_notes 和 origin。

每条 `sources` 至少包含：

```text
source_type, source_ref, source_id, pdf_page, quote,
attribution, supports, confidence, check
```

`supports` 是该来源实际支持的一个或多个**最终页面/表格/备注原句**，必须逐字匹配相应 `title`、`claim`、bullet、table cell/caption 或 notes 文本，不得写任意说明来充当断言。多来源分别负责自己的 `supports`；数字和单位必须能由该条 `source_ref + quote + context` 回查。confidence 只表示来源定位与表述一致性的审阅把握，不是科学结论概率。

图片必须绑定：实际 `path`、`source_id`、`pdf_page`、`source_image_sha256`、`source_ref`、`kind`、`evidence_nature`，并视原图填写 `panel`、`crop`、`caption`。`source_image_sha256` 直接对计划所引真实图片文件计算。图号要与声明页图注对应；同一图号不能同时代替另一文献/页/panel。`evidence_nature` 区分 measured、simulated、theoretical、schematic、prior-work。schematic 的 kind、nature 和 caption 必须一致并明示示意图，不能单独支撑实验结果页。

新建及显式 `speaker_notes` 更新页必须有 `transition/emphasis/question_answer`，不复述正文。**keep 页继承原 notes，包括合法空白；不得为满足统一模板而修改它。**需要补备注就改成 `update` 并列出 `speaker_notes`。

## 阶段 4：模板与 edit/adapt 原页完整性

```bash
python "$SKILL_DIR/scripts/inspect_template.py" \
  --pptx /input/ACTUAL_TEMPLATE.pptx --out /app/work/template_map.json
# edit 模式对起始 deck 另写 /app/work/starting_deck_map.json
```

详读 `references/template_handling.md`。多 master 时 layout 用实际 partname，不用重名 layout 名称猜选。记录占位符、主题颜色/字体、页脚与安全区；占位不足才增补文本框并记录偏差。

`slides` 表示完整最终页序。`keep/update/deleted_original_pages` 必须不重不漏覆盖原页全集：

- `keep`：不修改文本、备注、图形或关联部件。
- `update`：列出非空 `update_fields`，只改这些字段。
- `new`：从真实目标模板 layout 新建。
- 视觉/表格更新需明确 add/replace 及被替换形状；不可留下重叠旧图。

独立目标模板不同源时，先用真实 Office 应用模板、重新检查再将所得基准同时用作 starting_deck_path/template_path。不要直接搬运 slide XML。

## 阶段 5：校验、生成与结构检查

```bash
python "$SKILL_DIR/scripts/validate_plan.py" \
  --plan /app/work/deck_plan.json --outline /app/work/outline.json \
  --extraction-report /app/work/paper_main/extraction_report.json \
  --template-map /app/work/starting_deck_map.json \
  --out /app/work/plan_validation.json
python "$SKILL_DIR/scripts/generator_template.py" \
  --plan /app/work/deck_plan.json --validation /app/work/plan_validation.json \
  --output "/app/output/SAFE_CASE_ID.pptx" \
  --report /app/output/generation_report.json \
  --evidence-out /app/output/evidence_map.json
python "$SKILL_DIR/scripts/check_deck.py" \
  --pptx "/app/output/SAFE_CASE_ID.pptx" --plan /app/work/deck_plan.json \
  --evidence-map /app/output/evidence_map.json --out /app/output/deck_check.json
```

多 PDF 对每个 extraction report 重复传参；build 可省略 template-map，edit 必须传起始 deck map。修复所有 errors 和未核实科学警告。图片或图注修改会使旧证据/复核失效，需要重新验证、生成、检查和渲染。

生成器保留模板关系、写入真实 notes 和可编辑表格，让更新页与新建页使用同一套不重叠区域函数。keep 页比较 slide XML 及 notes/media/layout 关联部件，而不只看页标题。

## 阶段 6：真实导出与绑定当前产物的复核

先调用实际 renderer 产生一次 PDF/PNG：

```bash
python "$SKILL_DIR/scripts/render_export.py" \
  --pptx "/app/output/SAFE_CASE_ID.pptx" --output-dir /app/output \
  --case-id SAFE_CASE_ID --renderer auto --out /app/output/export_check.json
```

首次无 review 时为 warn 是正常中间态。Linux 优先 LibreOffice，Windows 可用 `--renderer powerpoint`。若资源清单提供其他渲染器，实际执行其命令并写 `render_provenance.json`，包含 renderer_name/version、command、source_pptx、source_pptx_sha256、pdf、pdf_sha256；然后以 `--inspect-only --pdf ACTUAL.pdf --provenance MANIFEST.json` 核验。旧 PDF 或不匹配哈希不能通过。渲染失败也必须产生结构化 fail report。

首次导出后生成绑定哈希、默认未复核的工作表：

```bash
python "$SKILL_DIR/scripts/prepare_review_template.py" \
  --export-check /app/output/export_check.json --plan /app/work/deck_plan.json \
  --deck-check /app/output/deck_check.json --out /app/work/visual_review.json
```

用实际图像查看器逐页查看全部 PNG，并回到来源核查各页科学主张、数值/单位/方法名、归属、图号/panel/crop、结论范围、限制、备注、遮挡和模板安全区。明确不存在某项时用 `review_note` 说明核查理由，不能跳过。

`visual_review` 只有在全部检查实际完成后才能 `status=pass`，并且必须填：

- `reviewed_pages` 为全部页；`pages` 每项七类 checks 均实际完成且为 pass。
- `narrative_review` 六类问题/贡献/方法/结果/结论/限制分别给出实际 `basis` 并 pass。
- `reviewer_record`、实际 reviewed_utc；`issues=[]` 表示没有遗留问题。
- 保留计划、PPTX、逐页 PNG 的原哈希，改变内容后必须重生成复核表。

保守 overflow/overlap 警告只有在真实 PNG
证明无问题后，才可在 `resolved_deck_warnings` 中逐字列出并关闭；来源、字体、过期复核、页数和契约警告不可借此豁免。

```bash
# 最终导出核验：plan 必须与复核哈希一致
python "$SKILL_DIR/scripts/render_export.py" \
  --pptx "/app/output/SAFE_CASE_ID.pptx" --output-dir /app/output \
  --case-id SAFE_CASE_ID --renderer auto --plan /app/work/deck_plan.json \
  --visual-review /app/work/visual_review.json --out /app/output/export_check.json
```

## 阶段 7：独立复现（后置可选）与最终契约

先复制到输出：`outline.json`、`deck_plan.json`、`plan_validation.json`。实际提供 `contract_values.json` 时一并使用；原始 contract 用 JSON Pointer 适配，路径字段必须真实存在。

只有在成品完整且时间有余量时，才从缓存源材料**独立**再规划一次 `/app/work/deck_plan_repeat.json`，不得复制第一计划声称重复执行。真实差异应保留，不能为满足一致性而覆盖第二计划。未完成则省略 repeat 参数，结果明确 `repeat_status=not-run`，这不自动否定已经完成的第一份演示。

```bash
python "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output \
  --input-inventory /app/work/input_inventory.json \
  --outline /app/output/outline.json --deck-plan /app/output/deck_plan.json \
  --plan-validation /app/output/plan_validation.json \
  --repeat-deck-plan /app/work/deck_plan_repeat.json \
  --contract-values /app/work/contract_values.json \
  --evidence-map /app/output/evidence_map.json \
  --deck-check /app/output/deck_check.json \
  --export-check /app/output/export_check.json \
  --generation-report /app/output/generation_report.json
```

文件不存在时省略对应可选参数，不能用空文件占位。最终至少交付 `{case_id}.pptx/.pdf`、全部逐页 PNG、outline/deck_plan/evidence_map、plan/deck/export/generation 检查、result.json。最终函数保留 Sources/uncertainty/change_log/reproducibility、原始契约及逐字段 provenance，并拒绝把“字段存在但为空”误报为 compliance pass。

## 异常与恢复

| 异常 | 处理与状态 |
|---|---|
| 图表不能直接提取、OCR、加密 PDF | 按真实页图和授权工具定位；记录范围、工具与 bbox。核心证据未读取则 partial/failed |
| 公式为图片 | 保留原始图片、编号和图注，实际视觉核对；不声称公式已可靠转文字 |
| 占位符不足 | 保留模板坐标/风格增补文本框，记录 deviation；必要时换合适 layout |
| 字体缺失/替换 | 用实际 font-discovery 工具选可嵌入字体，记录映射并重渲染；嵌入未验证不能 pass |
| 页数超限/信息过密 | 优先保留中心贡献、必要条件、主证据和限制；在 change_log 记录合并，不以小号字掩盖 |
| 模板与起始 deck 不同源 | 真实 Office 应用模板后重新盘点，不能假装无损编辑 |
| 渲染/复核失败 | 保存现有 PPTX 与 fail 报告，修复可行动问题；未解决则 partial/failed 并指出具体限制 |

## 资源与最小调用

`USAGE.md` 给依赖、版本与维护；`references/minimal_example.md` 给不依赖固定案例的接口。科学规则见 `references/scientific_evidence.md`，模板/编辑和备注规则分别见同目录相应指南。四份 JSON 接口位于 `assets/`。

- “把这篇 PDF 做成 12 页组会 PPT，保留 Fig. 3 并套模板”应触发。
- “基于这个起始 deck 只改结果页，其他页与备注不动”应触发。
- “只总结论文贡献，不需要幻灯片”不触发。
