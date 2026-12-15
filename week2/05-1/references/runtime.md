# 运行环境、导出与 result 契约

## 工具探测

`environment/resources.yaml` 列出组织方可能提供的工具，但名称出现不代表命令可执行。用 `--help`、`--version` 或小输入探测实际入口，并记录版本。核心生成、比较和审计脚本只需要 Python 3.10+ 标准库，不自动联网或安装依赖。

PDF 可选路径：环境工具 → `pdftotext`/`pdftoppm` → 可用的 Python PDF 库。SVG 导出优先 CairoSVG/Inkscape/librsvg，随后 Chromium/Edge headless，再尝试 LibreOffice 真实 PDF；PDF 成功但 PNG 失败时可用 `pdftoppm` 按 SVG 目标像素回退。字体检查优先使用 `pdffonts`，缺失时回退到有界 PDF 对象检查，分别核验 Type 3 `CharProcs` 嵌入字形和常规 `FontFile` 对象；无法解析时不得宣称通过。只有实际生成并检查目标文件后才记录成功。

## 导出失败

每次失败保留命令、后端、返回码和短错误到 `export_check.json`。依次尝试：

1. scientific-python：CairoSVG、Inkscape 或 librsvg；
2. browser-automation：Chromium/Chrome/Edge；
3. LibreOffice + Poppler：LibreOffice 实际生成 PDF 后由 `pdftoppm` 生成 PNG；
4. latex-compiler：仅当现有 LaTeX 工作流确实能导入并渲染该 SVG/PDF 时，不把 LaTeX 安装成功当作图稿导出成功。

所有路径失败时保留可编辑 SVG、spec 和 source map，`result.status=partial` 或 `failed`，在 uncertainty 写清缺少哪种预览。不得创建空文件冒充导出。

## result.json 合并规则

`case.json` 的 `output_contract` 可能包含任意原始字段。结果必须同时包含：

- `case_id`；
- `status`: `success` / `partial` / `failed`；
- `output_contract`: 原始对象逐字保留；
- 原始 `output_contract` 的**每一个字段名**作为顶层字段，其值由 `contract_values.json` 提供实际路径、数组或对象；
- `artifacts`: `source`、`render_png`、`render_pdf`；
- `spec`、`source_map`、`export_check`、`self_check`、`reproducibility`；
- `self_check.six_elements` 和实际 `efficiency`（生成、返工、重画、导出计数）；
- `sources`、`uncertainty`、`change_log`、`generator_version`。

不要丢弃或改名契约字段，也不要仅写一个“required”数组代替实际值。若字段确实无法完成，用 `null`、状态 partial 和不确定性说明；`--allow-partial` 允许这种情况，但不允许把 null 宣称为成功。

`contract_values.json` 示例（键名仅示例，实际以 case.json 为准）：

```json
{
  "editable_source": "/app/output/example.svg",
  "preview_png": "/app/output/example.png",
  "preview_pdf": "/app/output/example.pdf"
}
```

合并：

```bash
python "$SKILL_DIR/scripts/finalize_result.py" \
  --case /input/case.json --output-dir /app/output \
  --contract-values /app/work/contract_values.json \
  --source "/app/output/{case_id}.svg" \
  --png "/app/output/{case_id}.png" --pdf "/app/output/{case_id}.pdf" \
  --efficiency /app/work/efficiency.json
```

## 状态判定

- `success`：全部原始契约字段有实际值，最终源文件和要求的预览存在，审计无 fail，图例与六要素通过，双跑与效率证据齐全，科学缺值没有使主结论失去依据。
- `partial`：有可用工件但缺预览、契约字段、完整来源或存在影响科学判断的未决项。
- `failed`：无法读取关键材料或没有可交付工件。

自动脚本只能验证结构与文件，不能证明科学正确。科学不确定性始终单列，不被 `self_check.pass` 覆盖。

## 维护与版本

Skill 创作版本为 `2.0.0`，规格支持 `1.0.0`（旧规格兼容）和 `1.1.0`（强制数字/单位 verbatim），生成器版本由脚本常量写入。修改视觉规则时同步更新 `palette.md`、`visual_grammar.md`、生成器与审计器；修改接口时同步更新所有相关 Schema、使用说明与最小示例。不得在没有重新运行小样和失败样例时声称验证通过。
