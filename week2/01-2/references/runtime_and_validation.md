# 运行时、契约与验证规则

## 1. 目录与首次写入

正式案例运行时，只读输入位于 `/input`，工作文件位于 `/app/work`，最终结果位于 `/app/output`。先读取 `/input/case.json`、`/input/task.md`、实际提供的论文、数据、草图和可编辑源文件，再枚举 `/input` 与可用资源清单。不要根据文件名、学科标签或示例推断正式材料内容。

读取原始 `output_contract`。若它是独立 JSON 文件，直接传给 `--contract`；若嵌入 `case.json`，脚本自动读取 `output_contract`。支持 JSON Schema 对象（`properties`）、`fields` 列表/映射、字段名列表或字段到类型/模式的映射。其他结构无法可靠机械展开时，Agent 必须原样读取并人工建立字段清单，不能改字段名或省略字段。

首次绘图前运行 `result_contract.py init`，写出 `status=partial` 的 `/app/output/result.json`。若契约缺失，脚本仍保存部分结果并以非零状态报告 `output_contract_missing`。之后增量更新同一文件；每次更新保留已有错误和不确定性，直到实际解决。

## 2. 工具与依赖

确定性脚本只使用 Python 3 标准库。不得静默联网安装依赖。按 `environment/resources.yaml` 和实际运行环境探测命令及版本：

- `python3`：输入清点、规格、分组、SVG、数据图表、编排、契约与魔数检查。
- `scripts/inspect_inputs.py`：清点实际输入并计算哈希，摘要 SVG/CSV/JSON 结构；仅在 `pdftotext` 实际可用时提取 PDF 文本，空白或仅分页符的文本标记为需页面渲染/OCR。
- `scripts/plot_chart.py`：读取实际 CSV/JSON 数据生成可编辑柱状/散点/折线图，图例严格由数据系列生成，`color_map` 必须覆盖全部实际分类；柱状图默认基线为 0，支持 `error_field`/`ci_low_field`/`ci_high_field` 误差棒与 `significance` 显著性标注，误差非负且区间包含中心值。
- `scripts/run_pipeline.py`：按关系规格、实际图表数据或保源编辑单路径编排“SVG 源 → 真实渲染 → 独立审计（关系/图表）→ result.json 契约”，同时记录输入哈希与来源；非零退出并在失败时保留部分结果。
- `scripts/compose_panels.py`：把多张 SVG 展平合成一张，按 `translate+scale` 布局并加 A/B/C 子图标签，面板局部 ID 加前缀避免冲突。
- `scripts/audit_figure.py`：由来源重新推导图面必含元素并逐项比对（关系图节点/关系/组/方向符号，图表图例序列与数据点数），可核对 result.json 产物哈希；缺失或篡改非零退出。
- `scripts/selfcheck.py`：一键运行全部内置合成示例与审计，作为打包前回归。
- `scripts/generate_caption.py`：由 manifest 与来源推导图注草稿，只陈述可推导的结构事实（面板/实体/关系/系列/单位/误差/显著性），并标注需作者核对。
- `scripts/compare_outputs.py`：对基础版与技能版的实际输出计算同一机检尺度分差，并在双方提供实测值时比较效率；不替代科学审阅，不是平台分数。公平对照协议见 `references/gain_verification.md`。
- `assets/presets.json`：可复用配色与标记预设；`plot_chart.py` 未提供 `color_map`/`marker_map` 时按此确定性分配。
- `fc-match`/`fc-list`：字体发现与替换检查；没有字体工具时不得声称字体已核验。
- SVG 渲染器：依次探测 `rsvg-convert`、`cairosvg`、`inkscape`、`convert`，也可通过 `--renderer` 指定。没有可用渲染器时保留 SVG 和部分结果。
- `pdfinfo` 与 `pdftoppm`：检查 PDF 页数、可解析性并实际渲染第一页。二者缺一即不能声称 PDF 可打开性验证完成。
- 论文文本提取、OCR、PDF 页面渲染等使用资源清单声明的实际工具。扫描页只有 OCR 文本时，记录 OCR 页码和识别不确定性。

可用工具名称只是探测对象，不是对评测环境必然安装的假设。依赖失败不得通过替换工具后仍沿用原验证结论；每次导出记录实际渲染器。

## 3. 渲染和复核

`render_and_verify.py` 检查 SVG 可解析、ID 唯一、无嵌入位图且保留文本；PNG 检查文件签名、IHDR 和非零像素尺寸；PDF 检查签名、EOF、`pdfinfo` 页数和 `pdftoppm` 第一页真实渲染。输出记录包含本次 SVG 与导出件 SHA-256。

脚本不执行视觉语义判断。Agent 必须打开实际 PNG，并将 PDF 页面渲染为图像后检查裁切、文字溢出、实体重叠、连接线错接、无意义交叉、字体替换、图例和子图编号。矢量 SVG/PDF 不以固定光栅 DPI 证明质量；PNG 按任务要求的像素尺寸或目标物理尺寸与分辨率核验。期刊未提供参数时，不声称满足特定期刊规范。

## 4. 结果记录

基础结果字段为 `case_id`、`status`、`artifacts`、`sources`、`uncertainties`、`change_records`、`export_checks`、`input_checksums` 和 `errors`；这些字段与原始 `output_contract` 字段合并，而不是替换原契约。`artifacts` 使用相对 `/app/output` 的路径，建议每项为：

```json
{"path": "figure.svg", "sha256": "<本次文件的64位小写SHA-256>", "role": "editable-source"}
```

`input_checksums` 记录实际输入文件路径/相对标识和 SHA-256；`sources` 每项至少有 `file` 与 `locator`；`change_records` 记录生成或局部修改方式、目标 ID 和依据；`export_checks` 引用实际导出报告及未完成的检查。校验值必须由本次文件计算，不得复制示例值。

`validate` 在 `complete`/`success` 状态要求来源记录、SVG/PNG/PDF 三类产物、有效相对路径和已声明校验值匹配，并拒绝仍有未解决 `errors` 或 `uncertainties` 的结果。`partial` 可以为空产物数组，但必须如实说明限制；部分成功不等于契约完整或科学正确。

## 5. 异常处置

- **材料缺失**：列出缺失对象及其对结论的影响，保持 `partial` 或 `failed`。
- **来源冲突**：分别记录可定位陈述，不自行选择符合领域印象的一条。
- **数据/图例不符**：停止完成态，列出分类、颜色、标记、单位或数值映射差异。
- **字体缺失**：使用 `--require-font` 时非零退出；不将替代字体报告为原字体。
- **SVG 损坏或目标 ID 不唯一**：不生成新图掩盖错误，不覆盖原始输入。
- **渲染/PDF 检查失败**：保留可编辑 SVG 和报告，`result.json` 保持 `partial`。
- **权限不足**：记录不可写目录；只在授权的 `/app/work`、`/app/output` 中写入。
- **路径含空格**：所有脚本参数用 shell 双引号；Python 内部使用参数数组，不经 shell 拼接。
- **重复运行**：默认拒绝覆盖；仅在确认是本次生成产物后使用 `--force`，原始 SVG 与操作文件始终不可被编辑脚本覆盖。
- **预算不足**：优先保存关系规格、SVG、已有预览、来源和 `partial` 结果，停止非必要美化与重复渲染。

## 6. 验证边界

合成自测只证明脚本接口、确定性和错误处理，不证明固定案例通过、基础 Agent 对照增益或科学结论正确。平台负责三个正式案例、每种条件三次重复运行、基础 Agent 对照和白板；参赛者不提供这些材料，也不虚构测评结果。
