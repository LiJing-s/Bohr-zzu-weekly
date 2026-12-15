# 版式规则

本文件定义 Skill 在"内容 → 版式"映射、字号、溢出、图表和批量一致性上的规则。脚本 `build_deck.py` 按此执行，并把这些决定写入 `build_report.json`。

## 1. 内容 → 版式映射

`deck_plan.json` 中每页有 `kind`，可选 `layout` 指定版式名。脚本按以下优先级选择版式：

1. `layout` 指定的版式名（精确匹配，忽略大小写）；
2. `kind` 对应的候选版式名，按表中顺序在模板里查找（英文名、中文名都试）；
3. 按占位符类型匹配（标题 + 正文 / 仅标题）；
4. 以上都没有 → 模板第一个版式，并在 `layout_selection` 记录 `first_layout_fallback`。

| kind | 候选版式名（按优先级） | 必须填入的占位符 |
|-|-|-|
| `title` | Title Slide / 标题幻灯片 / 标题页 / Cover | 标题；若有 `subtitle` 且版式有副标题占位符则填副标题 |
| `bullet` | Title and Content / 标题和内容 / Title, Content / Content with Caption | 标题、正文 |
| `figure` | Title Only / 仅标题 / Picture with Caption / 图片与标题 / Title and Content | 标题；图片放入正文区域 |
| `two_figure` | Two Content / 两栏内容 / Comparison / 比较 / Title Only | 标题；两张图片各占一半 |
| `table` | Title Only / 仅标题 / Title and Content | 标题；新建表格形状（记录偏差） |
| `section` | Section Header / 节标题 / 分节标题 / Title Slide | 标题 |
| `references` | Title and Content / 标题和内容 / Title Only / 仅标题 | 标题、正文 |

一册中同一 `kind` 始终映射到同一版式，保证批量一致性。模板同时含中英文版式名时，取先匹配到的那个。

## 2. 占位符与继承

- 标题写入 `idx=0` 的标题占位符（TITLE 或 CENTER_TITLE）；正文写入 `idx=1` 的正文占位符（BODY 或 OBJECT）。
- 写入时不设置字体名、颜色、对齐，这些从版式/母版继承；`placeholders_filled[].inherited=true` 表示真实继承。
- 版式没有对应占位符时才新建文本框，`inherited=false`，并在 `deviations` 说明。
- 页码：版式有页码占位符（SLIDE_NUMBER 类型）时复制该占位符并插入 `slidenum` 域；没有时在右下角加统一文本框（11 pt，右对齐）。封面不加页码。

## 3. 字号阶梯与溢出

正文阶梯：20 → 18 → 16 → 14 → 12 pt；标题阶梯：32 → 28 → 24 → 20 → 18 pt。

1. 先用阶梯中最大的字号，估算渲染高度（CJK 字符宽 ≈ 1 em，其他 ≈ 0.55 em，行距 1.15，段后 0.4 em，内边距 0.1 in）。
2. 若高度 ≤ 占位符高度 × 95%，采用该字号。
3. 全部阶梯都不满足 → 用最小字号（正文 12 pt），把要点整条分流到"（续）"页，直到每页放得下。要点本身不被截断或改写。
4. 标题放不下时同样按阶梯缩小，到 18 pt 仍放不下则允许换行并记录。

估算只用于决策，最终以 `render_check.py` 的渲染结果为准。

## 4. 图表适配

- 图片放入正文区域（正文占位符矩形；没有时按版心计算：左右 0.6 in，标题下 0.25 in，底部留 0.8 in）。
- 等比缩放：按容器宽高比决定以宽或高为基准，居中放置；`aspect_ratio_kept=true`。
- 两图并排：正文区域等分，各留 0.1 in 间距。
- 图注：12 pt，居中，格式 `图 N 说明（来源：章节/图号/页码）`，预留 0.6 in 高度。
- 图与正文同页：正文占上 45%，图占下 50%。
- 表格：模板通常没有表格占位符，直接新建表格形状并记录偏差；表头与单元格文字照抄 plan。

## 5. 批量一致性

- 同一 kind 用同一版式；页码位置与字号统一；图注字号统一。
- 模板原有幻灯片在构建时全部移除（只保留母版与版式），避免"只修前几页、后面仍是旧模板"。
- `build_report.json` 的 `summary` 给出：使用的版式集合、继承标题的页数、续页数、偏差总数，供整册核对。

## 6. 导出渲染

- `soffice --headless --convert-to pdf` 导出，`pdftoppm -r 80` 生成 PNG。
- 核对项：页数一致；每页标题文字在对应 PDF 页中出现；PDF 页图片数 ≥ 幻灯片图片数；主题字体在 PDF 中存在，或被等宽替代（Carlito↔Calibri、Liberation Sans↔Arial 等），否则记为替换。
- 导出中的字体替换、图片丢失、文字缺失都写入 `render_report.json`，并带入 `result.json`。

## 7. 页数与时长

案例给出时长时，按每页 40–60 秒估算页数上限；超出时优先合并背景页，不删结果与证据页。案例给出固定页数时，以案例为准。
