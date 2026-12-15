# 最小调用示例

> 本页的输入、输出均为**示例**，用合成材料演示接口与流程；不是平台正式案例，也不是正式测评结果。

## 输入

- `examples/case.example.json`：案例文件示例（`case_id`、材料清单、模板、输出契约字段）。
- `examples/example_material.md`：合成材料。
- `examples/deck_plan.example.json`：按材料整理出的 8 页计划（封面、主线、单图、双图、表格、长文本、分节、参考）。
- 一个 `.pptx` 模板（示例使用 python-pptx 默认模板并把主题中文字体设为 Noto Sans CJK SC）。
- 两张示例图片 `figs/fig1.png`（横版）、`figs/fig2_tall.png`（竖版）。

## 调用

```bash
python3 scripts/run_pipeline.py \
  --case case.example.json --template template.pptx \
  --plan deck_plan.example.json --figures . \
  --work-dir work --out-dir output --status success
```

## 示例输出

- `output/deck.pptx`：8 页；版式使用 Title Slide、Title and Content、Title Only、Two Content、Section Header；8 页标题均写入版式标题占位符（`inherited=true`）；封面副标题写入副标题占位符。
- `output/render/deck.pdf` 与 `render/page-1..8.png`：PDF 8 页，每页标题文字均在对应 PDF 页中出现。
- 字体检查：`Noto Sans CJK SC` 匹配；`Calibri` 在 LibreOffice 中由等宽字体 Carlito 替代（`metric_compatible_substitute`）。
- 唯一偏差：表格页新建表格形状（模板无表格占位符）。
- `output/result.json`：`status=success`，契约字段 `pptx`、`pdf`、`page_evidence_mapping`、`rendering_check`、`status`、`uncertainty` 全部非空；`page_evidence_mapping` 8 条，每条含页码、主张、来源、版式与继承记录。

## 异常路径示例

删除 `figs/` 后重跑：图片页记录 `figure file not found`，页面保留但无图；`run_pipeline.py` 检测到该偏差后自动把状态降为 `partial`，并在 `status_notes` 写入缺失文件列表。
