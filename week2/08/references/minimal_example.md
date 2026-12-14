# 最小调用示例（非正式案例）

以下只说明接口，所有内容均为合成示例，不是平台测试案例、正式输出或科研结论。

## 示例输入

`/input/case.json`：

```json
{
  "case_id": "synthetic-demo",
  "presentation_type": "group_meeting",
  "audience": "熟悉一般研究方法的项目组",
  "duration_minutes": 8,
  "slide_limit": 5,
  "template_path": "/input/template.pptx",
  "output_contract": {
    "editable_deck": "PPTX",
    "evidence_map": "JSON",
    "rendered_pdf": "PDF"
  }
}
```

源材料由实际论文或研究文件提供。Agent 先运行：

```bash
python /skills/weekly-skill/scripts/prepare_case.py --case /input/case.json --input-root /input --work /app/work --output /app/output
```

随后阅读实际源文本，填写 goal、audience、outline、两次 deck plan、evidence map 和 QA。示意性的单页记录如下：

```json
{
  "page_index": 2,
  "action": "new",
  "role": "question",
  "claim": "示例：现有流程尚不能区分两类输入",
  "bullets": [{"text": "示例：比较两类输入的处理路径", "evidence_ids": ["E001"]}],
  "evidence_ids": ["E001"],
  "visual": {"asset_path": null, "source_ref": null, "caption": "", "alt_text": "", "status": "not_needed"},
  "notes": {"transition": "示例：由报告目标进入待解决问题", "emphasis": "示例：解释区分为何影响后续设计", "backup_evidence": "示例：见来源第 1 页问题描述"},
  "duration_seconds": 60,
  "layout_name": "Title and Content",
  "evidence_strength": "medium",
  "on_slide_source": "示例来源：Section 1, PDF p. 1"
}
```

真实运行时，`quote` 必须来自实际材料，不能沿用此处的“示例”文字。

## 生成与交付

```bash
python /skills/weekly-skill/scripts/generator_template.py --case /input/case.json --plan /app/work/deck_plan.json --evidence /app/work/evidence_map.json --output /app/output/synthetic-demo.pptx --template /input/template.pptx
python /skills/weekly-skill/scripts/render_deck.py --deck /app/output/synthetic-demo.pptx --output-dir /app/output --manifest /app/output/render_manifest.json
```

示意输出（仅为文件名示例）：`synthetic-demo.pptx`、`synthetic-demo.pdf`、`synthetic-demo_pages/page-001.png`、`evidence_map.json`、`result.json`。实际 `status` 只有在生成、渲染和检查真实完成后才能确定。
