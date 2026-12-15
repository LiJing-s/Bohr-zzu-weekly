---
name: editable-graphical-abstract
description: 依据论文 PDF、实验记录、图表数据或可编辑源图，生成或编辑可复核的科研图形摘要、示意图、机制图、流程图和图表；适用于图形摘要、Graphical Abstract、科研绘图、数据上图、SVG/PPTX 源文件保留编辑、矢量导出及来源映射。不用于无科研材料的装饰插画、论文正文写作、统计分析或实验方案设计。
---

# 可编辑科研图形摘要

把真实科研材料转换成“问题 → 方法 → 结果 → 结论”的单页图稿，同时交付可编辑矢量源、真实渲染预览、来源映射和机器检查记录。科学内容必须由本次实际输入支持；视觉推断、缺值和失败不得伪装成事实。

## 启动与资源定位

1. 读取用户任务；平台运行时读取 `/input/case.json` 和实际 `task.md`，并查看可用的 `environment/resources.yaml`。保存 `case_id`、模式（generate/edit）、原始材料路径、目标格式、画布限制及 `output_contract` 原文。
2. 以当前加载的本 Skill 目录为 `SKILL_DIR`；平台通常为 `/skills/weekly-skill`。所有脚本和资源均从该目录解析，不依赖作者机器路径。
3. 工作文件写入 `/app/work`，最终交付写入 `/app/output`；非平台任务使用用户指定目录。尽早创建目录，并在每个阶段落盘。
4. 先阅读 `references/runtime.md`。生成任务再读 `references/specification.md` 与 `references/visual_grammar.md`；生物机制图加读 `references/biological_semantics.md`；编辑任务加读 `references/editing.md`；数据图必须执行其中的数据溯源规则。
5. 阅读 `README.md` 的三项创新与能力边界；排错时查 `references/failure_catalog.md`，需要扩展矢量形状时使用 `assets/glyph_library.svg` 和 `references/glyph_library.md`。
6. 本 Skill 不处理普通文章润色、无来源装饰图或重新分析原始实验。若用户只要其中一项，说明边界并仅完成适用的图稿部分。

## 七阶段流水线

### 0. 固定输入契约

将原始契约保存为 `/app/work/output_contract.original.json`，材料清单保存为 `/app/work/input_manifest.json`，记录实际路径、字节数、SHA-256 和可用工具版本。缺关键输入时写部分 `result.json`，说明缺什么，不得直接绘制。

**退出条件**：`case_id` 与全部 `output_contract` 字段已原样保存；所有材料已实际打开并确认类型，不能按文件名或领域标签猜内容。

### 1. 解析并缓存材料

- PDF 使用环境提供的 pdf-text-tool 或 `pdftotext -layout` 获取全文，用 pdf-render-tool 或 `pdftoppm` 渲染含关键图/表的页面；只有图内文字无法从文本层取得时才用 OCR。记录页码；文本行号对应缓存文本，不伪称 PDF 固有行号。
- CSV/JSON/表格直接读取，保留原始字段名、单位、分组、误差和样本量。扫描表格时同时读表注与图注。
- SVG/PPTX 等编辑输入先渲染预览并检查原始结构。不得把源文件替换为截图。
- 解析文本与页图缓存到 `/app/work/sources/`；同一文件不重复解析。OCR 只作为定位辅助，关键科学陈述须回到正文、图注、源数据或清晰页图核对。

**退出条件**：每个用于上图的事实都有来源文件与页码/行号/记录键；解析失败已列入不确定性。

### 2. 两次独立抽取并固定规格

按 `assets/spec_schema.json` 和 `references/specification.md` 从缓存证据建立 `/app/work/spec_a.json`。新任务使用 `spec_version=1.1.0`。实体、关系、数据、图例和图面约束分开记录，每个科学元素均有 `source_ref + confidence`；来源引用使用短引文与精确定位。没有依据的值写 `null`，不得补齐。

数值/单位必须原文搬运进 `data[].verbatim`，不能用显示时取整的值代替原文。使用图号/表号时再记录 `figure_ref + text_ref + figure_text_consistent`，实际交叉核对图题、图注和正文引用；引用不存在的图表按失败处理。来源本身是示意图时标 `evidence_kind=schematic` 并在 `display_notes` 明示“示意图/Schematic”，不得冒充实测数据。

在**不读取 `spec_a.json`** 的情况下，从同一缓存材料独立完成 `spec_b.json`。随后运行：

```bash
python "$SKILL_DIR/scripts/compare_reproducibility.py" \
  --first-spec /app/work/spec_a.json --second-spec /app/work/spec_b.json \
  --comparison-kind independent_extraction \
  --out /app/work/extraction_reproducibility.json
```

若有差异，逐项回看原证据，保留裁决与未决项到 `change_log` 和 `uncertainty`；形成最终 `/app/work/spec.json`。不得通过复制 A 为 B 来宣称独立复现。

**退出条件**：必要 ID、标签、面板、关系方向、数值/单位和证据字段通过结构及 `evidence_semantics` 检查；缺失/歧义已显式标记。规格未通过时不得进入绘制。

### 3. 映射科学叙事

为四个面板分别指定一个信息任务，只保留支撑主线的实体与数值：

- **问题**：研究对象、知识缺口或待验证关系，不把结论写成问题。
- **方法**：样本/模型、关键处理、测量或计算路线，条件标签靠近对应步骤。
- **结果**：材料实际支持的核心方向、效应和数值；区分观测结果与作者解释。
- **结论**：在实验条件和证据范围内回答研究问题，不扩大因果或外推人群/体系。

把次要细节留给图注，不删除支撑结论所必需的限定。检查每条跨面板关系是否确实表达材料中的顺序或因果。

### 4. 应用固定视觉语法

严格使用 `references/visual_grammar.md` 与 `references/palette.md`：箭头语义、Okabe–Ito 编码色、固定中性色、字号、间距和图层 ID 均不得随意更改。数值用长度/面积/亮度时必须同时显示单位、量程与比例尺；无物理尺度的机制图写“Schematic · not to scale”，不得编造比例尺。为颜色、线型和数据单位生成图例。

### 5. 生成或保留编辑源文件

**generate**：

```bash
python "$SKILL_DIR/scripts/generator_template.py" \
  --spec /app/work/spec.json --output-dir /app/output
```

得到 `{case_id}.svg`、`spec.json`、`layout.json` 和 `source_map.json`。脚本使用固定布局，不随机。需要更贴合材料的图形时，可以编辑最终 SVG，但必须保持真实 `<text>`、语义 `<g id>` 和 source_map 同步；修改后重新导出与审计。

**edit**：按 `references/editing.md` 使用 `scripts/svg_edit.py` 对原始 SVG 做最小变更。未请求修改的元素、顺序、坐标和样式必须保留；不得整页重绘后宣称保留编辑。

**退出条件**：SVG 可由 XML 解析器打开；科学图元均有稳定 ID；所有文字可编辑；无嵌入位图替代矢量；源映射覆盖全部 node/edge/data/legend 图元，coverage 同时含 anchored/low_confidence/missing、pass/warn/fail 计数和未锚定清单。

### 6. 真实导出与质量检查

```bash
python "$SKILL_DIR/scripts/export_preview.py" \
  --svg "/app/output/{case_id}.svg" --output-dir /app/output --dpi 300 \
  --spec /app/output/spec.json --source-map /app/output/source_map.json
```

导出脚本依次探测 scientific-python（CairoSVG/Inkscape/librsvg）、browser-automation（Chromium/Edge）、LibreOffice PDF 与 PDF→PNG 渲染器；只记录实际尝试和成功路径。失败时按 `references/runtime.md` 回退，LaTeX 仅在它能真实打开并渲染该工件时使用。

检查画布/文本溢出、最小字号、字体替换或嵌入、色板、灰度可辨性、PNG 尺寸与 PDF 页面。`export_check.json` 还必须包含 `legend_consistency`（图例↔图面的颜色/线型/线宽/端点/数值长度）、`coverage_report` 和 `evidence_semantics`。估计的文本 bbox 必须标为估计；能用浏览器 `getBBox()` 或渲染工具实测时才写 measured。未检查写 `not_checked`，不得写 pass。

**退出条件**：目标 PNG/PDF 确实由最终 SVG 渲染且非空；硬检查无 fail。仅有警告时可交付 partial，并说明影响。

### 7. 复现、契约合并与交付

将同一最终规格的重复生成放在 `/app/work/repeat/`，比较最终规格、布局和 SVG 结构：

```bash
python "$SKILL_DIR/scripts/generator_template.py" --spec /app/work/spec.json --output-dir /app/work/repeat
python "$SKILL_DIR/scripts/compare_reproducibility.py" \
  --first-spec /app/work/spec.json --second-spec /app/work/repeat/spec.json \
  --first-layout /app/output/layout.json --second-layout /app/work/repeat/layout.json \
  --first-svg "/app/output/{case_id}.svg" --second-svg "/app/work/repeat/{case_id}.svg" \
  --comparison-kind repeat_generation \
  --out /app/output/reproducibility.json
```

将阶段 2 的独立抽取比较摘要合并进该文件；若使用脚本合并，保留原文件，不覆盖证据。`specification_identical` 表示同一最终规格的序列化一致，`independent_extraction` 才表示两次抽取一致，二者不可混淆。

在最终审计中显式生成六要素覆盖清单，并合并实际复现结果：

```bash
python "$SKILL_DIR/scripts/audit_outputs.py" \
  --svg "/app/output/{case_id}.svg" --source-map /app/output/source_map.json \
  --export-check /app/output/export_check.json --spec /app/output/spec.json \
  --reproducibility /app/output/reproducibility.json --out /app/output/self_check.json
```

按实际事件写 `/app/work/efficiency.json`：`generation_runs`（至少 2）、`rework_rounds`（审计后局部纠错轮次）、`redraw_rounds`（整图重画轮次）、`export_runs`（export_preview 调用次数，不是后端回退次数）及 notes。计数口径见 `assets/efficiency_schema.json`，不能凭估计美化。

按 `references/runtime.md` 的契约规则写 `result.json`：包含 `case_id`、诚实 `status`、原样 `output_contract`、其每个原始字段的顶层实际值、`artifacts.source/render_png/render_pdf`、`spec`、`source_map`、`export_check`、`self_check.six_elements`、`reproducibility`、`efficiency`、`uncertainty`、`sources`、`change_log` 和 `generator_version`。用 `scripts/finalize_result.py` 校验并合并，传入 `--efficiency /app/work/efficiency.json`；有独立抽取比较时传 `--extraction-reproducibility`。缺字段时用 `--allow-partial`，不得用虚构值补齐。

完成后阅读 `references/usage.md` 的用户交付说明，向用户报告主图链接、实际完成状态和仍需人工确认的科学不确定性。

## 异常处置

- 数值、误差或样本量缺失：保留 `null`，图上写“数据缺失”或“未报告”，记录低置信/缺失，不插补。
- 实体歧义：列候选与判别证据，选最优者并降低置信度；无法判定时保留通用标签并请求确认。
- 文字溢出/超长混排：先换行，再在画布下限内缩版；字号不得低于 8 pt。缩写必须进图注。记录调整，不静默裁切。
- 字体缺失：用 font-discovery 或系统字体清单选 Noto Sans CJK / DejaVu Sans 等可嵌入替代，记录原字体、替代与导出后端实测状态。
- 画布超限：优先减少非必要装饰、重排面板；不得通过删关键证据或缩至不可读来“通过”。
- 导出失败：保存 SVG、规格和 source map，记录每个后端的真实错误，按顺序回退；全部失败则 partial/failed，不伪造 PNG/PDF。
- 任何后期手工改动：同步更新 source map、change log、导出件和自查结果，回到最早受影响阶段，不整张盲目重画。
- 图面元素过多：按主线分层/分区/放大框，或压缩次要叙事；不得删除关键证据或把文字缩至不可读。
- 输入数据与图示矛盾：回到原文和源数据，以来源为准并记录冲突与裁决；未裁决前标不确定。
- 图例/图面或 coverage 计数不一致：不得手改报告遮掩，修正规格或图元后重新生成、导出、双跑比较和审计。

## 证据纪律与预算

在 64 次模型请求和 900 秒预算内先保存诚实的最小交付，再改进视觉。不得生成固定案例答案、白板、benchmark 分数或伪造运行轨迹。`pass` 只表示对应脚本或工具实际检查通过，不等于科学正确性的自动证明；科学判断仍需逐条回到原材料。

完成前运行合成接口与负向自测（输出必须在包外）：`python "$SKILL_DIR/scripts/self_test.py" --work-dir /tmp/editable-graphical-abstract-selftest`。六要素必须逐项为 pass 或有依据的 not_applicable；不能只看总 status。
