# 模板准备规范

参赛或复用本 Skill 前，按此规范准备目标模板。规范的作用是让"模板被真实套用"这件事可以被机器检查，而不是靠肉眼判断。

## 1. 必需结构

| 部件 | 要求 | 检查方式 |
|-|-|-|
| `ppt/slideMasters/slideMaster1.xml` | 至少一个母版 | `check_inheritance.py` 输出 `masters in file ≥ 1` |
| `ppt/slideLayouts/slideLayout*.xml` | 至少两个版式：封面、标题+内容 | `layouts in file ≥ 2` |
| `ppt/theme/theme1.xml` | 含 `fontScheme` 与 `clrScheme` | 审计输出 `theme_fonts`、`theme_colors` 非空 |
| 页脚占位符 | `<p:ph type="ftr" idx="10"/>` 放在版式里 | `footer_in_layout = True` |
| 页码占位符 | `<p:ph type="sldNum" idx="11"/>` 放在版式里，或用 `a:fld type="slidenum"` | `page_number_in_layout = True` |

## 2. 版式命名

版式的 `p:cSld/@name` 用可读名字，例如 `封面 Title Slide`、`标题和内容 Title and Content`。脚本按占位符类型选择版式（封面优先 `ctrTitle`，内容页用 `title` + `body`），不依赖名字，但名字会写进 `result.json` 供人核对。

## 3. 占位符几何

每个占位符都要有完整的 `a:xfrm`（`a:off` + `a:ext`）。缺少几何时脚本退回默认版心并记偏离：

```
{"kind": "layout_without_body_geometry", "action": "used the default body box"}
```

## 4. 字体要求

- 主题字体指定 `latin` 与 `ea` 两套，避免中文回退到不可预期的字体。
- 推荐使用容器内可获得的字体（如 Noto Sans CJK / Source Han Sans），或在导出前安装字体。
- 导出后用 `pdffonts` 检查实际字体：模板写 `Source Han Sans SC` 而 PDF 里是 `NotoSansCJKsc`，说明发生了替换，需要在汇报材料中说明。

## 5. 尺寸与版心

- 页面尺寸 16:9（`12192000 × 6858000` EMU），与常见投影一致。
- 版心：左 1.9 cm、上 1.6 cm，正文框宽 21.6 cm、高 11.8 cm。
- 页脚与页码距底边 0.7 cm。

## 6. 占位符缺失时的替代方案

| 缺失项 | 替代做法 | 记录 |
|-|-|-|
| 标题占位符 | 用主题 `majorFont` 建文本框 | `missing_title_placeholder` |
| 正文占位符 | 用主题 `minorFont` 建文本框 | `missing_body_placeholder` |
| 页脚 / 页码 | 不生成，整册无页码，标记问题 | `footer_not_in_layout` |

## 7. 导出设置

- 用 LibreOffice 无界面模式导出：`soffice --headless --convert-to pdf`。
- 导出后校验：PDF 页数 = 幻灯片数；`pdfimages -list` 的图片数 ≥ 插入的图片数；`pdftotext` 的字符数与页面文字量相当。
- 逐页 PNG 用 `pdftoppm -r 80`，供人工核对版式。

## 8. 维护信息

- 本 Skill 只读模板，不修改模板文件；重复运行不会污染模板。
- 若模板更新（改配色、改版式），重新运行即可，页面会自动继承新样式。
- 模板损坏或不是合法 zip 时，脚本在读取阶段失败并写出 `failed` 结果。
