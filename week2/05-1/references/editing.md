# 源文件保留编辑（edit 模式）

## 原则

先渲染原 SVG，备份到 `/app/work/original.svg`，并对源文件做 SHA-256。编辑的最小单位是已有图元，不是整页。未请求修改的节点 ID、文本、坐标、样式、图层顺序和画布应保持不变。若输入只有位图或 PDF，明确说明无法恢复原始矢量对象，只能建立新的可编辑覆盖层，状态至多为 partial。

## 操作文件

`svg_edit.py` 接收 UTF-8 JSON：

```json
{
  "operations": [
    {"op": "update_text", "id": "existing-text", "text": "修正后的标签"},
    {"op": "set_attribute", "id": "existing-node", "name": "fill", "value": "#0072B2"},
    {"op": "add_text", "parent": "annotation", "id": "note-1", "x": 100, "y": 120, "text": "来源支持的注释", "font_size": 18},
    {"op": "add_annotation", "parent": "annotation", "id": "node-new", "label": "新增科学节点", "x": 100, "y": 180, "width": 180, "height": 70}
  ],
  "source_map_additions": [
    {"element_id": "node-new", "role": "entity", "label": "新增科学节点", "source_file": "paper.pdf", "page": 2, "line": "cache.txt:10", "quote": "支持新增内容的短引文", "confidence": 0.95, "check": "pass"}
  ]
}
```

支持 `update_text`、`set_attribute`、`add_text`、`add_annotation`、`remove_element`。`remove_element` 仅用于用户明确要求删除或纠正的元素；每次操作自动记录旧值/新值。脚本拒绝覆盖不同 ID、写入非法颜色、把文字改为位图或缺失目标 ID。

运行：

```bash
python "$SKILL_DIR/scripts/svg_edit.py" \
  --input /app/work/original.svg --operations /app/work/edits.json \
  --output "/app/output/{case_id}.svg" \
  --source-map-in /app/work/original_source_map.json \
  --source-map-out /app/output/source_map.json \
  --change-log-out /app/output/edit_change_log.json
```

如果原文件没有 source map，必须先为保留的科学图元建立来源记录；只给新增元素做映射不满足全覆盖。对复杂 PPTX 编辑，应使用实际可用的 Office 编辑工具保留未改对象，并导出真实 PDF/PNG；不得把整页变成背景截图。

脚本会为记录补 `source_ref` 并重算 anchored/low_confidence/missing、pass/warn/fail 和未锚定清单。修改数值时同步修改 spec 的 `verbatim`；修改颜色、线型、线宽或端点时同步图例并重跑 `legend_consistency`，不能只做 source map 计数更新。

## 保留性核查

- 比较原/新 SVG 的元素 ID、标签、坐标和样式，列出 changed/unchanged；未声明的差异视为失败。
- 保留编辑证据包括原文件哈希、新文件哈希、操作文件和逐项 change log。
- 新增或修改的科学内容仍需实际来源。纯排版修改不伪造科学引文，但要记录修改原因。
- 对最终 SVG 再跑导出、可编辑性、色板和 source map 审计；原始预览不能替代最终预览。
