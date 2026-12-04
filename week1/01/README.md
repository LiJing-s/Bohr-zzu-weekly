# 文献文档解析 Skill（literature-pdf-parser）

围绕真实科研 PDF 高频解析难点的可复用 Skill：**词级坐标抽取 + 多栏阅读顺序重建 + 章节/表格/公式结构识别 + 扫描页 OCR**。
对应题面四问：提得全、排得对、拆得清、核得回。

## 用途与适用条件

- 用途：把一篇科研论文 PDF（或任务指定页面/章节区间）解析成可复核的结构化结果（正文、章节层级、表格、公式、图表题注、参考文献），并给出页级/区块级证据。
- 适用：有文字层的双栏/多栏/单栏 PDF、Office 转 PDF；扫描版走 OCR 通道。
- 不适用/降级：加密 PDF（如实报 failed）、纯图片且 OCR 不可用（标 partial + 页码）、公式与表格整体为图片（标待人工核对）。

## 方法（关键设计）

1. **提得全**：`extract_pdf.py` 用 `pdftotext -bbox-layout` 逐词取坐标 + `pdftotext -layout` 兜底，保留 Unicode；页眉页脚/页码单独标记，不混进正文。
2. **排得对**：词级 x 覆盖率检测栏间 gutter，跨栏词判定通栏；重建顺序为"先通栏 → 左栏自上而下 → 右栏自上而下"，解决双栏串栏。
3. **拆得清**：标题识别（字号/粗细/编号/关键词）、章节分段；`build_tables.py` 用框线 + 词 y 聚类重建表格行列与合并单元格，输出 Markdown/HTML/JSON；公式行按数学符号 + 小字号上下标识别，`unicode-math-map.md` 给出上下标还原与特殊字符保真规则。
4. **核得回**：每个段落/表格/公式带 `loc`（页码 + 点坐标），`evidence_map.json` 逐段回链；读不出的如实标注，不靠猜补齐。

## 目录结构

```
SKILL.md                        # 技能主文件（frontmatter + 流程 + 输出契约 + 异常表 + 最小示例）
README.md                       # 本说明
resources/layout-rules.md       # 阅读顺序/栏/标题/表格/页眉页脚规则与阈值
resources/unicode-math-map.md   # 公式与特殊字符保真、上下标还原、乱码处置
resources/ocr-postcheck.md      # 扫描页图像预处理、OCR 工具选择与后处理校验
resources/rubric-alignment.md   # 各设计点与题面评分维度的对应关系
scripts/inspect_input.py        # 读 /input/case.json + task.md → case 清单
scripts/extract_pdf.py          # 词级抽取 + 栏检测 + 阅读顺序 + 标题/公式/表格区域 + 扫描页标记
scripts/build_tables.py         # 表格网格重建（Markdown/HTML/JSON）
scripts/ocr_pages.py            # 扫描页渲染 + OCR + 后处理
scripts/verify_and_assemble.py  # 装配 result.json + 校验报告 + 证据映射
```

## 输入输出

- 输入：`/input/case.json`（`case_id`、`output_contract`）、`/input/task.md`、论文 PDF。
- 中间：`/app/work/{case_manifest,pages,segments,tables,ocr}.json`、`/app/work/text/`、`/app/work/tables/`、`/app/work/ocr/`。
- 输出：`/app/output/result.json`（含 `case_id`、`output_contract` 回填、`parse`、`evidence`、`uncertainty`、`change_records`、`artifacts`）、`document.md`、`evidence_map.json`、`verification_report.md`。

## 依赖

- 必需：Python 3.10+（脚本纯标准库、无第三方依赖）、Poppler（`pdftotext`/`pdftoppm`/`pdfinfo`）。
- 可选增强：MuPDF（`mutool`，字号/粗细 + 表格框线）、Tesseract 或其他 OCR（扫描页）、LibreOffice（Office 预览）。
- 缺失时降级并如实记录：无 `mutool` 用词高估字号 + 文本栅格兜底表格；无 OCR 标 unavailable。

## 限制与失败处理

- 不做版面/公式的深度学习训练，解析质量由 Poppler/MuPDF 抽取 + 本 Skill 的几何规则 + 调用方 Agent 语义复核共同决定。
- 图表与公式按结构元素识别，不要求理解科学含义；公式上下标无法确定时保守标注，不臆造。
- 自动判定不了的（合并单元格归属、跨页续表、低置信 OCR、乱码）写入 `uncertainty` 或 `needs_human_review`，不写成事实。
- 脚本失败返回非零并打印原因；脚本不可用时 Agent 必须手工写结构等价的 `result.json`，不得为空。

## 自查方法

运行 `verify_and_assemble.py` 后读 `verification_report.md`：
确认 `status` 非 failed、`issues` 已逐条处理、双栏页 `columns` 数正确、每个表格 `markdown` 行列与渲染页一致、`result.json` 的 `case_id` 与 `output_contract` 字段与 `/input/case.json` 一致、关键结论都有 `loc` 证据。

## 最小调用示例

见 `SKILL.md`「最小调用示例」；示意输入输出均明确标注为示例，不代表任何正式案例结果。
