# 可复用图元库

`assets/glyph_library.svg` 的 `<defs>` 只含中性矢量语法，不含真实科学实体、数值、关系或正式答案。复制图元后必须赋予本项目唯一 ID，并在 source map 绑定真实来源。

| 图元 ID | 语义 | 使用边界 |
|---|---|---|
| `glyph-node-rounded` | molecule/protein/gene/complex 的容器 | 不凭名称猜类型；来源不明时标 unknown |
| `glyph-node-process` | process/measurement/device/sample 的容器 | 形状只是辅助，标签必须明确 |
| `glyph-cell` | cell/tissue/organism | 亚细胞/组织层级需由材料支持 |
| `glyph-compartment` | 有来源的区室或分组 | 不得凭共定位推断相互作用 |
| `glyph-arrow-directed` | causal/activation/process/binding/transport | 方向始终是作用者到受影响者 |
| `glyph-arrow-inhibition` | inhibition | T 端不可画成普通箭头 |
| `glyph-arrow-association` | association/condition 或不确定边 | 虚线并标 uncertainty；不升级为因果 |
| `glyph-arrow-reversible` | reversible | 只有材料明确支持双向时使用 |
| `glyph-data-swatch` | 数据分组的分类色样 | 固定色样不代表数值大小；柱长按坐标尺度解释 |

扩展步骤：

1. 从 `references/visual_grammar.md` 选择语义，不新增无意义色。
2. 保留文本为 `<text>`，科学组使用 `node-* / edge-* / data-* / legend-*`。
3. 为每个新增科学组添加 `element_id + source_ref + confidence + quote + locator`。
4. 图例与图面使用同一色值、线宽和端点语法；跨面板修改记录 change log。
5. 重跑生成复现、导出、`quality_checks.py` 和 `audit_outputs.py`。不要只复制样式后宣称验证完成。
