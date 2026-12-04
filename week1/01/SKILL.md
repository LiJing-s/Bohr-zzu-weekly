---
name: literature-pdf-parser
description: >-
  科研 PDF 版式感知解析。当任务要求把一篇（或一个明确页面/章节区间）的真实科研论文 PDF
  解析成可复核的结构化结果——正文文字（正确多栏阅读顺序）、章节层级、表格（Markdown/HTML）、
  公式与特殊字符（保留 Unicode 与上下标线索）、图表题注、参考文献，并给出页级/区块级证据与
  不确定项时触发。执行：输入检查、pdftotext/mutool 词级抽取、栏检测与阅读顺序重建、标题与
  章节识别、表格网格重建、扫描页 OCR、结果装配与诚实校验；产物写 /app/output/result.json
  （含 case_id 与 output_contract 全部字段）。触发词：解析、PDF 解析、文献解析、版式分析、
  阅读顺序、表格提取、公式提取、OCR、文字提取、parse、extract、layout、table、ocr。
  注意：纯内容问答、仅翻译、仅总结不触发全文版式解析；材料缺失、无文字层、OCR 不可用、
  乱码与无法判读处如实标注，不补造数据、不伪造运行日志与成绩。
---

# literature-pdf-parser — 科研 PDF 版式感知解析

把真实科研论文 PDF 解析成**可复核的结构化结果**，而不是一段"看起来像全文"的线性文本。四条底线对应题面四问：

- **提得全**：正文、图表题注、脚注与参考文献逐字抽取，不漏行、不丢段、页眉页脚不混进正文。
- **排得对**：双栏/多栏按原版面顺序输出（先通栏，再逐栏自上而下），不串栏、不错行、不把相邻段拼成一句。
- **拆得清**：章节层级、表格行列与单元格、公式上下标与希腊字母还原成可继续处理的结构。
- **核得回**：每段文字、每张表格、每个公式都能指回原文页码与区块；读不出的如实标注，不靠猜补齐。

图表与公式按**结构元素**识别，不要求理解其科学含义。

各设计点与题面评分维度的对应关系见 `resources/rubric-alignment.md`（实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 / 生态贡献 10），Agent 复核时据此确认没有遗漏评分点。

## 0. 运行契约（先读）

1. 读 `/input/case.json`、`/input/task.md` 与实际附件（论文 PDF）。取 `case_id`、`output_contract`（`result.json` 必须回填的字段）、任务要求的解析范围（全文 / 指定页码 / 指定章节 / 指定表格或公式编号）。
2. 原输入只读；中间文件写 `/app/work`；最终结果与可编辑产物写 `/app/output`。
3. `/app/output/result.json` 必须含：`case_id`、`output_contract`（嵌套镜像）及其每个字段的**实际值**（作为顶层字段回填）、`status`、`parse`（结构化解析结果）、`evidence`、`uncertainty`、`change_records`、`artifacts`。
4. 证据用 PDF **1 基物理页码**；`loc` 补 `x0/y0/x1/y1`（页面点坐标，top-left 原点）、章节、表格/公式/图表编号。关键结论附原文引文。
5. 未报告、无法判断、OCR 不确定、材料冲突分别记录在 `uncertainty`；缺文字层、加密 PDF、乱码字体单独标注。不提交预制答案，不编造 OCR、软件状态、运行日志、对照实验或成绩。
6. 预算内先保存诚实的部分结果：每完成一步就更新 `/app/output/result.json` 骨架，脚本失败必须手工写结构等价的 result.json，不得为空。

## 1. 快速流程（按顺序；预算紧张先做 1、2、3、7，保证有可提交结果）

1. **落盘骨架**：读 `case.json` 取 `case_id` 与 `output_contract`，立即写 `/app/output/result.json` 骨架
   `{"case_id":"...","status":"partial","output_contract":{...}, ...}`，之后每批更新。
2. **输入检查**：运行
   ```bash
   python3 /skills/weekly-skill/scripts/inspect_input.py --input /input --work /app/work
   ```
   读 `/app/work/case_manifest.json`（`case_id`、`output_contract` 字段、PDF 文件列表），逐字读 `/input/task.md`。
3. **版式抽取**（核心）：
   ```bash
   python3 /skills/weekly-skill/scripts/extract_pdf.py /input/实际论文.pdf --work /app/work
   ```
   产出 `/app/work/pages.json`（逐页列/行/词/标题/表格/公式/阅读顺序/扫描标记）、`/app/work/segments.json`（带 loc 的段落片段）、`/app/work/text/<name>.txt`（重建阅读顺序文本）。核查多栏是否拆对、通栏标题/作者是否完整、页眉页脚页码是否分离。
4. **表格重建**：
   ```bash
   python3 /skills/weekly-skill/scripts/build_tables.py --pdf /input/实际论文.pdf --work /app/work
   ```
   产出 `/app/work/tables.json` 与 `/app/work/tables/*.md|html`。检查行列、合并单元格与跨页续表。
5. **扫描页 OCR**（仅当 pages.json 标出 scanned 页或任务要求时）：
   ```bash
   python3 /skills/weekly-skill/scripts/ocr_pages.py --pdf /input/实际论文.pdf --work /app/work
   ```
   读 `/app/work/ocr.json`；OCR 工具缺失时如实写 `unavailable`，不伪造文字。
6. **公式与特殊字符核验**：读 `pages.json` 中 `tag="formula"` 的行与 `resources/unicode-math-map.md`，把上下标小字号片段按 y 偏移与字号还原（例如 `x` + 上标 `2` → `x^2`、`σ` + 下标 `μν` → `σ_μν`、`∫` 上下限 → `∫_0^∞`），保留 Unicode（α β γ σ μ ν ∞ ∫ ∂ 等）。脚本已做小字号合并，但**务必对照 `pages.json` 每行的 `font.size`（mutool）与渲染页再核一遍**：行内公式的上下标、积分限、求和限是高频失分点。替换符/乱码处标 `?` 并记入 `uncertainty`。
7. **装配最终结果**：
   ```bash
   python3 /skills/weekly-skill/scripts/verify_and_assemble.py --input /input --work /app/work --output /app/output
   ```
   脚本直接产出**完整**的 `result.json`（`output_contract` 每个字段都已回填实际解析值，绝无 null 占位）、`document.md`、`evidence_map.json`、`verification_report.md`。**随后必须人工/Agent 语义回扫**（见第 4 节），修正标题、章节归属、表格跨页、公式上下标与阅读顺序后**就地更新** `result.json` 对应字段——不要从空骨架重写，只改需要修正的字段，保证结果始终完整可提交。

## 2. 输入检查

```bash
python3 /skills/weekly-skill/scripts/inspect_input.py --input /input --work /app/work
```

读 `/app/work/case_manifest.json`：确认 `case_id`、`output_contract` 字段、PDF 绝对路径。任务要求 PDF 而输入无 PDF 时报告材料缺失，`status="failed"` 并说明原因，不空想内容。

## 3. 版式抽取与核查

```bash
python3 /skills/weekly-skill/scripts/extract_pdf.py /input/实际论文.pdf --work /app/work [--pages all|first|3|2-5]
```

关键检查点（对应题面四问）：

- **提得全**：`pages.json` 每页 `n_chars`；`scanned=true` 表示该页文字层过少需 OCR。`layout_text` 是 `pdftotext -layout` 兜底，用于比对是否漏字。
- **排得对**：`pages.json` 每页 `gutters`（栏间留白）与 `columns`（列 x 范围）。双栏页应为 2 列；`reading_text` 应"先通栏（标题/作者/摘要/跨栏图表）→ 再左栏自上而下 → 再右栏自上而下"。`tag="pagenum"` 的页码已放最后。
- **拆得清**：`tag="heading"` 是章节标题，`tag="caption"` 是图/表题，`tag="formula"` 是公式行，`tag="pagenum"` 是页码。
- **核得回**：每行含 `loc`（page + x0/y0/x1/y1）；`evidence_map.json` 逐段带 loc 与原文。

常见问题与处置（不靠猜）：

| 现象 | 处置 |
|-|-|
| 双栏被合并为 1 列 | 看 `gutters` 是否为空；标题/通栏内容过宽会桥接栏间留白。用 `--pages` 单独重跑该页，或人工按 `pages.json` 的列 x 范围重排。 |
| 标题/作者被拆成两段 | 顶部通栏内容（`span="full"`）应在最前；如被拆，按其 y0 与字号合并回一行。 |
| 公式被拆散（`x` `2` 分列） | 小字号、y 偏移的字是上下标；按 `resources/unicode-math-map.md` 的规则合并为 `x^2` / `x_2`。 |
| 表格行粘在一起 | 运行 build_tables.py；它用词 y 中心聚类分行、框线分列，比线性文本可靠。 |
| 页眉页脚混进正文 | `tag="pagenum"` 已分离页码；期刊页眉/页脚多为页首尾短行，检查 `y0` 是否在页边距带。 |
| 疑似扫描页 | 运行 ocr_pages.py；不可用则列页码，`status="partial"`，`uncertainty.scanned_pages` 记录。 |

## 4. 结果语义回扫（装配后必做）

自动脚本产出是**候选结构**，Agent 必须逐项复核后才算完成：

1. **标题/作者/摘要**：`parse.title`、`parse.authors`、`parse.abstract` 与首页顶部对齐；作者被拆时合并。
2. **章节层级**：`parse.sections[]` 的标题、页码、段落顺序正确；编号保留（1 / 1.1 / 2）。
3. **表格**：`parse.tables[]` 的 `markdown` 行列与原文一致；跨页续表用 `notes` 标注；合并单元格用 `merge_hint`（rowspan/colspan）。
4. **公式**：`parse.formulas[]` 的 `raw` 保留 Unicode 与上下标记号；编号 `(1)` 与原文对应；不确定处标 `?` 并入 `uncertainty`。
5. **图表与参考文献**：图/表题进 `parse.figures`，参考文献进 `parse.references`，各带页码与 loc。
6. **证据一致性**：每个关键结论都能在 `evidence` 里指回页码/区块；无法判断不写成事实。

## 5. 输出契约

`/app/output/result.json` 结构（示意，最终以 `/input/case.json` 的 `output_contract` 为准，其每个字段都要在顶层回填）：

```json
{
  "case_id": "…",
  "output_contract": { "…": "…" },
  "status": "success|partial|failed",
  "parse": {
    "title": "…", "authors": "…", "abstract": "…",
    "sections": [{"level":1,"number":"1","title":"Introduction","page":1,"loc":{"page":1,"x0":72,"y0":317,"x1":200,"y1":330},"paragraphs":[{"text":"…","page":1,"loc":{}}]}],
    "tables": [{"page":1,"n_rows":3,"n_cols":3,"markdown":"| … |","html":"<table>…</table>","cells":[{"row":0,"col":0,"text":"Method"}],"loc":{}}],
    "formulas": [{"page":1,"raw":"E = mc^2,  σ_μν = ∂_μ A_ν − ∂_ν A_μ  (1)","loc":{}}],
    "figures": [{"caption":"…","page":1,"loc":{}}],
    "references": [{"text":"…","page":1,"loc":{}}]
  },
  "evidence": {"segments":[…], "n_pages":2, "n_segments":37, "n_chars":5000},
  "uncertainty": {"scanned_pages":[], "mojibake":[], "ocr_missing":[], "issues":[]},
  "change_records": [{"step":"verify_and_assemble","note":"…"}],
  "artifacts": {"document_md":"…","evidence_map":"…","verification_report":"…"}
}
```

每个案例输出：`result.json` + `document.md` + `evidence_map.json` + `verification_report.md`。

## 6. 异常处理

| 情况 | 识别 | 处置 |
|-|-|-|
| 加密 PDF | `pdfinfo` 报 encrypted | `status="failed"`，`uncertainty` 记录，不尝试破解 |
| 无文字层扫描件 | `pages.json` `scanned=true` | 跑 ocr_pages.py；OCR 不可用则 `status="partial"`，列页码 |
| OCR 工具缺失 | ocr_pages.py 返回 unavailable | 如实记录，不伪造文字 |
| 乱码/替换符 | `�` 或 mojibake | 标 `?` 进 `uncertainty.mojibake`，不猜替换 |
| 表格无框线 | build_tables 用词栅格兜底 | 仍失败则输出区域内行文本 + `notes` |
| 脚本失败 | 非零退出 | 读 stderr；用 pdftotext -layout 兜底，手工写等价 result.json |
| 材料缺失/残缺 | case.json 无 PDF | `status="failed"` 或 `partial`，说明缺什么 |

## 7. 依赖

- 必需：Python 3.10+（纯标准库，脚本无需第三方包）；Poppler（`pdftotext`/`pdftoppm`/`pdfinfo`）。
- 可选增强：MuPDF（`mutool`，用于字号/粗细与表格框线）；Tesseract 或其他 OCR 工具（扫描页）；LibreOffice（Office 预览）。
- 缺 `mutool` 时脚本自动降级：字号用词高估计，表格用文本栅格兜底；缺 OCR 时如实标 unavailable。

## 8. 自查方法

1. `verification_report.md`：`status` 非 failed；`issues` 逐条处理。
2. 双栏页 `columns` 数 = 2，`reading_text` 先通栏后逐栏；`reading_text` 与 `pdftotext -layout` 对比，确认无串栏。
3. 每个表格 `markdown` 行列与渲染页一致；跨页续表有标注。
4. `result.json` 的 `case_id` 与 `/input/case.json` 一致；`output_contract` 每个字段都在顶层回填了实际值。
5. 关键结论都有 `loc` 证据；读不出的都在 `uncertainty`，没有把不确定写成事实。

## 9. 最小调用示例（示意，不代表正式案例）

输入 `/input/case.json`：
```json
{"case_id": "demo-001", "output_contract": {"parse_result": "object", "evidence": "object"}}
```
输入 `/input/paper.pdf`：一篇双栏论文。

```bash
python3 /skills/weekly-skill/scripts/inspect_input.py --input /input --work /app/work
python3 /skills/weekly-skill/scripts/extract_pdf.py /input/paper.pdf --work /app/work
python3 /skills/weekly-skill/scripts/build_tables.py --pdf /input/paper.pdf --work /app/work
python3 /skills/weekly-skill/scripts/verify_and_assemble.py --input /input --work /app/work --output /app/output
```

示意输出 `result.json` 片段（**示例**，非任何正式案例结果）：
```json
{
  "case_id": "demo-001",
  "status": "success",
  "output_contract": {"parse_result": "object", "evidence": "object"},
  "parse_result": {"title": "A Synthetic Paper", "sections": [{"title": "Introduction", "page": 1}]},
  "evidence": {"n_pages": 2, "segments": [{"page": 1, "loc": {"page": 1, "x0": 72, "y0": 250, "x1": 300, "y1": 259}, "text": "…"}]}
}
```
