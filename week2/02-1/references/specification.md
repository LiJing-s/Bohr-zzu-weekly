# 确定性 CLI 与规格说明

脚本入口：`scripts/scientific_figure.py`。脚本本身仅使用 Python 3 标准库。PNG/PDF 渲染需要运行时实际发现的外部工具；`fc-match` 用于字体发现，`pdfinfo` 用于 PDF 可打开性和页数检查。不得假设这些工具一定存在。

查看接口：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py --help
python /skills/weekly-skill/scripts/scientific_figure.py chart --help
```

## 1. 输入清点与尽早 partial

```bash
python /skills/weekly-skill/scripts/scientific_figure.py inspect \
  --case /input/case.json --input-root /input \
  --output /app/work/input-inventory.json

python /skills/weekly-skill/scripts/scientific_figure.py init-result \
  --case /input/case.json --output /app/output/result.json
```

`init-result` 支持以下 `output_contract` 形式：

- JSON Schema 风格 `properties`；
- `fields` 对象或字段数组；
- 字段名数组；
- `required` 字段数组。

它保留全部可提取字段，写入真实 `case_id` 和 `status=partial`。`additionalProperties=false` 时不加入契约外字段，并要求闭合契约至少包含运行必需的 `case_id` 与 `status`。字符串型的 `uncertainty`/`limitations` 保持字符串，数组型才初始化为说明数组；契约结构不受支持时命令失败，此时应根据实际契约手动创建诚实的 partial 结果，不得猜字段。完成前更新来源、产物、修改和不确定性。

## 2. 数据图表

### 来源

`source.path` 相对于规格 JSON 所在目录解析，也可使用案例实际绝对路径。支持：

- UTF-8 CSV，首行为字段名；映射中的 `row_number` 包含表头，首条数据为第 2 行；
- JSON 对象数组，或包含 `data` 对象数组的 JSON；映射使用从零开始的 `array_index`。

可选 `source.sha256` 在生成前锁定来源版本。脚本不会修改源文件。

### bar、line、scatter 规格

```json
{
  "case_id": "actual-case-id",
  "source": {"path": "actual-data.csv", "sha256": "optional-real-sha256"},
  "chart": {
    "type": "bar",
    "title": "Actual source-derived title",
    "x": {"field": "group", "label": "Group", "order": ["Control", "Treatment"]},
    "y": {"field": "response", "label": "Response", "unit": "a.u.", "min": 0},
    "series": {"field": "condition", "order": ["A", "B"]},
    "error": {"field": "se", "meaning": "standard error supplied in source"},
    "sample_size": {"field": "n"},
    "significance": {"field": "sig", "meaning": "symbols supplied in source; not recomputed"}
  },
  "style": {"font_family": "Noto Sans CJK SC", "width": 960, "height": 600},
  "output_stem": "figure",
  "export": {"formats": ["png", "pdf"], "png_width": 1920}
}
```

- `bar` 的 x 为分类；`line` 和 `scatter` 的 x 为数值。
- `series`、`error`、`sample_size` 和 `significance` 可省略；存在时字段必须真实存在。`sample_size` 默认进入 mapping，不自动决定图面展示位置；若任务要求图面或图注显示 n，Agent 必须另加有依据的可编辑标注并复核。
- `x.order` 和 `series.order` 必须恰好覆盖实际观察值，防止静默漏类。
- `y.min`/`y.max`、`x.min`/`x.max` 是可选显示范围；若截断数据或误差线，命令失败。生成时还会估算单行文字及旋转后的画布边界，无法容纳的长标签会非零拒绝；应调整画布/边距或有依据地简化、换行，不接受静默裁切。
- 误差值必须是非负有限数。脚本不重算误差或显著性。
- 可复用默认样式在实际使用的 `assets/default_style.json`；`style` 覆盖同名配置。

### heatmap 规格

```json
{
  "case_id": "actual-case-id",
  "source": {"path": "actual-matrix-long.csv"},
  "chart": {
    "type": "heatmap",
    "title": "Actual heatmap",
    "row": {"field": "row_name", "label": "Row"},
    "column": {"field": "column_name", "label": "Column"},
    "value": {"field": "intensity", "label": "Intensity", "unit": "a.u."},
    "show_values": true
  },
  "output_stem": "heatmap",
  "export": {"formats": ["png", "pdf"], "png_width": 1920}
}
```

热图采用长表，每行对应一个单元格；重复或缺失单元格会失败。`style.heatmap_low` 和 `style.heatmap_high` 使用 `#RRGGBB`。

### 调用与输出

```bash
python /skills/weekly-skill/scripts/scientific_figure.py chart \
  --spec '/app/work/actual figure.json' \
  --output /app/output --work /app/work
```

输出以 `output_stem` 命名：

- `.svg`：真实可编辑矢量图；
- `.mapping.json`：来源版本、源行字段、稳定图元 ID、几何、颜色、尺度、字体和科学复核提示；
- `.png`、`.pdf`：请求格式的真实导出；
- `.export.json`：实际渲染器、命令返回、尺寸、PDF 页数、校验值及失败；
- `script-status.json`：本次脚本状态。

默认拒绝覆盖已有同名 SVG/导出。仅对本次生成物明确使用 `--overwrite`。`--strict-font` 在字体不能确认时保留 SVG/mapping 并非零退出。

## 3. 关系、机制与流程示意图

```json
{
  "case_id": "actual-case-id",
  "source_materials": [{"file": "actual-paper.pdf", "sha256": "real-hash"}],
  "diagram": {
    "title": "Source-bound mechanism",
    "width": 900,
    "height": 520,
    "nodes": [
      {"id": "entity-a", "label": "Entity A", "x": 150, "y": 180,
       "evidence": {"file": "actual-paper.pdf", "page": 3, "locator": "paragraph 2"}}
    ],
    "edges": [
      {"id": "a-activates-b", "source": "entity-a", "target": "entity-b",
       "type": "activation", "evidence": {"file": "actual-paper.pdf", "page": 3}}
    ]
  },
  "output_stem": "mechanism",
  "export": {"formats": ["png", "pdf"], "png_width": 1800}
}
```

节点坐标为中心坐标，宽高可分别用 `width`/`height` 覆盖。节点 ID 和边 ID 只能含安全 ASCII 字符。支持的关系类型见 `references/method.md`。不支持的自交边、未知节点、越界节点和溢出标签会失败，不会自动补造布局或科学内容。

```bash
python /skills/weekly-skill/scripts/scientific_figure.py diagram \
  --spec /app/work/mechanism.json --output /app/output --work /app/work
```

## 4. 已有 SVG 的局部保源编辑

```json
{
  "case_id": "actual-case-id",
  "input_svg": "actual-editable.svg",
  "output_stem": "edited-figure",
  "changes": [
    {"id": "label-a", "action": "set_text", "value": "Source-supported label",
     "evidence": {"file": "task.md", "locator": "requested label"}},
    {"id": "label-a", "action": "set_attribute", "name": "font-family",
     "value": "Noto Sans CJK SC", "evidence": {"reason": "actual font discovery"}},
    {"id": "bar-a", "action": "set_attribute", "name": "fill", "value": "#ED7D31"}
  ],
  "export": {"formats": ["png", "pdf"], "png_width": 1920}
}
```

```bash
python /skills/weekly-skill/scripts/scientific_figure.py edit \
  --spec /app/work/edit.json --output /app/output --work /app/work
```

`.changes.json` 记录输入/输出 SHA-256、每项 before/after、证据、目标 ID 和非目标语义快照。输入 SVG 不会被覆盖。容器节点不可作为属性编辑目标，以免非目标后代被连带修改。默认不允许改 `id`、根 `width`/`height`、`viewBox`、坐标、`transform` 或 CSS 几何/transform；确有几何修改依据时对相应变更设置 `allow_geometry=true`。`set_text` 会替换目标文字内部的旧 tspan，以保持可见文字与修改一致。严格字体检查支持从祖先元素继承的 `font-family` 或 `style` 字体。

## 5. 渲染、验证与视觉复核

生成命令已可按规格导出。也可单独真实渲染：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py render \
  --svg /app/output/figure.svg --output /app/output --stem figure \
  --format png --format pdf --png-width 1920
```

PNG 渲染按顺序发现 CairoSVG、librsvg、Inkscape、ImageMagick；PDF 还包括 LibreOffice。仅使用实际存在的工具，不联网安装。LibreOffice 在输出文件系统的临时目录工作，避免跨文件系统移动失败。

```bash
python /skills/weekly-skill/scripts/scientific_figure.py verify \
  --svg /app/output/figure.svg \
  --mapping /app/output/figure.mapping.json \
  --png /app/output/figure.png --pdf /app/output/figure.pdf \
  --export /app/output/figure.export.json --case-id actual-case-id \
  --output /app/output/figure.verification.json
```

`verify` 返回 0 只表示自动检查无错误；此时视觉状态仍为 `not_performed`，`complete=false`。有 PNG/PDF 时必须提供对应 export 报告（默认读取与 SVG 同 stem 的 `.export.json`），其 SVG 路径/SHA-256、导出件路径/SHA-256 必须一致。含 `data-source-row` 或 `data-relation` 的来源图元必须提供 mapping，数据 mapping 不能为空，SVG 数据图元必须全部反向出现在 mapping 中。只有不含这些图元的既有 SVG 编辑可以省略 mapping，此时使用 `--case-id` 提供案例标识，并由 verify 默认读取同 stem 的 `.changes.json`，或用 `--changes` 显式指定。变更记录必须包含非空修改、当前输出 SVG 路径/SHA-256、匹配的案例 ID 和 `non_target_semantic_unchanged=true`。同时具有来源图元的编辑应同时传 mapping 与 `--changes`。核验还会检查单行文字（含支持旋转形式）的画布边界。实际查看 PNG 和 PDF 页面后：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py review \
  --verification /app/output/figure.verification.json \
  --status pass \
  --notes '写明实际查看的文件及裁切、重叠、字体、图例、方向和映射检查结果'
```

有问题时使用 `partial` 或 `fail` 并写明问题，不得为通过验证而虚记 pass。

## 6. result.json 验证

```bash
python /skills/weekly-skill/scripts/scientific_figure.py validate-result \
  --case /input/case.json --result /app/output/result.json \
  --output-root /app/output \
  --verification /app/output/figure.verification.json \
  --output /app/work/result-contract-check.json
```

检查全部可提取契约字段、JSON Schema 类型/enum/嵌套 required/additionalProperties、正确 `case_id`、状态、声明输出路径及目录边界。路径扫描覆盖 `artifacts`、`outputs`、`deliverables`、`files` 容器及常见顶层导出字段，识别 `path`、`file`、`filename` 等路径键。partial/failed 必须有非空白限制或错误说明。complete 还要求非空来源、自动与视觉验证，以及结果中 SVG、PNG、PDF、export 报告与 verification 的路径和 SHA-256 逐项一致；来源图元被要求 mapping 时，结果声明的 mapping 也必须匹配 verification；保源编辑的 `.changes.json` 同样必须声明并匹配，旧 verification 缺少变更证据时需要重新核验。`partial` 可以包含真实限制，但已声明的文件路径必须存在且位于 `output_root` 内。不要为了让检查通过而删除缺失文件字段或改写契约。

路径和校验值记录是正常运行的一致性证据，不是抗恶意伪造的数字签名。如果威胁模型包含攻击者任意改写 export/verification JSON，需要额外的可信执行或签名机制。

## 7. 合成示例自测

以下仅生成合成示例，不读取正式案例：

```bash
python /skills/weekly-skill/scripts/selftest.py \
  --root '/app/work/synthetic selftest new'
```

`--root` 必须是新目录。测试覆盖分组柱状图、热图、关系符号、SVG 保源编辑、PNG/PDF、缺列、缺字体、无效关系、损坏 SVG、重复运行、含空格路径及 partial/complete 契约门槛。自测脚本不会把视觉状态自动写成 pass；Agent 必须另行查看真实渲染。
