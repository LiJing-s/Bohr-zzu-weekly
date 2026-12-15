# weekly-skill — 论文 → 证据可追溯、模板约束的学术演示稿 Skill

参赛作品，赛题：玻尔科学空间 AI 产品线上挑战赛 · `ppt-6ad93034` 学术 PPT 生成与编辑（ARMI:2611.000074v3）。

## 1. 用途与适用条件

把一份论文（PDF）或研究材料，按给定的母版/布局模板（.pptx）组织成一版**可编辑**的学术演示稿：
每页一个主张、2–4 条要点、论文原图裁剪或原生可编辑图表、逐页讲稿，并为每页保留**页级证据映射**
（页码 / 图表 / 章节 + 逐字引文）。也支持对给定起始演示稿做**局部编辑**（压缩、翻译、换受众、
增删页、重排），未涉及的页保持原样，并输出逐页 diff 与版本记录。

| 适用 | 不适用 |
|---|---|
| 有可读取的论文/材料 PDF + 模板（或起始稿）的组会、开题、答辩、评审、基金汇报 | 论文精读与文献综述本身 |
| 需要「数字、图表、引用与原文一致」且「导出后版式不塌」的场景 | 科研绘图的数据可视化算法研发 |
| 综述、实验、理论类论文；中英文 | PPT 软件开发、文字润色 |
| 扫描版 PDF（需配合环境 OCR 工具，文本标为 OCR 来源） | 没有任何可读材料的情形（Skill 会如实报告 failed） |

## 2. 目录与依赖

```text
weekly-skill/
├── SKILL.md                    主指令：触发条件、端到端流程、预算、诚实状态规则
├── references/                 按需加载的规则文档（plan schema、页序规划、证据映射、模板规则、编辑模式、渲染检查、排错）
├── scripts/
│   ├── inspect_case.py         读取真实 case.json / task.md / 输入文件与模板布局
│   ├── extract_source.py       PDF → 逐页文本、图表题注索引、图裁剪、数字索引（PyMuPDF 或 poppler）
│   ├── build_deck.py           plan.json → .pptx（仅填充模板占位符；原生图表/表格；备注含证据；编辑模式 + 逐页 diff）
│   ├── render_check.py         LibreOffice 导出 PDF/PNG，检查空白页、贴边溢出、越界形状、缺失字体
│   └── write_result.py         汇总 result.json（含 output_contract 全部字段 + case_id）、证据映射、数字逐字核对、版本与不确定性
└── examples/minimal-call.md    最小调用示例（示意，非正式案例）
```

运行依赖：Python 3.8+，`python-pptx`、`Pillow`；PDF 解析用 PyMuPDF 或 poppler（`pdftotext`/`pdftoppm`/`pdfinfo`）；
渲染用 LibreOffice（`soffice`）。评测环境已提供 scientific-python、pdf-text-tool、pdf-render-tool、office-renderer、
font-discovery 等工具；本作品只调用上述命令行接口，不依赖作者的个人文件或手工步骤。
安装（如本地复跑）：`pip install python-pptx pillow`，并安装 poppler-utils 与 libreoffice。

## 3. 调用步骤

评测时 Skill 安装在 `/skills/weekly-skill`，由官方 DeepSeek Harness 在固定案例上运行；输入为
`/input/case.json`、`/input/task.md` 及案例材料；工作目录 `/app/work`，产物写入 `/app/output`。

1. **Intake**：`inspect_case.py` 读取真实案例与模板布局清单；Agent 通读 task.md / case.json，判定 new / edit 模式与页数、受众、语言约束。
2. **Extract**：`extract_source.py` 产出逐页文本、题注索引（含图裁剪）、数字索引；Agent 实际阅读页面与图。
3. **Plan**：Agent 写 `plan.json`（每页一个主张、≤4 条要点、每页 sources 含页码/定位/逐字引文、讲稿 60–120 字）。
4. **Build**：`build_deck.py` 只填充模板既有占位符，不碰母版与主题字体；插入图裁剪或原生图表；写入备注与来源行；随即用 `write_result.py --status partial` 先保存一份诚实的中途产物。
5. **Render**：`render_check.py` 导出 PDF/PNG 并自动检查；Agent 打开预览用眼睛确认版式。
6. **Fix**（≤2 轮）：按渲染问题裁剪要点、调整布局，产出 v2/v3，并记录改动原因。
7. **Result**：`write_result.py` 生成 `result.json`（case_id + output_contract 全字段）、`.pptx`、PDF、previews、`evidence_map.json/.md`（含数字逐字核对）、`render_report.json`、`CHANGELOG.md`、`versions/`、`UNCERTAINTY.md`。

人工复跑（本地）：

```bash
export SKILL_DIR=$(pwd) WORK=./work OUT=./output
python3 $SKILL_DIR/scripts/inspect_case.py --case ./case.json --task ./task.md --inputs ./input --work $WORK
python3 $SKILL_DIR/scripts/extract_source.py --pdf ./input/paper.pdf --work $WORK
# 写 $WORK/plan.json（格式见 references/plan-schema.md）
python3 $SKILL_DIR/scripts/build_deck.py --plan $WORK/plan.json --out $WORK/v1/deck.pptx --template ./input/template.pptx --work $WORK
python3 $SKILL_DIR/scripts/render_check.py --deck $WORK/v1/deck.pptx --out $WORK/v1/render
python3 $SKILL_DIR/scripts/write_result.py --case ./case.json --work $WORK --output $OUT --plan $WORK/plan.json --deck $WORK/v1/deck.pptx --render-dir $WORK/v1/render
```

## 4. 关键方法

- **页级主张 + 叙事角色规划**：`references/page-planning.md` 定义 14 种页面角色、密度规则（≤4 条、≤22 词）、
  排序规则（问题→方法→结果→讨论→局限→结论）与受众/语言适配，解决「整段塞进文本框」的失败模式。
- **证据映射与数字逐字核对**：每页每条要点必须携带 `{page, locator, quote}`；`write_result.py` 自动把页面上
  的每个数值与所引页原文逐字比对，不匹配即列入 `evidence_map.md` 与不确定性，杜绝「按印象取整」。
- **模板约束填充**：仅在既有布局的占位符内写入，克隆段落以保留项目符号与字体；不设置字体名、不改母版/主题；
  文本超高先缩字号至 12pt 再标记溢出风险。
- **图表来源分层**：论文原图按题注定位裁剪（记录页码与裁剪框）；仅当数值来自同一表/句时才重绘为原生可编辑图表并标注来源；
  位图无法取数时只引用不描述。
- **导出渲染检查**：真实 LibreOffice 导出 + 逐页栅格化，自动检测空白页、贴边墨迹（溢出/裁切）、越界形状、缺失字体，
  再由 Agent 目视确认，形成「自动 + 人工」双检。
- **编辑模式与版本记录**：`keep / replace / delete / insert` 操作只在指令涉及的页上改动，输出按原页号对齐的 `page_diff.md`，
  每轮一个版本目录，可回退。

## 5. 输出与完成标准

| 产物 | 内容 | 完成标准 |
|---|---|---|
| `<case_id>.pptx` | 可编辑演示稿：页级结构、主张、图表、讲稿备注、来源行 | 能围绕论文主线讲清；母版/主题未被改动 |
| `evidence_map.json/.md` | 每页 → 论文图/表/章节/页码 + 引文 + 数字核对 | 引用准确，未改写事实；`not_found` 为空或已解释 |
| `<case_id>.pdf` + `previews/*.png` | 真实渲染导出件 | 可打开；无空白页、无贴边溢出 |
| `result.json` | case_id、output_contract 全部字段、状态、产物清单、不确定性、改动记录 | 字段齐全；状态诚实（complete/partial/failed） |
| `CHANGELOG.md`、`versions/`、`page_diff.md` | 版本与逐页 diff | 可复核、可回退 |
| `UNCERTAINTY.md` | 未核实事项及处置 | 每条可被评审据此行动 |

## 6. 限制与已知问题

- 图裁剪基于题注定位的启发式（图在题注上方、按栏宽或通栏判定），复杂排版（图注在上、多子图跨栏）可能裁错；
  此时 Skill 规定弃用裁剪、改为文字引用并记入不确定性。
- 文本溢出为估算（字符宽度近似），最终以渲染预览目视确认为准。
- 扫描版 PDF 依赖环境 OCR 工具；OCR 文本标注为 OCR 来源，数字需对照页面图像核验。
- 字体缺失时 LibreOffice 会替换字体；Skill 不改模板字体，只报告替换并检查字形。
- 运行预算 64 次模型请求 / 900 秒；超过约 45 次请求或 600 秒即转入保存部分产物的流程。

## 7. 失败处理与自查

- 输入不可读、模板缺失、图不可裁、图表创建失败、渲染失败：分别记录到 `build_report.json` / `render_report.json` /
  `UNCERTAINTY.md`，状态置为 `partial` 或 `failed`，绝不补造数据。
- 自查清单：`result.json` 是否含全部 contract 字段；`evidence_map.md` 的数字核对是否全部通过或已解释；
  `render_report.ok` 是否为 true；预览是否目视通过；提交包是否只含文本文件、无凭证。

## 8. 示例

见 `examples/minimal-call.md`（合成的 1 页 PDF + 默认模板，仅示意接口；输出中的数字均为合成值）。
