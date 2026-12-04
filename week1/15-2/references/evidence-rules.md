# 来源绑定与证据规则（查得到、回得去）

每个**实质节点**（实体）和**每条边**（关系）都必须能回到 `source_id + paragraph_id + quote`。

## 1. 定位规范

- `source_id`：来自 `/input/corpus-manifest.json` 中**该论文**的标识（不是另一篇的标识）。两篇论文各自独立 `source_id`；**根 DOI/title/authors 属于第一篇，不得套到第二篇**。
- `paragraph_id`：**组织方 JATS 段落 ID**，不是 PDF 页码。本包无 PDF 页码，不得自建「第 1 页」「第 2 页」之类的定位。段落无 ID 时 `paragraph_id=null`，用 `section`+`paragraph` 序号并在 `uncertainty` 说明。
- `quote`：原文**逐字短引**（脚本会逐字匹配对应段落正文）。线性化的公式/上下标按线性化文本引用；图像像素、补充附件、底层数据不可得，不引用、不推断。

## 2. 证据强度

| 值 | 含义 | 何时使用 |
|-|-|-|
| `direct` | 原文直接陈述该实体/关系 | 结论句、定义句、直接比较句 |
| `indirect` | 需跨句/跨段推断 | 由实验设计、多处文字组合推出 |
| `context` | 定义范围/方法/前提/转述他文 | 界定实体/关系成立的条件，或作者转述他人 |

`indirect` 与 `context` 不得用于「作者自述的强结论」；综述转述他文必须 `context` 或另标 `statement_type=paraphrased`。

## 3. 逐字匹配

- `quote` 必须是对应 `source_id` 的正文子串；提供 `--paragraphs` 时，`scripts/validate_kg.py` 进一步要求它逐字位于所引用的 `paragraph_id` 内。跨段拼接禁止：跨段证据拆成多个 evidence 条目，不得拼成一条。
- 正文行内公式/上下标被线性化：按线性化后的字符串引用，不还原原始排版。

## 4. 证据禁止事项

- 禁止把整段正文塞进一个 `quote`。
- 禁止改写、翻译或大意转述后放进 `quote`。
- 禁止用论文外的记忆/常识补证据。
- 禁止把「同篇论文的 JSON 与 Markdown 两种格式」当作跨篇证据（同一论文多格式 ≠ 跨篇证据）。
- 禁止引用不存在的图像/补充附件/底层数据中的数值。

## 5. 冲突处理

- 源内冲突（同一篇论文内部两处矛盾）与跨篇冲突（两篇论文矛盾）都**保留双方**，不擅自选一边：在 `uncertainty`（`type=conflict`）或 `alignments` 记录双方 `source_id + paragraph_id + quote`。
- 不得把不同论文的条件、样本、数值合成一个结论。
