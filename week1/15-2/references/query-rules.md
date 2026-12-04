# 图谱查询规则（查得到）

每个案例**至少给出 3 个由 `scripts/query_kg.py` 实际执行的查询**，展示结果子图、支撑证据与无法确定的关系。不得只在 JSON 中手写「已查询」而不运行脚本。查询请求、执行命令与输出字段见 `runtime.md`。

## 1. 查询设计（至少覆盖三类）

1. **实体查询**：某类实体有哪些、出现在哪篇论文的哪些段落。
2. **关系查询**：两个实体之间是否存在关系、类型与方向（如「方法 M 是否优于基线 N」）。
3. **跨篇/对齐查询**：某对象在两篇论文中是否同一实例、有哪些别名与冲突（体现对齐结果）。

查询问题要**具体**（可回答、可核验），不写「请总结本文」之类空泛问题。

## 2. 每个查询的记录字段

```json
{
  "id": "q1",
  "question": "…",
  "matched_entities": ["e0001"],
  "matched_relations": ["r0001"],
  "subgraph": {"nodes": ["e0001", "e0002"], "edges": ["r0001"]},
  "evidence": [{"source_id": "", "paragraph_id": "", "quote": ""}],
  "undetermined": [{"type": "cannot_judge | not_reported | conflict", "detail": ""}],
  "request": {"type": "entity_search | relation_between | alignment_check | neighborhood"},
  "execution": {"engine": "query_kg.py/1.0", "status": "matched | empty | ambiguous"}
}
```

- `request` 保存原始查询条件；`execution` 由脚本写入，记录 `query_kg.py/1.0` 与 `matched/empty/ambiguous`，不得人工补造。
- `matched_entities`/`matched_relations` 是查询命中集合；`subgraph` 是结果子图（节点+边 ID）。
- `evidence` 必须给出支撑命中的来源定位与原文短引。
- `undetermined` 记录该查询中无法确定的关系/事实（未报告、无法判断、冲突）。

## 3. 查询无结果

查询仍保留，`matched_*` 与 `subgraph` 按实际输出可为空，`execution.status=empty`，`undetermined` 说明「未检索到」。空结果是有效的科学结论边界，不能为了显得完整而改成命中；若所有查询均无结果，则最终结果 `status=partial` 并说明原因。名称歧义使用 `execution.status=ambiguous`，不得任意选择一个候选。

## 4. 示例查询模板

- 「第二篇论文引入了哪些第一篇没有的新材料？」（增量查询）
- 「方法 M 与基线 N 的关系是什么？证据在哪？」
- 「指标 X 在两篇论文中分别报告了哪些数值？是否可比？」
- 「实体 A 的别名有哪些，跨篇是否合并？合并依据是什么？」
