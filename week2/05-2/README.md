# Graphical Abstract Skill — 制作可编辑的科研图形摘要

玻尔科学空间 AI 产品线上挑战赛·郑州大学分站赛参赛作品，赛题：[Creating Editable Graphical Abstracts](https://play.bohrium.com/challenge/graphical-abstract-7030fff2)（Challenge ID `graphical-abstract-7030fff2`）。

把论文、实验记录或数据表变成一页**分层、可编辑、可追溯**的图形摘要（研究问题 → 方法路线 → 核心结果 → 结论），输出可编辑 SVG、300 dpi PNG、矢量 PDF，以及元素级来源映射和导出检查记录。

## 安装与依赖

- Python 3.9+（仅标准库即可生成 SVG）
- 导出 PNG/PDF：`pip install -r requirements.txt`（cairosvg）；没有时自动尝试 `rsvg-convert`，再没有则只输出 SVG 并如实标记
- 字体：Linux 下用 `fc-match` 探测，优先 Noto Sans CJK SC / Noto Sans / DejaVu Sans

安装到 Agent（例如 Claude Code / DeepSeek Harness）：

```bash
cp -r <本目录> ~/.claude/skills/graphical-abstract      # 或平台指定的 /skills/weekly-skill
```

## 使用

```bash
SKILL=$(pwd)
# 1. 读取 /input/case.json 与 task.md，抽取材料，写 /app/work/spec.json（参考 templates/spec_template_*.json）
# 2. 校验规格与来源
python3 $SKILL/scripts/ga_validate.py --spec /app/work/spec.json --materials-dir /input/materials
# 3. 渲染 + 导出 + 检查（一步完成）
python3 $SKILL/scripts/ga_run_case.py --input-dir /input --spec /app/work/spec.json --out /app/output
```

输出目录 `/app/output/<case_id>/`：

| 文件 | 说明 |
|-|-|
| `graphical_abstract.svg` | 可编辑源文件：`layer_title / layer_panels(panel_*, el_*) / layer_footer`，文字为 `<text>` |
| `graphical_abstract.png` | 300 dpi 预览 |
| `graphical_abstract.pdf` | 矢量导出 |
| `provenance.json` | 元素 → 来源（文件、定位、逐字引文、证据状态） |
| `checks.json` | 来源可追溯、阶段覆盖、字体、调色板、文字自适应、边界、导出检查 |
| `result.json` | 结构化结果，保留原始 `output_contract` 字段 |

完整流程见 `SKILL.md`，方法见 `docs/METHOD.md`，规格字段见 `docs/SPEC_SCHEMA.md`，异常处理见 `docs/EXCEPTIONS.md`，自查见 `docs/SELF_CHECK.md`。

## 最小示例

`examples/minimal/` 是一个**合成数据**示例（不是正式案例、不是预制答案）：

```bash
python3 scripts/ga_run_case.py --input-dir examples/minimal/input \
  --spec examples/minimal/input/spec.json --out /tmp/ga-example
```

示例输出见 `examples/minimal/output/EXAMPLE-synthetic-case/`（图中标注 SYNTHETIC EXAMPLE）。

## 设计要点

- 规格驱动：Agent 先写 `figure_spec.json`（每个元素带来源引文），脚本确定性渲染；同规格 → 同版式。
- 可追溯：校验器把引文对照材料原文、把数值对照引文，不一致直接 FAIL。
- 可编辑：分层 SVG，元素组上带 `data-source-file` / `data-locator`，便于在编辑器中按来源筛选。
- 可访问：Okabe-Ito 色盲安全调色板，箭头语义（促进/抑制/结合/推断）固定。

## 限制

支持实体/关系示意图、机制图、流程图、柱状/分组柱状结果图；不支持 3-D、地图、显微图拼接。文字自适应基于近似字宽。科学判断由阅读者/评审完成。

## 维护

- 版本 1.0.0；问题与改进请记录在 `docs/SELF_CHECK.md` 的复现步骤旁。
- 许可：MIT（代码与模板）；示例数据为合成数据。
