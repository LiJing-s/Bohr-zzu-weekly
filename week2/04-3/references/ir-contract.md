# Source-bound diagram IR v1

IR 是 Agent 阅读真实材料后产生的中间表示，不是让脚本猜测原文。脚本负责验证和呈现，不负责从空白推断实验内容。

## 顶层字段

| 字段 | 必需性 | 含义 |
|---|---|---|
| `case_id` | 必需 | 与实际 case 一致 |
| `title` | 必需 | 图题，不得含模板占位符 |
| `diagram_type` | 建议 | `apparatus`、`workflow`、`technical_route`、`line_chart`、`bar_chart` 或 `apparatus_edit` |
| `sources` | 必需 | 来源数组；若 IR 未写，可从 case.sources 继承 |
| `entities` | 结构图必需 | 部件、材料、步骤、数据、输出等 |
| `relations` | 按需 | 有方向的实体关系 |
| `steps` / `stages` | 按需 | 编号顺序和阶段分组 |
| `series` / `axes` | 图表必需 | 真实数据系列及坐标标签 |
| `edit` | 已有 SVG 编辑必需 | 原 SVG 与有来源的定点操作 |
| `uncertainties` | 必需 | 无问题时使用 `[]`，不得省略实际问题 |
| `canvas` / `layout` / `export` | 可选 | 尺寸、布局和 PNG DPI |

## 来源及证据定位

```json
{
  "source_id": "S1",
  "path": "paper.pdf",
  "version": "publisher-v1",
  "locator": "Methods, p. 4"
}
```

`path` 优先使用相对 `/input` 的路径；也支持绝对实际输入路径。脚本依次尝试 `/input/<path>`、case 所在目录和当前相对路径，并对可读取文件计算 SHA-256。未解析到文件时必须有可审查的 `locator` 或内联来源记录，不能假装做过文件哈希。

每个实体、关系、步骤、阶段、数据系列和编辑操作使用：

```json
"source_refs": [
  {"source_id": "S1", "locator": "p. 4, paragraph 2", "quote": "optional short evidence quote"}
]
```

字符串简写 `"source_refs": ["S1"]` 等价于只有 source_id 的引用，但正式任务应尽量补充 locator。短引文只用于定位，不把“出现相同词句”当成科学正确性的充分证据。

## 实体

```json
{
  "id": "pump-1",
  "label": "泵 P1",
  "kind": "apparatus",
  "attributes": {"flow": "2.0 mL min⁻¹"},
  "source_refs": [{"source_id": "S1", "locator": "Table 1, row 3"}],
  "uncertain": false
}
```

- `id` 必须唯一且稳定，不随排版位置改变。
- `label`、属性和数值来自材料；未说明的参数不要自行补值。
- 推荐 kind：`apparatus`、`material`、`process`、`step`、`method`、`milestone`、`data`、`output`、`decision`、`unknown`、`other`。
- 未知 kind 会使用回退样式并给出 warning，不应借此隐藏语义不明。
- 可选 `rank` 或 `column` 指定自动布局层级；复杂图可给 `x/y/width/height`。坐标是图面布局，不应被当成新科学事实。

## 关系与流向

```json
{
  "id": "feed-1",
  "source": "pump-1",
  "target": "reactor-1",
  "kind": "material",
  "label": "进料",
  "bidirectional": false,
  "source_refs": [{"source_id": "S1", "locator": "Fig. 2A, pipe P1-R1"}]
}
```

- `source` 是上游/发出方，`target` 是下游/接收方。不要按视觉左右位置猜方向。
- 推荐 kind：`material`、`energy`、`information`、`sequence`、`dependency`、`return`、`waste`、`other`。
- `return` 和反馈关系会显示为回流，但不参与简单前向 rank 推进。
- 悬空 endpoint、重复 ID 和未知 source_id 是错误。不得为了让校验通过而删除真实问题。
- 只有材料明确说明双向时才设置 `bidirectional=true`。

## 步骤与阶段

```json
"steps": [
  {"id": "st1", "order": 1, "entity_ids": ["pump-1"], "source_refs": ["S1"]},
  {"id": "st2", "order": 2, "entity_ids": ["reactor-1"], "source_refs": ["S1"]}
],
"stages": [
  {"id": "preparation", "label": "准备", "entity_ids": ["pump-1"], "source_refs": ["S1"]}
]
```

`order` 必须唯一且数值化，并与正文一致。并行步骤可共享阶段，但不要把同一 order 重复用于不同主序步骤来隐藏先后冲突。

## 不确定性分类

```json
"uncertainties": [
  {
    "code": "interface_not_specified",
    "category": "missing | ambiguity | conflict | runtime_failure",
    "severity": "warning | error",
    "message": "The outlet interface is not specified",
    "entity_ids": ["reactor-1"],
    "source_refs": [{"source_id": "S1", "locator": "p. 4, paragraph 2"}]
  }
]
```

缺失、歧义、冲突、运行失败分开记录。缺字段、缺软件状态和作者推断不得混写为源数据。

## 画布与导出

```json
"canvas": {"width": 1440, "height": 800, "strict_size": false},
"layout": {"orientation": "horizontal", "node_width": 224, "rank_gap": 80, "row_gap": 36},
"export": {"dpi": 300}
```

- 未指定尺寸时按内容扩展，防止节点重叠。
- `strict_size=false` 允许扩展宽度并记录 warning；`true` 保留指定尺寸，溢出会报错。
- DPI 限制在 72–600；默认 144。SVG viewBox 使用 96 CSS px/inch 换算 PNG 像素。
- 正式要求若有明确尺寸、分辨率和格式，以原任务/output_contract 为准。

## 真实源数据图表

### CSV 折线图

```json
{
  "diagram_type": "line_chart",
  "axes": {"x_label": "Time (min)", "y_label": "Signal α (a.u.)"},
  "series": [{
    "id": "observed",
    "label": "Observed",
    "data_csv": "observations.csv",
    "x_column": "time_min",
    "y_column": "signal",
    "source_refs": [{"source_id": "D1", "locator": "observations.csv"}]
  }]
}
```

### 内联柱状图

```json
{
  "diagram_type": "bar_chart",
  "series": [{
    "id": "control",
    "label": "Control",
    "data": [{"x": "A", "y": 1.0}, {"x": "B", "y": 1.8}],
    "source_refs": [{"source_id": "D1", "locator": "Table 2, control rows"}]
  }]
}
```

CSV 必须为 UTF-8，列名显式指定；同一系列不能同时给 `data` 和 `data_csv`。折线 x/y 必须为有限数值，柱状图 x 为类别、y 为有限数值。绘制的数据逐点写入 `chart_data.csv`，默认坐标刻度优化不改变源数据。无平滑、无拟合、无插值、无统计推断。

## 已有 SVG 的来源保留编辑

```json
"edit": {
  "base_svg": "original.svg",
  "operations": [
    {"op": "replace_text", "target_id": "pump-label", "old_text": "泵浦", "new_text": "泵", "source_refs": ["E1"]},
    {"op": "set_attribute", "target_id": "pump-label", "attribute": "fill", "value": "#123456", "source_refs": ["E1"]},
    {"op": "move_element", "target_id": "legend", "dx": 12, "dy": 0, "source_refs": ["E1"]}
  ]
}
```

支持 `replace_text`、`set_attribute`、`move_element`、`remove_element`。`replace_text` 若给 old_text 必须完全匹配原内容；目标 ID 不存在即失败。样式属性使用白名单，禁止事件、脚本和外部链接修改。原 SVG 的 SHA-256、每项变更及编辑后哈希写入 change_record。

即使进行局部编辑，也应提供能代表修改后科学内容的 entities/relations 和证据，不得只修改外观而不核对语义。

