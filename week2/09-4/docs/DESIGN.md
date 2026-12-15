# 方法与创新证据

## 1. 问题

模板套用的典型失败不是"没套上"，而是套上之后版心约束没有解决：正文按继承字号放不下就被压到不可读，图片被拉伸填满容器，多图高低不齐，图文同页互相挤压，页与页之间字号和位置不一致，而且没有任何记录能说明哪一页为什么这样排。

## 2. 方法

| 步骤 | 做法 | 可核对的产物 |
|-|-|-|
| 模板契约 | 从模板读出版式、占位符几何、继承字号（版式 lstStyle → 段落 defRPr → 母版 txStyles）、主题字体与颜色、文字区/图片区、12 栏网格 | `template_contract.json` |
| 实测字号阶梯 | 阶梯 = 继承字号 × [1, .85, .7, .6, .5]（≥ 12 pt）；用 fontconfig 解析主题字体文件，Pillow 逐字符测宽，CJK 逐字、西文按词换行 | `build_report.json` 每页 `body.ladder / measured_height_in / box_height_in` |
| 续页而非缩小 | 最小字号仍放不下 → 整条要点分流到"（续）"页 | `body.split_across_slides` |
| 网格图片行 | n 图占 12/n 栏，同行等高、各自等比、图注对齐栏左缘并带来源 | `figures[].displayed_in / aspect_kept` |
| 图文同页规则 | 先测文字高度，剩余 < 1.8 in 时图另起一页 | `figures_moved_to_own_slide` |
| 独立核对 | 构建后从 pptx + 契约 + 计划重新推导 10 类检查 | `verify_report.json`、`checklist.md` |

## 3. 与已有方案的边界

| 方案 | 做法 | 本 Skill 的差异 |
|-|-|-|
| 基础 Agent 直接生成 | 新建文本框、固定字号、图片拉伸、无图注与页码 | 内容写入版式占位符并经核对器验证继承；字号由实测决定；图片等比等高；图注带来源 |
| 模板工具（母版替换、主题换色） | 只改母版与主题，不处理页面内容在版心内的排布 | 以模板契约为约束求解每页元素的位置与字号 |
| 估算式排版（按字符数折算行数） | CJK 1 em / 西文 0.55 em 估算 | 用实际字体文件度量；度量来源写入 `metrics.source` |

## 4. 作者自测对照（示例数据，非平台评分）

对同一份 `deck_plan.example.json`，分别用"直接贴入默认版式"（`baseline_compare.py` 的 naive 构建：空白版式、文本框、Arial 10 pt、图片固定 3×2.2 in、无图注与页码）和本 Skill 构建，再用同一个 `verify_deck.py` 核对：

| 检查项 | 本 Skill | 直接贴入 |
|-|-|-|
| 通过全部检查 | 是 | 否 |
| 标题在版式占位符中（继承） | 9/9 | 0/9 |
| 图片保持比例 | 4/4 | 0/4 |
| 图片带来源图注 | 0 页缺失 | 3 页缺失 |
| 页码 | 0 页缺失 | 8 页缺失 |
| 问题总数 | 0 | 14 |

复跑：`python3 scripts/baseline_compare.py --plan examples/deck_plan.example.json --template TEMPLATE.pptx --contract work/template_contract.json --figures examples --out-dir compare`。该对照只说明核对器能区分两种构建方式，不代表在平台固定案例上的增益；平台增益由基础 Agent / Skill Agent 的对照运行给出。

## 5. 每条创新点的验证方式

| 创新点 | 验证 |
|-|-|
| 继承真实发生 | `checklist.md`"标题继承"列全为 ✓；`verify_deck` 检查 C（占位符内无显式字体/颜色）与 B（占位符 idx 与版式一致） |
| 字号由实测决定 | `build_report.json` 的 `metrics.source = measured`，每页有 `measured_height_in ≤ box_height_in` |
| 续页不缩字 | 正文页 `body_pt ≥ 12`；`split_across_slides > 1` 的页存在"（续）"页 |
| 图片等比等高 | `checklist.md` 图片列（比例 ✓ / 等高 ✓ / 图注 n/n） |
| 图文不互挤 | `figures_moved_to_own_slide` 的页标题含"（图）" |
| 批量一致 | `build_summary.slides_fallback_layout = 0`；`layouts_used` 与 kind 一一对应 |
| 导出一致 | `render_report.json`：页数一致、每页标题文字存在、图片数不缺、字体检查 |

## 6. 局限

字体度量与 LibreOffice 排版并非同一引擎，极端字距下可能有 1–2 pt 偏差，最终以渲染核对为准；表格样式继承 python-pptx 默认表格样式；不做母版设计。
