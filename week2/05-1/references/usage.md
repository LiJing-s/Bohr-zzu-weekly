# 使用、复用与限制

## 最小调用

将本目录作为 Skill 加载后，可提出：“根据这篇论文和补充 CSV 制作单页图形摘要，交付可编辑 SVG、300 dpi PNG、PDF 和逐元素来源映射。” Agent 应读取实际材料，而不是只使用提示中的概述。

非平台环境可直接使用脚本：

```bash
python scripts/self_test.py --work-dir /tmp/editable-graphical-abstract-selftest
```

该命令完成双跑、真实导出、最终审计、结果合并和负向注入。完整规格见 `specification.md`，最小接口见 `minimal_example.md`。真实任务沿用 `SKILL.md` 的阶段命令；测试输出目录必须位于 Skill 包外。

## 可复用资源

- `assets/svg_template.svg`：语义图层与固定样式参考，不含科学答案。
- `assets/glyph_library.svg`：可复用节点、区室、箭头与数据色块。
- `assets/*_schema.json`：规格、来源映射和导出检查的结构约束。
- `scripts/generator_template.py`：固定四面板、节点/边、同单位数据组和自动 source map。
- `scripts/svg_edit.py`：对已有 SVG 做保留性最小编辑并记录变更。
- `scripts/compare_reproducibility.py`：规格、布局和 SVG 结构比较，区分独立抽取与重复生成。
- `scripts/export_preview.py`：实际后端探测、PNG/PDF 渲染与尺寸记录。
- `scripts/audit_outputs.py`：文字、图层、色板、来源覆盖和导出状态硬检查。
- `scripts/quality_checks.py`：独立的来源覆盖、图例编码、原文数值/单位和图文交叉核对。
- `scripts/self_test.py`：包外双跑、真导出、结果合并和故意的失败注入。
- `scripts/finalize_result.py`：保留任意 output_contract 原始字段的交付合并。
- `scripts/check_skill.py`：Skill 元数据、文本约束、符号链接和资源引用检查。
- `references/failure_catalog.md`：可复用失败清单和恢复入口。

## 依赖与版本

创作版本 `2.0.0`。核心脚本：Python 3.10+，仅标准库。真实导出至少需要一个受支持后端：CairoSVG、Inkscape、librsvg、Chromium/Edge 或 LibreOffice；`pdftoppm` 可作为 PDF→PNG 回退，ImageMagick 可在无 Pillow 时生成灰度预览。PDF 字体与页面检查优先使用环境中实际可用的 `pdffonts`/`pdfinfo`。没有 `pdffonts` 时，字体检查回退到直接 PDF 对象检查，识别 Type 3 `CharProcs` 嵌入字形及常规 `FontFile` 对象；超出该有界解析器能力时仍明确写 `not_checked`。脚本不会静默安装软件。

## 限制

- 通用四面板生成器不能自动表达所有膜结构、空间解剖或复杂器件；这些形状需要 Agent 根据证据扩展 SVG，并重新审计。
- 静态色板合规不等于科学正确，结构哈希一致也不等于两次独立抽取一致。
- 文本溢出可由生成器估计和换行，最终 bbox 仍应由浏览器/渲染器复核。
- 位图或 PDF 编辑不能恢复不存在的原始矢量对象；此情形应交付带限制说明的部分结果。
- 统计显著性、误差类型和因果结论必须来自原材料，本 Skill 不重新计算或补造。

## 独立复现

他人在相同输入、相同 Skill 版本下，可按七阶段流程重建规格、SVG 和来源映射。应提供输入文件哈希、工具版本、两次独立抽取差异、最终布局哈希及实际导出记录。示例不是正式测试结果，不得用于宣称平台分数。

完整结果还把 `repeat_generation` 的规格关键字段和 SVG 结构哈希放在 `result.json.reproducibility`，把实际返工/重画/导出计数放在 `result.json.efficiency`。二者都要有实际文件依据。
