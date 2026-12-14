# 科学证据与可追溯性规则

## 1. 从断言到来源

每个科学页面至少有一个可定位来源。`claim` 是本页主张，而 `supports` 必须是某一条来源实际支撑的断言片段；多来源页面不要把所有数字重复塞给每条来源。可将同一页拆成多条 source/evidence 记录，每条记录承担明确支持关系。

| 字段 | 填写要求 |
|---|---|
| `source_id` | 实际论文、数据或起始 deck 的解析后绝对路径；同名文件也须能区分 |
| `source_type` | figure/table/equation/section/data，按真实证据类型选择 |
| `source_ref` | 原文 Fig./Figure/Table/Eq. 原始编号，或章节名、数据对象名 |
| `pdf_page` | 原 PDF 从 1 开始的物理页序；印刷页码另放 section/context，勿混用 |
| `quote` | 支撑主张所需的精确连续原句或图注；自动检查时做 NFKC、连字符与空白规范化，不做同义改写 |
| `context` | quote 之外、理解数值/条件所必需的同页连续原文；不得用来拼接不连续段落 |
| `supports` | 一个或多个最终页面/表格/备注原句，逐字标识此来源支持的断言；每个数字与单位都必须能从 source_ref/quote/context 回查 |
| `attribution` | current-study、prior-work 或 unresolved 前的 unknown；不能把引言中的他人数字归为本文贡献 |
| `confidence` | 0–1，来源定位、图面及表述一致性的审阅判断；不是统计显著性或科学结论概率 |
| `check` | 仅在四类核对全部完成后为 pass；其余为 warn/fail，并在 uncertainty 写原因 |

同一来源中的图号存在，只能证明编号存在，不能证明插入的图片是该图。每个 visual 用 `source_id + pdf_page + source_ref` 关联到唯一的 evidence 条目，并用实际图片文件的 `source_image_sha256` 防止换图后继续复用旧检查；从原页图复核 panel、坐标、图注和 crop。

`evidence_nature` 必须区分 measured/simulated/theoretical/schematic/prior-work。示意图的 kind、nature 与 caption 必须一致；模拟与理论结果不能用 graphics 语言提升为实验观测。主图与裁剪图的源文件哈希、panel 和裁切参数随 evidence_map 一并交付，便于独立重跑定位。

## 2. 主张强度与归属

- 中心贡献取作者在本文数据/方法中实际展示的结果，不从摘要形容词扩大范围。
- 原文为 association 时不写成 causation；原文为 simulation、synthetic、proof-of-concept 时保留限定。
- 样本、模型、材料体系、数据集、评价指标与测试条件改变时，结论不自动外推。
- prior-work 只用于交代缺口或基准。无法区归时标 unknown，并在页面和 uncertainty 保留限制。
- 负结果、失败条件和作者限制不能被更醒目但范围更窄的正结果替代。
- 页面短语可压缩句法，但不能删去 essential qualifier，也不能换单位或有效数字。

## 3. 数字、单位与表图核对

逐个核对 claim、标题、要点、表格单元和页面图注。通过自动 token 检查后仍要看原文，因为工具不能判断两个相同数字是否属于同一对象。

- 数值、上下限、百分号、指数、数量级与有效位数保持原样；除非任务本身要求计算且过程可复核，不做派生数字。
- 单位包括大小写、希腊字母、上下标和复合形式，如 $\mu$m、mV、cm$^{-2}$。不要静默归一化。
- 方法名使用论文自己的缩写或全称，初次出现给全称与缩写；不能用更熟悉的方法名替换。
- Figure caption 的多个 panel 分别表达不同条件时，只引用支撑页内主张的 panel，并在 crop/alt_text 标明。
- 表中每行/列的对象、条件和指标要先于数字核对；`table.source_ref` 必须和本页 source 一致。

示意图用于解释概念，`kind=schematic` 且 caption 明示“示意图/schematic”。不能把示意图的趋势当实验测量。原始数据图即使由 Agent 从数据重绘，也要记录数据列和转换；不属于论文原图时不能标成原论文 Figure。

## 4. OCR 审计

文本层缺失或公式/图注只在图片中时，使用环境声明的 OCR。source 条目额外包含：

```json
{
  "quote_origin": "ocr",
  "ocr_tool": "实际工具名",
  "ocr_version": "实际版本",
  "image_path": "/app/work/实际页或区域图.png",
  "bbox": [0, 0, 0, 0],
  "visual_review_status": "pass"
}
```

示例中的 bbox 必须替换为真实 `[left, top, right, bottom]` 像素或注明的坐标，工具名和版本从实际运行读取。查看该区域，逐项核对上下标、希腊字母、小数点、负号和单位。缺任何审计字段或 `visual_review_status` 不为 pass 时，计划校验失败。无文本层且 OCR 也不可用时，不编造引文；交付 partial/failed。

`quote_origin=data`、`starting-deck`、`user-input` 时，source_id 指向实际来源，quote 取实际单元格、可编辑页面文本或明确用户指令；不能利用这些标签跳过论文引文审计。

## 5. 科学退出清单

对每页回答“是”才能将该来源 check 设为 pass：

1. 页级主张是否确实来自本来源，而非仅凭同一领域常识合理？
2. 引文是否位于声明文献与 PDF 页，quote/context 是否保留所有必要条件？
3. 每个数字、单位、方法名是否逐项一致且没有无意间归并不同对象？
4. 图号、panel、表号和图像 crop 是否相同？坐标、图例、单位、误差说明是否足够理解主张？
5. current-study 与 prior-work 归属是否明确？示意图是否被清楚标记？
6. 结论的范围、限制与证据等级是否保持原文强度？

完成页到源后，再从论文中心贡献反向检查页集合，确保关键证据和必要限制没有被删。技术检查通过不等于上述任何一步完成。
