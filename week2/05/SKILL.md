---
name: editable-relationship-schematic
description: >-
  当任务要求依据论文、实验记录、数据表或草图生成/修改科研流程、结构关系、机制链条、因果或时序示意图，并交付可编辑 SVG、真实 PNG/PDF 预览、来源定位和导出核验时使用；也适用于已有 SVG 的局部保源编辑及源数据驱动的图例/图表对象修改。不用于统计方法选择、海报封面、艺术插画、论文正文写作或文献综述。
---

# 来源约束的科研关系示意图生成与保源编辑

## 1. 目标与边界

把实际科研材料转换为可核对、可继续编辑、可真实导出的图稿。优先保证实体、关系类型、方向、层级、数值单位和数据—图例映射正确，再处理视觉风格。

本 Skill 负责关系示意图的生成与局部编辑，不负责选择统计方法，也不从位图“恢复”原本不存在的图层。只有位图或 PDF 时，区分可直接提取的内容与需要人工确认的重构内容，明确记录限制。

## 2. 运行时目录与依赖

- 从本文件所在目录解析 `SKILL_DIR`；本题安装位置为 `/skills/weekly-skill`，不要依赖调用时的工作目录。
- 读取实际 `/input/case.json`、`/input/task.md`、案例材料和 `environment/resources.yaml`。文件名、领域标签和图号不是内容证据。
- 中间规格、补丁、环境报告和日志放在 `/app/work`；最终可编辑源文件、导出件、预览和 `result.json` 放在 `/app/output`。
- 核心脚本只使用 Python 标准库。PNG/PDF 渲染按实际环境选择 CairoSVG、rsvg-convert、Inkscape 或 Chromium 兼容浏览器；PDF 打开检查使用 pypdf、pdftoppm 或 pdftotext；字体使用 fc-list 或 Matplotlib 字体发现。
- 不静默联网安装工具。所需软件缺失时保留已生成的 SVG 和 partial 结果，写明未完成的导出或验证。

先探测环境；若任务指定字体，同时要求该字体：

```bash
python "$SKILL_DIR/scripts/probe_environment.py" \
  --output /app/work/environment.json
# 有明确字体要求时追加：--require-font "实际字体名"
# 已知浏览器路径但不在 PATH 时追加：--browser "实际可执行文件路径"
```

## 3. 必须遵守的执行顺序

### 3.1 读取契约并尽早保存部分结果

1. 列出并读取实际输入。PDF 使用声明的文本提取、页面渲染或 OCR 工具；数据表直接读取单元格，不能根据图号或领域常识补造。
2. 从 `case.json` 读取真实 `case_id` 和完整 `output_contract`。平台字段结构不明时不得猜文件名或字段名。
3. 在开始绘图前写出 `/app/output/result.json`：包含原契约全部字段和正确 `case_id`，以 `partial` 状态记录已确认内容、空产物列表及当前限制。字段值类型遵循契约，不用虚构内容填满字段。
4. 每完成规格、SVG、导出或核验中的一个阶段就更新结果。不能等全部工作结束后才首次写输出。

### 3.2 建立实体—关系—来源规格

阅读材料后，在 `/app/work/relationship-spec.json` 记录：

- 每个实体、关系、分组、数值属性和数据映射的稳定 ID；
- 实体标签与类型，关系的 `from`、`to` 和受控关系类型；
- 每项关键内容的来源文件及页码、段落、表格/单元格等定位；可用时记录输入 SHA-256；
- 数值及原单位、分组关系、时序、不确定性和来源冲突。

激活、抑制、因果、相关、包含、并列、上下游和时序不能使用同一种无差别箭头。规格格式和符号表见 `references/spec-format.md`。

对 figure03 等指定主要生物学来源的任务，以实际指定来源为准。来源没有提供的基因、蛋白、药物、浓度、时间点、样本量、单位或因果关系不得加入；无法判断时写入 `uncertainties`，不强行补全。

校验规格，并在真实运行时提供源目录以检查文件、哈希和 CSV—图例一致性：

```bash
python "$SKILL_DIR/scripts/validate_spec.py" \
  --spec /app/work/relationship-spec.json \
  --source-root /input \
  --report /app/work/spec-validation.json
```

校验失败时先修复规格或记录材料问题，不用绘图掩盖错误。

### 3.3 选择生成或保源编辑

**新建关系示意图**：默认生成结构化 SVG，文本保持为 `<text>`，实体、连接线、箭头、图例和分组均有稳定 ID。未指定文件名时才使用 `figure.svg` 等默认名；否则严格采用 `output_contract` 名称。

```bash
python "$SKILL_DIR/scripts/generate_svg.py" \
  --spec /app/work/relationship-spec.json \
  --output /app/output/figure.svg \
  --report /app/work/generation-report.json \
  --font-family "已探测且允许使用的字体"
```

**修改已有 SVG**：先解析源文件，只修改任务指定对象。补丁支持 `set_text` 和 `set_attribute`，每项操作必须给出来源与理由；禁止改元素 ID 或覆盖输入文件。修改报告会比较非目标元素的结构、属性、文本、坐标、样式和 ID。

```bash
python "$SKILL_DIR/scripts/edit_svg.py" \
  --input "/input/实际源文件.svg" \
  --patch /app/work/edit-patch.json \
  --output /app/output/edited.svg \
  --report /app/work/edit-report.json
```

局部改标签不得变成整张重画。修改图表对象时，坐标、路径、颜色或图例的属性值必须由实际源数据计算，并在补丁中保留数据来源；不得编造演示数据充当正式输入。生成器不自动选择统计图形，统计方法选择不属于本 Skill。

### 3.4 真实渲染与文件核验

按任务要求渲染一种或两种格式。PNG/PDF 必须来自本次 SVG；默认不覆盖已有输出，只有明确重跑本命令生成的文件时才使用 `--overwrite`。

```bash
python "$SKILL_DIR/scripts/render_verify.py" \
  --svg /app/output/figure.svg \
  --output-dir /app/output \
  --name figure \
  --formats png,pdf \
  --renderer auto \
  --report /app/work/render-report.json
```

脚本检查 SVG 可解析性、文本和位图元素、PNG 魔数/像素尺寸/chunk CRC/IDAT 解压、PDF 魔数/EOF/页数/MediaBox，并尝试实际打开 PDF。报告只证明渲染和文件完整性，不证明科学正确。

Chromium 的 `print-to-PDF` 是分页纸张输出；严格物理尺寸任务优先使用实际可用的 CairoSVG、rsvg-convert 或 Inkscape。只有浏览器且无法核验规定尺寸时，将状态保持为 partial 并说明限制。矢量格式没有固定光栅 DPI，不把“设置 DPI”当作矢量质量证明。

### 3.5 科学图面与视觉检查

自动检查之后，必须结合实际来源和真实预览检查：

- 每个实体、属性、关系、方向和层级是否与来源一致；
- 激活/抑制等符号及图例是否一一对应，是否存在错接、反向或遗漏；
- 分类数、颜色、标记、图例和单位是否与源数据一致；
- 实际渲染中是否有实体重叠、文字溢出、裁切、非端点穿线、无意义交叉、字体替换或画布超限；
- 字号和线宽在目标尺寸下是否可读，装饰是否干扰科学表达。

优先通过局部补丁修复，避免无意义重画和重复渲染。若当前工具无法查看预览，明确写“视觉检查未完成”，不能声称已目检。

### 3.6 完成结构化交付

将最终关系规格、来源/修改记录、导出参数、文件哈希、实际检查和剩余问题写入契约允许的字段或配套文本产物。图稿、预览和记录必须来自同一次运行；不得引用旧导出件。

`complete` 只用于契约要求的产物均真实存在、导出检查完成且剩余限制不妨碍交付的情况。材料缺失、来源冲突、无法判断和工具失败分别说明；部分结果必须列出限制。

最后校验：

```bash
python "$SKILL_DIR/scripts/check_result.py" \
  --case /input/case.json \
  --result /app/output/result.json \
  --output-root /app/output \
  --report /app/work/result-contract-check.json
```

若契约结构无法识别，保持 partial 并请求明确契约，不能自行发明字段。

## 4. 异常处理

| 情况 | 处理 |
|---|---|
| 材料缺失或 PDF/OCR 失败 | 记录缺失文件或失败工具，保留已完成规格和 SVG，状态为 partial。 |
| 来源冲突或关系无法判断 | 列出冲突定位与不确定性，不按领域印象补全。 |
| CSV 类别与图例不符 | 使用 `data_legend_mismatch` 定位未映射/多余类别；回到实际数据修正，不伪造数据。 |
| 指定字体缺失 | 不声称字体合规；只有任务允许时才使用已发现替代字体，并检查替换后的预览。 |
| SVG 损坏或含位图 | 损坏时停止渲染；位图内容标为不可直接编辑，不用栅格化伪装可编辑性。 |
| 渲染或 PDF 打开失败 | 保留 SVG 和诊断报告，缺失产物不写入已完成列表，脚本以非零退出。 |
| 权限不足或路径含空格 | 使用授权目录并引用完整路径；不覆盖原始输入，不写入未授权位置。 |
| 画布或绕线空间不足 | 按错误信息增加画布或局部调整；不压缩到不可读，不静默裁切。 |
| 预算不足 | 优先保留来源规格、可编辑 SVG、已有预览和带限制的 result.json，停止非必要美化。 |

重复运行默认拒绝覆盖同名输出；`--overwrite` 只用于本命令明确生成的目标，不用于原始输入。

## 5. 预算与自查

在 64 次模型请求、900 秒和单次响应 16384 tokens 的限制下，把校验、渲染和文件检查交给脚本，把模型工作集中在来源解析、关系判断和预览检查。先保存 partial，再生成一次、渲染一次、局部修正；避免反复整图重绘。

交付前自查：

1. 所有关键元素能否凭稳定 ID 回到规格和来源定位？
2. 八种关系是否使用受控类型和对应符号，方向是否正确？
3. SVG 是否保留文本、分组和 ID，编辑报告是否证明非目标对象未变？
4. PNG/PDF 是否由本次 SVG 实际生成并通过检查，是否查看了真实预览？
5. `result.json` 是否含全部原契约字段、正确 `case_id`、真实路径、状态、限制和版本信息？

## 6. 合成示例/示意

以下输入完全为**合成示例/示意**，用于说明接口，不是平台正式案例结果：

- `references/synthetic-example.json`
- `references/synthetic-notes.md`
- `references/synthetic-conditions.csv`

```bash
python "$SKILL_DIR/scripts/validate_spec.py" \
  --spec "$SKILL_DIR/references/synthetic-example.json" \
  --source-root "$SKILL_DIR/references" \
  --report /app/work/synthetic-validation.json
python "$SKILL_DIR/scripts/generate_svg.py" \
  --spec "$SKILL_DIR/references/synthetic-example.json" \
  --output /app/work/synthetic.svg \
  --report /app/work/synthetic-generation.json
python "$SKILL_DIR/scripts/render_verify.py" \
  --svg /app/work/synthetic.svg \
  --output-dir /app/work/synthetic-render \
  --name synthetic --formats png,pdf --renderer auto \
  --report /app/work/synthetic-render-report.json
```

示意输出为可编辑 `synthetic.svg` 及实际渲染的 PNG/PDF 和 JSON 检查报告；没有可用渲染器时应得到带限制的非零部分结果，而不是伪造预览。

## 7. 限制

自动布局不能保证复杂机制图的最佳阅读顺序，密集或强循环图可能需要增加画布或人工调整。脚本不能替代科学判断、来源复核和视觉检查。对只有位图的输入，不承诺恢复图层；对未提供的金标准、平台对照或成绩，不作一致性或提升声明。
