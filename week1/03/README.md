# 文献翻译 Skill（literature-translator）

围绕真实科研论文高频翻译难点的可复用 Skill：**术语表驱动 + 段落级双语对照 + 自动核验**。
聚焦题目四个考察点——术语稳、段落全、关系准、可核验。

## 用途与适用条件

- 用途：把一篇科研论文（或任务指定段落区间、摘要、图注表头）翻译成可复核的双语对照中文（可中英互译）。
- 适用：有可提取文字层的 PDF / Office / 纯文本；目标语言默认中文，按 `task.md` 调整。
- 不适用/降级：纯扫描件（需 OCR）、无文字层 PDF、公式/表格整体为图片（需标注待人工核对）。

## 方法（关键设计）

1. **术语稳**：脚本抽取缩略词/词组/高频词候选，Agent 锁定唯一译名（`status=locked`），翻译时按表强制回填，
   核验脚本逐段比对锁定术语的译名一致性。
2. **段落全**：`extract_pdf.py` 以 `pdftotext -layout` 按页切分并编号 `p{页}-s{段}`，跨页/跨栏接续由 Agent 合并，
   `seg_id` 保留起止页，`source_ids` 列出全部原始段号；核验脚本据此检查漏段、重段和错位。
3. **关系准**：`resources/qualifier-ladder.md` 给出限定强度阶梯与否定/因果-相关-让步守恒口径；
   核验脚本自动比对数字、单位、公式/图表编号、文献引用标记、否定与限定词是否保留。
4. **可核验**：每段译文带 `loc`（页码+段落/图表/公式/文献编号）、`rationale`、`flags`；
   产物含 `evidence_map.json` 逐段原文引文，译不准处显式标注。

## 目录结构

```
SKILL.md                        # 技能主文件（frontmatter + 流程 + 输出契约 + 异常表）
README.md                       # 本说明
GITHUB_URL.txt                  # 作品 GitHub 链接（第 1 行链接，第 2 行作品文件相对路径）
resources/qualifier-ladder.md   # 限定强度阶梯与守恒口径
resources/style-guide.md        # 学术翻译文体口径
scripts/inspect_input.py        # 读取 /input/case.json + task.md → case 清单
scripts/extract_pdf.py          # PDF 逐页文本 + 段落切分 + 页面渲染
scripts/build_glossary.py       # 术语候选抽取
scripts/verify_and_assemble.py  # 守恒核验 + result.json/双语对照/证据映射装配
```

## 输入输出

- 输入：`/input/case.json`（`case_id`、`output_contract`）、`/input/task.md`、论文 PDF。
- 中间：`/app/work/{case_manifest,segments,glossary_draft,glossary,translations,contract_values}.json`、`/app/work/text/`。
  其中 `contract_values.json` 仅在自动映射不能覆盖实际 `output_contract` 字段时需要，格式为 `{"原字段名": 实际值}`。
- 输出：`/app/output/result.json`（含 `case_id`、`output_contract` 镜像、`translation`、`terminology_table`、
  `verification_report`）、`bilingual_alignment.md`、`verification_report.md`、`evidence_map.json`。

## 依赖

- 必需：Python 3.10+、Poppler（`pdftotext`/`pdftoppm`/`pdfinfo`）。
- 可选：`pypdf`（回退）、OCR 工具（扫描页）、LibreOffice（Office 渲染预览）。
- 脚本纯标准库、无第三方依赖；缺失时降级并如实记录。

## 限制与失败处理

- 不做机器翻译模型训练，翻译质量由调用方模型 + 本 Skill 的术语锁定/分段/核验规则共同决定。
- 无法自动判定的问题（领域术语歧义、指代歧义、扫描页）写入 `verification_report.needs_human_review`
  与 `uncertainty`，不写成事实。
- 脚本失败返回非零并打印原因；脚本不可用时 Agent 必须手工写结构等价的 `result.json`，不得为空。

## 自查方法

先运行 `inspect_input.py --output /app/output` 写出不覆盖已有结果的 partial 骨架，再运行抽取、术语和翻译步骤。
运行 `verify_and_assemble.py` 后读 `verification_report.md`：确认 `segments_total == segments_translated`、
`missing/extra/duplicated_sources/duplicated_units` 均为空、`needs_human_review` 已逐条处理，且 `result.json` 的
`case_id` 与 `output_contract` 字段同 `/input/case.json` 一致。脚本的 `warn` 表示需核对，不自动断言译文错误。

## 最小调用示例

见 `SKILL.md`「最小调用示例」；示意输入输出均明确标注为示例，不代表任何正式案例结果。
