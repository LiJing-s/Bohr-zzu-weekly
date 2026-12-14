---
name: paper-to-academic-ppt
description: 将真实论文、研究材料或既有演示稿生成或编辑为证据可追溯的学术汇报 PPT、幻灯片、演示文稿；适用于论文转 PPT、按指定母版/版式制作学术演示、edit/adapt 保留页修改、论文图表页级引用、speaker notes、可编辑 PPTX 与 PDF/PNG 渲染复核。不用于单纯论文精读问答、论文润色、审稿、单张科研绘图或没有演示交付物的普通学术写作。
---

# 论文转学术 PPT：主线、证据与模板闭环

## 目标与边界

把实际输入重组为可讲、可核验、可编辑的学术演示，而非按论文段落切块。六类交付缺一不可：贡献主线、页级结构、原始图表定位、独立讲解备注、模板约束、真实渲染。技术检查不能替代科学审阅；无法核验时降级并写明限制。

本 Skill 负责内容到版面的转换，不为论文补充新结论，不设计新的科研结果图，不改写数值以追求叙事效果。先读 `references/scientific_evidence.md`，再处理任何科学主张。

## 不可违反的契约

1. 读取实际的 `/input/case.json`、`/input/task.md`、`environment/resources.yaml`、论文/数据/模板及编辑模式的起始 deck。文件名字和领域标签只用于定位，不能提供科学事实。
2. `case_id`、任务模式、听众、时长、页数、原始 `output_contract` 以实际文件为准。不要假定键名、路径或固定输出类型；有冲突时读清语义并记录解决方案。
3. 工作缓存放 `/app/work`，最终交付放 `/app/output`。提交 Skill 的文本资源中不得保存案例答案或运行二进制；运行时则必须生成 `{case_id}.pptx`、同名 PDF、逐页 PNG 和结构化 JSON。
4. 各原始来源使用绝对路径作 `source_id`，页码是实际 PDF 页序而非印刷页码。跨文献不得共享页码回退。数字、单位、方法名和限定条件不得凭常识补齐。
5. 一页一个页级主张。标题是短主张，正文每页至多 5 个可讲要点；一页可有多个来源，但每个来源都必须有该来源实际支持的 `checked_text`。
6. 新建页使用给定模板的真实 master/layout/placeholder。不能用统一空白页、全页截图或伪造母版规避模板。PPTX 中标题与正文必须是可编辑文本；PDF/PNG 只是预览。
7. `deck_plan.json` 未通过 `validate_plan.py` 的错误检查不得生成；校验报告哈希必须对应当前计划。失败回到最早可恢复阶段，不整份重做。
8. 未真实导出的文件不得登记为已导出；未逐页查看 PNG 不得登记视觉通过；未经来源复核的条目不得设为 `check=pass`。
9. 最终 `result.json` 必须含 `case_id`、真实 `status`、`sources`、`uncertainty`、`change_log`、`reproducibility`，且保留 case.json `output_contract` 的全部原始字段；不能因通用封装丢失或猜填字段。

## 预算与可恢复性

开始时设置共享 deadline，给最终封装预留至少 120 秒：

```bash
export PAP_DEADLINE_EPOCH=$(( $(date +%s) + 780 ))
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
mkdir -p /app/work /app/output
```

脚本会对子进程取阶段超时与共享剩余时间的较小值。工具首选 `resources.yaml` 声明的实现；仅当其缺失时使用 `shutil.which` 能发现的同名工具。不得虚构工具或版本。

建议按下列检查点推进，而不是在模型请求中反复读同一论文：

| 检查点 | 完成目标 | 恢复点 |
|---|---|---|
| 0–2 分钟 | 输入契约与真实文件盘点 | 补读契约，不写科学内容 |
| 2–5 分钟 | 分页文本、页面图、模板结构缓存 | 只重做失败的解析页/文件 |
| 5–7 分钟 | 主线与首次 partial `result.json` | 从分页证据修正主线 |
| 7–10 分钟 | 页计划、模板映射、校验、PPTX | 修复最早失败的计划字段 |
| 10–12 分钟 | PDF/PNG、逐页科学与视觉复核 | 局部修页并重新渲染 |
| 12–13 分钟 | 契约审计、复现记录、最终封装 | 保留已验证工件，更新 JSON |

大纲形成后立即保存一次诚实的部分结果。此命令预期会列出尚未完成的工件，`--status partial` 只用于检查点：

```bash
python "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output \
  --input-inventory /app/work/input_inventory.json \
  --outline /app/work/outline.json --status partial \
  --failed-reason "Checkpoint: narrative complete; deck and rendering pending"
```

后续一次性原子更新最终 `result.json`，不要留下多份相互矛盾的 result。

## 八阶段流水线

### 阶段 0：识别输入并保留原契约

```bash
python "$SKILL_DIR/scripts/inspect_inputs.py" \
  --input-dir /input --work-dir /app/work \
  --resources /app/work/environment/resources.yaml
```

`--resources` 仅在对应文件存在时传入；也检查 `/app/environment/resources.yaml`。从实际盘点结果设置安全文件名：`export CASE_ID=$(python -c "import json; print(json.load(open('/app/work/input_inventory.json', encoding='utf-8'))['safe_case_id'])")`。脚本给路径和约束提示，但这些提示不替代 `case.json` 与 `task.md`。逐项解析：

- `build-from-scratch` 或 `edit-adapt`；
- 目标模板、起始 deck、论文、补充材料和数据文件；
- 页数是精确值还是上限，标题/结束页是否计入；
- 输出字段的键、值类型、路径格式和附加限制。

对未解析的 PPTX 实际运行模板检查；不可凭 `template`/`deck` 文件名分工。将所有输入哈希保留在 `input_inventory.json` 的 sources 中。

### 阶段 1：分页提取论文与图表

对每个 PDF 单独执行一次：

```bash
python "$SKILL_DIR/scripts/extract_pdf.py" \
  --pdf /input/ACTUAL_PAPER.pdf --out /app/work/paper_main \
  --render --dpi 120
```

读取全部正文、图注、表注、结论和限制，使用 `text_pages/page_0001.txt` 的实际行与 `page_images` 对应页图。长文先按章节定位，但仍须检查与主结论、反对证据和限制相关的全部页面；不要只读摘要。

- 记录每个来源的页码与精确连续引文；引文可规范空白，不能拼接两段不连续文字。
- "Fig. 2" 与 "Figure 2" 等写法按原文保留为统一 `source_ref`，先查实际图注再查正文交叉引用。
- 图表裁剪必须保留坐标轴、单位、图例、误差含义及理解主张所需的条件。完整页图只是缓存，通常不能直接当幻灯片图。
- 图片公式保留为图片并引用原始编号；不把 OCR 数学式当作已验证的可编辑公式。
- 数据表直接读取真实单元格，不从图内猜测精确值。

无文本层、OCR 补取、PDF 加密、表格与公式异常按 `references/scientific_evidence.md` 的审计字段执行。OCR 引文没有工具、版本、图像、bbox 与区域视觉复核记录时不能通过计划校验。

### 阶段 2：形成贡献主线

以 `assets/outline_template.json` 为结构生成 `/app/work/outline.json` 并复制到 `/app/output/outline.json`。主线回答：

1. 论文自己提出的问题或缺口是什么？
2. 作者用什么方法回答，关键条件是什么？
3. 哪些本文结果直接支撑核心贡献，证据强弱与适用范围如何？
4. 哪些限制、负结果或替代解释必须随结论出现？

按听众与时长安排因果顺序，不按摘要—引言—方法逐段压缩。相关工作只提供问题背景，不能把他人的性能写成作者贡献。把支撑细节留在备注或删去，而非用更多页面装下全文。

退出条件：研究问题、中心贡献、至少三条叙事环节、限制与不确定性均有来源；删减不影响原始结论强度。

### 阶段 3：生成页级计划并固定证据

依照 `assets/deck_plan_schema.json` 写 `/app/work/deck_plan.json`。每页必须有：

- 连续 `page_index`、`page_kind`、`role`、`claim`、短标题和实际模板 layout；
- 至多 5 个要点，或为标题页保留空要点；
- `visuals` 的真实路径、图像类型、原始编号与必要 crop；
- `speaker_notes.transition`、`emphasis`、`question_answer`，彼此独立且不等于页面复述；
- 至少一个 `sources` 条目。

每个来源必须含：

```text
source_type, source_ref, source_id, pdf_page, quote,
attribution, checked_text, confidence, check
```

`checked_text` 写该条证据实际支撑的页面断言，供数字与单位边界核对；`context` 提供 claim 所需而 quote 未覆盖的连续原文条件。confidence 表示来源定位与表述一致性的把握，不是结果可重复概率。只有完成原文、图面、归属和数值核对后才能写 `check=pass`。

标题页也引用论文题名/研究问题；结束页引用作者自己的结论或限制，不能出现“Thank you”之外的新科学主张。示意图 `kind=schematic`，caption 必须明示“示意图/schematic”。编辑模式还要遵循阶段 4 的全原页集合约束。

页数超限时按“中心贡献 > 必要条件 > 主要证据 > 限制 > 背景细节”合并或删减，并在 `change_log` 写删了什么、为何不影响主张强度。

### 阶段 4：解析模板并定义编辑操作

```bash
python "$SKILL_DIR/scripts/inspect_template.py" \
  --pptx /input/ACTUAL_TEMPLATE.pptx --out /app/work/template_map.json
# edit-adapt：对真实起始 deck 也生成 /app/work/starting_deck_map.json
```

详读 `references/template_handling.md`。layout 选择优先用 `template_map.json` 的 `partname`，因为多 master 下名称可能重复。记录可用占位符 idx、主题字体/颜色、页脚与安全区域；只有占位不足才增补文本框并登记。

编辑模式的 `slides` 是完整的最终页序列，每项 `origin` 为：

- `keep`：提供 `original_page`；不改标题、要点、备注、图片或关联部件。
- `update`：提供 `original_page` 与非空 `update_fields`，只修改列出字段。
- `new`：从目标模板指定 layout 创建。
- 删除页明确写入 `deleted_original_pages`。

`keep/update/deleted` 必须是原页全集的不重不漏划分。更新视觉或表格必须明确 `visual_mode`/`table_mode` 为 add 或 replace，并列出被替换 shape 名称；否则生成器会拒绝，避免旧图与新图叠加。

无损编辑脚本要求起始 deck 已含目标模板布局。若独立模板与起始 deck 不同，先用真实 Office 的模板应用流程生成新基准，重新检查 master/layout、保留页和备注，再将该基准同时作为 `starting_deck_path` 与 `template_path`。不能简单复制 slide XML，因为 notes/media/layout/theme 的关系会丢失。

### 阶段 5：通过门禁后生成可编辑 PPTX

```bash
python "$SKILL_DIR/scripts/validate_plan.py" \
  --plan /app/work/deck_plan.json \
  --extraction-report /app/work/paper_main/extraction_report.json \
  --template-map /app/work/starting_deck_map.json \
  --out /app/work/plan_validation.json
```

build 模式可省略 `--template-map`；edit 必须传入起始 deck map。多 PDF 给每个 extraction report 重复传入 `--extraction-report`。修复全部 `errors`；能实现 `success` 前还需解决全部 warnings。

```bash
python "$SKILL_DIR/scripts/generator_template.py" \
  --plan /app/work/deck_plan.json \
  --validation /app/work/plan_validation.json \
  --output "/app/output/${CASE_ID}.pptx" \
  --report /app/output/generation_report.json \
  --evidence-out /app/output/evidence_map.json
```

`$CASE_ID` 取实际安全文件名，不能用未清洗的原始字符串拼接路径。生成器保留模板关系，图片真实插入，表格为 Office 表格，备注写 notes part；源页脚由原始编号和 PDF 页码组成。edit 会保留未修改页，而不是从文本重建全部 deck。

退出条件：PPTX 可重新打开，最终页数符合精确值/上限，每页有证据与备注，无未说明偏差。

### 阶段 6：结构检查、真实导出与逐页复核

```bash
python "$SKILL_DIR/scripts/check_deck.py" \
  --pptx "/app/output/${CASE_ID}.pptx" --plan /app/work/deck_plan.json \
  --evidence-map /app/output/evidence_map.json \
  --out /app/output/deck_check.json
```

先修正全部 fail 和可行动 warning。keep 页同时比较 slide XML 与 notes/media/layout 相关部件哈希，不只是看标题相同。文本溢出是保守启发式；无论是否报警都必须看真实图像。

评测环境通常可直接执行：

```bash
python "$SKILL_DIR/scripts/render_export.py" \
  --pptx "/app/output/${CASE_ID}.pptx" --output-dir /app/output \
  --case-id "$CASE_ID" --renderer auto --dpi 120 \
  --out /app/output/export_check.json
```

若 `resources.yaml` 提供其他 office-renderer，按其真实命令导出，同时写 `/app/work/render_provenance.json`，字段为 `renderer_name`、`renderer_version`、`command`、`source_pptx`、`source_pptx_sha256`、`pdf`、`pdf_sha256`；哈希必须从本次真实源文件与导出件计算，路径必须与实际检查对象一致。然后执行 `--inspect-only --pdf ... --provenance /app/work/render_provenance.json`。缺清单或哈希不一致会失败，不能拿旧 PDF 通过检查。清单中的 command 只记录实际渲染命令，不包含账号或 token。Windows 本地可用 `--renderer powerpoint`，Linux 优先 LibreOffice。

逐页查看所有 PNG，检查：科学主张与图面一致、裁图保留必要坐标和图例、无溢出/遮挡/异常替换、下标和公式未坏、模板页脚未被覆盖、备注中的强调与页面能对应。将实际检查写入 `/app/work/visual_review.json`：

```json
{"status":"pass","reviewed_pages":[1,2,3],"issues":[]}
```

页码列表替换为全部实际页。若有问题，status 为 warn/fail、逐项记录，修复后重跑 check/render；不要手工把检查报告改成 pass。最终用带 `--visual-review /app/work/visual_review.json` 的 `render_export.py` 重新生成 `export_check.json`。

### 阶段 7：证据复核与可重复性

自动化核对之后，再做两次内容审阅：

1. 从每张页面回到原文：主张、数字、单位、实验条件、图号、归属、限制一致；方法名没有被泛化。
2. 从论文核心贡献回到页面：必要证据没有因页数删减而丢失，主讲顺序不依赖未出现的信息。

`evidence_map.json` 每条至少包含 `page_index`、`claim`、`role`、`source_type`、`source_ref`、`quote`、`confidence`、`check`。map 可每页多条，但必须与 plan 的 claim/source/quote/attribution 精确一致。

冻结计划前从缓存材料独立再做一次规划，保存真实第二个 `deck_plan_repeat.json`；不能复制第一计划冒充独立复跑。剩余时间不足则不再另起规划，保留 `repeat_status=not-run`。脚本只对本次实际提供的两文件计算关键字段哈希与逐字段 diff。平台重复运行间也可比较本结果中的稳定哈希。

`result.json` 的任务成功状态与复现验证状态分开：单次哈希不是复现证明，复现未完成不伪造 true。

### 阶段 8：契约审计与最终交付

把最终版本复制到输出：

```bash
cp /app/work/outline.json /app/output/outline.json
cp /app/work/deck_plan.json /app/output/deck_plan.json
cp /app/work/plan_validation.json /app/output/plan_validation.json
```

若实际 output_contract 需要专用字段值，写 `/app/work/contract_values.json`，只含原始字段键和根据真实交付确定的值，并用 `--contract-values` 传入。未知键、类型变化、未替换占位符会使 `contract_compliance=fail` 并降级。

```bash
python "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output \
  --input-inventory /app/work/input_inventory.json \
  --outline /app/output/outline.json \
  --deck-plan /app/output/deck_plan.json \
  --plan-validation /app/output/plan_validation.json \
  --repeat-deck-plan /app/work/deck_plan_repeat.json \
  --evidence-map /app/output/evidence_map.json \
  --deck-check /app/output/deck_check.json \
  --export-check /app/output/export_check.json \
  --generation-report /app/output/generation_report.json
```

没有真实 repeat plan 时省略该参数；有专用契约映射时追加 `--contract-values /app/work/contract_values.json`。最终至少交付：

- `{case_id}.pptx`、`.pdf`、全部逐页 PNG；
- `outline.json`、`deck_plan.json`、`plan_validation.json`；
- `evidence_map.json`、`deck_check.json`、`export_check.json`；
- `generation_report.json`、`result.json`。

`success` 需要所有科学与渲染前置条件通过。异常未消除、材料不完整或复现未完成均需如实记录；其中复现状态单独表示，不混淆已完成演示与未做的复现实验。

## 异常恢复

| 异常 | 必须采取的动作 | 状态规则 |
|---|---|---|
| 图/表无法直接提取 | 用真实页图定位，OCR 图注；保留原编号、bbox 与“图像件”说明 | OCR 审计不足时不能 pass |
| 公式为图片 | 保留图片和原始编号，不强行重排文字 | 公式区域需视觉核对 |
| PDF 加密/不可解析 | 尝试允许的渲染+OCR；记录工具错误和已读范围 | 核心来源未读则 partial/failed |
| 占位符不足 | 用模板坐标增补真实文本框/图片，记录偏差 | 偏差进入 change_log/uncertainty |
| 字体缺失/替换 | 用 font-discovery 选可嵌入替代，记录字体映射；重新导出 | 未验证嵌入不能渲染 pass |
| 页数超限 | 中心贡献优先合并/裁剪，记录被删内容 | 不得删除必要限制或改变结论强度 |
| 文本框溢出 | 先压缩语言、换行或换 layout，再有限调字号；不小于预设可读阈值 | 不以 auto-fit 极小字体掩盖 |
| 独立目标模板与起始 deck 不同 | 用真实 Office 应用后重新盘点，再执行无损编辑 | 不虚构保留/模板合规 |
| 导出或视觉复核失败 | 回到 earliest recoverable stage；保留现有 PPTX 与证据 | partial/failed 并写清缺项 |

## 资源导航与最小调用

- 科学主张、数字、OCR 与归属规则：`references/scientific_evidence.md`
- 模板、占位符与编辑适配：`references/template_handling.md`
- 讲解备注：`references/speaker_notes_guide.md`
- 使用、依赖、版本、维护与本地命令：`USAGE.md`
- 明确标注的最小输入/输出接口：`references/minimal_example.md`
- JSON 契约：`assets/outline_template.json`、`assets/deck_plan_schema.json`、`assets/evidence_map_schema.json`、`assets/export_check_schema.json`

三邻域触发测试：
- “把这篇 PDF 做成 12 页组会 PPT，保留 Fig. 3 并套模板”触发。
- “基于这个起始 deck 只改结果页，其他页和版式不动”触发。
- “只总结这篇论文的贡献，不需要幻灯片”不触发，按普通论文问答处理。
