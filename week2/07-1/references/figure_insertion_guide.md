# 图表插入与数据绑定规范

每张图先确定原始编号、来源定位和合法获取方式，再进入 `deck_plan`。图号、图注、单位与正文引用逐项核对。

## 四种模式

| `visual.mode` | 使用条件 | 必需信息 | 禁止行为 |
|---|---|---|---|
| `original` | 论文原图、位图、复杂图或无法可靠取数的图 | 实际裁图 `path`、`ref`、`source_ref`、逐字 `caption` | 用 AI 重画曲线、修改数据点、把多图拼成无法核对的新图 |
| `redraw` | 论文或数据表明确给出可复算数值，且重绘有助于表达 | 上述字段 + `data_binding.source_ref/values_path/redraw_script` | 从位图目测读数、平滑补点、按印象取整、无来源生成曲线 |
| `reference_only` | 图存在但只能引用，或位图不能取数且不宜裁切 | 编号、图注、来源、`limitation` | 放假图、虚构数值 |
| `missing` | 正文引用该图但材料中图像件缺失 | 编号、可确认图注（若有）、来源、`limitation` | 用灰色占位框或无关示意图代替 |

`reference_only` 与 `missing` 只插入文本说明和来源，不插入伪造图像；缺失影响必须进入 `uncertainty`。

## 原图提取

1. 用 pdf-render-tool（通常 `pdftoppm`）渲染包含目标图的实际 PDF 页。
2. 根据页面渲染图或 PDF 坐标确定裁切范围，保留完整子图、坐标轴、图例和误差条；图注文字可另以真实文本框逐字放入。
3. 保存到 `/app/work/figures/`，文件名含原始编号与 PDF 页码。`source_ref` 同时记录原编号和 PDF 页码。
4. 插入时等比缩放，不裁剪。计划指纹记录原图 SHA-256；综合校验比较实际图片 blob 与该哈希，防止计划或图像被静默替换。若裁掉正文相邻内容，不影响科学证据，但不得裁掉图内数据区域。
5. 图像提取失败时，尝试更高分辨率渲染和 OCR；OCR 仅辅助定位图注，不能把识别出的曲线数值当实测数据。

## 数据表重绘与原生可编辑图表

1. 直接读取论文数据表或随附数据文件，保存未改写的数值为 UTF-8 CSV/JSON 到 `/app/work/data/`。CSV 首行为字段名；JSON 使用记录数组或 `{"records": [...]}`。
2. `data_binding` 必须提供 `source_ref`、`values_path`、`redraw_script`、`chart_type`（line/column/bar）、`x_field`、非空 `series`、横纵轴标题和图表标题；每个 series 指定 `name/field`，必要时给 `unit`。`redraw_script` 可指向本 Skill 的 `scripts/redraw_chart.py`，其输入必须与构建器共用同一 binding。
3. 构建器用 `CategoryChartData` 生成 PowerPoint 原生图表，不插入 PNG 冒充重绘。`redraw` 不要求也不使用位图 `path`。图表类别、系列名和值同时写入图表缓存与嵌入工作簿；`check_deck.py` 逐项回读二者，缺失或不一致即失败。
4. 证据记录必须支持 `visual.data_binding`，其 `quote/supporting_spans` 覆盖实际绘图数值；caption 与 `visual.source_ref` 另有独立支持。图表可编辑不等于数值正确，仍须结合源表与 PNG 目视核对。
5. 字体经实际环境检查；可在 binding 中指定 `font_family/font_size_pt`，构建器同时设置图表、坐标轴、图例和标题字体，最终 PDF 仍需嵌入检查。
6. 图注保留原编号并明确标注数据来源。不得从位图目测读数、平滑补点、按印象取整或把他人基线混为本文实验。
7. 若数据仅能从位图读取，停止重绘，改用 `original` 或 `reference_only`，并标「位图无法取数」。

## 表格与公式

- 表格可保留为可编辑文本表，但单元格数字、单位、上下标和行列头逐项搬运；数据过多时只选支撑本页主张的行，并说明筛选范围。
- 公式为图片时按 `original` 插入并引用原始 Eq. 编号；可可靠抽取为文本时，也要保持符号、上下标、希腊字母和编号不变。
- 示意图只表达概念，不得作为实验结果。他人工作图用于背景时，来源和归属必须与本研究主结果区分。
