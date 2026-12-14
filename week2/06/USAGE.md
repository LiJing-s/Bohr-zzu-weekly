# 使用、依赖与维护

## 安装与加载

本目录是一个可移植 Agent Skill，入口为 `SKILL.md`。评测方把目录内容装在 `/skills/weekly-skill`，由 Agent 根据 frontmatter 的触发语境加载；其他支持 Skills 的环境可将同一目录放到自己的 Skill 扫描根。

目录同时是工作副本，不需要编译，不生成固定案例答案。`GITHUB_URL.txt` 在用户提供公开 GitHub 链接后写入，第一行为无需登录可打开的仓库/目录链接；第二行可选填作品在仓库内的相对路径。

## 运行依赖

| 组件 | 要求与用途 |
|---|---|
| Python | 3.10 及以上；脚本使用显式输入/输出路径及 UTF-8 JSON |
| python-pptx | 1.0 及以上、2.0 以下；本地验证版本 1.0.2。读取母版、写入可编辑 PPTX/notes、结构检查 |
| Pillow | 随 python-pptx 安装；读取图片比例。本地验证版本 12.3.0 |
| JSON Schema | 无强制第三方依赖。存在 jsonschema 时使用 Draft202012Validator；否则用 `scripts/simple_json_schema.py` 校验本提交 schema 实际使用的关键词 |
| Poppler | pdftotext、pdfinfo、pdftoppm、pdfimages；字体嵌入实测优先 pdffonts |
| PDF 字体后备检查 | pdffonts 缺失时可用 PyMuPDF 检查实际字体对象与内嵌字体程序；本地验证 1.26.7。两者都缺失时返回未验证 |
| Office renderer | LibreOffice headless，或资源清单指定的 office-renderer；Windows 可用本机 PowerPoint COM 渲染 |
| OCR/font tools | 只使用实际 `environment/resources.yaml` 声明的工具；OCR 需记录名称、版本、区域及人工复核 |

运行时先读实际 resources.yaml 和版本，不自动联网安装依赖，不声称未安装软件可用。安装命令仅在用户自己的开发环境按需使用：`python -m pip install "python-pptx>=1,<2"`。LibreOffice、Poppler 和 OCR 以其官方文档为准。

脚本不依赖 SciMaster 专用 API，也可以在支持 Python 与相应工具的 Codex/普通 shell 中独立执行。内部 slide 列表关系操作依赖 python-pptx 1.x API，因此升级 2.x 前需重新跑小样、保留页关系检查与真实渲染。

## 标准调用顺序

1. `inspect_inputs.py` 原样保存 case/task、输入哈希、原始 output_contract。
2. `extract_pdf.py` 每份 PDF 分页抽取文本与真实页面图；数据文件直接读取。
3. Agent 阅读实际来源形成 outline；随即写一次 partial result。
4. `inspect_template.py` 读取真实模板；edit 再扫描起始 deck。
5. Agent 按 schema 填写 deck plan 和页级证据，`validate_plan.py` 通过错误门禁。
6. `generator_template.py` 生成可编辑 PPTX、generation report 和 evidence map。
7. `check_deck.py` 检查实际 PPTX，`render_export.py` 真实导出 PDF/PNG。
8. Agent 查看全部 PNG 并回查论文，修复后重跑检查；最后 `finalize_result.py` 按 case 原契约交付。

各脚本使用 `--help` 查看完整参数。所有内容性 JSON 先在工作目录生成；输出目录只放实际存在且通过相应阶段检查的文件。脚本返回非零时先读错误/JSON 报告，不要连续盲目重试。

## 输入与输出

输入必须由实际案例给清：论文/补充材料、真实 master/layout 模板、页数/听众/时长约束、输出契约。编辑适配另需真实起始 deck。允许 PDF 文本层不完整，但 OCR 与图像审计不足会降级。

输出包括可编辑 PPTX、真实 PDF/逐页 PNG、主线、页计划、计划校验、证据映射、PPTX/渲染/字体/视觉检查、修改记录和 result.json。`result.json` 同时保留 `output_contract_original`，并逐字段记录 `contract_compliance`。未知类型或占位符不被静默覆盖。

## 复现和评价证据

- 每个输入有 SHA-256；计划校验与当前 plan 文件哈希绑定。
- result 中关键字段哈希覆盖页序、主张、要点、来源定位、layout、origin、crop、表格、备注与字体覆盖。
- 只有独立获得第二个 plan 时才输出 repeat hash/diff；单次哈希和相同文件复制都不算复现对照。
- edit keep 页比较 slide XML 与关联 notes/media/layout 部件。
- export report 记录 renderer 名称/版本、PPTX/PDF SHA-256，finalizer 防止检查后替换文件；使用外部 renderer 的 inspect-only 时，还必须提供含真实命令和输入/输出哈希的 provenance JSON。
- 页级科学与版面质量由实际来源回查和逐页 PNG 记录支持，不由“文件可打开”推断。

比较基础 Agent/手工流程时，应保持同论文、同模板、同软件版本、同页数与时限，分别记录完成页数、可证据化断言、错误引用、overflow/渲染问题、耗时与人工修改页。平台白板/固定案例结果由组织方生成，不得在本 Skill 中预制或声称分数。

## 适用范围与限制

适用于实证、方法、理论与综述论文的叙事重组，不强制学科固定页序。页级来源必须来自实际材料。对超大表格、复杂动画、SmartArt、多母版同名 layout、不同模板套用或高度定制 PowerPoint 行为，标准库可能不足：

- 同名 layout 改用 partname，不能默认第一个。
- 复杂动画/嵌入对象只能通过保留页关系保持；重写可能丢失，需用真实 Office 并复核。
- 独立目标模板先应用再编辑，不直接复制 slide XML。
- 公式为图片时保留；无 OCR 审计时不声称公式已转文字。
- pdffonts 与 PyMuPDF 均未安装或字体对象无法读取时 `fonts.all_embedded=null`，整体 export 不为 pass。
- 启发式 overflow 不是完整排版引擎，必须查看 PNG。

## 维护信息

- 版本：1.0.0（本次提交工作副本）
- root 入口：`SKILL.md`
- 生成实现：`scripts/generate_deck.py`；`scripts/generator_template.py` 是赛题命名的同等入口。
- 稳定数据接口：`assets/` 中四份 JSON 模板/schema。
- 修改规则：接口字段变更需同步 schema、校验器、生成器、USAGE 与最小示例；随后 run `check_submission.py` 及一个真实渲染小样。
- 自检：阶段 A 用 `python scripts/check_submission.py --skill-dir .`；阶段 B 额外用 `--require-github`，并在未登录浏览器实际打开链接。

## 提交之外的小样测试

开发小样应明确标 synthetic/示例并放在提交目录之外，不得把固定平台案例、白板、评分日志或预制 PPT/PDF 打入 ZIP。小样测试关注程序路径而非科学任务表现，不能替代平台三类原始案例与重复运行。
