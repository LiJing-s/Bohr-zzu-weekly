# 学术 PPT 生成与编辑：SUBMISSION.md

## 好任务

科研人员需要反复把同一研究材料改写成组会、开题、答辩、评审和同行交流演示。实际困难是证据约束下的取舍与重排：哪项结果应独立成页，方法应保留哪些条件，图表顺序如何支撑结论，局部修改如何避免破坏其他页面。

常见失败具有明确的技术成因：正文整段搬入导致信息过密；数字脱离原文后被取整；图注与图号失去对应；位图被目测取数或替换为想象曲线；新建空白演示覆盖母版；编辑一页时改动其他页；PDF 导出后出现文字重叠、裁切或字体替换；多轮修改缺少可回退版本。

本作品围绕「学术页面生成、内容编辑、图表插入、演示稿迭代」建立可执行闭环，重点不是生成更多文字，而是让每页主张、证据、版式和版本都能被独立复核。

## 好作品

### 方案与调用

Skill 主入口为 `SKILL.md`。Agent 按九阶段执行：输入契约识别 → 材料解析 → 主线提取 → 页结构映射 → 模板/基线审计 → 内容生成与编辑 → 图表数据绑定 → 版面/导出/版本校验 → 证据映射与契约交付。

脚本位于 `scripts/`，通过 Skill 安装目录的绝对路径调用：

```bash
python $SKILL_DIR/scripts/generator_template.py inspect --input <模板或起始稿> --output /app/work/template_profile.json
python $SKILL_DIR/scripts/generator_template.py plan --outline /app/work/outline.json --output /app/work/deck_plan.json --fingerprint /app/work/fingerprint1.json
python $SKILL_DIR/scripts/generator_template.py build --plan /app/work/deck_plan.json --output /app/output/{case_id}.pptx --report /app/work/build_report.json
python $SKILL_DIR/scripts/check_deck.py --deck /app/output/{case_id}.pptx --plan /app/output/deck_plan.json --output /app/output/export_check.json <证据、基线、复现等参数>
python $SKILL_DIR/scripts/finalize_result.py --case /input/case.json --payload /app/work/result_payload.json --export-check /app/output/export_check.json --output /app/output/result.json
```

完整参数见 `使用说明.md`，接口示例见 `最小调用示例.md`（明确标为合成示例，不是正式案例输出）。

### 输入与输出

输入为实际 `case.json`、`task.md`、论文/研究材料、数据表、master/layout 模板；编辑、适配、改写任务另读真实起始 deck。听众、语言、时长、页数和 `output_contract` 均取自实际 case。

每个成功案例交付：`{case_id}.pptx`、`{case_id}.pdf`、逐页 PNG、`deck_plan.json`、`evidence_map.json`、`build_report.json`、`export_check.json`、`change_log.json`、`page_diff.json`（有基线时）、`reproducibility.json`、`page_gold_standard.json`、`visual_review.json`、`result.json` 和真实运行日志。最终 JSON 包含原始 `output_contract` 全部字段、`case_id`、状态、来源、不确定性、版本、复现与目视记录。

### 六项可复用能力

1. **确定性页序与覆盖规划**：按 experimental/review/theory/other 明确角色覆盖；冻结大纲后按叙事顺序、主线必要性和优先级处理页数上限，被裁页落盘。
2. **模板槽位填充**：读取真实版式和占位符，按固定规则选择版式；缺槽位才增加有固定边界的文本框。图片等比放置，正文始终可编辑。
3. **断言级证据绑定**：`supports` 将 claim、bullet:N、caption、visual.source_ref、visual.data_binding 和科学备注绑定到记录自身的原文 span；数字—单位及 Fig./Table/Eq./引用编号逐项核验。
4. **原生图表数据绑定**：line/column/bar 使用 PowerPoint 原生图表，缓存与嵌入工作簿同时回读；位图不能取数时禁止补造数据。
5. **局部编辑与版本追责**：按真实页号、slide ID 和 shape ID 改目标页；比较非目标页、母版、备注、关系、媒体、图表与工作簿。变更记录绑定交付哈希，完整基线可执行回退。
6. **独立复现与验收**：两次规划比较完整规范化哈希，两次成稿比较语义 deck 哈希；页级金标准与当前 deck/PDF/PNG 哈希绑定的目视复核共同封闭成功状态。

### 适用条件与边界

适用于有实际论文/研究材料和真实模板的实验、综述、理论类学术汇报。论文文本不可抽取时需要可用 OCR；位图只引用原图，不承诺恢复数据。作品不承担科研绘图算法、文献综述本身、论文润色或通用 PPT 软件开发。机械检查不替代 LLM 评委对科学性与演讲质量的判断。

## 好效果

### 相对无约束生成方式的改进机制

| 高频风险 | 本作品的约束 | 可复核产物 |
|---|---|---|
| 页序凭印象、超页后随意删除 | 冻结大纲后确定性规划，主结论优先，记录被裁候选与覆盖豁免 | 两份独立计划、完整字段哈希、omitted_candidates、coverage |
| 数字和引文失去来源 | 每个断言选择器绑定记录自身的证据 span；同 span 数字—单位与引用检查 | evidence_map.json、source_corpus.txt |
| 模板被绕开、局部编辑误伤 | 真实母版/版式签名；slide-ID 对齐的非目标页文本/备注/关系/媒体/图表比较 | build_report、page_diff.json |
| 图片失真或无数据重绘 | 原图 blob 哈希；原生图表缓存和嵌入工作簿回读；数据/脚本哈希进入计划 | 构建操作记录、chart verification、数据绑定 |
| 文件可开但导出塌版 | PDF 来源哈希、文字回查、bbox 重叠检测、逐页 PNG、字体嵌入和目视记录 | export_check.json、PDF、preview/、visual_review.json |
| 多轮修改无法追责 | 版本基线、字段级 diff、交付 deck 哈希、变更原因和可执行完整回退 | change_log.json、versions/、rollback_report.json |
| 计划与成品不一致 | 实际标题/bullets/notes/layout/caption/visual 与计划交叉审计 | deck_plan_consistency、build_binding |
| 空结果或陈旧证据冒充成功 | 严格契约类型、真实文件、全部预览入 artifacts、页级金标准和复现 closure | result.json、gold_check、reproducibility.json |

这些是由流程和脚本强制产生的证据，不声称替代平台的基础 Agent/Skill Agent 对照。正式质量增益以平台固定案例的公平对照为准，本提交不包含或虚构 benchmark 分数。

### 本地实际验证（隔离合成 fixture，非平台成绩）

在独立临时目录中完成七条端到端链路，均使用真实模板、真实 PPTX、PowerPoint PDF、Poppler 逐页 PNG、完整证据/变更记录和独立重复成稿：

- experimental generate：六页完整角色覆盖，24 项检查全部 pass；experimental edit：仅第 4 页变化，其余五页 unchanged，25 项检查全部 pass。
- review generate 与 theory generate：分别覆盖 scope/synthesis/gap 和 assumption/derivation，原图哈希与 Eq. 引用均通过；各 24 项检查 pass。
- adapt 与 rewrite：目标页分别为第 2、6 页，保留结果图和证据，非目标页不变；各 25 项检查 pass。
- preserve-visual edit：目标结果页以 `visual:null` 保留既有原生图表，caption/source_ref 证据完整，25 项检查 pass。
- 原生图表：独立 redraw 预览和整稿均核对图表缓存、系列值及嵌入工作簿；包内 selfcheck 的 20 项检查全部 pass，另含 UTF-8 回读、frontmatter 和相对资源引用检查。
- 复现与回退：完整计划和实际语义 deck 哈希均一致；`rollback_version.py` 恢复稿与 v1 基线 SHA-256 及 presentation snapshot 完全一致。
- 契约封闭：version-2 合成 payload 经严格 finalizer 生成 `status=success` 的 result；PPTX、PDF、六个 PNG、日志、目视记录和各哈希均通过绑定。复制到交付目录的 plan/evidence/build_report 工作流另获 25 项 pass，篡改 output_deck 指向则被拒绝。七套流程的 42 个实际 JSON 实例另经 Draft 2020-12 Schema 验证，全部通过。
- 负向回归：14 项全部按预期拒绝，覆盖无支持 claim、分离数字—单位、陈旧 deck 目视哈希、PNG 内容篡改、图表数值篡改、金标准禁词、构建后篡改、非目标页修改、空目标参数、空 artifacts、version>1 缺 previous deck、外部 PDF 缺 provenance、缺第二遍 build report 和缺交付 deck 哈希。

迭代中目视检查实际发现了合成 A 序列与图注不一致、图表默认字体未嵌入、保留页图注被误计为 bullet，以及孤字/行首标点问题；均在源数据、生成器或 fixture 中修复后重跑，不通过修改检查结论掩盖失败。

本机验证环境为 Python 3.12.14、python-pptx 1.0.2、Pillow 12.3.0、PyMuPDF 1.26.7。LibreOffice 未安装，因此 LibreOffice 路径未在本机实测；PowerPoint 外部 PDF provenance 与 `--renderer-command` fallback 均已实测。上述结果仅证明合成软件行为，不构成科学结论、官方答案或平台分数预测。

## 可复用资源

提交包含 8 份 JSON Schema/模板/页面骨架、4 份方法规范、1 份合成任务集和 11 个脚本。规划、成稿、原生图表、综合校验、金标准、回退、运行日志、契约封闭和自检均可独立调用。所有任务与示例均为通用规则或合成接口，不含正式测试答案、二进制文档、账号凭证或 API Key。
