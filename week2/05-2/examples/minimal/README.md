# 最小调用示例（合成数据，仅示意接口）

本目录不是正式测试案例，也不是预制答案。`input/materials/notes.md` 中的研究内容和数值均为**合成的示例数据**，仅用于演示从材料到图形摘要的完整接口。

## 输入

- `input/case.json`：案例 id、任务说明、`output_contract`
- `input/task.md`：给 Agent 的任务文本
- `input/materials/notes.md`：合成实验记录
- `input/spec.json`：按 `docs/SPEC_SCHEMA.md` 抽取出的规格（示例）

## 运行

```bash
python3 scripts/ga_run_case.py --input-dir examples/minimal/input \
  --spec examples/minimal/input/spec.json --out /tmp/ga-example
```

## 示意输出（标明为示例）

`output/EXAMPLE-synthetic-case/` 下包含 `graphical_abstract.svg`、`provenance.json`、`checks.json`、`result.json`。运行上面的命令会在同一目录重新生成 `graphical_abstract.png/.pdf`（为保持 Skill 包为纯文本资源，二进制导出件未随包提交）。图中页脚标注 "SYNTHETIC EXAMPLE"。
