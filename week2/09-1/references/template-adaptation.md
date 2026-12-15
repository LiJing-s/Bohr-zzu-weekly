# 模板、字体与图表适配

## 1. 真实继承的判据

继承不是“看起来颜色相似”，而是文件结构可追：

1. `template_spec.json` 从原模板列出 master/layout/placeholder part 与几何；
2. 构建从原 `Presentation` 开始，原内容页可删除，但 master、layout 和 theme 保留；
3. 新页来自现有 layout；
4. `content_layout_map.json` 对每页记录 `layout_part`、`master_part`、`layout_inherited` 与占位符明细；
5. 替代文本框明确写 `placeholder_inherited:false` 或 `geometry_override:true`。

不能把模板导出成背景图后每页铺满，也不能仅修改 Office 空白模板的主题色就宣称套用了用户模板。

## 2. 占位符与几何

优先顺序：标题/中心标题 → 副标题 → 正文/对象 → 图片占位符。未使用的非 latent 占位符应删除，避免残留提示文字。日期、页脚、页码单独处理，不能依靠“版式里存在”就推断最终页上一定可见。

保留原版心是默认值。双栏需要改变已有正文占位符宽度时，适配器会记录 `geometry_override`；如果模板已有 Two Content，应优先用它。创建替代框时使用统一安全边距、标题带与页脚带，不随机摆位置。

## 3. 字体与颜色

- 先读主题 major/minor Latin 与 East Asian 字体；可用时保留。
- `fc-match` 返回的是实际匹配结果，必须用 requested/resolved 对比记录替换，不能只看请求字体名。
- 中英混排分别写 Latin 与 East Asian run 字体；标题、正文、图注、页脚保持固定层级。
- SFNT `OS/2 fsType` 可提供嵌入许可线索；未知要标未知，不推断可嵌入。
- 只有包内真实 `ppt/fonts/*.fntdata` 才能写成 embedded。`embedTrueTypeFonts=1` 或“保存时嵌入”偏好不等于字体已写入。
- 优先继承模板文字颜色与 accent，不在每个文本框硬编码新色。新加正文必须满足对比度要求，深色模板不能用默认黑字。

## 4. 图表缩放与裁切

`contain` 使用原像素宽高比计算缩放并居中，空白优于变形；`crop` 使用对称裁切比例，记录 left/right/top/bottom。禁止把原始宽高直接强行拉到不同宽高比的目标框。

图注单独保留为可编辑文本。多图采用最多两列的确定性网格，但图小到轴或图例不能读时必须拆页。EMF/WMF 等矢量格式能否导出取决于实际 Office 渲染器；出现丢失要用原图的可控高分辨率转换并保留源与转换记录，不可换成无关图片。

## 5. 可编辑与备注

标题、正文、图注与页码都应是 PPTX 内可选择的文本；PDF/PNG 仅为预览。不要以整页图片代替可编辑 deck。备注可写讲稿与证据 ID，但 `evidence_map.json` 仍是机器可读的来源主记录。
