# 使用与方法说明

## 1. 适用场景与条件

把论文、研究材料或起始演示稿整理成**套用指定模板、在模板版心内排布**的学术汇报，产出可编辑 `.pptx`、导出 PDF/PNG、页级证据映射、页级核对单。适用条件：有真实 `.pptx` 模板（含母版与版式）；材料能定位到章节、图表或页码；产物需可编辑、可逐页核对。不适用：母版设计、非 pptx 输出、需要预制答案的场景。

## 2. 安装

```bash
pip install -r requirements.txt                         # python-pptx>=1.0（含 Pillow）
sudo apt-get install -y libreoffice poppler-utils fontconfig   # 若环境尚未提供
python3 -c "import pptx"; which fc-match soffice pdftoppm pdftotext pdffonts pdfimages
```

## 3. 调用

```bash
# 一步完成：计划自检 → 模板契约 → 构建 → 独立核对 → 导出核对 → result.json
python3 scripts/run_pipeline.py \
  --case /input/case.json --template TEMPLATE.pptx \
  --plan work/deck_plan.json --figures <图片目录> \
  --work-dir work --out-dir output
```

退出码 0 = success，1 = partial，2 = failed。分步命令：

```bash
python3 scripts/plan_check.py --plan work/deck_plan.json --figures <图片目录>
python3 scripts/template_contract.py --template TEMPLATE.pptx --out work/template_contract.json
python3 scripts/build_deck.py --plan work/deck_plan.json --template TEMPLATE.pptx --contract work/template_contract.json --out output/deck.pptx --report work/build_report.json --figures <图片目录>
python3 scripts/verify_deck.py --pptx output/deck.pptx --contract work/template_contract.json --plan work/deck_plan.json --report work/verify_report.json --checklist output/checklist.md --build-report work/build_report.json
python3 scripts/render_check.py --pptx output/deck.pptx --out-dir output/render --report work/render_report.json --contract work/template_contract.json
python3 scripts/make_result.py --case /input/case.json --plan work/deck_plan.json --contract work/template_contract.json --build-report work/build_report.json --verify-report work/verify_report.json --render-report work/render_report.json --out-dir output --status success
```

## 4. 输入

| 输入 | 说明 |
|-|-|
| `case.json` | 案例文件；读取 `case_id` 与输出契约（`output_contract`，字段名以案例为准），保证 `result.json` 覆盖契约字段 |
| `TEMPLATE.pptx` | 目标模板；原有幻灯片被移除，只保留母版与版式 |
| `deck_plan.json` | 页级计划，见 `references/deck_plan_schema.md` |
| 图片目录 | `--figures` 指定基目录，计划中用相对路径 |

## 5. 输出（`--out-dir`）

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 可编辑演示稿；每页来自模板版式，备注含讲稿 |
| `checklist.md` | 页级核对单：版式、标题继承、字号、正文是否放得下、图片比例/等高/图注、证据、页码、问题 |
| `render/deck.pdf`、`render/page-N.png`、`render/page-N.txt` | 导出件与逐页文本 |
| `result.json` | `case_id`、`status`、`status_notes`、输出路径、`template_application`（主题字体/颜色、构建摘要、核对摘要与问题）、`page_evidence_mapping`（每页主张、来源、版式、继承、字号、图片、偏差）、`rendering_check`、`uncertainty`、`change_records`，以及契约要求的其它字段 |
| `work/`（`--work-dir`） | `plan_check.json`、`template_contract.json`、`build_report.json`（含每页形状登记表）、`verify_report.json`、`render_report.json`、`pipeline_log.json` |

## 6. 关键方法

1. **模板契约**：从模板读出版式、占位符几何、继承字号、主题字体与颜色、文字区/图片区与 12 栏网格，作为构建与核对共同的事实依据。
2. **实测字号阶梯**：阶梯从占位符继承字号派生；放不放得下用主题字体的实际度量（fontconfig + Pillow）判定，而非字符宽度估算。
3. **续页而非缩小**：最小字号仍放不下时整条要点移到续页；不删减事实。
4. **网格图片行**：多图同行等高、各自等比、图注对齐栏左缘并带来源；图文同页先文字后图，剩余不足 1.8 in 时图另起一页。
5. **独立核对器**：构建后从 pptx、契约、计划重新推导检查（继承、字号、几何、比例、图注、证据、页码），生成可复跑的页级核对单。

## 7. 自查方法

- `output/checklist.md` 问题列应全为 0；`result.json.template_application.layout_checks.ok = true`。
- `result.json.template_application.build_summary`：`slides_fallback_layout = 0`，`slides_with_inherited_title = slides_out`，`metrics_source = measured`。
- `result.json.rendering_check.ok = true`，`font_check` 无 `substituted`。
- `_contract_fields_filled_with_null` 为空。
- 作者提交前：`python3 scripts/verify_submission.py --dir <提交目录>`。

## 8. 限制

- 文字度量依赖 fontconfig 能解析主题字体；解析不到时回退估算并在 `metrics.source` 标明，最终以渲染核对为准。
- 只处理 python-pptx 支持的图片格式；SVG/EPS 需先转 PNG。
- 表格以新建形状插入（模板通常没有表格占位符），字体格式继承表格默认样式。
- 依赖 LibreOffice 导出；PowerPoint 与 LibreOffice 渲染可能有细微差别，`render_report.json` 记录字体替换。
- 不做母版设计，不生成模板。

## 9. 失败处理

见 `references/exceptions.md`。状态：`success` / `partial`（材料缺失、无法判断、图片缺失、字体替换、核对问题）/ `failed`（无可用 pptx）。`status_notes` 分别写明三类原因。

## 10. 维护

- 版本 1.0.0；依赖见 `requirements.txt`。
- 修改规则时同步更新 `references/layout_rules.md` 与 `SKILL.md`，并运行 `examples/` 与 `scripts/baseline_compare.py` 复核。
- 作者：（填写姓名/单位）；许可证：（填写，如 MIT）。
