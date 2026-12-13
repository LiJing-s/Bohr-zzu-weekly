# 第二轮实际修改与证据

## 证据边界

官方 Attempt 157979 的最终成绩为 **76.3333/100**，`execStatus=completed`、`outcome=partial`、`harbor_errors=0`。官方只提供总分和概括性评价。`playground attempt logs 157979 --json` 返回退出码 3：评分日志仅向题目所有者、协作者和管理员开放。因此本轮没有把任何本地缺陷归因于官方失分。

| 证据类别 | 实际证据 | 对应动作 |
|---|---|---|
| 官方记录 | 总分 76.3333，无逐项明细 | 保留有效架构，不推断具体失分案例 |
| 本地复现 | 来源图无 mapping 仍可 verify/complete | 强制来源 mapping，并绑定 verification 与结果 |
| 本地复现 | 普通编辑 SVG 脱离 `.changes.json` 仍可通过 | 绑定变更记录、当前 SVG 和非目标语义检查 |
| 本地复现 | 150 字旋转标签完全出画布仍生成成功 | 生成与 verify 加入文字边界检查 |
| 本地复现 | `outputs.figure.file` 指向缺失文件仍通过 | 扩展输出容器和路径键扫描 |
| 本地复现 | 正负刻度生成重复 SVG ID | 刻度 ID 加入稳定序号 |
| 本地复现 | 字符串 uncertainty 被改成数组 | 按契约 schema 初始化字符串或数组 |
| 回归审查 | 旧 verification 可绕过新 mapping 门槛、`1em` 误拒、`fields` 对象仍类型错误 | 补旧记录重验要求、CSS 字体单位解析和 fields schema 支持 |
| 保留机制 | 映射几何、显式关系端符、导出绑定、保源叶节点编辑、异常退出 | 不重写、不增加无证据新图型 |

## 文件变化

- `scripts/scientific_figure.py`：版本更新为 1.1.0；实现上述验证、边界和契约修复。
- `scripts/selftest.py`：最终共 66 项合成集成/对抗检查。
- `SKILL.md`：明确 mapping、changes、文字越界和 complete 证据要求。
- `references/specification.md`：同步 CLI、契约和结果路径规则。
- `references/method.md`：同步来源映射与保源编辑复核规则。
- `assets/default_style.json`：保持上一轮文件不变。

## 验证推进

1. 未修改基线：46/46。
2. 首轮 5 项修复：57/57。
3. 三项兼容修复：63/63。
4. 变更记录绑定及专项回归：**66/66**。

中间曾有一次新增检查空列表处理错误导致自测中断，未计为通过；修复后均从新的空目录完整重跑。最终 66 项由本轮主流程和独立只读门禁分别复现。

最终没有新增箱线图、饼图、Office/PPTX 等模块，也没有改变上一版的科学内容判读方式。所有正式案例表现仍须由下一次平台评分确认。
