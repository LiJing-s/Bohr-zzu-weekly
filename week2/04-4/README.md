# 科研绘图 Skill：实验装置图 / 流程图 / 技术路线图 / 数据图表

把论文方法段落、装置清单、工艺描述或数据表变成**可编辑、可追溯、可复跑**的图稿：分层 SVG 源文件、嵌入字体的 PDF/PNG、逐元素来源记录和结构化 `result.json`。

本作品为"玻尔科学空间 AI 产品线上挑战赛·郑州大学分站赛"赛题 [实验装置图与技术路线图](https://play.bohrium.com/challenge/challenge-9034312d) 的参赛 Skill。`examples/` 中的材料与输出均为虚构示例，不是正式测试案例。

## 1. 方法：先抽取结构化中间表示，再布图与自检

```
材料（txt / PDF / CSV） ──模型抽取──▶ ir.json（实体 · 连接 · 步骤 · 流向，每个元素带原文引文）
        │
        ├─ validate_ir.py   引文回查、编号连续性、悬空引用、画布越界与重叠
        ├─ render_diagram.py 分层布局（最长路径分列、泳道、支路堆叠、回流绕行）→ 分层 SVG
        └─ export_figure.py  字体解析、PDF/PNG 导出、字体嵌入检查
                              ▼
                 figure.svg / figure.pdf / figure.png / provenance.json / result.json
```

模型只负责"读材料、写 IR"，布局与导出由确定性脚本完成。每个部件、步骤和连接都必须附材料中的逐字引文，校验器回到原文核对，核对失败的元素会被列出并要求修正——这把"画得像但不对"的问题变成了可自动检查的项。

## 2. 目录

```
SKILL.md                     Skill 入口：触发条件、流程、抽取规则、异常处理、输出契约、自检清单
scripts/
  dg_common.py               样式表（图元种类→颜色/线型/形状）、文本度量、引文匹配
  render_diagram.py          IR → 分层 SVG（apparatus/process/technical_route/mechanism/chart）
  validate_ir.py             结构与来源校验，输出 validation_report.json
  export_figure.py           SVG → PDF/PNG，字体解析与嵌入检查，输出 export_report.json
  build_figure.py            一条命令完成渲染+校验+导出+result.json
  check_package.py           提交包自查：文件数、大小、UTF-8、符号链接、frontmatter
templates/                   装置图 / 流程图 / 图表三类 IR 起始模板
examples/                    最小调用示例（虚构材料）及示例 01 的真实运行输出
references/figure_spec.md    图元规范、IR 字段定义、布局策略
references/failure_list.md   开发中实际修复的缺陷、运行时失败模式与处置、已知限制
GITHUB_URL.txt               本作品的 GitHub 公开链接
```

## 3. 安装与依赖

- Python ≥ 3.9；导出需要 `cairosvg`（`pip install cairosvg`，需系统 libcairo）或 `rsvg-convert`/`inkscape` 任一；PDF 字体检查需要 poppler 的 `pdffonts`，PDF 文本提取需要 `pdftotext`。
- 字体：优先 Noto Sans CJK SC；缺失时脚本按 fontconfig 回退并在报告中记录。
- 无需网络，无需模型 API；Skill 由宿主 Agent（如 DeepSeek Harness / Claude Code）加载。

## 4. 使用方法

在 Agent 中加载本 Skill 后，对案例输入（`/input/case.json`、`task.md`、材料）说"按 Skill 流程画装置图"即可。手动使用：

```bash
# 1) 写 IR（可从 templates/ 复制）后一条命令构建
python3 scripts/build_figure.py --ir work/ir.json --case /input/case.json --materials /input --outdir output

# 2) 只校验 IR
python3 scripts/validate_ir.py --ir work/ir.json --materials /input --layout output/layout.json

# 3) 只导出
python3 scripts/export_figure.py --svg output/figure.svg --outdir output --dpi 300

# 4) 提交前自查
python3 scripts/check_package.py --root .
```

输入约定：`source.file` 为材料目录中的文件名；`source.quote` 为原文逐字片段；`source.locator` 为段落或页码。输出说明见 `SKILL.md` §5 与 `references/figure_spec.md`。

## 5. 关键方法

- **分层布局**：忽略回流边后按最长路径分列，同列按前驱平均位置排序减少交叉；Tarjan 求强连通分量，只在分量内断一条入边，使控温回路之类的循环仍可分层且保持可见。
- **泳道与分组**：阶段或功能模块用泳道分行，分组用虚线框，二者都带来源。
- **图例一致性**：图例由与绘图相同的样式表生成，不可能出现图例颜色与图形不一致。
- **可编辑性**：SVG 分层、文字为真实 `<text>`、无栅格；完整 IR 嵌入 `<metadata>`，仅凭 SVG 可复跑同一张图。
- **导出规范**：导出前把字体栈解析为主机实际字体，PDF 用 `pdffonts` 验证嵌入；PNG 默认 300 dpi。
- **诚实记录**：`uncertain` 元素、`uncertainties[]`、`change_log[]`、`usage{}` 与校验/导出报告一起写入 `result.json`。

## 6. 适用场景与限制

适用：实验方案、组会汇报、基金申请与论文方法部分中的装置示意图、带编号的工艺流程图、分阶段技术路线图，以及由数据表生成的柱状/折线/散点图。

限制（详见 `references/failure_list.md` §C）：自动布局不处理精细端口对齐（可用 grid 模式手动定位）；图表不支持双轴、误差棒与子图；校验只确认"引文在材料中"，不判断连接的科学合理性。

## 7. 异常处理与失败处理

`SKILL.md` §4 与 `references/failure_list.md` §B 列出材料缺失、参数缺失、描述歧义、接口冲突、字体缺失、导出失败、画布溢出、文字重叠、预算不足等情形的识别信号与处置方式；所有处置都以 `result.json.status`（complete / partial / failed）和 `note` 如实反映。

## 8. 自查方法

- `python3 scripts/validate_ir.py ...` 退出码 0 表示无 error。
- `python3 scripts/check_package.py --root .` 检查提交包是否符合资源限制。
- 用未安装本 Skill 的环境按第 4 节命令复跑 `examples/example_01_apparatus`，应得到 `validation: pass`、`export: ok`。

## 9. 维护

- 版本：1.0（`dg_common.RENDERER_VERSION`）。修改样式表只需改 `scripts/dg_common.py`；新增图型需扩展 `NODE_STYLES`/`EDGE_STYLES` 与 `render_diagram.py`。
- 新发现的失败模式请追加到 `references/failure_list.md` §B，并补充对应的校验规则或处置说明。
- 联系方式与维护者信息见 GitHub 仓库页面。
