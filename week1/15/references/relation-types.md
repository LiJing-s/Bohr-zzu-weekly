# 关系受控词表与方向规则（连得对）

`relation_type` 只允许取下列值。方向一律 `source → target`。只有**有证据支持**的关系才能建边；共现、综述转述、推测不得升格为直接关系。

| 值 | 含义 | 方向示例 | 典型触发词 |
|-|-|-|-|
| `uses` | 使用/采用 | 方法→材料；任务→方法 | uses, applied, with, 采用, 使用 |
| `compares` | 比较/对照 | A→B（A 与 B 比较） | compared with, versus, 与…比较 |
| `outperforms` | 优于/更高/更好 | A→B（A 优于 B） | outperforms, higher than, better, 优于, 高于 |
| `supports` | 支持/证实 | 证据/结果→结论 | supports, confirms, demonstrates, 支持, 证实 |
| `contradicts` | 矛盾/否定 | A→B（A 与 B 矛盾） | contradicts, inconsistent, 矛盾, 不一致 |
| `reports` | 报告/报道 | 论文→结论 | reported, found, 报告, 发现 |
| `evaluates` | 评估/评测 | 方法/模型→任务/指标 | evaluated on, assessed, 评估 |
| `measures` | 测量/测定 | 方法→指标 | measured, determined, 测定, 测量 |
| `other` | 其他 | 无法归入以上 | — |

## 1. 建边判据

1. **直接证据优先**：原文明确表达该关系（`evidence_strength=direct`）才可建边。
2. **区分相关与因果/优劣**：「相关」不能写成 `outperforms` 或 `supports` 的强因果；只有原文明确「优于/导致/证实」才用对应类型。
3. **带条件的关系**：适用条件（人群、条件、时间窗）写进 `scope`，不并入关系名。例：`outperforms` 且 `scope.condition="在 X 数据集上"`。
4. **方向要准**：`source → target` 与原文主客体一致；被动语态、省略主语时，先还原再定方向，不确定则标 `quality.flags += relation_direction_uncertain`，不猜。

## 2. 禁止建边的场景

| 场景 | 处置 |
|-|-|
| 仅共现（A 与 B 在同一句出现，无关系动词） | 不建边；如题目要求，写入 `uncertainty` |
| 综述转述他文结论（`statement_type=paraphrased`） | 可记录，但 `evidence_strength=context` 且不当作本篇直接证据 |
| 推测/可能（may/suggest/可能） | 关系可建但 `evidence_strength=indirect`，`scope` 保留不确定语气 |
| 跨篇把不同样本/条件/数值合成一条边 | 禁止；按各自 `source_id` 分列两条边或记录冲突 |

## 3. 关系方向核对

- `reports`：`source` 是论文（用 `corpus.primary/secondary` 的 source_id 作为节点，或建一个论文节点），`target` 是 conclusion。
- `supports`/`contradicts`：`source` 是证据/结果，`target` 是被支持/被否定的 conclusion。
- `evaluates`/`measures`：`source` 是 method，`target` 是 task/metric。
- `outperforms`：`source` 是更优者，`target` 是被超过者。
