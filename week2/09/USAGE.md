# 使用与维护说明

## 适用输入

- 模板：具有真实 master/layout/placeholder 的 `.pptx` 或 `.potx`，不是逐页背景图片。
- 科学材料：原始论文 PDF、实际图表、数据文件；迁移或修整时另需真实起始 `.pptx`。
- 任务约束：听众、时长、最大页数、指定修整页、导出格式和 `output_contract`。

最接近的非触发请求是“只根据论文写汇报提纲”或“没有模板，自由设计一套 PPT”。这些请求不需要本 Skill 的模板继承与导出核验流水线。

## 依赖与实测版本

| 组件 | 要求 | 本地实测 |
|---|---|---|
| Python | 3.10+ | 3.12.14 |
| python-pptx | 1.0+ | 1.0.2 |
| Pillow | 10+ | 12.3.0 |
| PyMuPDF | 1.24+ | 1.26.7 |
| lxml | python-pptx 依赖 | 已使用 |
| NumPy | 可选；缺失时用 Pillow 计算像素差 | 已实测 NumPy 路径 |
| fontTools | 可选；用于 cmap 与 OS/2 嵌入授权读取 | 已实测 |
| jsonschema | 可选；用于 Draft 2020-12 全 Schema 校验 | 本机未安装，未宣称完成该项 |
| 渲染器 | 运行时 office-renderer；或 Windows PowerPoint；或 LibreOffice | PowerPoint 16.0 COM 已实测 |

不自动安装包，不修改全局字体，不访问凭证。运行时若版本不同，以 `environment/resources.yaml` 和实际 `--help` 为准。字体嵌入、SmartArt/OLE 完整编辑和浏览器导出必须由实际工具结果证明。

## 标准命令

以下 Bash 示例对应平台目录；本地使用时替换为实际路径。`SKILL_DIR` 指向加载后的 Skill 根目录。

```bash
export SKILL_DIR=/skills/weekly-skill
case_id="$(python -c 'import json; print(json.load(open("/input/case.json", encoding="utf-8"))["case_id"])')"
mkdir -p /app/work /app/output

python "$SKILL_DIR/scripts/extract_sources.py" \
  --case /input/case.json --task /input/task.md \
  --template /input/template.pptx \
  --source /input/paper.pdf --source /input/figure_1.png \
  --work /app/work --output /app/output --render-pdf

python "$SKILL_DIR/scripts/inspect_template.py" /input/template.pptx \
  --out /app/work/template_spec.json
```

Agent 此时必须阅读实际论文分页文本、页面图像、图表和起始 deck，按 Schema 写 `/app/work/deck_plan.json`。不得把上面的示例文件名当成固定输入；实际文件名来自 `case.json/task.md`。

migration 的每个 `migrate/keep` 页用 `source_page_index` 指向实际源页；未输出源页必须有 `source_page_removed` 记录。文本、备注、表格和图片与源不一致时，分别使用 `migration_text_adapted`、`migration_notes_adapted`、`migration_table_adapted`、`migration_figure_adapted`，但这些适配至少为 warning/partial。repair 会重新解析实际 source deck 的 layout，输出 `template_spec.json` 是源 deck spec，目标模板解析另存 `target_template_spec.json`。

```bash
python "$SKILL_DIR/generator_template.py" \
  --case /input/case.json --plan /app/work/deck_plan.json \
  --template /input/template.pptx --template-spec /app/work/template_spec.json \
  --work /app/work --output /app/output

python "$SKILL_DIR/render_deck.py" \
  --deck "/app/output/${case_id}.pptx" --output-dir /app/output \
  --method auto --basename "$case_id" --dpi 144
```

第二次构建只写独立工作目录；reference/candidate 不能相同，candidate 目录需保留到最终检查完成：

```bash
python "$SKILL_DIR/generator_template.py" \
  --case /input/case.json --plan /app/work/deck_plan.json \
  --template /input/template.pptx \
  --work /app/work/repro --output /app/work/repro_output
python "$SKILL_DIR/scripts/repro_check.py" \
  --reference-dir /app/output --candidate-dir /app/work/repro_output \
  --out /app/work/reproducibility.json

python "$SKILL_DIR/check_deck.py" \
  --deck "/app/output/${case_id}.pptx" --case /input/case.json \
  --plan /app/output/deck_plan.json \
  --template-spec /app/output/template_spec.json \
  --content-map /app/output/content_layout_map.json \
  --font-map /app/output/font_map.json \
  --evidence-map /app/output/evidence_map.json \
  --source-inventory /app/work/source_inventory.json \
  --render-manifest /app/output/render_manifest.json \
  --output-dir /app/output --repro-report /app/work/reproducibility.json
```

`generator_template.py` 在生成了可用 PPTX 但有缺图/溢出/替代警告时仍返回 0，并写 `build_manifest.status=partial`；无法读取模板、计划跨字段失败或版式歧义未解时返回非零。`check_deck.py` 在 `success/partial` 时返回 0，在无可用 PPTX 或严重 I/O 错误时返回非零。调用方必须读状态字段，不能只看进程退出码。

## 外部 office-renderer 的 manifest

若运行时工具已生成 PDF 和两组 PNG，可不调用内置渲染后端，但必须基于真实文件写 `/app/output/render_manifest.json`：

```json
{
  "backend": "office-renderer",
  "pptx": "/app/output/actual_case.pptx",
  "pptx_sha256": "<replace-with-current-pptx-sha256>",
  "pdf": "/app/output/actual_case.pdf",
  "pdf_sha256": "<replace-with-current-pdf-sha256>",
  "pdf_png_dir": "/app/output/pdf_png",
  "pdf_png_sha256": {"page_001.png": "<actual-page-hash>"},
  "pptx_png_dir": "/app/output/pptx_png",
  "pptx_png_sha256": {"page_001.png": "<actual-page-hash>"},
  "page_count": 6,
  "direct_pptx_render": true,
  "pptx_pdf_comparison_basis": "actual direct PPTX renderer versus actual exported PDF rasterization",
  "text_metrics": null,
  "text_metrics_sha256": null,
  "attempted_backends": ["office-renderer"],
  "errors": [],
  "status": "success",
  "overall_status": "success"
}
```

这是**字段示例**，不是可复制的检查结果；尖括号只是占位符，正式 manifest 必须是实际 64 位 SHA-256。`page_count` 从实际 PDF/PNG 核对，路径和文件哈希必须指向本次产物。没有直接 PPTX PNG 时设 `pptx_png_dir=null`、`direct_pptx_render=false`，状态只能为 `partial`；不可把 `pdf_png` 路径同时填进 `pptx_png_dir`。`text_metrics` 仅在渲染器真实提供文本边界时填实际 JSON 路径和哈希；否则两者为 null，逐页 `text_overflow_basis` 会保留估算/PDF 证据属性。缺少哈希或当前 PPTX/PDF/PNG/text metrics 与清单不一致会触发 `render_provenance_*`，必须重新导出。

## 模板准备规范

1. 每种主要页型使用真实 layout；标题、正文、图片和表格占位符的 idx 不冲突，名称稳定。
2. 主题明确 major/minor Latin、East Asian 字体与 accent 色；避免仅在某页直接设置而母版没有对应层级。
3. 页脚和页码在模板中的显示策略明确；不含示例论文文字、隐藏信息或失效链接。
4. 图片优先提供原始 SVG/EMF/高分辨率 PNG；PDF 内图需给页码/图号/区域。文件名不承担科学语义。
5. 模板可含示例页，生成器会删除示例 slide 但保留 master/layout/theme。POTX 若被工具链拒绝，先用实际 Office 工具转为 PPTX 并记录转换。
6. 同一输入环境应固定字体文件和渲染器版本；更换引擎时重新记录渲染基线，不沿用旧 diff 结论。

## 输出阅读顺序

1. `result.json`：状态、原始输出键、文件路径、限制、复现和实际指标。
2. `export_check.json`：逐页继承、溢出、缺图、字体替换、渲染 MAE/变化比例。
3. `content_layout_map.json`：每页真实 layout 与 placeholder/fallback。
4. `evidence_map.json`：页级主张到来源定位/短引文。
5. `template_spec.json`、`deck_plan.json`、`font_map.json`：独立复跑所需的结构、内容与样式输入。

`metrics.batch_consistency_pass_rate`、`placeholder_inheritance_rate`、`render_consistency_rate` 和 `manual_review_pages` 全部由逐页结果计算。它们用于同输入、同模板、同渲染环境下与基础 Agent 的公平比较，不是总分或科学质量分。

## 维护边界

- 修改 `inspect_template.py` 输出字段时，必须同步 `template_spec_schema.json`、生成器和检查器。
- 修改 `deck_plan` 字段时，必须同步 Schema、`validate_plan`、生成器和 `MINIMAL_EXAMPLE.md`。
- 修改渲染阈值需要记录跨样例依据并同步代码、Schema 描述和规则；不得针对单一正式案例调参。
- 保留失败证据。修复失败页时回退到最早可恢复阶段，不删除旧诊断或无限重试。
- 提交目录只含 UTF-8 文本；运行时 PPTX/PDF/PNG 不得打入 Skill ZIP。
