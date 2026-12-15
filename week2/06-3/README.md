# paper-to-academic-slides — 使用与方法说明

把一篇论文（PDF 或文本）转成**基于给定 PowerPoint 母版/版式**的可编辑学术汇报：每页一个主张，每页内容回溯到论文的图、表、公式或页码，讲稿备注与页面文字分离，导出 PDF/PNG 预览并记录渲染环境。

本仓库是「玻尔科学空间 AI 产品线上挑战赛」赛题 `ppt-c7b80f0d`（论文转学术 PPT）的参赛 Skill。提交包只含 UTF-8 文本文件；运行时产物（.pptx/.pdf/.png）由平台运行 Skill 生成，不在提交包内。

## 1. 适用场景与边界

| 适用 | 不适用 |
|-|-|
| 给定论文 + 给定模板 + 听众/时长/页数约束，要求可编辑演示文件 | 论文精读结论生成、科研绘图美化、学术写作润色 |
| 需要页级证据映射（每页对应论文图表/章节/页码） | 无模板约束的自由创作型幻灯片 |
| 需要讲稿备注、渲染预览、可复跑记录 | 以 ARM bundle 形式提交的任务 |

## 2. 目录结构

```
SKILL.md                      Skill 入口：输入、硬规则、六阶段流程、预算、脚本表
references/
  pipeline.md                 逐阶段流程、产物、请求预算、退出条件、status 取值
  slide-design.md             页级主张、信息密度、标题/要点/图/表写法
  template-rules.md           占位符填充、版式选择、字号与字体、长标题/多图/大表
  notes-rules.md              讲稿备注结构与禁止事项
  exceptions.md               八类异常的检测信号、处置策略与记录方式
  render-check.md             导出 PDF/PNG 的检查项与 render_record 字段
schemas/
  evidence-map.schema.json    页级证据映射的 JSON Schema
  deck-spec.schema.json       build_deck.py 输入的 JSON Schema
templates/
  evidence-map-template.json  证据映射示例
  outline-template.md         主线 → 页计划模板
  self-check.md               交付前自查清单
scripts/
  pdf_extract.py              论文页级索引（文本/图表标题/页码）与证据引用校验
  inspect_template.py         模板版式、占位符、主题字体、正文字号下限
  build_deck.py               deck_spec + 模板 → .pptx（只用占位符，写备注）
  check_deck.py               母版未改、字体、字号、溢出、图表引用一致性检查
  render_preview.py           LibreOffice → PDF → pdftoppm PNG，记录字体
  make_result.py              按 output_contract 组装 result.json
  deck_fit.py                 文本适配估算（build/check 共用）
  requirements.txt            Python 依赖与许可证
examples/minimal-example.md   最小调用示例（输出为示意）
README.md                     本文件
SUBMISSION.md                 参赛说明（好任务 / 好作品 / 好效果）
GITHUB_URL.txt                GitHub 公开链接（第一行；第二行可选相对路径）
```

## 3. 依赖与安装

### Python 包（`scripts/requirements.txt`）

| 包 | 版本 | 许可证 | 用途 |
|-|-|-|-|
| python-pptx | 1.0.2 | MIT | 读写 .pptx，依赖 lxml、Pillow |
| pypdf | ≥5,<7 | BSD | 无 pdftotext 时的 PDF 文本提取后备 |
| jsonschema | ≥4,<5 | MIT | 可选，校验 schemas/ |

```bash
python3 -m pip install -r scripts/requirements.txt
```

### 系统工具

| 工具 | 来源包 | 用途 | 缺失时 |
|-|-|-|-|
| pdftotext / pdftoppm / pdfinfo / pdffonts / pdfimages | poppler-utils | 文本提取、PNG 预览、页数与字体记录、位图抽取 | 文本提取退回 pypdf；无预览则 status=partial |
| soffice (LibreOffice) | LibreOffice | .pptx → PDF | 无预览，status=partial |

平台运行时以 `environment/resources.yaml` 列出的工具为准（题目提供 `pdf-text-tool`、`pdf-render-tool`、`office-renderer`、`font-discovery` 等），脚本按可执行文件名探测，不依赖特定安装路径。

## 4. 调用步骤

在 Agent 加载 Skill 后，按 `SKILL.md` 的六阶段执行；脚本调用如下（路径按实际运行环境替换）：

```bash
# 阶段 0：读输入与契约
python3 scripts/inspect_template.py TEMPLATE.pptx --out /app/work/template_report.json
python3 scripts/pdf_extract.py PAPER.pdf --out /app/work/paper_index/

# 阶段 2：证据映射写好后校验引用
python3 scripts/pdf_extract.py PAPER.pdf --index /app/work/paper_index/paper_index.json \
    --check-evidence /app/work/evidence_map.json

# 阶段 4：构建、检查、渲染
python3 scripts/build_deck.py --spec /app/work/deck_spec.json --template TEMPLATE.pptx \
    --evidence /app/work/evidence_map.json --out /app/work/deck.pptx
python3 scripts/check_deck.py /app/work/deck.pptx --template TEMPLATE.pptx \
    --evidence /app/work/evidence_map.json --index /app/work/paper_index/paper_index.json \
    --out /app/work/check_report.json
python3 scripts/render_preview.py /app/work/deck.pptx --template TEMPLATE.pptx --out /app/work/preview/

# 阶段 5：组装 result.json（字段来自案例的 output_contract）
python3 scripts/make_result.py --case /input/case.json --contract /app/work/contract_fields.json \
    --evidence /app/work/evidence_map.json --check /app/work/check_report.json \
    --render /app/work/preview/render_record.json --out /app/output/result.json
```

## 5. 输入与输出

**输入**：案例文件（`case_id`、论文、模板、听众/时长/页数、`output_contract`）、`task.md`、模板 `.pptx`、论文 PDF。脚本另读两份由 Agent 写出的中间文件：`evidence_map.json`（页级证据映射，`schemas/evidence-map.schema.json`）和 `deck_spec.json`（页面内容，`schemas/deck-spec.schema.json`）。

**输出**（`/app/output`）：

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 可编辑演示文件；母版、版式、主题与模板一致；每页带备注 |
| `preview/deck.pdf`、`preview/slide-NN.png` | 真实渲染的预览 |
| `evidence_map.json` | 每页的 claim、source_refs（图/表/章节/页码 + 原句）、key_facts、备注计划 |
| `storyline.md` | 问题、空白、核心思路、关键结果、限制、结论 |
| `render_record.json` | LibreOffice 版本、页数比对、PDF 内嵌字体、本机缺失的主题字体 |
| `check_report.json` | 母版是否改动、字体/字号/溢出、图表引用一致性 |
| `result.json` | 含 `output_contract` 全部字段与 `case_id`，status / uncertainty / change_log |

## 6. 关键方法

1. **证据先于页面**：`build_deck.py` 拒绝构建没有证据记录或没有 `source_refs` 的页面；`pdf_extract.py --check-evidence` 把每条引用解析到论文索引中的图表标题、章节或页码。
2. **只填占位符**：页面由模板版式创建，标题/正文/图片/表格进入既有占位符；母版、版式、主题 XML 不被改写，`check_deck.py` 用二进制比对验证（`master_modified`）。
3. **主题字体、尺寸微调**：不设置字体族；标题仅在继承字号放不下时按 44→40→36→32→28 pt 逐级下调且不低于下限，并记入构建日志；正文字号由母版继承。
4. **备注分离生成**：备注在页面文字定稿后单独写出，`check_deck.py` 对"备注逐字包含全部要点"的情况告警。
5. **数字逐字**：`key_facts` 要求 `verbatim: true`，否则必须给出改写说明；检查器核对每个值出现在页面或备注中。
6. **渲染即验证**：每次重建后重新导出 PDF/PNG，`render_record.json` 记录页数是否一致、PDF 实际内嵌字体、本机缺失的主题字体。

## 7. 本地试跑记录（脚本级）

环境：Python 3.12.4，python-pptx 1.0.2，pypdf 6.10.2，LibreOffice（soffice），poppler-utils；Linux x86_64。

输入：arXiv 1706.03762（15 页，含 Figure 1–5、Table 1–4）；模板为 python-pptx 默认母版（Title Slide / Title and Content / Picture with Caption 等版式），含 1 张示例页用于验证"清除示例页"。

| 步骤 | 耗时 | 结果 |
|-|-|-|
| `pdf_extract.py` | 0.3 s | status=ok，15 页，9 条图表标题（Figure 1–5、Table 1–4） |
| `inspect_template.py` | 0.3 s | 11 个版式，正文字号下限 32 pt，主题字体 Calibri |
| `--check-evidence` | <0.1 s | 5 页证据记录，0 错误 |
| `build_deck.py` | <1 s | 5 页；4 页标题自动降字号（44→28/36 pt）并记录 |
| `check_deck.py` | <1 s | 0 错误；4 条告警（tight_fit、表格标题文本框） |
| `render_preview.py` | 4.4 s | status=ok，PDF 5 页 = PPT 5 页，5 张 PNG；本机缺 Calibri（记录，未改主题） |

试跑中发现并修复的问题：模板图片占位符自带裁切导致论文图被截断（现重置裁切并等比适配）、默认表格行高过大（现按行数压缩）、重复渲染残留旧 PNG（渲染前清理）。脚本总耗时约 7 s，不消耗模型请求；模型请求只用于写 storyline、evidence_map、deck_spec、notes 和补全 result.json。

## 8. 限制

- 文本溢出为字符宽度估算，最终以渲染 PNG 为准；`tight_fit` 告警需人工看图确认。
- 章节标题识别为启发式（编号 + 标题行），未识别时 `section` 引用退回页码。
- 表格样式使用 python-pptx 默认样式（取主题色），不复制模板自带表格样式。
- 中文字体依赖主题的东亚字体设置；主题未设置时由渲染器默认字体代替，并记录在 `uncertainty`。
- 矢量图无法用 `pdfimages` 抽取时，需整页渲染后裁切或改为 `reference_only`。

## 9. 失败处理与自查

异常处置见 `references/exceptions.md`（加密 PDF、无文本层、公式为图片、图无法抽取、占位符不足、字体缺失、页数超限、预算不足、契约字段不明）。交付前逐项核对 `templates/self-check.md`。

## 10. 维护

- 修改 `build_deck.py` 后务必用同一模板重跑 `check_deck.py`，确认 `master_modified` 为 0。
- `schemas/*.json` 变更需同步 `templates/evidence-map-template.json` 与 `references/pipeline.md`。
- 联系方式与更新记录见 `SUBMISSION.md`。
