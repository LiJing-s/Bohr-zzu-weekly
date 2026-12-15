# 异常识别与处置

每类异常给出：如何识别（哪个报告的哪个字段）、如何处置、如何在结果中如实记录。原则：先保证有可用的部分结果，再处理异常；不得用默认模板或编造内容掩盖问题。

| # | 异常 | 识别方式 | 处置 | 记录 |
|-|-|-|-|-|
| 1 | 模板没有任何版式 | `template_report.json` → `issues` 含 "template has no layouts" | 不构建；说明模板不可用 | `result.json.status = failed`，`status_notes` 写明 |
| 2 | 模板文件打不开 | `inspect_template.py` 抛出异常 | 检查路径与扩展名；仍失败则停止 | 同上 |
| 3 | 请求的版式不存在 | `build_report.json` → `layout_selection = first_layout_fallback` 或 `requested_name` 缺失 | 改为 `kind` 自动选择或指定存在的版式名 | `deviations` 已记录 |
| 4 | 版式无标题占位符 | `deviations` 含 "layout has no title placeholder" | 标题放文本框 | `placeholders_filled[].inherited = false` |
| 5 | 版式无正文占位符 | `deviations` 含 "layout has no body placeholder" | 正文放文本框（版心矩形） | 同上 |
| 6 | 正文超出占位符 | `body_fit.fits = false` | 已自动按最小字号 + 续页分流 | `deviations` 含 "moved to N continuation slide(s)" |
| 7 | 标题过长 | `title.size_pt` 小于继承字号 | 已按阶梯缩小；若仍过长，在 plan 中改短标题 | `title.size_pt` |
| 8 | 图片文件缺失 | `deviations` 含 "figure file not found" | 跳过该图；核对路径是否相对 `--figures` | `deviations` |
| 9 | 图片格式不支持 | `build_deck.py` 抛出异常（python-pptx 无法识别） | 转为 PNG 后重试 | `status_notes` |
| 10 | 主题缺少中文字体 | `template_report.json` → `issues` 含 "no East Asian minor font" | 继续构建；渲染时由系统字体回退 | `render_report.json` 的 `font_check` |
| 11 | 字体缺失/被替换 | `render_report.json` → `font_check` 为 `substituted` 或 `metric_compatible_substitute` | 记录替换字体；若影响版式，在 plan 中减少文字量 | `result.json.rendering_check` |
| 12 | 导出失败 | `render_check.py` 返回非 0，`steps.soffice_pdf.returncode ≠ 0` | 保留 pptx；检查 soffice 是否存在 | `status = partial`，附 soffice 输出 |
| 13 | PDF 页数与幻灯片数不一致 | `render_report.json` → `issues` 含 "PDF has N pages" | 重跑导出；仍不一致则记录 | `rendering_check.issues` |
| 14 | 页面标题未出现在 PDF | `pages[i].title_text_found_in_pdf = false` | 检查是否被裁切或字体缺字；调整 plan 后重跑 | `pages[i].flag` |
| 15 | PDF 页图片数少于幻灯片图片数 | `pages[i].flag = fewer images...` | 检查图片链接是否失效 | 同上 |
| 16 | 材料缺页/缺图 | 阅读材料时发现引用的图表不存在 | 不补造；该页只写材料中存在的内容 | `uncertainty` / `status_notes` |
| 17 | 无法判断的内容 | 材料表述模糊或相互矛盾 | 写出两种解读，不替读者下结论 | `uncertainty` |
| 18 | 运行时间/请求预算耗尽 | 接近预算上限 | 立即运行 `make_result.py --status partial` 保存已有结果 | `status = partial`，`status_notes` 写明未完成部分 |
| 19 | python-pptx 未安装 | `import pptx` 失败 | `pip install python-pptx`；无网络时记录 | `status = failed` 或 `partial` |

## 状态约定

- `success`：pptx、PDF、PNG、result.json 全部产出且渲染核对无阻断性问题。
- `partial`：有可用产物，但存在材料缺失、无法判断、图片缺失、字体替换或导出核对问题；`status_notes` 分别列出"材料缺失""无法判断""运行失败"三类。
- `failed`：没有可用的 pptx（模板不可用、依赖缺失、构建异常）。
