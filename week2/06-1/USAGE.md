# 使用、依赖与维护

## 加载与适用范围

本目录是入口为 `SKILL.md` 的可移植 Agent Skill。评测目录通常为 `/skills/weekly-skill`；也可在其他支持 Agent Skill 的环境中按普通目录加载。工作副本无需编译，不含固定案例答案、平台白板或预制 PPT/PDF。

提供真实论文/材料和模板，说明听众、时长、精确页数或上限即可调用；edit-adapt 还需起始 deck 和明确的保留/修改范围。纯论文问答、审稿、论文润色或不产生演示交付物的写作不应触发。`GITHUB_URL.txt` 的首行在阶段 B 用本轮已上传、无需登录可访问的公开链接替换。

## 真实运行依赖

| 组件 | 要求与用途 |
|---|---|
| Python | 3.10 及以上；显式输入/输出路径，UTF-8 JSON |
| python-pptx | 1.0 以上、2.0 以下；本地验证 1.0.2。读取母版、可编辑 PPTX/notes 与保留页关系 |
| Pillow | 随 python-pptx 安装；本地验证 12.3.0 |
| JSON Schema | 可选。存在 jsonschema 时使用 Draft202012Validator，否则 `scripts/simple_json_schema.py` 校验四份实际 schema 所需关键词 |
| Poppler | `pdftotext`、`pdftoppm` 必需于标准提取/预览路径；`pdfimages` 可用于嵌图定位。`pdfinfo` 存在时核对 PDF 页数，没有则以实际 PNG 数回退并记录 |
| 字体嵌入检查 | 优先 `pdffonts`；缺失时可用 PyMuPDF 读取字体对象及嵌入字体程序，本地验证 1.26.7。两者都缺失时诚实保留 `all_embedded=null` |
| Office renderer | LibreOffice headless、环境清单声明的 office-renderer，或 Windows PowerPoint COM；本地验证 Microsoft PowerPoint 16.0 |
| OCR/font tools | 仅执行实际环境可用的工具，并保留版本、来源区域和审计记录 |

`scripts/preflight_runtime.py` 必须提前执行。返回 `warn` 时先解决所列缺项，不把打印发现的工具当作已测试成功。运行时不会自动联网安装依赖；本地开发确实需要时，经授权方可安装，例如 `python -m pip install "python-pptx>=1,<2"`。

脚本不依赖 SciMaster 专用 API，可在 Codex 或普通 shell 中运行。`python-pptx` 2.x 与现有关系操作不在已验证范围内，升级前需重新跑生成、keep 页关联部件和真实渲染。

## 标准流程与接口

1. `preflight_runtime.py`：发现实际工具；`inspect_inputs.py`：保存 case/task、文件哈希和原始契约。
2. **立即** `finalize_result.py --status partial`：保证早期中断仍有结构化结果，并第一次检查契约适配。
3. `extract_pdf.py`：逐份 PDF 分页抽取文本与源页面图，记录实际 `extraction_report.json`。
4. Agent 阅读实际来源，按 1.1 outline schema 形成主线和 target_pages。
5. `inspect_template.py`：读取目标模板；edit 再扫描起始 deck。
6. Agent 按 1.1 deck plan schema 填写页序、精确/最大页数、`sources[].supports` 和图像身份；`validate_plan.py --plan ... --outline ...` 同时检查大纲与计划。
7. `generator_template.py`：生成可编辑 PPTX、evidence_map 和 generation report；`check_deck.py` 检查实际文件、覆盖和 keep 页。
8. `render_export.py`：先真实渲染一次；`prepare_review_template.py` 生成带当前哈希、默认 not-run 的 review 表。
9. Agent 查看全部实际 PNG 并回查原文，填写七类逐页及六类主线复核。再以 `--plan` 和 `--visual-review` 运行 `render_export.py`。
10. `finalize_result.py`：嵌套契约适配、当前文件哈希、完整性与状态封装。真实独立第二计划提供时才增加 `--repeat-deck-plan`。

各脚本可用 `--help` 查看完整输入。命令返回非零时先读具体 stderr/JSON 报告，修最早失败阶段，而不是不带修改地重试。没有真实可选阶段产物时省略参数，不创建空报告冒充完成。

## 数据接口与输出边界

- **来源与断言**：每页每条 source 含实际页码、原句、归属和 `supports` 列表。每个 support 必须精确匹配最终页面或 notes 原句；自动核对引文、数值与图号后仍需实际科学审查。
- **图像身份**：visuals 含 source_id/PDF 页/源图 SHA-256/panel/kind/evidence_nature/crop。换源图后不重新校验和看图不能通过。
- **页型覆盖**：Question、method、result、conclusion、limitation 必须覆盖，必要时以有具体说明的合并页承载；大纲 target_pages 不得指向被删除页面。
- **编辑**：全部原页按 keep/update/delete(if any) 划分。保留页可包含原本空白 notes，不被自动补写；`update_fields` 明确授权实际修改。
- **输出**：`{case_id}.pptx`、真实同页数 PDF/PNG、outline/deck_plan/evidence_map、plan/deck/export/generation 报告、含 reproducibility/uncertainty/change_log 的 result.json。
- **原始契约**：支持平铺字典、字段名列表及嵌套字段。`contract_values.json` 对嵌套字段使用 RFC 6901 JSON Pointer，如 `/files/pptx_path`；空键与转义保留语义。非空原值是固定字面量，不能用同类型的其他值替换；未知空值、占位符、错误类型、非法指针或不存在的路径均会产生 compliance issue。
- **复核**：`visual_review` 的 pass 必须核对当前 plan/PPTX/逐页 PNG 哈希、逐页科学/视觉项、叙事完整性和实际 reviewer 记录。原始 warning 不会消失；只有逐字匹配的真实 heuristic 布局警告可在图中确认后登记解决。

## 复现和公平对照

result 的稳定关键字段哈希覆盖页数约束、覆盖关系、页序/role/claim、断言支持、图像身份、备注、布局和编辑操作。只有独立获得第二计划才计算 repeat_status=run 和逐字段 diff；复制同一计划不算。措辞/布局变化必须如实报告为差异，不能覆盖第二计划以追求表面一致。

比较基础 Agent、本 Skill 或手工排版，应固定论文、模板、软件版本、页数上限和时限，分别记录完成页数、页级源引用正确性、数值/单位错误、overflow/渲染问题、耗时与人工返修页数。平台固定案例和白板由组织方产生，本目录不预制、不预测相应分数。

## 已知限制与维护

本工具处理实证、方法和理论/综述输入的页级转换，不依赖学科固定模板。复杂动画、嵌入对象、SmartArt、同名多母版 layouts 和跨模板套用可能需要真实 Office 专用适配；不要把标准库重写当作无损操作。OCR 公式和表格不可靠时保留图片和原始位置。过大表格需进一步分页或转换叙事，不能自动缩小到不可读。

`fonts.substitution_status=not-run` 表示没有做“模板字体—PDF 字体”逐项替换确认，不能用 null substitutions 推称“无替换”。PDF 字体嵌入和启发式 overflow 均不代替实际 PNG 复核。

- **当前工作副本版本**：2.0.0；plan/outline/evidence/export 接口 1.1。
- **主生成实现**：`scripts/generate_deck.py`；`scripts/generator_template.py` 是同等调用入口。
- **修改约束**：同步 schema、validator、generator、文档和最小示例；随后跑 build/edit/负例、真实渲染、逐页视觉检查及 `check_submission.py`。
- **阶段 A 自检**：`python scripts/check_submission.py --skill-dir .`。
- **阶段 B**：加入用户本轮上传的新公开链接后追加 `--require-github`，并在未登录情况下实际打开，不能只检查 URL 形式。
- **小样边界**：明确 synthetic 的开发样例与二进制工件放在提交目录外。真实 DeepSeek Harness、固定三案例、基础 Agent 同条件对照和最终平台分数不由本地小样替代。
