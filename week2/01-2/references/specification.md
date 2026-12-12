# 来源约束关系规格与图面语义

## 1. 规格文件

`spec_to_svg.py` 读取 UTF-8 JSON。根对象包含：

- `case_id`：与当前 `case.json` 完全一致的字符串。
- `title`：图题；不承载未经来源支持的科学判断。
- `canvas`：`width`、`height` 为 SVG 用户单位，不是光栅 DPI。
- `font_family`：运行环境中实际探测到的字体族。
- `nodes`：科学实体数组。每项必须有 `id`、`label`、`source: {file, locator}`；可用 `category`、`layer`、`x`、`y`、`width`、`height`、`value`、`unit`。
- `relations`：关系数组。每项必须有 `id`、`type`、`source`、`target`、`evidence: {file, locator}`，可有 `label`。
- `categories`：分类及图例映射。每项有 `id`、`label`、`color`（`#RRGGBB`）、`marker`（`rect`、`round`、`diamond`）和来源。所有节点的 `category` 必须引用此处声明的 ID。

`file` 使用本次输入材料的相对路径；`locator` 使用页码、章节、段落、表号、单元格、数据行或其他可定位标识。不要用文件名代替材料内容，不要根据领域标签补造来源。

## 2. 关系图形语法

| `type` | 含义 | 默认图形 | 方向 |
|---|---|---|---|
| `activation` | 来源明确支持激活/促进 | 绿色实线箭头 | `source → target` |
| `inhibition` | 来源明确支持抑制 | 红色实线 T 形端 | 从抑制对象指向受抑对象 |
| `causation` | 来源明确支持因果 | 蓝色实线箭头 | 原因指向结果 |
| `correlation` | 仅支持相关，不推断因果 | 紫色虚线，无箭头 | 不表示因果方向 |
| `contains` | 组成/包含 | 灰色菱形端连接线 | 整体指向组成部分；优先同时使用分组边界 |
| `parallel` | 并列而非上下游 | 灰色点线，无箭头 | 不表示上下游 |
| `upstream` | 来源明确支持调控上下游 | 棕色实线箭头 | 上游指向下游 |
| `temporal` | 时序先后 | 深色实线箭头 | 较早阶段指向较晚阶段 |

若原文只说“相关”“伴随”或“表达变化”，不得改写为激活或因果。证据不足时在 `uncertainties` 中记录并保留 `partial`，不要用无差别箭头掩盖不确定性。

### 2.1 分组与容器

用 `groups` 表达包含、分区、模块或层级边界。每项为：

```json
{"id": "compartment-a", "label": "Compartment A", "members": ["a1", "a2"], "source": {"file": "paper.pdf", "locator": "p. 3, Fig. 2"}}
```

`members` 引用已声明的 `nodes[].id`；节点也可用 `group` 字段声明归属，两者必须一致。脚本把成员纵向排在虚线容器内，并检查：成员落在组边界内、组间不重叠、一个节点最多属于一个组、组 ID 唯一。跨组关系仍用第 2 节的箭头表达；`contains` 关系应优先由组边界承载，而不是与并列节点混用同一种箭头。

## 3. 布局与文本

未给显式坐标/层级时，节点默认按网格排布。若存在有向关系（激活/抑制/因果/包含/上游/时序）且构成有向无环图，脚本自动按拓扑排序把上游排在左侧、下游排在右侧，使方向同时由位置和端符号表达；各列按可用高度纵向居中，减少顶部拥挤。有向环时回退网格布局并写入 `warnings`。显式坐标、`layer` 或 `groups` 存在时不触发自动分层。

### 3.1 相对比例与上下标

节点可用 `size_value`（正实数）与 `size_unit`（非空字符串）声明一个量，二者必须成对；脚本让非分组节点的面积与该数值成正比（面积 ∝ `size_value`），并把“数值 单位”写入节点。缺单位、数值非正或非数都会失败。节点标签用 `~x~` 表示下标、`^x^` 表示上标，例如 `Ca^2+^`、`H~2~O`；脚本渲染为带 `dy` 位移的子/上标 tspan，文字保持可编辑。仅单行标签支持上下标，需要换行的长标签回退为普通文本。

`layer` 是非负整数，表示阅读顺序中的层级；同层节点按输入顺序纵向排列。也可给 `x`、`y`、`width`、`height`，坐标为节点左上角，单位为 SVG 用户单位。缺省时使用确定性网格。脚本检查：

- ID 唯一且端点有效；
- 来源文件和定位字段完整；
- 节点在画布和图例区之外，节点矩形不重叠；
- 文本按估算宽度换行且限制在节点框内；
- 节点分类、颜色、形状与实际使用的图例项一致；
- `value` 与 `unit` 成对出现。

文本换行采用保守宽度估算，不能代替查看实际渲染。含复杂公式、上下标、超长标签或特殊字形时，应调整节点尺寸并检查 PNG/PDF 预览。

## 4. 可编辑结构

输出 SVG 中，实体位于 `#entities`，关系位于 `#relations`，图例位于 `#legend`。实体组为 `node-<id>`，关系组为 `relation-<id>`，文本保留 `<text>/<tspan>`。来源定位保存在对应组的 `data-source-file` 和 `data-source-locator` 属性中。脚本不嵌入位图，不把文字转换为路径。

## 5. 保源编辑操作

`edit_svg.py` 的操作文件为 `{"operations": [...]}`。每项必须提供 `target_id` 和 `evidence`：

```json
{"op": "set_text", "target_id": "label-a", "expected": "旧标签", "value": "新标签", "evidence": {"file": "paper.pdf", "locator": "p. 4, paragraph 2"}}
```

```json
{"op": "set_attribute", "target_id": "shape-a", "name": "fill", "expected": "#ffffff", "value": "#e8eef3", "evidence": {"file": "task.md", "locator": "style constraint"}}
```

`expected` 是可选的乐观并发检查；提供时不匹配即失败。文本修改只接受无子元素的 `<text>` 或 `<tspan>`。属性修改仅允许脚本白名单中的几何和样式属性。脚本逐元素比较修改前后的 XML，非目标对象的标签、文本、属性和子元素数量发生变化即失败。输出 XML 的语义结构保留，但序列化字节不承诺相同。

位图或普通 PDF 不含可恢复的原始 SVG 图层。此类输入只能标为需要人工确认的重构，不得声称恢复了原图层。
