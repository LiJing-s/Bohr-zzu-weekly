# 最小调用示例（仅示接口，不是正式案例或预回答）

以下文件名、数值和输出均为占位接口。没有任何可直接用于真实论文的科学计划；执行时以实际 case、任务和来源替换。

## 输入契约示意

```json
{
  "case_id": "example-only",
  "task_type": "build-from-scratch",
  "materials": {"paper": "actual_paper.pdf", "template": "actual_template.pptx"},
  "audience": "actual audience",
  "max_slides": 8,
  "output_contract": {
    "files": {"pptx_path": "", "pdf_path": "", "png_paths": []},
    "delivery_note": ""
  }
}
```

真实 case 可能采用其他键、列表、嵌套结构或 edit-adapt 起始 deck，不能从文件名或本示例猜填。

## 提取、模板和保底 checkpoint

```bash
export SKILL_DIR=/skills/weekly-skill
export PAP_DEADLINE_EPOCH=$(( $(date +%s) + 780 ))
python "$SKILL_DIR/scripts/preflight_runtime.py" --out /app/work/runtime_preflight.json
python "$SKILL_DIR/scripts/inspect_inputs.py" --input-dir /input --work-dir /app/work
python "$SKILL_DIR/scripts/finalize_result.py" --case /input/case.json --output-dir /app/output --input-inventory /app/work/input_inventory.json --status partial --failed-reason "Before actual source reading"
python "$SKILL_DIR/scripts/extract_pdf.py" --pdf /input/actual_paper.pdf --out /app/work/paper --render --dpi 120
python "$SKILL_DIR/scripts/inspect_template.py" --pptx /input/actual_template.pptx --out /app/work/template_map.json
```

## Agent 根据实际证据填写的字段示意

`/app/work/outline.json` 必须满足 `assets/outline_template.json`。本例只给一个叙事成员的字段，而非全文预回答：

```json
{
  "sequence": 1,
  "claim": "[论文实际主张]",
  "role": "question 或实际其他角色",
  "source_refs": ["[原文章节/图号]"],
  "reason_here": "[放在这里如何服务主线]",
  "target_pages": [1]
}
```

`/app/work/deck_plan.json` 顶层必须有 `schema_version="1.1"`、`outline_path`、`slide_count_rule`、`coverage_notes` 及完整最终页。页数上限示例如下；精确页数案例把 mode 改为 exact，不能用至多 8 页冒充恰好 8 页：

```json
{
  "mode": "maximum",
  "value": 8,
  "title_closing_counted": true,
  "source_field": "case.json.max_slides（本例；实际按输入）"
}
```

一条 source 的接口是：

```json
{
  "source_type": "figure",
  "source_ref": "[原文实际图号]",
  "source_id": "/input/actual_paper.pdf",
  "pdf_page": 3,
  "quote": "[来自该 PDF 实际页的连续原句]",
  "attribution": "current-study",
  "supports": ["[最终页面或备注中由该来源支持的原句]"],
  "confidence": 0.95,
  "check": "pass"
}
```

只在本页原文、图面、归属和数字完成审查后写 check=pass。多来源分别给出各自的 supports，数字单位不得换写。对应 visual都是用实际图片文件与原文证据确定：

```json
{
  "path": "/app/work/paper/page_images/page-3.png",
  "source_id": "/input/actual_paper.pdf",
  "pdf_page": 3,
  "source_image_sha256": "[对实际图片计算的 64 位小写 SHA-256]",
  "source_ref": "[与本页 source 对应的原图号]",
  "kind": "figure",
  "evidence_nature": "measured",
  "panel": "[实际 panel；如果没有全景则省略]",
  "caption": "[保留原图号、条件和归属]",
  "crop": {"left": 10, "top": 30, "right": 10, "bottom": 20}
}
```

本例路径和 crop 不是通用的科研裁图答案。所有路径须来自实际文件，crop 必须在实际源图中保留必要图号、轴、单位、图例与条件。

## 校验、生成、渲染和复核调用

```bash
python "$SKILL_DIR/scripts/validate_plan.py" --plan /app/work/deck_plan.json --outline /app/work/outline.json --extraction-report /app/work/paper/extraction_report.json --template-map /app/work/template_map.json --out /app/work/plan_validation.json
python "$SKILL_DIR/scripts/generator_template.py" --plan /app/work/deck_plan.json --validation /app/work/plan_validation.json --output /app/output/example-only.pptx --report /app/output/generation_report.json --evidence-out /app/output/evidence_map.json
python "$SKILL_DIR/scripts/check_deck.py" --pptx /app/output/example-only.pptx --plan /app/work/deck_plan.json --evidence-map /app/output/evidence_map.json --out /app/output/deck_check.json
python "$SKILL_DIR/scripts/render_export.py" --pptx /app/output/example-only.pptx --output-dir /app/output --case-id example-only --out /app/output/export_check.json
python "$SKILL_DIR/scripts/prepare_review_template.py" --export-check /app/output/export_check.json --plan /app/work/deck_plan.json --deck-check /app/output/deck_check.json --out /app/work/visual_review.json
```

agent 必须实际查看全部 PNG，逐页替换复核表里的 not-run checks、填写 narrative_review、basis 和 reviewer 记录。不能把模板直接改名为通过版本；任一页面或计划变化都需要重新生成。完成真实科学/视觉复核后：

```bash
python "$SKILL_DIR/scripts/render_export.py" --pptx /app/output/example-only.pptx --output-dir /app/output --case-id example-only --plan /app/work/deck_plan.json --visual-review /app/work/visual_review.json --out /app/output/export_check.json
```

将最终 outline/deck_plan/plan_validation 复制到 `/app/output`，按 `SKILL.md` 的最终命令调用 `finalize_result.py`。嵌套的 `/delivery_note` 可用：

```json
{"/delivery_note": "[基于本轮实际工件与复核范围填写的交付说明]"}
```

## 示意输出（并非本示例已生成）

```text
/app/output/example-only.pptx
/app/output/example-only.pdf
/app/output/example-only_page_001.png
/app/output/outline.json
/app/output/deck_plan.json
/app/output/plan_validation.json
/app/output/evidence_map.json
/app/output/deck_check.json
/app/output/export_check.json
/app/output/generation_report.json
/app/output/result.json
```

未取得真实 PDF/PNG、字体嵌入未完成检查或逐页未复核时，对应项目必须为 warn/fail/not-run，结果仍为 partial/failed，不得把这份清单当真实工件清单。
