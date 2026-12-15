# Graphical Abstract Skill — 证据驱动的可编辑科研图形摘要

玻尔科学空间 AI 产品线上挑战赛·郑州大学分站赛参赛作品，赛题：[Creating Editable Graphical Abstracts](https://play.bohrium.com/challenge/graphical-abstract-7030fff2)（Challenge ID `graphical-abstract-7030fff2`）。

把论文、实验记录或数据表变成一页**可追溯、可复现、可编辑**的图形摘要（研究问题 → 方法路线 → 核心结果 → 结论）。流程：材料 → 候选证据句 → 审核后的 `claims.jsonl`（每条带逐字引文与定位）→ `blueprint.json`（条目按证据 id 引用）→ 分层 SVG + 300 dpi PNG + 矢量 PDF + `provenance.json` / `checks.json` / `result.json`。校验器会把引文对照原文、把数值对照引文，不一致直接 FAIL。

## 安装与依赖

- Python 3.9+；导出 PNG/PDF：`pip install -r requirements.txt`（cairosvg），没有时自动尝试 `rsvg-convert`，再没有则只输出 SVG 并标记 `partial`
- 文字度量：PIL 读取 `fc-match` 找到的字体文件（Linux 下 Noto Sans CJK SC / DejaVu Sans 等）
- 可选：`pip install python-pptx` 启用 PPTX 伴侣导出
- 安装到 Agent：把本目录放到技能目录（如 `~/.claude/skills/graphical-abstract` 或平台指定的 `/skills/weekly-skill`）

## 使用

```bash
SKILL=$(pwd)
python3 $SKILL/scripts/ga_extract.py --materials-dir /input/materials --out /app/work   # 1. 候选证据
# 2. Agent 审核 → /app/work/claims.jsonl
python3 $SKILL/scripts/ga_scaffold.py --claims /app/work/claims.jsonl --out /app/work --case-id <case_id>   # 3. 蓝图草稿 → Agent 修改为 blueprint.json
python3 $SKILL/scripts/ga_verify.py --claims /app/work/claims.jsonl --blueprint /app/work/blueprint.json --materials-dir /input/materials   # 4. 校验
python3 $SKILL/scripts/ga_run.py --input-dir /input --work /app/work --out /app/output     # 5. 合成 + 导出
```

输出 `/app/output/<case_id>/`：`graphical_abstract.svg`（可编辑，`panel_*` / `item_*` 分组带 `data-claim` 与内嵌 `<desc>` 来源）、`.png`、`.pdf`、`.pptx`（可选伴侣文件）、`provenance.json`、`checks.json`、`result.json`（保留原始 `output_contract`）。

完整流程见 `SKILL.md`；方法见 `docs/METHOD.md`；字段见 `docs/CLAIMS_AND_BLUEPRINT.md`；异常处理见 `docs/EXCEPTIONS.md`；自查见 `docs/SELF_CHECK.md`。

## 最小示例（合成数据）

```bash
python3 scripts/ga_run.py --input-dir examples/minimal/input --work examples/minimal/input --out /tmp/ga-example
```

`examples/minimal/` 的研究内容与数值均为合成示例数据，仅演示接口；输出图中标注 SYNTHETIC EXAMPLE。为保持 Skill 包为纯文本，二进制导出件未随包提交，运行上面的命令即可生成。

## 设计要点（1.1）

- 蓝图草稿自动生成：`ga_scaffold.py` 按证据类别排布，Agent 只修改不手写坐标。
- 可编辑文件自带来源：SVG 每个条目内嵌 `<desc>` 引文，另有隐藏 `layer_sources`。
- 更多自动检查：图例覆盖系列、条目重叠、PNG 墨迹占比、PPTX 导出。


- 证据优先：条目必须引用证据，证据必须带逐字引文；没有来源的东西上不了图。
- 真实字体度量：用实际字体文件计算宽度，换行与缩字可靠，并记录每次缩字。
- 确定性合成：比例坐标、无随机、无时间戳；同输入同输出（SHA-256 一致）。
- 可访问：Okabe-Ito 色盲安全调色板；箭头语义固定（促进 / 抑制 / 结合 / 假设）。

## 限制

支持实体/关系示意图、机制图、流程图、柱状结果图；不支持 3-D、地图、显微图拼接。文字度量依赖本机字体。科学判断由阅读者/评审完成。

## 维护

版本 1.1.0。MIT 许可（代码与模板）；示例数据为合成数据。
