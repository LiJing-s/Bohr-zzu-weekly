# 使用与方法说明

## 1. 安装与依赖

Skill 本体只依赖 Python 3.9+ 标准库，无需安装任何包。

渲染与导出检查依赖系统工具，缺任一项时对应步骤会降级并在结果中说明：

| 工具 | 用途 | 缺失时 |
|-|-|-|
| `soffice` / `libreoffice` | pptx → pdf | `rendered.status = failed`，pptx 仍生成 |
| `pdftotext` | 从 PDF 抽正文 | 改用 Markdown/纯文本输入；两者都没有则 `failed` |
| `pdftoppm` | PDF → 逐页 PNG | 无 PNG，人工核对需自行导出 |
| `pdffonts`、`pdfimages`、`pdfinfo` | 记录字体替换与图片存活 | 相应字段为空 |

## 2. 调用

```bash
python3 scripts/ppt_fit.py --case-dir /input --work /app/work --out /app/output
```

| 参数 | 默认 | 说明 |
|-|-|-|
| `--case-dir` | 无 | 案例目录，其中应有 `case.json` |
| `--case` | 无 | 直接指定 `case.json` 路径（与 `--case-dir` 二选一） |
| `--work` | `/app/work` | 中间文件目录 |
| `--out` | `/app/output` | 结果目录 |

退出码：`0` 表示生成完成（含 `partial`），`1` 表示输入无法解析。

## 3. 输入格式

`case.json` 示例（字段名可调整，脚本按 `SKILL.md` 的顺序回退查找）：

```json
{
  "case_id": "case-001",
  "source": {"pdf": "paper.pdf", "markdown": "paper.md"},
  "template": {"path": "template.pptx"},
  "figures": [{"path": "figures/fig1.png", "label": "图1"}],
  "constraints": {
    "slide_count_min": 8, "slide_count_max": 12,
    "required_sections": ["研究问题", "方法", "结果", "结论"]
  },
  "output_contract": {"fields": ["case_id", "status", "slides"]}
}
```

`required_sections` 用中文或英文关键词与论文章节标题做包含匹配，匹配不到就记进 `uncertainty`，不会编造。

## 4. 关键方法

**模板保真的写法。** 常见做法是用库新建一份演示文稿再把模板的配色抄过来，母版与版式其实没有被使用。这里改为把模板当容器：`ppt/slideMasters/**`、`ppt/slideLayouts/**`、`ppt/theme/**` 原样保留，新增的 `ppt/slides/slideN.xml` 只通过 `p:sldLayoutId` 关系引用版式，页面里只出现带 `idx` 的占位符。字体、字号、颜色、项目符号全部来自版式与主题，`check_inheritance.py` 可以直接读出这条链路。

**几何继承。** 占位符的 `<p:spPr>` 只写从版式占位符复制过来的 `a:xfrm`。这样既保持继承（版式改了、页面跟着改），又避免某些渲染器在缺少显式几何时把文本框当成自适应宽度，导致文字跑出页面。

**溢出判定。** 按字符视觉宽度（CJK 1.0 em、ASCII 0.53 em）估算每行可容纳字数，得到所需高度；与文本框高度比较后从 18 pt 逐档下调，最低 11 pt，仍不够就删末条要点。判定是估算，不是排版引擎的精确结果，因此只作为筛查，最终以导出的 PNG 为准。

**两栏图文页。** 有图的页面把正文框收窄到 10.4 cm，图片放右栏并按原始宽高比缩放，宽高比偏差超过 2% 记为问题。

**页脚与页码。** 放在版式里，页面不重复写。整册一致性因此由继承保证，而不是靠逐页复制。

## 5. 输出解释

`result.json` 的字段：

| 字段 | 含义 |
|-|-|
| `case_id` | 案例标识，原样来自输入 |
| `status` | `complete` / `partial` / `failed` |
| `slides[]` | 每页的 `kind`、`title`、`claim`（页级主张）、`bullets`、`notes`、`layout`、`evidence` |
| `evidence_map[]` | 每页对应的章节标题与起止页码、引用的原句 |
| `template_inheritance` | 每页引用的版式、占位符类型、显式格式覆盖数；主题字体与配色 |
| `consistency_report` | 标题几何是否一致、字号阶梯、页脚页码是否来自版式、图片宽高比 |
| `rendered` | PDF 路径、页数是否与幻灯片数一致、PDF 实际使用的字体、图片数量、PNG 列表 |
| `uncertainty` | 未满足的约束与偏离，逐条说明 |
| `change_log` | 从读输入到自检的每一步，以及每一次偏离 |

## 6. 自查方法

```bash
python3 scripts/check_inheritance.py out/deck.pptx --json out/inheritance.json
python3 scripts/check_consistency.py out/deck.pptx --strict --json out/consistency.json
python3 scripts/render_check.py out/deck.pptx --out out/render --json out/render.json
```

判读：

- `slides w/o layout` 必须为 `none`，否则说明有页面没有引用版式。
- `run-level overrides` 越少越好；本实现通常只有图注的 1–2 处。
- `font ladder steps` 应 ≤ 4。
- `rendered.fonts` 里若出现与模板主题字体不同的名字，说明导出时发生了字体替换，需要在汇报材料中说明。

## 7. 限制

- 章节切分依赖标题正则，扫描版 PDF 或没有标题的散文体会退化成整篇一段。
- 文本溢出是字符宽度估算，不能替代真实排版引擎。
- 只处理 PNG/JPEG 图片，矢量图（EMF/SVG）按未知尺寸处理。
- 表格、公式、多媒体未纳入生成范围。
- 生成内容的取舍规则是"带数字的句子优先"，属于启发式，不替代作者判断。

## 8. 失败处理

输入缺失、模板损坏、导出失败都会写出到 `--out` 的 `result.json`，`status` 为 `failed`，`error` 说明原因，不会留下半成品 pptx 冒充成功结果。
