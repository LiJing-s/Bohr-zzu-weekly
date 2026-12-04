# 限定强度阶梯与守恒口径（qualifier ladder）

翻译时不得跨级改写断言强度；本表是"关系准"自查的机械口径。

## 断言强度阶梯（弱 → 强）

| 层级 | 英文 | 中文 | 说明 |
|---|---|---|---|
| 1 未知/不清楚 | uncertain, unclear, unknown | 尚不清楚、未知 | 原文明说未知，译文不得写"可能"或更强 |
| 2 可能 | may, might, could, possibly, perhaps, potentially | 可能、也许 | 可能性，不得升为"提示/表明" |
| 3 提示 | suggest, imply, indicate, point to, be consistent with | 提示、暗示、表明（弱） | 弱证据，不得升为"证实" |
| 4 展示 | show, demonstrate, reveal, find, observe | 表明、显示、发现、观察到 | 中等证据，不得降为"可能"、不得升为"证实" |
| 5 证实 | confirm, prove, establish, verify, validate | 证实、证明、确立、验证 | 强结论，不得降级 |

## 弱化与限定词（结果的一部分，不得删）

- 范围限定：preliminary（初步）、in vitro（在体外）、in vivo（在体内）、under these conditions（在本条件下）、
  in this setting（在本设定下）、to our knowledge（据我们所知）、in this cohort（在本队列中）。
- 频率/程度：often、sometimes、rarely、generally、mostly、partly、somewhat、tend to。
- 这些词弱化或限定结论的适用范围，删除或改写会扩大断言强度，视为关系错误。

## 否定范围（不得因语序重排改变）

- `not all`（并非所有）≠ `none`（没有一个）。
- `cannot` / `does not necessarily`（未必）≠ `does not`（并不）。
- `not only ... but also`（不仅…而且）的并列关系不得改成因果。
- 双重否定按原文保留，不得化简成肯定（除非目标语言约定并写依据）。

## 因果 / 相关 / 让步（不得混淆）

- 因果：causes, leads to, results in, induces, drives → 导致、引起、促使。
- 相关：associated with, correlated with, linked to, related to → 与…相关、与…有关联。
- 让步/转折：although, though, whereas, however, nevertheless, despite, while → 尽管、然而、不过、尽管…但。
- 条件：if, unless, only when, provided that → 如果、除非、只有当、在…条件下。

## 量词与限定

- all（全部）≠ most（大多数）≠ some（一些）≠ few（少数）。
- at least（至少）、at most（至多）、no more than（不超过）逐字保留。
- each / every（每个）与 any（任一）区分。

## 使用方式

逐段翻译后按此表回扫：数字/单位/公式/引用/图表指代用脚本机械比对；否定、限定强度、因果/相关/让步、指代由人工对照本表复查。
凡跨级或删弱化词的，立即修正并记入 `change_records`（type=`qualifier`）。
