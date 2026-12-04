# 增量更新与图谱导出规则

本案例有两篇论文：`primary-material.json`（原论文）与 `secondary-material.json`（新增论文）。图谱在同一结构内保留两篇材料的节点、关系与来源，按增量方式构建。

## 1. 增量构建顺序

1. **先建基线**：只读 primary，抽取实体与关系，编号 `e0001…`、`r0001…`；`change_log` 记 `build_primary`。
2. **再增量加入**：读 secondary，抽取新实体/关系；先对齐（见 `alignment-rules.md`），可合并则并入既有 `id`，不可合并则新建编号向后递增；`change_log` 记 `incremental_secondary`。

## 2. 三种增量处置

| 情况 | 处置 | 记录位置 |
|-|-|-|
| 新增实体/关系（secondary 独有） | 新建 `id`，编号向后递增 | `change_log` |
| 同一对象跨篇合并 | 并入既有 `id`，别名写入 `aliases` | `alignments`（decision=merged） |
| 冲突/不同对象 | 保留双方，不合成一个结论 | `alignments`（decision=distinct/undetermined）、`uncertainty`（type=conflict） |

## 3. 编号稳定性

- 既有 `id` 在增量过程中**不得重编号**；新增 `id` 只追加。
- 关系 `id` 同样稳定；若合并导致关系两端变化，更新 `relations[].source/target` 并在 `change_log` 记录，但关系 `id` 不重编。

## 4. 图谱导出

- 运行 `scripts/finalize_kg.py` 导出 `/app/output/graph.json`：节点数组 + 边数组（见 SKILL.md 第 5 节），不要手工维护另一份可能不一致的图谱。
- `result.json` 的 `graph_export` 记录 `format=json`、`file=graph.json`、`node_count`、`edge_count`。
- 下游程序可直接解析 `graph.json`，无需人工清洗。

## 5. 跨篇证据边界

- **同一论文的多种文件格式（如 JSON 与 Markdown）不算跨篇证据**；跨篇关系只能建立在两篇不同 `source_id` 的证据上。
- 相同通用方法/材料术语不代表同一实例；跨篇合并必须有明确同一性证据。
- 不得把两篇的条件、样本、数值结果合成一个结论。
