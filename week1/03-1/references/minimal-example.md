# 最小调用示例（非正式案例）

本例只验证 Skill 的输入、调用与输出接口。`source.txt` 是人为编写的两句说明文字，不是科研论文或平台固定案例；译文仅作格式示意，不代表正式案例答案、测评结果或成绩。

## 输入

`assets/minimal_example/` 包含：

- `source.txt`：两个英文源文单元。
- `glossary.example.csv`：四个示例术语。
- `translations.example.txt`：与稳定段号对应的示例译文。为符合 Skill 资源类型限制，示例以 `.txt` 保存，调用时复制为工作目录中的 `translations.jsonl`。
- `case.json`：仅用于演示动态输出契约检查。
- `annotations.json`：空结构标注与合并列表，演示不合并时保留原段号。
- `result.example.json`：标明 `MINIMAL EXAMPLE ONLY` 的示意结果。

## 调用

```bash
EXAMPLE=/skills/weekly-skill/assets/minimal_example
TEST_ROOT=$(mktemp -d /tmp/translation-minimal-example.XXXXXX)
mkdir -p "$TEST_ROOT/work" "$TEST_ROOT/output"

python3 /skills/weekly-skill/scripts/assemble_result.py \
  --case "$EXAMPLE/case.json" --output "$TEST_ROOT/output/result.json"

python3 /skills/weekly-skill/scripts/prepare_source.py \
  --input-dir "$EXAMPLE" \
  --source "$EXAMPLE/source.txt" \
  --work-dir "$TEST_ROOT/work"

python3 /skills/weekly-skill/scripts/build_segments.py \
  --units "$TEST_ROOT/work/source_units.json" \
  --annotations "$EXAMPLE/annotations.json" \
  --out "$TEST_ROOT/work/segments.json" \
  --plan "$TEST_ROOT/work/translation_plan.json"

cp "$EXAMPLE/glossary.example.csv" "$TEST_ROOT/work/glossary.csv"
cp "$EXAMPLE/translations.example.txt" "$TEST_ROOT/work/translations.jsonl"

python3 /skills/weekly-skill/scripts/check_translation.py \
  --units "$TEST_ROOT/work/segments.json" \
  --translations "$TEST_ROOT/work/translations.jsonl" \
  --glossary "$TEST_ROOT/work/glossary.csv" \
  --output-dir "$TEST_ROOT/output" \
  --report "$TEST_ROOT/work/translation_check.json"

python3 /skills/weekly-skill/scripts/assemble_result.py \
  --case "$EXAMPLE/case.json" \
  --values "$EXAMPLE/result.example.json" \
  --output "$TEST_ROOT/output/result.json"
python3 /skills/weekly-skill/scripts/check_result.py \
  --case "$EXAMPLE/case.json" \
  --result "$TEST_ROOT/output/result.json" \
  --translation-report "$TEST_ROOT/work/translation_check.json" \
  --output-dir "$TEST_ROOT/output" \
  --report "$TEST_ROOT/work/result_check.json"
```

本地示例使用 `mktemp` 创建独立 `/tmp` 目录，正式评测必须按题面使用 `/app/work` 与 `/app/output`，不要覆盖已有工作目录。

## 示意输出

`bilingual.md` 中的核心对照为：

```text
D001-S0001-U001
Source: The sensor retained 95% of its initial response after 10 cycles [1].
Translation: 该传感器在 10 次循环后仍保持了初始响应的 95% [1]。

D001-S0001-U002
Source: However, the response did not recover at 4 °C.
Translation: 然而，该响应在 4 °C 下并未恢复。
```

同时生成 `bilingual.json`、`glossary.csv`、持久化的 `validation_report.json` 和 `result_validation.json`。`result.example.json` 展示如何保留 `case_id`、原始契约字段、来源、状态、不确定性、变更记录、警告处置和实际产物路径。示例没有正式测试成绩，也不证明对真实科研文献的翻译质量。
