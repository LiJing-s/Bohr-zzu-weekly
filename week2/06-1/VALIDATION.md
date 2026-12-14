# v2 本地验证记录

日期：2026-12-15。以下均为明确 synthetic 的技术小样与本地脚本执行，不是官方固定案例、基础 Agent 对照或真实科学发现。合成论文、前后版本、生成 PPT/PDF/PNG 和详细运行报告均在提交目录外；交付包不包含这些材料。

## 1. 实测环境

- Windows，Python 3.12.14；python-pptx 1.0.2，Pillow 12.3.0。
- `pdftotext/pdftoppm` 可用，原检查环境无 `pdfinfo` 与 `pdffonts`。v2 的预检将 `pdfinfo` 正确保留为可选项：缺失时从实际渲染 PNG 推断 PDF 页数并在 export 记录，而非声称命令存在。
- 经授权后的 PyMuPDF 1.26.7 用于字体对象与嵌入字体程序检查，不以下载工具代替字体实测。
- Microsoft PowerPoint 16.0 用于实际 PPTX→PDF；Poppler 用于真实逐页 PNG。

## 2. Build-from-scratch 正向闭环

实际输入为 4 页合成纳米孔示意研究，任务要求精确 4 页及嵌套 output_contract。所有科学陈述仅用于测试转换机制。

1. 运行时预检通过，真实 renderer、python-pptx、PDF 文本/图片工具被发现。
2. 保存 case/task、源 PDF/模板哈希、原始契约及 `slide_count_rule={mode:exact,value:4}`。
3. 在任何科学规划前写出 `result.json=partial`，未生成工件的缺项和契约适配状态均结构化落盘。
4. 实际获得 4 个 PDF 文本页、4 张原页图与初始 template map（1 master、11 layouts）。
5. outline 的 question/contribution/narrative/limitations 全部映射到最终页；第 4 页合并 conclusion 与 limitation，coverage_notes 明确合并意义。
6. 每条 source 的 supports 精确绑定页面断言；结果 Fig. 2 绑定 PDF 第 3 页和实际源图 SHA-256，evidence_nature=simulated。
7. 计划 schema、结构、引文、数字及交叉引用为 pass，0 errors、0 warnings；实际 4/4 source quotes 均回查到声明 PDF 页。
8. 生成 4 页可编辑 PPTX，deck check 0 errors、0 warnings，evidence 覆盖全部页面。
9. PowerPoint 实际生成 4 页 PDF、4 张 PNG，页数一致、预览非空。PyMuPDF 检查 3 个实际字体对象，均含非空字体程序，`all_embedded=true`。
10. 主 Agent 通过图像工具实际查看全部 4 页，核对读数、单位、归属、合成限定、图名、纵轴/刻度和结论限制；review 绑定准确 plan/PPTX/PNG 哈希，七类逐页 checks 及六类 narrative_review 均填写实际依据。
11. 最终 `export_check=pass`、`result.json=success`、`critical_failures=[]`。嵌套的 `/files/pptx_path`、`/files/pdf_path`、`/files/png_paths` 与 `/delivery_note` 按实际值适配，所有文件路径检查通过。

本次从首次用 v2 计划生成 PPTX 到成功，没有发生用户手工修页或科学内容重写。零值只描述这一简单合成用例，不代表基础 Agent 对照或普遍效率增益。工具接口与中途状态映射问题经修正后重跑，未据此声称真实排版页返工为零的通用规律。

## 3. Edit-adapt 与备注保留

以独立复制的新建成品为起始 deck；仅为该保留语义测试，使原第 1、4 页起始 notes 为空。

- 原第 1、3、4 页 keep；原第 2 页只更新 title、bullet 和 editable table，保留已有非空 notes。
- 原第 1、4 页的空白 notes 不被自动填字；需要补 notes 的页面必须改为显式 update。
- 新增四列表格保存 12 nm、200 mV 等原始条件，宽表格与正文使用上下独立区域。
- 页数仍精确 4 页，科学限制与结论未被删除。计划与 deck check 均 0 errors、0 warnings。
- 3 个 keep 页的 `slide_xml_unchanged=true`、`related_parts_unchanged=true`；deck_check 中第 1、4 页实际 notes_characters=0。
- 实际生成 4 页 PDF、4 张 PNG，主 Agent 逐页查看，确认正文/表格无重叠、数值/单位清楚，其他页与保留原图一致。
- 最终 `export_check=pass`、`result.json=success`、`critical_failures=[]`。

## 4. 独立第二规划与差异

另一独立上下文在未读取第一计划的前提下，从同一合成输入重新产生 outline/deck_plan_repeat。主 Agent 读回其实际 `plan_validation.json`：4 页，8/8 source quotes 通过，0 errors、0 warnings。

`result.json.reproducibility` 由此如实变为 `repeat_status=run`。两个计划在措辞、布局、备注、证据拆分和结论/限制合并方式上存在真实差别：`identical_key_fields=false`，脚本记录了 90 项关键字段差异。

该证据是两个独立规划有 diff 的技术记录，不是字节完全一致的声称，也不是两个完整端到端运行的效率或科学质量比较。模型效果仍须官方/独立固定材料重复运行确认。

## 5. 失败与边界回归

静态负例（7 项均按预期拒绝，且报告含目标原因）：

- supports 并非当前页面/表格/备注原句；
- source quote 不存在于声明 PDF；
- source_image_sha256 不匹配当前源图；
- 仍缺 conclusion，且无合并说明；
- 声明 exact 页数但实际页数不符；
- review 的计划 SHA-256 过期；
- 非真实 renderer 路径返回结构化 fail，而非“假 PDF/假预览”通过。

渲染、警告与契约边界（5 项实际运行）：

1. 初次真实渲染未做 review，export_check=warn，字体嵌入独立通过。
2. 警告处置路径二次渲染通过哈希绑定科学/视觉 review，export_check=pass。
3. 明确构造的启发式 layout warning 在 `resolved_deck_warnings` 逐字匹配并取得当前 review 后，result=success；原始 alert 保留在检查记录。
4. 再追加未解决的 wording/布局 warning 后，result 恢复为 partial，并指出未解决项。
5. 增加嵌套 `/extra/unmapped_field` 空字段后，`contract_compliance=fail`，字段指针和空值原因保留。未解决 warning 与 compliance fail 可同时呈现，不被掩盖。

警告处置路径是元数据判断分支的测试，不是声称实际校园/研究案例出现了多少 overflow，也不是静态构造问题已被渲染器自动修复。

随后完成 12 项交付快照与契约检查：完整拷贝先通过新门禁，缺 generation report、修改交付 outline、追加字节改变最终 PNG、篡改固定 contract 字面量均各自失败；RFC 6901 的根/空键/空段/转义/非法转义五类指针解析通过，缺失 ISO-8601 UTC 时间被拒绝，恢复原完整工件后再次为 success。`plan_validation` 绑定 outline，`generation_report` 绑定 plan-validation 与实际 PPTX，`result.json` 正式记录 `critical_failures` 和逐页已核验 PNG 哈希。

## 6. 没有执行的实验与适用限制

- 没有在本机运行官方 DeepSeek Harness、固定三案例、基础 Agent 同条件对照和三重复平台实验。
- 没有测得官方新分数、科学质量提升百分比、端到端耗时下降或人工返修页数差值。
- OCR、复杂加密 PDF、跨源模板套用、SmartArt/动画破坏恢复没有在本轮小样中完成真实案例验证，不作通过承诺。
- font substitution 的模板字体—PDF 字体逐项映射仍为 `not-run`；本记录只声明实际字体程序嵌入检查，不宣称不存在字体替换。
- 小样简单，不能证明所有论文领域与模板下的科学质量。最终成功需要实际人/Agent 来源核查与逐页 PNG 复核；技术 gate 不等价于科学正确。
