# 导出渲染与一致性

导出环节是横切关注点：pptx 与导出的 PDF/PNG 必须一致，字体替换、图片丢失、备注错位都要被记录。

## 1. 导出流程

```
deck.pptx --(soffice --headless --convert-to pdf)--> deck.pdf
deck.pdf  --(pdftoppm -png -r 80)---------------> png/page-N.png
```

导出命令与结果写入 `result.json.rendered`：

| 字段 | 含义 |
|-|-|
| `status` | `ok` / `skipped` / `failed` |
| `pdf` | 导出的 PDF 路径 |
| `pdf_pages` | PDF 页数 |
| `page_count_ok` | PDF 页数是否等于幻灯片数 |
| `fonts` | `pdffonts` 输出的实际字体列表 |
| `images` | `pdfimages -list` 统计的图片数 |
| `png_pages` | 逐页 PNG 路径 |
| `pdf_text_chars` | `pdftotext` 抽出的字符数，用于判断文字是否丢失 |

## 2. 三类必须记录的偏差

**字体替换。** 模板主题字体在导出环境中不存在时，渲染器会替换。`fonts` 列表里出现与主题字体不同的名字即为替换。记录方式：在 `change_log` 增加一条 `font_substitution`，写明模板字体与实际字体。

**图片丢失。** `images` 少于插入的图片数，或 PNG 中出现空白框。记录方式：`consistency_report.issues` 增加 `image_media_missing`。

**备注错位。** 备注页与幻灯片页号错配。检查方式：`ppt/notesSlides/notesSlideN.xml` 与 `ppt/slides/slideN.xml` 一一对应，`check_inheritance.py` 输出的 `notes_slides` 数量应等于幻灯片数。

## 3. 一致性检查项

| 检查项 | 判据 | 失败时的记录 |
|-|-|-|
| 标题几何 | 同一律式下所有页的标题框 x/y/宽度一致 | `title_geometry_inconsistent` |
| 字号阶梯 | 显式字号 ≤ 4 档 | `font_ladder_too_wide` |
| 页脚来源 | 版式中存在 `ftr` 占位符 | `footer_not_in_layout` |
| 页码来源 | 版式中存在 `sldNum` 占位符或 `slidenum` 域 | `page_number_not_in_layout` |
| 图片比例 | 框宽高比与原始宽高比偏差 ≤ 2% | `image_aspect_distorted` |
| 文本溢出 | 估算所需高度 ≤ 框高 | `text_overflow_estimated` |

## 4. 复跑要求

他人拿到 `deck.pptx`、模板与 `result.json` 后，应能：

1. 用 `check_inheritance.py` 复现继承链路；
2. 用 `check_consistency.py` 复现一致性问题列表；
3. 用 `render_check.py` 重新导出 PDF 与 PNG；
4. 对照 `evidence_map` 逐页核对内容来源。

四项都通过，才算"可被他人按记录复跑并逐页核对"。

## 5. 已知限制

- 导出一致性依赖 LibreOffice 版本；不同版本对同一 pptx 的渲染可能有细微差异（行末断行、字体度量）。
- `pdftoppm` 的分辨率影响 PNG 体积，不影响判读。
- 嵌入字体、加密、受保护的 pptx 未纳入处理范围。
