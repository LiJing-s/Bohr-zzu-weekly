---
name: academic-ppt-template-fit
description: 把论文或研究材料套进指定 .pptx 模板，生成可编辑的学术汇报，并保留逐页证据映射与导出渲染记录。当任务要求"按模板生成 PPT / 学术汇报 / 套用母版与版式 / 检查 pptx 与 PDF 是否一致"时使用。输出 deck.pptx、deck.pdf、逐页 PNG、result.json（含 evidence_map、template_inheritance、consistency_report、uncertainty、change_log）。
---

# 学术 PPT 模板与格式适配

把论文（PDF 或 Markdown）组织成一份**真正套用指定模板**的学术汇报：母版、版式、占位符的继承关系在文件里可查，每页内容都能回溯到论文章节与页码，导出的 PDF/PNG 与 pptx 一致。

## 适用条件

- 输入：一篇论文（PDF 或 Markdown/纯文本）+ 一个 `.pptx` 模板（必须含母版与版式）。
- 模板可以只有封面版式，也可以有多个版式；缺版式时会退回"主题字体 + 默认版心"的文本框，并把这次偏离记进 `change_log`。
- 运行环境只需要 Python 3.9+ 标准库。渲染与 PDF 检查需要 LibreOffice（`soffice`）、`pdftotext`、`pdftoppm`、`pdffonts`、`pdfimages`；缺失时渲染步骤标记为 `skipped`，其余步骤照常完成。
- 页数、受众、时长等约束来自案例的 `constraints` 字段；没有约束时默认 6–14 页。

## 输入

案例目录（运行时通常是 `/input`）：

```
case.json     # case_id、source、template、figures、constraints、output_contract
paper.pdf     # 或 paper.md / paper.txt
template.pptx # 目标模板
figures/*.png # 可选
```

`case.json` 的字段名可以变化，脚本按下面的顺序查找，找不到就报错并写出失败结果，不会猜内容：

| 信息 | 查找顺序 |
|-|-|
| 论文 | `source.pdf` → `source.path` → 目录下第一个 `.pdf` → `source.markdown`/`.md`/`.txt` |
| 模板 | `template.path` → 目录下第一个 `.pptx`/`.potx` |
| 图片 | `figures[].path` → 目录下所有 `.png/.jpg` |
| 约束 | `constraints`（`slide_count_min/max`、`required_sections`、`duration_minutes`） |
| 输出字段 | `output_contract.fields`，逐个补齐到 `result.json` |

## 输出

写到 `--out`（运行时通常是 `/app/output`）：

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 可编辑演示文稿；母版/版式/主题原样来自模板 |
| `deck.pdf` | 由 `deck.pptx` 用 LibreOffice 导出 |
| `png/page-N.png` | 逐页渲染图，用于人工核对 |
| `result.json` | 结构化结果：`case_id`、`status`、`slides`、`pptx`、`rendered`、`evidence_map`、`template_inheritance`、`consistency_report`、`uncertainty`、`change_log`，外加 `output_contract` 要求的其它字段 |

`status` 取 `complete` / `partial` / `failed`：约束未满足、出现偏离记录或一致性检查有问题时为 `partial`，输入无法解析时为 `failed`。

## 执行步骤

1. **读输入**。解析 `case.json`，定位论文、模板、图片。任何一项缺失就停在这里，写出 `failed` 结果并说明缺什么。
2. **抽文本**。PDF 用 `pdftotext -layout`，保留分页符，得到 `(页码, 文本)` 列表；Markdown 直接读。不假设任何预提取的答案层。
3. **切章节**。按标题正则（`摘要/引言/方法/结果/讨论/结论`、`1.2` 形式的小节）切分，记录每节的起止页码。
4. **排页**。封面 → 提纲 → 研究问题 → 方法 → 结果（每个小节一页，配图）→ 讨论与限制 → 结论。页数落在 `slide_count_min`–`slide_count_max` 内：不够就补一页"关键数据"，超了就从中间删。
5. **写页**。每页只写 `<p:ph type="title">` 与 `<p:ph type="body">`，占位符的 `idx` 与版式一致，`<p:spPr>` 里只写从版式占位符复制过来的几何；字体、字号、颜色、项目符号一律不写，交给版式与主题。
6. **配图**。读 PNG/JPEG 头拿到原始宽高，按容器等比缩放；正文框同时收窄成左右两栏，避免图文重叠。
7. **写备注**。每页写"本页主张 / 讲解顺序 / 证据位置"，作为讲稿。
8. **自检**。跑继承审计、整册一致性检查、导出渲染检查，把结果写进 `result.json`。

## 版式与排版规则

- **只继承，不重写**：母版、版式、主题部件按字节复制；新页只通过关系引用版式。
- **几何从版式来**：标题框、正文框的位置尺寸取自版式占位符；版式没有几何时才用默认版心，并记录偏离。
- **字号阶梯**：正文 18 pt，图注 11 pt，标题跟随版式。全册显式字号不超过 4 档，超出即为问题。
- **溢出处理**：先按每行可容纳的字数估算行数，从 18 pt 逐档下调到 11 pt；仍放不下就删末条要点并记 `text_overflow`，不把字号压到不可读。
- **页脚与页码**：放在版式里，不逐页复制；整册因此自动一致。
- **图片**：等比缩放，宽高比偏差超过 2% 记为问题。

详见 `rules/typography-ladder.md`、`rules/template-preparation.md`、`rules/export-and-fonts.md`。

## 异常处理

| 情况 | 处置 | 记录位置 |
|-|-|-|
| 找不到 `case.json` 或论文/模板 | 停止，写 `failed` 结果 | `result.json.error` |
| 模板缺标题/正文占位符 | 用主题字体建普通文本框 | `change_log` 的 `missing_*_placeholder` |
| 版式占位符没有几何 | 用默认版心 | `change_log` 的 `layout_without_*_geometry` |
| 正文放不下 | 降字号到 11 pt 后删要点 | `uncertainty` 的 `text_overflow` |
| 图片尺寸读不出 | 用 3:2 框并标注未验证 | `change_log` 的 `unknown_image_geometry` |
| LibreOffice 缺失或导出失败 | 渲染标记 `skipped`/`failed`，其余照常 | `rendered.status` |
| 必需章节在论文中找不到 | 继续生成，标记 `partial` | `uncertainty` |

不伪造任何内容：论文里没有的数字、图、结论一律不写。

## 自查

```bash
python3 scripts/check_inheritance.py out/deck.pptx --json out/inheritance.json
python3 scripts/check_consistency.py out/deck.pptx --strict --json out/consistency.json
python3 scripts/render_check.py out/deck.pptx --out out/render --json out/render.json
```

三项都通过（`inheritance-ok`、`consistent`、`status: ok`）才算完成。

## 文件

```
SKILL.md
USAGE.md                  使用与方法说明
EXAMPLE.md                最小调用示例（输出标注为示例）
SUBMISSION.md             好任务 / 好作品 / 好效果
GITHUB_URL.txt            作品链接
scripts/pptx_ooxml.py     纯标准库 OOXML 写入器（模板保真）
scripts/ppt_fit.py        主流程
scripts/check_inheritance.py  继承审计
scripts/check_consistency.py  整册一致性检查
scripts/render_check.py   导出渲染检查
rules/*.md                排版、模板、导出规范
selftest/make_fixture.py  本地自测夹具生成器（合成材料，非正式案例）
```
