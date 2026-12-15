# 页级计划与证据约束

## 1. 先提炼主线，再写页面

从实际材料建立四列表：源位置、可支持主张、对应图/表、呈现限制。先确定“研究问题—方法—主要证据—限制/结论”，再映射到封面、节页、内容页、图文页、比较页和结论页。不要把论文段落逐段搬入幻灯片，也不要为了显得丰富而拆出无主张页面。

每页包含：

- `id`：稳定页标识；
- `kind`：`cover/section/content/mixed/figure/comparison/closing`；
- `layout`：优先填 `template_spec.json` 中的 `key` 或版式名；为 null 时由固定偏好选择；
- `title`：表达该页主张，而非只有“Results”；
- `blocks`：可编辑文字、列表或真实图文件；
- `evidence_refs`：支持本页主张的证据 ID；
- `speaker_notes`：可选讲稿，不替代源位置记录。

## 2. 计划结构（示例，不是测试案例或预制答案）

```json
{
  "case_id": "example-case",
  "task_type": "template_application",
  "title": "示例标题",
  "footer": "示例短标题",
  "max_slides": 12,
  "slides": [
    {
      "id": "S01",
      "kind": "cover",
      "title": "示例研究问题",
      "subtitle": "示例作者与单位",
      "layout": "Title Slide",
      "evidence_refs": ["E1"],
      "blocks": []
    },
    {
      "id": "S02",
      "kind": "mixed",
      "title": "示例结果页主张",
      "layout": null,
      "evidence_refs": ["E1", "E2"],
      "blocks": [
        {"type": "text", "label": "含义", "text": "只写源材料支持的解释。"},
        {"type": "figure", "path": "assets/actual-figure.png", "caption": "Figure 1. 与原图一致的说明", "fit": "contain", "evidence_refs": ["E2"]}
      ]
    }
  ],
  "evidence": [
    {"id": "E1", "source": "paper.pdf", "locator": "page 2, paragraph 2", "quote": "原文中恰好可核对的短片段"},
    {"id": "E2", "source": "paper.pdf", "locator": "page 5, Figure 1", "quote": "原图注中的短片段", "figure": "assets/actual-figure.png"}
  ],
  "uncertainty": ["示例：扫描页 OCR 置信度限制"],
  "result_fields": {}
}
```

## 3. 块类型与映射

| 类型 | 内容 | 推荐映射 |
|---|---|---|
| `text` | `label` 与 `text` | 正文占位符；标签加粗 |
| `bullets` | `items` | 原生项目符号，不把“•”写进文本 |
| `numbered` | `items` | 原生自动编号 |
| `stat` | `label` 与 `text` | 结果强调；仍需源证据 |
| `figure` | `path`、`caption`、`fit` | 图片区；contain 或 crop，禁止拉伸 |

一页有正文与图时优先 `Two Content` 或等价双栏；只有图时优先 `Picture with Caption`/`Title Only`。缺相应版式时可用相近版式并在 content_layout_map 中记录。图片超过两张时，先考虑拆页而不是继续缩小。

## 4. 证据规则

1. 图中数值与图注必须来自同一图/表及其源文件；图号与正文引用一起核对。
2. PDF 文本抽取会改变空格与连字符，适配器做规范化短引文核对；找不到不等于原文一定不存在，应回到对应页图检查并记录限制。
3. 对 OCR 页，把页码与不确定字符写入 `uncertainty`，不能为了提高“通过率”删掉定位信息。
4. `source` 必须是 case 声明或运行时可解释的实际输入文件；图文件可位于 work 的抽取资产目录。
5. `result_fields` 不复制没核对的任务文字。未知字段留空会触发 partial，而不是造值。

## 5. 页数与文字预算

先服从 task/case 的页数上限。默认主标题不超过两行，正文通常不超过 6 个短段落。16:9 内容页在 16–20 pt 正文下，若阶梯拟合仍失败，优先：删重复措辞 → 将细节移至备注 → 拆页；不要绕过最小字号门。
