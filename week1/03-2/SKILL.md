---
name: literature-translator
description: 科研文献双语翻译（中英互译）。建立带哈希的原文结构清单，执行术语锁定、跨页接续和段落级双语对照，核验段序、源文完整性、数字、单位、公式、引用、否定与限定强度，输出 result.json 并独立检查契约与产物。用于文献翻译、双语对照；不用于摘要、润色或一般问答。
---

# literature-translator — 科研文献双语翻译

把真实科研文献翻译成**可核验的双语对照译文**，而不是一段"大意"或一次改写。四条底线：译得全（不漏段/不重段/不错位）、
译得准（术语/指代/否定/限定/数字单位/公式/引用一致）、可核验（每段回指原文定位并写清依据）、译不准处显式标注不含混。

## 0. 运行契约（先读）

1. 读 `/input/case.json`、`/input/task.md` 与实际附件（论文 PDF 等）。取 `case_id`、`output_contract`（result.json 必须回填的字段）、
   语言方向（`source`→`target`，默认英译中）、翻译范围（`scope`：全文/摘要/指定段落/图表题注等）。
2. 原输入只读；中间文件写 `/app/work`；最终结果与可编辑产物写 `/app/output`。
3. `/app/output/result.json` 必须含：`case_id`、`output_contract` 全部字段（同时作为顶层字段与嵌套 `output_contract` 镜像）、
   `status`、`sources`、`evidence`、`uncertainty`、`change_records`、`artifacts`，以及本技能规范的双语结构 `translation`。
4. 证据用 PDF 1 基物理页码；`loc` 补段落/章节/图表/公式/文献编号。关键译法附原文引文。未报告、无法判断、OCR 不确定、材料冲突分别记录。
5. 不提交预制答案，不编造 OCR、软件状态、运行日志、对照实验或成绩。预算内先保存诚实的部分结果。

## 1. 快速流程（按顺序；预算紧张优先保证 1、2、3、5、8、9，先保存可核验的部分译文）

1. **检查输入并落盘骨架**：运行
   `python3 /skills/weekly-skill/scripts/inspect_input.py --input /input --work /app/work --output /app/output`。
   该命令读取 `case.json` 的 `case_id` 与 `output_contract`，并在 result.json 尚不存在时写入 `status=partial` 骨架；已有结果不会被覆盖。
2. **取源文**：运行 `extract_pdf.py`（内部使用 `pdftotext -layout`，可用 pypdf 回退）；无文字层则 OCR；Office/纯文本按原样读。不凭文件名臆测内容。
3. **重建段落并编号**：先读 `resources/segmentation-and-integrity.md`，按栏/页/章节边界拼回被截断句子，保留稳定段号、页码/栏/章节与 `source_sha256`，形成结构清单。
4. **建术语表**：抽取领域术语→锁定唯一译名（口径见 `resources/style-guide.md` 与 `resources/qualifier-ladder.md`）。先定术语再翻。
5. **逐段翻译**：携带术语表与相邻段上下文翻译；图注/表头/公式行/参考文献条目各作独立单元；每段写译法依据。
6. **机器自检**：运行
   `python3 /skills/weekly-skill/scripts/verify_and_assemble.py --work /app/work --output /app/output`
   得到数字/引用/图表/术语/否定的逐段核验清单，`needs_human_review` 逐条人工确认并修正。
7. **人工守恒回扫**：数字/单位/公式/引用/图表指代/否定/限定强度/因果-相关-让步/指代逐段复查（见第 5 节）。
8. **装配最终结果**：同上脚本确定性写出 `result.json`（含 `case_id` 与 `output_contract` 回填）、`structure_inventory.md`、
   `terminology_table.md`、`bilingual_alignment.md`、`verification_report.md`、`evidence_map.json`。**若脚本因任何原因不可用，Agent 必须手工写出结构等价的 result.json，不得为空。**
9. **独立契约检查**：运行
   `python3 /skills/weekly-skill/scripts/check_result_contract.py --case /input/case.json --result /app/output/result.json --check-files`。
   返回非零时逐项修复并重跑；该检查只验证结构、字段与文件，不证明翻译质量。

## 2. 输入检查

```bash
python3 /skills/weekly-skill/scripts/inspect_input.py --input /input --work /app/work --output /app/output
```

读生成的 `/app/work/case_manifest.json`（`case_id`、`output_contract` 字段、文件列表），逐字读 `/input/task.md`。没有 PDF 而任务要求 PDF 时报告材料缺失。

## 3. PDF 抽取与核查

```bash
python3 /skills/weekly-skill/scripts/extract_pdf.py /input/实际论文.pdf --work /app/work --render-pages first
```

生成 `/app/work/text/<pdf>.txt`（`\f` 分页）与 `/app/work/segments.json`（`seg_id` 形如 `p3-s2`，含阅读顺序、源段哈希、PDF/全文哈希和空白文字页警告）。核查：多栏阅读顺序、跨栏跨页接续、公式是否乱码/成图、表格表头与合并单元格、页眉页脚/图注/表题/参考文献不混入正文。切分与对账规则见 `resources/segmentation-and-integrity.md`。疑似扫描页先查 OCR 工具，不可用则列页码并保留"部分完成"。

## 4. 术语表

```bash
python3 /skills/weekly-skill/scripts/build_glossary.py /app/work/segments.json --work /app/work
```

生成 `/app/work/glossary_draft.json`（缩略词/词组/高频词候选）。Agent 审阅后写 `/app/work/glossary.json`，每项含
`source/target/kind/pages/rationale/status`；确认锁定的术语设 `status=locked`，待确认设 `review`。规则：同一概念全篇唯一译名；标题→摘要→正文→图注→结论首次出现处定译名并沿用；
缩写首次给全称；语义确有差异的同义词不合并；冲突不自行裁决，记 `uncertainty` 并写倾向与依据。

## 5. 关系守恒清单（每段翻译后立即自查）

| 守恒项 | 要求 | 不可做 |
|---|---|---|
| 数字与单位 | 数字、单位、有效位数、±、≥、%、数量级、科学计数法逐字保留 | 四舍五入、换算单位（除非任务要求）、改数量级 |
| 公式与编号 | 数学式/化学式/LaTeX 原样保留或忠实转写，式号不改 | 重排、替换符号、改编号 |
| 文献引用 | `[1]`、`(Author, 2020)`、`\cite{}` 位置与编号不改 | 合并、拆分、重编号 |
| 图表指代 | `Fig. 3`→`图 3` 编号与指向不改（译名可本地化） | 改指向、改编号 |
| 否定范围 | `not all / cannot / does not necessarily` 否定范围不变 | 语序重排扩大/缩小否定范围 |
| 限定强度 | 见下方阶梯，不跨级 | 把"提示"改"证实"、删"可能" |
| 因果/相关/让步 | `causes`（因果）≠`associated with`（相关）；`although/however`（让步）不变 | 相关改因果、让步改顺承 |
| 条件与量词 | `if/unless/only when/至少/不超过/all/some/most` 保持 | 删条件、改量词范围 |
| 指代对象 | `this/it/such` 不清时用原文已有信息显式还原 | 张冠李戴、凭空补对象 |

**限定强度阶梯（不得跨级）**：`uncertain/unclear` < `may/might/could/possibly` < `suggest/imply/indicate` < `show/demonstrate` <
`confirm/prove/establish`。弱化词（`preliminary`、`in vitro`、`under these conditions`）是结果的一部分，不得为"更顺"而删。
完整口径见 `resources/qualifier-ladder.md` 与 `resources/style-guide.md`。

## 6. 翻译工作文件格式（Agent 写 `/app/work/translations.json`）

```json
{
  "segments": [
    {"seg_id": "p3-s2", "source_ids": ["p3-s2"], "page": 3, "kind": "body", "source": "原文", "target": "译文",
     "locator": "第 3 页第 2 段，§Methods", "rationale": "conformer→构象；cannot 保留为“不能”",
     "sentences": [{"si": "句1", "src": "…", "tgt": "…"}], "flags": []}
  ]
}
```

跨页/跨栏接续段合并为一段，`seg_id` 保留起止页（如 `p3-s4..p4-s1`），并在 `source_ids` 中列出被合并的全部原始段号（如 `["p3-s4", "p4-s1"]`）。`source` 必须与这些源段按顺序拼接后的原文一致，只允许空白排版差异；不得为消除警告修改源文。核验脚本检查漏段、重复、段序和源文完整性。译不准处写 `flags`（如 `[待确认]`）。

可选工作文件：`assumptions.json`（显式假设数组）、`uncertainty.json`（材料/OCR/术语等不确定项数组）、`change_records.json`（实际校改记录数组，含位置、原译、改译、原因）。装配脚本会原样纳入结果；不得事后编造修改记录。

## 7. 输出契约（result.json）

```bash
python3 /skills/weekly-skill/scripts/verify_and_assemble.py --work /app/work --output /app/output
```

结构（脚本生成，字段以 `/input/case.json` 的 `output_contract` 为准并镜像）。脚本对常见字段名作确定性映射；遇到不能识别的字段，不猜测填值。Agent 按 `/input/task.md` 在 `/app/work/contract_values.json` 写 `{"原字段名": 实际值}`，重新运行脚本即可显式覆盖映射。未填字段会使状态保持 `partial` 并进入人工确认清单。

```json
{
  "case_id": "<来自 case.json>",
  "status": "success | partial | failed",
  "language_direction": "en2zh",
  "scope": "full | abstract | section | captions | ...",
  "translation": {
    "title": {"src": "…", "tgt": "…", "loc": "…"},
    "segments": [
      {"seg_id": "P3", "page": 7, "loc": "page 7 §Discussion", "kind": "body",
       "src": "…", "tgt": "…", "rationale": "…", "flags": [],
       "verification": {"numbers": "ok", "units": "ok", "citations": "ok", "figrefs": "ok", "formulas": "ok", "negation": "ok", "qualifiers": "ok", "referents": "ok", "source_integrity": "ok"}}
    ],
    "figures_tables": [{"kind": "figure_caption|table_header|formula", "ref": "Fig. 3", "loc": "…", "src": "…", "tgt": "…"}],
    "references": [{"id": "[1]", "src": "…", "tgt": "…", "parsed": true, "note": ""}]
  },
  "terminology_table": [{"src": "…", "tgt": "…", "abbrev": "…", "first_use": "…", "note": "…"}],
  "verification_report": {"summary": {"segments_total": 0, "segments_translated": 0, "terms_locked": 0},
    "needs_human_review": [{"item": "…", "loc": "…", "reason": "…", "suggestion": "…"}]},
  "sources": [], "evidence": [], "uncertainty": [], "change_records": [], "artifacts": [],
  "output_contract": {"<镜像 case.json 的 output_contract 全部字段>"}
}
```

`status` 据实：全区间翻完、源文与段序对账无误且校验通过才 `success`；有缺口 `partial`；失败 `failed` 并写 `status_reason`。
产物同时写 `structure_inventory.md`、`terminology_table.md`、`bilingual_alignment.md`、`verification_report.md`、`evidence_map.json`。
核验同时检查原文没有或次数更多的异常新增数字/引用；脚本报 `warn` 只表示需回原文确认，不是自动判定翻译错误。
最后运行：

```bash
python3 /skills/weekly-skill/scripts/check_result_contract.py \
  --case /input/case.json --result /app/output/result.json --check-files
```

## 8. 异常与失败处理

| 情形 | 处置 |
|---|---|
| PDF 无文字层/扫描件 | OCR；置信度低片段标 `[可读性存疑]` 并给位置，不猜译 |
| 公式/表格为图片 | 保留图片定位（页码+图/表号），标注 `[图片公式/表格，待人工核对]` |
| 参考文献无法解析 | 引用标记原位保留；条目按原文抄录并标注 |
| 原文残缺/语言混杂 | 残缺处原样保留并记 `uncertainty`；不补造 |
| 超长输入 | 按章节/段落分批，术语表跨批共享，每批后回扫总段数 |
| 术语表冲突 | 不自行裁决，记 `uncertainty` + 倾向与依据 |
| 脚本不可用/失败 | 阅读错误并非零退出；Agent 手工写结构等价的 result.json，`status` 据实，不声称完成 |
| 预算不足 | 保存已完成部分，`status=partial`，写清已完成范围与缺口 |

## 9. 最小调用示例（合成示意，非正式案例）

`assets/minimal-demo/` 内含合成输入、原文结构、锁定术语和译文工作文件，用于验证完整接口，不能复用到正式案例。运行：

```bash
DEMO=/skills/weekly-skill/assets/minimal-demo
python3 /skills/weekly-skill/scripts/inspect_input.py --input "$DEMO/input" --work /tmp/translation-demo/work --output /tmp/translation-demo/output
cp "$DEMO"/work/*.json /tmp/translation-demo/work/
python3 /skills/weekly-skill/scripts/verify_and_assemble.py --work /tmp/translation-demo/work --output /tmp/translation-demo/output
python3 /skills/weekly-skill/scripts/check_result_contract.py --case "$DEMO/input/case.json" --result /tmp/translation-demo/output/result.json --check-files
```

预期示意结果：`status=success`，一个合并译文单元覆盖 2 个原文段，六项交付文件存在且结构检查通过。正式任务必须重新读取实际 `/input`、重新建段和翻译，并优先执行第 1 节的完整流程。

## 10. 预算与复核

- 结构清单、术语表、译文和核验报告边做边写盘；一批多段处理，避免反复读同一材料。
- 接近 58 次模型调用或 800 秒时停止扩大范围，运行装配与独立契约检查；未完成区间明确标 `partial`。
- 至少抽读标题、摘要、方法、结果、图注和结论做语义审校；机器检查通过不等于译文质量已被证明。
- 修改段号、源文或译文后必须重新装配，确保 JSON、Markdown、核验报告来自同一工作版本。

## 11. 依赖

Python 3.10+；Poppler（`pdftotext`/`pdftoppm`/`pdfinfo`）；可选 `pypdf`（回退）、OCR 工具（扫描页）、LibreOffice（Office 渲染预览）。
脚本纯标准库、无第三方依赖；依赖缺失时如实记录并降级，不假装已渲染/已识别。
