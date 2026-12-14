# 模板、占位符与编辑适配

## 读取真实结构

`inspect_template.py` 输出 slide size、masters、layouts、partname、placeholder idx/type/几何、主题字体/颜色、已有页面和 notes。layout 名称可能重复，优先在 deck plan 用 `/ppt/slideLayouts/slideLayoutN.xml` partname；不要根据名称“Title and Content”猜想它实际有什么占位符。

模板样例页与 master 不同。`generate_deck.py` 在 build 模式删除样例页关系但保留模板 masters/layouts/theme，再逐页添加实际布局。PPTX/POTX 输出统一写 presentation main content type，不覆盖输入模板。

## 版面规则

1. 标题与正文优先填既有 placeholders，保留占位符 id、层级和继承样式。只有实际缺少类型或空间不足时才加文本框，并在 generation report/change_log 写明。
2. 内容区域优先按 body placeholder 的真实几何计算。图文并列沿用该区域，不将 text、figure 或 source footer 放在模板页眉/页脚之上。
3. 页脚引用是短定位，不是 bibliography 长段落。底端已有 footer/page number 时，先在渲染图确定安全区；空间不足则缩短引用或换 layout，不覆盖模板规则。
4. 图片保持显示宽高比，crop 用原图百分比。裁图后看渲染，不让坐标轴、图例、panel 标签或图注关键条件消失。
5. 文字仍为文本框/占位符，表格仍为 Office table；不能把整页渲染成一张图来“避免溢出”。
6. 正文字号由模板继承或 deck plan 显式设定。body 显式覆盖最小 14 pt，正常学术展示尽量 18 pt 以上；source/caption 属辅助信息，不能通过缩小主文解决拥挤。
7. 替换主题字体前用环境 font-discovery 检查存在性和可嵌入性。记录原字体、替代字体和原因，重新检查 PDF 字体嵌入。
8. 幻灯片背景、logo、footer、页码、主题色和 master 不被普通内容更新覆盖。

## build-from-scratch

- 所有最终页 `origin.action=new`，`deleted_original_pages=[]`。
- layout selector 指向模板实际 partname 或无歧义名称。
- 生成后核对实际 layout partname 与计划完全一致，不只检查“属于某一模板”。

## edit-adapt

最终 `slides` 数组包含最终全部页面，包括 keep 页。`original_page` 指起始 deck 未编辑前的连续页号；最终 page_index 是重新排序后的页号，两者不可混淆。

| origin.action | 必需信息 | 行为 |
|---|---|---|
| keep | original_page | 修改页面关系之外，不重写 slide 内容；比较 slide XML 与关联部件哈希 |
| update | original_page、update_fields | 只改列出的字段；未列出的标题/图形/notes 保留 |
| new | layout 与全部内容 | 从目标 layout 新建并插入最终序列 |
| 删除 | deleted_original_pages | 明确去掉原页关系；不得同时出现在最终 plan |

每份原始页必须且只能归属 keep/update/delete 之一。生成器在任何改动之前检查这个全集划分；plan validation 还需传入起始 deck 的结构 map。

更新 visuals 时设置 `visual_mode`：

- add：保留旧图并新增，必须凭渲染确认不重叠；
- replace：用 `replace_visual_shape_names` 精确列出旧图 shape 名称，再新增；目标缺失会记录异常或失败。

更新 table 同理使用 `table_mode` 和 `replace_table_shape_names`。不能仅凭 shape 顺序猜目标；先从 starting_deck_map 的 shape name/index 复核。保留页的 notes、媒体、embedding、layout/master 关联也计入技术比较。比较复杂只说明与输入相同，不认证其科学内容正确。

## 独立目标模板

简单复制 slide XML 会丢 notes/media/layout/master/theme 关系。本 Skill 的无损编辑器只接受“起始 deck 已含目标布局”的同源输入。若任务另给不同模板：

1. 使用环境真实 Office/LibreOffice 的 Apply Template/Master 功能生成基准；
2. 重新扫描模板和基准，逐页检查保留内容、备注、图片与版式；
3. 记录字体替换和被迫调整的页；
4. 将检查后的基准作为 starting_deck_path，同时将 template_path 指向同一基准，再运行编辑器；
5. 若没有可用模板应用能力，交付 partial 并说明，不能声称已套新模板。

## 渲染后检查

逐页 PNG 必须全部查看：文本溢出、shape 遮挡、图裁切、字体替换、上下标、公式、项目符号、背景与页脚均需检查。启发式 overflow 只提供待查线索，警告消失也不能替代真实复核。修改任何内容后，重新运行 deck check 和 render，使最终 PPTX/PDF 哈希与检查报告一致。
