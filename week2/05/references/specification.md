# spec.json 编写规范

生成器只把规格中的科学内容可视化，不负责从论文猜事实。推荐结构如下（示例字段仅说明接口）：

```json
{
  "spec_version": "1.0.0",
  "case_id": "example-case",
  "title": "材料支持的图稿标题",
  "mode": "generate",
  "canvas": {"preset": "a4_landscape"},
  "panels": {
    "problem": {"title": "问题", "summary": "研究缺口"},
    "method": {"title": "方法", "summary": "实验或计算路线"},
    "result": {"title": "结果", "summary": "核心观测"},
    "conclusion": {"title": "结论", "summary": "带适用条件的回答"}
  },
  "entities": [
    {
      "id": "entity-a", "label": "实体 A", "panel": "method",
      "kind": "protein", "order": 1,
      "evidence": {"source_file": "paper.pdf", "page": 2, "line": "cache.txt:41-43", "quote": "短引文", "confidence": 0.95}
    }
  ],
  "relations": [
    {
      "id": "relation-a-b", "from": "entity-a", "to": "entity-b",
      "type": "activation", "label": "激活",
      "evidence": {"source_file": "paper.pdf", "page": 3, "line": "cache.txt:77", "quote": "短引文", "confidence": 0.9}
    }
  ],
  "data": [
    {
      "id": "measurement-a", "label": "指标", "panel": "result",
      "group": "处理", "value": 1.0, "unit": "a.u.",
      "error": null, "sample_size": null,
      "evidence": {"source_file": "table.csv", "line": "row:4", "quote": "原始记录或精确转录", "confidence": 1.0}
    }
  ],
  "scale": null,
  "uncertainty": []
}
```

## 字段规则

- `case_id` 必须与输入一致。ID 仅用 ASCII 字母、数字、下划线、连字符；生成器会拒绝重复或非法 ID，避免 source map 失配。
- 四个面板必须齐全。没有某类内容时说明原因，不得用装饰填空。
- `entities[].panel` 为四面板之一；`order` 固定阅读顺序。每面板最多 8 个节点，超出时应先压缩叙事而不是无限缩小。
- `relations[].from/to` 必须引用已声明实体。`type` 仅取 `causal`、`activation`、`process`、`binding`、`transport`、`inhibition`、`association`、`condition`、`reversible`。
- `data[].value` 为 JSON 数值或 `null`。单位未知写 `unit: "未报告"`，不要猜。`error` 可缺省或为数值；`sample_size` 可缺省或为整数。不同单位自动分组显示。
- `evidence` 必须有 `source_file`、`quote`、`confidence`，并按材料类型提供 `page` 和/或 `line`。`line` 可以是缓存行号、CSV 行号或 JSON Pointer，但要能独立定位。
- 对低置信证据将 `confidence` 设为小于 0.8；对缺失数据使用 `value: null` 并在 `uncertainty` 说明。置信度是证据状态，不是统计 posterior。
- `scale` 缺省为 `null`。若有真实空间尺度，提供 `label`、`length_px` 和 `evidence`。

## 两次抽取与裁决

两次抽取都从材料缓存开始，第二次不得读取第一次规格。比较脚本对实体/关系/数据按 ID 排序并生成逐字段差异。标签同义改写也应记录；不要为追求哈希一致而复制。裁决后的最终规格必须与图、source map 和 uncertainty 同步。

## 手工扩展 SVG

生成器提供可复用基线。若科学内容需要膜、细胞区室或特殊器件形状，可在最终 SVG 添加矢量组，但每个新增 node/edge/data/legend 都要加入 source map，颜色仍在固定色板内，文字仍是 `<text>`。添加后重新运行导出、审计和布局比较。
