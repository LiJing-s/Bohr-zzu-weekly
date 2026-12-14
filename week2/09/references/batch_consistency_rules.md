# 全册一致性与导出核对规则

## 1. 范围与证据要求

本规则用于阶段 8–9，覆盖最终交付的**每一页**，不得只检查封面或前三页。输入包括可编辑 PPTX、真实导出 PDF、直接 PPTX 逐页 PNG、PDF 逐页 PNG，以及全部中间 JSON。

输出 `export_check.json` 必须逐页包含：

- `page_index/layout_used/placeholder_inherited`；
- `text_overflow/font_substitution/image_missing`；
- `pptx_pdf_diff/check`。

有渲染比较时还必须填 `render_diff`，保存直接 PPTX PNG、PDF PNG、同尺寸信息、MAE、变化像素比例、容差和文件路径。所有数值由实际文件计算；未执行的检查保持“未检查”、null 或省略可选字段，不能填一个看似合理的值。

## 2. 全册结构一致性

按 `page_index` 升序执行以下检查，并输出每项实际异常页：

1. **页数与标识**：PPTX、PDF、两组 PNG、deck_plan、content_layout_map 和 export_check 的页数一致；页序一基连续，slide_id 唯一；最终页数不超过 `constraints.max_slides`。
2. **真实继承**：每页 layout_used 与实际 PPTX layout 名称一致，并与 content_layout_map 对应。检查 slide→layout→master 关系及 placeholder idx；新建同形文本框不得被标为继承。
3. **repair 保护**：repair 模式下，对非目标页比较修改前后的规范化 slide XML 与关系文件；任何非预期差异均为 fail。不得用 ZIP 时间戳相同替代内容比较。
4. **标题与版心**：同一 `(kind,master_index,layout_index)` 分组的标题、正文、页脚和页码 bounds 必须一致；继承占位符直接使用模板几何。新增对象只允许 1 EMU 的取整差，其他差异必须有 content_layout_map fallback 原因。
5. **边界与留白**：除 master/layout 的装饰对象外，所有内容 bounds 必须位于 slide 边界和适用安全区内；不得覆盖标题、页码、页脚或其他内容。隐藏溢出、透明文字和移出页面的文字均算 fail。
6. **字号层级**：逐 run 解析实际字号并沿继承链求值，与 font_map 的角色和页级覆写一致；正文/图注等不得低于各自下限。未解析出的字号记 uncertainty，不能默认为通过。
7. **页脚与页码**：沿用模板显示策略，同组页面一致。若 deck_plan.page_number 非 null，实际显示值必须相等且不重复；为 null 时不得新增显示页码。footer 非 null 时逐字一致，为 null 时保持模板继承。
8. **图表与表格**：逐页核对图号、caption、source_ref、正文引用、表格 headers/rows；验证横纵缩放一致和图像关系有效。任何错配科学数据的情况直接 fail。
9. **证据与备注**：evidence_map 每条 page_index 必须存在；slides[].evidence 与 evidence_map 对应记录逐项一致。科学主张缺少可定位证据时至少 warn，伪造/错引为 fail。PPTX notes 与 deck_plan.notes 一致；备注错位写入 `notes_misplaced`。
10. **字体与图片**：export_check 的 font_substitution 与 font_map 实际页级替换一致，image_missing 与实际图像关系及渲染结果一致；不得只检查源文件是否存在。

任一 JSON 未通过其 Draft 2020-12 Schema 或跨字段约束时，停止成功交付并回到对应阶段。

## 3. 真实导出流程

1. 保存可编辑 PPTX 后重新打开，确认包结构、slide 数、文本可编辑性和关系完整。
2. 首选 office-renderer 导出 PDF，并从同一 PPTX 直接渲染逐页 PNG；再用 pdf-render-tool 将导出 PDF 逐页渲染为 PNG。
3. 两组 PNG 必须以页序一一对应，不能按文件名字典序猜测页码；使用显式页号映射。
4. office-renderer 失败时只回退一次 browser-automation，并记录失败原因和最终实际成功路径。browser-automation 也失败时，相关页 `pptx_pdf_diff=未检查`、`check=fail`，不得伪造 PDF/PNG 或写成功状态。
5. 若导出存在但页数不符、页面为空、图片缺失或备注错位，记录具体页并回到阶段 5/6/7，而不是只重做整册。

PDF/PNG 是渲染预览；不得用截图替换 PPTX 中的正文文本框来通过视觉检查。

## 4. PNG 对齐与像素差算法

### 4.1 对齐前提

- 直接 PPTX PNG 与对应 PDF PNG 必须同页、同宽、同高，并转换为不带 alpha 的 RGB。
- 尺寸不同则先用相同页面物理尺寸和 DPI 从各自源文件重新渲染；不得只对其中一张截图拉伸来制造一致。
- 重渲染后仍不同尺寸、缺任一页或解码失败时，`render_diff.status` 分别为 error/unavailable，`pptx_pdf_diff=未检查`、`check=fail`，MAE 和变化比例为 null。

### 4.2 固定计算

对同尺寸 RGB 图像 `A`（直接 PPTX PNG）与 `B`（PDF PNG），宽高为 W/H：

```text
absdiff(x,y,c) = abs(A(x,y,c) - B(x,y,c))
MAE = sum(absdiff) / (W * H * 3)
changed(x,y) = max_c(absdiff(x,y,c)) > pixel_tolerance
changed_pixel_ratio = count(changed) / (W * H)
```

固定参数：`pixel_tolerance=2`（8 位通道值）。`render_diff.algorithm=rgb_absolute_mae`，`change_metric=max_channel_abs_gt_tolerance`。MAE 值域为 0–255，变化比例值域为 0–1；判定使用未舍入值，JSON 可序列化到小数点后 6 位。

- 同一 Office 引擎的 `Slide.Export` 与 PDF 栅格化存在文字抗锯齿差异；固定采用 `MAE <= 3.0` 且 `changed_pixel_ratio <= 0.05` 时，`pptx_pdf_diff=一致`，否则为 `差异`。该容差只吸收栅格化差异，必须同时通过 PDF 逐页文字覆盖、页数、图片关系和几何检查；若更换渲染引擎，应先记录实际基线，不得为通过而逐例调阈值。
- 两指标都必须记录，不能只报告其中一个。可另存 difference_png 和两张输入 PNG 的 SHA-256，但热图不得代替数值。
- 这些阈值只用于渲染一致性判定，不是科学质量分、技能得分或 benchmark 结果。

## 5. 页面 check 与全册 overall_check

每页按最严重状态归类：

- **fail**：text_overflow=true、image_missing=true、pptx_pdf_diff 为“差异/未检查”、关键内容错配、模板关系伪造、未解释乱码、页数不一致，或其他科学内容/可编辑性硬失败。
- **warn**：无 fail，但存在已记录的缺占位符补位、可接受字体替代、低 PPI、嵌入能力未知、非关键证据/引用不确定性或 notes_misplaced=true。warn 不得被统计成 pass。
- **pass**：无 fail/warn 项，真实继承、内容、字体、图表、备注和导出一致性全部核对通过。

`overall_check`：任一页 fail 或任一页缺失即为 fail；无 fail 但至少一页 warn 即为 warn；仅当全部页均 pass 且页数完整时为 pass。汇总数必须由 pages 实际计数，不手写通过率或分数。`metrics` 同时记录总页数、pass/warn/fail 页数、全册一致率、真实继承率、渲染一致率、溢出页、缺图页、需人工复核页数、证据条目和变更记录数；这些指标供相同输入的对照运行复核，不是 benchmark 得分。

导出与 PPTX 不一致时回到阶段 5/6；图表问题回到阶段 7。每页最多两轮“修正→重新导出→逐页 diff”，第二轮仍为 fail 即停止，不无限重做。未解决前不得写 success 状态的 result.json；按总契约保留部分交付时只能标 partial/failed，并清楚列出差异与限制。

## 6. 复现性与变更记录

1. 在同一输入、模板和导出环境下独立运行两次，分别保存实际生成的 template_spec 与 deck_plan。
2. 对 JSON 使用 UTF-8、键名排序、无多余分隔空白、禁止 NaN/Infinity 的确定性序列化；分别计算两个文件的 SHA-256，再按固定文件名顺序计算带文件长度前缀的拼接哈希，同时做逐字段 diff。哈希算法和实际哈希写入 result.reproducibility，未运行第二次时明确记未核对。
3. 同输入应得到相同的 template_spec/deck_plan；若不同，先消除时间戳、随机 ID、遍历顺序和未固定字体选择，再重新执行。不得修改比较结果来制造一致。
4. 记录源材料、模板、PPTX/PDF/PNG 的实际路径和 SHA-256；change_log 至少覆盖版式替代、文本缩短/拆页、字体替换、图像转换/裁切和导出回退。
5. `result.json` 保留 case.json 的 output_contract 全部原始字段及 case_id，并如实填 status、artifacts、六个阶段产物引用、uncertainty、change_log、reproducibility；不写凭证、虚构分数或未执行的检查结论。

## 7. 最终退出条件与异常处理

只有满足以下全部条件才可正常成功退出：全册结构与跨文件检查完成、所有页可编辑且可读、图表来源可追溯、PDF/PNG 页数完整、每页都有实际 export_check、所有必做 diff 已执行、overall_check=pass。

存在已解决或可接受的替代但仍有 warn 时，只能以带限制的部分交付结束；存在 fail、导出不可用或差异未解决时按 failed/partial 结束。无论成功失败，都保留最早可恢复阶段的实际产物和异常原因，不整份伪重做、不删除失败证据。
