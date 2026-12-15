# 图元规范与中间表示（IR）字段定义

版本 1.0。`scripts/dg_common.py` 中的样式表是颜色、线型、形状的唯一来源；渲染与图例均读取该表，因此图例与图形不会不一致。

## 1. 图元规范

### 1.1 实体（node.type）

| type | 形状 | 填充 | 含义 |
|---|---|---|---|
| unit | 圆角矩形 | 浅蓝 | 装置单元（反应器、泵、检测器） |
| material | 矩形 | 浅绿 | 原料、物料源 |
| product | 矩形 | 浅黄 | 产物、收集物 |
| waste | 矩形 | 浅棕 | 废料、排放 |
| step | 圆角矩形 | 浅灰 | 工艺步骤（可带编号徽标） |
| phase | 宽矩形 | 浅橙 | 阶段 |
| milestone | 菱形 | 黄 | 里程碑、判断点 |
| entity | 圆角矩形 | 白 | 通用实体 |
| junction | 小圆 + 下方标注 | 白 | 汇合、三通 |
| record | 折角文档 | 浅灰 | 数据记录、文档 |

可用 `shape` 覆盖形状（box / rounded / diamond / circle / cylinder / document / wide），用 `fill`/`stroke` 覆盖颜色；`uncertain: true` 的节点以虚线边框和"?"标示。

### 1.2 连接（edge.kind）

| kind | 颜色 | 线型 | 含义 |
|---|---|---|---|
| material | 蓝 | 实线 | 物料流 |
| energy | 红 | 长虚线 | 能量流（加热、冷却） |
| signal | 绿 | 点线 | 信号（测量、反馈量） |
| control | 紫 | 点划线 | 控制（调节、指令） |
| sequence | 深灰 | 实线 | 步骤先后 |
| dependency | 棕 | 短虚线 | 依赖 |
| data | 青 | 密虚线 | 数据传递 |

`direction: "back"` 的边为回流，从节点下方绕行并必须有 `label`。

### 1.3 图层

SVG 固定分层：`layer-canvas` → `layer-lanes` → `layer-groups` → `layer-edges` → `layer-nodes` → `layer-legend` → `layer-title`。每个元素是带 `id`、`data-id`、`data-kind`/`data-type`、`data-source` 的 `<g>`；文字为真实 `<text>`，不使用栅格。完整 IR 以 JSON 嵌入 `<metadata id="ir-embedded">`，仅凭 SVG 即可复跑出同一张图。

### 1.4 文字与导出

- 默认字号 13 px，标题 20 px；下标/上标以位移 `tspan` 绘制，不依赖字体的 Unicode 下标字形。
- 导出前脚本把字体栈解析为 fontconfig 中实际存在的字体（优先 Noto Sans CJK SC），PDF 检查 `pdffonts` 的嵌入标志；PNG 默认 300 dpi。
- 画布默认 1600×1000，内容超出时自动扩展并在 `layout.json` 记录 `canvas_expanded`。

## 2. IR 字段

```json
{
  "schema_version": "1.0",
  "case_id": "来自 case.json",
  "kind": "apparatus | process | technical_route | mechanism | chart",
  "title": "图题", "subtitle": "副标题（可空）",
  "canvas": {"width": 1600, "height": 1000},
  "layout": {"mode": "layered | grid | auto", "cols": 4},
  "lanes": [{"id": "L1", "label": "阶段一 …", "order": 1, "source": {...}}],
  "groups": [{"id": "g1", "label": "反应单元", "members": ["n3", "n4"], "source": {...}}],
  "nodes": [{
    "id": "n1", "type": "unit", "label": "管式反应器",
    "params": {"温度": "240 °C"}, "lane": "L1", "order": 1,
    "shape": "rounded", "max_label_width": 180, "max_lines": 3, "pos": [0, 2],
    "uncertain": false, "source": {"file": "paper.pdf", "locator": "p.3 ¶2", "quote": "tube furnace"}
  }],
  "edges": [{
    "id": "e1", "from": "n1", "to": "n2", "kind": "material", "label": "混合气",
    "direction": "forward | back", "from_port": "auto", "to_port": "auto",
    "uncertain": false, "source": {"file": "paper.pdf", "locator": "p.3 ¶2", "quote": "..."}
  }],
  "chart": {
    "type": "bar | line | scatter",
    "x": {"label": "反应温度", "unit": "°C", "source": {...}},
    "y": {"label": "转化率", "unit": "%"},
    "categories": ["180", "200"],
    "series": [{"id": "s1", "name": "CO₂ 转化率", "data": [3.1, 5.4], "source": {...}}]
  },
  "uncertainties": [{"element": "e5", "issue": "材料未说明是否经干燥器"}]
}
```

规则：

- `nodes[].id`、`edges[].id` 唯一且稳定；`lanes[].order` 决定泳道自上而下的顺序。
- `order` 只用于有先后关系的节点，取值 1..N 连续；校验器检查连续性。
- `layout.mode`：`layered`（默认，按最长路径分列，支路纵向堆叠，支持泳道）；`grid`（无连接或需要 `pos` 手动定位时使用）；`from_port/to_port` 仅在 grid 模式生效。
- `source.quote` 必须能在 `source.file` 的文本中逐字找到（忽略空白与连字符差异）。
- `chart` 存在时忽略 `nodes/edges`。

## 3. 布局策略

1. 分层：忽略回流边后按最长路径确定列；同一列内按前驱平均位置排序以减少交叉；用 Tarjan 找强连通分量，在分量内断开一条入边使循环可分层，断开的边按回流绘制。
2. 泳道：有 `lanes` 时每条泳道占一行，列对齐不变；泳道标签在左侧竖排。
3. 回流：从节点下方绕行，标签置于弧线中点。
4. 图例：按实际使用的实体类型与连接类型生成，置于内容下方左侧。
