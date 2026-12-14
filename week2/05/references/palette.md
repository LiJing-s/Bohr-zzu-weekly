# 固定色板

所有 SVG 颜色必须来自本文件。审计脚本允许下列六个编码色和固定中性色；透明度不能用来偷偷引入新色相。

## Okabe–Ito 编码色（单图最多使用六色）

| 角色 | HEX | 建议用途 |
|---|---|---|
| blue | `#0072B2` | 问题/对照/负向（发散图） |
| orange | `#E69F00` | 方法/处理 |
| green | `#009E73` | 结果/正向 |
| vermillion | `#D55E00` | 风险/抑制/显著警示 |
| purple | `#CC79A7` | 结论/另一分组 |
| sky_blue | `#56B4E9` | 次级分组/高亮 |

## 固定中性色（不作为科学分组）

| 角色 | HEX |
|---|---|
| white | `#FFFFFF` |
| ink | `#1A1A1A` |
| dark_gray | `#333333` |
| mid_gray | `#666666` |
| line_gray | `#B3B3B3` |
| light_gray | `#E6E6E6` |
| panel_fill | `#F5F5F5` |
| pale_blue | `#E5F1F7` |
| pale_orange | `#FBF1DC` |
| pale_green | `#E2F2EC` |
| pale_purple | `#F5E8F0` |

面板浅色仅用于背景分区；若需新增颜色，应先修改本文件和审计脚本的同一版本，并记录原因，不能只为装饰扩色。
