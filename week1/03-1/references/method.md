# 运行方法与字段约定

## 1. 适用范围与责任边界

本 Skill 面向真实科研文献的指定语言翻译，重点保证源文单元完整覆盖、术语表实际执行、段落级双语回链和译后核验。它不是摘要改写流程，也不提供任何平台固定案例的答案。实际 `/input/case.json`、`task.md` 和原始材料始终优先于本说明中的通用流程。

翻译由 Agent 根据真实源文完成。脚本只负责确定性的提取、编号、格式检查、术语约束提示和文件生成；脚本通过不等于语义正确，更不能替代逐段语义复核。

## 2. 依赖与路径

- Python 3.10 或更高版本；五个脚本仅使用 Python 标准库，无需 pip 包。
- PDF 提取需要 Poppler 的 `pdftotext` 在 `PATH` 中。本 Skill 开发环境的实测版本为 Poppler 24.02.0；运行环境以实际 `pdftotext -v` 为准。
- 文字层缺失时，需要平台提供的渲染/OCR 工具；可选命令行工具为 `pdftoppm` 与 OCR 引擎，但它们不是普通文本 PDF 的必需依赖。
- Debian/Ubuntu 本地安装命令为 `apt-get install poppler-utils`。评测环境若已固定工具链，不自行替换镜像或升级依赖。
- 脚本路径相对于安装后的 Skill 目录，即 `/skills/weekly-skill/scripts/`。输入只从 `/input` 读取，中间文件写入 `/app/work`，最终文件写入 `/app/output`。

## 3. 输入识别

1. 完整读取 `/input/task.md` 与 `/input/case.json`，记录实际 `case_id`、源语言、目标语言、翻译范围、指定术语和原始 `output_contract`。不要根据文件名或领域标签猜测论文内容。
2. 列出 `/input` 中的真实文件，确认主文献、补充材料、用户词表和其他材料之间的关系。PDF 没有预提取答案层，必须读取实际 PDF。
3. 若任务指定单篇文献、页码或段落区间，只选择对应文件和范围；若要求全文，封面之后的标题、摘要、正文、图注、表头、公式、引用标记和任务指定部分均不得静默省略。参考文献是否翻译由任务决定。
4. 先运行 `python3 /skills/weekly-skill/scripts/assemble_result.py --case /input/case.json --output /app/output/result.json` 保存诚实的部分结果。装配器保留原始 `output_contract` 字段和正确 `case_id`；未填字段为 `null`，成功状态自动降为 `partial`，并在不确定性中列出缺口。

## 4. 标准调用流程

### 4.1 提取与稳定编号

全文或指定 PDF 页码范围：

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/prepare_source.py \
  --input-dir /input \
  --work-dir /app/work
```

仅处理明确文件和页码时：

```bash
python3 /skills/weekly-skill/scripts/prepare_source.py \
  --input-dir /input \
  --source /input/paper.pdf \
  --pages 1-3,5 \
  --work-dir /app/work
```

输出包括：

- `input_manifest.json`：实际输入、哈希、提取状态、空文本页与警告。
- `source_units.json`：稳定的 `unit_id`、来源路径、页码、原文及原文哈希。
- `source_units.md`：供 Agent 阅读的同一组源文单元。
- `layout/Dxxx.layout.txt`：保留版面空格的辅助文本，用于核对双栏、表头和图注；不替代原 PDF。
- `variants/Dxxx.raw.txt`：`-raw` 模式的备选阅读顺序，仅用于与默认提取结果和页面图像交叉核对，不自动拼接进源文。
- `glossary.csv`：只有表头的运行时词表，待 Agent 从真实材料填写。
- `case_contract.json`：实际案例标识和原始输出契约的快照。
- `translation_plan.json`：按源文顺序生成的批次编号、段号列表和字符量；默认每批最多 4 个单元、约 6000 个源文字符，超长按单单元成批。
- `input_manifest.json` 中的 `text_layer_coverage`：比较范围内提取文本与分块结果的非空白字符序列及哈希。它只能发现分块过程中的文字丢失，不能证明图片、公式、表格或 PDF 阅读顺序完整。

`--batch-chars` 和 `--batch-units` 可调整批次预算。批次仅用于控制请求规模和断点恢复；Agent 仍须按章节语义复核，不得把字符数当作质量指标。

默认单元上限为 3200 字符；过长单元只在空白或句界附近切分，不使用重叠文本。页内单元编号保持原文顺序。原提取 `unit_id` 不得改写或丢弃；跨页段落通过下节的逻辑段映射接续。提取脚本不会自动丢弃页眉、页脚或重复文本，以免漏译；是否属于任务范围必须由 Agent 根据题意判断并记录。

### 4.1.1 逻辑自然段、结构类型与跨页接续

原提取单元用于稳定定位，逻辑自然段用于实际翻译。查看原 PDF 后创建 `/app/work/annotations.json`：

```json
{
  "annotations": {
    "D001-P0002-U001": {"kind": "figure_caption", "section": "Results"}
  },
  "merges": [
    {
      "member_unit_ids": ["D001-P0001-U004", "D001-P0002-U001"],
      "joiner": " ",
      "reason": "跨页未完句，已由渲染页确认",
      "kind": "body",
      "section": "2. Methods"
    }
  ]
}
```

`kind` 取 `title/author/abstract/body/figure_caption/table/equation/reference/header_footer/other`。`merges` 仅合并有证据支持、原顺序连续且属于同一文档的单元；`joiner` 只取单个空格或空行，不能删除源文连字符。`reason` 必须记录视觉或句法依据。未列出的单元自动成为独立逻辑段，原 `unit_id` 保持不变；合并段使用 `L0001` 等逻辑编号并保留 `member_unit_ids` 与全部成员原文。

```bash
python3 /skills/weekly-skill/scripts/build_segments.py \
  --units /app/work/source_units.json \
  --annotations /app/work/annotations.json \
  --out /app/work/segments.json \
  --plan /app/work/translation_plan.json
```

脚本拒绝未知、非连续、跨文档和重复成员，并检查所有原提取单元恰好覆盖一次。该检查不证明合并语义正确，合并后仍须回看页面。后续翻译、范围文件与检查均使用 `segments.json` 中的逻辑段号。

### 4.2 建立并执行术语表

从标题、摘要、关键词、正文和图注中识别高频或关键术语，填写 `/app/work/glossary.csv`：

```csv
source,target,aliases,note
source term,目标译名,复数|其他原文形式,定义或首次出现位置
```

规则如下：

- `source` 与 `target` 必填，`aliases` 用竖线列出复数、缩写或同一术语的其他原文形式，`note` 记录定义、语境或选择依据。
- 检查器对 `source` 和全部 `aliases` 执行同一目标译名约束，并对不同别名之间的译名冲突报错。仅收录真实出现的变体，不用正则猜测词形。
- 同一源术语只锁定一个目标译名。确有语境变体时，先说明理由并更新词表和变更记录，再全篇复查，不能同时保留未说明的随机译名。
- 保留通用缩写首次出现时的中英文或原文全称；专名、模型名、基因/蛋白名、化学式和商品名不强行翻译。
- 任务提供的术语表优先。若与论文自定义含义冲突，遵循论文定义并记录不确定项。
- 每次翻译携带当前词表和必要的上一单元语境，但不要重复翻译上一单元。

### 4.3 分批翻译并持续落盘

在 `/app/work/translations.jsonl` 中每个源文单元写一行 JSON，不加逗号连接，也不写 JSON 数组：

```json
{"unit_id":"L0001","translation":"真实译文","status":"translated","rationale":"术语表 v1；保留否定与 [2]。","uncertainty":[],"verification":{"numbers":"ok","units":"ok","citations":"ok","figrefs":"na","negation":"ok","qualifiers":"ok","referents":"ok","causality":"ok"},"sentence_map":[{"source":"困难句原文","translation":"对应译文","note":"指代或结构调整依据"}]}
```

字段约定：

- `unit_id`：必须来自 `segments.json`，每个范围内逻辑段恰好一次；合并段的成员映射不得修改。
- `translation`：实际目标语言译文，保留数字、单位、公式、图表号和文献编号。
- `status`：`translated`、`partial`、`needs_review`、`untranslatable` 或 `untranslated`。除 `translated` 外均须说明原因。
- `rationale`：简要说明句法处理、术语依据及特殊保留项；不是无关的翻译感想。
- `uncertainty`：字符串数组。无未决问题用 `[]`；部分完成、需复核或无法翻译时必须写明位置和原因。
- `verification`：每段必填 `numbers/units/citations/figrefs/negation/qualifiers/referents/causality` 八项，取 `ok/warn/na/not_checked`；`translated` 不得有 `not_checked`，`warn` 必须有对应不确定性。
- `sentence_map`：困难句、长从句和高风险关系逐项保留原句、对应译文和译注；普通简单句可用空数组。

按 `translation_plan.json` 的 `batch_id` 顺序翻译，每批完成后追加写盘。后续批次携带当前词表、章节标题和必要的指代语境，但不重译已落盘单元。`rationale` 使用简短、具体的记录，例如“术语表 v1；保留因果与 [2]”，避免重复整段方法说明消耗输出预算。模型请求、时间和响应预算不足时，保留真实的 `partial` 状态，不能用摘要替代未译段落。

若任务只要求页内某个章节或明确段落，新建 `/app/work/scope_units.txt`，每行写一个范围内 `unit_id`，后续检查使用 `--scope /app/work/scope_units.txt`。范围外记录会被省略并提示，不得以范围选择为由漏掉题内内容。

### 4.4 机械检查与双语产物

```bash
python3 /skills/weekly-skill/scripts/check_translation.py \
  --units /app/work/segments.json \
  --translations /app/work/translations.jsonl \
  --glossary /app/work/glossary.csv \
  --output-dir /app/output \
  --report /app/work/translation_check.json
```

有明确范围文件时追加 `--scope /app/work/scope_units.txt`。

检查内容包括：缺失、重复和未知段号；空译文；状态与不确定性；八项逐段核验结构；术语表及别名冲突或未执行；方括号文献标记缺失；阿拉伯数字差异；数学片段差异；长段复制风险。报告按 `kind` 汇总标题、图注、表格、公式和参考文献等逻辑段数量。数字和数学差异是人工复核提示，不自动断言译文错误。

生成文件：

- `/app/output/bilingual.json`：原文、译文、段号、页码、状态、依据与不确定性的结构化记录。
- `/app/output/bilingual.md`：可编辑的逐段双语对照。
- `/app/output/glossary.csv`：本次实际使用的锁定词表，含原文别名。
- `/app/output/validation_report.json`：持久化的错误、警告、覆盖计数和机械检查细节，不含成绩；`bilingual.json` 以相对路径引用此文件。
- `/app/work/translation_check.json`：同一报告的工作副本，供最终结果检查读取。

只要报告含警告，成功结果就必须在 `warning_resolutions` 中逐项说明接受、修复或保留的理由及对应段号；不能仅因脚本退出码为 0 就忽略警告。

退出码：`0` 表示机械检查无错误（可有警告）；`1` 表示存在需修复或如实保留的错误；`2` 表示输入文件或结构无法读取。

### 4.5 逐段语义复核

机械检查后回到原 PDF 与源文单元，重点检查：

- 否定词、比较级、因果、让步、相关性与必要/充分条件是否改变方向。
- `it`、`this`、`these` 等指代是否落到正确对象，长句拆分后主语是否被误换。
- 数字、单位、上下标、区间端点、显著性符号、公式与编号是否保留；数字机械检查无警告仍须核对语境。
- 对含双栏、复杂公式或表格的页面，翻译前查看实际渲染页。默认、`layout` 与 `raw` 文本顺序不一致时，以页面视觉结构为依据，并在不确定性中记录无法确认的部分。
- 表格按原行列关系翻译表头和单元格，优先输出 Markdown 表格；不得把多行多列压成无对应关系的段落。公式保持原式和编号，文本提取乱码时回看图像，不自行推导“修复”。
- 文本层覆盖自检通过只说明分块未丢失已提取字符；仍需检查图片文字、扫描页、图注和公式对象。
- 图、表、公式和补充材料的交叉引用是否指向原对象，引用编号是否原样保留。
- 同一术语在标题、摘要、正文、图注和结论中是否一致；词表未覆盖的新术语应补录后全篇回查。
- 每个 `rationale` 是否与实际译法一致，每个不确定性是否给出可人工接管的位置。

修订应同时更新 `translations.jsonl`、词表和真实变更记录，再重跑检查。不要只修改 Markdown 展示文件。

### 4.6 写入 result.json 并最终检查

`/app/output/result.json` 至少包含：

- 原始 `output_contract` 的全部字段，名称与层级不自行改写。
- `case_id`：与实际 `/input/case.json` 完全一致。
- `status`：`success`、`complete`、`success_with_warnings`、`partial`、`unable_to_judge`、`unable`、`refused` 或 `failed`；原契约有明确枚举时从其规定。
- `sources`：来源对象数组，至少能回链到真实文件、页码或 `unit_id`。
- `uncertainty`：未报告、无法判断、OCR 风险、材料冲突等字符串数组。
- `change_records`：实际发生的初始化、术语修订、漏段补译和检查修复记录。
- `warning_resolutions`：字符串数组；翻译报告有警告且使用任一成功状态时必填，说明每个警告的段号、核查结论和处置。
- 推荐增加 `artifacts`：相对于 `/app/output` 的真实文件路径，如 `bilingual.md`、`bilingual.json`、`glossary.csv`、`validation_report.json`。

最终检查额外生成 `/app/output/result_validation.json`，记录契约字段、警告处置数量、错误与警告；该文件是运行证据，不是评分。

若原始契约规定了不同状态值或额外套层，以原始契约为准，同时保留上述可核验信息。材料未报告某项时写“材料未报告”，无法判断时写“无法判断”及原因，两者不得混用。

把真实答案和运行证据整理为 `/app/work/result_values.json`，再确定性装配：

```bash
python3 /skills/weekly-skill/scripts/assemble_result.py \
  --case /input/case.json \
  --values /app/work/result_values.json \
  --output /app/output/result.json
```

装配器不会生成科研答案。原始字段缺失时保留 `null`、添加不确定性并把成功状态降为 `partial`；`case_id` 冲突直接失败。随后运行最终检查：

```bash
python3 /skills/weekly-skill/scripts/check_result.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --translation-report /app/work/translation_check.json \
  --output-dir /app/output \
  --report /app/work/result_check.json
```

退出码与翻译检查相同。只有实际覆盖完整、语义复核完成且机械检查无错误时才能使用成功状态；存在警告时应逐项复核，不能把警告自动解释为失败或通过。

## 5. 预算与中断恢复

平台预算为 64 次模型请求、900 秒、每次响应含推理最多 16384 tokens。先用脚本完成廉价检查，再按 `translation_plan.json` 分配翻译请求；为最后复核和 `result.json` 留出时间。长文按批次落盘。恢复时读取现有 JSONL 和报告，只处理缺失、失败或需修订的单元，避免从头重复翻译。若批次计划与章节边界冲突，优先保持语义完整并记录调整，不盲目合并超长批次。接近 58 次请求或 800 秒时停止新增翻译，优先保存已完成译文、核验报告和真实部分结果。

服务超时或上下文溢出时，保留已写盘内容，将当前批次缩小并标记未覆盖单元。不得编造后续译文、软件状态、运行时间、成绩或对照结果。

## 6. 异常处理

| 情况 | 处置 |
|---|---|
| PDF 无文字层或页级文本为空 | 渲染对应页面并 OCR；记录页码、OCR 来源和不确定字符。无法辨认处用明确占位与不确定性说明，不猜写。 |
| 双栏、跨页或阅读顺序可疑 | 对照原 PDF 与 `layout` 文本，按实际栏序复核；维持原 `unit_id`，用上下文衔接跨页句，不重复内容。 |
| 公式、表格或图注是图片 | 查看渲染页，转写可见文本；保留公式和编号。分辨率不足时标记具体对象并部分完成。 |
| 原文残缺或任务材料缺失 | 区分“材料缺失”与“材料未报告”，列明受影响单元和可人工接管位置。 |
| 语言混杂 | 按任务指定的目标语言处理；已是目标语言的内容可保留，但在依据中说明，不将其误报为漏译。 |
| 参考文献无法解析 | 保留原始标记和条目，不虚构作者、题名、DOI 或编号；说明无法解析的范围。 |
| 词表冲突 | 停止无依据回填，依据论文定义和题面确定译名，更新词表、变更记录并全篇复查。 |
| `pdftotext` 缺失或失败 | 使用平台 PDF 文本工具或 OCR 路径，记录真实失败原因；不得声称脚本已成功提取。 |
| 结果字段与通用模板不同 | 以运行时 `output_contract` 为准，保留其全部字段，再附加状态、来源、不确定性和变更记录。 |

## 7. 自查清单

交付前逐项确认：实际文件已读取；范围与题意一致；文本层覆盖检查完成且未误当作视觉完整性证明；逻辑段合并有证据且原成员恰好覆盖一次；段号无缺失、重复或错位；八项核验无未检项；术语及别名无冲突且被实际执行；数字、单位、公式和引用已回查；双语文件可编辑；验证报告已复制到 `/app/output`；`result.json` 字段完整且状态诚实；所有警告有处置记录；所有不确定项有定位；变更记录反映真实修改；没有把最小示例、平台案例答案、白板、运行成绩或凭据混入结果。
