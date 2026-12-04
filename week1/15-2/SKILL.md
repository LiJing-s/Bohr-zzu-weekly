---
name: literature-kg-builder
description: >
  从一批真实论文构建带证据、可跨篇对齐、可查询的文献知识图谱：抽取科研实体（研究者/材料/方法/任务/指标/结论/论文）与有证据支撑的关系，
  绑定来源定位与原文片段，做跨篇别名归一与合并/不合并判定，导出机器可读图谱，并用随附脚本实际执行至少 3 个查询。
  触发条件：任务要求「文献知识图谱 / 实体关系抽取 / 知识图谱构建 / 实体对齐 / 关系抽取 / 来源绑定 / 图谱查询 / 增量更新」。
  不用于：脱离原文的一般综述、无证据的观点写作、与来源定位无关的自由问答。
---

# 文献知识图谱构建

把「一批论文」变成「带证据、可追溯、可查询的节点-边图谱」。本 Skill 只从**真实材料**中抽取实体与关系，逐条绑定来源与原文，不补造材料内容、不写预制答案。

所有相对路径均相对于本 `SKILL.md` 所在目录解析（运行时通常为 `/skills/weekly-skill/`）。

## 1. 运行环境与输入

运行时输入固定位于 `/input/`：

- `/input/case.json`：案例元信息，可能含 `case_id`、任务说明、材料路径、`output_contract`（必须返回的字段清单）。
- `/input/task.md`：本案例的任务说明与约束（**以它为准，覆盖本 Skill 默认行为**）。
- `/input/corpus-manifest.json`：各论文的 `source_id`/DOI/作者/来源哈希/许可证（本案例为**两篇独立论文**）。
- `/input/material.json`：两篇正文段落的**汇总索引**（段落级摘要，不是论文正文本身）。
- `/input/primary-material.json`：**第一篇论文**正文（根 DOI/title/authors 属于这一篇）。
- `/input/secondary-material.json`：**第二篇论文**正文（新增论文，用于增量更新）。
- `/input/environment/resources.yaml`：可用工具与预装运行时说明（若有）。

**第一步永远先读** `/input/case.json`、`/input/task.md` 与 `/input/corpus-manifest.json`，再决定：

1. `case_id` 是什么；`output_contract` / `required_fields` 是否给出必须返回的字段名。**若存在，这些字段名是权威，必须逐字保留**，并把本 Skill 的规范化字段映射上去；若不存在，用第 5 节 schema。
2. 两篇论文各自的 `source_id`（独立标识）与 `paragraph_id` 体系；**根 DOI/title/authors 属于第一篇**，第二篇的元数据只取 `corpus-manifest.json` 中对应条目，不得把第一篇元数据套到第二篇。
3. 材料的段落 ID 是**组织方 JATS 段落 ID，不是 PDF 页码**。本包无 PDF 页码，不得自建「第 1 页」之类的定位，一律用 `paragraph_id`（缺失则用 `section`+`paragraph` 序号，并在 `uncertainty` 说明）。

## 2. 核心目标（抽得准 / 连得对 / 对得齐 / 查得到、回得去）

- **抽得准**：实体必须是论文中**真实出现**的科研对象，不能凭常识补全。类型受控：`researcher / material / method / task / metric / conclusion / document / other`。**每篇论文必建一个 `document` 节点，作者必抽为 `researcher`**。每条实体保留「原文表述 + 来源定位 + 原文短引」，并区分 `self_stated`（作者自述）与 `paraphrased`（作者转述他人/其他文献）。
- **连得对**：只建立**有证据支持**的关系，明确关系类型、方向与适用条件（`scope`）。不得把共现、综述转述、推测当成直接证据。
- **对得齐**：同一对象在不同论文中的别名、缩写、大小写、全称/简称要合并为同一节点并记录合并依据；**同名但不同物理对象**（不同样品、模型实例、数据集、实验条件）不得合并，记录为 `distinct`。不得强迫每个别名都合并。
- **查得到、回得去**：图谱能回答真实查询；每个节点与边都能回到 `source_id + paragraph_id + 原文短引`。

## 3. 标准工作流

在 `/app/work/` 下工作；最终结果写到 `/app/output/`。预算有限（约 64 次模型请求、900 秒、单次输出 ≤16384 token），**必须分批、尽早落盘**。

1. **读输入**：读 `/input/case.json`、`/input/task.md`、`/input/corpus-manifest.json`，确认 `case_id`、`source_id` 列表、`output_contract`。
2. **读正文并建索引**：读 `/input/primary-material.json` 与 `/input/secondary-material.json` 的段落正文；`material.json` 只作段落定位索引。运行 `scripts/prepare_corpus.py` 生成 `/app/work/paragraphs.jsonl`，保留真实 JATS `paragraph_id`。正文行内公式/上下标已被线性化，直接按线性化文本引用；图像像素、补充附件、底层数据不可得，**不得推断其中数值**。
3. **先建第一篇（基线）**：先为该论文建 `document` 节点、从 `corpus-manifest.json` 抽作者为 `researcher` 节点；再对 primary 逐段抽取其余实体与关系，每批以「一行一个 JSON」追加写 `/app/work/primary_units.jsonl`。每条记录含实体提及/关系证据，作者自述结论用 `reports` 连到 `document` 节点。
4. **再增量加入第二篇**：为 secondary 新建 `document` 节点、抽其作者为 `researcher`；抽取新实体/关系；对新候选实体先与既有节点做**对齐**（见第 6 节），能合并则并入既有 `id`，不能合并则新建 `id` 并记录 `distinct` 依据。保留既有节点编号不变，新增编号向后递增。
5. **形成草稿**：把实体、关系、对齐、不确定项和变更记录组装为 `/app/work/kg-draft.json`，`queries` 暂为 `[]`。尽早保存部分草稿，不能等全文完成后才首次落盘。
6. **实际执行查询**：按 `references/query-rules.md` 与 `references/runtime.md` 编写至少 3 个 `/app/work/query-requests.json`，运行 `scripts/query_kg.py` 生成 `/app/work/queries.executed.json`。不得手工伪造 `execution` 字段；空结果与歧义结果必须保留。
7. **合并并导出**：运行 `scripts/finalize_kg.py`，把已执行查询写入 `/app/output/result.json`，同时导出 `/app/output/graph.json`。若 `output_contract` 指定字段，最终输出按其字段名映射，且保留本 schema 的证据与执行语义。
8. **最终校验**：运行 `scripts/validate_kg.py --result /app/output/result.json --graph /app/output/graph.json --paragraphs /app/work/paragraphs.jsonl --require-executed-queries`，检查结构、关系引用、对齐一致性、查询执行记录、独立图谱内容及证据是否逐字位于所引用段落。修复全部 error；warning 需核对并记录。
9. **回归与资源预检**：修改 Skill 后运行 `python3 scripts/selftest.py --report /app/work/selftest.json`；打包前运行 `python3 scripts/check_resources.py`。运行时 `/app/work/*.jsonl` 可以存在，但不得把 `.jsonl` 放入 Skill 的 `assets/`、`references/` 或 `scripts/` 提交资源。
10. **诚实标注**：`status` 只能是 `success / partial / unable / refused`；非 `success` 必须写 `status_reason`。未报告、无法判断、源内/跨篇冲突写进 `uncertainty` 或 `alignments`，不得写成事实。

## 4. 异常处理（必须显式识别并处置）

| 情况 | 处置 |
|-|-|
| 材料缺失 / 无法读取（无 manifest、无正文） | `status=unable`，`status_reason` 说明缺失文件，不补造内容 |
| 正文无文本层 / 线性化后乱码 | 记录 `text_quality=linearized` 并在 `uncertainty` 说明；不臆测被破坏的公式 |
| 段落无 `paragraph_id` | 用 `section`+`paragraph` 序号定位，`locator.paragraph_id=null`，`uncertainty` 标注「无 JATS 段落 ID」 |
| 实体同名但实为不同对象 | 不合并，`alignments` 记 `decision=distinct` 及依据 |
| 别名证据不足，无法确定是否同一对象 | 不合并，`alignments` 记 `decision=undetermined`，`uncertainty` 说明；绝不强行合并 |
| 关系证据不足 / 仅共现 / 仅综述转述 | 不建关系；如题目要求覆盖，写入 `uncertainty`（`type=missing_evidence`） |
| 跨篇条件/样本/数值冲突 | 保留双方，不合成一个结论；`alignments` 或 `uncertainty` 记 `conflict` |
| 查询无结果 | 查询记录仍保留，`matched_entities/relations` 为空，`undetermined` 说明「未检索到」 |
| 单次输出超长 | 严格分批；每条实体/关系单独成行写 `*_units.jsonl`，禁止一次生成全图 |

## 5. 输出 schema（result.json + graph.json）

完整 JSON Schema 见 `assets/kg.schema.json`，字段语义见 `references/field-dictionary.md`。核心结构：

```json
{
  "schema_version": "1.0",
  "case_id": "来自 /input/case.json",
  "status": "success | partial | unable | refused",
  "status_reason": "非 success 时必填",
  "corpus": {
    "primary": {"source_id": "", "title": "", "authors": [], "doi": null, "license": null, "source_hash": null, "file": "primary-material.json"},
    "secondary": {"source_id": "", "title": "", "authors": [], "doi": null, "license": null, "source_hash": null, "file": "secondary-material.json"}
  },
  "entities": [
    {
      "id": "e0001（稳定、按出现顺序编号）",
      "label": "规范名（跨篇对齐后的主名）",
      "type": "researcher | material | method | task | metric | conclusion | document | other",
      "aliases": [{"text": "别名/缩写", "source_id": "", "paragraph_id": "", "quote": ""}],
      "mentions": [
        {"source_id": "", "paragraph_id": "", "quote": "原文短引", "statement_type": "self_stated | paraphrased"}
      ]
    }
  ],
  "relations": [
    {
      "id": "r0001",
      "source": "e0001",
      "target": "e0002",
      "relation_type": "uses | compares | outperforms | supports | contradicts | reports | evaluates | measures | other",
      "scope": {"condition": null, "population": null, "temporal": null},
      "evidence": [
        {"source_id": "", "paragraph_id": "", "quote": "原文逐字短引", "evidence_strength": "direct | indirect | context"}
      ]
    }
  ],
  "alignments": [
    {"kind": "merge | distinct | undetermined", "candidates": [{"entity_id": "e0001", "source_id": "", "paragraph_id": "", "quote": ""}, {"entity_id": "e0003", "source_id": "", "paragraph_id": "", "quote": ""}], "decision": "merged | distinct | undetermined", "canonical_id": "合并后的实体 id 或 null", "basis": "合并/不合并依据", "evidence": [{"source_id": "", "paragraph_id": "", "quote": ""}]}
  ],
  "queries": [
    {
      "id": "q1", "question": "真实查询问题",
      "matched_entities": ["e0001"], "matched_relations": ["r0001"],
      "subgraph": {"nodes": ["e0001", "e0002"], "edges": ["r0001"]},
      "evidence": [{"source_id": "", "paragraph_id": "", "quote": ""}],
      "undetermined": [{"type": "cannot_judge | not_reported | conflict", "detail": ""}],
      "request": {"type": "entity_search | relation_between | alignment_check | neighborhood"},
      "execution": {"engine": "query_kg.py/1.0", "status": "matched | empty | ambiguous"}
    }
  ],
  "uncertainty": [
    {"id": "u0001", "type": "not_reported | cannot_judge | conflict | missing_evidence | out_of_scope", "detail": "", "source_id": null, "paragraph_id": null}
  ],
  "change_log": [
    {"step": "build_primary", "what": ""},
    {"step": "incremental_secondary", "what": ""}
  ],
  "graph_export": {"format": "json", "file": "graph.json", "node_count": 0, "edge_count": 0}
}
```

`graph.json`（导出图谱）核心结构：

```json
{
  "schema_version": "1.0", "case_id": "",
  "nodes": [{"id": "e0001", "label": "", "type": "", "aliases": []}],
  "edges": [{"id": "r0001", "source": "e0001", "target": "e0002", "relation_type": "", "evidence": [{"source_id": "", "paragraph_id": "", "quote": ""}]}]
}
```

字段语义与必填性见 `references/field-dictionary.md`。若 `output_contract` 给出不同字段名：**以其为准输出**，并把上表字段逐项映射过去（字段语义不变）。

## 6. 关键规则速查（细节见 references/）

- **实体（entity-types.md）**：七类实体定义 + 判定；`researcher`（研究者/作者/机构）、`material`（材料/样品/数据集/试剂）、`method`（方法/模型/流程）、`task`（任务/问题）、`metric`（指标/度量/数值量）、`conclusion`（结论/发现）、`document`（论文本体，每篇一个）；无法归类用 `other`。**每篇论文必建 `document` 节点，作者必抽为 `researcher`**。区分作者自述与他人转述（`statement_type`）。
- **关系（relation-types.md）**：`relation_type` 只允许受控词表（9 项）；方向一律 `source → target`；带条件的结论写进 `scope`，不得并入关系名；共现/转述/推测不得升格为直接关系。
- **证据与来源（evidence-rules.md）**：每条节点/边必须有 `source_id + paragraph_id + quote`；`quote` 是原文**逐字短引**（脚本做逐字匹配）；`evidence_strength` 区分 `direct`（直接陈述）/`indirect`（需跨句/跨篇推断）/`context`（定义范围）；位置是 JATS 段落 ID，不是 PDF 页码。
- **对齐（alignment-rules.md）**：别名归一规则（缩写、大小写、全称/简称）；合并要有依据；同名不同物理对象、证据不足一律不合并；跨篇「同一通用方法/材料术语」不代表同一实例。
- **查询（query-rules.md + runtime.md）**：至少 3 个查询必须由 `query_kg.py` 实际执行；每个查询给结果子图、支撑证据、原始请求、执行状态和无法确定项；覆盖实体/子图、关系与跨篇对齐。
- **增量更新（incremental-rules.md）**：先第一篇建基线，再第二篇增量；保留既有 `id` 与编号；新增/合并/冲突分别记录进 `change_log` 与 `alignments`；导出可读 `graph.json`。

## 7. 质量自查（提交前必过，逐条核对）

组装 `result.json` 前逐条核对，问题能修则修，不能修写入 `uncertainty`：

- **覆盖完整**：两篇论文各有一个 `document` 节点；作者已抽为 `researcher`；材料/方法/任务/指标/结论凡是原文出现且可定位的都已抽；`reports` 至少连到每篇的自述结论。
- **抽得准**：每个实体都能给出 `source_id + paragraph_id + quote`；`mentions[].quote` 是原文逐字子串（脚本校验）；无凭常识补全的实体。
- **连得对**：每条关系 `source → target` 方向与原文一致；`evidence_strength` 正确；无「仅共现/仅综述转述/推测」升格为直接关系；带条件的结论已写 `scope`。
- **对得齐**：跨篇候选同一概念已判定 `merged/distinct/undetermined` 并写 `basis + evidence`；同名不同物理对象未合并；未强迫合并证据不足的别名。
- **查得到、回得去**：`queries` ≥3 且由 `query_kg.py` 实际执行，覆盖实体/子图查询、关系查询、跨篇对齐查询；每个查询有结果子图、证据、`request` 与 `execution`；空结果和歧义在 `undetermined` 说明，不手工改成命中。
- **增量与导出**：`change_log` 含 `build_primary` 与 `incremental_secondary`；`graph_export.node_count/edge_count` 与 `entities/relations` 长度一致；`graph.json` 已写出。
- **诚实标注**：未报告、无法判断、源内/跨篇冲突在 `uncertainty`；`status` 与 `status_reason` 如实反映完成度；未推断图像/底层数据数值。
- **回归通过**：`selftest.py` 的正负例全部通过；若失败，先修复再交付，不把自测报告写成正式案例成绩。
- **资源可提交**：`check_resources.py` 返回 success；仅使用 `.md/.json/.py/.txt` 文本资源，无符号链接、缓存或超限文件。

## 8. 资源清单

- `references/field-dictionary.md`：每个字段的定义、类型、示例、必填性与边界。
- `references/entity-types.md`：实体类型定义、判定与转述区分。
- `references/relation-types.md`：受控关系词表与方向规则。
- `references/evidence-rules.md`：来源绑定、JATS 段落 ID、证据强度。
- `references/alignment-rules.md`：别名归一与合并/不合并判定。
- `references/query-rules.md`：查询设计与结果子图要求。
- `references/incremental-rules.md`：增量更新与图导出规则。
- `references/runtime.md`：四个脚本的完整命令、输入格式、查询接口、退出码与合成样例复现步骤。
- `assets/kg.schema.json`：`result.json` 的 JSON Schema（机器校验用）。
- `assets/corpus-manifest.example.json`、`primary-material.example.json`、`secondary-material.example.json`：带 JATS 段落 ID 的合成输入。
- `assets/query-requests.example.json`：4 个合成查询请求；`example-queries.executed.json` 为脚本实际执行结果。
- `assets/example-corpus.json`：完整合成图谱（15 实体、10 关系、4 个已执行查询）；`example-graph.json` 为对应导出图谱。
- `assets/example-output.json` 与 `example-output-graph.json`：最小部分完成示例（8 实体、2 关系、3 个已执行查询，含 2 个空结果）。
- `assets/example-paragraphs.json`：合成段落证据索引（用 JSON 封装以符合 Skill 资源类型）；`paper1.txt`、`paper2.txt` 为整篇文本回退校验夹具。以上均为**构造样例，非正式案例**。
- `scripts/prepare_corpus.py`：从真实输入生成段落级证据索引，不伪造 JATS ID。
- `scripts/query_kg.py`：执行实体、关系、对齐与邻域查询，输出可复核执行记录。
- `scripts/finalize_kg.py`：合并执行结果并导出 `graph.json`。
- `scripts/validate_kg.py`：结构、关系引用、对齐决策、执行记录、独立图谱内容与按段落证据逐字校验。
- `scripts/check_resources.py`：提交前检查资源类型、UTF-8、JSON/Python 语法、文件数量、大小与符号链接。
- `scripts/selftest.py`：在临时目录运行合成正负例与确定性重跑，不访问正式案例。全部脚本仅依赖 Python 3.8+ 标准库。

## 9. 最小调用示例（示意，非正式案例）

输入（`/input/case.json` 摘要）：
```json
{"case_id": "demo-case", "output_contract": null}
```
`/input/task.md`：*「对两篇论文构建知识图谱，抽取实体与关系并绑定来源，给出至少 3 个查询。」*
`/input/corpus-manifest.json`：两篇论文的 `source_id`/DOI/作者/许可证（示意）。

调用：把本 SKILL.md 装入 Agent 上下文，按第 3 节工作流执行。最小可运行复现（在 Skill 目录）：

```bash
python3 scripts/prepare_corpus.py \
  --primary assets/primary-material.example.json \
  --secondary assets/secondary-material.example.json \
  --manifest assets/corpus-manifest.example.json \
  --out /tmp/kg-example-paragraphs.jsonl
python3 scripts/query_kg.py \
  --graph assets/example-corpus.json \
  --requests assets/query-requests.example.json \
  --out /tmp/kg-example-queries.json
python3 scripts/finalize_kg.py \
  --draft assets/example-corpus.json \
  --queries /tmp/kg-example-queries.json \
  --result-out /tmp/kg-example-result.json \
  --graph-out /tmp/kg-example-graph.json
python3 scripts/validate_kg.py \
  --result /tmp/kg-example-result.json \
  --graph /tmp/kg-example-graph.json \
  --paragraphs /tmp/kg-example-paragraphs.jsonl \
  --require-executed-queries
python3 scripts/selftest.py --report /tmp/kg-selftest.json
python3 scripts/check_resources.py
```

真实案例将上述合成输入替换为 `/input` 实际文件，并按第 3 节先形成草稿。示意输出见 `assets/example-output.json` 与 `assets/example-corpus.json`（内容为**构造示例**，用于说明接口与流程，不代表任何正式案例）。完整参数和异常语义见 `references/runtime.md`。

## 10. 限制与边界

- 本 Skill 输出「节点 + 边 + 证据 + 来源 + 对齐 + 查询」的结构化图谱，不做自由翻译、不做无证据综述、不生成观点。
- 置信度/证据强度是**对抽取与证据质量的自评**，不是对论文结论本身的科学判断。
- 材料无法访问、无法判断、证据不足时如实标注，绝不补造；不推断图像/补充附件/底层数据中的数值。
- 字段与 schema 以本目录随附版本为准；`output_contract` 与 `task.md` 的显式要求优先于本 Skill 默认值。
