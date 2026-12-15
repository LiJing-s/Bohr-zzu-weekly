# 最小调用示例

> 本页的输入、输出均为**示例**：用合成材料演示接口与流程，不是平台正式案例，也不是正式测评结果。

## 输入

- `examples/case.example.json`：案例文件示例（`case_id`、材料、模板、输出契约字段）。
- `examples/example_material.md`：合成材料。
- `examples/deck_plan.example.json`：按材料整理出的 9 页计划（封面、主线、单图、双图、图文同页、表格、长文本、分节、参考）。
- 一个 `.pptx` 模板（示例用 python-pptx 默认模板，主题中文字体设为 Noto Sans CJK SC）。
- 两张示例图片 `figs/fig1.png`（横版）、`figs/fig2_tall.png`（竖版）。

## 调用

```bash
python3 scripts/run_pipeline.py \
  --case case.example.json --template template.pptx \
  --plan deck_plan.example.json --figures . \
  --work-dir work --out-dir output
```

## 示例输出

- `output/deck.pptx`：9 页；版式 Title Slide、Title and Content、Title Only、Two Content、Section Header；9 页标题写入版式标题占位符；封面副标题写入副标题占位符；0 页回退版式。
- 字号：正文 4 页在继承字号 32 pt 放下，1 页长文本降到 16 pt（阶梯 32→27→22→19→16→12）；1 页标题从 44 pt 降到 37 pt（两行变一行）。
- 图片：4 张，全部等比；双图页两张等高；每张带来源图注。
- `output/render/deck.pdf` 与 `render/page-1..9.png`：PDF 9 页，每页标题文字均在对应页出现；字体检查：Noto Sans CJK SC 匹配，Calibri 为 Carlito 等宽替代。
- `output/checklist.md`：9 页全部通过，问题 0。
- `output/result.json`：`status = success`，契约 6 个字段全部非空，9 条页级证据映射。

## 异常路径示例

删除 `figs/` 后重跑：`plan_check` 报告图片文件未找到，流水线按"材料缺失"继续构建（图片页无图），状态自动降为 `partial`，`status_notes` 写明缺失文件。把某一页的 `evidence` 删掉后重跑：`plan_check` 报错，流水线停止，状态 `failed`，`work/plan_check.json` 列出原因。
