# 方法说明

## 1. 目标与边界

本 Skill 用三条可检查的标准衡量一张图形摘要，而不是"好看"：

1. **可追溯**：图中每个实体、箭头、数值、图例都引用一条证据，证据带原文逐字引文与定位。
2. **可复现**：同一份 `claims.jsonl` + `blueprint.json` 渲染出的 SVG 逐字节一致（无随机数、无时间戳进入 SVG）。
3. **可编辑**：交付分层 SVG（文字为 `<text>`，条目为带 `data-claim` 的 `<g>`），而不是位图。

边界：不负责论文正文写作、统计分析和实验方案设计；不替代读者对科学结论的判断。

## 2. 流程与分工

```
材料 ──ga_extract.py──▶ claims.draft.jsonl ──Agent 审核──▶ claims.jsonl
                                                              │
                                  blueprint.json（Agent 编写，条目引用证据 id）
                                                              │
             ga_verify.py ◀───────────────────────────────────┘
                   │ FAIL：引文不在原文 / 数值不在引文 / 引用不一致
                   ▼
             ga_compose.py ──▶ SVG（分层）──▶ PNG / PDF；provenance.json；checks.json；result.json
```

脚本做确定性的事：找候选句、量字宽、排版、导出、核对引文。Agent 做判断性的事：决定什么上图、证据属于哪类、箭头方向是什么、版面如何安排。

## 3. 抽取规则（Agent）

### 3.1 面板—要点映射

| 阶段 | 必须上图 | 只进图注/说明 | 典型证据来源 |
|-|-|-|-|
| 研究问题 | 研究对象、要回答的问题、与已有认识的差距 | 文献背景 | 引言中的 "we asked / whether / remains unclear / 是否 / 尚不清楚" |
| 方法路线 | 材料 → 处理 → 测量 → 分析的顺序与关键条件 | 仪器参数、软件版本 | 方法部分的顺序动词与条件短语 |
| 核心结果 | 1 组最关键的数据（带单位、n、条件）+ 1 条关键观察 | 次要图表 | 结果部分的首个图表或作者强调的数值 |
| 结论 | 作者明确支持的 1–2 句结论 + 适用条件/限制 | 推测、未来工作 | 讨论/结论中的限定句（under these conditions / has not been / 局限） |

每个面板 2–5 个条目；超出的内容进图注或删除，不要缩小字号塞进去。

### 3.2 实体与关系

- 实体用原文称谓；同一实体多名时取首次出现者，其余记入 `uncertainty`。
- 关系方向只能来自原文：`activates / promotes / increases` → `activate`；`inhibits / reduces / blocks` → `inhibit`；`binds / interacts` → `bind`；`may / suggests / predicted / whether` → `hypothetical`，并标 `confidence: inferred`（合成时自动虚线或空心箭头）。
- 关系证据的 `from` / `to` 指向实体证据 id；合成器要求箭头两端实体已绘制。

### 3.3 数值

- 每个数值一条 `quantity` 证据，`value` 为数字，`unit` 为单位；`quote` 必须包含该数字的原文写法（`1250`、`1,250`、`12.5%` 均可，校验按数值归一化比较）。
- 柱状图的每根柱引用一条数值证据；同一图中柱的颜色由 `series` 决定，图例必须列出每个用到的 `series`。
- 缺数值时不画柱，用带证据的定性说明替代。

## 4. 视觉通道映射

| 数据类型 | 允许 | 禁止 | 说明 |
|-|-|-|-|
| 单变量比较 | 长度（柱）、位置（点） | 面积、颜色深浅 | 基线为 0 |
| 分组比较 | 长度 + 分类颜色（≤ 4 组） | 双轴、3-D | 颜色与图例一一对应 |
| 类别 | Okabe-Ito 分类色（`S1..S6`） | 彩虹色、红绿对比 | 灰度打印靠明度差 |
| 趋势 | 位置 | 颜色编码数值 | 本版本未内置折线图 |

## 5. 版面约束（`templates/style.json`）

- 画布 1800×1000 px（476×265 mm）；`layout` 支持 `2x2`、`1x4`、`4x1`；面板可 `span`。
- 条目坐标为面板正文的比例坐标，面板大小由画布与布局决定，换尺寸自动重排。
- 字号层级：标题 28 > 面板标题 18 > 要点 16 > 标签 14 > 注释 13 > 箭头 12 > 坐标轴 10 px；最小 9 px。
- 文字度量：PIL 读取 `fc-match` 找到的真实字体文件计算宽度；按宽度换行，放不下时逐级缩字号到 9 px，并写入 `checks.json`。

## 6. 校验规则

| 检查 | 级别 | 含义 |
|-|-|-|
| `claim:missing_fields` | FAIL | 实体/关系/数值/结论证据缺 file+locator+quote |
| `quote:not_in_material` | FAIL | 引文在材料原文中找不到 |
| `value:not_in_quote` | FAIL | 数值不在自己的引文或文本中 |
| `relation:endpoints` | FAIL | 关系的 from/to 不是证据 id |
| `blueprint:unknown_claim` / `blueprint:no_claim` | FAIL | 蓝图引用不存在的证据，或可绘制条目无证据 |
| `blueprint:stage` | FAIL | 面板 stage 不在四阶段内 |
| `claim:unreviewed` / `blueprint:unused_claim` | WARN | 候选未审核、证据未被使用 |
| `export:*` / `fonts:*` / `layout:*` / `coverage:stages` | pass/warn/fail | 导出、字体解析与度量、文字自适应、阶段覆盖 |

## 7. 相对常见做法的差别与证据

| 常见做法 | 本 Skill | 证据 |
|-|-|-|
| 直接生成图片 | 证据 → 蓝图 → 合成，中间文件可读、可改、可 diff | `claims.jsonl`、`blueprint.json` |
| 图元无来源 | 条目必须引用证据；校验器把引文对照原文 | `ga_verify.py`，反向用例见 SELF_CHECK |
| 两次运行两种版式 | 确定性合成，比例坐标，无随机 | 两次构建 SHA-256 一致 |
| 只交 PNG | 分层 SVG + PNG + PDF，文字可编辑 | SVG `<g id>` / `<text>` 结构 |
| 近似字宽导致溢出 | 真实字体文件度量 + 自动缩字记录 | `checks.json: fonts:metrics`、`layout:*` |

## 8. 相对上一版（1.0）的改进

| 改进 | 解决的问题 | 证据 |
|-|-|-|
| `ga_scaffold.py` 从证据自动生成蓝图草稿 | Agent 手写比例坐标耗预算且易错；草稿按类别自动排布，Agent 只做修改 | `scaffold_report.json`；示例 9 条证据全部放置 |
| SVG 条目内嵌 `<desc>` 来源 + 隐藏 `layer_sources` | 可编辑文件脱离 provenance.json 后仍能查到每个图元的引文 | SVG 中 24 条 `<desc>` |
| 图例必须覆盖图中所有系列（verify WARN / compose FAIL） | 图例颜色与数据编码不对应 | 反向用例：删除图例 → FAIL `encoding:legend_covers_series` |
| 条目重叠检测 | 文字/实体互相压盖只能靠目视发现 | `checks.json: layout:overlap` |
| PNG 墨迹占比检查 | 空白渲染或全黑渲染未被发现 | `checks.json: export:png_ink`（示例 7.6%） |
| PPTX 伴侣导出（python-pptx） | 研究者常在 PowerPoint 中改图；现在同一版面可直接导出为分组形状与文本框 | `graphical_abstract.pptx`，LibreOffice 渲染核对与 SVG 一致 |

## 9. 限制

支持机制图、流程图、柱状结果图；不支持 3-D、地图、显微图拼接；文字度量依赖本机字体；PDF 字体嵌入依赖 cairo。
