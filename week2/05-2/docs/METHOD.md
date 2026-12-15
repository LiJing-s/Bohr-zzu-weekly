# 方法说明：从科研材料到可追溯的图形摘要

## 1. 设计目标与边界

本 Skill 解决三个可检查的问题，而非"画得精美"：

1. **可追溯**：图中每个实体、关系、数值、图例都能定位到来源材料的具体句子。
2. **可复现**：同一份规格文件渲染出的版式、命名、图层结构完全一致（无随机数、无时间戳进入 SVG）。
3. **可编辑**：交付分层 SVG（文字为 `<text>`，图元为 `<g id>`），而不是位图。

边界：不负责论文正文写作、统计分析和实验方案设计；不替代读者对科学结论的判断。

## 2. 流程

```
材料（PDF/笔记/数据） ─抽取─▶ figure_spec.json ─校验─▶ 分层 SVG ─导出─▶ PNG(300 dpi) + PDF
                                   │                      │
                                   └─ provenance.json ◀───┴─ checks.json / result.json
```

### 2.1 抽取（Agent 完成，规则如下）

**步骤 A：建立句库。** 用 `pdftotext -layout` 或直接读取得到全文，按 `文件 + 页码/章节` 切分成句。后续所有 `quote` 都必须从句库逐字复制（允许空白差异，不允许改写）。

**步骤 B：面板—要点映射。** 把材料内容分到四个阶段，并决定"必须上图"与"只进图注"：

| 阶段 | 必须上图 | 只进图注/说明 | 判断依据 |
|-|-|-|-|
| 研究问题 | 研究对象（分子/细胞/材料/器件/样本）、要回答的问题、与已有认识的差距 | 文献背景 | 引言中"we asked / whether / remains unclear"类句子 |
| 方法路线 | 材料→处理→测量→分析的顺序与关键条件（剂量、时间、温度、仪器） | 仪器参数细节、软件版本 | 方法部分的顺序动词 |
| 核心结果 | 1 组最关键的数据（带单位、n、条件）+ 1 条关键观察 | 次要图表、相关性矩阵 | 结果部分的首个图/表或作者强调的数值 |
| 结论 | 作者明确支持的 1–2 句结论 + 适用条件/限制 | 推测、未来工作 | 讨论/结论部分的限定词（under these conditions, in this cohort） |

**步骤 C：实体与关系。**
- 实体用原文称谓，不合并、不改写；同一实体在不同段落用不同名称时，取首次出现者并在 `uncertainty` 记录别名。
- 关系方向只能来自原文：`A activates B` → `from A to B, head: arrow`；`A inhibits B` → `head: inhibit`；`A binds B` → `head: diamond`；`is predicted / may / suggests` → `evidence_status: inferred`（自动虚线）。
- 一个面板内实体数控制在 3–6 个，关系数不超过实体数；多出来的进图注。

**步骤 D：数值。**
- 每个数值必须附带包含该数字的原句；单位、n、误差定义写进 `caption`。
- 只画材料里有的数值。缺数值时改画带来源的定性结论，并在 `uncertainty` 写"缺数值：…"。

### 2.2 视觉通道映射

| 数据类型 | 允许的通道 | 禁止 | 说明 |
|-|-|-|-|
| 单变量比较 | 长度（柱）、位置（点） | 面积、颜色深浅 | 基线必须为 0 |
| 分组比较 | 长度 + 分类颜色（≤4 组） | 双轴、3-D | 颜色必须与图例一一对应 |
| 趋势 | 位置（折线/点） | 颜色编码数值 | — |
| 类别 | Okabe-Ito 分类色 | 彩虹色、红绿对比 | 灰度打印时依靠明度差（palette_cvd.json 的 `lstar`） |

### 2.3 版面约束（`templates/layout_rules.json`）

- 画布默认 1800×1000 px（476×265 mm），可按任务要求改尺寸。
- 四个面板按阅读顺序编号 1–4，左→右、上→下；面板间 ≥ 22 px，内边距 ≥ 18 px。
- 字号层级：标题 28 > 面板标题 18 > 要点 16 > 标签 14 > 注释 13 > 箭头标签 12 > 坐标轴 10 px；最小 9 px。
- 文字自适应：按近似字宽换行，放不下时逐级缩字号到 9 px，并记入 `checks.json` 的 `layout:text_fit`。
- 元素越出面板正文时记 `bounds:<id>` warn，提示缩小或改 `span`。

## 3. 渲染与导出

- SVG 结构：`layer_title` / `layer_panels`（`panel_<id>` → `el_<id>`）/ `layer_footer`。元素 `<g>` 上带 `data-source-file`、`data-locator`、`data-evidence` 等属性，便于在编辑器中按来源筛选。
- 箭头用 SVG `<marker>`（`context-stroke`），颜色随线条；抑制符号为平头矩形。
- PNG 由 cairosvg 以 300 dpi 渲染（scale = dpi/96）；PDF 为矢量，cairo 嵌入所用字体。无 cairosvg 时尝试 `rsvg-convert`，再无则只保留 SVG 并在检查中标记失败。

## 4. 校验（`ga_validate.py`、`checks.json`）

| 检查 | 级别 | 含义 |
|-|-|-|
| `traceability:source_fields` | FAIL | 实体/关系/数据缺 file+locator+quote |
| `traceability:quote_not_in_file` | FAIL | 引文在材料原文中找不到 |
| `numbers:value_not_in_quote` | FAIL | 数值标签在其引文中找不到 |
| `coverage:stages` | WARN | 四阶段不全 |
| `traceability:text_source` | WARN | 非注释文本无来源 |
| `fonts:*` / `palette:*` / `layout:*` / `bounds:*` / `export:*` | pass/warn/fail | 字体解析、调色板、文字自适应、边界、导出 |

## 5. 相对常见做法的差别（创新点与证据）

| 常见做法 | 本 Skill | 证据位置 |
|-|-|-|
| 直接生成图片 | 先写规格再渲染，规格可读、可改、可 diff | `spec.json`、`docs/SPEC_SCHEMA.md` |
| 图元无来源 | 元素级 `source{file, locator, quote}`，并用脚本对照原文 | `provenance.json`、校验器 FAIL 用例 |
| 两次运行两种版式 | 确定性渲染，坐标显式、无随机 | 同一规格两次构建 SHA-256 一致（见 SELF_CHECK） |
| 只交 PNG | 分层 SVG + PNG + PDF，文字可编辑 | SVG `<g id>`/`<text>` 结构 |
| 红绿配色、图例错位 | Okabe-Ito 调色板 + 图例强制 + 通道规则 | `palette_cvd.json`、`encoding_rules` |

## 6. 适用与限制

适用：机制图、流程图、单组/分组结果图构成的单页摘要；中英文材料。
限制：不支持 3-D、地图、显微图拼接；字宽为近似值；PDF 字体嵌入依赖 cairo；科学判断仍由评审完成。
