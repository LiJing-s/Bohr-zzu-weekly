# 使用、依赖与复现

## 安装与调用

将本目录作为 Skill 安装；Agent 根据 `SKILL.md` 的 description 在学术汇报生成或编辑任务中调用。运行时从 Skill 实际安装目录解析 `scripts/` 与 `references/`，不要复制到个人绝对路径。

完整流程：清点输入 → 抽取并检查源材料 → 填写 goal/audience/outline → 两次规划与 diff → 证据映射和问答 → 按模板生成 PPTX → 导出 PDF/PNG → 技术与视觉检查 → finalize。

## 依赖

- Python 3.10+；标准库用于 JSON、哈希、子进程和文件检查。
- `python-pptx` 1.0+：PPTX 读取、模板继承、文本与备注写入。
- `PyMuPDF` 1.23+：PDF 按页抽取、真实 PDF 页面渲染与字体对象检查。
- `Pillow` 10+：contact sheet；缺失时仍可逐页查看 PNG。
- XLSX 由标准库直接读取原始单元格值，无需 `openpyxl`；日期、数字与显示格式必须结合实际工作表复核。CSV/TSV 按 UTF-8 文本读取。
- PDF 渲染后端二选一：LibreOffice/`soffice`，或 Windows PowerPoint COM。其他环境可使用题面提供的 office-renderer，但必须产生本次 deck 的真实 PDF 与逐页 PNG。

不自动安装依赖。缺少依赖时保留已完成的规划与源文件，明确记录失败环节；不得把未运行写成通过。

## 路径与产物

默认评测路径为 `/input`、`/app/work`、`/app/output`。工作缓存包括原始文件哈希、按页文本、PDF 页面图、两次 plan 与 diff。交付目录包括：

- `{case_id}.pptx`、`{case_id}.pdf`、`{case_id}_pages/page-*.png`；
- `goal.json`、`audience_profile.json`、`outline.json`、`deck_plan.json`、`evidence_map.json`、`qa_prep.json`、`export_check.json`；
- `render_manifest.json`、`reproducibility.json`、`result.json`。

`result.json` 同时保留 `output_contract` 原对象/数组，并在顶层包含其全部字段。字段值只能指向真实产物；无法交付时为 `null` 并在 `uncertainty` 中解释。

## 可复核性

- 来源：`source_manifest.json` 记录原路径、SHA-256、页级定位与抽取状态。
- 内容：每页 `evidence_ids` 连接到精确引文、原编号和 PDF 页码。
- 取舍：`selection_log` 区分 main/backup/omitted。
- 重复性：`reproducibility.py` 对两次规划中的目标、听众、页序、主张和证据定位作规范化语义哈希与逐字段 diff；完整措辞/布局差异另存。报告如实记录方法范围，复制同一语义计划的材料化测试不算两次 Agent 规划。
- 审核状态：首次检查后实际查看全部渲染页并核对全部证据/QA，填写两项审核记录，再运行一次检查；deck、来源、证据、QA 或渲染组哈希变化会使旧审核失效。
- 导出：`render_manifest.json` 记录实际后端、命令结果、PDF 页数、PNG 与字体状态。

## 适用范围与不适用情况

适用于已有科研材料的组会、答辩、评审、论文转 PPT 和既有 deck 编辑。它不负责产生新实验、新文献或新科学结论，不代替论文精读与科研绘图，也不应在缺少全部源材料时伪造完整汇报。

## 自查

```bash
python scripts/self_check.py --skill-dir .
```

自检会验证文本资源限制、frontmatter、JSON 资源、脚本编译，并在临时目录生成**合成示例**测试 create/update、证据 quote、QA、重复性和真实的可编辑文本。只有检测到渲染后端时才测试 PDF/PNG；跳过渲染不等于渲染通过。正式案例质量仍须在每次运行时按源材料复核。
