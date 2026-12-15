# 最小调用示例

以下仅演示命令接口，**不是测试案例、正式输出或完成证明**。实际运行时必须先读 `/input/case.json`、`/input/task.md`，并基于原材料创建页级计划。

```bash
export SKILL_ROOT=/skills/weekly-skill
mkdir -p /app/work /app/output

# 1. 解析真实输入与模板
python3 "$SKILL_ROOT/scripts/pptx_adapter.py" \
  --work /app/work --output /app/output prepare \
  --case /input/case.json --task /input/task.md

# 2. Agent 阅读源材料、template_spec 和 deck-plan 规范后，写：
#    /app/work/deck_plan.json（不得使用本示例替代真实内容）

# 3. 真实继承模板并生成可编辑 PPTX
python3 "$SKILL_ROOT/scripts/pptx_adapter.py" \
  --work /app/work --output /app/output build

# 4. 导出 PDF 与逐页 PNG，运行自动检查
python3 "$SKILL_ROOT/scripts/pptx_adapter.py" \
  --work /app/work --output /app/output export

# 5. 实际逐页检查后写 /app/work/visual_review.json，再最终化
python3 "$SKILL_ROOT/scripts/pptx_adapter.py" \
  --work /app/work --output /app/output finalize
```

**示例输出（仅文件名结构）**：`/app/output/example-case.pptx`、`/app/output/example-case.pdf`、`/app/output/pages/example-case-001.png`、`/app/output/result.json`。这些文件只有经实际生成和逐页检查后才可宣称存在或完成。
