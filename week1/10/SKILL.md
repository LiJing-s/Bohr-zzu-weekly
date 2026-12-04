---
name: literature-notes
description: 将真实科研论文总结为与章节对齐、字段齐备、逐条可回链原文、可复用检索的结构化笔记（论文卡片 + 章节笔记 + 知识点 + 图/表/公式/关键数值 + 证据映射）。适用于文献总结、结构化笔记、论文卡片、章节摘要、知识点提取、来源回链与结果复核；不用于脱离原文的一般写作，或无来源、无定位的笔记拼贴与通读摘要改写。
---

# 文献总结与结构化笔记

把一篇真实论文转成**对得上、留得住、找得回、用得上**的结构化笔记。确定性脚本负责案例识别、PDF 提取、章节骨架、组装与校验；论文内容由你依据真实提取文本产出，每个关键论断绑定证据 ID。字段口径见 [references/field_dictionary.md](references/field_dictionary.md)，完整方法与异常表见 [references/method.md](references/method.md)，增益验证见 [references/gain_verification.md](references/gain_verification.md)。

## 运行契约

1. 读取 `/input/case.json`、`/input/task.md` 与实际附件，识别 `case_id`、原始 `output_contract`、问题范围、语言与交付格式；不假设正式案例内容。
2. 中间文件写 `/app/work`，最终结果写 `/app/output`。预算内先保存诚实部分结果，再逐步完善。
3. `/app/output/result.json` 必须含完全匹配的 `case_id`、原始 `output_contract` 全部字段、`status`、`sources`、`evidence`、`uncertainty`、`change_records`、`artifacts`；非 `success` 必须有具体 `status_reason`。
4. 证据用 PDF 1 基物理页码，`locator` 补印刷页码、章节/段落、图表/公式号；关键结论附逐字引文。未报告、无法判断、OCR 不确定、材料冲突分别记录，不写成事实。
5. 不提交预制答案，不编造 OCR、软件状态、运行日志、对照实验或成绩。

## 调用步骤

`SKILL_DIR` 为 Skill 安装目录（Harbor 评测中通常为 `/skills/weekly-skill`）。脚本失败读错误并非零退出，不声称后续步骤已完成。

```bash
python3 "$SKILL_DIR/scripts/inspect_case.py" --input /input --work /app/work
# 读 /app/work/case_manifest.json 与 output_contract.json，再逐字读 /input/task.md

python3 "$SKILL_DIR/scripts/extract_pdf.py" /input/实际论文.pdf \
  --out /app/work/paper --render-pages 1
# 用逐页文本、bbox-layout.html 与渲染图核查阅读顺序、表格与公式

python3 "$SKILL_DIR/scripts/detect_sections.py" \
  --extract-dir /app/work/paper --out /app/work/sections_skeleton.json

# 依据核验文本写 /app/work/notes_spec.json（字段见 field_dictionary.md），再组装
python3 "$SKILL_DIR/scripts/build_notes.py" /app/work/notes_spec.json --out /app/output
# 产出 structured_notes.md、paper_card.json、notes_data.json、evidence_map.json

python3 "$SKILL_DIR/scripts/verify_notes.py" \
  --spec /app/work/notes_spec.json --extract-dir /app/work/paper \
  --skeleton /app/work/sections_skeleton.json --out /app/work/verification_report.json
# fails 必须修正后重跑；warnings 逐条复核（修引文/补章节/写 uncertainty）

python3 "$SKILL_DIR/scripts/check_result.py" \
  --case /input/case.json --result /app/output/result.json --output-dir /app/output
```

## 完成标准（Definition of done）

提交 `result.json` 前逐项确认：

- [ ] `case_id` 与 `case.json` 完全一致；原始 `output_contract` 字段全部出现。
- [ ] `paper_card` 八项（研究问题、目标、数据/材料、方法、主要发现、结论、局限、成立条件）全部非空；未报告项写成显式“未报告（第 X 页）”。
- [ ] `sections[]` 覆盖论文真实章节，`order` 与阅读顺序一致，每节至少一条带证据的 `key_point`。
- [ ] 论文含图/表/公式/关键数值时，`figures`/`tables`/`formulas`/`key_numbers` 均有条目且带证据。
- [ ] `knowledge_points[]` 术语规范化，同义/缩写并入同一 `kp_id` 的 `aliases`，无重复条目。
- [ ] 每个关键论断、字段、变量、知识点、图、表、公式、数值都绑定 `evidence` ID；证据含 1 基物理页、`locator` 与逐字 `quote`。
- [ ] `verify_notes.py` 无 `fails`，`warnings` 已逐条处置。
- [ ] `check_result.py` 返回 `valid: true`；所有 `artifacts` 相对路径存在。

## 四条主线的硬规则

- **对得上**：以 `detect_sections.py` 骨架为起点，对照渲染图核实真实标题层级，不套通用摘要模板；不把摘要、图注、脚注、参考文献混入正文。
- **留得住**：方法条件、阈值、假设、排除标准、数值、单位、变量定义与限定词逐字保留，不得四舍五入或泛化；`validity_conditions` 单列结论成立的前提。
- **找得回**：锚点粒度与结论重要性匹配；主要发现精确到段落/图表，术语定义精确到定义句；`verify_notes.py` 校验引文命中。
- **用得上**：产出机器可读 `paper_card.json`、`notes_data.json`、`evidence_map.json`；术语归并避免重复/矛盾；机器可判定与人工须确认的边界写清。

## 异常处理（遇到即按此处置）

| 情况 | 处置 |
|---|---|
| 无文字层/扫描件 | 渲染并检查实际 OCR 工具与语言包；不可用则列出页码、标 `partial`，不补写内容、不声称 OCR 完成 |
| 加密/损坏 PDF | 保留 `pdfinfo`/提取错误；仍失败则 `partial`/`failed` 并给具体原因 |
| 双栏/多栏错序 | 结合 bbox 坐标与渲染图核实；不确定的边界写 `uncertainty`，保留原始定位 |
| 图表/公式缺失或为图片 | 图/表/公式字段写“缺失/为图片”，保留图像定位并标注待人工核对 |
| 超长文 | 优先保存 `result.json`、`evidence_map.json` 与已验证卡片，再扩展非关键内容 |
| 非中文论文 | 笔记语言跟随 `task.md`；术语保留原文并给中文译名放入 `aliases` |
| 材料冲突 | 并列记录各方原文与位置，不擅自裁决为事实 |

## 依赖与最小示例

依赖 Python 3.10+（脚本仅标准库）与 Poppler（`pdfinfo`/`pdftotext`/`pdftoppm`）。缺依赖时保留已完成解析与 `notes_spec.json`，状态设 `partial` 并说明人工接管步骤，不得假装已完成。

```bash
python3 "$SKILL_DIR/scripts/build_notes.py" \
  "$SKILL_DIR/assets/example_notes_spec.json" --out /tmp/example-notes
```

示意输出为 `structured_notes.md`、`paper_card.json`、`notes_data.json`、`evidence_map.json`，返回 `status: success`。`assets/example_notes_spec.json`、`assets/paper_card_template.json` 均标注 `example: true`，不代表任何正式案例结果。
