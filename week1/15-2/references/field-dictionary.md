# 字段字典（result.json / graph.json）

本文件定义 `result.json` 与 `graph.json` 的每个字段：含义、类型、必填性与边界。机器校验 schema 见 `assets/kg.schema.json`。若案例 `output_contract` 指定字段名，以该字段名输出，但下表语义不变。

## result.json 顶层

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `schema_version` | string | 是 | 固定 `"1.0"`。 |
| `case_id` | string | 是 | 来自 `/input/case.json`。 |
| `status` | string | 是 | 枚举 `success` / `partial` / `unable` / `refused`。 |
| `status_reason` | string | 条件必填 | `status != success` 时必填。 |
| `corpus` | object | 是 | 两篇论文元数据（见下）。 |
| `entities` | array | 是 | 图谱节点（实体）。 |
| `relations` | array | 是 | 图谱边（关系）。 |
| `alignments` | array | 是 | 跨篇/篇内对齐判定（merge/distinct/undetermined）。 |
| `queries` | array | 是 | 至少 3 个由 `query_kg.py` 实际执行的查询及结果。 |
| `uncertainty` | array | 是 | 未报告、无法判断、冲突、证据不足、越界等。 |
| `change_log` | array | 是 | 增量构建与修改记录。 |
| `graph_export` | object | 是 | 图谱导出信息。 |

## corpus

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `primary` | object | 是 | 第一篇论文元数据。 |
| `secondary` | object | 是 | 第二篇论文元数据。 |
| `primary/secondary.source_id` | string | 是 | 来自 `corpus-manifest.json` 的独立标识；两篇不得相同。 |
| `primary/secondary.title` | string | 是 | 论文标题；**根 title 属于 primary**，secondary 用其自身标题。 |
| `primary/secondary.authors` | string[] | 否 | 作者列表。 |
| `primary/secondary.doi` | string/null | 否 | DOI。 |
| `primary/secondary.license` | string/null | 否 | 许可证。 |
| `primary/secondary.source_hash` | string/null | 否 | 来源哈希（来自 manifest）。 |
| `primary/secondary.file` | string | 是 | 材料文件名（如 `primary-material.json`）。 |

## entities[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `id` | string | 是 | `e0001` 起稳定编号。 |
| `label` | string | 是 | 规范主名（对齐后首选名）。 |
| `type` | string | 是 | 枚举见 `entity-types.md`。 |
| `aliases[]` | object | 否 | `{"text": string, "source_id": string, "paragraph_id": string|null, "quote": string}`。 |
| `mentions[]` | object | 是 | 每条至少一个；`{"source_id", "paragraph_id", "quote", "statement_type": "self_stated"|"paraphrased"}`。 |

## relations[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `id` | string | 是 | `r0001` 起稳定编号。 |
| `source` | string | 是 | 头实体 `id`（必须存在于 entities）。 |
| `target` | string | 是 | 尾实体 `id`（必须存在于 entities）。 |
| `relation_type` | string | 是 | 枚举见 `relation-types.md`。 |
| `scope` | object | 否 | `{"condition": string|null, "population": string|null, "temporal": string|null}`。 |
| `evidence[]` | object | 是 | 每条 `{"source_id", "paragraph_id", "quote", "evidence_strength": "direct"|"indirect"|"context"}`。 |

## alignments[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `kind` | string | 是 | `merge` / `distinct` / `undetermined`。 |
| `candidates[]` | object[] | 是 | 参与对齐的候选（≥2），每条 `{"entity_id", "source_id", "paragraph_id", "quote"}`；用于标明「来自哪篇论文的哪个提及」。 |
| `decision` | string | 是 | `merged` / `distinct` / `undetermined`（与 kind 一致）。 |
| `canonical_id` | string/null | 否 | `merged` 时给出合并后的实体 `id`；`distinct`/`undetermined` 时为 `null`。 |
| `basis` | string | 是 | 合并/不合并依据。 |
| `evidence[]` | object | 否 | `{"source_id", "paragraph_id", "quote"}`。 |

## queries[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `id` | string | 是 | `q1` 起。 |
| `question` | string | 是 | 真实、具体、可核验的查询问题。 |
| `matched_entities` | string[] | 是 | 命中实体 `id`（可空数组）。 |
| `matched_relations` | string[] | 是 | 命中关系 `id`（可空数组）。 |
| `subgraph` | object | 是 | `{"nodes": string[], "edges": string[]}`。 |
| `evidence[]` | object | 是 | `{"source_id", "paragraph_id", "quote"}`。 |
| `undetermined[]` | object | 否 | `{"type": "cannot_judge"|"not_reported"|"conflict", "detail": string}`。 |
| `request` | object | 是（可执行工作流） | 原始查询类型与参数，由 `query_kg.py` 保留。 |
| `execution` | object | 是（可执行工作流） | `{"engine": "query_kg.py/1.0", "status": "matched"|"empty"|"ambiguous"}`，由脚本生成。 |
| `alignment_results` | object[] | 否 | `alignment_check` 查询返回的对齐记录全文。 |

## uncertainty[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `id` | string | 是 | `u0001` 起。 |
| `type` | string | 是 | `not_reported` / `cannot_judge` / `conflict` / `missing_evidence` / `out_of_scope`。 |
| `detail` | string | 是 | 具体说明与可人工复核位置。 |
| `source_id` | string/null | 否 | 关联论文标识。 |
| `paragraph_id` | string/null | 否 | 关联 JATS 段落 ID。 |

## change_log[]

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `step` | string | 是 | 步骤名（如 `build_primary`、`incremental_secondary`、`validate`）。 |
| `what` | string | 是 | 做了什么/改了什么。 |

## graph_export

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `format` | string | 是 | `"json"`。 |
| `file` | string | 是 | `"graph.json"`。 |
| `node_count` | int | 是 | 节点数（= `len(entities)`）。 |
| `edge_count` | int | 是 | 边数（= `len(relations)`）。 |

## graph.json

| 字段 | 类型 | 必填 | 说明 |
|-|-|-|-|
| `schema_version` | string | 是 | `"1.0"`。 |
| `case_id` | string | 是 | 同 result.json。 |
| `nodes[]` | object | 是 | `{"id", "label", "type", "aliases": string[]}`。 |
| `edges[]` | object | 是 | `{"id", "source", "target", "relation_type", "evidence": [...]}`。 |
