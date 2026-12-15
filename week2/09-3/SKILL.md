---
name: academic-ppt-template-adaptation
description: 把论文或研究材料整理成套用指定 pptx 模板的学术汇报：读取模板母版/版式/占位符，把内容写入正确版式并保留主题字体与主题色，图片等比适配，文字溢出时按字号阶梯处理并生成续页，导出 PDF/PNG 并逐页核对，输出 result.json 与页级证据映射。适用于"论文+模板→pptx+PDF"、模板迁移、版式适配、学术汇报生成等任务。
---

# 学术 PPT 模板与格式适配

本 Skill 解决一个问题：**把材料真正套进给定模板**——母版、版式、占位符的继承关系可查，内容与来源逐页对应，导出结果可复核。它不做"换配色"或"把段落贴进默认模板"。

主方向：模板套用。版式溢出、图表比例、批量一致性、导出核对作为套用流程中的必要步骤处理。

## 何时使用

输入包含以下内容时使用：论文或研究材料（PDF/Markdown/文本）、一个 `.pptx` 模板（或一份需要在模板上改编的起始演示稿）、页数/时长/受众等约束。输出要求是可编辑 pptx + 导出 PDF/PNG + 证据映射。

## 文件

| 路径 | 用途 |
|-|-|
| `scripts/inspect_template.py` | 读取模板：母版、版式、占位符位置、主题字体、主题色 → `template_report.json` |
| `scripts/build_deck.py` | 按 `deck_plan.json` 在模板版式上生成 pptx → `build_report.json` |
| `scripts/render_check.py` | LibreOffice 导出 PDF、pdftoppm 出 PNG，逐页核对文字/图片/字体 → `render_report.json` |
| `scripts/make_result.py` | 组装 `result.json`：状态、输出、证据映射、渲染记录、不确定性 |
| `scripts/run_pipeline.py` | 一次调用串起以上四步 |
| `scripts/verify_submission.py` | 提交包格式自查（仅作者使用，运行案例时不需要） |
| `references/layout_rules.md` | 内容→版式映射、字号阶梯、溢出策略、图表与说明规则 |
| `references/deck_plan_schema.md` | `deck_plan.json` 字段说明与写作规范 |
| `references/exceptions.md` | 异常识别与处置 |
| `docs/USAGE.md` | 使用与方法说明 |
| `docs/EXAMPLE.md` | 最小调用示例（示例输出已标注） |

## 运行环境

需要 `python3`、`python-pptx>=1.0`（`pip install python-pptx`）、`soffice`（LibreOffice）、`poppler-utils`（`pdftoppm`/`pdftotext`/`pdffonts`/`pdfimages`）。先探测：`python3 -c "import pptx"`、`which soffice pdftoppm`。缺失时按 `references/exceptions.md` 处理并在结果中记录，不要假装已经导出。

## 流程

预算有限（通常 ≤ 64 次模型请求、≤ 900 秒）。按下面顺序做，每一步只读必要文件。

1. **读输入**。读 `/input/case.json`（或案例指定的输入文件）和 `task.md`，记下：案例 id、输出契约字段、模板路径、材料清单、页数/时长/受众、必须保留的来源范围。读真实的材料文件；不要根据文件名猜内容。
2. **探查模板**。运行 `inspect_template.py --template <模板> --out <work>/template_report.json`。看：有哪些版式、每个版式的占位符、主题字体（含中文字体）、主题色。若模板没有任何版式 → 见异常表。
3. **提取内容并写 `deck_plan.json`**。按 `references/deck_plan_schema.md` 写：
   - 主线：研究问题 → 方法 → 结果 → 限制，每页一个主张；
   - 每页 `evidence` 写明该页内容对应材料的章节、图、表或页码；数字、图号照抄，不改写；
   - 讲稿写入 `notes`；
   - 不确定或材料缺失的内容写进顶层 `uncertainty`，不要补造；
   - 字数按 `layout_rules.md` 的上限控制，超出的要点交给脚本生成续页，不要自行删减事实。
4. **构建**。运行 `build_deck.py`（或直接用 `run_pipeline.py`）。脚本会：按 `kind`/`layout` 选版式，把标题和正文写进版式占位符（继承母版格式），保留主题字体与颜色，只在继承字号放不下时按阶梯调小且不低于 12 pt，放不下时整条移到"（续）"页；图片按容器等比缩放并居中，图注带来源；页码使用版式的页码占位符，没有时统一加文本框。所有决定写入 `build_report.json`。
5. **导出与核对**。运行 `render_check.py`。检查：PDF 页数 = 幻灯片数；每页标题文字出现在对应 PDF 页；图片数不少于页面图片数；主题字体在 PDF 中是否存在或被等宽替代。有问题先修 `deck_plan.json` 再重跑，仍无法解决的写进结果。
6. **组装结果**。运行 `make_result.py --status success|partial|failed`。部分完成或失败时用 `--notes` 分别写明：材料缺失项、无法判断项、运行失败项。
7. **收尾**。确认 `/app/output/` 含：`result.json`、`.pptx`、`render/*.pdf`、`render/*.png`。在 `CHANGELOG.md` 记录本轮修改（哪页、为什么），并用 `--changes` 带入结果。

先保存可用的部分结果，再逐步改进；不要等到最后一次性输出。

## 硬性规则

- 每页必须来自模板的某个版式；不得新建空白页再手摆文本框（模板确无对应版式时才允许，并在结果中记录偏差）。
- 不在占位符上覆盖主题字体名和颜色；只允许按阶梯改字号。
- 正文不小于 12 pt，标题不小于 18 pt；放不下就续页，不缩到不可读，不删事实。
- 图片必须等比缩放；不得为了填满容器拉伸。
- 图号、表号、数字与来源材料一致；每页有 `evidence`。
- 不编造材料里没有的数据、结论或软件状态；运行失败如实写 `failed`。
- 不提交预制答案；运行时以真实文件为准。

## 异常处理（摘要）

| 情况 | 识别 | 处置 |
|-|-|-|
| 模板无版式 | `template_report.json` 的 `layouts` 为空 | 记录为 `failed`，说明模板不可用；不要改用默认模板冒充 |
| 请求的版式不存在 | `build_report.json` 中 `layout_selection` 为 `first_layout_fallback` | 改用相近版式并在结果中记录 |
| 版式无标题/正文占位符 | `deviations` 含 "no title placeholder" / "no body placeholder" | 文本框替代，记录未继承 |
| 文本溢出 | `body_fit.fits=false` | 已自动续页；核对续页标题与证据一致 |
| 图片文件缺失 | `deviations` 含 "figure file not found" | 跳过并在结果中列出缺失文件 |
| 字体缺失/替换 | `render_report.json` 的 `font_check` | 记录替换字体；必要时在 plan 中减少特殊字体依赖 |
| 导出失败 | `render_check` 返回非 0 | 保留 pptx，状态写 `partial`，附 soffice 输出 |

详见 `references/exceptions.md`。
