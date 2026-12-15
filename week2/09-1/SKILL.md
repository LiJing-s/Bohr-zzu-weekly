---
name: academic-template-adapter
description: "将论文、研究材料、既有 deck 与图表真实套入指定学术 PPT/PowerPoint 模板，并做母版版式继承、占位符映射、可编辑文本、字体颜色、等比图表、批量一致性及 PDF/PNG 导出复核。Use for academic presentation template application, slide deck migration, PPT layout adaptation, format repair, master/layout/placeholder inheritance, font substitution, figure resizing, and PPTX-to-PDF render QA. 当用户要求学术PPT、模板套用、版式适配、格式修整、批量统一、逐页渲染检查或可编辑演示文稿时使用。"
---

# Academic Presentation Template and Layout Adaptation

把论文内容转换为**证据可追、母版真实继承、正文可编辑、导出可逐页复核**的演示文稿。不要把本 Skill 退化为“论文摘要 + 默认空白页 + 项目符号”。

## 1. 输入与优先级

运行时先读实际文件，优先级如下：

1. `/input/case.json` 的 `case_id`、`output_contract`、显式输入路径与限制。
2. `/input/task.md` 的页数、内容、导出、字段与验收要求。
3. `environment/resources.yaml` 中实际提供的 Python、PDF/OCR、图像、Office、浏览器工具。
4. 本目录 `resources/*.json` 的确定性的默认阶梯与布局偏好。

工作目录用 `/app/work`，最终工件用 `/app/output`。技能目录只读；不把缓存、测试 fixture、PPTX、PDF 或 PNG 写回技能目录。若输入位置不同，使用 case/task 声明的实际路径，不假设隐藏案例内容。

**依赖纪律**：先看 resources，再使用现有运行时。不要自动联网安装包，不索取或记录凭证，不执行来源不明安装器。核心依赖缺失时保留 `work/result.partial.json`，说明缺什么及可由哪个已声明工具替代。

## 2. 强制工作流

下列命令假设 `SKILL_ROOT=/skills/weekly-skill`、`PY=python3`。全局参数 `--work`、`--output` 必须放在子命令之前。

### A. 输入契约、材料缓存与模板解析

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/pptx_adapter.py \
  --work /app/work --output /app/output prepare \
  --case /input/case.json --task /input/task.md
```

先读：

- `work/input_manifest.json`：源文件角色、SHA-256、文本缓存与抽取告警；
- `work/template_spec.json`：母版、版式、占位符、主题字体/颜色、尺寸与真实嵌入字体部件；
- `work/materials/*.txt`：来自实际 PDF/文本/起始 deck 的缓存；
- `work/result.partial.json`：早期状态，不是最终完成证明。

PDF 抽取失败或只有扫描图时，用 resources 中可用的 PDF render/OCR，并对页图实际阅读。不要因文本层为空就捏造论文内容。起始 deck 迁移或格式修整时，也读其原始页序、备注与图表来源。

**退出条件**：模板至少有一个可读母版和版式；模板路径、尺寸、版式、占位符与主题记录完整。否则停止 build，选择已声明的兼容解析工具或记录部分完成。

### B. 基于证据撰写页级计划

读 `references/deck-plan.md` 和 `references/schemas/deck_plan.schema.json`，把计划写到：

```text
/app/work/deck_plan.json
```

每页只有一个可辨识主张，覆盖任务要求的封面、问题/背景、方法、关键结果、限制/结论等主要页类型。内容顺序是“问题 → 方法 → 证据 → 限制/结论”，不是机械堆摘要。优先使用模板中适合内容的比较、双栏、图片+说明、节页与结论页，避免全册同一种文本版式。

- 数字、图号、方法条件与结论必须有 `evidence_refs`；证据定位到页、表、图或段落。
- `quote` 是取自实际源文本的短核对片段，不是新结论。OCR 不确定或无法核对时写入 `uncertainty`，不得伪造 `verified`。
- 图文件必须来自真实输入或从原论文对应页提取；不可为美化而生成与研究无关的“科研图”。
- `result_fields` 只填 `case.json output_contract` 需要且有证据的值。支持 `{case_id}`、`{pptx}`、`{pdf}`、`{pages_dir}`、`{page_count}` 占位符。
- 同输入下不得随机选版式、字号或颜色；不要把当前时间写进 deck plan。

**退出条件**：页数不超过上限；证据引用均能解析；每页内容能在计划阶段预估放入版心，不用极小字号硬塞。

### C. 真实模板套用

```bash
python3 /skills/weekly-skill/scripts/pptx_adapter.py \
  --work /app/work --output /app/output build
```

适配器从 `Presentation(template)` 出发，只删除原模板的内容页及其关系，保留母版/版式/主题；每页通过 `slides.add_slide(已有版式)` 创建。禁止新建空白演示后贴一张模板截图来冒充继承。

构建后必须读：

- `output/content_layout_map.json`：逐页 layout/master part、占位符继承、几何覆盖与图片等比/裁切记录；
- `output/font_map.json`：主题字体、fontconfig 实际匹配、替换与字体部件；
- `output/evidence_map.json`：源存在性、短引文核对与引用页；
- `output/{case_id}.pptx`：正文必须是真实文本框/占位符，不是整页图片。

如因缺占位符或内容溢出而失败，调整页计划、拆页、缩短文字或选择更合适的已有版式，再 build。不要在结果之外偷偷覆盖 `text_overflow` 或 `placeholder_inherited`。更多规则见 `references/template-adaptation.md`。

### D. 导出与自动检查

```bash
python3 /skills/weekly-skill/scripts/pptx_adapter.py \
  --work /app/work --output /app/output export
```

得到 `{case_id}.pdf`、`pages/{case_id}-NNN.png` 和 `export_check.json`。自动门检查页数、逐页文本覆盖、图片缺失、预估溢出、有效 PNG 与字体替换记录。

`pixel_diff:null` 是刻意保留的诚实标记：同一 LibreOffice → PDF → PNG 渲染链不能冒充两个独立渲染器的像素差。 figure 的 `contain/crop` 也不等于已经做过视觉检查。

Office 导出失败时，仅可使用 resources 中**能真实读取 PPTX 的 Office 兼容渲染器**重试并记录工具与日志；浏览器截图 HTML 不能冒充 PPTX 的导出预览。详见 `references/troubleshooting.md`。

**退出条件**：`all_auto_checks_pass=true`。否则回修 PPTX 并重新导出，不进入最终化。

### E. 逐页视觉复核与最终化

实际查看每一张 PNG，并对照 PPTX 的页序与内容。检查截断、字体重叠、图片拉伸、图例/轴可读性、图号、页脚/页码碰撞、异常留白、每页版式与整体一致性。发现问题就回修并重跑 build/export；只有已修复问题才能写 `resolved:true`。

按 `references/schemas/visual_review.schema.json` 写 `work/visual_review.json`。结构示例（**示例，不代表已检查**）：

```json
{
  "pages": [
    {"page": 1, "checked": true, "pptx_pdf_match": true, "issues": []},
    {"page": 2, "checked": true, "pptx_pdf_match": true, "issues": []}
  ]
}
```

最后执行：

```bash
python3 /skills/weekly-skill/scripts/pptx_adapter.py \
  --work /app/work --output /app/output finalize
```

最终化会复核所有视觉门、证据状态和 output_contract。导出/视觉检查失败时不会写 `result.json`。不能为了交付而手工把 `check` 改成 true。证据引文无法核对时可以是 `status:partial`，但必须在 `uncertainty` 明说，且导出门仍需通过。

## 3. 必备输出

```text
/app/output/{case_id}.pptx
/app/output/{case_id}.pdf
/app/output/pages/{case_id}-NNN.png
/app/output/template_spec.json
/app/output/deck_plan.json
/app/output/content_layout_map.json
/app/output/font_map.json
/app/output/evidence_map.json
/app/output/export_check.json
/app/output/result.json
```

`result.json` 至少含 `case_id`、`status`、`sources`、`uncertainty`、`change_log`、`reproducibility` 和 output_contract 的全部字段。所有路径与数值来自实际生成物；示例输出永远标注“示例”。

## 4. 质量与预算

- **模板**：每页记录布局和母版 part；占位符缺失使用主题一致的替代，并进入 change_log。
- **可读性**：默认正文不小于 16 pt、标题不小于 24 pt、图注不小于 9 pt；任务更严格时从严。缩小阶梯仍溢出就拆页，不继续压缩。
- **图表**：等比 contain 或有记录的中心 crop；不直接拉伸。轴、图例、单位、图号及正文引用必须在渲染后阅读。
- **全册**：逐页检查标题位置、页脚、页码、留白、字号与色板，不只修封面和前三页。
- **字体**：保留可用主题字体；替换写清 requested/resolved。只把实际 `ppt/fonts/*.fntdata` 视为嵌入；需要嵌入而运行时不支持时不得假称完成。
- **预算**：先 prepare 和 partial；优先完成一条可渲染主线，再做增值修复。避免重复读大文件；复用材料缓存。两次运行的 template_spec 与 deck_plan 应一致。
- **失败交付**：无论在哪步失败，保留 `work/result.partial.json`、已有可编辑工件、日志和未完成原因；不伪造完成状态。

## 5. 参考文件

- 页计划与证据：`references/deck-plan.md`
- 模板、字体与图表：`references/template-adaptation.md`
- 全册质量门与复跑：`references/quality-gates.md`
- 异常处置：`references/troubleshooting.md`
- 最小调用示例：`examples/minimal-invoke.md`
