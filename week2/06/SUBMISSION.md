# 好任务

“论文转学术 PPT”需要把连续的科研论证重写为页级表达，同时不丢失结论的证据、条件与归属。通用生成流程常能排出页面，却难以稳定完成原图编号定位、数字与单位回查、模板占位符继承、保留页无损编辑、独立讲解备注和真实渲染闭环。该问题直接影响组会、答辩、会议报告与跨团队交流：如果不能从页面回到原论文，漂亮的演示仍可能误传科学结论。

本作品选择“主张—证据—版面”的完整转换链作为明确问题。输入为真实论文/数据、master/layout 模板、听众/时长/页数约束，编辑案例另含起始 deck；输出为可编辑 PPTX、渲染件、页级证据与真实检查记录。它不代替论文精读或生成新科学结果，也不以技术可打开推断科学正确。

# 好作品

## 调用方式

将目录作为 Skill 加载。Agent 遇到“论文转 PPT/学术汇报/幻灯片/演示文稿的生成或编辑”时，先读实际 case.json、task.md、resources.yaml 和全部输入，再依次执行输入盘点、PDF 解析、主线提取、页计划、模板映射、生成、检查、渲染与契约封装。最小接口见 `references/minimal_example.md`，依赖与版本见 `USAGE.md`。

普通用户只需提供论文和模板，并说明听众、时长、页数；编辑适配还需提供起始 deck 及保留/修改范围。页面主张与数值结论均从原文读取，不从主题或领域补造。

## 关键实现

- **贡献主线与页级计划**：outline 区分研究问题、核心方法、本文关键证据和限制；deck plan 一页一主张、至多五要点。
- **文献隔离的 evidence map**：每条记录含 page_index、claim、role、source_type、source_ref、source_id、PDF 页码、quote、checked_text、attribution、confidence 和 check；不存在跨 PDF 同页号回退。
- **模板与编辑约束**：layout 通过真实 partname 精确选择；保留/更新/新增/删除构成原页全集。keep 页比较 slide XML 与关联 notes/media/layout 部件。
- **页面与备注分离**：transition/emphasis/if-asked 写入真实 notes part，不复述页面文本。
- **可执行质量门禁**：JSON schema 与语义校验、数值单位 token 核对、图表编号交叉核对、PPTX 结构与可编辑性检查、排版风险检查。
- **真实渲染与来源链**：LibreOffice/环境 renderer/本机 PowerPoint 导出 PDF，Poppler 生成逐页 PNG；记录 renderer、PPTX/PDF 哈希和字体嵌入。未逐页查看 PNG 时视觉项为 not-run。
- **失败诚实降级**：输入、OCR、字体、裁剪、占位不足、模板差异与渲染异常进入 uncertainty/change_log；状态不可通过手工参数绕过门禁。

包装包含 12 个 Python 脚本、4 个 JSON schema/模板以及操作文档、最小调用示例和维护说明。所有提交文件为 UTF-8 文本，不包含固定案例、平台白板或二进制 PPT/PDF。

## 输入输出与适用条件

输入以实际 case.json 为准。每个案例提供源文件哈希、完整原始 output_contract 字段、已完成状态、来源、限制、修改记录及复现性 JSON。缺少必要证据或软件时输出仍有 result.json，但为 partial/failed，并指明未完成的步骤。

支持 build-from-scratch 和同源模板上的 edit/adapt。不同模板须先通过真实 Office 应用模板再进入无损编辑。OCR 公式不自动转为可信文字，复杂动画/嵌入对象不能完全靠 python-pptx 重建。

# 好效果

## 可验证的途径增益

相对不加载本 Skill 的通用 Agent，本作品增加可被执行和复核的步骤，而不是只增加“请注意科学性”的提示：

| 普通流程容易遗漏的检查 | 本作品的实际机制与证据 |
|---|---|
| 每页“大致来自论文”，但不能回查 | source_id+PDF 页码隔离引文；evidence 与 plan 精确比对；数字单位核查报告 |
| 图号有引用，图面/crop 可能不对 | 原页渲染、原始编号、视觉 crop、图注与逐页 PNG 复核 |
| 新建空白页，模板风格漂移 | master/layout/partname 盘点和实际 layout 精确校验 |
| edit 重建全部页，保留页细节丢失 | 原页全集划分；未修改页 XML/关联部件哈希比较 |
| notes 缺失或复述页面 | 三段式 notes 独立生成与实际 notes part 检查 |
| PPTX 能保存，PDF 是旧文件或换机崩版 | 每次全新渲染，PDF/PNG 页数与字体检查、PPTX/PDF 哈希一致性 |
| 声称“复现”，实际只是复制文件 | 独立第二计划才计算 repeat diff，否则明确 not-run |

这些是本方案提供的流程能力，不等同于经平台测得的性能分数。正式“基础 Agent—Skill Agent”质量、时间与人工修改增益应以相同论文、模板、软件版本和页数限制的组织方对照结果为准；本提交不虚构对照分数或提升百分比。

## 本地验证

开发小样明确标注 synthetic，位于提交目录之外。新建模式完成了输入哈希、4 页 PDF 文本/页面图抽取、实际模板盘点、JSON 契约与来源校验、4 页可编辑 PPTX、0 error/0 warning 结构检查，以及 Microsoft PowerPoint 真实导出的 4 页 PDF 与 4 张 PNG。首次逐页预览发现结果图 crop 过紧，回到裁图阶段修正并重新执行闭环；第二次全部页面查看后视觉检查通过。本机没有 pdffonts，因此使用经授权安装的 PyMuPDF 1.26.7 直接检查实际字体对象，3 个字体对象均有嵌入字体程序，export_check=pass。finalize 的契约字段检查通过，最终 result.json=success，critical_failures 为空。

编辑模式进一步验证了 4 页到 3 页的适配：一页仅更新标题、两页保留、一页按任务测试删除；两个保留页的 slide XML 与关联部件哈希不变，真实渲染和逐页查看通过。不存在的论文引文与重复 original_page 两个负例均被计划校验拒绝。具体边界见 `VALIDATION.md`；小样和二进制运行产物不放入提交包。无平台固定案例结果或独立第二规划时，本说明不声称平台分数或复现完成。

## 复用价值

四份 JSON 接口、页级叙事规则、证据映射规则、模板处理指南、检查和最终封装脚本均可独立复用。方法适用于不同学科，因为主线由实际论文决定而非预制页序；维护者更换 schema 后必须同步验证器、生成器、文档并重跑真实渲染小样。
