# 最小调用示例（合成示例，非正式测试输出）

以下仅说明接口；实体和数值是明确虚构的合成数据，不能作为科研结论或固定案例答案。

可直接运行的完整题集示例位于 `examples/task_set_example/`，推荐用 `scripts/self_test.py` 在包外执行双跑、导出、审计和失败注入。

输入材料：`example_notes.txt` 内容：“在合成模型中，处理 X 后指标 Y 从 1 变为 2 a.u.；该示例不检验因果。”

规格片段：

```json
{
  "spec_version": "1.1.0",
  "case_id": "synthetic-example",
  "title": "合成示例：处理与指标",
  "mode": "generate",
  "canvas": {"preset": "a4_landscape"},
  "panels": {
    "problem": {"title": "问题", "summary": "示例指标如何变化"},
    "method": {"title": "方法", "summary": "合成处理与测量"},
    "result": {"title": "结果", "summary": "仅报告观测"},
    "conclusion": {"title": "结论", "summary": "不作因果推断"}
  },
  "entities": [
    {"id": "x", "label": "处理 X", "panel": "method", "kind": "sample", "order": 1, "evidence": {"source_file": "example_notes.txt", "line": "1", "quote": "处理 X", "confidence": 1.0}},
    {"id": "y", "label": "指标 Y", "panel": "result", "kind": "measurement", "order": 1, "evidence": {"source_file": "example_notes.txt", "line": "1", "quote": "指标 Y", "confidence": 1.0}}
  ],
  "relations": [
    {"id": "x-y", "from": "x", "to": "y", "type": "process", "label": "测量", "evidence": {"source_file": "example_notes.txt", "line": "1", "quote": "处理 X 后指标 Y", "confidence": 1.0}}
  ],
  "data": [
    {"id": "y-value", "label": "指标 Y", "panel": "result", "group": "处理 X", "value": 2, "unit": "a.u.", "verbatim": {"value": "2", "unit": "a.u."}, "evidence": {"source_file": "example_notes.txt", "line": "1", "quote": "变为 2 a.u.", "confidence": 1.0}}
  ],
  "scale": null,
  "uncertainty": ["合成示例，不对应真实实验。"]
}
```

调用：

```bash
python scripts/generator_template.py --spec synthetic-spec.json --output-dir example-output
python scripts/export_preview.py --svg example-output/synthetic-example.svg --output-dir example-output --dpi 300 --spec example-output/spec.json --source-map example-output/source_map.json
```

示意输出：`synthetic-example.svg`、`.png`、`.pdf`、`source_map.json`、`export_check.json`。这些文件只在本地小样运行目录生成，不包含在 Skill 提交包中。完成交付前还必须按 `SKILL.md` 阶段 7 做第二次生成、复现比较、六要素审计和效率记录。
