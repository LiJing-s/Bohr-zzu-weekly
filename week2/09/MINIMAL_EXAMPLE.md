# 最小调用示例（仅演示接口，不是预制答案或正式测试输出）

本示例只验证命令链和字段形状，不构成科研内容，也不代表高分汇报。实际运行时必须由 Agent 阅读真实论文、图表和任务约束后重写 `deck_plan.json`；不能直接提交本示例。

## 示例 case.json

```json
{
  "case_id": "minimal_demo",
  "task_type": "from_scratch",
  "template": "/input/actual_template.pptx",
  "sources": ["/input/actual_paper.pdf"],
  "output_contract": {
    "presentation": "minimal_demo.pptx",
    "pdf": "minimal_demo.pdf",
    "custom_contract_key": "preserve-this-value"
  }
}
```

`custom_contract_key` 演示未知原始键也会被保留到 `result.json`，不是平台固定字段。

## 示例 deck_plan.json

```json
{
  "case_id": "minimal_demo",
  "mode": "from_scratch",
  "source_deck": null,
  "constraints": {
    "max_slides": 2,
    "audience": "example audience",
    "duration_minutes": 2,
    "language": "zh-CN"
  },
  "design": {
    "min_body_font_pt": 16,
    "min_caption_font_pt": 10,
    "body_font_pt": 20,
    "title_font_pt": 28,
    "latin_font": "Arial",
    "cjk_font": "Noto Sans CJK SC",
    "accent_color": "#0057B8"
  },
  "slides": [
    {
      "page_index": 1,
      "slide_id": "example_cover",
      "kind": "cover",
      "action": "create",
      "layout": {"name": "Title Slide"},
      "title": "示例封面（非真实研究）",
      "subtitle": "仅验证模板继承",
      "body": [],
      "figures": [],
      "tables": [],
      "notes": "Example only.",
      "evidence": [],
      "page_number": null,
      "footer": null
    },
    {
      "page_index": 2,
      "slide_id": "example_content",
      "kind": "other",
      "scientific_content": false,
      "action": "create",
      "layout": {"name": "Title and Content"},
      "title": "示例内容页",
      "subtitle": null,
      "body": [
        {"text": "正式任务中，此处必须由实际论文证据支持。", "level": 0, "bullet": true, "bold": false, "accent": false}
      ],
      "figures": [],
      "tables": [],
      "notes": null,
      "evidence": [],
      "page_number": 2,
      "footer": "EXAMPLE ONLY"
    }
  ],
  "change_log": [],
  "uncertainty": ["本示例没有科研主张，不能作为正式学术汇报。"]
}
```

版式名称必须来自实际 `template_spec.json`；若模板没有上述名称，改为真实名称或使用 `layout.index`。字体必须经实际 font-discovery 核实。

## 最小执行链

```bash
python "$SKILL_DIR/scripts/inspect_template.py" /input/actual_template.pptx --out /app/work/template_spec.json
python "$SKILL_DIR/generator_template.py" --case /input/case.json --plan /app/work/deck_plan.json --template /input/actual_template.pptx --template-spec /app/work/template_spec.json --work /app/work --output /app/output
python "$SKILL_DIR/render_deck.py" --deck /app/output/minimal_demo.pptx --output-dir /app/output --method auto --basename minimal_demo
python "$SKILL_DIR/check_deck.py" --deck /app/output/minimal_demo.pptx --case /input/case.json --plan /app/output/deck_plan.json --template-spec /app/output/template_spec.json --content-map /app/output/content_layout_map.json --font-map /app/output/font_map.json --evidence-map /app/output/evidence_map.json --render-manifest /app/output/render_manifest.json --output-dir /app/output
```

没有真实 PDF/直接 PNG 渲染或没有实际第二次运行报告时，检查器会给出 `partial`，这是预期诚实行为，不是需要绕过的错误。完整成功链路见 `USAGE.md`。
