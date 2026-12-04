# 文献翻译 Skill（literature-translator）

面向真实科研论文的可复用翻译 Skill：**术语锁定 + 稳定段号 + 双语对齐 + 源文完整性与关系守恒核验**。目标是产出能够逐段回查原文的可编辑译文，而不是大意或自由改写。

## 用途与适用条件

- 用途：翻译一篇论文或任务指定的摘要、章节、段落、图注、表头、公式和参考文献，输出结构化双语结果。
- 适用：有可提取文字层的 PDF、Office 或纯文本；默认英译中，也支持中译英的规则提示与基础检查。
- 降级：扫描页需 OCR；多栏错序、图片公式/表格和模糊原文必须保留定位并标注，不得猜译。

## 关键方法

1. **术语稳**：候选术语经 Agent 审阅后以 `status=locked` 锁定，装配脚本只在源词出现处检查锁定译名。
2. **段落全**：`extract_pdf.py` 使用 `pdftotext -layout` 建候选段；合并段以 `source_ids` 列出全部原始段号，检查漏段、重段、额外段和段序错位。
3. **源文未被改写**：每个源段生成 SHA-256；译文单元的 `source` 必须与 `source_ids` 指向原文一致，禁止通过删段或改源文消除警告。
4. **关系准**：检查数字、单位、异常新增数字/引用、公式、图表编号、否定、限定强度和术语；指代与逻辑关系由 Agent 回原文复核。
5. **结果可复核**：结构清单、术语表、双语稿、核验报告和 evidence map 从同一工作版本生成，并由独立脚本检查 `output_contract` 与交付文件。

## 目录结构

```text
SKILL.md                                   # 主流程、输入输出、异常处理与最小示例
README.md                                  # 本说明
GITHUB_URL.txt                             # 公开作品链接，正式提交前核对
assets/minimal-demo/                       # 可重复运行的合成示例，非正式案例
resources/qualifier-ladder.md              # 断言强度、否定、因果与让步口径
resources/style-guide.md                   # 学术翻译文体与标注约定
resources/segmentation-and-integrity.md    # 多栏/跨页重建、段号与完整性规则
scripts/inspect_input.py                   # 输入清单 + 不覆盖已有结果的 partial 骨架
scripts/extract_pdf.py                     # PDF 抽取、页面预览、稳定段号与哈希
scripts/build_glossary.py                  # 术语候选抽取
scripts/verify_and_assemble.py             # 覆盖/源文/关系核验与六项产物装配
scripts/check_result_contract.py           # 独立 result.json 契约和产物检查
```

## 输入与输出

- 输入：`/input/case.json`、`/input/task.md` 和实际文献。`case_id`、翻译范围与 `output_contract` 以实际文件为准。
- 工作文件：`case_manifest.json`、`segments.json`、`glossary_draft.json`、`glossary.json`、`translations.json`；按需增加 `contract_values.json`、`assumptions.json`、`uncertainty.json`、`change_records.json`。
- 输出：
  - `result.json`：主结果、原始契约字段、状态、来源、证据、不确定性与修改记录；
  - `structure_inventory.md`：原文段号、顺序、类型、首尾文本和哈希；
  - `terminology_table.md`：锁定术语表；
  - `bilingual_alignment.md`：段落级双语稿；
  - `verification_report.md`：分类覆盖、段序和待确认项；
  - `evidence_map.json`：原文—译文—定位映射。

`contract_values.json` 用于自动映射无法覆盖的实际契约字段，格式为 `{"原字段名": 实际值}`；未知字段不得猜测填值。

## 调用步骤

```bash
python3 /skills/weekly-skill/scripts/inspect_input.py --input /input --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/extract_pdf.py /input/实际论文.pdf --work /app/work --render-pages first
python3 /skills/weekly-skill/scripts/build_glossary.py /app/work/segments.json --work /app/work
# Agent 对照页面重建阅读顺序，锁定 glossary.json，逐段翻译为 translations.json
python3 /skills/weekly-skill/scripts/verify_and_assemble.py --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/check_result_contract.py --case /input/case.json --result /app/output/result.json --check-files
```

可重复运行的最小示例见 `assets/minimal-demo/README.md`，其中数据和译文均为合成示意，不是正式案例答案。

## 依赖

- 必需：Python 3.10+、Poppler（`pdftotext`、`pdftoppm`、`pdfinfo`）。
- 可选：`pypdf`（抽取回退）、OCR 工具（扫描页）、LibreOffice（Office 预览）。
- 脚本只使用 Python 标准库，不联网，不需要安装第三方 Python 包。

## 限制与失败处理

- 脚本执行的是确定性启发式检查，`warn` 表示需要回原文核对，不等于自动确认翻译错误；结构检查通过也不证明语义翻译质量。
- 术语歧义、指代、因果/让步、OCR 和图片公式需 Agent 或人工复核；未决项进入 `needs_human_review` 与 `uncertainty`。
- 输入缺失、脚本错误和契约检查失败分别以明确状态/非零退出报告。部分完成时保存实际译文并写清缺口，不声称成功。
- 接近预算上限时先运行装配和契约检查，不牺牲已完成的可核验结果。

## 交付前自查

1. `segments_total == segments_translated`，`missing/extra/duplicated_sources/duplicated_units/order_mismatches` 均为空。
2. 正文、图注、表格、公式、参考文献的分类计数一致；合并段 `source_ids` 完整，源文校验为 `ok`。
3. `needs_human_review` 已逐项处理；`result.json` 的 `case_id` 与所有 `output_contract` 字段完整。
4. `check_result_contract.py --check-files` 返回 0，六项交付文件均来自最后一次装配。
