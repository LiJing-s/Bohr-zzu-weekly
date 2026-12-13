---
name: source-bound-scientific-diagrams
description: 从实际论文、装置清单、工艺描述和源数据建立可追溯的实体—关系规格，生成或局部保源编辑真实可编辑 SVG，并渲染核验 PNG/PDF。适用于实验装置、操作顺序、材料/能量/信息流向、技术路线、机制链条和因果/时序示意图；不用于统计方法选择、数值拟合、实验方案科学性裁判、海报插画或论文排版。
---

# 来源约束的科研关系图生成与保源编辑

## 何时使用

当任务要求依据实际材料新建实验装置图、流程图或技术路线图，或者修改已有 SVG 中的指定标签、颜色或图元时使用本 Skill。每个关键实体和关系必须有可定位来源；交付必须包含可编辑源文件、真实渲染预览、来源/修改记录和结构化状态。

若输入只有栅格图或 PDF，可提取任务明确允许的内容，但不得宣称恢复了原文件的图层。若任务要求 Office 等本 Skill 未实现的格式，按实际 `output_contract` 和环境声明工具完成，并生成真实预览；不得改扩展名冒充目标格式。

## 输入、目录与预算

- 原始输入：`/input/case.json`、`/input/task.md` 以及实际提供的论文、数据、草图和其他材料。
- 工作文件：`/app/work`。
- 最终交付：`/app/output`。
- 先读取实际 `output_contract`，不得根据文件名、领域标签或本 Skill 的示例推测正式输入、字段或科学内容。
- 最多 64 次模型请求、900 秒；单次响应含推理不超过 16384 tokens。尽早保存关系规格、可编辑 SVG 和 `partial` 结果，再增量完善。

未指定文件名时采用 `relationship-spec.json`、`diagram.svg`、`diagram.png`、`diagram.pdf`、`render-report.json`、`edit-report.json` 和 `result.json`；指定时严格使用原契约名称。

## 依赖与能力探测

核心脚本 `scripts/diagram_skill.py` 只需要 Python 3.10+ 标准库，不联网、不安装软件。渲染后端按 `cairosvg` Python 模块、`rsvg-convert`、Inkscape、ImageMagick `convert` 的顺序探测；也可显式指定。PDF/OCR 和字体工具以 `environment/resources.yaml` 及实际探测为准。

先运行：

    python3 scripts/diagram_skill.py probe \
      --font "Noto Sans CJK SC" \
      --out /app/work/tool-probe.json

不要把开发机器上的软件当作评测环境保证。没有渲染器、字体工具或所需依赖时，保留可编辑 SVG 和诚实部分结果，不得静默联网安装或改用未声明工具。

## 工作流程

### 1. 读取来源并建立关系规格

完整阅读任务和实际材料。提取实体、属性、接口、连接、方向、层级、分组、时序、数值与单位。每个节点和边设置稳定 ID，并记录来源文件及页码、表格/单元格、段落或其他定位信息。不得新增来源中不存在的部件、接口、物质、数值或关系；材料缺失、来源冲突和无法判断分别记录。

将结果写为 `/app/work/relationship-spec.json`，结构见 [规范 Schema](references/relationship-spec.schema.json)。核心形式：

- `schema_version`：固定为 `source-bound-diagram/v1`。
- `case_id`、`title`：来自实际案例和任务。
- `nodes[]`：`id`、`label`、`kind`、`group`、`layer`、`source`；`source` 至少包含 `file` 和 `locator`。
- `edges[]`：`id`、`source`、`target`、`relation`、`evidence`；`evidence` 至少包含 `file` 和 `locator`。
- `canvas`：仅在任务明确尺寸时设置；尺寸不足会失败，不自动缩小科学内容。

关系词汇不得混用：`connection` 表示无方向连接，`material` 表示物料流向，`activation` 为绿色箭头，`inhibition` 为红色 T 形端，`causal` 表示因果，`correlation` 为虚线相关，`contains` 表示包含，`parallel` 表示并列，`upstream` 表示上下游，`sequence` 表示步骤时序。任务指定主要生物学来源（例如 figure03）时以实际指定来源为准；图表编辑读取实际源数据，保持分类、颜色、标记、图例、单位和数值映射一致。

### 2. 先保存可核验的部分结果

在生成和渲染前，根据实际案例起草结果 JSON。材料缺失或输出尚不完整时，状态必须为 `partial`，同时保存已完成的关系规格和不确定性。不要等到所有工作结束后才首次写 `/app/output`。

### 3A. 新建真实可编辑 SVG

    python3 scripts/diagram_skill.py validate \
      --spec /app/work/relationship-spec.json \
      --report /app/work/spec-validation.json

    python3 scripts/diagram_skill.py generate \
      --spec /app/work/relationship-spec.json \
      --out /app/output/diagram.svg \
      --report /app/output/generation-report.json

    python3 scripts/diagram_skill.py inspect \
      --svg /app/output/diagram.svg \
      --expect-spec /app/work/relationship-spec.json \
      --report /app/output/svg-inspection.json

生成器保留文本、分组、稳定 ID、来源属性和嵌入式关系规格，不嵌入栅格图。跨层或可能穿越非目标节点的连接会基于实际节点边界选择无碰撞曲线路由；找不到无碰撞路径时生成失败，而不是宣称图面正确。`possible_edge_crossings` 按实际直线/曲线采样计算，但仍只是几何启发式警告，须检查实际预览中的实体、方向、层级、图例、文字和数据映射。科学标签过长时拒绝静默截断，应调整分组、层级或画布后重试。

### 3B. 修改已有 SVG：只改目标元素

先解析源 SVG 并确定目标 XML ID。操作文件只使用：

- `replace_text`：替换指定 `<text>` 的文本；
- `set_attribute`：修改指定元素的 `fill`、`stroke`、`stroke-width`、`stroke-dasharray`、`opacity`、`font-size` 或 `font-family`。

    python3 scripts/diagram_skill.py edit \
      --input /app/work/original.svg \
      --operations /app/work/edit-operations.json \
      --out /app/output/diagram.svg \
      --report /app/output/edit-report.json

输入 SVG 及其输入/报告路径别名永不覆盖。可用 `expected_input_sha256` 锁定输入版本。脚本拒绝不存在的 ID、不允许的属性、XML ID 集合变化及非目标元素语义变化；保留注释、处理指令、无 ID 节点、既有 `tspan` ID 和非目标空白。修改生成图的标题或标签时同步更新嵌入式关系规格。禁止通过重新生成整图或栅格化完成局部编辑。

### 4. 真实渲染与导出核验

    python3 scripts/diagram_skill.py render \
      --input /app/output/diagram.svg \
      --out-dir /app/output \
      --png diagram.png \
      --pdf diagram.pdf \
      --report /app/output/render-report.json

任务指定字体时增加 `--font "实际字体名"`；fontconfig 发生替代或 SVG 未使用该字体会失败并保存报告。脚本检查 PNG 全部区块/CRC及像素解码、PDF 可解析性及非零页数。必须另外打开预览，检查裁切、重叠、字体替换、图例和画布边界；文件可打开不等于科学关系正确。矢量 SVG 不以光栅 DPI 作为质量证明。

渲染拒绝脚本、外部文件/网络引用和栅格嵌入，先在临时目录完成全部导出和校验，再发布产物。失败时 `render-report.json` 为 `partial`，源 SVG 保留；已存在但未经本次验证的旧产物不得冒充当前结果，不得复制旧预览或只写导出日志。

### 5. 结构化交付与契约校验

将最终关系规格复制到 `/app/output/relationship-spec.json`。根据实际 `output_contract` 准备草稿，再由脚本保留字段、核对 `case_id`、记录产物校验值：

    python3 scripts/diagram_skill.py finalize-result \
      --case /input/case.json \
      --draft /app/work/result-draft.json \
      --output-dir /app/output \
      --out /app/output/result.json \
      --status complete \
      --artifact editable_source=diagram.svg \
      --artifact png_preview=diagram.png \
      --artifact pdf_preview=diagram.pdf \
      --artifact relationship_spec=relationship-spec.json \
      --artifact render_report=render-report.json \
      --artifact svg_inspection=svg-inspection.json

契约解析支持 JSON Schema `properties`/`required`/类型/枚举/嵌套对象与数组约束、`fields` 字段映射和字段列表。草稿缺少内容字段时，字段以 `null` 保留；请求 `complete` 或缺少必需字段会非零退出并降为 `partial`。无法识别的契约结构会明确标记需要人工核验，不宣称字段完整。所有产物路径必须位于输出目录且重新通过格式检查，草稿自行声明的 `valid` 或哈希不被信任。

声明 `complete` 时必须提供 `editable_source`、`png_preview`、`pdf_preview`、`relationship_spec`、`render_report` 和 `svg_inspection` 六类角色。关系规格与案例 `case_id` 必须一致；SVG 检查报告和渲染报告必须绑定交付 SVG 的 SHA-256，PNG/PDF 哈希必须与渲染报告一致。否则结果降为 `partial` 并非零退出。

## 合成示例（非正式案例）

[合成方法材料](examples/synthetic_method.md)、[关系规格](examples/synthetic_spec.json)、[合成案例契约](examples/synthetic_case.json) 和 [结果草稿](examples/synthetic_result_draft.json) 完全为接口自测而构造，不描述真实实验，不是平台案例答案。

在 Skill 根目录运行以下命令可复现合成 SVG；输出目录含空格，且默认不覆盖已有文件：

    python3 scripts/diagram_skill.py generate \
      --spec examples/synthetic_spec.json \
      --out "/app/work/synthetic selftest/diagram.svg" \
      --report "/app/work/synthetic selftest/generation-report.json"

保源编辑示例使用 [源 SVG](examples/synthetic_edit_source.svg) 和 [局部操作](examples/synthetic_edit_operations.json)：

    python3 scripts/diagram_skill.py edit \
      --input examples/synthetic_edit_source.svg \
      --operations examples/synthetic_edit_operations.json \
      --out "/app/work/synthetic selftest/edited.svg" \
      --report "/app/work/synthetic selftest/edit-report.json"

示意输出是带稳定节点/边 ID、可编辑文字、关系图例和真实预览的 SVG/PNG/PDF，以及含来源、修改记录、校验值和不确定性的 `result.json`。合成自测仅证明软件行为，不证明正式案例通过或科学准确性。

## 异常处理

- 材料缺失：保存已完成内容，标记缺失材料及受影响元素，状态 `partial`。
- 来源冲突：保留冲突定位，不擅自选择有利版本；按任务给定的版本优先级处理。
- 数据与图例不符：停止宣告完成，修正实际数据映射或标记待确认。
- 无效关系规格：`validate` 非零退出，不生成 SVG。
- SVG 损坏：`inspect`/`edit` 非零退出，不伪造可编辑源文件。
- 缺字体或渲染失败：保留 SVG 和报告，状态 `partial`，不静默替换后端。
- 权限不足或路径含空格：所有路径作为独立参数传递；权限失败保留工作区结果并报告。
- 输出已存在：默认拒绝覆盖；只有确认是本次生成物时才使用 `--force`，不得覆盖原始输入。
- 预算不足：优先保留关系规格、可编辑 SVG、已有预览和 `partial` 的 `result.json`。

## 自查与限制

主体包可离线运行：

    python3 scripts/package_check.py --root . --stage main

自动布局适用于分层关系图，不保证复杂装置达到出版级排版；交叉检测和文本尺寸检查是启发式，不能替代实际预览与领域判断。保源编辑目前支持文本和限定样式属性，不支持任意几何重构。正式案例的科学准确性、相对基础 Agent 的增益和平台成绩只能由实际评测确定。
