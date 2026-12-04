---
name: traceable-literature-translation
description: "将真实科研论文或指定文献区间翻译成目标语言，并需要术语锁定、长文分段续译、段落级双语对照、原文证据回链以及数字/公式/引用核验时使用；适用于 PDF、文本及其图表题注。不用于脱离原文的摘要改写、无来源的一般写作或预制正式案例答案。"
---

# 可回链的科研文献翻译

## 目标与边界

按实际题意输出完整、可编辑、逐段可回链的双语翻译。优先保证术语一致、范围完整、否定与限定准确、数字单位/公式/引用不丢失，而不是只追求通顺或提供大意。

实际 `/input/task.md`、`/input/case.json` 和原始材料是事实依据。先读取它们，再确定源语言、目标语言、材料范围、用户词表、`case_id` 和原始 `output_contract`。不得根据领域标签补造内容，不得把本 Skill 的最小示例当作正式案例。

## 必需资源

- 详细方法、字段和异常处理：[references/method.md](references/method.md)
- 最小接口示例（非正式案例）：[references/minimal-example.md](references/minimal-example.md)
- 源文提取：`scripts/prepare_source.py`
- 逻辑段构建：`scripts/build_segments.py`
- 翻译检查与双语产物：`scripts/check_translation.py`
- 输出契约装配：`scripts/assemble_result.py`
- 动态输出契约检查：`scripts/check_result.py`

脚本仅需 Python 3.10+ 标准库；PDF 提取需要 `pdftotext`。文字层缺失时使用平台渲染/OCR 工具。完整依赖和安装说明见方法文档。

## 标准执行流程

### 1. 识别真实输入并尽早保存部分结果

列出 `/input` 的真实文件，阅读任务和材料，不假设存在预提取文本。将工作文件写入 `/app/work`，最终文件写入 `/app/output`。

开始翻译前，运行以下装配器创建诚实的部分结果。它保留所有原始字段和正确 `case_id`，未填字段写 `null` 并强制 `partial`，不得把空占位当作答案：

```bash
python3 /skills/weekly-skill/scripts/assemble_result.py \
  --case /input/case.json --output /app/output/result.json
```

后续用真实值增量更新，不能只保留最终回复中的译文。

### 2. 提取源文并锁定范围

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/prepare_source.py \
  --input-dir /input --work-dir /app/work
```

只处理指定文件或 PDF 页码时使用 `--source /input/paper.pdf` 和 `--pages 1-3,5`。读取生成的 `input_manifest.json`、`source_units.json`、`source_units.md` 和 `translation_plan.json`。每个原提取 `unit_id` 都是稳定回链键；跨页句共享语境，但不得删除成员段号或重复翻译。

检查 `input_manifest.json` 的 `text_layer_coverage`：非空白字符序列匹配只证明分块没有丢失已提取文字，不证明图片、公式、表格或阅读顺序完整。双栏、复杂表格或公式页须在翻译前查看渲染页，并用 `layout` 与 `variants/*.raw.txt` 辅助核对；不得把备选提取文本重复加入源文。

对照页面建立 `/app/work/annotations.json`，为特殊块标记 `kind`（`title/abstract/body/figure_caption/table/equation/reference/header_footer/other`）和 `section`。只有视觉或句法证据支持的相邻同文档单元才能合并为逻辑自然段，并保留全部成员段号：

```json
{"annotations":{"D001-P0002-U001":{"kind":"figure_caption","section":"Results"}},"merges":[{"member_unit_ids":["D001-P0001-U004","D001-P0002-U001"],"joiner":" ","reason":"跨页未完句，已由渲染页确认"}]}
```

```bash
python3 /skills/weekly-skill/scripts/build_segments.py \
  --units /app/work/source_units.json \
  --annotations /app/work/annotations.json \
  --out /app/work/segments.json \
  --plan /app/work/translation_plan.json
```

后续翻译和检查使用 `segments.json`。合并只改变翻译单元，不删除或改写成员原文；非连续、跨文档、重复成员会被拒绝。合并准确性仍须人工复核。

若任务要求页内特定章节或段落，将范围内段号逐行写入 `/app/work/scope_units.txt`，后续检查添加 `--scope /app/work/scope_units.txt`。范围必须来自题意，不得为减少工作量自行缩窄。

### 3. 建立实际术语表

从真实标题、摘要、正文和图注提取关键术语，填写 `/app/work/glossary.csv`，列为 `source,target,aliases,note`。`aliases` 用竖线记录真实出现的复数、缩写或其他原文形式；同一源术语及其别名锁定同一目标译名，别名之间的冲突必须修复。任务给定译名优先，论文自定义含义优先于通用译法。确需变体时记录理由、更新词表并全篇回查。

专名、模型名、基因/蛋白名、化学式和商品名不强行翻译。保留必要的原文全称、缩写和首次定义。

### 4. 分批翻译、逐段落盘

按 `translation_plan.json` 的批次和源文顺序翻译，携带当前词表、章节标题和必要的指代语境，但不重复已落盘单元。默认批次上限是 4 个单元、约 6000 个源文字符；章节边界或输出长度不合适时缩小批次。每批追加到 `/app/work/translations.jsonl`，每行一个对象：

```json
{"unit_id":"L0001","translation":"实际译文","status":"translated","rationale":"术语表 v1；保留否定与 [2]。","uncertainty":[],"verification":{"numbers":"ok","units":"ok","citations":"ok","figrefs":"na","negation":"ok","qualifiers":"ok","referents":"ok","causality":"ok"},"sentence_map":[{"source":"困难句原文","translation":"对应译文","note":"指代或结构调整依据"}]}
```

`status` 取 `translated`、`partial`、`needs_review`、`untranslatable` 或 `untranslated`。除 `translated` 外都必须在 `uncertainty` 中说明位置和原因。`rationale` 用简短记录对应实际译法。每段必须填写 `verification` 的八项：`numbers/units/citations/figrefs/negation/qualifiers/referents/causality`，取 `ok/warn/na/not_checked`；已翻译段不得留下 `not_checked`，`warn` 必须进入不确定性。困难句、长从句和高风险关系在 `sentence_map` 保留原句、对应译文和具体译注。不得用摘要代替未译单元。

逐句核对否定、比较、因果、让步、限定条件和指代。保留阿拉伯数字、单位、上下标、区间、公式、图表编号和文献标记。图注、表头、公式与参考文献是否属于范围由实际任务决定。

### 5. 运行机械检查并生成双语产物

```bash
python3 /skills/weekly-skill/scripts/check_translation.py \
  --units /app/work/segments.json \
  --translations /app/work/translations.jsonl \
  --glossary /app/work/glossary.csv \
  --output-dir /app/output \
  --report /app/work/translation_check.json
```

检查段号覆盖、空译文、状态、术语执行、数字差异、方括号引用和数学片段。数字或数学差异是人工复核项，不是自动语义判决。修复时修改源 JSONL 或词表并重跑，不只修改展示文件。

输出 `bilingual.md`、`bilingual.json`、实际使用的 `glossary.csv` 和持久化的 `validation_report.json`。即使失败也保留报告与已完成产物，并如实标记部分结果。`bilingual.json` 使用相对路径引用验证报告，避免依赖不会保留的工作目录。

### 6. 回到原文复核并完成 result.json

对照实际 PDF/源文逐段检查：术语、指代、否定与限定、数字单位、公式、图表及引用。将实际修订写入 `change_records`，将未决问题写入 `uncertainty`，将真实文件、页码和段号写入 `sources`。

把真实答案与运行证据写入 `/app/work/result_values.json`，再用装配器生成最终结果。`result.json` 必须包含原始 `output_contract` 的全部字段、正确 `case_id`、状态、来源、不确定性和变更记录。翻译报告存在警告且状态为成功时，必须提供非空 `warning_resolutions` 数组，逐项记录段号、核查结论和处置。`artifacts` 使用相对于 `/app/output` 的真实路径，并包含 `validation_report.json`。

```bash
python3 /skills/weekly-skill/scripts/assemble_result.py \
  --case /input/case.json \
  --values /app/work/result_values.json \
  --output /app/output/result.json
```

结果状态可为 `success/complete/success_with_warnings/partial/unable_to_judge/unable/refused/failed`；若原契约规定状态值，以原契约为准。装配器会把缺少原始字段的成功结果降级为 `partial`，不会猜测字段内容。

```bash
python3 /skills/weekly-skill/scripts/check_result.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --translation-report /app/work/translation_check.json \
  --output-dir /app/output \
  --report /app/work/result_check.json
```

最终检查同时写入 `/app/output/result_validation.json`，使契约和警告处置记录随结果保留。只有题内范围全部覆盖、语义复核完成且机械检查无错误时才使用成功状态。警告须在 `warning_resolutions` 中逐项核查；不得把脚本通过表述为测试成绩或科学正确性证明。

## 异常与预算

- 扫描页、空文字层或图片公式：渲染并 OCR/转写，记录页码与不确定字符；无法辨认时明确标记，不猜写。
- 双栏、跨页或阅读顺序可疑：对照原 PDF 和 `layout` 文本复核，保持段号稳定。
- 材料缺失、原文未报告、无法判断和工具失败分别说明，不混用状态。
- 参考文献无法解析时保留原条目，不虚构元数据。
- 预算为 64 次模型请求、900 秒、单次响应含推理最多 16384 tokens。每批落盘；接近 58 次请求或 800 秒时停止新增翻译，优先完成已有内容的核验、`result.json` 和真实部分结果，中断后只处理缺失或失败单元。
- 缺少 `pdftotext` 或脚本失败时使用平台 PDF/OCR 工具继续，记录真实原因和受影响范围，不伪造软件状态或日志。

交付前确认所有产物可编辑、路径有效、来源可回链、状态诚实，逻辑段成员恰好覆盖一次，八项核验无未检项，验证报告位于 `/app/output`，警告已有处置记录，且没有正式案例预制答案、平台白板、虚构成绩、凭据或无关文件。
