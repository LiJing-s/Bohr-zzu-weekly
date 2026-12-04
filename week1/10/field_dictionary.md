# 字段字典（结构化笔记字段定义）

本字典是 `notes_spec.json`、各产出文件与 `result.json` 的字段口径。字段名、类型、必填性以下表为准；正式案例若在 `output_contract` 中另行指定字段，以该案例为准并保持本字典的命名与证据口径不变。

## 1. 顶层

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `title` | string | 是 | 论文标题或任务给定标题 |
| `case_id` | string | 否 | 与 `/input/case.json` 的 `case_id` 完全一致 |
| `example` | bool | 否 | 合成接口演示时置 `true`；正式案例不得置 `true` |
| `abstract_summary` | string | 否 | 摘要的忠实归纳（存在摘要时给出），绑定 `evidence` |
| `paper_card` | object | 是 | 论文卡片，见第 2 节 |
| `sections` | array | 是 | 章节笔记，见第 3 节 |
| `knowledge_points` | array | 是 | 知识点清单，见第 4 节 |
| `figures` / `tables` / `formulas` / `key_numbers` | array | 否 | 图表/公式/关键数值，见第 5–8 节；论文含相应要素时必须产出 |
| `evidence` | array | 是 | 证据清单，见第 9 节 |
| `uncertainty` | array | 否 | 不确定与待确认项，见第 10 节 |
| `notes_markdown` | string | 否 | 额外的完整笔记正文（可选） |

## 2. paper_card（论文卡片）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `research_question` | string | 是 | 论文要回答的研究问题，逐字或忠实转写 |
| `objectives` | string | 是 | 研究目标/目的 |
| `data_or_material` | string | 是 | 数据来源、样本、材料、规模；含关键规模数字 |
| `methods` | string | 是 | 方法、实验/计算设置与关键条件（含阈值、假设、参数） |
| `main_findings` | array[string] | 是 | 主要发现，每条一个论断，非空 |
| `conclusions` | string | 是 | 结论 |
| `limitations` | array[string] | 是 | 论文自述局限；确无表述则写“未报告”并注明页码依据 |
| `validity_conditions` | array[string] | 是 | 结论成立的前提/适用范围/假设/排除标准 |
| `key_variables` | array[object] | 否 | `{name, definition, evidence[]}`；变量定义要精确 |
| `evidence` | array[string] | 是 | 整卡关键论断的证据 ID 列表 |

`main_findings`、`limitations`、`validity_conditions` 的每一项都是非空字符串；不允许用空数组冒充“无内容”，缺失要显式写“未报告（第 X 页未述及）”。

## 3. sections（章节笔记）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `section_id` | string | 是 | 唯一，如 `s1` |
| `heading` | string | 是 | 沿用论文原章节名 |
| `order` | int | 是 | 论文阅读顺序，从 1 递增 |
| `page_start` / `page_end` | int | 是 | 1 基物理页，`page_end ≥ page_start` |
| `locator` | string | 是 | 印刷页码 + 章节/段落定位 |
| `purpose` | string | 否 | 本节作用及与上一节的承接关系 |
| `key_points` | array[object] | 是 | `{text, kind?, evidence[]}`；`kind ∈ claim/method/result/premise/limitation` |

## 4. knowledge_points（知识点）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `kp_id` | string | 是 | 唯一 |
| `term` | string | 是 | 规范化术语/条目名 |
| `kind` | string | 否 | `concept/method/variable/finding/dataset/tool` 等 |
| `statement` | string | 是 | 该知识点的可检索陈述 |
| `aliases` | array[string] | 否 | 同义表述、缩写、大小写变体 |
| `related` | array[string] | 否 | 相关 `kp_id` |
| `uncertainty` | string | 否 | 本条的不确定说明 |
| `evidence` | array[string] | 是 | 证据 ID 列表 |

同一概念的全称/缩写/同义表述必须并入同一个 `kp_id` 的 `aliases`，不得拆成重复条目；不同概念不得错误合并。

## 5. figures（图）

`figure_id`、`caption`（图题，逐字或忠实转写）、`page`、`locator`（如 “Fig. 2”）、可选 `key_content`（图所传达的关键结果）、`evidence[]`。

## 6. tables（表）

`table_id`、`caption`、`headers[]`、`page`、`locator`（如 “Table 1”）、可选 `key_cells`（关键单元格内容）、`evidence[]`。跨页续表要注明续表页码。

## 7. formulas（公式）

`formula_id`、`expression`（可验证的 LaTeX 或原文文本，保留上下标/希腊字母/编号）、`meaning`（符号含义）、`page`、`locator`、`evidence[]`。无法可靠转写时保留图像定位并标注，不得猜符号。

## 8. key_numbers（关键数值）

`number_id`、`metric`（指标名）、`value`（原文数值，不得四舍五入改写）、`unit`、`condition`（该数值成立的实验/前提条件）、`page`、`locator`、`evidence[]`。数值与单位必须与原文逐字一致。

## 9. evidence（证据）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | string | 是 | 唯一，如 `e1` |
| `source` | string | 是 | 实际读取的文件路径 |
| `page` | int | 是 | 1 基物理页 |
| `locator` | string | 是 | 印刷页码 + 章节/段落 + 图表/公式号 |
| `quote` | string | 是 | 原文逐字引文 |
| `kind` | string | 否 | `text/figure/table/formula/reference` |

每个关键论断、字段、变量、知识点、图、表、公式、数值至少绑定一个 `evidence` ID；锚点粒度与结论重要性匹配。

## 10. uncertainty（不确定）

`[{text}]`：未报告、无法判断、OCR 不确定、材料冲突分别记录。不要把不确定内容写成事实。

## 11. result.json 统一信封（写入 `/app/output`）

| 字段 | 要求 |
|---|---|
| `case_id` | 与 `case.json` 完全一致 |
| 原始 `output_contract` 全部字段 | 名称、层级、类型以当前案例为准 |
| `status` | `success/partial/unable_to_judge/refused/failed` |
| `status_reason` | 非 `success` 时必填具体原因 |
| `sources` | 实际读取的文件与必要版本信息 |
| `evidence` | 证据清单（含 `page`/`locator`/`quote`） |
| `uncertainty` | 列表 |
| `change_records` | 实际处理与修正记录 |
| `artifacts` | 相对 `/app/output` 的真实文件路径 |
