# weekly-skill — 论文 → 页级规格驱动、证据可追溯、模板约束的学术演示稿 Skill

参赛作品。赛题：玻尔科学空间 AI 产品线上挑战赛 · `ppt-6ad93034` 学术 PPT 生成与编辑（ARMI:2611.000074v3）。

> 版本 1.1.0（v2）。相对 1.0.0 的改动见 `CHANGES.md`：新增六类要素覆盖检查、模板完整性证明、编辑模式 replace 清除旧视觉、按占位符组成的布局回退、运行/请求预算记录。

## 1. 用途与适用条件

把论文（PDF）或研究材料按给定母版/布局模板组织成可编辑的学术演示稿：每页一个主张、2–4 条要点、论文原图裁剪或
原生可编辑图表、讲稿备注，并为每页保留证据定位（页码 / 图表 / 章节 / 逐字引文）。也可对给定起始稿做局部编辑
（压缩、翻译、换受众、增删页、重排），指令未涉及的页保持原样并自动核验。

| 适用 | 不适用 |
|---|---|
| 有可读论文/材料 + 模板（或起始稿）的组会、开题、答辩、评审、基金汇报 | 论文精读与文献综述本身 |
| 要求「数字、图表、引用与原文一致」且「导出后版式不塌」的场景 | 科研绘图的数据可视化算法研发 |
| 综述、实验、理论类论文；中英文；扫描版 PDF（配合环境 OCR） | PPT 软件开发、文字润色 |
| | 没有任何可读材料的情形（如实报告 failed） |

## 2. 目录与依赖

```text
weekly-skill/
├── SKILL.md                 主指令：规格驱动流程（intake → 读源 → 写 pages.json → build → verify → render → fix → package）
├── references/              spec-format / page-roles / evidence-rules / editing / render-review / failure-playbook
├── scripts/
│   ├── pg_intake.py         读取真实 case.json、task.md、输入文件与模板布局；列出 output_contract 字段
│   ├── pg_paper.py          PDF → 逐页文本、题注索引与按题注定位的图裁剪、数字索引
│   ├── pg_build.py          pages.json → .pptx（只填模板占位符；原生图表/表格；备注含证据；编辑操作；build_log）
│   ├── pg_verify.py         实际 pptx 逐页对照规格：标题/要点/视觉/备注证据/数字逐字/keep 页未变 → page_check.json + evidence_map.md
│   ├── pg_render.py         LibreOffice 导出 PDF/PNG，检查空白页、贴边墨迹、越界形状、缺失字体
│   └── pg_package.py        组装 result.json（含 output_contract 全部字段）、复制产物、CHANGELOG、UNCERTAINTY、versions
├── examples/minimal.md      最小调用示例（示意，非正式案例）
└── README.md / SUBMISSION.md / GITHUB_URL.txt
```

依赖：Python 3.8+、`python-pptx`、`Pillow`；poppler（`pdftotext`、`pdftoppm`、`pdfinfo`）；LibreOffice（`soffice`）。
评测环境已提供对应工具（scientific-python、pdf-text-tool、pdf-render-tool、office-renderer、font-discovery）；
本地复跑：`pip install python-pptx pillow`，并安装 poppler-utils 与 libreoffice。

## 3. 调用步骤

评测时 Skill 安装在 `/skills/weekly-skill`，由官方 DeepSeek Harness 在固定案例上运行；输入 `/input/case.json`、
`/input/task.md` 与材料；工作目录 `/app/work`；产物写入 `/app/output`。

| 步骤 | 命令 | 产物 |
|---|---|---|
| 0 intake | `pg_intake.py --case … --task … --inputs /input` | `intake.json`：案例字段、contract 字段、模板布局 |
| 1 读源 | `pg_paper.py --pdf …` | `paper/pages.jsonl`、`figures.json`（含裁剪）、`numbers.json`、`index.json` |
| 2 写规格 | Agent 阅读 → `pages.json` | 每页：角色、主张、要点、证据（页/定位/引文）、视觉、讲稿 |
| 3 构建 | `pg_build.py --spec pages.json --out v1/deck.pptx` | `deck.pptx`、`build_log.json`（规格页 ↔ 幻灯片映射） |
| 4 核验 | `pg_verify.py --spec … --deck … --out v1` | `page_check.json`（逐页比对 + 六类要素覆盖 + 模板完整性）、`evidence_map.md`；不通过则改规格重建 |
| 5 渲染 | `pg_render.py --deck … --out v1` | `deck.pdf`、`slide-N.png`、`render_report.json` |
| 6 打包 | `pg_package.py --case … --version vN --change-log …` | `result.json`（含 coverage、template_integrity、run/budget）、产物副本、`CHANGELOG.md`、`UNCERTAINTY.md`、`versions/` |

中途先用 `pg_package.py --status partial` 保存一份诚实的中途产物。

## 4. 关键方法

- **页级规格（页级金标准）作为单一事实来源**：Agent 先从论文写出逐页规格，构建器只实现规格，核验器再把实际 pptx
  逐页与规格比对。规格、成品、证据映射三者始终一致，评审可拿规格对照成品逐页复核。
- **证据映射与数字逐字核对**：每页必须带 `{page, locator, quote}`；核验器把页面上的每个数值与所引页原文逐字比对，
  未命中的数值阻止 `all_pass`，杜绝按印象取整。
- **模板约束填充**：只在既有布局占位符内写入，克隆段落以保留项目符号与字体；不设字体名、不改母版/主题；
  文本超高先缩字号至 12pt 再报告溢出。
- **图表来源分层**：论文原图按题注几何定位裁剪（记录页码与裁剪框）；仅当数值来自同一表/句时才重绘为原生可编辑图表并标注来源；
  无法裁剪的图只引用不描述。
- **六类要素覆盖与模板完整性**：核验器按题目评分点逐项检查论文主线（thesis + 问题/结果/局限页）、页结构、图表引用、叙事顺序、模板约束、导出渲染；
  并把成品的 slideMasters / slideLayouts / theme XML 与模板逐字节比对，用证据而非口头声明证明母版未被改动。
- **导出渲染检查**：真实 LibreOffice 导出 + 逐页栅格化，自动检测空白页、贴边墨迹、越界形状、缺失字体，再由 Agent 目视确认。
- **编辑模式与版本**：`keep / replace / delete / insert` 只在指令涉及的页上操作，`replace` 清除该页旧图片/图表后再放新视觉，删除页同时释放关系；核验器对所有显式与隐式 keep 页
  做与原稿的逐字比对；每轮一个版本目录，`page_diff.md` 按原页号对齐，可回退。

## 5. 输出与完成标准

| 产物 | 内容 | 完成标准 |
|---|---|---|
| `<case_id>.pptx` | 可编辑演示稿：主张、要点、图表、备注、来源行 | 能围绕论文主线讲清；母版/主题未改动 |
| `pages.json` | 页级规格 | 每页一个主张、2–4 要点、证据齐备 |
| `page_check.json` / `evidence_map.md` | 成品 vs 规格逐页核验；页 → 证据；数字核对 | `all_pass`，或未通过项已列入不确定性 |
| `<case_id>.pdf` + `previews/*.png` | 真实渲染导出件 | 可打开；无空白页、无贴边溢出 |
| `result.json` | case_id、output_contract 全部字段、状态、检查结果、不确定性、改动记录 | 字段齐全；状态诚实 |
| `CHANGELOG.md`、`versions/`、`page_diff.md` | 版本与逐页 diff | 可复核、可回退 |

## 6. 限制与已知问题

- 图裁剪基于题注几何的启发式（图在题注上方、按栏宽/通栏判定，正文行按长度与段落连续性识别），复杂排版可能裁错；
  此时规定弃用裁剪、改为文字引用并记入不确定性。
- 文本溢出为估算，最终以渲染预览目视为准。
- 扫描版 PDF 依赖环境 OCR；OCR 文本标注来源，数字需对照页面图像核验。
- 字体缺失时 LibreOffice 替换字体；Skill 不改模板字体，只报告并检查字形。
- 预算 64 次模型请求 / 900 秒；超过约 45 次请求或 600 秒即转入保存部分产物。

## 7. 失败处理与自查

- 输入不可读、模板缺失、图不可裁、图表创建失败、渲染失败：分别记录到 `build_log.json` / `render_report.json` /
  `UNCERTAINTY.md`，状态置为 `partial` 或 `failed`，不补造数据。
- 自查：`page_check.all_pass`；`render_report.ok`；预览目视；`result.json` 含全部 contract 字段；提交包只含文本、无凭证。

## 8. 示例

`examples/minimal.md`（合成输入，仅示意接口）。
