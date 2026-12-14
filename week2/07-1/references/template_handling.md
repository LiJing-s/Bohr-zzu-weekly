# 模板、槽位与局部编辑规范

## 先检查实际模板

对给定模板或起始 deck 执行：

```bash
python $SKILL_DIR/scripts/generator_template.py inspect --input <实际文件.pptx> --output /app/work/template_profile.json
```

记录页面尺寸、母版、版式、占位符 idx/type/geometry、已有页和各形状 ID。不得根据模板文件名推测风格。`fallback_style` 的字体、字号、配色必须根据该检查和 `fc-list` 结果填写。

## 槽位填充

1. 新建页使用真实 `slide_layout`；标题写 title/center-title 占位符，正文写 body/object 占位符，图片优先使用 picture 占位槽的位置。
2. 版式选择顺序固定：页面显式 `layout_name` → `role_layouts[role]` → 标题版式 → 默认版式 → 按占位符完备程度评分。找不到请求版式时，选择结果和回退原因写入 `layout_choice`。
3. 槽位不足才增加文本框。新增框使用 `fallback_style` 和固定边界，不改动 master/layout/theme。生成器在构建报告记录 `fallback_textbox=true`。
4. 若模板带示例页，不得直接混进交付页序。确认其为示例后，仅 generate 可设 `base.remove_template_slides=true`；此操作会记录删除页数。edit/adapt/rewrite 禁止清空起始页。
5. 保留页面尺寸、母版、版式、主题与页脚。`check_deck.py --baseline-deck` 对这些结构做保存前后签名比较。

## 局部编辑

- 起始 deck 是基线，最终 deck 是另一路径；不得覆盖唯一基线。
- 大纲只列任务要求修改的 `page_index`。未列页面不得为了「统一风格」顺手改写。
- 无占位符或需替换特定图时，从 `template_profile.json` 读取真实形状 ID，填入 `targets.title_shape_id/body_shape_id/picture_shape_id`。禁止按「第一个文本框大概就是标题」猜测。
- 未指定图片目标时，只替换本生成器此前创建的 `EVIDENCE_VISUAL*`、`EVIDENCE_CAPTION` 和 `EVIDENCE_REFERENCE_ONLY`；不会清空页内所有图片。
- 构建后比较非目标页完整形状签名、slide ID、关系、图表/工作簿、XML 签名、备注签名和母版/版式/主题。任何非目标变化均使构建报告为 `fail`，该版本不得交付。
- 综合校验还必须接收本次 `--build-report`；当前 deck、plan、基础 deck 与报告哈希不一致时，即使版面可打开也不能通过。

## 可读性与字体

- 页面文字保持真实文本框；禁止把整页渲染成一张图片冒充可编辑稿。
- 文本溢出优先删去支撑细节、缩短为短语或分行。允许有限缩小字号，但不得通过自动适配缩到不可读；低于 10 pt 会触发警告。
- 图片按原始宽高比等比缩放到槽位，默认不裁剪。复杂图可拆成两页，不能压扁或拉伸。
- 用 `fc-list` 检查模板和回退字体。必要时以 `bullet_font_family` 单独指定可嵌入项目符号字体。替代映射、原因与影响写入 `uncertainty` 和 `change_log`。最终用 `pdffonts` 或环境已有的 PyMuPDF 字体文件提取检查 PDF 字体是否嵌入；两者都无法检测时为 `not_checked`，不是 `pass`。
- 形状在页面范围内不等于文字完全渲染。必须结合 PDF 逐页文字回查和 PNG 目视复核，特别检查长标题、图注、下标、希腊字母及页脚。多栏 PDF 抽取可能插入坐标轴文字，校验器采用带首尾边界的最长连续序列覆盖率，并保留匹配详情；不得用散字子序列冒充完整渲染。
- 原生图表需显式设置图表、坐标轴、图例和标题字体；仅设置普通文本框字体不能防止导出器回退到未嵌入的 Arial 等字体。
