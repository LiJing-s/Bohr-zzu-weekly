# 最小合成示例（非正式案例）

此目录仅演示接口与完整使用流程，不是平台正式案例，不包含任何正式答案。

```bash
DEMO=/skills/weekly-skill/assets/minimal-demo
rm -rf /tmp/literature-translator-demo
python3 /skills/weekly-skill/scripts/inspect_input.py \
  --input "$DEMO/input" --work /tmp/literature-translator-demo/work \
  --output /tmp/literature-translator-demo/output
cp "$DEMO"/work/*.json /tmp/literature-translator-demo/work/
python3 /skills/weekly-skill/scripts/verify_and_assemble.py \
  --work /tmp/literature-translator-demo/work \
  --output /tmp/literature-translator-demo/output
python3 /skills/weekly-skill/scripts/check_result_contract.py \
  --case "$DEMO/input/case.json" \
  --result /tmp/literature-translator-demo/output/result.json --check-files
```

预期示例结果：`status=success`，2 个原文段由 1 个合并译文单元覆盖，`source_ids=["demo-p1-s0", "demo-p1-s1"]`，六项交付文件均存在。若修改译文、源文或段号，核验状态应按实际情况变为 `partial`，不得通过删段或改源文消除警告。
