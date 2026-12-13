# 关系规格与补丁格式

## 1. 关系规格

规格文件为 UTF-8 JSON，顶层字段：

| 字段 | 必需性 | 含义 |
|---|---|---|
| `schema_version` | 必需 | 固定为 `editable-relationship-spec/v1`。 |
| `case_id` | 必需 | 来自实际 `case.json`，不能由文件名猜测。 |
| `title` | 必需 | 图稿标题。 |
| `canvas` | 可选 | `width`、`height`，默认 1200 × 700 SVG 单位。 |
| `entities` | 必需 | 至少一个实体。 |
| `relations` | 可选 | 关系列表。 |
| `groups` | 可选 | 包含/分组边界及成员。 |
| `data_mappings` | 可选 | 实际 CSV 类别到图例颜色、标记的映射。 |
| `uncertainties` | 可选 | 无法判断的内容及关联元素 ID。 |
| `provenance.inputs` | 可选 | 输入路径和实际 SHA-256。 |

ID 必须匹配 `[A-Za-z][A-Za-z0-9_.-]{0,63}`，在所有实体、关系、分组和数据映射中全局唯一。实体含 `id`、`label`、可选 `kind` 和必需 `sources`。`kind` 支持任意来源明确的类型名；`molecule` 使用圆角矩形，`cell` 使用椭圆，其他类型默认矩形。

每个来源对象至少包含：

```json
{"file": "相对源目录的实际文件", "locator": "page 3, paragraph 2 / Table 1 cell B4"}
```

如填写 `sha256`，校验器会与实际文件比较。数值属性使用以下结构，数值必须有原单位：

```json
{
  "name": "Response",
  "value": 2.5,
  "unit": "fold",
  "sources": [{"file": "actual-notes.md", "locator": "paragraph 4"}]
}
```

## 2. 关系类型与图形语法

| `type` | 方向属性 | 图形表达 |
|---|---|---|
| `activation` | `from` → `to` | 绿色实线、实心三角箭头。 |
| `inhibition` | `from` 到 `to`，T 形端线 | 红色实线、末端垂直抑制线。 |
| `causal` | `from` → `to` | 深色实线、空心三角箭头。 |
| `correlation` | 非因果方向 | 紫色虚线、两端空心圆；不暗示因果。 |
| `contains` | 容器到成员 | 灰色点线、源端菱形；分组另用边界表示。 |
| `parallel` | 并列 | 两条灰色平行线，无方向箭头。 |
| `upstream` | 上游到下游 | 橙色实线、双 chevron。 |
| `temporal` | 先到后 | 蓝色短虚线、带横线的空心箭头。 |

每条关系含 `id`、`type`、`from`、`to`、可选 `label` 和必需 `sources`。端点必须是已声明实体。SVG 中的 `edge-<id>` 保留 `data-from`、`data-to`、`data-relation-type`，供差异检查。

生成器按有向关系分层；无向关系不决定层级。检测到循环时保留全部关系、给出警告并将循环实体放入末层，必须人工检查方向。直线穿过非端点实体时使用正交通道绕行；空间不足会失败而不是裁切或重叠。

## 3. 数据—图例映射

`data_mappings` 用于检查实际 CSV 类别与图例是否一致：

```json
{
  "id": "condition_map",
  "file": "actual-data.csv",
  "category_column": "condition",
  "categories": [
    {"value": "control", "label": "Control", "color": "#0072B2", "marker": "circle"},
    {"value": "treated", "label": "Treated", "color": "#D55E00", "marker": "square"}
  ],
  "target_ids": [],
  "sources": [{"file": "actual-data.csv", "locator": "condition column"}]
}
```

颜色使用 `#RRGGBB`，标记为 `circle`、`square`、`triangle`、`diamond` 或 `cross`。同一映射中的类别值、颜色和标记必须唯一。提供 `--source-root` 时，校验器实际读取 CSV，要求数据类别集合与 `categories` 完全相等；未映射值或多余图例项均报错。

该机制不替代统计方法或完整统计图表生成。修改已有图表 SVG 时，应由实际数据计算目标路径/坐标/颜色，并用局部补丁修改；非目标系列、坐标和图例不得被重画。

完整、明确标注的合成输入见 `synthetic-example.json`、`synthetic-notes.md` 和 `synthetic-conditions.csv`。

## 4. 保源编辑补丁

补丁为 JSON，包含非空 `operations` 列表。每项操作必须有 `target_id`、`reason` 和带来源定位的 `sources`。

文本修改：

```json
{
  "op": "set_text",
  "target_id": "text-entity_id",
  "value": "Source-supported replacement",
  "reason": "Task-requested local label correction",
  "sources": [{"file": "actual-paper.pdf", "locator": "page 2, paragraph 3"}]
}
```

属性修改：

```json
{
  "op": "set_attribute",
  "target_id": "path-data_series_a",
  "name": "d",
  "value": "由实际数据计算得到的路径",
  "reason": "Task-requested source-data update",
  "sources": [{"file": "actual-data.csv", "locator": "Table 1, series A"}]
}
```

`set_text` 只接受 SVG `<text>` 目标；`set_attribute` 禁止修改 `id` 和事件处理属性。编辑器拒绝覆盖输入，比较修改前后非目标 ID 的元素结构、直接子元素身份、属性、文本、坐标和样式。XML 空白格式可能被序列化规范化，这不等于允许非目标内容变化。

## 5. 退出状态与报告

- `validate_spec.py`：0 有效；2 规格、来源或数据映射无效；1 报告写入失败。
- `generate_svg.py`：0 生成成功；2 规格、布局或生成失败；1 输出已存在且未授权覆盖。
- `edit_svg.py`：0 保源检查通过；2 输入、补丁或目标无效；3 序列化后发现非目标变化；1 输出冲突。
- `render_verify.py`：0 请求的格式均渲染并验证；2 SVG 无效；3 无渲染器；4 部分渲染或验证失败；1 输出冲突。
- `check_result.py`：0 契约与声明产物检查通过；2 契约、`case_id`、字段或路径无效；1 报告写入失败。
- `probe_environment.py`：0 探测完成且满足显式要求；3 缺渲染器或指定字体；1 报告写入失败。

所有报告只覆盖其声明范围。脚本成功不等于科学内容正确，正式案例判断必须回到实际来源和真实预览。
