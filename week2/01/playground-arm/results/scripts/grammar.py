"""科研关系示意图的共享图形语法常量。

本模块是被 spec_validate.py 与 svg_build.py 共同导入的唯一事实来源：
关系类型 -> 视觉编码 的映射、实体类型集合、颜色与字号常量。

视觉编码刻意区分不同科学语义，不使用同一种箭头表示不同关系：
- 激活 / 抑制 / 因果 / 上下游 / 时序 / 转化 都是带方向的边，
  但通过颜色 + 线型 + 箭头形状三重区分；
- 相关 为无方向虚线；
- 包含 用嵌套（子元素画在父元素框内）；
- 并列 用无箭头的点线连接同级元素。

本文件只含 UTF-8 文本，不依赖第三方库。
"""

# 关系类型 -> 视觉编码。字段含义：
#   cn      中文名（用于图例）
#   arrow   箭头形状：arrow=实心三角、bar=抑制横杠、diamond=菱形、none=无箭头
#            arrow-numbered=带序号实心三角（时序）、arrow-double=双线实心三角（转化）
#   stroke  线型：solid=实线、dashed=虚线、dotted=点线
#   color   默认描边颜色（十六进制）
#   directed 是否是有向边（影响布局分层）
RELATION_TYPES = {
    "activation": {"cn": "激活/促进", "arrow": "arrow", "stroke": "solid", "color": "#1a7f37", "directed": True},
    "inhibition": {"cn": "抑制", "arrow": "bar", "stroke": "solid", "color": "#d1242f", "directed": True},
    "causal": {"cn": "因果", "arrow": "arrow", "stroke": "solid", "color": "#24292f", "directed": True},
    "correlation": {"cn": "相关", "arrow": "none", "stroke": "dashed", "color": "#57606a", "directed": False},
    "containment": {"cn": "包含", "arrow": "diamond", "stroke": "solid", "color": "#8250df", "directed": False},
    "parallel": {"cn": "并列", "arrow": "none", "stroke": "dotted", "color": "#57606a", "directed": False},
    "flow": {"cn": "上下游/流程", "arrow": "arrow", "stroke": "solid", "color": "#0b6bcb", "directed": True},
    "temporal": {"cn": "时序", "arrow": "arrow-numbered", "stroke": "solid", "color": "#9a6700", "directed": True},
    "conversion": {"cn": "转化/生成", "arrow": "arrow-double", "stroke": "solid", "color": "#6f42c1", "directed": True},
}

# 允许的实体类型（用于分类，不强制来源属于某个枚举，仅作提示）
ENTITY_TYPES = {
    "gene", "protein", "rna", "complex", "drug", "metabolite", "ion", "enzyme",
    "receptor", "ligand", "cell", "tissue", "organ", "organism", "process",
    "state", "condition", "group", "device", "sample", "measurement", "other",
}

# 允许的关系类型集合
ALLOWED_RELATION_TYPES = set(RELATION_TYPES.keys())

# 允许的示意图类型
DIAGRAM_KINDS = {"relationship_schematic", "process_flow", "hierarchy", "chart_edit", "mechanism_chain"}

# 字号与布局常量（与 svg_build.py 保持一致）
FONT_FAMILY = "DejaVu Sans, Arial, Helvetica, sans-serif"
FONT_SIZE = 15          # 实体标签字号 (px)
SMALL_FONT = 12         # 次级文字（类型/数值）字号
LEGEND_FONT = 13        # 图例字号
TITLE_FONT = 18         # 标题字号

# 颜色（十六进制）
COLORS = {
    "entity_fill": "#ffffff",
    "entity_stroke": "#444c56",
    "container_fill": "#f6f8fa",
    "container_stroke": "#8b949e",
    "text": "#1f2328",
    "muted_text": "#57606a",
    "title": "#1f2328",
}

# 布局常量（px）
LAYOUT = {
    "entity_w": 168,      # 实体框默认宽度
    "entity_h": 56,       # 实体框默认高度
    "layer_gap_x": 240,   # 相邻层之间的水平间距
    "entity_gap_y": 88,   # 同层相邻实体垂直间距
    "margin": 40,         # 画布边距
    "min_w": 640,         # 画布最小宽度
    "min_h": 320,         # 画布最小高度
    "legend_item_h": 22,  # 图例单项高度
    "legend_gap": 18,     # 图例单项间距
}
