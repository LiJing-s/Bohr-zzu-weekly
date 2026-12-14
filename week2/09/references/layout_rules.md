# 版式与布局确定性规则

## 1. 适用范围与阶段产物

本规则用于阶段 2–5：实际模板解析、页计划、内容到版式映射和溢出处理。输入必须是运行时真实文件及：

- `template_spec.json`：符合 `template_spec_schema.json`；
- `deck_plan.json`：符合 `deck_plan_schema.json`；
- `content_layout_map.json`：符合 `content_layout_map_schema.json`；
- 原始论文、图表、起始 deck（migration/repair 时）与任务约束。

输出是可编辑 PPTX、上述中间 JSON 和实际变更记录。页序 `page_index` 从 1 开始且连续，`slide_id` 全册唯一；坐标统一为整数 EMU。不得凭文件名、领域标签或模板名称猜测内容。本规则中“关键内容”指非空 title 及该页全部非空 body/figures/tables；notes、footer、page_number 另行核对。

## 2. 进入生成前的硬校验

按以下顺序执行；任一项失败即停止生成，保留已落盘产物并回到最早可恢复阶段：

1. 实际模板可打开，`template_spec.extraction.warnings` 不含阻碍版式解析的错误。至少存在一个真实 master 和一个真实 layout；每个 master/layout/placeholder 的索引、类型与几何均已解析。否则回到阶段 2，不得用空白页冒充模板。
2. `deck_plan.mode` 属于 `from_scratch/migration/repair`；migration/repair 的 `source_deck` 必须指向可读取的真实起始 deck。
3. `slides.length <= constraints.max_slides`，页码与 `slide_id` 唯一、连续；最终 `slides[]` 只表示交付页。源页删除或合并只写入 `change_log`，不保留占位的空页。
4. `design` 满足 `title_font_pt >= body_font_pt >= min_body_font_pt >= min_caption_font_pt > 0`，`accent_color` 为 `#RRGGBB`。
5. 每个 body 项有 `text/level/bullet/bold/accent`；若有 `runs`，按顺序拼接 `runs[].text` 必须恰好等于 `text`，不得出现双份文字或静默丢字。
6. 每个 table 的每行单元格数等于 `headers.length`；数值、表头、图号与来源材料一致。
7. 每个 figure 的四边 crop 均在 `[0,1]`，且 `left+right<1`、`top+bottom<1`；`fit=contain` 时四边必须全为 0。
8. slide 内每条 evidence 的 `page_index` 等于所属页；所有 `source_ref` 均能回到实际输入。证据字段的完整规则见 `evidence_map_schema.json`。

JSON Schema 校验通过不等于上述跨字段校验通过；两者都必须执行。

## 3. 三种模式的固定行为

| mode | 允许的 slide action | 必须保持 | 禁止事项 |
|---|---|---|---|
| `from_scratch` | `create` | 从实际源材料形成封面到结论的主线；除任务明确排除外，覆盖问题、方法、结果、结论及必要图表 | 把论文整段贴入默认空白页；虚构缺失结果 |
| `migration` | `migrate`、`keep` | 起始 deck 的科学主张、数据、图号、备注与证据定位；页序变化写入 `change_log` | 只复制可见文字而丢失图表/备注；不记录删并页 |
| `repair` | `repair`、`keep` | 非目标页的规范化 slide XML、关系和内容；母版与其他页不被重排 | 借格式修整重写全册科学内容或更换全册模板 |

from_scratch/migration 的页序默认按“封面→问题→方法→结果→结论”组织；输入另有明确页序时以输入为准并记录。repair 只处理任务指定页；未指定页必须保持 `keep`。

## 4. 版式选择的确定性算法

对每页按以下优先级处理，不使用随机选择或主观打分：

1. **显式指定优先**：若 slide.layout 给出 name/index，解析到 `template_spec` 中实际版式。name 与 index 同时存在时必须指向同一版式；跨母版重名或同索引时用 `master_index` 消歧。无法消歧即失败，不静默换版式。
2. **构造内容需求签名**：按非空字段依次需要 `title/subtitle/body/figures/tables/notes/page_number/footer`。标题占位符只接受 TITLE/CENTER_TITLE 类；正文接受 BODY/OBJECT 类；图片接受 PICTURE/OBJECT 类；表格接受 TABLE/OBJECT 类。占位符类型以实际解析值为准。
3. **候选过滤**：从同一 master 的真实 layouts 中保留能容纳必需内容的版式。cover/section 不与正文版式混用，除非全部候选都缺位并进入补位流程。
4. **固定排序键**：候选按 `(缺失的必需字段数, 不支持的已填充可选字段数, master_index, layout_index, name Unicode 码点)` 升序排列，选择第一项。这里只比较可重算的结构性元组，不生成质量分数。
5. **继承验证**：用目标 layout 实例化页面，并将标题、正文等可映射内容写入对应 placeholder。页面确实挂接该 layout，且至少一个已填充的关键文本对象经 idx 验证为真实 placeholder 时，`placeholder_inherited` 才能为 true；图、表因格式支持而新增对象时必须另记 placement/fallback，不能据此把真实文本继承写成 false，也不能把纯空白页标为 true。
6. **几何记录**：`content_layout_map.pages[].placements[]` 用 `content_path` 指向 deck_plan 的具体内容，并记录实际 placeholder idx、最终 bounds 与 style_source。多个图、表或段落不得只写字段名而丢失对应关系。

## 5. 缺版式或缺占位符的有限回退

按顺序只执行必要的一步，并在 `fallbacks[]` 记录 `reason/strategy/theme_style_preserved`：

1. 选择第 4 节排序后的最相近真实版式，不覆盖或修改 master。
2. 缺标题时，在该版式其他页标题的相同 bounds 新建文本框；没有同类参考时，使用当前版式最上方、不覆盖正文的内容占位区域。
3. 缺正文/图/表占位符时，复用同版式兼容 OBJECT 区域；仍缺失则在该真实版式页上新增文本框、图片框或表格。字体、颜色、项目符号和间距从 placeholder→layout→master→theme 顺序取第一项可用值。
4. 新增对象必须位于页面安全区内。安全区优先取同版式现有内容占位符的并集；无法取得时，使用左右各 `slide_width*5%`、上下各 `slide_height*5%` 的整数 EMU 内边距，并登记低置信度替代。
5. 标题、正文等关键文本全部只能补位时，该页 `placeholder_inherited=false`、`check=warn`，不得写成真实继承。图、表的新增对象不影响已验证的文本占位符继承，但必须保留其版式区域来源。模板完全没有可用真实 layout 时 `check=fail` 并回到阶段 2。

不得通过新建空白 master、删除母版、隐藏溢出文字或把内容栅格化来绕过检查。

## 6. 文本与标题溢出处理

以实际渲染后的文本边界为准，不以字符数猜测。每个文本框独立执行以下有界流程：

1. 保留原始 Unicode、数字、上下标与 runs 样式，在容器宽度内重新换行；项目符号与 level 不得丢失。
2. 按固定阶梯减少段落额外间距：段后间距依次取 `6 pt → 4 pt → 2 pt → 0 pt`，行距依次取 `1.15 → 1.10 → 1.00`。每步后重新测量，溢出消失即停止。
3. 仅当输入允许压缩文字时做缩短：只去重或删去不改变 claim 的连接性措辞，不删数字、限定词、否定、单位、图号和来源；逐处写 change_log。无把握时跳过缩短。
4. 字号每次下降 1 pt。正文不得低于 `min_body_font_pt`，图注不得低于 `min_caption_font_pt`；标题下限为 `max(min_body_font_pt, title_font_pt-6)`。其他角色不低于 font_map 中对应 `min_font_size_pt`。
5. 仍溢出时，可在语义边界拆页。新页沿用同一 layout、继承证据并重新连续编号；拆页后总页数不得超过 `max_slides`，repair 模式不得拆非目标页。
6. 达到最小字号、间距阶梯末尾或页数上限后停止重试。保留可读版本，将该页 `text_overflow=true`、`check=fail`，回到阶段 4/5；不得继续缩字、裁掉文字或宣告成功。

标题过长先换行，再按同一字号阶梯处理；不得把标题塞进正文或截断科学限定语。

## 7. 多图、多表与留白

- 同页图数按 `1→单栏、2→两栏、3–4→2×2` 的固定网格排列，顺序保持 deck_plan 数组顺序；超过 4 个优先在语义边界拆页，受页数限制时改用 contain 并登记可读性风险。
- 网格优先沿用版式占位符；新增网格时使用安全区等分，间距取同版式已有间距，缺失时取 `slide_width*2%` 的整数 EMU。
- 图、表内部适配遵循 `figure_adaptation_rules.md`；不得为填满网格拉伸。
- 同一 `(kind, master_index, layout_index)` 分组的标题、正文、页脚、页码 bounds 必须一致；有意差异必须在 content_layout_map 记录原因。
- 未使用的 slide 级空占位符保持为空，不复制模板提示文字；不得删除 master/layout 中的定义。

## 8. 退出条件与异常处理（含恢复）

- **pass**：所有交付页均映射到实际版式；页数、页序、表格形状、crop、runs 和证据跨字段检查通过；无文本溢出；关键内容均真实继承。
- **warn**：仅存在已记录且可读的最相近版式/新增对象补位，或经批准的非关键几何差异；无关键数据丢失、无溢出。
- **fail**：模板不可解析、无真实 layout、版式歧义未解、内容/表格/图来源无法对应、超过页数上限、仍有溢出或以空白页绕过继承。
- 缺版式/缺占位符回到阶段 4；溢出回到阶段 5；来源或内容缺失回到阶段 1/3。每页最多经历两轮“映射→渲染测量→修正”，第二轮仍失败即终止该页修正并保留 fail，禁止无限循环。
- 只有全部页面至少达到可交付状态且后续导出检查允许时才能进入成功交付；fail 页必须进入 `uncertainty/change_log` 并使总状态为 partial 或 failed。
