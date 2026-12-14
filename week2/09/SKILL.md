---
name: academic-ppt-template-adapter
description: 当需要依据论文、研究材料或起始 deck，将学术 PPT/幻灯片真实套入指定模板，或进行模板适配、格式适配、版式/字体/颜色/图表适配、批量生成或编辑、迁移、定点格式修整、PPTX 与 PDF/PNG 导出核验时使用。不用于无指定模板的纯内容提纲、单纯论文写作、海报或只生成不可编辑图片的请求。
---

# 学术 PPT 模板与格式适配

## 目标与硬边界

把**实际论文/研究材料、实际图表、实际模板或起始 deck** 转成可继续编辑的 `{case_id}.pptx`，并交付真实导出的 PDF、逐页 PNG、逐页证据和可复跑检查。不得把默认空白页、整页截图或论文整段粘贴冒充模板适配。

- 先读实际文件，再判断内容；文件名和领域标签只用于定位。
- 保留源材料的数字、单位、否定、限定词、不利结果和图号；不补造缺失结果、引文、DOI 或软件状态。
- 正文、标题、图注和表格保持可编辑。PDF/PNG 只是预览，不替代 PPTX 文本对象。
- 运行时输入默认是 `/input/case.json`、`/input/task.md`；工作目录 `/app/work`，最终输出 `/app/output`。非平台运行时采用用户实际路径。
- 将本 Skill 的加载目录记为 `SKILL_DIR`，所有脚本从该目录解析，不从当前目录复制脚本，也不写死开发机路径。
- 先读实际 `environment/resources.yaml` 和工具帮助；以运行时提供的 office-renderer、pdf-text-tool、pdf-render-tool、ocr-tool、font-discovery、browser-automation 为准。本 Skill 不自动安装依赖。
- 总预算为 64 次模型请求、900 秒、每次响应不超过 16384 tokens。每页最多两轮“修正→导出→核对”；优先修复失败页，不整册重来。

## 资源路由

| 阶段 | 必读资源 |
|---|---|
| 输入与计划 | `references/deck_plan_schema.json`、`references/evidence_map_schema.json` |
| 模板与映射 | `references/template_spec_schema.json`、`references/content_layout_map_schema.json`、`references/layout_rules.md` |
| 字体与图表 | `references/font_map_schema.json`、`references/font_color_rules.md`、`references/figure_adaptation_rules.md` |
| 导出与交付 | `references/export_check_schema.json`、`references/result_schema.json`、`references/batch_consistency_rules.md` |
| 命令与字段示例 | `USAGE.md`、`MINIMAL_EXAMPLE.md` |

读取适用于当前任务的完整资源，不要只读 Schema 而跳过跨字段规则。`jsonschema` 可用时执行 Draft 2020-12 校验；不可用时必须运行脚本内置校验和人工跨字段检查，不宣称已完成外部 Schema 验证。

## 九阶段流水线

### 阶段 0：锁定输入契约

1. 读取 `/input/case.json` 和 `task.md` 全文，提取 `case_id`、任务类型、模板、论文与图表、起始 deck、听众、时长、页数、导出格式及 `output_contract`。
2. 区分三种模式：`from_scratch`（从零套模板）、`migration`（迁移已有 deck）、`repair`（只修指定页）。任务明确分类优先于文件名。
3. 保留 `output_contract` 的**全部原始键和值**。未知键不得因脚本或 Schema 不认识而删除。
4. 平台 Bash 中先解析实际路径和标识（非平台环境改用实际加载目录）：

```bash
export SKILL_DIR=/skills/weekly-skill
case_id="$(python -c 'import json; print(json.load(open("/input/case.json", encoding="utf-8"))["case_id"])')"
mkdir -p /app/work /app/output
```

5. 运行：

```bash
python "$SKILL_DIR/scripts/extract_sources.py" \
  --case /input/case.json --task /input/task.md \
  --template <实际模板> [--start-deck <实际起始deck>] \
  --source <实际论文> --source <实际图表> \
  --work /app/work --output /app/output --render-pdf
```

输出 `input_contract.json`、`source_inventory.json`、PDF 分页文本和起始 deck 内容。路径已明确时逐个传入；自动发现只生成清单，不代替语义判断。

**退出条件**：所有路径可读取，任务模式和原始输出键已存档。缺关键输入则写 `partial/failed` 结果和限制，不猜内容。

### 阶段 1：解析材料并建立来源定位

- 用 pdf-text-tool 读取原始 PDF 全文；本脚本缓存仅是辅助。用 pdf-render-tool 查看实际页面，低文本页、扫描页、公式和图内文字再用 ocr-tool。
- 逐条记录实际文件名、页码、章节、图/表号和必要的短引文。PDF 引文必须写 `p.N`/`page N` 等明确页码；核验器逐页读取文本，不在全文档中模糊匹配。OCR 文本标为 OCR，不冒充原文排版层；将实际 OCR 文件写入 `source_inventory` 对应页或对应项的 `ocr_text_path`。
- migration/repair 必须读 `/app/work/source_deck_content.json`，核对起始页文字、图表、表格、备注与关系。分组、SmartArt、OLE 或图表源数据无法完整解析时保留原对象或登记限制。
- 不把 OCR 猜测、模板示例文字或旧输出当作论文事实。

**退出条件**：每个拟用的科学主张、数字和图表都能回到实际来源；无法核实的项目进入 `uncertainty`，且证据 `check` 不得为 `pass`。

### 阶段 2：解析真实模板

```bash
python "$SKILL_DIR/scripts/inspect_template.py" <实际模板> \
  --out /app/work/template_spec.json
```

检查 `masters[]`、`layouts[]`、占位符 idx/type/bounds、主题字体、主题色、clrMap、页脚/页码对象和页面尺寸。版式 `index` 是此解析结果中的全局零基索引；`placeholder idx` 是 OOXML 标识，两者不可混淆。repair 生成器会另行解析实际 `source_deck` 并以其 spec 校验源 layout，目标模板 spec 只作为 `target_template_spec.json` 保留，不能按相同 partname 混用。

**退出条件**：至少一个真实 master 和 layout 可解析，theme 通过 master 的实际关系定位，警告不妨碍生成。未完成不得进入生成；不得用空白 master 绕过。

### 阶段 3：形成主线与 `deck_plan.json`

Agent 负责科学内容，脚本不负责臆测论文。按任务听众/时长/页数，从实际材料写出 `/app/work/deck_plan.json`：

- `from_scratch`：通常覆盖封面→问题→方法→结果→结论；输入另有页序时遵从输入。
- `migration`：保留起始 deck 的主张、数据、图号、备注和来源；用 `source_page_index` 显式记录源页→输出页映射。删页必须写 `source_page_removed`，改写/表格/图片适配分别写对应 change action；删改或复杂对象降级即使已记录也只能 partial。
- `repair`：列出全部源页；非目标页 `action=keep`，目标页 `action=repair`，不借修整重写全册。
- 每页填写一个可核验的页级主张。覆盖标题、正文/要点、图表、图注/表注、页脚/页码、备注/来源六类页面元素；封面作者与单位只有实际来源给出时才写。
- 每个 body 项保持短而完整；长内容先在语义边界拆页。不得用脚本截断数字、限定词或不利结果。
- 每条 `evidence` 使用七字段契约，`page_index` 与所属页一致。`quote` 是逐字短引文；纯图表无文字时可为空，但 `source_ref` 必须精确定位。`confidence` 反映实际核对，不是自我评分。
- 页序连续，`slide_id` 唯一，页数不超过 `max_slides`。不使用随机 ID、当前时间或无序遍历。
- `design` 使用实际模板/字体发现结果；默认正文不小于 18 pt，硬下限通常为 16 pt，图注硬下限通常为 10 pt。任务另有可读性要求时从严。

按 `references/deck_plan_schema.json` 和 `layout_rules.md` 第 2 节完成跨字段检查。

**退出条件**：计划可逐页执行、来源完整、页数合规。尽早把计划写入 `/app/work/deck_plan.json`，不要等所有排版结束才保存。

### 阶段 4：内容到真实版式映射

- 优先在 `slide.layout` 显式指定阶段 2 的真实 `name/index/master_index`；留空时生成器使用固定结构元组选择，不随机。
- 标题写入 TITLE/CENTER_TITLE，副标题写入 SUBTITLE，正文写入 BODY/OBJECT。图片/表格优先使用兼容区域；缺占位符时保留真实 layout 关系，再新增主题样式对象并记录 fallback。
- 不从空白页重建一个“看起来像”的模板，不覆盖 master/layout，不把模板示例文字留在成品中。
- `placeholder_inherited=true` 仅表示实际 slide→layout→master 关系存在，且至少一个已填充关键文本经 placeholder idx 验证；所有关键文本都补位时为 false。图表新增对象另记 placement/fallback。

### 阶段 5：版式约束与可读性

完整执行 `layout_rules.md`：固定版心、同组标题位置、正文行距/段距阶梯、长标题换行、多图网格、全册留白。先调间距，再按 1 pt 阶梯降字号；不得低于角色下限。

仍有溢出时回到计划缩短连接性措辞或拆页，不得删科学限定。repair 不拆非目标页。达到下限仍溢出时保留 `text_overflow=true` 和 `check=fail`，不隐藏文字或把文本栅格化。

### 阶段 6：字体与颜色适配

- 用 font-discovery 和实际字体文件确认 family、字符覆盖、字重及嵌入授权；缺字体时选择已安装且覆盖实际字符的替代，并记录替换。
- 同时写 Latin 与 East Asian 字体，避免只改拉丁字体导致中文回退。主题字体和主题色优先；强调色不改动科学数据系列的语义色。
- 用 sRGB 相对亮度计算文本/背景对比度。非纯色背景无法核实时记录不确定性。
- 只有实际包内存在嵌入字体部件和关系时才能声明“已嵌入”；否则明确写未嵌入/未知，不用已安装代替已嵌入。任务要求嵌入时在计划设 `require_font_embedding=true`，包内核验不完整则最终结果不得为 success。

### 阶段 7：图表等比适配

- 默认 `fit=contain`，保留完整坐标轴、图例、色条和误差线；不得分别设置横纵比例拉伸。
- `fit=crop` 只在输入明确允许且不会截断关键科学元素时使用；记录四边比例。位图与矢量图分别处理，低有效 PPI 记 warning。
- 图源失效时先解决路径；若原论文存在对应图，可从已核实页码/区域提取。完全没有原图时保留明确缺失标记，不凭空重绘数据。
- 图号、caption、正文引用和 `source_ref` 全册双向核对。表格使用真实 PPTX 表格，不用截图冒充可编辑表格。

### 阶段 8：生成、真实导出与逐页比较

生成并立即保存检查点：

```bash
python "$SKILL_DIR/generator_template.py" \
  --case /input/case.json --plan /app/work/deck_plan.json \
  --template <实际模板> --template-spec /app/work/template_spec.json \
  --work /app/work --output /app/output
```

优先生成运行时 office-renderer 的 PDF、直接 PPTX 逐页 PNG 和 PDF 逐页 PNG。若使用本 Skill 后端：

```bash
python "$SKILL_DIR/render_deck.py" \
  --deck "/app/output/${case_id}.pptx" --output-dir /app/output \
  --method auto --basename "$case_id" --dpi 144
```

- Windows PowerPoint 后端会真实执行逐页 `Slide.Export` 和 PDF `SaveAs`，并读取实际 `TextFrame2` 文本边界写入 `text_metrics.json`。
- LibreOffice 后端提供 PDF 与 PDF 栅格 PNG，但没有直接 PPTX PNG；此时只能 `partial`，除非实际 office-renderer/browser-automation 另提供直接渲染。
- 外部渲染器生成的 `render_manifest.json` 必须记录真实 `pptx/pdf/pptx_png_dir/pdf_png_dir/page_count/backend` 以及 `pptx_sha256/pdf_sha256`、两组逐页 PNG 哈希和可用的 text-metrics 哈希；`direct_pptx_render=true` 仅在直接 PPTX PNG 完整时使用。字段格式见 `USAGE.md`。当前文件哈希不匹配或缺哈希时不得 success。
- office-renderer 失败时记录诊断并只回退一次 browser-automation。不得用 PDF PNG 冒充直接 PPTX PNG。
- 两组 PNG 必须同页同尺寸。检查器固定计算 RGB MAE 与 `max_channel_abs > 2` 的变化像素比例；同引擎阈值为 MAE≤3.0 且比例≤0.05，同时要求 PDF 文字、页数、图片关系和几何检查通过。不得为单个案例临时调阈值。

### 阶段 9：复现、证据映射与交付

在第二工作目录从相同输入、相同锁定计划重跑机械阶段，不覆盖首次成品：

```bash
python "$SKILL_DIR/generator_template.py" \
  --case /input/case.json --plan /app/work/deck_plan.json \
  --template <实际模板> \
  --work /app/work/repro --output /app/work/repro_output
python "$SKILL_DIR/scripts/repro_check.py" \
  --reference-dir /app/output --candidate-dir /app/work/repro_output \
  --out /app/work/reproducibility.json
```

该报告证明模板解析和锁定计划的确定性；若复用锁定计划，不得把它描述成独立 LLM 内容再生。两个目录必须不同，五个阶段 JSON 均必须存在；最终检查会重新读取 candidate 目录、核对每个文件及组合哈希，因此交付前不得删除第二次运行证据。预算允许独立重规划时再比较语义计划差异。

```bash
python "$SKILL_DIR/check_deck.py" \
  --deck "/app/output/${case_id}.pptx" --case /input/case.json \
  --plan /app/output/deck_plan.json \
  --template-spec /app/output/template_spec.json \
  --content-map /app/output/content_layout_map.json \
  --font-map /app/output/font_map.json \
  --evidence-map /app/output/evidence_map.json \
  --source-inventory /app/work/source_inventory.json \
  --render-manifest /app/output/render_manifest.json \
  --output-dir /app/output --repro-report /app/work/reproducibility.json
```

最终 `/app/output` 至少包含：

- `{case_id}.pptx`、`{case_id}.pdf`、`pdf_png/page_NNN.png`；有独立直接渲染时另有 `pptx_png/page_NNN.png`。
- `template_spec.json`、`deck_plan.json`、`content_layout_map.json`、`font_map.json`、`evidence_map.json`、`export_check.json`、`result.json`。
- `render_manifest.json`、`reproducibility` 的实际结果；逐页 diff 保存 `diff_png/page_NNN.png`。另有 `input_contract.json`、`source_inventory.json`，支持时另有 `text_metrics.json`。

`result.json` 顶层先保留 `output_contract` 的全部原始键，再包含 `case_id/status/artifacts/六个阶段产物引用/uncertainty/change_log/reproducibility/metrics/sources`，并另存 `output_contract` 原文。常见产物键在 `contract_bindings` 中绑定实际路径；保留键冲突列入 `output_contract_conflicts`，不得静默覆盖。`metrics` 由实际页记录计算，供相同输入下公平比较，不能填 benchmark 得分。

**成功退出**：全部页可编辑且可读，来源可追溯，PDF/PNG 页数完整，每页直接渲染 diff 已执行，实际第二次运行报告为 `reproducibility.status=pass` 且字段差异为空，`overall_check=pass`。存在未解决警告时为 `partial`；无可用 PPTX 为 `failed`。导出与 PPTX 不一致时不得写 `success`，但必须保存 `partial/failed` 结果和差异证据。

## 异常处置

| 异常 | 处置与恢复阶段 |
|---|---|
| 模板缺版式 | 选结构最相近的真实版式，记录选择；阶段 4 |
| 占位符缺失 | 保留真实 layout，新增主题样式对象并记 fallback；不覆盖 master；阶段 4 |
| 文本框溢出/标题过长 | 换行→间距→有限缩短/拆页→字号阶梯；不低于下限；阶段 3/5 |
| 字体缺失 | font-discovery 选择已安装、字符覆盖完整的替代，记录授权和替换；阶段 6 |
| 图表源文件失效 | 路径解析→原论文已核实区域提取→明确缺失标记；阶段 1/7 |
| 图表拉伸 | 重新计算 contain 或合法 crop，不改变有效区域宽高比；阶段 7 |
| 导出失败 | office-renderer→一次 browser-automation，记录最终实际路径；阶段 8 |
| 导出与 PPTX 不一致 | 记录页码、MAE、变化比例、字体/图片/备注原因；回阶段 5/6/7 |
| repair 非目标页变化 | 比较规范化 slide XML/rels，撤销非目标变更或标 fail；阶段 4/8 |

## 禁止事项

不伪造数据、引用、软件状态、评分或对照结果；不提交预制答案、正式测试输出、二进制文档、凭证或 API Key；不凭文件名猜论文内容；不覆盖母版；不用不可读字号、隐藏文字、拉伸图片或只修封面/前三页来制造通过。任何本地小样都必须标为示例且置于提交包之外。
