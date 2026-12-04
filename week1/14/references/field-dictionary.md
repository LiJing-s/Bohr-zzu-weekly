# 字段字典（canonical schema 2.0）

机器约束见 `assets/nanopub.schema.json`。`null` 表示材料未提供或无法确定，不表示数值 0。若案例 `output_contract` 另有字段名，最终输出遵从契约；本文件描述内部规范语义。

## 顶层

- `schema_version`：固定 `2.0`。
- `case_id`：来自真实 `case.json`，不是自拟标题。
- `status`：`success | partial | unable | refused`；表示任务执行状态，不表示断言真伪。
- `status_reason`：非 success 必填，说明范围、原因、已有产物和人工接管点。
- `paper`：主来源元数据。`title/authors/year/venue/doi/arxiv_id/pmid/version` 只能取自实际材料或案例明确提供的元数据；未知用 `null`/`[]`。
- `paper.source_path`、`paper.source_sha256`：原文件路径和真实 SHA-256。OCR 派生文本不能覆盖原文件哈希；派生文本路径可另记入 `change_log`。
- `paper.text_quality`：`native_text | ocr | mixed | unparsed`。
- `assertions`：原子断言数组。
- `answers`：仅当任务含显式问题时使用；每项含 `id/question/text/assertion_ids`，答案通过 ID 回链证据，不复制一套无出处的结论。
- `uncertainty`：未报告、无法判断、证据缺失、冲突、OCR 与契约限制。
- `change_log`：实际执行的步骤、批次、修复和导出；不填写未发生的操作。

## 断言项

- `id`：按材料出现顺序编号 `np-0001`…；重跑时保持稳定。
- `assertion.text`：自包含的单一命题，可为中文或原文语言；恢复指代，保留否定、条件和不确定语气。
- `subject` / `object`：`{label,type,id}`。`type ∈ class|individual|method|quantity|other`；`id` 只有材料明确给出时才填，否则 `null`。无合适客体时 `object=null`，不得硬造。
- `relation_type`：受控值 `quantitative_result | causal | correlational | comparative | definitional | methodological | negative_result | predictive | temporal | part_whole | other`。
- `relation_label`：原文关系短语或贴近原文的规范表达，便于核对方向。
- `scope`：`condition/population/temporal`，保留实验条件、人群/样本和时间范围。
- `polarity`：`positive | negative`；`negative_result` 关系仍须正确设置 polarity。
- `hedges`：如 `may`、`suggest`、`约`；记录推测语气。
- `quantities`：`{value,unit,kind}`，`kind ∈ count|ratio|statistic|other`。数值与测量误差可在同一断言中，不要为了原子性把二者拆开。

## 证据项

- `quote`：连续原文片段。允许脚本进行空白、Unicode 兼容与断行连字符的规范化匹配，但不允许改写、翻译或拼接。
- `locator.page`：材料实际页序，从 1 开始；无分页或未知为 `null`。不要用 0 表示未知。
- `locator.section`：原文实际章节名；未知为 `null`。
- `paragraph/sentence`：只有能够稳定复核时才填从 1 开始的序号，否则 `null`。
- `figure_or_table`：如图号 `Fig. 3`；无则 `null`。图注存在不等于图中数值已被读取。
- `evidence_type`：`direct | indirect | context`。
- `role`：`supports | contradicts | defines`。
- `match.status`：`exact | normalized` 才算绑定成功。
- `match.matched_pages`：实际匹配页；必须与 locator.page 一致。
- `match.char_start/char_end`：唯一匹配的半开区间 `[start,end)`。
- `match.offset_basis`：`raw_page_text` 或 `normalized_page_text`，防止把规范化偏移说成原文偏移。

## 来源、置信度与质量

- `provenance.source_id`：DOI/arXiv 等真实标识；没有则使用实际源路径。
- `provenance.source_path/source_sha256`：与主来源一致；多来源合并时必须指向该断言自己的来源。
- `derived_from`：记录本断言由哪些上游断言/记录推导；普通直接抽取为空数组。
- `method`：实际抽取或推断方式。
- `confidence.level/basis`：对抽取与证据质量的自评。`high` 通常要求直接、完整、无冲突的原生文本证据；跨句、图表、OCR 或复杂指代一般降级，并说明依据。
- `quality.atomicity`：最终断言应为 `atomic`；`compound` 必须拆分。
- `quality.flags`：如实记录 `conflict`、`locator_mismatch`、`ambiguous_evidence` 等；标记不能替代修复。

## 不确定项

`type ∈ not_reported|cannot_judge|conflict|missing_evidence|out_of_scope|ocr_limit|contract_limit`；`detail` 写明具体缺失/冲突和可复核位置，`assertion_id` 可为 `null`。无法支撑的内容放这里，不放进 assertions 以充数。
