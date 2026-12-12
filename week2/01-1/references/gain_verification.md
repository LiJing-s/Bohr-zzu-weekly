# 基础 Agent 与 Skill 的公平增益验证

本协议用于测量“同一任务中加载 Skill 是否带来增益”，不把 Skill 自身的合成自检当作对照证据。比较分数是机检一致性分数，不是平台成绩，也不替代科学审阅。

## 对照条件

- 基础版与技能版使用同一来源文件、同一任务文本、同一模型与推理预算。
- 固定画布、像素宽度、导出格式、字体和输出契约；不得给任一方额外人工修图。
- 各自至少重复三次，保留每次原始 SVG、PNG/PDF、result.json、日志和文件哈希；报告中位数与离散程度，不只选最好一次。
- 比较使用 `compare_outputs.py`，两侧传入同一 `--source`，图表任务还传入同一 `--data`。
- 科学正确性与视觉质量另由不了解输出归属的审阅者评价；机检分数较高不证明科学内容正确。

## 命令

```bash
python3 "$SKILL_DIR/scripts/compare_outputs.py" \
  --baseline-svg "/path/to/baseline/figure.svg" \
  --candidate-svg "/path/to/skill/figure.svg" \
  --source "/path/to/shared/relation_spec.json" \
  --baseline-result "/path/to/baseline/result.json" \
  --candidate-result "/path/to/skill/result.json" \
  --baseline-output-root "/path/to/baseline" \
  --candidate-output-root "/path/to/skill" \
  --baseline-efficiency "/path/to/baseline/efficiency.json" \
  --candidate-efficiency "/path/to/skill/efficiency.json" \
  --report "/path/to/comparison.json"
```

图表任务增加 `--data "/path/to/shared/data.csv"`。`--require-improvement` 在技能版总分未提高时返回 2，适合做回归门禁。

## 分数构成（100 分）

- 来源一致性 50：按来源应检查的节点、关系、分组、数据系列、数据点、误差棒和显著性等计算通过比例。
- SVG 可编辑性 20：有可编辑文本 10、ID 唯一 5、无嵌入位图 5。
- 声明交付物 20：result.json 声明 SVG 10、存在 PNG 5、存在 PDF 5。
- 哈希可复现性 10：声明产物中路径有效且 SHA-256 与文件一致的比例。

该分数只衡量可自动检查的交付属性。没有 result.json 时，交付与哈希维度为 0；因此比较双方应提供同一契约下的 result.json。

## 效率指标

可选 `efficiency.json` 记录 `elapsed_seconds`、`manual_edits`、`model_requests`、`render_attempts`，均为非负数。工具只在双方都有同一实测指标时报告差值；缺失值不补零、不估算。建议同时记录计时起止点和人工修改定义，确保三次重复采用同一口径。

## 结果表述

只有在真实完成上述对照后，才能报告“技能版相对基础版提高多少”。相同输入的相同文件比较应得到 0 分差，这只能验证工具确定性，不能作为增益证据。内置合成示例不构成基础 Agent 对照。
