# 科研示意图生成与编辑 Skill 提交说明

## 好任务：解决什么问题，为什么值得做

本作品处理来源约束下的科研关系示意图生成与保源编辑：从实际论文、数据、任务说明、草图或已有 SVG 中建立实体—关系—来源规格，生成可编辑 SVG，或对已有 SVG 仅修改指定对象，随后从同一源文件真实导出 PNG/PDF 并检查结果契约。

该任务针对科研绘图中可独立复核的失败点：激活与抑制混用、上下游或因果方向颠倒、图例与数据分类不一致、图中出现来源没有的实体或数值、文字被转为路径、局部修改演变为整图重画，以及导出文件存在但实际无法打开。它适用于科研流程、结构关系、机制链条、因果/时序示意图和源数据驱动图表编辑；不承担统计方法选择、海报封面、艺术插画或论文正文写作。

## 好作品：如何调用，关键流程与适用条件

入口为根目录 `SKILL.md`。平台将本目录安装到 `/skills/weekly-skill` 后，Agent 按以下顺序执行：

1. 读取 `/input/case.json`、`task.md`、原始 `output_contract` 和实际材料，探测已声明工具。
2. 用 `scripts/result_contract.py init` 尽早写出 `/app/output/result.json` 的 partial 版本。
3. 在 `/app/work/relation_spec.json` 建立带稳定 ID 和来源定位的实体关系规格；可用 `groups` 表达包含/分区层级，未给坐标时由有向关系自动分层（上游左、下游右），用 `size_value`/`size_unit` 表达相对比例，标签用 `~x~`/`^x^` 表达上下标。
4. 关系图调用 `scripts/spec_to_svg.py`；已有 SVG 的局部修改调用 `scripts/edit_svg.py`；由实际 CSV/JSON 数据出图调用 `scripts/plot_chart.py`，图例严格由数据系列生成，柱状图基线归零并渲染误差棒/显著性标注；多张图合成调用 `scripts/compose_panels.py` 并加 A/B/C 子图编号。
5. 调用 `scripts/render_and_verify.py`，从本次 SVG 实际生成 PNG/PDF，并检查 SVG、PNG、PDF 和字体；需要图注时用 `scripts/generate_caption.py` 生成只含可推导事实的草稿。
6. 查看真实预览，复核实体、方向、层级、分组边界、子图编号、基线、误差棒、显著性、图例和数据映射；再用 `scripts/audit_figure.py` 独立复核“图↔来源↔产物哈希”，最后用 `result_contract.py validate` 校验结果。

也可用 `scripts/run_pipeline.py` 把步骤 2–6 串成一条非交互命令，`scripts/selfcheck.py` 做打包前回归。最终文件置于 `/app/output`，工作文件置于 `/app/work`。未指定文件名时采用 `figure.svg`、`figure.png`、`figure.pdf`、`relation_spec.json` 和 `validation/`。脚本只依赖 Python 3 标准库；SVG 渲染、字体和 PDF 可打开性检查需要运行环境中实际存在的相应命令，不静默联网安装。缺工具时保留可编辑源和 partial 结果。

`references/specification.md` 定义关系图形语义、分组容器、有向自动分层和保源编辑操作；`references/runtime_and_validation.md` 定义契约、依赖、异常和验证边界；`assets/presets.json` 提供可复用配色与标记预设。`assets/` 含明确标注的合成关系、分组、有向和图表/多面板示例输入，完整调用见 `SKILL.md`。

## 已核验的平台记录与本轮改进边界

首版 Attempt `157253` 已由平台返回最终分 **78/100**，`scoreIsFinal=true`，`harbor_errors=0`，`trace_factor=1`。公开结果不含评分维度明细，因此不据此推断具体维度的失分。当前版本在首版基础上增加了源数据图表、分组与有向布局、多面板、误差棒/显著性、相对比例、图注和独立审计；这些后续能力尚未获得新的平台成绩。

本轮另增 `compare_outputs.py` 和 `references/gain_verification.md`，用同一来源、同一契约和同一机检尺度比较基础版与技能版，并只比较双方实际记录的效率指标。该工具解决“如何公平验证增益”，不等于已经完成基础 Agent 对照。

## 好效果：实际完成的合成自测

以下仅为本地合成输入上的开发验证，不是平台正式案例结果：

- 由 4 个合成实体、4 条合成关系和 3 个显示分类生成了结构化 SVG；保留 16 个可编辑文本元素，无嵌入位图，ID 唯一。
- 首轮 PNG 目检发现 ImageMagick 未显示 `marker-end` 箭头；改为显式矢量端符号后重新生成。复测 PNG 中激活/因果箭头、抑制 T 形端和相关虚线可见，未观察到节点重叠或画布裁切。
- 对已有合成 SVG 执行单目标标签修改；解析前后 XML 比较确认仅 `label-control` 的文本改变，非目标对象未变。
- 使用 ImageMagick `convert` 从本次 SVG 实际导出 1200×600 PNG 和 1 页 PDF；PNG 签名/IHDR、PDF 签名/EOF、`pdfinfo` 页数和 `pdftoppm` 第一页渲染检查均通过。`fc-match` 对开发环境 DejaVu Sans 的字体族检查通过。
- `result.json` 的 partial 初始化、原合成 `output_contract` 全字段、`case_id`、相对路径、文件魔数和 SHA-256 校验通过；填齐实际合成产物后，完整态校验也通过。
- 由六行合成 CSV 生成分组柱状图，图例两项（Control/Treated）严格来自数据系列；颜色映射缺类时非零退出，非法数值列非零退出。
- 由两个合成容器分区生成示意图，成员节点位于虚线容器内，跨组关系箭头正确；组成员引用未知节点时非零退出。
- `run_pipeline.py` 端到端跑通“关系规格 → 可编辑 SVG → 实际 PNG/PDF → partial result.json 契约”，产物哈希与文件一致；缺少 SVG 源时非零退出。
- 无显式坐标的有向合成规格按拓扑排序自动左→右排布，目检确认 Upstream 在左、Downstream 在右；有向环回退网格布局并写 warning。
- `compose_panels.py` 把关系图与柱状图合成一张带 A/B 标签的图，PNG 目检确认标题、两个面板与图例完整显示；重复标签非零退出。
- `audit_figure.py` 对关系图和图表分别审计通过（4 节点/4 关系/6 数据点全匹配）；篡改关系类型后审计器报类型不匹配并非零退出。
- 六行带误差的合成数据生成零基线柱状图：柱体从 0 起、6 根误差棒带端帽、2 个显著性星号标注；`audit_figure.py` 复核误差棒数与显著性数均匹配。
- 负误差值、显著性配对引用不存在的 x 分类两个新失败用例非零退出。
- `generate_caption.py` 生成图注草稿，仅含实体/关系数、关系类型、系列、单位、误差/显著性存在性等可推导事实，并标注需作者核对。
- 相对比例示例四个节点的面积随 size_value 10/40/60/90 递增，目检比例正确；负 size_value 非零退出；`audit_figure.py` 核对 size 数值标注一致。
- 标签 `Ca^2+^`、`H~2~O` 以子/上标 tspan 保留在可编辑 SVG 中；仅 ImageMagick 的 MSVG 预览对 dy tspan 支持有限，浏览器/librsvg 渲染正确。
- `compare_outputs.py` 对相同实际 SVG 与相同来源得到 0 分差；对篡改关系类型的合成输出识别出一致性下降；输入文件缺失时非零退出。该测试只验证对照工具本身，不是基础 Agent 增益结果。
- `selfcheck.py` 一键运行 14 项内置示例、审计与对照，14/14 通过。
- 无效关系规格、编辑预期文本不匹配、请求字体缺失、渲染器缺失和错误 `case_id` 五个失败用例均非零退出并生成错误报告。

这些结果证明脚本在合成输入上的行为和错误处理，不证明三个正式案例通过、科学内容自动正确、相对基础 Agent 有增益或获得任何平台成绩。正式案例、三次重复运行、基础 Agent 对照和白板均由平台负责。

## 交付边界

本目录仅包含 UTF-8 文本主体文件。开发自测的 SVG/PNG/PDF、日志、缓存和凭据不属于上传文件。正式提交还需要根目录 `GITHUB_URL.txt`，其真实公开链接由参赛者上传本冻结主体后补入。
