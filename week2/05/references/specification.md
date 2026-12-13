# 关系规格、保源编辑与结果契约

## 1. 运行边界

脚本只要求 Python 3.10+ 标准库即可完成 JSON 校验、SVG 生成、局部编辑和结构检查。PNG/PDF 导出需要评测环境已经提供 `rsvg-convert`、Python `cairosvg`、`libreoffice` 或 ImageMagick `convert` 之一。脚本只探测并记录后端，不联网安装，不把某个后端的存在视为当然条件。字体探测使用已有 `fc-list`；`pdfinfo` 和 `pdffonts` 可用时执行实际 PDF 检查。

开发机可用来完成合成自测，但“开发机存在某工具”不能替代 `environment/resources.yaml` 对评测环境的声明。渲染器缺失时保留可编辑 SVG、生成记录和 partial `result.json`。

## 2. 实体—关系—来源规格

输入是 UTF-8 JSON，顶层 `schema_version` 必须为 `source-bound-schematic/v1`。正式案例的 `case_id` 来自实际 `/input/case.json`，不能自行创造。`synthetic: true` 只用于自造测试。

顶层字段：

| 字段 | 要求 |
|---|---|
| `case_id` | 与当前案例一致的非空标识 |
| `title` | 来源材料支持的图题；不要用标题添加科学结论 |
| `canvas` | 正数 `width`、`height`，最小 400 × 260 SVG 单位 |
| `font_family` | 从实际字体清单选择；缺省探测值为 `DejaVu Sans` 不代表其他环境也存在 |
| `groups` | 非空数组，每项含稳定 `id`、`label`、`source` |
| `entities` | 非空数组，每项含稳定 `id`、`label`、`kind`、`group`、`source` |
| `relations` | 可为空数组；非空时各项含稳定 `id`、`source_entity`、`target_entity`、`type`、`source` |

`source` 至少包含 `file` 与 `locator`，可增加直接支持该元素的短 `quote`。`locator` 应是实际页码、表格/单元格、段落、图号或数据记录，不得写不存在的定位。组、实体和关系的 ID 在同一规格中不可重复。ID 使用字母开头，只含字母、数字、`_.:-`，最长 128 字符。

`kind` 是材料中已有实体的展示类别，可用 `protein`、`gene`、`drug`、`process`、`sample`、`apparatus`、`material` 或 `entity`；它只控制填充色，不证明生物学分类。`annotation` 只能呈现来源支持的属性、条件或单位。

允许的关系图形语法：

| `type` | 图形 | 方向约定 |
|---|---|---|
| `activation` | 绿色实线、三角箭头 | source 激活 target |
| `inhibition` | 红色实线、末端 T 形线 | source 抑制 target |
| `causal` | 蓝色实线、箭头 | source 导致 target 变化 |
| `correlation` | 灰色虚线、两端圆点 | 不暗示因果方向 |
| `contains` | 紫色点线、源端菱形与目标端箭头 | source 包含 target |
| `parallel` | 紫色长短虚线、无箭头 | 并列而非上下游 |
| `upstream` | 青色实线、箭头 | source 位于 target 上游 |
| `downstream` | 青色实线、箭头 | source 指向其下游 target |
| `temporal` | 橙色虚线、箭头 | source 在时序上先于 target |

同一关系必须保留来源方向。只有当原文实际上下游或因果表述明确时才赋予对应类型；相关、共表达、同时测量不能转换为激活或因果。

默认布局按 `groups` 顺序从左到右分区，每组中各实体纵向排列。可在实体中给出完整 `x`、`y`、`width`、`height` 手工布局；四项必须同时出现。脚本拒绝实体框重叠、超出可用画布和标签需要过多行的情况，不会通过自动缩小到不可读字号强行放行。

## 3. 生成与结构检查

```bash
python3 scripts/diagram.py generate \
  --spec "/app/work/relation_spec.json" \
  --output "/app/output/schematic.svg" \
  --report "/app/output/generation_report.json"
```

生成的 SVG 是含默认 SVG 命名空间的真实 XML。文字保持 `<text>`/`<tspan>`，实体、关系、连接、图例各自分组，并保留稳定 ID 与来源数据属性。`<metadata id="source-provenance">` 保存同一规格的溯源映射。脚本不插入位图、`<script>` 或文本路径。

```bash
python3 scripts/diagram.py inspect \
  --svg "/app/output/schematic.svg" \
  --spec "/app/work/relation_spec.json" \
  --report "/app/output/inspection_report.json"
```

检查包括 XML 可解析性、ID 唯一性、可编辑文本、位图元素、实体框边界与重叠，以及关系类型、源/目标引用、方向端点和线型。`--spec` 还检查标签和关系是否与规格一致。`structural_status=pass` 只代表结构检查通过，不代表科学正确或渲染后无视觉缺陷。

默认不覆盖已有文件。重复运行若确需替换本轮输出，显式加 `--overwrite`。不要把此选项用于未授权的原始输入。

## 4. 局部保源编辑

编辑操作文件的 `schema_version` 为 `source-preserving-edit/v1`，包含 `case_id` 和非空 `operations`。每项操作均需 `source.file` 与 `source.locator`。

`replace_text`：

```json
{
  "op": "replace_text",
  "target_id": "actual-entity-id",
  "expected": "Old source-backed label",
  "text": "New source-backed label",
  "source": {"file": "actual-source.pdf", "locator": "page 4, paragraph 2"}
}
```

`set_attribute` 只开放 `fill`、`stroke`、`stroke-width`、`opacity`，并可通过 `expected` 保护原值。目标必须解析到唯一元素。`replace_text` 的目标只能包含一个逻辑文本标签；复杂对象不能靠删除整组实现局部改名。

```bash
python3 scripts/diagram.py edit \
  --input "/app/work/original.svg" \
  --operations "/app/work/edit_operations.json" \
  --output "/app/output/schematic_edited.svg" \
  --report "/app/output/edit_report.json"
```

禁止原地覆盖 `--input`。脚本比较修改前后所有带稳定 ID 元素的标签、属性、直接文本和子元素序列；目标之外的改变会导致非零退出。编辑报告记录源/目标 SHA-256、变更元素和证据。由于 XML 序列化可能统一格式，保源指结构与对象保持不变，不保证无意义的空白和字节格式完全不变。

位图或普通展示型 PDF 本身不包含可恢复的图层。遇到这类输入时，只能区分直接文本修改与需要人工确认的重构，不能宣称恢复原图层。

## 5. 真实渲染和导出

```bash
python3 scripts/diagram.py render \
  --svg "/app/output/schematic.svg" \
  --png "/app/output/schematic.png" \
  --pdf "/app/output/schematic.pdf" \
  --report "/app/output/render_report.json" \
  --renderer auto \
  --require-font "Actual Installed Family"
```

自动顺序为 `rsvg-convert`、`cairosvg`、`libreoffice`、ImageMagick `convert`。每次回退及原因均记录，不静默替换工具。`rsvg-convert` 和 CairoSVG 支持显式 `--width-pixels`；LibreOffice 后端不能保证该像素宽度，因此遇到此参数会记录失败并进入下一后端。`--dpi` 只影响具备光栅化语义的输出，不能作为 SVG 的矢量质量证明。

PNG 检查签名、IHDR 和像素尺寸；PDF 检查 `%PDF-`、非空、页数，并在 `pdfinfo` 可用时实际打开。可用 `pdffonts` 时保留真实字体输出行；无字体行只会触发“可能栅格化”的警告，不能编造嵌入字体结论。ImageMagick 某些构建会遗漏 SVG marker 或栅格化 PDF 文本，所以仍须人工检查实际预览的箭头、抑制端点、裁切、文字和字体替换。导出命令失败时返回非零，已完成且验证过的另一种格式与 SVG 保留，报告状态为 partial。

显式 `--renderer none` 可用于模拟无渲染器，正常出图不应使用该选项。

## 6. `result.json` 初始化与核验

正式字段只来自当前案例的原始 `output_contract`。这里支持的明确结构是：

- `output_contract.fields` 为字段名数组、含 `name`/`key`/`field` 的对象数组，或“字段名→类型/描述”的映射；
- `required_fields`、`result_fields` 采用同类明确结构；
- `result.json`、`result_json` 或 `result` 下嵌套上述结构；
- 带 `properties` 的 JSON-Schema-like 声明。

其他结构会报错而不会猜测。初始化时先读取真实 `case_id`，尽量按原字段写入 `null` 或契约明确给出的默认值，同时标记 `status=partial` 和初始化不确定性：

```bash
python3 scripts/case_result.py init \
  --case "/input/case.json" \
  --result "/app/output/result.json"
```

如果契约缺失或结构未识别，初始化仍可留下带 `case_id` 的诚实 partial 文件并输出警告；`--require-contract` 可要求立即失败。该行为不表示契约核验通过。

完成图稿后，Agent 必须将真实产物、来源、修改和不确定性写回同一份 `result.json`，然后运行：

```bash
python3 scripts/case_result.py check \
  --case "/input/case.json" \
  --result "/app/output/result.json" \
  --output-root "/app/output" \
  --report "/app/output/result_check.json"
```

检查原字段是否齐全、`case_id` 是否一致、已声明的原始类型是否匹配、输出路径是否位于输出目录。complete/success 状态时，字段不得遗留无依据的 `null`，识别的产物路径必须存在；partial/failed 状态必须说明尚未完成的验证。`sources`、`evidence`、`provenance` 中的输入文件定位不会被误当作输出路径。

随包 `assets/synthetic_case.json` 是明确标注的合成测试契约，只证明脚本对一个自造输入的行为，不是本平台的正式契约。
