# 版式规则

本文件定义 Skill 在版心、网格、字号、溢出、图片、图注和批量一致性上的规则。`build_deck.py` 按此执行，`verify_deck.py` 按此核对，两边都从 `template_contract.json` 读取模板信息，不依赖构建过程的中间变量。

## 1. 模板契约

`template_contract.py` 从模板读出：

| 字段 | 含义 | 用途 |
|-|-|-|
| `slide_width_in / slide_height_in` | 幻灯片尺寸 | 几何越界核对 |
| `masters[].layouts[].placeholders[]` | 每个版式的占位符：`idx`、`type`、几何、`inherited_size_pt` | 内容写入位置；继承字号是字号阶梯的起点 |
| `text_rect_in` / `figure_rect_in` | 文字区（最大正文占位符）与图片区（图片占位符；或同行正文占位符的并集；或由标题推算） | 文字与图片各用自己的区域 |
| `grid` | 图片区上的 12 栏网格：栏宽、栏距 0.15 in、各栏 x 坐标 | 图片与图注对齐 |
| `theme.fonts / theme.colors` | 主题字体（含中日韩）与主题色 | 附件文字字体；字体替换核对 |

`inherited_size_pt` 的读取顺序：版式占位符的 `lstStyle/lvl1pPr` → 段落 `pPr/defRPr` → 母版 `txStyles`。读不到时按正文 20 pt、标题 32 pt 处理并记录。

## 2. 内容 → 版式

| kind | 候选版式名（按优先级，中英文都试） |
|-|-|
| `title` | Title Slide / 标题幻灯片 / 标题页 / Cover |
| `bullet` | Title and Content / 标题和内容 / 标题和文本 / Title, Content |
| `figure` | Title Only / 仅标题 / Picture with Caption / 图片与标题 / Title and Content |
| `two_figure` | Two Content / 两栏内容 / Comparison / 比较 / Title Only |
| `table` | Title Only / 仅标题 / Title and Content |
| `section` | Section Header / 节标题 / 分节标题 / Title Slide |
| `references` | Title and Content / 标题和内容 / Title Only |

计划中 `layout` 指定的版式名优先；都不命中时按占位符类型（是否有正文占位符）匹配，再回退到第一个版式并记录 `first_layout_fallback`。同一 kind 在整册中使用同一版式。

## 3. 占位符与继承

- 标题写入版式的标题占位符（TITLE / CENTER_TITLE），正文写入正文占位符（BODY / OBJECT，优先 `idx=1`）。
- 写入时不设置字体名、颜色、对齐；`verify_deck.py` 检查占位符内的 run 不含显式 `a:latin`/`a:ea`/`a:solidFill`。
- 版式没有对应占位符时才新建文本框，核对器记为"未继承"。
- 封面副标题写入副标题占位符（存在时）。
- 空的正文/图片占位符在构建结束时删除，避免编辑视图出现"单击添加"提示。

## 4. 字号阶梯

阶梯从占位符继承字号派生，而不是固定值：

- 正文：继承字号 × [1.0, 0.85, 0.7, 0.6, 0.5]，四舍五入到整数，保留 ≥ 12 pt 的值，再补入 12 pt。
- 标题：继承字号 × [1.0, 0.85, 0.7, 0.6]，保留 ≥ 18 pt 的值，再补入 18 pt。

判定用实测度量（`textfit.Metrics`）：通过 `fc-match` 找到主题字体的字体文件，用 Pillow 测量每个字符宽度（CJK 字符用中文字体，其他用西文字体），按 CJK 逐字、西文按词贪心换行，行距 1.15、段后 0.4 em、左右内边距 0.1 in。字体无法解析时回退为估算（CJK 1 em、其他 0.55 em），并在 `metrics.source` 标明 `estimated`。

## 5. 溢出与续页

1. 从阶梯最大字号开始，取第一个使实测高度 ≤ 占位符高度 × 95% 的字号。
2. 全部不满足 → 用最小字号（12 pt），把要点整条分流到续页（标题加"（续）"），要点本身不截断、不改写。
3. 标题放不下（超过 2 行或超出占位符高度）→ 按阶梯缩小，到 18 pt 仍放不下则允许 2 行并记录。
4. 图文同页：先按所选字号测出文字高度，图片区 = 图片区域减去文字高度与 0.2 in 间距；剩余高度 < 1.8 in 时图片另起一页（标题加"（图）"），而不是把图压到不可读。

## 6. 图片行

- n 张图排成一行，每张占 12/n 栏；行高 = min(可用高度, 各图在栏宽内的高度)，所有图同一高度，宽度按原始比例计算，在各自栏内水平居中。
- 比例保持：显示宽高比与源图像素宽高比之差 < 1%。
- 图注：12 pt，主题次要字体，放在图下方 0.05 in，宽度不超过该图所在栏，文字格式 `图 N 说明（来源：章节/图号/页码）`，高度按实测行数。
- 图号按首次出现顺序 1, 2, 3…；同一张图在后续页面重复出现时沿用原图号。

## 7. 批量一致性

- 同一 kind 同一版式；页码位置与字号统一（版式页码域优先，否则右下角 11 pt 文本框）；图注字号与格式统一；封面不加页码。
- 模板原有幻灯片全部移除，只保留母版与版式。
- `verify_deck.py` 的 `checklist.md` 给出整册逐页核对表。

## 8. 导出渲染

- `soffice --headless --convert-to pdf`，`pdftoppm -r 80` 生成 PNG。
- 核对：PDF 页数 = 幻灯片数；每页标题文字出现在对应 PDF 页；PDF 页图片数 ≥ 幻灯片图片数；主题字体在 PDF 中存在，或为等宽替代（Carlito↔Calibri、Liberation Sans↔Arial 等），否则记为替换。

## 9. 页数与时长

案例给出时长时按每页 40–60 秒估算页数上限；超出时合并背景页，不删结果与证据页。案例给出固定页数时以案例为准。
