---
name: source-grounded-scientific-diagrams
description: 从实际论文、数据表、草图或已有 SVG 生成并保源编辑科研流程、结构关系（含分组/容器层级、有向自动分层、按数值成比例的面积、上下标/化学式排版）、机制链条、因果/时序示意图，以及由实际 CSV/JSON 数据驱动的分组柱状/散点/折线图（柱状图基线归零、误差棒、显著性标注）；交付可编辑 SVG、真实 PNG/PDF、多面板图、图注草稿和契约化 result.json，并提供端到端编排、独立审计、一键自检及基础版/技能版同尺度增益对照；不用于统计方法选择、海报封面、艺术插画、论文正文写作或脱离来源的装饰性配图。
---

# 来源约束的科研示意图生成与保源编辑

## 目标与边界

把实际来源材料转换为可核对、可继续编辑、可真实渲染的科研图稿。核心不是装饰，而是实体、关系方向、层级、图例、数值和单位与来源一致。适用于科研流程、结构关系、机制链条、因果/时序示意图，以及已有 SVG 图表的局部保源编辑。

不选择统计方法，不把相关改写为因果，不根据领域印象补充基因、蛋白、药物、浓度、时间点、样本量或单位。位图和普通 PDF 的重构不等于恢复原始图层。复杂自由绘制、专业 CAD 和未知期刊合规仍需相应工具与人工判断。

## 输入、输出与目录

正式运行时：

- 读取 `/input/case.json`、`/input/task.md`、原始 `output_contract` 和实际提供的全部材料；读取可用时的 `environment/resources.yaml`。
- 论文、数据、草图、PDF 和已有 SVG 是事实来源。`figure03` 等任务指定主要生物学来源时，以实际指定来源为准。
- 中间解析、OCR 文本和调试文件放入 `/app/work`。
- 可编辑 SVG、PNG/PDF、关系规格副本、来源/修改/导出验证记录和 `result.json` 放入 `/app/output`。
- 未指定名称时使用 `figure.svg`、`figure.png`、`figure.pdf`、`relation_spec.json` 和 `validation/`；原契约指定名称时以原契约为准。
- 本 Skill 在平台位于 `/skills/weekly-skill`。本地调用时把 `SKILL_DIR` 设为本目录。

所有脚本非交互运行，失败非零退出。默认拒绝覆盖已有输出；只有确认是本次生成文件后才用 `--force`。不得覆盖原始输入。

## 必须执行的流程

### 1. 探测环境并尽早保存部分结果

枚举实际输入，记录文件类型、版本和 SHA-256。探测 `python3`、字体发现、SVG 渲染器、`pdfinfo`、`pdftoppm` 及任务需要的 PDF/OCR 工具；只使用资源清单声明且实际可用的软件，不静默联网安装。详见 [references/runtime_and_validation.md](references/runtime_and_validation.md)。

```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/result_contract.py" init \
  --case "/input/case.json" \
  --out "/app/output/result.json"
```

若 `output_contract` 是独立 JSON，增加 `--contract "/input/path/to/output_contract.json"`。若初始化报告缺契约，保留已写出的 partial 文件，重新读取题面定位原契约；不得自行猜测字段替代它。

### 2. 解析来源并建立关系规格

逐页/逐表读取实际材料，提取实体、属性、关系类型、方向、层级、时序、分组、数值和单位。绘图前写 `/app/work/relation_spec.json`，并将同一规格复制到 `/app/output/relation_spec.json`。每个关键节点和关系必须有稳定 ID、`file` 和 `locator`。规格结构与关系语义见 [references/specification.md](references/specification.md)。

图表任务必须读取实际源数据，逐项核对分类、颜色、标记、图例、单位和数值映射。不能用演示数据替代正式输入。抽取到原句或成功导出只是技术检查，不等于科学关系正确。

### 3A. 新生成：由规格产生真实结构化 SVG

```bash
python3 "$SKILL_DIR/scripts/spec_to_svg.py" \
  --spec "/app/work/relation_spec.json" \
  --out "/app/output/figure.svg" \
  --validation-report "/app/output/validation/spec.json"
```

脚本验证 ID、端点、证据、分类映射、边界、节点重叠和文本容量。激活、抑制、因果、相关、包含、并列、上下游和时序使用不同符号；关系端符号为显式矢量路径，文字保留为 `<text>/<tspan>`。

节点可用 `size_value` + `size_unit` 声明一个正实数与其单位：脚本让非分组节点面积按该数值成比例（面积 ∝ 数值），并在节点内显示“数值 单位”，用于表达丰度、通量等相对比例；缺少单位或数值非正都会失败。节点标签支持 `~下标~` 与 `^上标^` 标记（如 `Ca^2+^`、`H~2~O`），以子/上标 tspan 呈现，仍保持可编辑文本。

可选 `groups` 声明容器/分区：每个组有 `id`、`label`、`members` 和来源，成员节点在容器内纵向排布，容器以虚线边界绘制，脚本检查成员落在组边界内、组间不重叠、节点最多属于一个组。`contains` 关系应优先配合组边界表达层级。

当节点未给显式坐标/层级且有向关系构成无环图时，脚本按拓扑排序自动把上游放在左、下游放在右，让“上游→下游、因果、时序”方向不只由箭头符号承担。检测到有向环时不强行排向，回退网格布局并在 `warnings` 中注明。

### 3B. 已有 SVG：只修改任务目标

先解析源 SVG，列出目标 ID、原值和证据。把操作写入 `/app/work/edits.json`：

```bash
python3 "$SKILL_DIR/scripts/edit_svg.py" \
  --input "/input/path/to/source.svg" \
  --operations "/app/work/edits.json" \
  --out "/app/output/figure.svg" \
  --report "/app/output/validation/edit.json"
```

仅修改目标文本或白名单属性。`expected` 用于防止旧值不匹配；非目标元素变化会失败。不得栅格化后伪装成可编辑 SVG，不得把局部改标签变成整张重画。只有位图/PDF 时，标出需人工确认的重构内容。

### 3C. 源数据图表：由实际 CSV/JSON 生成并核对图例

图表任务先读取实际数据文件（CSV 表头或 JSON 记录数组），再运行：

```bash
python3 "$SKILL_DIR/scripts/plot_chart.py" \
  --data "/input/path/to/data.csv" \
  --config "/app/work/chart_config.json" \
  --presets "$SKILL_DIR/assets/presets.json" \
  --out "/app/output/figure.svg" \
  --report "/app/output/validation/chart.json"
```

`chart_config.json` 指定 `chart_type`（`bar`/`dot`/`line`）、`x_field`、`y_field`、可选 `category_field`、轴标签、单位和 `source`。柱状图默认基线为 0（避免截断纵轴误导），可用 `baseline` 覆盖；`error_field`（对称误差）或 `ci_low_field`/`ci_high_field`（置信区间）声明误差棒，误差必须非负且区间包含中心值；`significance` 数组声明两两比较的显著性标注（`ns`/`*`/`**`/`***`，配对必须是实际存在的 x 分类）。脚本只渲染数据中实际存在的分类：图例严格等于数据系列；提供 `color_map` 时必须覆盖每个实际系列，缺类即失败；`marker_map` 缺失项按预设确定性补全。数值列必须可解析为有限数。生成后仍需按第 5 节核对坐标映射、单位、基线和误差。

### 3D. 端到端编排（可选）

`run_pipeline.py` 把“规格/编辑 → SVG → 真实渲染 → result.json 契约”串成一条非交互命令，失败即非零退出：

```bash
python3 "$SKILL_DIR/scripts/run_pipeline.py" \
  --case "/input/case.json" \
  --spec "/app/work/relation_spec.json" \
  --output-dir "/app/output" \
  --work-dir "/app/work" \
  --formats png,pdf --png-width 1600 --renderer auto \
  --report "/app/output/validation/pipeline.json"
```

`--edit` 与 `--input-svg` 用于保源编辑路径；脚本写入真实产物哈希和 `partial` 结果，但科学与视觉复核仍由第 5 节完成。

### 3E. 多面板合成与子图编号

多张子图拼成一张时用 `compose_panels.py`，每个面板按 `translate+scale` 展平到同一画布，保留可编辑文本并给每个面板加 A/B/C 标签：

```bash
python3 "$SKILL_DIR/scripts/compose_panels.py" \
  --inputs "/app/output/figure.svg,/app/output/chart.svg" \
  --labels A,B --title "Figure 1" \
  --out "/app/output/composed.svg" \
  --report "/app/output/validation/compose.json"
```

面板局部 ID 会加面板前缀避免冲突，标签顺序必须唯一。合成后仍需按第 5 节对整图目检。

### 3F. 独立图稿审计与一键自检

`audit_figure.py` 不从生成器报告取结论，而是由来源重新推导“图里必须有什么”并逐元素比对（关系图：节点/关系/组/端点/方向符号；图表：图例序列、数据点数与数据行一致），还可核对 `result.json` 产物哈希。任何缺失/篡改都非零退出：

```bash
python3 "$SKILL_DIR/scripts/audit_figure.py" \
  --svg "/app/output/figure.svg" \
  --source "/app/work/relation_spec.json" \
  --report "/app/output/validation/audit.json"
```

`selfcheck.py` 一键运行全部内置合成示例与审计，作为打包前的回归自检。

需要证明相对基础 Agent 的增益时，用 `compare_outputs.py` 对两份**实际产生的**输出应用同一机检尺度：来源一致性 50、SVG 可编辑性 20、声明交付物 20、产物哈希可复现性 10。两侧必须共享来源规格/数据与导出契约；可另传双方实测的耗时、人工修改数、模型请求数和渲染尝试数。该分数不是科学正确性或平台成绩，相同文件对照得到 0 分差只能验证工具确定性。完整对照协议见 [references/gain_verification.md](references/gain_verification.md)。

### 3G. 图注草稿

多面板图完成后可用 `generate_caption.py` 生成图注草稿。它只陈述能从 manifest 与来源推导的结构事实（面板标签、实体/关系数、关系类型、系列、单位、误差棒与显著性是否存在），绝不编造科学解释，并显式标注“需作者核对”：

```bash
python3 "$SKILL_DIR/scripts/generate_caption.py" \
  --manifest "/app/work/figure_manifest.json" \
  --out "/app/output/caption.md" \
  --report "/app/output/validation/caption.json"
```

manifest 的 `panels` 每项指向关系规格（`spec`）或图表配置＋数据（`config`+`data`），相对路径按 manifest 所在目录解析。

### 4. 从本次 SVG 实际渲染 PNG/PDF

```bash
python3 "$SKILL_DIR/scripts/render_and_verify.py" \
  --svg "/app/output/figure.svg" \
  --out-dir "/app/output" \
  --name figure \
  --formats png,pdf \
  --png-width 1600 \
  --renderer auto \
  --font "已探测的字体族" \
  --require-font \
  --report "/app/output/validation/export.json"
```

按任务调整像素宽度、字体和格式。脚本支持 `rsvg-convert`、`cairosvg`、`inkscape`、`convert` 的显式探测，不假定其中任何一个必然存在。PNG/PDF 必须来自本次 SVG。PDF 页数和第一页可渲染性由 `pdfinfo`/`pdftoppm` 实际检查；工具缺失即保留 SVG 和 partial 结果，不声称导出验证成功。

### 5. 科学图面与视觉复核

同时核对：

- 实体名称、属性、数值、单位和来源定位；
- 每个关系的类型、方向、层级、分组与时序；
- 图例项、分类数、颜色、形状、坐标和子图编号；
- 实际 PNG 与 PDF 页面中的裁切、重叠、文字溢出、箭头错接、无意义交叉和字体替换。

字号、线宽、尺寸、分辨率和色彩按任务或期刊要求核验。矢量格式没有固定光栅 DPI 时，不把“设置 DPI”当作质量证明。若发现符号未显示、箭头方向不清或字体替换，修改源 SVG/规格并重新渲染；不要只修改日志。

### 6. 增量更新并验证结构化交付

在 `result.json` 中保留原 `output_contract` 的全部字段和正确 `case_id`，并维护 `artifacts`、`sources`、`uncertainties`、`change_records`、`export_checks`、`input_checksums`、`errors`。文件路径相对于 `/app/output`，SHA-256 必须来自本次文件。材料缺失、来源冲突、无法判断和工具失败分别记录。

```bash
python3 "$SKILL_DIR/scripts/result_contract.py" validate \
  --case "/input/case.json" \
  --result "/app/output/result.json" \
  --output-root "/app/output" \
  --report "/app/output/validation/result.json"
```

有独立契约文件时同样传 `--contract`。只有科学内容和图面已核对、所要求 SVG/PNG/PDF 均真实存在、路径与校验值通过、没有未解决错误或不确定性时，才把状态改为 `complete`。否则保持 `partial` 并明确剩余问题。

## 异常处理与预算

- 来源缺失或冲突：保存规格和已有 SVG，记录定位及影响，不强行补全。
- 数据与图例不符：停止完成态，列出具体差异。
- 字体缺失、SVG 损坏、目标 ID 不唯一、渲染或 PDF 检查失败：保留可编辑源与报告，非零退出，不静默替换后宣称成功。
- 权限不足：只写授权的 `/app/work` 和 `/app/output`，记录失败路径。
- 路径含空格：命令参数全部使用双引号。
- 重复运行：默认不覆盖；`--force` 只用于本次生成产物。
- 预算不足：优先保留 partial 结果、关系规格、SVG、已有预览和验证记录，停止非必要美化。

运行预算为 64 次模型请求、900 秒、单次响应含推理最多 16384 tokens。复用确定性脚本，避免重复抽取、重复渲染和无目标调试。

## 合成示例 / 示意（非正式案例）

`assets/synthetic_source.md` 标注 S1–S7 全部为合成示例。`synthetic_relation_spec.json` 定义 Signal S、Mediator M、Response R、Control C 之间的激活、因果、抑制和相关关系；`synthetic_grouped_spec.json` 定义两个合成容器分区；`synthetic_directed_spec.json` 验证有向分层；`synthetic_size_spec.json` 验证相对比例和上下标；`synthetic_chart.csv` 与 `synthetic_chart_config.json` 是六行演示数据。这些内容仅测试接口，不是真实生物学结论。

```bash
SKILL_DIR="/path/to/source-grounded-scientific-diagrams"
mkdir -p "/app/work/synthetic" "/app/output/synthetic"
python3 "$SKILL_DIR/scripts/result_contract.py" init \
  --case "$SKILL_DIR/assets/synthetic_case.json" \
  --out "/app/output/synthetic/result.json"
python3 "$SKILL_DIR/scripts/spec_to_svg.py" \
  --spec "$SKILL_DIR/assets/synthetic_relation_spec.json" \
  --out "/app/output/synthetic/figure.svg" \
  --validation-report "/app/output/synthetic/spec-validation.json"
python3 "$SKILL_DIR/scripts/edit_svg.py" \
  --input "$SKILL_DIR/assets/synthetic_edit_input.svg" \
  --operations "$SKILL_DIR/assets/synthetic_edit_operations.json" \
  --out "/app/output/synthetic/edited.svg" \
  --report "/app/output/synthetic/edit-report.json"
python3 "$SKILL_DIR/scripts/render_and_verify.py" \
  --svg "/app/output/synthetic/figure.svg" \
  --out-dir "/app/output/synthetic" \
  --name figure --formats png,pdf --renderer auto \
  --report "/app/output/synthetic/export-report.json"
python3 "$SKILL_DIR/scripts/plot_chart.py" \
  --data "$SKILL_DIR/assets/synthetic_chart.csv" \
  --config "$SKILL_DIR/assets/synthetic_chart_config.json" \
  --presets "$SKILL_DIR/assets/presets.json" \
  --out "/app/output/synthetic/chart.svg" \
  --report "/app/output/synthetic/chart-report.json"
python3 "$SKILL_DIR/scripts/spec_to_svg.py" \
  --spec "$SKILL_DIR/assets/synthetic_grouped_spec.json" \
  --out "/app/output/synthetic/grouped.svg" \
  --validation-report "/app/output/synthetic/grouped-report.json"
python3 "$SKILL_DIR/scripts/spec_to_svg.py" \
  --spec "$SKILL_DIR/assets/synthetic_directed_spec.json" \
  --out "/app/output/synthetic/directed.svg" \
  --validation-report "/app/output/synthetic/directed-report.json"
python3 "$SKILL_DIR/scripts/spec_to_svg.py" \
  --spec "$SKILL_DIR/assets/synthetic_size_spec.json" \
  --out "/app/output/synthetic/size.svg" \
  --validation-report "/app/output/synthetic/size-report.json"
python3 "$SKILL_DIR/scripts/compose_panels.py" \
  --inputs "/app/output/synthetic/figure.svg,/app/output/synthetic/chart.svg" \
  --labels A,B --title "Synthetic composed figure" \
  --out "/app/output/synthetic/composed.svg" \
  --report "/app/output/synthetic/compose-report.json"
python3 "$SKILL_DIR/scripts/audit_figure.py" \
  --svg "/app/output/synthetic/figure.svg" \
  --source "$SKILL_DIR/assets/synthetic_relation_spec.json" \
  --report "/app/output/synthetic/audit-report.json"
python3 "$SKILL_DIR/scripts/generate_caption.py" \
  --manifest "$SKILL_DIR/assets/synthetic_caption_manifest.json" \
  --out "/app/output/synthetic/caption.md" \
  --report "/app/output/synthetic/caption-report.json"
python3 "$SKILL_DIR/scripts/compare_outputs.py" \
  --baseline-svg "/app/output/synthetic/figure.svg" \
  --candidate-svg "/app/output/synthetic/figure.svg" \
  --source "$SKILL_DIR/assets/synthetic_relation_spec.json" \
  --report "/app/output/synthetic/comparison-report.json"
```

示意输出为可编辑关系 `figure.svg`、真实渲染的 `figure.png`/`figure.pdf`、只改 `label-control` 的 `edited.svg`、由六行带误差数据生成的零基线柱状 `chart.svg`（含误差棒与显著性星号）、带容器分区的 `grouped.svg`、自动左→右排布的有向 `directed.svg`、按数值成比例并含上下标标签的 `size.svg`、带 A/B 标签的 `composed.svg`、图注草稿 `caption.md`、审计/对照报告和初始 partial `result.json`。一键回归用 `scripts/selfcheck.py`。渲染是否成功以实际环境和报告为准。

## 自查与限制

提交前检查 frontmatter、相对引用、脚本语法、UTF-8、文件数量/大小、无符号链接、无缓存/凭据/个人绝对路径。运行时检查规格与分组边界、有向分层方向、SVG 结构、非目标差异、图表图例与数据系列一致、颜色映射覆盖、柱状图基线归零与误差棒数值/区间校验、显著性配对有效、多面板标签唯一与真实渲染、图注草稿只含可推导事实、独立审计（图↔来源↔产物哈希）、真实导出、文件魔数、PNG 尺寸、PDF 页数与可打开性、结果字段和校验值，以及 `selfcheck.py` 是否一键通过。合成示例不证明正式案例通过，不证明基础 Agent 对照增益，也不替代科学准确性判断。
