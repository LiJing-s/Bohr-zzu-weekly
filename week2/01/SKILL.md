---
name: source-grounded-scientific-diagrams
description: 从实际论文、数据、草图或已有 SVG 生成并保源编辑科研流程、结构关系、机制链条、因果/时序示意图及源数据驱动图表，交付带来源定位的可编辑 SVG、真实 PNG/PDF 导出和契约化 result.json；不用于统计方法选择、海报封面、艺术插画、论文正文写作或脱离来源的装饰性配图。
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

`assets/synthetic_source.md` 和 `assets/synthetic_relation_spec.json` 定义 Signal S、Mediator M、Response R、Control C 之间的合成激活、因果、抑制和相关关系。这些内容仅测试接口，不是真实生物学结论。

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
```

示意输出为可编辑 `figure.svg`、真实渲染的 `figure.png`/`figure.pdf`、只改 `label-control` 的 `edited.svg`、三份验证报告和初始 partial `result.json`。渲染是否成功以实际环境和报告为准。

## 自查与限制

提交前检查 frontmatter、相对引用、脚本语法、UTF-8、文件数量/大小、无符号链接、无缓存/凭据/个人绝对路径。运行时检查规格、SVG 结构、非目标差异、真实导出、文件魔数、PNG 尺寸、PDF 页数与可打开性、结果字段和校验值。合成示例不证明正式案例通过，不证明基础 Agent 对照增益，也不替代科学准确性判断。
