# 科研示意图生成与编辑 Skill · 提交说明

## 一、好任务：解决什么问题，为什么值得做

科研人员需要能直接进入论文、答辩稿、基金本子的示意图：把实验流程、结构关系、
机制链条画成读者一眼能读懂、审稿人挑不出错的图。

现有 Agent 绘图失败高度集中，且都是「科学正确性」层面的硬伤，而不是美观问题：
- 把「机制图」当「配图」生成，实体画错（抑制画成激活、上下游颠倒、包含画成并列）；
- 图里出现来源材料中不存在的基因名、浓度、时间点或单位；
- 图例与所依据的数据表对不上，颜色映射与分类数不一致；
- 输出只有位图，文字不可选、图层不可拆，改一个标签就要整张重画；
- 导出件在分辨率、字体嵌入、线宽、色彩空间上不满足期刊要求。

本 Skill 要解决的问题是：**把「来源材料 → 可编辑图稿 → 合规导出件」这条链路做成
可检验、可复用的流程**——每个科学元素能回到原文依据，图例与数据逐项一致，交付物
同时含可继续编辑的 SVG 源文件与本次源文件真实渲染的 PNG/PDF。

选择聚焦「来源约束下的科研关系示意图生成与保源编辑 + 真实渲染与导出核验」，
不贪多扩展到统计方法、版式设计或艺术插画。

## 二、好作品：如何调用，关键流程、输入输出与适用条件

### 入口
`SKILL.md`（frontmatter 含 name/description），配 5 个确定性脚本：
- `scripts/spec_validate.py` — 实体-关系-来源规格校验（证据、方向、图例/数据映射一致）
- `scripts/svg_build.py` — 规格 → 结构化可编辑 SVG（文字为 `<text>`、稳定 id、显式箭头）
- `scripts/svg_edit.py` — 已有 SVG 的局部保源修改 + 前后差异检查
- `scripts/render_export.py` — SVG → PNG/PDF 真实渲染与魔数/尺寸/页数/文本/字体核验
- `scripts/result_build.py` — 合并 output_contract 字段 + case_id + 证据 + 校验值写 result.json
- `scripts/grammar.py`、`references/relationship_grammar.md`、`references/example_spec.json` — 关系视觉编码事实来源与合成示例

### 关键流程
来源解析 → 关系规格（spec.json）→ 规格校验 → 生成 SVG / 保源编辑 → 真实渲染 →
科学图面自检 → 导出核验 → 结构化交付（result.json）。详见 SKILL.md §3。

### 输入 / 输出
- 输入：`/input/case.json`（case_id + output_contract）、`/input/task.md`、实际论文/数据/草图。
- 输出：`/app/output/` 下的可编辑 `figure.svg`、真实渲染的 `figure.png`/`figure.pdf`、
  来源与修改记录、`result.json`（保留 output_contract 全部原字段 + case_id，
  附来源、uncertainty、change_records、文件 sha256 与导出核验报告）。

### 适用条件
- 适用：科研流程、结构关系、层级、机制链条、因果/时序示意图，及源数据驱动的图表生成与编辑。
- 不适用：统计方法选择与数值计算、海报封面版式、艺术插画、论文正文写作。

## 三、好效果：真实完成的自测（不编造正式成绩）

以下均为**本地合成输入上的真实自测结果**，只证明脚本与流程的行为，不代表平台正式
案例通过，也不是科学准确性结论，更不冒充平台对照、提升比例或成绩。

自测覆盖（合成示例 `references/example_spec.json`，明确标注为合成/示意）：
1. **规格校验**：合法规格 PASS；缺证据、关系 target 不存在、非法关系类型、图例缺
   类型均被拦截并非零退出。
2. **可编辑 SVG 生成**：6 实体、7 关系、4 分组、5 图例项成功生成；SVG 含 23 个
   `<text>` 元素与 47 个稳定 id（文字未转路径）。
3. **关系符号与方向**：激活（绿实心三角）、抑制（红横杠）、转化（紫双线）、
   上下游（蓝）、相关（灰虚线）区分明确，图例自动由实际使用类型生成。
4. **局部保源修改**：`set_text` 改标签 + `relabel_relation` 把「抑制剂 I → 受体 R」
   由抑制改为激活后，差异检查确认非目标元素均未改变（`changed_non_target: []`）。
5. **真实渲染与可打开性**：PNG 魔数/像素尺寸（3043×924 px @150dpi）通过；PDF 单页、
   文本可选中（pdftotext 提取成功）、3 个字体均嵌入（pdffonts 确认 emb=yes）。
6. **失败路径**：非 SVG 输入被拒绝（exit 2）；找不到编辑目标、缺 case_id 均非零退出；
   渲染失败时如实记录并保留源文件。
7. **result.json 契约**：case_id 正确提取，output_contract 的 4 个字段名原样保留并
   解析为文件校验对象，uncertainty 与核验报告正确合并，无字段缺失。

自测环境：Node 26.5.0 / npm 11.17.0、Python 3.12、LibreOffice、pdftoppm/pdftotext/
pdffonts、ImageMagick、DejaVu 字体；渲染链路为 LibreOffice(SVG→PDF)+pdftoppm(PDF→PNG)。

## 四、待补与限制

- 本轮提交包**不含** `GITHUB_URL.txt`（需在取得真实 GitHub 公开链接并明确确认提交后
  补入根目录，第一行链接、第二行可选作品相对路径）。当前 dry-run 为主包预检，非最终
  完整包的最后一次 dry-run。
- 未提供正式案例答案、隐藏测试或白板；三个正式案例与对照由平台提供并运行。
