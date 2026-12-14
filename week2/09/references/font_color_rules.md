# 字体与颜色确定性规则

## 1. 输入、输出与原则

输入为实际模板、实际文本、`template_spec.json`、`deck_plan.json`、`content_layout_map.json` 以及运行时 font-discovery 的真实结果；输出为 `font_map.json` 和可编辑 deck 中的真实 run/paragraph 样式。

主题字体和主题色优先。不得声称某字体已安装、已嵌入、覆盖某字符或已发生替换，除非对应检查实际执行并有记录。PDF/PNG 预览不能替代 PPTX 中可编辑文本。

## 2. 字符分段与角色字号

1. 按 Unicode 脚本将文本分段：Han/Hiragana/Katakana/Hangul 使用 `cjk_font`；Latin/Greek/Cyrillic 与常规数字使用 `latin_font`。East Asian Width 为 W/F 的标点使用 CJK 字体，其余标点沿用相邻 run；孤立标点使用 Latin 字体。
2. runs 顺序和文字必须与 deck_plan 完全一致；段级 `bold/accent` 是默认值，run 级显式值优先，不重复加粗或叠加颜色。
3. 全局角色字号固定为：title=`title_font_pt`，body=`body_font_pt`，subtitle=`max(body_font_pt,title_font_pt-4)`，caption/table/figure_label=`max(min_caption_font_pt,body_font_pt-2)`，footer/page_number=`max(min_caption_font_pt,body_font_pt-4)`，notes=`body_font_pt`。
4. 每个角色写入 font_map 的 `font_size_pt` 与 `min_font_size_pt`。正文下限为 `min_body_font_pt`，图注/表格/页脚下限为 `min_caption_font_pt`，标题下限为 `max(min_body_font_pt,title_font_pt-6)`。
5. 页级覆写必须在 `page_indexes` 明列页码；同一角色、同一页只能匹配一个覆写。空 `page_indexes` 仅表示全局默认。溢出时只允许按 `layout_rules.md` 的 1 pt 阶梯下降，不能低于角色下限。

## 3. 字体发现、选择与替换

对 template/theme 请求的字体及 deck_plan.design 的 `latin_font/cjk_font` 执行：

1. 用 font-discovery 查询实际 family、字体文件、可用字重、cmap 字符覆盖和嵌入授权位。缓存键为规范化 family 名称、字重、字体文件哈希；不得只按显示名称推断。
2. 若请求字体已安装、覆盖本册对应脚本的全部字符且嵌入允许，直接使用。主题请求优先于 design 默认；任务显式指定 design 字体时以任务为准并记录覆盖。
3. 需要替代时，候选必须实际安装。先过滤为对当前字符集 `glyph_coverage=full` 的候选，再按“可嵌入优先”分层。
4. 在同一层内计算候选与请求字体对当前实际字符集的 advance 差：同一字号下，逐字符取水平 advance 之差的绝对值并求平均。按 `(平均 advance 差, NFKC 规范化并 casefold 后的 family 名, 字体文件 SHA-256)` 升序选择第一项。缺少 advance 数据的候选排在有数据者之后；不得随机挑选。
5. 每次替换写 `substitutions[]`：请求字体、实际替代字体、原因、页码、字符覆盖、嵌入能力和 check。替换同时进入 change_log；export_check 对应页也必须记录。
6. 没有可嵌入但有完整字符覆盖的可用字体时，可选确定性最优候选，但 `embeddable=false`、`check=warn`，总交付不得声称字体已嵌入。
7. 所有候选都缺字或没有可用替代时，`replacement_font=null`、`check=fail`，保留原始 Unicode 文本并停止成功交付；不得用方框、图片化文字或近形字掩盖。

字体名称比较使用 Unicode NFKC、去首尾空白和 casefold；输出仍保留实际 family 名称。字体文件集合不变时，上述排序保证同输入同选择。

## 4. 嵌入与导出字体核对

- 嵌入前检查字体授权和容器支持；工具或格式不支持时将 `embeddable` 记为 `null` 或 `false`，不得伪造嵌入状态。
- 写入 PPTX 后重新读取所有 run 的 Latin/CJK 字体、字号、bold 和颜色，确认与 font_map 相符；继承值需沿 placeholder→layout→master→theme 解析。
- 导出时收集渲染器实际字体诊断，并与“请求字体是否可用”和 font_map 替换记录交叉核对。没有工具证据时，不把视觉相似当作替换证明。
- 若导出引入未登记替换、字符缺字或字重改变，将对应页 `font_substitution` 补齐并至少记 warn；若造成溢出、乱码或像素差异超阈值则记 fail，回到阶段 5/6。

## 5. 颜色继承与强调色

1. 从实际 theme/layout/placeholder 解析文本色、背景色和 accent；统一序列化为 `#RRGGBB`。主题色无法解析时记录 issue，不猜测颜色。
2. `design.accent_color` 只用于 deck_plan 中 `accent=true` 的 run/段落及必要图形强调；科学数据系列的原有语义色不得因套模板而交换。
3. 正文优先继承模板正文色，标题优先继承模板标题色。显式颜色覆写必须进入 font_map，并在颜色改变前后保留变更记录。
4. 背景不是纯色时，取文字实际覆盖区域的渲染背景像素；分别计算该区域最浅与最深 sRGB 背景的对比度，两者都必须通过，并将两者较小值写入 actual_ratio。无法确定背景时记 uncertainty，不能宣称对比度通过。
5. 不以 hue 旋转、透明度或肉眼观察代替数值对比度检查。

## 6. sRGB 对比度算法

对 `#RRGGBB` 的每个通道执行：

```text
c = channel / 255
linear = c / 12.92                  if c <= 0.04045
linear = ((c + 0.055) / 1.055)^2.4 otherwise
L = 0.2126 * Rlinear + 0.7152 * Glinear + 0.0722 * Blinear
contrast = (max(L1,L2) + 0.05) / (min(L1,L2) + 0.05)
```

- 常规文本要求 `contrast >= 4.5`；大文本要求 `contrast >= 3.0`。大文本仅指常规字重至少 18 pt 或粗体至少 14 pt。
- 坐标轴、图例及关键图形线索若可编辑，要求其前景与相邻背景 `contrast >= 3.0`。
- 以未舍入值判定，再将 `actual_ratio` 序列化到小数点后 6 位；`min_ratio` 记录实际采用的阈值，check 只能为 pass/fail。
- accent 文本不达标时，候选文字色按“实际 theme 中已通过的文字色（保持 theme 键名字典序）→ `#000000` → `#FFFFFF`”排列，选择第一个达标者并记录；不得静默改写 deck_plan 的 accent_color 值。

## 7. 退出条件与异常处理

- **pass**：所有实际字符有字体覆盖；角色字号、runs、颜色与 font_map 一致；适用的对比度均通过；任务要求嵌入时，所用字体已确认可嵌入且包内字体部件/关系核验通过。任务未要求嵌入时可 pass，但 `font_map.embedding` 必须如实写 `not_embedded` 或实际状态，不得暗示已嵌入。
- **warn**：存在已记录替代、嵌入能力未知/不可嵌入，或非纯色背景仍需人工注意，但没有缺字、溢出或未解释导出差异。总状态须如实反映限制。
- **fail**：关键字符无可用字体、发生乱码、字号低于下限、对比度无可接受候选、字体替换导致导出失败或科学符号改变。
- 字体缺失回到阶段 6；替换后溢出回到阶段 5；对比度失败只调整文字/背景样式，不修改科学数据；导出字体异常回到阶段 6 后再执行导出。
- 每个页面最多两轮“字体映射→渲染→修正”；第二轮仍失败即保留 fail 和 uncertainty，停止继续换字体，避免循环与不可复现结果。
