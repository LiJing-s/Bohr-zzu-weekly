---
name: source-grounded-scientific-diagrams
description: 从实际论文、数据表、草图或已有 SVG 生成并保源编辑科研流程、结构关系、机制链条、因果/时序示意图和源数据图表；支持分组、有向布局、多面板、误差棒、显著性、相对比例与上下标，交付带来源定位的可编辑 SVG、真实 PNG/PDF 和契约化 result.json。用于需要图稿与来源、图例、数据逐项一致且可继续编辑的任务；不用于统计方法选择、海报封面、艺术插画、论文正文写作或脱离来源的装饰性配图。
---

# 来源约束的科研示意图生成与保源编辑

## 目标与边界

把实际来源材料转换为可核对、可继续编辑、可真实渲染的科研图稿。优先级依次是科学内容正确、来源可核验、图面可读、可编辑与导出完整。不得把相关改写为因果，不补充来源没有的实体、数值、浓度、时间点、样本量或单位。位图和普通 PDF 的重构不等于恢复原始图层。

## 只选择一条主路径

不要依次运行所有脚本。读取任务后选择一条路径；多面板或图注只在主路径完成后按需追加。

| 实际任务 | 主路径 | 必需中间文件 |
|---|---|---|
| 从论文、草图或文字生成关系/机制/流程图 | A. 关系规格 → SVG | `relation_spec.json` |
| 从实际 CSV/JSON 数据生成或重绘图表 | B. 数据＋映射配置 → SVG | `chart_config.json` |
| 修改已有可编辑 SVG 的标签或样式 | C. 保源编辑 | `edits.json`，含目标 ID 与预期旧值 |

只有位图或普通 PDF 时，可以人工重构为路径 A，但必须记录需确认的重构内容，不声称恢复原图层。

## 输入、输出与预算

- 读取 `/input/case.json`、`/input/task.md`、原始 `output_contract` 和全部实际材料；可用时读取 `environment/resources.yaml`。
- 中间文件写入 `/app/work`；最终 SVG、PNG/PDF、规格副本、验证记录和 `result.json` 写入 `/app/output`。
- 本 Skill 在平台位于 `/skills/weekly-skill`。脚本只依赖 Python 3 标准库；渲染、PDF 和字体检查使用实际探测到的工具，不静默联网安装。
- 默认拒绝覆盖；只有确认是本次生成产物后才用 `--force`，不得覆盖原始输入。
- 预算为 64 次模型请求、900 秒、单次响应含推理最多 16384 tokens。重复利用输入清点和规格，避免重复抽取与渲染。

## 1. 清点实际输入并尽早保存 partial 结果

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p "/app/work" "/app/output/validation"
python3 "$SKILL_DIR/scripts/inspect_inputs.py" \
  --input-dir "/input" \
  --work-dir "/app/work" \
  --report "/app/work/input-inventory.json"
python3 "$SKILL_DIR/scripts/result_contract.py" init \
  --case "/input/case.json" \
  --out "/app/output/result.json"
```

`input-inventory.json` 给出实际文件哈希、SVG 结构、CSV 表头、JSON 键和 PDF 文本提取路径。没有提取器或 PDF 无文本时，按任务使用实际可用的页面渲染/OCR 工具，不猜测内容。独立契约 JSON 存在时，给 `result_contract.py` 和后续校验增加 `--contract`。

## 2A. 关系/机制/流程图

逐页或逐表读取材料，在 `/app/work/relation_spec.json` 建立实体—关系—来源规格，并复制到 `/app/output/relation_spec.json`。每个关键节点和关系必须有稳定 ID、`file` 与 `locator`。结构、关系语义、分组、相对比例和上下标见 [references/specification.md](references/specification.md)。

```bash
python3 "$SKILL_DIR/scripts/run_pipeline.py" \
  --case "/input/case.json" \
  --spec "/app/work/relation_spec.json" \
  --output-dir "/app/output" \
  --work-dir "/app/work" \
  --formats png,pdf --png-width 1600 --renderer auto \
  --report "/app/output/validation/pipeline.json"
```

生成器区分激活、抑制、因果、相关、包含、并列、上下游与时序；支持分组容器、有向无环图自动左→右分层、`size_value`/`size_unit` 驱动的面积比例及 `~下标~`/`^上标^`。流水线自动执行规格校验、真实渲染和独立图稿审计。

## 2B. 源数据图表

先读取实际 CSV/JSON，再在 `/app/work/chart_config.json` 声明 `chart_type`、`x_field`、`y_field`、可选 `category_field`、轴标签、单位和 `source`。支持 `bar`/`dot`/`line`、`error_field` 或 `ci_low_field`/`ci_high_field`、`significance` 和 `baseline`；柱状图默认基线为 0。

```bash
python3 "$SKILL_DIR/scripts/run_pipeline.py" \
  --case "/input/case.json" \
  --chart-data "/input/path/to/data.csv" \
  --chart-config "/app/work/chart_config.json" \
  --output-dir "/app/output" \
  --work-dir "/app/work" \
  --formats png,pdf --png-width 1600 --renderer auto \
  --report "/app/output/validation/pipeline.json"
```

图例只来自实际数据系列；`color_map` 必须覆盖所有实际分类。数值必须有限，误差非负且区间包含中心值，显著性配对必须存在。流水线自动核对数据点、图例、误差棒和显著性，不能用演示数据替代正式输入。

## 2C. 已有 SVG 保源编辑

先解析源 SVG，列出目标 ID、原值和依据，在 `/app/work/edits.json` 写操作。`expected` 用于防止旧值不匹配；非目标 XML 变化会失败。

```bash
python3 "$SKILL_DIR/scripts/run_pipeline.py" \
  --case "/input/case.json" \
  --input-svg "/input/path/to/source.svg" \
  --edit "/app/work/edits.json" \
  --output-dir "/app/output" \
  --work-dir "/app/work" \
  --formats png,pdf --png-width 1600 --renderer auto \
  --report "/app/output/validation/pipeline.json"
```

只修改目标文本或白名单属性。操作语义见 [references/specification.md](references/specification.md)。

## 3. 按需追加多面板、图注或对照

多面板使用 `compose_panels.py`，面板以 `translate+scale` 展平，保留文本并添加唯一 A/B/C 标签；合成后必须再次用 `render_and_verify.py` 渲染与复核。

`generate_caption.py` 从 figure manifest 生成只含可推导结构事实的图注草稿，并标注需作者核对。`audit_figure.py` 可独立复核图与来源；`compare_outputs.py` 按 [references/gain_verification.md](references/gain_verification.md) 对两份实际输出应用同一机检尺度，不把机检分数当作科学审阅或平台成绩。

脚本参数和依赖详见 [references/runtime_and_validation.md](references/runtime_and_validation.md)。

## 4. 科学、视觉与导出复核

同时检查：

- 实体、关系类型、方向、层级、分组、数值、单位和来源定位；
- 图例、分类数、颜色、形状、坐标、基线、误差棒、显著性和子图编号；
- 实际 PNG/PDF 中的裁切、重叠、文字溢出、箭头错接、无意义交叉和字体替换；
- SVG 保留 `<text>/<tspan>` 且无嵌入位图，PNG/PDF 确实来自本次 SVG。

按任务指定像素宽度、字体和格式运行 `render_and_verify.py`；需要指定字体时增加 `--font "实际字体族" --require-font`。PDF 页数和首页可渲染性由实际 `pdfinfo`/`pdftoppm` 检查。没有任务或期刊参数时，不声称满足特定期刊规范。

## 5. 更新并验证 result.json

流水线写入真实产物、输入校验值、来源和 `partial` 状态。Agent 复核后增量维护 `main_result`、`sources`、`uncertainties`、`change_records`、`export_checks` 和 `errors`：

```bash
python3 "$SKILL_DIR/scripts/result_contract.py" validate \
  --case "/input/case.json" \
  --result "/app/output/result.json" \
  --output-root "/app/output" \
  --report "/app/output/validation/result.json"
```

只有科学内容与图面已核对、要求的 SVG/PNG/PDF 真实存在、路径与校验值通过、没有未解决错误或不确定性时，才改为 `complete`。否则保持 `partial` 并说明剩余问题。

## 异常处理

- 来源缺失或冲突：保存已有规格与 SVG，记录定位和影响，不强行补全。
- 数据与图例不符：停止完成态，列出具体差异。
- 字体缺失、SVG 损坏、目标 ID 不唯一、渲染或 PDF 检查失败：保留可编辑源和报告，非零退出。
- 路径含空格：所有参数使用双引号。权限不足时只写授权的 `/app/work` 与 `/app/output`。
- 预算不足：优先保留 partial 结果、规格、SVG、已有预览和验证记录，停止非必要美化。

## 合成示例与自查

`assets/` 含明确标注的合成关系、分组、有向、相对比例、图表和图注输入，不是真实科研结论。运行：

```bash
python3 "$SKILL_DIR/scripts/selfcheck.py"
```

该命令执行内置生成、编辑、输入清点、图表流水线、真实渲染、审计和对照回归。合成自测不证明正式案例通过、基础 Agent 对照增益或科学内容自动正确。
