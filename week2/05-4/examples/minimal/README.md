# 最小调用示例（合成数据，仅示意接口）

本目录不是正式测试案例，也不是预制答案。`input/materials/notes.md` 中的研究内容与数值均为**合成示例数据**。

## 输入

- `input/case.json`：案例 id、任务说明、`output_contract`
- `input/task.md`：给 Agent 的任务文本
- `input/materials/notes.md`：合成实验记录
- `input/claims.jsonl`：审核后的证据（9 条，均带逐字引文）
- `input/blueprint.json`：蓝图（2×2 面板，条目按证据 id 引用，比例坐标）

## 运行

```bash
python3 scripts/ga_extract.py --materials-dir examples/minimal/input/materials --out /tmp/ga-work   # 可选：重新生成候选证据草稿
python3 scripts/ga_scaffold.py --claims examples/minimal/input/claims.jsonl --out /tmp/ga-work --case-id EXAMPLE-annealing   # 可选：自动蓝图草稿
python3 scripts/ga_run.py --input-dir examples/minimal/input --work examples/minimal/input --out /tmp/ga-example
```

## 示意输出（标明为示例）

`output/EXAMPLE-annealing/` 下为 `graphical_abstract.svg`、`provenance.json`、`checks.json`、`result.json`；运行上面的命令会在同一目录生成 `graphical_abstract.png/.pdf/.pptx`（二进制导出件未随包提交）。图中页脚标注 SYNTHETIC EXAMPLE。
