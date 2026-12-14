---
name: academic-presentation-organizer
description: 学术汇报内容组织、生成或编辑证据可追溯的学术汇报、幻灯片、演示文稿、论文转 PPT、组会、答辩与评审材料；按报告目标、听众、时长、页数和模板重排内容，绑定图表/公式证据，撰写讲解备注并准备问答。也用于 adapt/edit an existing research deck, evidence-based slide planning, speaker notes, rehearsal, and editable PPTX rendering. 不用于无原始研究的论文代写、单纯语言润色、科研绘图素材生产或与学术汇报无关的一般办公排版。
---

# 学术汇报内容组织：从证据到可讲页面

## 目标与边界

把**实际提供的**论文、研究材料、模板和起始 deck 组织成可编辑、可渲染、可复核的汇报。核心交付不是论文摘要，而是目标—听众—叙事—页级主张—证据—备注—问答的闭环。

不要按文件名、标题或领域标签猜科学内容。不要提交或复用预制答案。不要虚构数据、文献、图表、运行状态或渲染结果。既有幻灯片、论文图和公式中的内容仍是原材料，不因改换版式而自动成为本研究的新证据。

## 运行时路径与资源解析

评测时通常使用 `/input/case.json`、`/input/task.md`、`/app/work`、`/app/output`，本 Skill 位于 `/skills/weekly-skill`。其他环境使用用户给出的等价路径；以下命令把 Skill 实际安装目录记为 `SKILL_DIR`，不要依赖当前工作目录定位脚本。

先读 `case.json`、`task.md` 和 `environment/resources.yaml`（若存在），确认实际工具、输入文件、`output_contract`、模板与起始 deck。若任务说明与默认流程不同，以更具体的任务说明为准，同时保留下述诚实性与证据约束。

## 时间与增量交付

以 900 秒为上限时，预留最后 60—90 秒用于检查与 finalize。建议材料解析不超过 180 秒、目标/听众/主线与两次语义规划不超过 300 秒、生成不超过 150 秒、真实渲染不超过 180 秒，其余时间用于逐页复核与修正。实际工具更快时提前进入下一阶段，不为凑流程消耗预算。

每完成一组关键 JSON、PPTX 或渲染件，就运行一次文末 `finalize_case.py` 同步诚实的 `partial` 结果与 artifacts；不要等到最后才首次写结果。只渲染文本为空、乱码或包含关键图表/公式的 PDF 页面，避免重复抽取与全文档无差别渲染。

在开始前尽快运行：

```bash
python "$SKILL_DIR/scripts/prepare_case.py" \
  --case /input/case.json --input-root /input \
  --work /app/work --output /app/output
```

该命令只清点、哈希并抽取实际材料，创建诚实的 `partial` 结果骨架；不会生成科学结论。之后根据 `work/source_manifest.json` 读取对应文本和原文件。图像页、公式页和关键图表页必须结合真实渲染图检查，不能仅读文本抽取结果。

## 阶段门控流水线

### 阶段 0：冻结输入契约

读取并保存 `work/input_contract.json`，至少包括：`case_id`、任务类型（create/edit/adapt）、汇报类型、目标、听众、时长、页数上限、模板路径、起始 deck、`output_contract` 原值及实际输入文件清单。路径必须来自 `case.json`、目录清点或任务说明，不能凭常见文件名猜测。

- `output_contract` 的字段必须原样保留；`result.json` 顶层也必须出现这些字段。
- edit/adapt 必须有真实起始 deck。保留未指定页面，只修改目标页，并逐页记录变更。
- 缺失可选信息时记录到 `work/uncertainty.json`（一个 JSON 数组）并采用最保守的可见约束；缺失会改变任务对象的关键信息才询问用户。固定评测中不要因非关键缺失停滞。

**退出条件**：输入清单、输出字段和文件可读性已记录；缺失项已进入不确定性列表。

### 阶段 1：建立可定位的源材料层

`prepare_case.py` 默认用 PyMuPDF 按 PDF 页抽取文本并写 `work/source_index.jsonl`，同时读取 PPTX/POTX 的逐页文本、备注和 shape ID，以及 XLSX 的逐表数据。需要检查某个 PDF 来源的版面时，只渲染该来源：

```bash
python "$SKILL_DIR/scripts/prepare_case.py" \
  --case /input/case.json --input-root /input \
  --work /app/work --output /app/output --render-source "实际source_id"
```

只有确需检查整份短 PDF 时才用 `--render-pdfs`。OCR/视觉证据的 `source_locator` 必须记录 `page_image_sha256` 和必要的 `bbox`，并与 source index 中真实页面图像哈希一致。

规则：

1. 读完整论文/材料，而非只读摘要；关键结论至少核对上下文、图注或表注。
2. 对每条证据记录 `source_id`、原始路径、PDF 页码、文本行号、原始图表/公式编号和精确引文。页码是 PDF 物理页，不猜印刷页码。
3. 文本为空、乱码或公式符号丢失时，按 `resources.yaml` 使用 pdf-render-tool/OCR；OCR 文本须标为 OCR，并与页面图像核对。
4. 图表使用原编号和原图注；示意图不得当实验结果，他人工作不得当本研究结果。
5. 数据表直接读实际单元格；图片中取不出数时写“位图无法取数”，不补造数值。

**退出条件**：每个候选主张都能定位到实际来源；不可解析内容已标记，而非用常识补齐。

### 阶段 2：定义可检查的报告目标

使用 `references/goal_template.json` 写 `work/goal.json`。目标必须描述听众在报告后应理解、认可或决定什么，并给出可观察的完成信号。组会通常聚焦方法与进度，答辩聚焦创新与边界，评审聚焦结论与证据强度；实际材料另有要求时服从实际要求。

时长预算包含过渡与必要停顿，不把页数等同于分钟数。预留问答时间；每页 `duration_seconds` 可执行，合计不超过允许讲述时长。

### 阶段 3：形成听众画像

按 `references/audience_profile_schema.json` 写 `work/audience_profile.json`，明确先验知识、关注点、可能质疑、术语解释范围、背景比例和证据深度。先验知识只能来自输入或明确标为假设，不能把假设写成听众事实。

### 阶段 4：提取研究主线

按 `references/outline_template.json` 写 `work/outline.json`：研究问题、缺口、方法、关键结果、限制、结论及各自证据定位。区分作者结论、自己的组织性概括和仍不确定的内容。负面结果和关键限制不得因叙事流畅而删除。

阶段 2—4 未形成文件时，不得直接拼贴论文段落生成幻灯片。

### 阶段 5：规划叙事和取舍

阅读 `references/narrative_guide.md`，写两份规划结果：

- `work/deck_plan.run1.json`：第一次完整页级规划；
- `work/deck_plan.run2.json`：在相同冻结目标、听众、主线和规则下重新生成的规划。

两份均须符合 `references/deck_plan_schema.json`。每页有且只有一个主张；标题为结论式短主张；正文最多 5 个可讲短语。主骨架通常为问题→方法→结果→限制/结论，但顺序由听众和报告目标决定，不照搬论文目录。标题页、目录页也计入页数上限。

`selection_log` 必须记录“主页面 / 问答备用页 / 省略”的取舍及理由，尤其是重要但移至备用页的对照、机制细节和限制。不得为凑页数增加无证据页面。

运行可复核比较：

```bash
python "$SKILL_DIR/scripts/reproducibility.py" \
  --first /app/work/deck_plan.run1.json \
  --second /app/work/deck_plan.run2.json \
  --method in-session-replan \
  --output /app/work/reproducibility.json
```

`in-session-replan` 只表示同一会话的两次规划，不冒充独立 Agent 重启。若两次目标、听众、页序、主张或证据定位不同，先依据目标、听众和证据解决差异，再固定最终 `work/deck_plan.json`，保留 diff。备注措辞和布局细节的非阻断差异保留在完整 diff 中，但仍须实际检查。只有实际做过独立重启时才使用 `independent-agent-restart`。

**退出条件**：目标、听众、页序、主张、证据定位、时长和取舍字段完整；页数不超限；每页证据 ID 可在证据映射中解析；差异已处理。最终 `deck_plan.json` 的语义哈希必须与报告中两次规划一致；若后续改页，重新执行两次规划比较，不能沿用旧报告。

### 阶段 6：逐页压缩并绑定证据

写 `work/evidence_map.json`，使用 `references/evidence_map_schema.json`。除规定字段外，每条增加稳定 `evidence_id` 和结构化 `source_locator`。页面 bullets 通过 `evidence_ids` 指向这些记录。

- `quote` 是支持该主张的短而充分的原文，不是主题相近的句子；数字、单位、样本量、条件和否定词必须在支持范围内。
- `evidence_strength`：`strong` 表示源材料直接报告且有相应数据/对照；`medium` 表示直接但范围受限或证据间接；`weak` 表示推测、初步观察或来源不足。它不是对论文质量的总体评分。
- `confidence` 表示本次定位与抽取的可信程度，不用于抬高证据强度。
- 结论限定词随原文保留；相关不写成因果，体外/动物/模拟结果不写成人体或实际应用已验证。
- 一页有多个支撑来源时拆成多条记录；不要把一条引文用于整页所有不同主张。

### 阶段 7：生成页面、备注和问答

阅读 `references/template_handling.md` 与 `references/speaker_notes_guide.md`。先检查真实 master/layout/占位符，再运行：

```bash
python "$SKILL_DIR/scripts/generator_template.py" \
  --case /input/case.json --plan /app/work/deck_plan.json \
  --evidence /app/work/evidence_map.json \
  --output "/app/output/CASE_ID.pptx" \
  --template "实际模板.pptx" --asset-root /app/work
```

edit/adapt 改用 `--start-deck "实际起始deck.pptx"`。plan 必须显式列出每张原始页的 `keep/update/delete` 及原始 `source_slide_index`，新页用 `new`；最终非删除页的 `page_index` 从 1 连续排列。脚本按原始 slide ID 执行更新、删除、插入与最终重排，避免页码位移。`keep` 页必须原样保留，不为补三段备注或来源条而修改；其 plan 记录实际主张和原材料定位，检查器仍要求证据映射与视觉/来源复核。`update` 默认清理目标页旧内容，只保留主标题/正文占位符、模板页脚及 `preserve_shape_names` 明确列出的对象；不要重建整套 deck 导致未改页丢失。若生成脚本不支持某个复杂母版特性，使用可用的 Office 工具直接编辑该模板，但仍须保留页级计划、实际变更记录和可核验的 generation log。

每页备注由 `transition + emphasis + backup_evidence` 构成：过渡说明为何进入下一页，强调点解释如何讲，补充证据供追问时使用；不得简单重复标题和 bullets。

按 `references/qa_prep_schema.json` 写 `work/qa_prep.json`，至少覆盖机制、数据、对照、局限四类追问；每条以 `evidence_ids` 绑定支持记录，`answer_points` 必须能回到源材料，`cite_page` 与 `backup_page` 指向真实页码。没有依据时明确回答“源材料未报告”，不现场编造。

生成前和生成后均把目标、听众、主线、最终 plan、证据映射、问答准备复制到 `/app/output` 的同名 JSON；它们是交付件，不只留在 work。

### 阶段 8：真实导出与逐页校验

优先生成期间尽早保存可编辑 PPTX。随后运行：

```bash
python "$SKILL_DIR/scripts/render_deck.py" \
  --deck "/app/output/CASE_ID.pptx" --output-dir /app/output \
  --manifest /app/output/render_manifest.json

python "$SKILL_DIR/scripts/check_deck.py" \
  --case /input/case.json --plan /app/work/deck_plan.json \
  --evidence /app/work/evidence_map.json --qa /app/work/qa_prep.json \
  --source-index /app/work/source_index.jsonl \
  --deck "/app/output/CASE_ID.pptx" \
  --pdf "/app/output/CASE_ID.pdf" --png-dir "/app/output/CASE_ID_pages" \
  --render-manifest /app/output/render_manifest.json \
  --output /app/output/export_check.json
```

渲染器不可用时，可用 `resources.yaml` 指定的 office-renderer 产生同名 PDF 和逐页 PNG，再运行检查。PDF/PNG 必须来自本次 PPTX 的真实渲染，不能根据文本自行绘制替代图。

自动检查后，实际查看每页 PNG（可先看 contact sheet，再放大问题页），检查溢出、遮挡、乱码、图注可读性、公式、图像分辨率、母版与页脚。随后完成两项独立复核：

1. 在 `export_check.json` 的 `agent_visual_review` 填 `status`、`pages_inspected`（必须覆盖所有页）、`issues`、`fixes`。只有实际查看且问题已解决才填 `pass`。
2. 逐条对照实际来源检查标题、bullets、数字、单位、图表编号、限定词、备注新增事实和 QA 回答；在 `agent_source_review` 填 `status`、全部 `evidence_ids_checked`、`qa_records_checked`（0 起始的 QA 数组索引）、`issues`。只有全部覆盖且无未解决问题才填 `pass`。

两项复核后**再次运行同一 `check_deck.py` 命令**。检查器只在 deck、evidence、QA、source index 以及整组 PDF/PNG 哈希不变时继承审核，并清除已完成的 pending 状态；任何后续修改都会使相应审核失效。未查看时保持 `pending`，不能写 pass。最后确认 `technical_status=pass`、`scientific_content_status=reviewed`，再进入 finalize。

### 阶段 9：冻结交付与结果

只有技术检查通过、视觉检查完成、关键证据核对完成且所有契约字段可解析时，才可设 `status=success`。否则设 `partial` 并写明缺失与影响；完全无法生成主要交付物时设 `failed`。

```bash
python "$SKILL_DIR/scripts/finalize_case.py" \
  --case /input/case.json --work /app/work --output /app/output \
  --reproducibility /app/work/reproducibility.json
```

`result.json` 必须包含 `case_id`、`status`、`output_contract` 原值及其全部顶层字段、`artifacts`、`sources`、`goal`、`audience`、`outline`、`deck_plan`、`evidence_map`、`qa_prep`、`export_check`、`uncertainty`、`change_log`、`reproducibility`。`artifacts` 只列真实存在的文件并含大小和 SHA-256。不要在 `result.json` 中写未获得的评分、白板对比或虚构的独立复现结论。

## 异常处置

| 异常 | 必须采取的动作 |
|---|---|
| 论文缺图 | 保留原编号引用，标“图像件缺失”；不放假图或无依据占位框。 |
| 图像分辨率不足 | 使用原始比例并标“分辨率不足”；不重绘数据、不强行放大掩盖。 |
| 公式/符号丢失 | 从真实页面裁取公式为图片，保留编号；不凭印象重排。 |
| PDF 加密或抽取失败 | 尝试实际渲染与 OCR；仍失败则标来源不可读、影响范围及 partial。 |
| 模板与内容冲突 | 优先模板规则，压缩短语或移入备用页；记录取舍，不绕开母版新建空白风格。 |
| 字体缺失 | 按 font-discovery 选已安装、支持相应文字且可嵌入的替代字体；记录原字体、替代字体与导出结果。 |
| 页数/时长超限 | 优先保留主结论、关键证据与限制；其余转问答或省略，并写 selection_log。 |
| 文本框溢出 | 先缩短和换行，再在模板允许范围内调整字号；不靠裁切或缩到不可读。 |
| 导出失败 | 保留 PPTX 与所有规划文件，记录真实错误；PDF/PNG 字段留空并设 partial。 |
| 超时 | 立即保存已完成的 goal/audience/outline/plan/evidence/qa、PPTX 和 partial result；之后只做可完成的增量修正。 |

## 资源导航

- 输入/输出字段与 schema：`references/`。
- 叙事、备注和模板规则：仅在实际对应阶段读取相应指南。
- 可复用叙事配置：`assets/narrative_patterns.json`，不是固定答案。
- 使用、依赖、最小示例和维护：`references/usage.md`、`references/minimal_example.md`、`references/maintenance.md`。
- 提交前结构与合成小样自检：`python "$SKILL_DIR/scripts/self_check.py" --skill-dir "$SKILL_DIR"`。该测试不含正式案例，不能证明正式案例科学质量。

最终回复给用户时，指出可编辑 deck、PDF、预览和 `result.json`，用一句话说明实际状态与仍存在的限制；不要把中间缓存当成交付件。
