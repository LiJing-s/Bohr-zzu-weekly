# 最小调用示例（仅示接口，不是正式案例或输出）

本示例使用占位文件名，不代表任何固定测试论文。执行时必须读取实际 case.json 并用真实路径替换。

## 示例输入

```text
/input/case.json
/input/task.md
/input/actual_paper.pdf
/input/actual_template.pptx
/app/work/environment/resources.yaml
```

`case.json` 的抽象结构示意：

```json
{
  "case_id": "example-only",
  "task_type": "build-from-scratch",
  "materials": {"paper": "actual_paper.pdf", "template": "actual_template.pptx"},
  "audience": "actual audience from case",
  "max_slides": 8,
  "output_contract": {
    "pptx_path": "",
    "pdf_path": "",
    "png_paths": []
  }
}
```

这里只说明调用接口；实际案例可能使用不同字段名、嵌套方式或 edit-adapt 起始 deck，不能套用本示例猜测。

## 示例调用

```bash
export SKILL_DIR=/skills/weekly-skill
export PAP_DEADLINE_EPOCH=$(( $(date +%s) + 780 ))
python "$SKILL_DIR/scripts/inspect_inputs.py" --input-dir /input --work-dir /app/work
python "$SKILL_DIR/scripts/extract_pdf.py" --pdf /input/actual_paper.pdf --out /app/work/paper --render --dpi 120
python "$SKILL_DIR/scripts/inspect_template.py" --pptx /input/actual_template.pptx --out /app/work/template_map.json
```

Agent 随即阅读真实分页内容与模板 map，产出 outline 和 deck_plan。以下命令假定计划已经由实际证据填写，**不存在可直接使用的预回答计划**：

```bash
python "$SKILL_DIR/scripts/validate_plan.py" --plan /app/work/deck_plan.json --extraction-report /app/work/paper/extraction_report.json --out /app/work/plan_validation.json
python "$SKILL_DIR/scripts/generator_template.py" --plan /app/work/deck_plan.json --validation /app/work/plan_validation.json --output /app/output/example-only.pptx --report /app/output/generation_report.json --evidence-out /app/output/evidence_map.json
python "$SKILL_DIR/scripts/check_deck.py" --pptx /app/output/example-only.pptx --plan /app/work/deck_plan.json --evidence-map /app/output/evidence_map.json --out /app/output/deck_check.json
python "$SKILL_DIR/scripts/render_export.py" --pptx /app/output/example-only.pptx --output-dir /app/output --case-id example-only --out /app/output/export_check.json
```

查看全部 PNG 后，将实际视觉复核记入 visual_review 并再次运行 render_export，最后按 `SKILL.md` 阶段 8 封装 result.json。

## 示意输出（并非本示例已经生成）

```text
/app/output/example-only.pptx        # 可编辑源文件
/app/output/example-only.pdf         # 实际渲染后的 PDF
/app/output/example-only_page_001.png # 每页均有对应预览
/app/output/outline.json
/app/output/deck_plan.json
/app/output/plan_validation.json
/app/output/evidence_map.json
/app/output/deck_check.json
/app/output/export_check.json
/app/output/result.json
```

若渲染器、字体检查或逐页复核没有实际执行，相应字段应为 not-run/warn，result 使用 partial/failed，不得直接把上面的示意清单当真实工件清单。
