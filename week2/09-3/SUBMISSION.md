# SUBMISSION — 学术 PPT 模板与格式适配（赛题 ppt-710fbc72）

作品名称：academic-ppt-template-adaptation（Skill）
版本：1.0.0
赛题：https://play.bohrium.com/challenge/ppt-710fbc72 （ARMI:2611.000103v3）

## 好任务

把一套学术汇报迁到新模板，并不是换配色就结束。母版、字号阶梯、图表比例和页内空间一旦变化，正文会挤出边界、图表被拉伸、图号与引用错位；只把封面和前三页修好、其余页面仍是旧模板，导出后字体被替换、图片丢失，这些问题让产物"像一份 PPT"，却进不了真实的科研流程。

本题要求制作一个可被 Agent 调用的 Skill，在平台固定的 3 个科研案例上，把论文或研究材料套进指定模板，交付可编辑、可逐页核对、可复跑的汇报产物。判断标准只有三条：模板是否被真实套用（母版—版式—占位符的继承关系可查）、页内内容是否与源材料和图表对得上、整册版式与导出结果能否被他人按记录复跑。

## 好作品

### 选定方向

主方向为**模板套用**：识别模板的母版、版式与占位符结构，把内容写入正确的版式，保留主题字体与主题色，并处理占位符缺失时的替代方案。版式溢出、图表比例、批量一致性和导出核对作为套用流程中的必要步骤实现，不另立方向。

### 组成

| 文件 | 作用 |
|-|-|
| `SKILL.md` | 触发条件、输入输出、七步流程、硬性规则、异常摘要 |
| `scripts/inspect_template.py` | 读取母版、版式、占位符位置、主题字体（含中日韩字体）与主题色 |
| `scripts/build_deck.py` | 按 `deck_plan.json` 在模板版式上生成 pptx；记录每页的版式选择、占位符继承、字号决定、图片比例、偏差 |
| `scripts/render_check.py` | LibreOffice 导出 PDF、pdftoppm 出 PNG；逐页核对页数、标题文字、图片数与字体替换 |
| `scripts/make_result.py` | 组装 `result.json`，覆盖案例输出契约的全部字段，分别记录材料缺失、无法判断与运行失败 |
| `scripts/run_pipeline.py` | 一条命令串起四步，自动把图片缺失等偏差降为 `partial` |
| `references/layout_rules.md` | 内容→版式映射、字号阶梯、续页策略、图表与批量一致性规则 |
| `references/deck_plan_schema.md` | 页级计划字段与证据映射写法 |
| `references/exceptions.md` | 19 类异常的识别、处置与记录方式 |
| `docs/USAGE.md`、`docs/EXAMPLE.md` | 使用说明与标注为示例的最小调用 |
| `examples/` | 合成材料、示例案例文件、示例页级计划 |

### 关键流程

1. 读案例与材料，记下输出契约、模板、页数/时长约束。
2. `inspect_template.py` 探查模板，形成版式与占位符清单。
3. 按 `deck_plan_schema.md` 写页级计划：一页一个主张，每页 `evidence` 定位到章节、图表或页码；数字与图号照抄。
4. `build_deck.py` 构建：标题与正文写入版式占位符（继承母版格式，不覆盖主题字体与颜色）；正文阶梯 20→12 pt、标题 32→18 pt，放不下时整条要点移到"（续）"页而不缩到不可读或删减事实；图片按容器等比缩放并带来源图注；页码使用版式页码域，缺失时统一加文本框；模板原有幻灯片全部移除。
5. `render_check.py` 导出并逐页核对；字体替换按等宽替代对（Carlito↔Calibri 等）区分"等宽替代"与"替换"。
6. `make_result.py` 生成 `result.json`：状态、输出、模板套用记录、页级证据映射、渲染核对、不确定性、修改记录。

### 适用条件与限制

需要 `.pptx` 模板、python-pptx、LibreOffice 与 poppler；文字高度为估算，最终以渲染核对为准；矢量图需先转 PNG；表格以新建形状插入。详见 `docs/USAGE.md` 第 8 节。

## 好效果

### 对照方式

平台对同一案例分别运行基础 Agent 与加载本 Skill 的 Agent，并生成对照结果；本提交不提供白板或隐藏测试，也不填写任何平台评分。

### 作者自测（示例运行，非平台测评）

用 `examples/` 中的合成材料、一个带中文字体的模板和两张不同长宽比的图片运行 `run_pipeline.py`，得到 8 页 pptx：8 页全部来自模板版式（Title Slide、Title and Content、Title Only、Two Content、Section Header），8 页标题均写入版式标题占位符（`inherited=true`），0 页回退版式；两张图片等比缩放（`aspect_ratio_kept=true`），竖图按高度适配；PDF 8 页，每页标题文字均在对应页中出现；主题中文字体在 PDF 中匹配，Calibri 被等宽字体 Carlito 替代并已记录；`result.json` 覆盖契约全部 6 个字段，8 条页级证据映射。删除图片目录后重跑，状态自动降为 `partial` 并列出缺失文件。

以上为作者在合成材料上的一次运行记录，用于说明接口与可核验性；不代表在平台固定案例上的表现。

### 预期增益与验证方法

- 质量增益：基础 Agent 常把段落贴进默认模板或新建文本框；本 Skill 强制写入版式占位符并记录继承关系，`build_report.json` 的 `slides_with_inherited_title / slides_out` 与 `slides_fallback_layout` 可直接核对。
- 效率增益：字号阶梯与续页自动处理溢出，减少逐页手动调整；渲染核对自动列出文字缺失、图片丢失与字体替换页，减少人工翻页检查。
- 可验证性：每页的证据映射与偏差记录使他人能按 `result.json` 逐页复核；复跑命令与中间报告均在输出目录中。

### GitHub 公开链接

见 `GITHUB_URL.txt` 第一行。

### 提交包说明

本包只含 UTF-8 文本文件；无账号凭证或 API Key；示例输出均标注为示例，不含预制答案。
