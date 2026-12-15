# 交付前自查清单

## 每次运行（Agent 在 /app/output 中交付前）

- [ ] `spec.case_id` 与 `case.json` 的案例 id 一致。
- [ ] `ga_validate.py` 无 FAIL；WARN 已写入 `result.json.uncertainty`。
- [ ] `graphical_abstract.svg` 存在，包含 `layer_panels`、四个 `panel_*` 组、每个元素的 `el_*` 组，文字为 `<text>`。
- [ ] `graphical_abstract.png`、`graphical_abstract.pdf` 已导出；若没有，`status` 为 `partial` 且 `export` 字段说明了原因。
- [ ] 目视检查 PNG：阅读顺序 问题→方法→结果→结论；实体名称与原文一致；箭头方向与原文一致；图例颜色与数据一致；无文字溢出、无空洞面板。
- [ ] `provenance.json` 中每个实体/关系/数值都有 `source_file`、`locator`、`quote`。
- [ ] `result.json` 含 `case_id`、`status`、`outputs`、`export`、`sources`、`uncertainty`、`change_log`，以及 `case.json` 中的全部 `output_contract` 字段。
- [ ] 没有编造的数值、来源、平台评分或软件状态。

## Skill 包（提交前）

- [ ] `SKILL.md` 有 `name`、`description` frontmatter；`description` 包含触发词。
- [ ] 资源全部为 UTF-8 文本，≤ 50 个文件，单个 ≤ 500 KB，总计 ≤ 2 MB，无符号链接。
- [ ] `scripts/*.py` 在干净环境（仅 Python 3.9+，可选 cairosvg）可运行；`examples/minimal` 可按 README 复现。
- [ ] 示例输出明确标注"SYNTHETIC EXAMPLE"，没有冒充正式案例结果；没有预制答案、隐藏测试或白板。
- [ ] `GITHUB_URL.txt` 位于提交目录根路径：第一行为公开链接（未提供时为 `__GITHUB_URL__` 占位），第二行可选相对路径。
- [ ] zip 内不含 `.git`、`__pycache__`、`node_modules`、`.DS_Store`、`__MACOSX`。

## 可复现性验证

```bash
python3 scripts/ga_build.py --spec examples/minimal/input/spec.json --out /tmp/run1 --case-json examples/minimal/input/case.json
python3 scripts/ga_build.py --spec examples/minimal/input/spec.json --out /tmp/run2 --case-json examples/minimal/input/case.json
sha256sum /tmp/run1/*/graphical_abstract.svg /tmp/run2/*/graphical_abstract.svg   # 两个哈希应相同
```
