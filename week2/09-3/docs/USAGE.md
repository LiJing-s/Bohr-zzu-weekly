# 使用与方法说明

## 1. 适用场景

把论文、研究材料或一份起始演示稿整理成**套用指定模板**的学术汇报，得到可编辑的 `.pptx`、导出的 PDF/PNG、页级证据映射和可复核的运行记录。适用条件：

- 有一个真实的 `.pptx` 模板（含母版与版式）；或在模板上改编的起始稿；
- 材料能定位到章节、图表或页码；
- 需要产物可继续编辑、可逐页核对。

不适用：纯视觉设计（自定义母版）、非 pptx 输出、需要预制答案的场景。

## 2. 安装

```bash
pip install -r requirements.txt        # python-pptx>=1.0
sudo apt-get install -y libreoffice poppler-utils   # 若环境尚未提供
python3 scripts/verify_submission.py --dir .         # 可选：提交包格式自查
```

运行时先探测：`python3 -c "import pptx"; which soffice pdftoppm pdftotext pdffonts pdfimages`。

## 3. 调用步骤

```bash
# 1) 探查模板
python3 scripts/inspect_template.py --template TEMPLATE.pptx --out work/template_report.json

# 2) 按 references/deck_plan_schema.md 写 work/deck_plan.json（由 Agent 或人工完成）

# 3) 构建 + 导出 + 核对 + 组装结果（一步完成）
python3 scripts/run_pipeline.py \
  --case /input/case.json --template TEMPLATE.pptx \
  --plan work/deck_plan.json --figures <图片目录> \
  --work-dir work --out-dir output --status success
```

分步等价命令见 `SKILL.md` 的"文件"表；`--status` 取 `success|partial|failed`，部分完成时用 `--notes` 说明缺失项。

## 4. 输入

| 输入 | 说明 |
|-|-|
| `case.json` | 案例文件；`make_result.py` 从中读取 `case_id` 与输出契约（`output_contract`，字段名以案例为准），保证 `result.json` 覆盖契约字段 |
| `TEMPLATE.pptx` | 目标模板；原有幻灯片会被移除，只保留母版与版式 |
| `deck_plan.json` | 页级计划，字段见 `references/deck_plan_schema.md` |
| 图片目录 | `--figures` 指定基目录，plan 中用相对路径 |

## 5. 输出（`--out-dir`）

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 可编辑演示稿；每页来自模板版式，备注含讲稿 |
| `render/deck.pdf` | LibreOffice 导出的 PDF |
| `render/page-N.png` | 每页 PNG 预览 |
| `render/page-N.txt` | 每页 PDF 文本，用于核对 |
| `result.json` | `case_id`、`status`、输出路径、`template_application`（主题字体/颜色、版式选择、占位符继承、偏差）、`page_evidence_mapping`（每页主张、来源、图号）、`rendering_check`（页数、标题文字、图片数、字体检查）、`uncertainty`、`change_records`，以及契约要求的其它字段 |
| `work/*.json` | `template_report`、`build_report`、`render_report`、`pipeline_log`，供复跑核对 |

## 6. 关键方法

1. **模板套用**：先探查模板的母版—版式—占位符结构，再按 `kind` 把内容写入版式占位符；不在占位符上覆盖主题字体与颜色，`placeholders_filled[].inherited` 记录是否真实继承。
2. **字号阶梯与续页**：正文 20→12 pt、标题 32→18 pt；放不下时整条要点移到"（续）"页，不缩到不可读、不删事实。
3. **图表等比适配**：按容器宽高比决定以宽或高为基准，居中，图注带来源。
4. **批量一致性**：同一 `kind` 同一版式，页码与图注统一，模板旧页全部移除。
5. **导出核对**：PDF 页数、标题文字、图片数、字体替换四项逐页检查并写入结果。

## 7. 自查方法

- `build_report.json` → `summary`：`slides_fallback_layout` 应为 0，`slides_with_inherited_title` 应等于总页数，`deviations_total` 应能逐条解释。
- `render_report.json` → `issues` 为空，`font_check` 无 `substituted`。
- `result.json` → `status` 与实际一致，`_contract_fields_filled_with_null` 为空。
- 用 `verify_submission.py --dir <提交目录>` 检查提交包格式。

## 8. 限制

- 文字高度为估算（CJK 1 em、其他 0.55 em），最终以渲染核对为准；极端字体可能需手动调整 plan。
- 只处理 python-pptx 支持的图片格式；矢量图（SVG/EPS）需先转 PNG。
- 表格以新建形状插入（模板通常没有表格占位符），字体格式继承表格默认样式。
- 依赖 LibreOffice 导出；PowerPoint 与 LibreOffice 渲染可能有细微差别，`render_report.json` 记录字体替换情况。
- 不生成模板本身，不做母版设计。

## 9. 失败处理

见 `references/exceptions.md`；原则是保留已有产物、如实写 `partial|failed`，并在 `status_notes` 分别说明材料缺失、无法判断与运行失败。

## 10. 维护

- 版本：1.0.0；依赖版本见 `requirements.txt`。
- 修改规则时同步更新 `references/layout_rules.md` 与 `SKILL.md`，并运行 `examples/` 复核。
- 作者：（填写姓名/单位）；许可证：（填写，如 MIT）。
