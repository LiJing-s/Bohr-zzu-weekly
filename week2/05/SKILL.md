---
name: source-bound-schematics
description: "从实际论文、数据、装置说明或草图生成可追溯的科研流程、结构关系、机制链条、因果与时序示意图，或对已有 SVG 做保留非目标对象的局部编辑；同时真实渲染 PNG/PDF、核验可编辑性和导出结果。用于实体关系必须回到原文定位的科研绘图任务；不用于脱离来源的装饰性插画、海报封面、统计方法选择或论文正文写作。"
---

# 来源约束的科研示意图生成与保源编辑

## 1. 职责与不可省略的证据

把实际材料转换为“关系规格 → 可编辑 SVG → 真实预览 → 科学复核 → 结构化结果”，不要只输出一张不可编辑的配图。

1. 先读取实际 `/input/case.json`、任务说明和提供的文件。论文、数据、草图和已有图稿是事实依据；文件名、领域标签和领域印象不能替代来源内容。任务指定主要生物学来源（包括 figure03）时，以实际指定原文为准。
2. 不补入来源中不存在的基因、蛋白、药物、装置部件、样本量、浓度、时间点、单位或关系。无法判断的内容标为不确定；来源冲突分别记录，不强行统一。
3. 工作时使用 `/app/work`，最终真实可编辑图稿、要求的导出件、预览、验证记录和 `result.json` 写入 `/app/output`。遵守实际 `output_contract`，未指定的文件名不能擅自当作平台必需字段。
4. 在提取和绘图之前先写 partial `result.json`，此后增量保存。材料缺失、来源冲突、无法判断和工具失败是不同状态，均须明确记录。
5. 平台负责正式案例、基础 Agent 对照和白板。不要生成所谓平台对照成绩、金标准符合率或虚构验证结论。

## 2. 输入、输出与依赖

**输入**：实际 `case_id`、`output_contract`、任务说明及其引用的材料。对于位图或普通 PDF，区分可以定位/提取的内容与需要人工确认的重构内容，不声称恢复了原本不存在的图层。

**输出**：以契约为准，通常需要真实分层 SVG、本次源文件渲染得到的 PNG/PDF、来源与修改记录、导出核验、不确定性和包含全部原字段的 `result.json`。导出的 PNG/PDF 不能复制旧文件或伪造扩展名。

**依赖**：Python 3.10+ 标准库完成确定性 SVG 和契约操作。PDF 读取使用实际提供的 PDF 文本/OCR/渲染工具。字体发现使用已有 `fc-list`；PNG/PDF 从以下已安装后端探测：`rsvg-convert`、Python `cairosvg`、`libreoffice`、ImageMagick `convert`。`pdfinfo`、`pdffonts` 存在时执行实际检查。先阅读实际 `environment/resources.yaml`，再探测版本；不得把开发机工具清单当作评测声明，也不得在评测中静默联网安装。渲染器缺失不阻碍保存 SVG 和 partial 结果。

规格、命令参数和契约结构见 [references/specification.md](references/specification.md)。科学与导出复核见 [references/quality_and_recovery.md](references/quality_and_recovery.md)。

## 3. 执行流程

### 3.1 检查案例和环境，尽早保存部分结果

1. 列出实际输入及类型、大小、可读性，读取适用任务说明和契约。记录使用的论文/数据版本与校验值。
2. 核对实际声明的 Python、PDF/OCR、字体和渲染工具；运行现有工具的版本或非交互帮助，不安装未授权依赖。
3. 初始化部分结果：

```bash
python3 /skills/weekly-skill/scripts/case_result.py init \
  --case "/input/case.json" \
  --result "/app/output/result.json"
```

未知或缺失契约会产生警告，不等于契约核验通过。真实字段只能来自实例 `output_contract` 和案例事实。

### 3.2 解析来源并建立实体—关系—来源规格

在 `/app/work/relation_spec.json` 写入 `source-bound-schematic/v1` 规格。先提取、后绘图：

- 每个分组、实体和关系都有稳定 ID 和 `source.file`、`source.locator`；定位可以是真实页码、段落、图号、表格/单元格或数据记录。
- 区分 `activation`、`inhibition`、`causal`、`correlation`、`contains`、`parallel`、`upstream`、`downstream`、`temporal`。同一种无差别箭头不能代替不同关系。
- 实体名称、属性、图例分类、数值和单位逐项对应实际来源。图表相关编辑读取实际源数据，保持分类、颜色、标记、图例和单位映射，不用演示数据冒充正式输入。
- 每个关键数值或结论做到可回查；抽取到原句不代表其科学解释正确。
- 按原始任务使用主要来源，不改变源/目标方向，不把并列画成包含，不把相关画成因果。

按 [references/specification.md](references/specification.md) 校验字段、来源和布局。手工几何参数只在任务或复杂布局确有需要时添加。

### 3.3 生成可编辑 SVG

```bash
python3 /skills/weekly-skill/scripts/diagram.py generate \
  --spec "/app/work/relation_spec.json" \
  --output "/app/output/schematic.svg" \
  --report "/app/output/generation_report.json"
```

SVG 必须保留真实 `<text>`/`<tspan>`、稳定 ID、来源数据属性以及实体、关系、图例的有意义分组；不得把位图嵌入 SVG 或把全部文字转路径。默认布局按组排列并分离同一目标的多个关系端口。实体框重叠、画布不足或标签过长时必须调整布局，不用不可读小字号强行放行。

已有 SVG 或其他可编辑输入需要局部修改时，先解析对象和 ID。仅修改任务目标，禁止原地覆盖：

```bash
python3 /skills/weekly-skill/scripts/diagram.py edit \
  --input "/app/work/original.svg" \
  --operations "/app/work/edit_operations.json" \
  --output "/app/output/schematic_edited.svg" \
  --report "/app/output/edit_report.json"
```

每项操作需来源和定位。文字操作可设 `expected` 防止误改；样式只开放 `fill`、`stroke`、`stroke-width`、`opacity`。检查 `change_records` 与真实计算得到的 `non_target_changes`，避免“局部改标签”变成整张重画。XML 格式化可能改变无意义空白，保源要求的是非目标结构和对象保持，不声称字节完全不变。

运行结构检查：

```bash
python3 /skills/weekly-skill/scripts/diagram.py inspect \
  --svg "/app/output/schematic.svg" \
  --spec "/app/work/relation_spec.json" \
  --report "/app/output/inspection_report.json"
```

局部编辑后的图不再用旧规格比较标签；应检查结构、修改报告和最新任务要求。

### 3.4 实际渲染并核验导出

按任务指定格式、尺寸、分辨率、字体和色彩执行。任务未明确文件名时，可使用一致的 `schematic.svg`、`schematic.png`、`schematic.pdf`，但实例契约优先。

```bash
python3 /skills/weekly-skill/scripts/diagram.py render \
  --svg "/app/output/schematic.svg" \
  --png "/app/output/schematic.png" \
  --pdf "/app/output/schematic.pdf" \
  --report "/app/output/render_report.json" \
  --renderer auto \
  --require-font "实际已安装字体族"
```

检查真实报告：PNG 签名和像素尺寸、PDF 签名/页数/打开性、字体输出、实际后端和所有失败回退。需要特定像素宽度时使用支持该参数的后端；矢量 SVG 没有固定光栅 DPI，不能用“设置 DPI”证明其质量。

**必须打开实际预览检查**：激活三角、抑制 T 端点、关系方向、图例、字体替换、文字溢出、实体重叠、错误交叉和画布裁切。SVG 中存在 marker 不等于每个后端都显示正确；PDF 可打开也不证明字体嵌入或文本可检索。若 `pdffonts` 无字体行，不宣称矢量文本或嵌入字体通过。

### 3.5 完成科学复核并交付结构化结果

1. 按 [references/quality_and_recovery.md](references/quality_and_recovery.md) 逐项回查实体、属性、关系类型、方向、层级、分类/图例/颜色/单位映射与修改范围。区分已确认事实、推断和人工未决项。
2. 将实际产物、来源、版本、关系规格、数据映射、修改记录、生成/编辑方式、导出参数、检查结果和剩余问题写入契约允许的字段与产物。哈希值只证明文件版本，不能证明科学正确。
3. 将真实 `case_id`、主结果、状态、来源与不确定性写回 `/app/output/result.json`，保留所有原 `output_contract` 字段，不改名、不漏项。
4. 只有要求内容完成、路径有效、科学检查和预览检查完成后才标 complete/success。任何未决事项均保持 partial，并写明未完成什么以及原因。
5. 校验：

```bash
python3 /skills/weekly-skill/scripts/case_result.py check \
  --case "/input/case.json" \
  --result "/app/output/result.json" \
  --output-root "/app/output" \
  --report "/app/output/result_check.json"
```

契约结构未识别时，不要用合成字段代替平台字段；保存已有工作并明确阻塞。结构校验通过仍须完成前述科学判断。

## 4. 异常与预算处理

- **材料缺失/来源冲突/关系不明**：列出实际证据与缺口，不用常见知识补齐，保存 partial。
- **源数据与图例不符**：保持数据原值，列出冲突，修订映射前不标 complete。
- **字体缺失**：更换为实际可用且有证据支持的字体，或记录字体条件未满足；`fc-list` 不可用不能写成字体已确认。
- **SVG 损坏、ID 重复、文本预期不符**：保留原输入，修复无效规格或操作，不在错误目标上继续。
- **渲染/导出失败**：报告真实错误，保留规格、SVG、已通过的导出和 partial 结果；自动回退必须出现在报告中。
- **权限不足**：报告实际失败目录，不向其他位置写入后冒充契约输出。
- **路径含空格**：所有路径加引号，脚本以参数数组执行，不手工拼接 shell 命令。
- **重复运行/目录已有输出**：默认不覆盖；只有确认覆盖本轮输出时使用 `--overwrite`，不得覆盖原始材料。
- **预算不足**：运行预算为 64 次模型请求、900 秒、单次响应含推理最多 16384 tokens。优先保存关系规格、SVG、至少一种真实预览、partial 结果和剩余检查，不启动高成本整图重绘循环。

## 5. 合成示例/示意（不是正式案例结果）

`assets/synthetic_source.md` 是完全自造的合成材料。`assets/synthetic_spec.json` 仅表示其中 Kinase A → Relay B 的 activation、Blocker C → Relay B 的 inhibition 和 Relay B → Reporter D 的 causal；`assets/synthetic_edits.json` 演示局部标签修改。`assets/synthetic_case.json` 是自造的**合成测试契约**，不是平台 `output_contract`。

从 Skill 根目录执行以下示意调用，所有产物留在工作目录，不放入正式案例输出：

```bash
mkdir -p "/app/work/synthetic-demo"
python3 scripts/case_result.py init \
  --case "assets/synthetic_case.json" \
  --result "/app/work/synthetic-demo/result.json"
python3 scripts/diagram.py generate \
  --spec "assets/synthetic_spec.json" \
  --output "/app/work/synthetic-demo/schematic.svg" \
  --report "/app/work/synthetic-demo/generation_report.json"
python3 scripts/diagram.py edit \
  --input "/app/work/synthetic-demo/schematic.svg" \
  --operations "assets/synthetic_edits.json" \
  --output "/app/work/synthetic-demo/schematic_edited.svg" \
  --report "/app/work/synthetic-demo/edit_report.json"
python3 scripts/diagram.py render \
  --svg "/app/work/synthetic-demo/schematic.svg" \
  --png "/app/work/synthetic-demo/schematic.png" \
  --pdf "/app/work/synthetic-demo/schematic.pdf" \
  --report "/app/work/synthetic-demo/render_report.json" \
  --renderer auto
```

示意结果是带 4 个实体、3 条关系和可编辑文本的 SVG，一份只改 Relay B 标签且保持其他对象的 SVG，以及在实际存在受支持渲染器时生成的 PNG/PDF 和机器可读报告。随包不包含预生成的正式图稿、PNG/PDF 或成绩。

## 6. 边界与自查

默认布局适合来源明确的小组/中等规模关系图，不保证任意密集网络、多面板复杂图表或精确装置比例无需人工调整。源数据驱动的统计计算、图像艺术美化和正文写作不属于本 Skill 的主体。脚本不会替 Agent 判断文献中的科学陈述是否支持所需语义。

每次使用前检查：实际输入是否读取、规格是否有定位、关系方向是否与来源一致、是否保留可编辑文本和 ID、局部修改是否只影响目标、预览是否真由本次 SVG 渲染、字体与导出检查是否如实、结果是否含全部原字段与正确 `case_id`。任何一项未完成时，不要用文件存在或结构通过替代完整完成声明。
