# source-bound-scientific-diagrams

版本：1.0.0  
维护日期：2026-12-15  
用途：来源约束的实验装置图、操作流程、技术路线、源数据折线/柱状图和已有 SVG 的保留式局部编辑。

本包是 Skill 本体及必要文本资源，不包含官方固定案例、白板、正式测试答案或预生成正式输出。`examples/` 和 `evals/` 均为明确标注的合成软件示例。

## 核心方法

1. 真实来源清单和 SHA-256。
2. 带来源定位的实体—关系—步骤—阶段 IR。
3. 稳定 ID、分层且可编辑的 SVG。
4. 真实 PNG/PDF 导出、PDF 再渲染及字体/尺寸检查。
5. 来源映射、变更记录、视觉审查和 output_contract 覆盖报告。

详细 Agent 执行步骤以 `SKILL.md` 为准；IR 字段见 `references/ir-contract.md`。

## 环境和依赖

### 必需

- Python 3.10+；已用 Python 3.12.4 测试。
- IR 校验、SVG 生成、JSON/CSV 和基本格式检查只使用 Python 标准库。

### PNG/PDF 渲染器（至少一种）

按自动选择顺序：

1. CairoSVG：本 run 实测 2.9.1；可输出 PNG 和矢量 PDF，需要系统 Cairo 动态库。
2. Inkscape。
3. rsvg-convert。
4. ImageMagick `convert`：只作为 PNG 降级；缺少矢量 PDF 引擎时会如实产生 partial，不生成伪矢量 PDF。

### 可选核验工具

- `fontconfig` 的 `fc-match`：字体发现。
- Poppler 的 `pdfinfo`、`pdffonts`、`pdftoppm`：PDF 页面、字体嵌入及真实再渲染。
- 中文字体（优先 Noto Sans CJK SC）和 DejaVu Sans（西文、希腊字母及上标）。实际可用性必须现场检查，不能把文档中的字体名当成安装证据。

若运行环境允许在用户/任务隔离目录安装 Python 依赖，可在 `/app/work` 中使用：

```bash
python -m pip install --target /app/work/python-deps 'CairoSVG>=2.7,<3'
export PYTHONPATH=/app/work/python-deps${PYTHONPATH:+:$PYTHONPATH}
```

这只安装任务级 Python 包；Cairo 系统库仍需环境已有或由组织方提供。若不允许安装或缺少系统库，使用已有 Inkscape/rsvg-convert，或保留 SVG 和诚实 partial，不执行未审查的 `curl | bash`。

## 快速开始

在本包根目录：

```bash
python scripts/source_bound_diagram.py \
  --case examples/minimal_case.json \
  --work /tmp/source-bound-demo-work \
  --out /tmp/source-bound-demo-output
```

外部 IR 的正式调用形式：

```bash
python scripts/source_bound_diagram.py \
  --case /input/case.json \
  --task /input/task.md \
  --ir /app/work/diagram_ir.json \
  --work /app/work \
  --out /app/output
```

`--renderer` 可指定 `auto|cairosvg|inkscape|rsvg-convert|convert|none`。`none` 用于测试诚实降级，不是正式交付设置。

## 输入和输出

- 输入：`case.json` 内嵌 `diagram_ir`/`figure_ir`，或 `--ir` 指定的来源审查后 JSON。
- 工作文件：规范化 IR、渲染调用和错误记录。
- 输出：可编辑 SVG、PNG/PDF、来源与修改记录、验证结果和完整 `result.json`。
- 原始输入永不作为输出目标覆盖；源文件哈希用于确认这一点。

## 合成回归测试

```bash
python scripts/self_test.py
python scripts/validate_resources.py . --json
```

测试覆盖：装置与反馈、技术路线与回流、重复 SVG 字节一致、源文件不变、已有 SVG 定点编辑、CSV 折线图、分组正负柱状图、悬空连接、缺失 IR。合成回归不包含官方固定案例，不预测官方得分。

## 复用指南

- 新装置图：复用实体/关系字段和 `apparatus|material|process|data|output` 等图元语义。
- 技术路线：使用 `steps` 和 `stages`；并行支路放在同一 rank，回流使用 `return`。
- 复杂装置：为实体提供 `x/y/width/height`；`canvas.strict_size=true` 时尺寸不自动扩张，溢出会报错。
- 源数据图表：优先 `data_csv`，通过 `x_column/y_column` 选择实际列。
- 已有 SVG：使用 `replace_text`、`set_attribute`、`move_element`、`remove_element`；不允许编辑任意脚本、链接或事件属性。

## 已知限制

- 自动布局不能替代复杂工程 CAD 或精细论文机制插画；需要时提供显式位置。
- 自动碰撞检查覆盖生成图的节点矩形和画布；已有 SVG 编辑后的视觉碰撞必须查看预览。
- PDF 工具缺失时相应检查标为 `not_checked`，不能宣称字体嵌入已验证。
- 自动检查不能独立判断输入论文本身是否科学可靠，也不能代替人对图与原文的语义核对。
- 折线图按输入点顺序连接，不排序、不拟合；柱状图使用类别顺序，不重排源数据。

## 失败定位

1. `result.json`：状态、错误、警告和未映射合同字段。
2. `validation.json`：具体失败检查和真实工具输出。
3. `/app/work/export_record.json`：渲染器选择、调用、stdout/stderr。
4. `source_map.json` 和 `input_manifest.json`：证据定位与输入完整性。
5. `change_record.json`：已有 SVG 修改和原文件保护。

## 维护记录

- 1.0.0：初版实现 IR、确定性 SVG、源数据折线/柱状图、已有 SVG 定点编辑、多渲染器、合同覆盖和合成回归。

## GitHub 与提交流程

pre-GitHub 包不伪造 `GITHUB_URL.txt`。用户提供公开链接后，才在提交根目录创建该文件：第一行为直接指向本作品的 GitHub HTTPS 链接，第二行可选为本提交目录内的相对路径。最终包必须重新检查；不得继续使用 pre-GitHub 包提交。

