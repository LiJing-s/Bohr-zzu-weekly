# 固定视觉语法

## 阅读顺序与画布

- 默认 A4 横向：物理尺寸 297 × 210 mm，SVG viewBox 为 1600 × 1131；备选 16:9：1600 × 900。四面板从左到右为 `problem`、`method`、`result`、`conclusion`。
- 四周与面板间保留至少 5% 画布尺度对应的总留白；不以外部装饰挤压科学内容。
- 标题、摘要、节点、边标签、图例、来源说明分层。正文不小于 8 pt（10.67 px），生成器默认正文 18 px、标题 38 px。
- 每个科学对象或关系使用单独语义组：`node-{entity_id}`、`edge-{relation_id}`、`data-{data_id}`、`legend-{item_id}`。面板组为 `panel-problem|method|result|conclusion`；固定组包括 `bg`、`title`、`legend`、`scalebar`、`annotation`、`source-note`。

## 关系编码

| spec 类型 | 图形 | 适用语义 |
|---|---|---|
| `causal` / `activation` / `process` | 实线单箭头 | 有方向的因果、激活或流程推进 |
| `binding` / `transport` | 实线单箭头 + 文字标签 | 结合或转运；标签必须说明动作，方向按材料 |
| `inhibition` | 实线钝头/T 形端 | 抑制、阻断；不可画成普通箭头 |
| `association` / `condition` | 虚线箭头 | 相关、条件或尚未证明因果的联系 |
| `reversible` | 实线双箭头 | 可逆过程 |

关系方向始终是 `from → to`。只有原文或源数据支持方向时才可绘制；仅有相关性时不得升级为因果。边的文字写机制或条件，不写无依据的程度词。

## 实体与分组

- `molecule/protein/gene`：圆角矩形；`cell/tissue/organism`：椭圆形；`material/device/sample`：八边形感圆角矩形；`process/measurement`：矩形。形状仅辅助分组，标签始终是主要识别信息。
- 颜色表示同一语义分组，不用颜色代替实体名称。节点默认描边使用面板色，填充使用白色；数据分组用固定编码色。
- 同一对象跨面板出现时复用实体 ID 的语义标签，但各面板图元 ID 必须唯一；在 change log 说明跨面板引用关系。

## 数值编码

- 优先使用位置/长度，不用面积表达微小差异。柱状编码从共同零基线开始；含正负值时使用发散结构并显示零线。
- 每个数据图元显示原始数值和单位；误差、区间和样本量仅在有来源时显示，缺失写“未报告”。
- 同一坐标尺度只比较同单位、同量纲数据。不同单位拆分为小组，不做无量纲拼接。
- 图例写明分组、单位、实际量程和线型；颜色与数据记录一一对应。关系图例与图面使用相同 3 px 线宽、`9 7` 虚线和端点语法；抑制 T 端均为 4 px。固定分类色样不表示数值大小，数据柱长由各图表的 `data-chart-width/data-min/data-max` 独立核验。顺序色阶用于量级，蓝–白–红仅用于有明确中点的正负发散量。
- 数值标签优先使用 `data[].verbatim` 的原文字符串，保留有效数字和单位；自动计算的量程属于显示尺度，不冒充原文测量值。
- 机制/流程图没有物理尺度时写 `Schematic · not to scale`。真实空间尺度必须来自材料并进入 source map。

## 字体与可编辑性

- 中文优先 `Noto Sans CJK SC`，西文优先 `DejaVu Sans`，其后为实际可用的 Arial/sans-serif。所有 `<text>` 显式写 `font-family` 和 `font-size`。
- 文字保留 `<text>`/`<tspan>`，不得转 path、栅格化或藏入 `<image>`。不使用 foreignObject 代替 SVG 文本。
- 导出 PDF 后检查字体；工具不可用时写 `not_checked`。字体替换必须记录。

## 灰度与色觉安全

颜色不是唯一编码通道：分组同时有文字标签，关系同时有不同端点/线型。导出后生成灰度预览或做可辨性检查；无法实际渲染时写 `not_checked`，不能用“采用色觉安全色板”替代灰度检查。
