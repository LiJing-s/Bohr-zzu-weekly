# Editable Graphical Abstract Skill

将论文、实验记录、图表数据或已有 SVG 转成**可编辑、可复核、可真实导出**的科研图形摘要。核心交付不是单张 PNG，而是规格、语义分层 SVG、来源映射、渲染预览和机器检查记录。

本目录不包含正式测试答案、预生成科研图稿、平台评分或效果排行榜。`examples/task_set_example/` 是明确虚构的合成接口案例，实际运行产物只能写到包外。

## 一分钟自检

需要 Python 3.10+；核心生成与审计只用标准库。真实导出需要 CairoSVG、Inkscape、librsvg、Chromium/Edge、LibreOffice+Poppler 中的至少一条可用路径，脚本不会静默安装依赖。

```bash
python scripts/self_test.py --work-dir /tmp/editable-graphical-abstract-selftest
```

自检实际执行同一输入两次生成、规格关键字段/layout/SVG 结构哈希比较、PNG/PDF 导出、逐图元质量检查、`result.json` 合并、edit 模式保留性检查及负向故障注入。`self_test_report.json` 只证明该合成案例的实际运行状态。

## 三项创新与相对基础 Agent 的边界

### 1. 逐图元溯源锚定，而非“根据论文生成”一句声明

- 实体、关系、数值和图例均记录 `source_ref + confidence + quote + page/line`。
- `source_map.coverage` 同时统计 `anchored / low_confidence / missing` 与 `pass / warn / fail`，并列出 `unanchored_elements`。
- `spec_version: 1.1.0` 的数值使用 `verbatim` 保存原文数字和单位；脚本比较数值等价性、原文子串、图号与正文交叉核对标记。

**相对直接位图 Agent：** 可以定位到具体证据和未决元素，而非只能整图重写或猜测生成依据。

**边界：** 覆盖率和置信度不是统计 posterior，也不能自动证明引用内容真实或科学解释正确。Agent 必须实际打开来源，关键结论仍需人工复核；缺证据时保留缺失，不得自动补全。

### 2. 语义分层、可编辑 SVG，而非整页栅格化

- 稳定图层/图元 ID：`panel-*`、`node-*`、`edge-*`、`data-*`、`legend-*`。
- 文字保留 `<text>/<tspan>`，科学对象与 `source_map.json` 一一对应。
- `svg_edit.py` 支持最小保留编辑与逐项变更证据；`six_elements` 显式检查科学实体、空间关系、数据编码、图例标注、可编辑源文件和导出格式。

**相对直接位图 Agent：** 用户能修改单个对象而不重画整图，审计能找出缺来源、孤立图例和非预期编辑。

**边界：** 位图或普通 PDF 不能恢复已丢失的原始矢量对象；复杂膜结构、解剖区和特殊器件仍需有证据的人工矢量扩展，并重新导出和审计。

### 3. 固定视觉语法 + 双跑复现 + 自动导出质检，而非“看起来能打开”

- 图例和图面逐项比较颜色、线型、线宽、端点及数据长度/量纲；数值柱长按各自量程重新计算。
- 同一最终规格真实生成两次，记录规格关键字段、layout 和规范化 SVG 结构哈希/diff，写入 `result.json.reproducibility`。
- 只记录实际成功的导出后端；检查 PNG 尺寸、PDF 页面、字体、文字 bbox（可用时）、灰度预览和最终 SVG 哈希。
- `result.json.efficiency` 记录实际生成次数、返工轮次、整图重画轮次、导出调用和后端尝试。

**相对直接位图 Agent：** 错误可以在交付前被机器拦截，复现和返工有文件证据，而不是只展示一张无法验证的 PNG。

**边界：** `repeat_generation` 不等于两次独立抽取；相同哈希不等于语义正确。文本 bbox 不可用时必须写 `not_checked`，字体和渲染仍需结合实际输出确认。

## 关键产物

| 产物 | 关键字段 | 用途 |
|---|---|---|
| `spec.json` | `evidence`、`verbatim`、`display_notes` | 固定科学内容与原文转录 |
| `layout.json` | 面板、节点、边、数据尺度 | 布局复现与溢出诊断 |
| `source_map.json` | `records`、`coverage` | 全文图元溯源与未锚定清单 |
| `export_check.json` | `checks.legend_consistency`、`checks.coverage_report`、`checks.evidence_semantics` | 图例/图面一致性、覆盖度、原文与图文核对 |
| `self_check.json` | `six_elements`、`checks` | 完成前结构与覆盖硬门 |
| `reproducibility.json` | `critical_fields`、`comparisons`、`input_files` | 两次实际生成的哈希和差异 |
| `result.json` | `reproducibility`、`efficiency`、`uncertainty` | 合并后的真实交付状态 |

## 复用资源

- `assets/glyph_library.svg`：无科学答案的节点、区室、箭头和数据色块图元。
- `examples/task_set_example/`：可运行的题集式输入、规格和调用说明。
- `references/failure_catalog.md`：常见失败、触发方式、证据和恢复策略。
- `references/glyph_library.md`：图元语义及绑定来源的方法。
- `references/minimal_example.md`：最小调用约定。

## 版本和公开链接

Skill 版本为 `2.0.0`；规格支持旧版 `1.0.0` 与加强原文转录的 `1.1.0`，新任务应使用 `1.1.0`。接口改变时同步更新 Schema、示例、生成器和校验器。

`GITHUB_URL.txt` 仅在获得包含当前版本的公开链接后更新。阶段 B 前应使用未登录访问验证，并再跑 `check_skill.py --require-github`；当前目录结构本身不代表该链接已指向新版本。
