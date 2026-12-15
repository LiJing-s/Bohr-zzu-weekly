---
name: ppt-layout-constraint-adaptation
description: 把论文或研究材料整理成套用指定 pptx 模板的学术汇报，并在模板版心约束内完成版式：从模板推导版式契约（母版/版式/占位符/主题字体与继承字号），把内容写入正确占位符，用实际字体度量决定字号阶梯与续页，图片按网格等比等高排布并带来源图注，导出 PDF/PNG 并逐页核对继承、几何、比例与证据，输出 result.json 与页级核对单。适用于"论文+模板→pptx+PDF"、模板迁移、版式适配、学术汇报排版等任务。
---

# 版心约束下的学术 PPT 模板适配

本 Skill 解决的问题是：**内容进入模板后，能否在版心约束内被稳定排布**——文字不溢出、不靠缩小到不可读来硬塞，图表不变形、多图对齐，页与页之间一致，而且每一页都能对照模板和源材料核对。

主方向：版式约束。模板套用（母版、版式、占位符继承）是前提，由"模板契约"和独立核对器保证。

## 何时使用

输入包含：论文或研究材料（PDF/Markdown/文本）、一个 `.pptx` 模板（或需在模板上改编的起始稿）、页数/时长/受众约束。输出要求：可编辑 pptx、导出 PDF/PNG、页级证据映射、可复核记录。

## 文件

| 路径 | 用途 |
|-|-|
| `scripts/plan_check.py` | 构建前校验页级计划：字段、证据来源、图片文件、图号顺序（避免浪费运行预算） |
| `scripts/template_contract.py` | 从模板推导契约：版式、占位符几何、继承字号、主题字体与颜色、文字区/图片区、12 栏网格 |
| `scripts/textfit.py` | 用 fontconfig 解析主题字体并用 Pillow 实测文字宽度与换行（无法解析时回退估算并注明） |
| `scripts/build_deck.py` | 按契约与网格构建 pptx：占位符写入、字号阶梯、续页、等高等比图片、来源图注、页码；输出每页形状登记表 |
| `scripts/verify_deck.py` | 独立核对：版式存在性、占位符链接、无显式字体/颜色覆盖、最小字号、几何越界、图片比例与等高、图注、文字放得下、证据、页码 → `verify_report.json` + `checklist.md` |
| `scripts/render_check.py` | LibreOffice 导出 PDF、pdftoppm 出 PNG，逐页核对页数、标题文字、图片数、字体替换 |
| `scripts/make_result.py` | 组装 `result.json`，覆盖案例输出契约字段，分别记录材料缺失/无法判断/运行失败 |
| `scripts/run_pipeline.py` | 一条命令串起以上步骤；状态自动降级 |
| `scripts/baseline_compare.py` | 作者自测：同一计划"直接贴入"与"本 Skill"两种构建跑同一核对器，输出对照表（非平台评分） |
| `scripts/verify_submission.py` | 提交包格式自查（仅作者使用） |
| `references/layout_rules.md` | 版心、网格、字号阶梯、续页、图片行、图注、批量一致性规则 |
| `references/deck_plan_schema.md` | `deck_plan.json` 字段与证据映射写法 |
| `references/exceptions.md` | 异常识别与处置 |
| `docs/USAGE.md` / `docs/DESIGN.md` / `docs/EXAMPLE.md` | 使用说明 / 方法与创新证据 / 最小调用示例 |

## 运行环境

`python3`、`python-pptx>=1.0`、`Pillow`（随 python-pptx 安装）、`fontconfig`（`fc-match`）、`soffice`、`poppler-utils`。先探测：`python3 -c "import pptx"`、`which fc-match soffice pdftoppm pdftotext pdffonts pdfimages`。缺失时按 `references/exceptions.md` 处理并记录。

## 流程

预算有限（通常 ≤ 64 次模型请求、≤ 900 秒）。每一步只读必要文件，先把可用结果落盘。

1. **读输入**。读 `/input/case.json`（或案例指定文件）与 `task.md`，记下：案例 id、输出契约字段、模板路径、材料清单、页数/时长/受众、必须保留的来源范围。读真实材料文件，不按文件名猜内容。
2. **写 `deck_plan.json`**。按 `references/deck_plan_schema.md`：一页一个主张；每页 `evidence` 定位到章节/图/表/页码；数字与图号照抄；讲稿写入 `notes`；不确定或缺失的内容写进 `uncertainty`。字数按 `layout_rules.md` 控制；放不下的要点交给脚本续页，不要删减事实。
3. **计划自检**。`plan_check.py --plan deck_plan.json --figures <图片目录>`。字段缺失、证据无来源、图号错序 → 先改计划再继续；图片文件缺失属于材料缺失，可继续但要在 `--notes` 写明。
4. **推导模板契约**。`template_contract.py --template <模板> --out work/template_contract.json`。看版式清单、占位符几何、继承字号、主题字体（含中日韩）、文字区/图片区。模板无版式 → 见异常表。
5. **构建**。`build_deck.py`（或直接 `run_pipeline.py`）：按 `kind`/`layout` 选版式；标题与正文写入版式占位符，不覆盖主题字体与颜色；字号阶梯从占位符继承字号派生（正文 ≥ 12 pt，标题 ≥ 18 pt），放不下时整条要点移到"（续）"页；图片在版心 12 栏网格上排成一行、等高、等比，图注带来源；图文同页时先文字后图，剩余高度不足 1.8 in 时图自动另起一页；页码用版式页码域，缺失时统一加文本框。
6. **独立核对**。`verify_deck.py` 从 pptx、契约、计划重新推导检查，生成 `checklist.md`。有问题先改 `deck_plan.json` 再重跑；仍无法解决的写进结果。
7. **导出核对**。`render_check.py`：PDF 页数、每页标题文字、图片数、字体替换。
8. **组装结果**。`make_result.py --status success|partial|failed`，部分完成或失败时用 `--notes` 分别写明材料缺失、无法判断、运行失败。
9. **收尾**。确认 `/app/output/` 含 `result.json`、`.pptx`、`checklist.md`、`render/*.pdf`、`render/*.png`；在 `CHANGELOG.md` 记录本轮修改并用 `--changes` 带入结果。

推荐直接用 `run_pipeline.py` 一次完成 3–8 步，再按输出修正。

## 硬性规则

- 每页来自模板版式；标题、正文只写入版式占位符；模板确无对应占位符时才用文本框，并记录偏差。
- 不在占位符上设置字体名和颜色；只允许按阶梯改字号。图注、页码等附件文字使用主题次要字体。
- 正文不小于 12 pt，标题不小于 18 pt；放不下就续页，不缩到不可读，不删事实。
- 图片等比、同行等高；不得为填满容器拉伸。
- 图号按首次出现顺序编号，图注带来源；每页有 `evidence`。
- 不编造材料里没有的数据、结论或软件状态；运行失败如实写 `failed`。
- 不提交预制答案；运行时以真实文件为准。

## 异常处理（摘要）

| 情况 | 识别 | 处置 |
|-|-|-|
| 计划字段/证据不全 | `plan_check` 返回错误 | 改计划后重跑 |
| 图片文件缺失 | `plan_check` 报 "figure file not found" | 继续构建但不放图；状态 `partial`，`--notes` 写"材料缺失" |
| 模板无版式 | `template_contract` 返回非 0 | `failed`，说明模板不可用；不改用默认模板冒充 |
| 请求的版式不存在 | `layout_selection` 为 `first_layout_fallback` | 改用存在的版式名或按 `kind` 自动选择 |
| 版式无标题/正文占位符 | `deviations` 含 "no title placeholder" / "no body placeholder" | 文本框替代，核对器记为未继承 |
| 文字溢出 | `body.split_across_slides > 1` | 已自动续页；核对续页标题与证据 |
| 图文放不下 | `figures_moved_to_own_slide` | 图已另起一页 |
| 字体缺失/替换 | `render_report.json` 的 `font_check` | 记录替换字体；等宽替代（Carlito↔Calibri）单独标注 |
| 导出失败 | `render_check` 返回非 0 | 保留 pptx，状态 `partial`，附 soffice 输出 |
| 预算将尽 | 接近 64 次请求或 900 秒 | 立即运行 `run_pipeline.py` 保存部分结果，状态 `partial` |

详见 `references/exceptions.md`。
