# 异常识别与处置

原则：先保证有可用的部分结果，再处理异常；不得用默认模板、编造内容或静默跳过来掩盖问题。状态约定：`success`（产物齐全且核对无问题）、`partial`（有可用产物，但存在材料缺失、无法判断、图片缺失、字体替换或核对问题）、`failed`（没有可用 pptx）。`status_notes` 分别写"材料缺失""无法判断""运行失败"三类。

| # | 异常 | 识别 | 处置 | 记录位置 |
|-|-|-|-|-|
| 1 | 计划字段/证据不全 | `plan_check` 错误（非图片类） | 改 `deck_plan.json` 后重跑 | `work/plan_check.json` |
| 2 | 图片文件缺失 | `plan_check` 错误含 "figure file not found" | 继续构建，不放该图 | `status_notes`"材料缺失"，`deviations` |
| 3 | 图号错序 | `plan_check` "figure number … out of sequence" | 改图注编号 | 同上 |
| 4 | 模板没有任何版式 | `template_contract` 返回非 0，`issues` 含 "no layouts" | `failed`；不改用默认模板冒充 | `result.template_application.template_issues` |
| 5 | 模板文件打不开 | `template_contract` 抛异常 | 检查路径与扩展名；仍失败则 `failed` | `pipeline_log.json` |
| 6 | 请求的版式不存在 | `layout_selection = first_layout_fallback` | 改用存在的版式名或删去 `layout` 字段 | `build_report.json` |
| 7 | 版式无标题/正文占位符 | `deviations` 含 "no title placeholder" / "no body placeholder" | 文本框替代；核对器标记未继承 | `checklist.md` |
| 8 | 正文超出占位符 | `body.split_across_slides > 1` | 已按最小字号续页 | `build_report.json` |
| 9 | 标题过长 | `title.size_changed = true` | 已按阶梯缩小；仍过长则允许 2 行 | `title.size_pt` |
| 10 | 图文放不下同页 | `figures_moved_to_own_slide = true` | 图已另起一页 | `deviations` |
| 11 | 图片区过小 | `deviations` 含 "figure area too small" | 图片跳过并记录 | `deviations` |
| 12 | 图片格式不支持 | `build_deck` 抛异常 | 转 PNG 后重试 | `status_notes` |
| 13 | 主题缺中文字体 | `template_contract.issues` 含 "no East Asian minor font" | 继续；渲染由系统字体回退 | `render_report.font_check` |
| 14 | 字体缺失/替换 | `font_check` 为 `substituted` 或 `metric_compatible_substitute` | 记录；等宽替代单独标注 | `result.rendering_check` |
| 15 | 导出失败 | `render_check` 返回非 0 | 保留 pptx，`partial` | `rendering_check.issues` |
| 16 | PDF 页数与幻灯片数不一致 | `render_report.issues` 含 "PDF has N pages" | 重跑导出；仍不一致则记录 | 同上 |
| 17 | 页面标题未出现在 PDF | `pages[i].flag = title text missing` | 检查裁切或缺字，改计划后重跑 | `checklist.md` / `render_report` |
| 18 | 核对器报告问题 | `verify_deck` 返回非 0 | 按 `checklist.md` 逐条修正后重跑 | `output/checklist.md` |
| 19 | 运行预算将尽 | 接近 64 次请求或 900 秒 | 立即 `run_pipeline.py` 保存部分结果 | `partial` + `status_notes` |
| 20 | python-pptx / Pillow 未安装 | `import pptx` 失败 | `pip install python-pptx`；无网络则记录 | `failed` 或 `partial` |
| 21 | 材料缺页/缺图、表述矛盾 | 阅读材料时发现 | 不补造；写出两种解读 | `uncertainty` |
