# 交付前自查清单

## 每次运行（Agent 在 /app/output 中交付前）

- [ ] `blueprint.case_id` 与 `case.json` 的案例 id 一致。
- [ ] `ga_verify.py` 无 FAIL；WARN（未审核候选、未使用证据）已处理或写入 `uncertainty`。
- [ ] `graphical_abstract.svg` 存在，含 `layer_panels`、四个 `panel_*`、每个条目的 `item_*`（带 `data-claim`），文字为 `<text>`。
- [ ] `graphical_abstract.png`、`graphical_abstract.pdf` 已导出；否则 `status` 为 `partial` 且 `export` 说明原因。
- [ ] `checks.json` 中 `encoding:legend_covers_series:*` 为 pass、`layout:overlap` 无 warn、`export:png_ink` 在 2%–80%。
- [ ] 若安装了 python-pptx：`graphical_abstract.pptx` 已生成，并在 PowerPoint 或 LibreOffice 中打开核对一次。
- [ ] 目视检查 PNG：阅读顺序 问题→方法→结果→结论；实体与箭头方向与原文一致；图例颜色与数据对应；无文字溢出、无空洞面板。
- [ ] `provenance.json` 中每个条目都有 `file`、`locator`、`quote`。
- [ ] `result.json` 含 `case_id`、`status`、`outputs`、`export`、`sources`、`uncertainty`、`change_log`，以及 `case.json` 的全部 `output_contract` 字段。
- [ ] 没有编造的数值、来源、平台评分或软件状态。

## Skill 包（提交前）

- [ ] `SKILL.md` frontmatter 能被 YAML 解析器实际解析（`python3 -c "import yaml,re;t=open('SKILL.md').read();print(yaml.safe_load(re.match(r'^---\n(.*?)\n---',t,re.S).group(1))['name'])"`）。
- [ ] 资源全部为 UTF-8 文本，≤ 50 个文件，单个 ≤ 500 KB，总计 ≤ 2 MB，无符号链接，无二进制。
- [ ] `scripts/*.py` 在仅 Python 3.9+（可选 cairosvg、PIL）下可运行；`examples/minimal` 可按 README 复现。
- [ ] 示例输出标注 SYNTHETIC EXAMPLE；没有预制答案、隐藏测试或白板。
- [ ] `GITHUB_URL.txt` 在提交目录根路径：第一行公开链接（未提供时为 `__GITHUB_URL__`），第二行可选相对路径。
- [ ] zip 内不含 `.git`、`__pycache__`、`node_modules`、`.DS_Store`、`__MACOSX`。

## 正向与反向用例（实际运行并记录输出）

```bash
S=$(pwd)
# 正向
python3 $S/scripts/ga_run.py --input-dir $S/examples/minimal/input --work $S/examples/minimal/input --out /tmp/ga-pos
# 反向 1：引文不在原文  → 期望 FAIL quote:not_in_material
# 反向 2：数值不在引文  → 期望 FAIL value:not_in_quote
# 反向 3：蓝图引用不存在的证据 → 期望 FAIL blueprint:unknown_claim
# 反向 4：可绘制条目无证据 → 期望 FAIL blueprint:no_claim
# 反向 5：删除图例 → 期望 verify WARN encoding:legend_covers_series，compose FAIL
python3 $S/scripts/ga_verify.py --claims /tmp/neg.jsonl --blueprint $S/examples/minimal/input/blueprint.json --materials-dir $S/examples/minimal/input/materials
# 可复现性：两次构建 SVG 的 SHA-256 应相同
python3 $S/scripts/ga_compose.py --blueprint $S/examples/minimal/input/blueprint.json --claims $S/examples/minimal/input/claims.jsonl --out /tmp/run1
python3 $S/scripts/ga_compose.py --blueprint $S/examples/minimal/input/blueprint.json --claims $S/examples/minimal/input/claims.jsonl --out /tmp/run2
sha256sum /tmp/run1/*/graphical_abstract.svg /tmp/run2/*/graphical_abstract.svg
```
