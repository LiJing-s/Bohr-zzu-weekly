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

每个成功案例交付：`{case_id}.pptx`、`{case_id}.pdf`、逐页 PNG、`deck_plan.json`、`evidence_map.json`、`export_check.json`、`change_log.json`、`page_diff.json`（有基线时）、`reproducibility.json`、`result.json` 和真实运行日志。最终 JSON 包含原始 `output_contract` 全部字段、`case_id`、状态、来源、不确定性、版本与复现记录。

### 四项可复用能力

1. **确定性页序规划**：在冻结大纲上按叙事顺序、主线必要性和优先级处理页数上限；被裁页及原因落盘。两次独立规划比较规范化字段哈希。
2. **模板槽位填充**：读取真实版式和占位符，按固定规则选择版式；缺槽位才增加有固定边界的文本框。图片等比放置，正文始终可编辑。
3. **图表数据绑定**：区分 `original/redraw/reference_only/missing`。重绘必须同时提供数值文件、来源和绘图脚本；位图不能取数时禁止补造数据。
4. **局部编辑与版本追责**：按真实页号和 shape ID 改目标页；比较非目标页、母版、版式、主题、备注与媒体签名。逐页 unified diff、变更原因和回退路径共同定位每轮修改。

### 适用条件与边界

适用于有实际论文/研究材料和真实模板的实验、综述、理论类学术汇报。论文文本不可抽取时需要可用 OCR；位图只引用原图，不承诺恢复数据。作品不承担科研绘图算法、文献综述本身、论文润色或通用 PPT 软件开发。机械检查不替代 LLM 评委对科学性与演讲质量的判断。

## 好效果

### 相对无约束生成方式的改进机制

| 高频风险 | 本作品的约束 | 可复核产物 |
|---|---|---|
| 页序凭印象、超页后随意删除 | 冻结大纲后确定性规划，主结论优先，记录被裁候选 | 两份独立计划、字段哈希、omitted_candidates |
| 数字和引文失去来源 | 页级证据记录与原文短引；目标页 claim 与计划一致；数字 token 回查 source corpus | evidence_map.json、source_corpus.txt |
| 模板被绕开、局部编辑误伤 | 真实母版/版式签名比较；非目标页完整形状与 XML 签名比较 | build_report、page_diff.json |
| 图片失真或无数据重绘 | 原图等比无裁切；重绘强制 values_path + redraw_script + source_ref | 构建操作记录、数据绑定 |
| 文件可开但导出塌版 | PDF 文字回查、PDF 文本行 bbox 重叠检测、PNG 预览、字体嵌入检查 | export_check.json、PDF、preview/ |
| 多轮修改无法追责 | 版本基线、逐页 diff、变更原因、具体回退路径 | change_log.json、versions/、result.json |

这些是由流程和脚本强制产生的证据，不声称替代平台的基础 Agent/Skill Agent 对照。正式质量增益以平台固定案例的公平对照为准，本提交不包含或虚构 benchmark 分数。

### 本地实际验证（合成小样，非正式测试）

在临时目录的自建合成小样上完成了两条正向链路：

- 从零生成：3 个候选页在上限 2 页时确定性裁去 1 个低优先级支撑页；两次规划哈希一致；真实 PPTX/PDF/PNG 生成；17 项适用检查通过，初次生成的 page diff 标为 `not_applicable`。
- 局部编辑：只压缩第 2 页，逐页 diff 显示第 1 页 `unchanged`、第 2 页 `modified`；母版/版式/主题保持；19 项检查全部通过。
- 真实渲染审计：本机使用 PowerPoint 导出 PDF，Poppler 生成 PNG，校验 PDF 文字、文本行重叠与字体嵌入；最终正向版本全部通过，并已目视复核结果页。
- 负向关口：文本重叠、非目标页篡改、单页 6 个要点、缺失 `output_contract` 字段均按预期返回非零；没有把这些失败版本计为成功。

本机验证环境为 Python 3.12.14、python-pptx 1.0.2、Pillow 12.3.0、PyMuPDF 1.26.7。LibreOffice 未安装，因此 LibreOffice 调用路径未在本机实测；脚本默认在评测环境调用 LibreOffice，外部 PDF 审计路径已实测。此限制不影响对科学数据的要求，但属于明确的软件验证边界。

## 可复用资源

提交包含 5 份 JSON Schema/模板、4 份方法规范和 4 个脚本。模板检查器、确定性规划器、成稿/局部编辑器、综合校验器和最终契约封闭器均可独立调用。所有示例为合成接口示例，无正式测试答案、二进制文档、账号凭证或 API Key。
