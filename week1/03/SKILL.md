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
- 翻译检查与双语产物：`scripts/check_translation.py`
- 动态输出契约检查：`scripts/check_result.py`

脚本仅需 Python 3.10+ 标准库；PDF 提取需要 `pdftotext`。文字层缺失时使用平台渲染/OCR 工具。完整依赖和安装说明见方法文档。

## 标准执行流程

### 1. 识别真实输入并尽早保存部分结果

列出 `/input` 的真实文件，阅读任务和材料，不假设存在预提取文本。将工作文件写入 `/app/work`，最终文件写入 `/app/output`。

开始翻译前，根据实际 `output_contract` 创建 `/app/output/result.json` 的诚实部分版本：保留所有原始字段和正确 `case_id`，并包含 `status`、`sources`、`uncertainty`、`change_records`。后续增量补全，不能只保留最终回复中的译文。

### 2. 提取源文并锁定范围

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/prepare_source.py \
  --input-dir /input --work-dir /app/work
```

只处理指定文件或 PDF 页码时使用 `--source /input/paper.pdf` 和 `--pages 1-3,5`。读取生成的 `input_manifest.json`、`source_units.json` 和 `source_units.md`。每个 `unit_id` 是稳定的回链键，必须保持一次且仅一次；跨页句可共享语境，但不能合并段号或重复翻译。

若任务要求页内特定章节或段落，将范围内段号逐行写入 `/app/work/scope_units.txt`，后续检查添加 `--scope /app/work/scope_units.txt`。范围必须来自题意，不得为减少工作量自行缩窄。

### 3. 建立实际术语表

从真实标题、摘要、正文和图注提取关键术语，填写 `/app/work/glossary.csv`，列为 `source,target,note`。同一源术语锁定同一目标译名；任务给定译名优先，论文自定义含义优先于通用译法。确需变体时记录理由、更新词表并全篇回查。

专名、模型名、基因/蛋白名、化学式和商品名不强行翻译。保留必要的原文全称、缩写和首次定义。

### 4. 分批翻译、逐段落盘

按章节和源文顺序翻译，携带当前词表、章节标题和必要的指代语境，但不重复已落盘单元。每批追加到 `/app/work/translations.jsonl`，每行一个对象：

```json
{"unit_id":"D001-P0001-U001","translation":"实际译文","status":"translated","rationale":"术语和句法处理依据；说明特殊保留项。","uncertainty":[]}
```

`status` 只能为 `translated`、`partial` 或 `untranslatable`。后两者必须在 `uncertainty` 中说明具体位置和原因。`rationale` 必须对应实际译法。不得用摘要代替未译单元，不得把材料未报告写成事实。

逐句核对否定、比较、因果、让步、限定条件和指代。保留阿拉伯数字、单位、上下标、区间、公式、图表编号和文献标记。图注、表头、公式与参考文献是否属于范围由实际任务决定。

### 5. 运行机械检查并生成双语产物

```bash
python3 /skills/weekly-skill/scripts/check_translation.py \
  --units /app/work/source_units.json \
  --translations /app/work/translations.jsonl \
  --glossary /app/work/glossary.csv \
  --output-dir /app/output \
  --report /app/work/translation_check.json
```

检查段号覆盖、空译文、状态、术语执行、数字差异、方括号引用和数学片段。数字或数学差异是人工复核项，不是自动语义判决。修复时修改源 JSONL 或词表并重跑，不只修改展示文件。

输出 `bilingual.md`、`bilingual.json` 和实际使用的 `glossary.csv`。即使失败也保留报告与已完成产物，并如实标记部分结果。

### 6. 回到原文复核并完成 result.json

对照实际 PDF/源文逐段检查：术语、指代、否定与限定、数字单位、公式、图表及引用。将实际修订写入 `change_records`，将未决问题写入 `uncertainty`，将真实文件、页码和段号写入 `sources`。

`result.json` 必须包含原始 `output_contract` 的全部字段、正确 `case_id`、状态、来源、不确定性和变更记录。推荐增加 `artifacts`，使用相对于 `/app/output` 的真实路径。状态取 `success`、`partial`、`unable_to_judge`、`refused` 或 `failed`；若原契约另有规定，以原契约为准，同时保留这些核验信息。

```bash
python3 /skills/weekly-skill/scripts/check_result.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --translation-report /app/work/translation_check.json \
  --output-dir /app/output \
  --report /app/work/result_check.json
```

只有题内范围全部覆盖、语义复核完成且机械检查无错误时才使用 `success`。警告须逐项核查；不得把脚本通过表述为测试成绩或科学正确性证明。

## 异常与预算

- 扫描页、空文字层或图片公式：渲染并 OCR/转写，记录页码与不确定字符；无法辨认时明确标记，不猜写。
- 双栏、跨页或阅读顺序可疑：对照原 PDF 和 `layout` 文本复核，保持段号稳定。
- 材料缺失、原文未报告、无法判断和工具失败分别说明，不混用状态。
- 参考文献无法解析时保留原条目，不虚构元数据。
- 预算为 64 次模型请求、900 秒、单次响应含推理最多 16384 tokens。每批落盘，为复核预留时间；中断后只处理缺失或失败单元。
- 缺少 `pdftotext` 或脚本失败时使用平台 PDF/OCR 工具继续，记录真实原因和受影响范围，不伪造软件状态或日志。

交付前确认所有产物可编辑、路径有效、来源可回链、状态诚实，且没有正式案例预制答案、平台白板、虚构成绩、凭据或无关文件。
