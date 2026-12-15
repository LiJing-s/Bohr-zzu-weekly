# 最小调用示例（合成材料，非正式答案）

本例只演示从页级计划到可编辑 PPTX、结构审计和 PDF/PNG 导出的接口。
所有论文文本和数值均为人工构造，不能作为真实科研结论、组织方案例、对照白板或评分证据。

## 输入

- `minimal_source.md`：合成科研材料。
- `minimal_slide_plan.json`：已按材料逐页映射的调用输入。
- `toy_workflow.svg`：与图1对应的文本矢量流程示意，不是实验数据。
- `expected_output.example.json`：**仅示意输出字段**，不是实际生成结果。

真实使用时，Agent 必须先从实际论文和任务说明建立计划；不能直接套用本例内容。

## 调用

在本文件所在提交包的根目录执行（输出目录可替换）：

```bash
OUT="${TMPDIR:-/tmp}/paper-ppt-minimal-example"
mkdir -p "$OUT"

python3 scripts/validate_plan.py \
  --plan examples/minimal_slide_plan.json \
  --report "$OUT/plan_validation.json"

/usr/bin/python3 scripts/uno_deck.py \
  --plan examples/minimal_slide_plan.json \
  --output "$OUT/presentation.pptx" \
  --work-dir "$OUT/uno" \
  --report "$OUT/build_report.json"

python3 scripts/pptx_audit.py \
  --pptx "$OUT/presentation.pptx" \
  --report "$OUT/structure_audit.json"

python3 scripts/render_deck.py \
  --pptx "$OUT/presentation.pptx" \
  --output-dir "$OUT/rendered" \
  --report "$OUT/render_report.json"
```

`/usr/bin/python3` 是常见Linux UNO解释器位置，实际应使用能成功执行
`import uno`的解释器，不存在时可改用题目指定的PPT工具。真实模板任务还必须传入
`--template /actual/provided/template.pptx`，并独立检查模板和起始 deck 内容。

脚本成功只说明相应技术步骤完成。使用者仍须打开逐页预览、记录视觉问题、修复并复核，
同时回查原始论文中的主张、数字、单位、图表身份与限制。
