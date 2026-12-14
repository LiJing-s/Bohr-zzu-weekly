# 模板与可编辑演示文件处理

## 1. 先检查实际模板

打开给定 PPTX/POTX，记录 slide size、masters、layouts、placeholder 类型与索引、主题字体、配色、页脚和既有示例页。脚本与 Agent 均不得只根据文件名判断模板风格。

- 新建任务：以模板为 `Presentation` 起点，只移除模板中的示例 slide，保留 master/layout/theme。
- 编辑/适配任务：以真实起始 deck 为起点，plan 对每张原始页显式记录 `keep/update/delete` 和 `source_slide_index`；未指定的原始页不允许隐式省略。更新、删除、插入和重排均绑定原始 slide ID。
- `update` 默认清理目标页除主标题/正文、页脚及显式保留对象以外的旧内容，避免旧文本/图片与新结论并存。
- 每次新增页都选择模板任一 master 中实际存在的命名 layout；不得默认改用空白 layout 绕开模板。
- 保留标题、页脚和配色。若内容区域不足，优先压缩正文或移至备用页。

## 2. 占位符映射

优先把 `claim` 写入 title placeholder，把 bullets 写入 body/object placeholder。图像可放入已有 picture/content placeholder；若没有，则在该 layout 的内容区内添加真实图片，不覆盖标题、页脚或来源条。

`generator_template.py` 会选择指定 `layout_name`，找不到时按“具有标题与正文占位符”的模板 layout 回退，并在变更记录中报告。对复杂模板，先用 Office/LibreOffice 检查实际渲染，再决定是否手工调整。

## 3. 可编辑性

标题、正文、来源条和备注必须是真实 PPT 文本对象。原始论文图表可以保留为图片，但不能把整页渲染为图片后冒充可编辑 deck。PDF 和 PNG 只是检查与预览件。

## 4. 字体与符号

根据实际文本语言、数学符号和模板字体检查系统可用字体。替换时记录原字体、替代字体和原因。不得声称 PPTX 已嵌入字体，除非文件包中确实存在相应字体部件；PDF 字体嵌入由导出结果核验。

公式文本抽取缺符号时，从真实 PDF 页面裁剪公式并保留原编号。不要根据残缺的 Unicode 猜测 LaTeX。

## 5. 变更记录

create 模式记录模板、layout 回退、字体替换、素材裁剪和取舍。edit/adapt 模式逐页记录 `keep/update/new/delete`、修改字段和原因。技术检查不能证明科学质量；科学结论仍由 `evidence_map` 和 Agent 的来源核对支持。
