# 科研示意图生成与编辑 Skill 提交说明

## 好任务：解决什么问题，为什么值得做

本作品处理来源约束下的科研关系示意图生成与保源编辑：从实际论文、数据、任务说明、草图或已有 SVG 中建立实体—关系—来源规格，生成可编辑 SVG，或对已有 SVG 仅修改指定对象，随后从同一源文件真实导出 PNG/PDF 并检查结果契约。

该任务针对科研绘图中可独立复核的失败点：激活与抑制混用、上下游或因果方向颠倒、图例与数据分类不一致、图中出现来源没有的实体或数值、文字被转为路径、局部修改演变为整图重画，以及导出文件存在但实际无法打开。它适用于科研流程、结构关系、机制链条、因果/时序示意图和源数据驱动图表编辑；不承担统计方法选择、海报封面、艺术插画或论文正文写作。

## 好作品：如何调用，关键流程与适用条件

入口为根目录 `SKILL.md`。平台将本目录安装到 `/skills/weekly-skill` 后，Agent 按以下顺序执行：

1. 读取 `/input/case.json`、`task.md`、原始 `output_contract` 和实际材料，探测已声明工具。
2. 用 `scripts/result_contract.py init` 尽早写出 `/app/output/result.json` 的 partial 版本。
3. 在 `/app/work/relation_spec.json` 建立带稳定 ID 和来源定位的实体关系规格。
4. 新图调用 `scripts/spec_to_svg.py`；已有 SVG 的局部修改调用 `scripts/edit_svg.py`。
5. 调用 `scripts/render_and_verify.py`，从本次 SVG 实际生成 PNG/PDF，并检查 SVG、PNG、PDF 和字体。
6. 查看真实预览，复核实体、方向、层级、图例和数据映射，再更新并用 `result_contract.py validate` 校验结果。

最终文件置于 `/app/output`，工作文件置于 `/app/work`。未指定文件名时采用 `figure.svg`、`figure.png`、`figure.pdf`、`relation_spec.json` 和 `validation/`。脚本只依赖 Python 3 标准库；SVG 渲染、字体和 PDF 可打开性检查需要运行环境中实际存在的相应命令，不静默联网安装。缺工具时保留可编辑源和 partial 结果。

`references/specification.md` 定义关系图形语义和保源编辑操作；`references/runtime_and_validation.md` 定义契约、依赖、异常和验证边界。`assets/` 含明确标注的合成示例输入，完整调用见 `SKILL.md`。

## 好效果：实际完成的合成自测

以下仅为本地合成输入上的开发验证，不是平台正式案例结果：

- 由 4 个合成实体、4 条合成关系和 3 个显示分类生成了结构化 SVG；保留 16 个可编辑文本元素，无嵌入位图，ID 唯一。
- 首轮 PNG 目检发现 ImageMagick 未显示 `marker-end` 箭头；改为显式矢量端符号后重新生成。复测 PNG 中激活/因果箭头、抑制 T 形端和相关虚线可见，未观察到节点重叠或画布裁切。
- 对已有合成 SVG 执行单目标标签修改；解析前后 XML 比较确认仅 `label-control` 的文本改变，非目标对象未变。
- 使用 ImageMagick `convert` 从本次 SVG 实际导出 1200×600 PNG 和 1 页 PDF；PNG 签名/IHDR、PDF 签名/EOF、`pdfinfo` 页数和 `pdftoppm` 第一页渲染检查均通过。`fc-match` 对开发环境 DejaVu Sans 的字体族检查通过。
- `result.json` 的 partial 初始化、原合成 `output_contract` 全字段、`case_id`、相对路径、文件魔数和 SHA-256 校验通过；填齐实际合成产物后，完整态校验也通过。
- 无效关系规格、编辑预期文本不匹配、请求字体缺失、渲染器缺失和错误 `case_id` 五个失败用例均非零退出并生成错误报告。

这些结果证明脚本在合成输入上的行为和错误处理，不证明三个正式案例通过、科学内容自动正确、相对基础 Agent 有增益或获得任何平台成绩。正式案例、三次重复运行、基础 Agent 对照和白板均由平台负责。

## 交付边界

本目录仅包含 UTF-8 文本主体文件。开发自测的 SVG/PNG/PDF、日志、缓存和凭据不属于上传文件。正式提交还需要根目录 `GITHUB_URL.txt`，其真实公开链接由参赛者上传本冻结主体后补入。
