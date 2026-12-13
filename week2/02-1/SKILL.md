---
name: source-bound-scientific-figures
description: 从真实论文、CSV/JSON、实验记录或已有 SVG 生成和局部编辑可复核的科研数据图表、机制图、流程图与关系图，保留数据/关系到图元的来源映射、可编辑文本、真实 PNG/PDF 预览和结构化结果。适用于来源约束绘图、图表样式调整、轴/单位/图例/误差线/显著性标注校验、中文排字、图元回溯及保源修改；不用于统计方法选择、无依据显著性计算、实验方案设计、论文正文写作或脱离来源的装饰性插画。
---

# 来源绑定的科研图表生成与保源编辑

## 目标与边界

把实际来源转换为可编辑、可导出、可回溯的科研图稿。核心不是“画出相似图形”，而是让每个关键图元回到真实字段、行号、单元格或论文位置，并在修改后保持这种对应关系。

本 Skill 支持确定性的分组/单系列柱状图、数值 x 的折线图和散点图、长表热图、关系/机制/流程示意图，以及已有 SVG 的局部文本和属性编辑。复杂多面板可拆成有稳定 ID 的面板规格后分别生成，再按实际任务组合；不要为追求自动化而重算来源未要求的统计量。

Agent 负责来源语义提取、关系判断、规格编制、科学审核和真实图面查看；`scripts/scientific_figure.py` 负责确定性格式检查、映射、SVG 生成/局部修改、渲染调用、导出检查和结果契约检查。脚本通过不等于科学正确。

## 必须遵守

1. 读取实际 `/input/case.json`、`/input/task.md` 和实际提供的材料，不根据文件名或领域标签补造内容。`figure03` 等指定主要生物学来源时，以实际指定来源为准。
2. 工作文件放入 `/app/work`；可编辑产物、导出件、预览、映射、验证记录和 `result.json` 放入 `/app/output`。不得覆盖原始输入。
3. 开始前写 honest partial `result.json`，保留原 `output_contract` 的全部字段和真实 `case_id`；随后增量完善。字段未知时先查明，不得猜测。
4. 不新增来源中不存在的实体、数值、浓度、时间点、样本量、单位或因果关系。材料缺失、来源冲突、无法判断和工具失败分别记录。
5. 新图默认使用结构化 SVG，文本保持 `<text>`，系列/图元/图例/节点/边使用有意义的分组和稳定 ID；不得嵌入位图或全部转曲冒充可编辑矢量。
6. PNG/PDF 必须由本次 SVG 实际渲染。自动验证后仍须查看真实 PNG，并渲染查看 PDF 页面；未查看时不得把视觉状态或总状态写成 complete。
7. 显著性、误差线和样本量仅使用实际来源及任务定义。本 Skill 不判断统计方法是否成立，不擅自重算显著性。
8. 控制 64 次模型请求、900 秒和单次 16384 tokens 的预算。优先保留来源规格、SVG、一个真实预览和 partial 结果，再减少重复解析、渲染和调试。

## 调用流程

### 1. 清点输入、探测工具并初始化 partial

先读 `references/method.md` 与 `references/specification.md`，再执行：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py inspect \
  --case /input/case.json --input-root /input \
  --output /app/work/input-inventory.json

python /skills/weekly-skill/scripts/scientific_figure.py init-result \
  --case /input/case.json --output /app/output/result.json
```

若契约结构不受 `init-result` 支持，按实际契约手工写 partial，并在最终阶段补充人工字段核对；不得改为猜测的字段集。

脚本只依赖 Python 3 标准库。渲染和检查通过 `command -v` 或脚本自动发现实际工具：

- 字体：`fc-match`；默认字体只是配置，不是可用性承诺；
- PNG：CairoSVG、librsvg、Inkscape 或 ImageMagick；
- PDF：上述可用矢量工具或 LibreOffice；
- PDF 页数与可打开性：`pdfinfo`；PDF 页面预览可使用 `pdftoppm`。

不得在评测时静默联网安装。缺少工具时保留 SVG、mapping 和失败记录。

### 2. 建立来源与映射规格

在绘图前于 `/app/work` 创建 JSON 规格。数据图记录源文件 SHA-256、字段、行号、分类、系列、数值、单位、坐标范围、颜色、误差线、显著性和样本量。关系图记录实体、方向、关系类型、层级、时序和论文定位。具体格式见 `references/specification.md`。

逐条检查：

- 分类与系列没有丢失或错配，图例数量和顺序与规格一致；
- 轴标签、单位、量级和坐标尺度有来源依据；
- 误差线、显著性和样本量含义明确，未擅自计算；
- 关系类型不用同一无差别箭头混示，相关不写成因果；
- 不确定内容有标记，不用视觉完整性掩盖证据缺口。

### 3. 生成或局部保源编辑

数据图：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py chart \
  --spec '/app/work/actual chart.json' --output /app/output --work /app/work
```

关系、机制或流程图：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py diagram \
  --spec /app/work/actual-diagram.json --output /app/output --work /app/work
```

已有 SVG 局部修改：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py edit \
  --spec /app/work/actual-edit.json --output /app/output --work /app/work
```

保源编辑只允许任务要求的对象和属性。读取 `.changes.json`，确认每项 before/after 有证据，且 `non_target_semantic_unchanged=true`。XML 格式变化不等于整图重画，但非目标结构、属性、坐标、样式、文本和 ID 应保持语义不变。位图/PDF 重构必须标明重建，不能宣称恢复原有图层。

输出目录可已存在，但默认拒绝覆盖同名图稿。仅对本次生成物明确使用 `--overwrite`；所有含空格路径均作为独立参数引用。

### 4. 真实渲染与自动核验

规格中的 `export.formats` 可包含 `png`、`pdf`。也可单独运行 `render`。随后：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py verify \
  --svg /app/output/figure.svg \
  --mapping /app/output/figure.mapping.json \
  --png /app/output/figure.png --pdf /app/output/figure.pdf \
  --export /app/output/figure.export.json --case-id actual-case-id \
  --output /app/output/figure.verification.json
```

核对 SVG 解析、重复 ID、嵌入位图、引用、矩形及单行文字（含旋转）画布边界、源 SHA-256、源行字段值、图元 ID、几何、柱高/点位置、误差线及端帽、热图颜色、关系方向与显式端符、PNG 魔数/尺寸、PDF 魔数/页数/可打开性。含 `data-source-row` 或 `data-relation` 的新图和来源图元必须提供 mapping；只有不含这些来源图元的既有 SVG 局部编辑才可省略 `--mapping`，此时必须传 `--case-id`，并由 verify 默认读取同 stem 的 `.changes.json` 或显式传入 `--changes`。变更记录必须绑定当前输出 SVG、具有非空修改项且确认非目标语义不变。对同时具有来源图元的编辑，应同时提供 mapping 和 `--changes`。

`verify` 还会读取实际 `.export.json`，要求其中 SVG、PNG、PDF 的路径和 SHA-256 与本次文件一致。complete 结果声明的 SVG、PNG、PDF 和 export 报告必须分别与该 verification 绑定；当 verification 标记 mapping 必需时，结果还必须声明同一 mapping 文件并匹配 SHA-256。只验证 SVG、缺来源映射或换用其他导出件不能进入 complete。校验记录用于发现正常运行中的错配，不是防恶意篡改的数字签名。

### 5. 实际图面与科学审核

查看本次 PNG；有 PDF 时用实际工具渲染并查看页面。检查文字、字体替换、乱码、裁切、重叠、图例、面板、连接线、单位和数据映射。确认后才记录：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py review \
  --verification /app/output/figure.verification.json --status pass \
  --notes '具体写明实际查看的 PNG/PDF、检查项和剩余限制'
```

存在问题用 `partial` 或 `fail`。自动检查通过时 `visual_review` 仍为 `not_performed`，不得跳过真实查看。

### 6. 完成结构化交付

按原 `output_contract` 更新所有字段，写入正确 `case_id`、状态、主结果、来源、映射、修改记录、导出参数、校验值、不确定性及剩余问题。路径必须指向本次真实文件。

```bash
python /skills/weekly-skill/scripts/scientific_figure.py validate-result \
  --case /input/case.json --result /app/output/result.json \
  --output-root /app/output \
  --verification /app/output/figure.verification.json \
  --output /app/work/result-contract-check.json
```

`complete` 需要自动检查通过、视觉状态为 pass、非空来源，以及结果中 SVG/PNG/PDF/export 报告与 verification 的路径和校验值一致；有来源图元时绑定 mapping，保源编辑时绑定 `.changes.json`，旧记录缺少这些证据时必须重新 verify。否则保持 partial/failed 并说明限制。partial/failed 必须有非空白的限制或错误说明，产物必须位于 `/app/output` 内。不要声称与未提供的金标准一致，不虚构基础 Agent 对照、提升比例或正式成绩。

## 异常处理

| 情况 | 行为 |
|---|---|
| 材料缺失或来源冲突 | 保存 partial，列出具体缺失/冲突定位，不补造 |
| 缺列、空值、非数值、重复热图单元格 | 非零退出，修正规格或报告，不静默插值 |
| 数据与图例不符 | 回到来源和系列规格核对，不进入 complete |
| 字体缺失或中文方框 | 保存 SVG/mapping；发现可用字体并记录显式修改；严格模式非零退出 |
| 标签或旋转文字越出画布 | 非零拒绝；调整画布/边距或按来源明确简化/换行，不静默裁切 |
| SVG 损坏 | 保留输入和错误记录，不改写原文件 |
| 渲染器缺失或导出失败 | 保留可编辑源文件、`.export.json`/`script-status.json`，非零退出 |
| 权限不足 | 报告具体路径与操作，不删除原始输入绕过 |
| 路径含空格 | 使用独立参数和引用，不拼接 shell 命令 |
| 输出已存在 | 默认拒绝覆盖；仅授权本次生成物时使用 `--overwrite` |
| 预算不足 | 优先保留映射规格、SVG、真实预览及 partial 结果 |

## 合成示例（示意，非正式案例）

合成输入 `/app/work/synthetic-demo.csv`：

```csv
group,response
Control,1.0
Treatment,2.0
```

合成规格 `/app/work/synthetic-demo.json`：

```json
{
  "case_id": "synthetic-demo-001",
  "source": {"path": "synthetic-demo.csv"},
  "chart": {
    "type": "bar",
    "title": "合成示例（非正式案例）",
    "x": {"field": "group", "label": "组别"},
    "y": {"field": "response", "label": "响应", "unit": "a.u."}
  },
  "output_stem": "synthetic-demo",
  "export": {"formats": ["png", "pdf"], "png_width": 960}
}
```

调用：

```bash
python /skills/weekly-skill/scripts/scientific_figure.py chart \
  --spec /app/work/synthetic-demo.json --output /app/output --work /app/work
```

示意输出为 `synthetic-demo.svg`、`.mapping.json`、真实 `.png`/`.pdf` 和 `.export.json`。这些名称仅在未指定契约时使用；正式案例以实际 `output_contract` 为准。

完整合成自测：

```bash
python /skills/weekly-skill/scripts/selftest.py --root '/app/work/synthetic selftest new'
```

自测只证明合成输入上的脚本行为，不代表平台三个正式案例通过。自测脚本不会自动填写视觉通过，仍需查看实际渲染。

## 限制

确定性 CLI 不解析 PDF 语义、不选择统计方法、不计算箱线图五数概括、不自动推断复杂曲线布局，也不保证任意第三方 SVG 的视觉外观完全不变。这些任务由 Agent 结合实际材料和已声明工具处理；无法可靠完成时交付可编辑部分结果和明确限制，而不是伪造完整性。
