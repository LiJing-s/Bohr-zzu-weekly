# 导出与复核规范

## 自动检查的实际范围

| 检查 | 证据 | 不能替代什么 |
|---|---|---|
| IR | 重复 ID、悬空端点、来源引用、步骤顺序、数据点 | 原文语义是否被正确理解 |
| SVG | XML 可解析、无嵌入栅格 image、可编辑元素/分组 | 所有复杂元素是否便于人工编辑 |
| 布局 | 生成图节点重叠和画布边界 | 边与文字的所有视觉碰撞；已有 SVG 的修改后布局 |
| PNG | PNG magic、IHDR 和实际像素尺寸 | 字体、曲线、颜色是否正确显示 |
| PDF | `%PDF-`、pdfinfo（可用时）、实际再渲染（可用时） | 科学内容正确性 |
| 字体 | fontconfig 发现、pdffonts 字体清单及嵌入字段（可用时） | 每个字符的视觉形状和所有系统上的可移植性 |
| 重复性 | 相同输入重复生成的 SVG 字节哈希 | 不同渲染器逐像素完全相同 |

`not_checked` 不是 `pass`。工具不可用时必须保留未检查状态。

## 必须进行的视觉检查

查看从 SVG 渲染的 `preview.png`，以及从最终 PDF 再渲染的 `pdf_render_check.png`。至少核对：中文/特殊符号、文字遮挡、英文断词、节点和图例、连接线端点、箭头方向、步骤编号、数据点、轴单位、色彩对比、原图未指定部分是否保留。

若发现问题，修改 IR 或定点编辑操作并重跑；不要只修改验证报告。

## visual_review.json

只有实际查看后才能写：

```json
{
  "status": "pass",
  "reviewer": "Agent visual inspection of actual PNG/PDF renders",
  "files_inspected": ["preview.png", "pdf_render_check.png"],
  "observations": [
    "No clipped labels or overlapping nodes observed",
    "Chinese labels and superscript minus are visible",
    "Arrows and step numbers match the reviewed IR and source locators"
  ],
  "remaining_limits": []
}
```

不能查看时必须如实写：

```json
{
  "status": "unavailable",
  "files_inspected": [],
  "remaining_limits": ["No image/PDF visual inspection capability was available; glyph and layout correctness remain unverified"]
}
```

然后将 result.status 降为 partial，并保留 warning。禁止复制“pass”模板作为没有查看的证据。

## 尺寸、字体与色彩

- 优先使用原任务要求的画布、尺寸、DPI、格式和色彩；未指定时才使用工具默认值。
- SVG 中文字优先 Noto Sans CJK SC，西文/上下标显式使用 DejaVu Sans。字体名不代表实际安装，须检查 fc-match 和真实渲染。
- PDF 字体清单中所有列出字体必须嵌入；工具缺失时标记未检查。
- 颜色只是语义编码，不能只靠颜色传达物料/能量/信息差异；箭头和线型也要一致。
- 不把 ImageMagick 栅格化后的 PDF 宣称为矢量 PDF。没有矢量 PDF 引擎时保留 partial。

## 最终人工/Agent 对账

1. `result.json` 的 case_id 和原 output_contract 全字段。
2. 所有 artifact 的 path、bytes 和 SHA-256 与实际文件一致。
3. `source_map.json` 中每个关键对象有来源，源文件哈希与 input_manifest 一致。
4. 自动检查无未解释的 fail；not_checked 和 visual_review 限制在最终状态中体现。
5. 不将官方未提供的分数、对照、白板或重复实验写成已经运行。

