# 第三轮优化变更

## 回滚与范围

第三轮从第一轮 76.3333 分冻结版本重新派生，而非在第二轮 74.6667 分版本上继续累积约束。第二轮分数下降是官方事实，但官方没有逐项明细，不能据此归因。第一、第二冻结版本均未修改。

最终只保留两组修改，未默认摘回第二轮的强制 mapping、强制 changes 或文字画布门槛，也未增加新图型、联网依赖或额外 Agent 模型调用。

## 1. 来源样本量的受控图例显示

基线仅把 `sample_size` 写入 mapping，没有受控的图面显示选项。新增：

```json
"sample_size": {"field": "n", "display": "legend"}
```

- 默认 `display="none"`，保持既有图面行为。
- 只有每个系列的来源 n 均为同一正整数时，图例才显示 `系列 (n=值)`。
- 缺失、非法或同系列多个 n 在写图前失败，不把不同组样本量不当合并。
- 图例实际文本和宽度计算使用同一扩展标签，mapping 保留每行原始 n，并记录 `sample_size_display`。

## 2. 含 tspan SVG 的可靠 PNG 导出路径

同输入 A/B 实际看图发现，当前环境中 ImageMagick 把非目标文本 `Keep me` 错渲为 `rKep`，而 PDF 页面正确。最终候选只对含 `<tspan>` 的 SVG 增加 PNG 优先路径：

1. LibreOffice 将原 SVG 转为 PDF；
2. `pdftoppm` 将实际 PDF 第一页按目标宽度导出 PNG；
3. 工具缺失或命令失败时回退到原有 CairoSVG/librsvg/Inkscape/ImageMagick 路径。

源 SVG 不改写，PDF 渲染逻辑不改变。导出报告记录两个实际命令、渲染器、尺寸、哈希和失败回退；自动验证不代替实际视觉检查。

## 文档与版本

同步更新 `SKILL.md`、`references/method.md`、`references/specification.md` 和 `scripts/selftest.py`；生成器版本为 `1.0.2`。`assets/default_style.json` 与第一轮基线完全相同。

最终同输入产物改善详见 `AB_COMPARISON.md`。这些修改均有本地真实证据，但尚未经过平台正式案例验证，不能宣称正式提分。
