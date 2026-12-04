# 可执行工作流与查询接口

本 Skill 的脚本只依赖 **Python 3.8+ 标准库**，不需要联网或安装第三方包。所有命令中的相对脚本路径均相对于 Skill 目录；输入以 `/input` 实际文件为准，输出写入 `/app/work` 或 `/app/output`。

## 1. 构建段落级证据索引

```bash
python3 scripts/prepare_corpus.py \
  --primary /input/primary-material.json \
  --secondary /input/secondary-material.json \
  --manifest /input/corpus-manifest.json \
  --out /app/work/paragraphs.jsonl
```

输出为 JSONL，每行：

```json
{"source_id":"paper1","paragraph_id":"intro-1","section":"Introduction","ordinal":1,"text":"原文段落"}
```

- `source_id` 来自 manifest 的 primary/secondary 条目。无法识别 manifest 布局时，用 `--primary-source-id` 与 `--secondary-source-id` 显式指定，不得把第一篇的 DOI 套给第二篇。
- JSON 段落可使用 `text`、`content` 或 `value` 字段；段落 ID 可使用 `paragraph_id`、`paragraphId`、`jats_id`、`xml:id` 或 `id`。也支持以空行分段的 UTF-8 文本。
- **不生成伪 JATS ID**。无 ID 时 `paragraph_id=null`，`ordinal` 只表示输入顺序；不得把它写成原 PDF 页码。
- 若实际 JSON 结构无法被脚本识别，脚本返回非零状态。此时先读取真实结构并人工建立同格式 JSONL，在 `uncertainty` 记录该限制，不得静默丢弃正文。

## 2. 抽取并形成草稿

按 `entity-types.md`、`relation-types.md`、`evidence-rules.md`、`alignment-rules.md` 和 `incremental-rules.md` 抽取，形成 `/app/work/kg-draft.json`。草稿使用 `result.json` 的字段结构，但 `queries` 暂为 `[]`；`graph_export.node_count/edge_count` 可先填实际数组长度。

实体、关系和对齐是 Agent 根据原文作出的判断，脚本不会替代这些判断。每条关系必须有证据；跨篇合并/不合并/无法判定必须写入 `alignments`。

## 3. 编写并实际执行查询

在 `/app/work/query-requests.json` 写至少 3 个查询。请求文件可以是数组，也可以是含 `requests` 数组的对象。支持四类：

| type | 必需参数 | 可选参数 | 用途 |
|-|-|-|-|
| `entity_search` | `text` 或 `types` | `source_id`、`include_relations` | 按主名/别名/类型/来源检索实体 |
| `relation_between` | `source_text`、`target_text` | `relation_types`、`bidirectional` | 查询有向关系；不把反向边当成正向答案 |
| `alignment_check` | `text` | — | 返回跨篇对齐记录及 merge/distinct/undetermined 依据 |
| `neighborhood` | `text` | `depth`（1–3）、`direction`（out/in/any）、`relation_types` | 返回真实结果子图 |

每条请求必须含唯一 `id`、具体 `question` 和 `type`。执行：

```bash
python3 scripts/query_kg.py \
  --graph /app/work/kg-draft.json \
  --requests /app/work/query-requests.json \
  --out /app/work/queries.executed.json
```

每个输出查询包含：

- `matched_entities`、`matched_relations`、`subgraph` 与原文 `evidence`；
- `request`（原始查询条件）和 `execution.engine/status`；
- `undetermined`（未检索到、名称歧义、无关系边或冲突）；
- `alignment_check` 额外返回 `alignment_results`。

`matched`、`empty`、`ambiguous` 都是正常查询结果，进程退出码为 0。**空结果不表示原文证明不存在关系**；实体名有歧义时不自动选择候选。请求格式错误、输入无法读取时退出码为 1。

至少覆盖：一个实体/子图查询、一个有向关系查询、一个跨篇对齐查询。可增加增量新增实体查询或空结果查询。

## 4. 合并查询并导出图谱

```bash
python3 scripts/finalize_kg.py \
  --draft /app/work/kg-draft.json \
  --queries /app/work/queries.executed.json \
  --result-out /app/output/result.json \
  --graph-out /app/output/graph.json
```

该步骤把实际执行的查询写入最终结果，并生成独立 `graph.json`。它检查至少 3 个查询、查询执行来源、`case_id` 一致性和关系端点完整性，并同步 `graph_export.node_count/edge_count`。

## 5. 按段落校验最终结果

```bash
python3 scripts/validate_kg.py \
  --result /app/output/result.json \
  --graph /app/output/graph.json \
  --paragraphs /app/work/paragraphs.jsonl \
  --require-executed-queries \
  --report /app/work/validation.txt
```

校验内容包括：必填字段和受控词表、两个不同 `source_id`、实体/关系 ID 唯一性、关系端点、每篇文档节点、`reports` 源节点类型、对齐决策一致性、查询引用、至少 3 个机器执行查询、图谱计数，以及证据是否逐字出现在**所引用的 source_id + paragraph_id** 中。提供 `--graph` 时，还逐字段比对独立图谱与结果中的节点、边和证据，防止导出文件陈旧。无 `paragraph_id` 时回退到该论文全文索引；没有段落索引时也可用 `--papers` 提供整篇文本，但定位校验较弱。

`--paragraphs` 接受运行时的 `.jsonl`，也接受 bundled `.json`：后者可以是记录数组，或含 `records`/`paragraphs` 数组的对象。`.json` 只是随附示例的封装格式；`prepare_corpus.py` 的运行时输出仍为 JSONL。

- 退出码 0：无错误（可能有警告）。
- 退出码 1：存在结构、引用、证据或执行记录错误。
- 查询空结果本身不是校验错误；证据不匹配、关系端点缺失才是错误。

## 6. 合成样例复现

以下命令在 Skill 目录运行，全部使用合成样例，不访问正式案例：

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
```

随附的 `assets/example-queries.executed.json`、`assets/example-corpus.json`、`assets/example-output.json` 和两个 example graph 文件均由上述同类命令实际生成；内容均为合成示例，不是正式案例输出。

## 7. 自动回归与提交资源预检

修改任何规则、脚本或样例后运行：

```bash
python3 scripts/selftest.py --report /app/work/selftest.json
python3 scripts/check_resources.py
```

`selftest.py` 只使用合成夹具和临时目录，覆盖：19 个段落的索引构建、4 个查询的确定性重跑、结果与独立图谱一致性、JSONL/JSON 两种段落索引、空结果、名称歧义、非法查询退出码、篡改证据退出码，以及 bundled `.jsonl` 资源拒绝测试。报告中的 passed 仅表示这些本地测试通过，**不是正式案例得分或平台评测结果**。

`check_resources.py` 对 bundled Skill 采用保守白名单 `.md/.json/.py/.txt`，检查 UTF-8、JSON/Python 语法、最多 50 个文件、单文件 500 KB、总量 2 MB、符号链接和缓存。`/app/work` 与 `/app/output` 是运行时目录，可使用 JSONL；`.jsonl` 不得作为 Skill 资源打包。预检失败时退出码为 1，必须先修复再上传或提交。
