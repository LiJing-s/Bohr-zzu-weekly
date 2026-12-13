# Biological Mechanism Pathway Skill

证据约束的生物机制图与通路图生成及源文件保留编辑 Skill。作品把科学判断与确定性工程检查分开：Agent 从实际论文、机制材料、原始数据和既有 SVG 中提取有来源的实体与关系；脚本负责模型校验、布局、语义箭头、图例、可编辑 SVG、真实导出、有限源文件编辑和输出契约汇总。

本仓库不包含正式测试案例、预制答案、隐藏白板或平台成绩。`examples/` 与 `tests/fixtures/` 全部为合成接口示例和自测材料。

## 1. 适用边界

适用于：

- 根据论文、PDF、机制叙述或原始数据绘制信号通路、调控关系和多区室机制图；
- 区分基因、蛋白、复合物、家族、细胞类型和小分子；
- 表达激活、抑制、结合、修饰、募集、转运、分支和反馈环；
- 将颜色、节点大小编码到实际数据，并生成一致的图例和来源台账；
- 在保留既有 SVG 其他元素的前提下修改指定文字或表现属性。

不用于差异表达统计、实验设计、论文写作、一般版式美化或没有机制陈述的装饰性插图。科学关系是否成立仍由 Agent 根据来源判断；脚本通过不等同于机制正确。

## 2. 文件结构

```text
SKILL.md                         运行流程与科学判断规则
references/model-spec.md         模型、来源定位、编辑操作与契约规范
scripts/pathway_tool.py          核心校验、SVG、编辑、导出和 result.json 工具
scripts/svg_matplotlib_export.py 可选 Matplotlib SVG 子集导出后端
scripts/check_skill.py           提交资源、frontmatter 与凭据检查
examples/                        明确标记的最小合成示例
tests/run_selftests.py           可重复运行的合成工程自测
tests/fixtures/                  分支反馈、多区室与数据编码合成输入
VALIDATION.md                    实际执行过的验证及限制，不是平台成绩
```

## 3. 依赖与运行条件

### 核心

- Python 3.10+；仅使用标准库。
- 核心功能不需要网络、Node.js、第三方 Python 包或账号凭据。
- 实际验证环境：Python 3.12.14。

### 可选真实导出器

`export --exporter auto` 依次探测 CairoSVG、`rsvg-convert`、Inkscape、无头浏览器和 Matplotlib。只需其中一种可用；不可用时返回非零并保留 SVG 与诊断。

- CairoSVG：当前环境存在该包时直接调用，不自动安装。
- `rsvg-convert` / Inkscape：从 `PATH` 探测。
- 浏览器：从 `PATH` 探测，或通过 `--browser` / `PATHWAY_BROWSER` 显式指定。
- Matplotlib：使用现有 Matplotlib 3.x 与 NumPy，实际验证版本为 Matplotlib 3.11.2。该后端解析最终 SVG 的矩形、椭圆、文字、M/L/C/Q 路径、虚线和语义标记；不支持任意 CSS、滤镜、脚本或完整浏览器级 SVG 特性。

正式运行时应先阅读 `environment/resources.yaml`，优先使用其中声明的工具，不根据本 README 假定评测机已经安装某个可选导出器。

## 4. 最小合成调用示例

以下命令仅运行合成接口示例，不产生正式案例结果。将 `SKILL_ROOT` 设为本目录的绝对路径；不要依赖当前工作目录定位资源。

```bash
export SKILL_ROOT=/path/to/biological-mechanism-pathway
mkdir -p ./example-output

python "$SKILL_ROOT/scripts/pathway_tool.py" check \
  --model "$SKILL_ROOT/examples/minimal_model.json"

python "$SKILL_ROOT/scripts/pathway_tool.py" render \
  --model "$SKILL_ROOT/examples/minimal_model.json" \
  --out ./example-output

python "$SKILL_ROOT/scripts/pathway_tool.py" export \
  --svg ./example-output/pathway.svg \
  --out-dir ./example-output \
  --formats png,pdf \
  --report ./example-output/export_report.json \
  --exporter auto

python "$SKILL_ROOT/scripts/pathway_tool.py" finalize \
  --model "$SKILL_ROOT/examples/minimal_model.json" \
  --case "$SKILL_ROOT/examples/minimal_case.json" \
  --contract-values "$SKILL_ROOT/examples/minimal_contract_values.json" \
  --out ./example-output \
  --allow-partial
```

输出包括：

- `pathway.svg`：真实可编辑矢量源文件；节点、关系、区室和图例分层，标签保持文本；
- `pathway.png`、`pathway.pdf`：由实际可用导出器生成的预览；
- `model.json`、`entities.json`、`relations.json`、`sources.json`、`legend.json`：结构化证据与视觉映射台账；
- `validation.json`、`export_report.json`：模型、SVG 和导出检查；
- `result.json`：原始 `output_contract` 字段、case_id、状态、来源、不确定性、修改记录及文件哈希。

`examples/minimal_output.json` 是静态示意输出，已标记 `example_only`，并非上述命令的预置运行结果。

最终化默认要求真实 SVG、有效 validation/export 报告、所需 PNG/PDF、完整非空必需契约字段、有效路径和一致 case_id；模型、SVG、编辑报告和导出文件的 SHA-256 必须匹配当前产物，任一缺失或不匹配只产生 `partial`/`failed`。`--allow-partial` 允许保存诚实部分结果，但不会提升状态。编辑任务使用 `--edit-report` 合并实际操作与前后哈希。

## 5. 正式运行要点

1. 读取 `/input/case.json`、实际任务说明和 `environment/resources.yaml`，先确定原始 `output_contract`，再建模。
2. 所有实体和关系使用 `source_refs` 记录来源 ID 与页码、图面板、数据行列、段落或 SVG 元素定位。
3. 在 `/app/work/model.json` 建立 `bio-pathway/v1` 模型；字段定义见 `references/model-spec.md`。
4. 在 `/app/output` 生成真实可编辑 SVG 和实际渲染 PNG/PDF；保存来源、版本、数据映射、不确定性与修改记录。
5. 根据原始契约另建 `contract_values.json`，不能用示例字段替换正式字段。
6. 若请求修改既有 SVG，使用 `edit` 子命令，只修改指定 ID；失败时保留原文件，不扩大替换范围。
7. 对缺材料、无法判断和运行失败分别记录。导出失败时仍保留 SVG 和结构化台账，并将状态设为 `partial`。

## 6. 自测与触发检查

```bash
python "$SKILL_ROOT/tests/run_selftests.py" --exporter auto
```

自测使用临时目录；在受限沙箱中可先建立可写目录并传入：

```bash
python "$SKILL_ROOT/tests/run_selftests.py" \
  --work-dir /path/to/writable-selftest-work \
  --exporter matplotlib \
  --report /path/to/selftest-report.json
```

覆盖线性通路、并行分支与反馈、多区室、数值编码、基因斜体、重复运行、来源保留编辑、歧义、未知方向、无来源、数据冲突、字体警告、契约缺项、导出失败和真实 PNG/PDF。

另运行审查回归测试，覆盖空结果禁止完成、case 身份回退禁止、契约冲突、未知区室独立区域、未知方向中性端点、有向 binding 拒绝、编辑报告合并、Matplotlib 不支持特性拒绝、陈旧导出清理和图例一致性：

```bash
python "$SKILL_ROOT/tests/run_regressions.py" \
  --work-dir /path/to/writable-regression-work \
  --exporter matplotlib \
  --report /path/to/regression-report.json
```

提交资源检查：

```bash
python "$SKILL_ROOT/scripts/check_skill.py" "$SKILL_ROOT"
```

建议的 Agent 触发试验：

- 代表请求：“读取给定 PDF 和 CSV，绘制包含膜受体、胞质激酶与核内转录因子的通路，并交付 SVG/PNG/PDF 和来源台账。”应触发。
- 边界请求：“只修改既有 SVG 中指定蛋白标签，其他元素不变，并保留修改记录。”应触发源文件保留编辑流程。
- 邻近非触发：“对表达矩阵做差异分析并筛选显著基因。”不应仅因输入是生物数据而触发本 Skill。

## 7. 方法边界与维护

- 确定性布局适用于中小规模机制图；大型网络需要专门图布局或人工分区，不能承诺无交叉。
- 核心支持一个数值节点颜色通道和一个数值节点大小通道；额外编码需要扩展或明确标记部分完成。
- 同名提示、来源结构和箭头语义检查不能替代全文科学审读。外部 ID 和别名只有在材料或可用权威资源支持时才可填写。
- Matplotlib 后端是面向本工具 SVG 子集的导出器，不是通用 SVG 浏览器；复杂外部 SVG 应优先使用声明的完整渲染器。
- 修改模型字段时同步更新 `model-spec.md`、示例、校验规则和自测；每次发布前运行全部合成测试与资源检查。

当前版本：`1.0.0`。本文件不声明平台得分或相对基础 Agent 的实测提升；这些结果只能来自相同条件下的实际对照运行。

## 8. GitHub 与提交状态

本开发包未写入 `GITHUB_URL.txt`，因为真实公开链接尚未提供。仓库上传并返回公开作品链接后，再在最终提交目录根路径写入该链接并重新执行检查。README 不代表已提交平台，也不构成任何提交授权。
