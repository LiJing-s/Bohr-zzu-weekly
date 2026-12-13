# 第三轮最终验证报告

## 官方证据边界

- Attempt 157979：`score=76.3333`、`execStatus=completed`、`harbor_errors=0`、`scoreIsFinal=true`。
- Attempt 158859：`score=74.6667`、`execStatus=completed`、`harbor_errors=0`、`scoreIsFinal=true`。
- 第二轮下降 1.6666 分；官方未提供逐案例或逐评分项原因，不能断言因果。
- 两个 Attempt 的评分日志各请求一次，均因挑战所有者/协作者权限限制被拒绝；原始错误保存在 `handoff/attempt-*-logs-error.txt`。
- 最新题面仍为 v3，挑战赛开放。最终 dry-run 后历史 Attempt 仍只有 157979、158859，本轮没有创建 Attempt。

## 基线与最终回归

| 版本 | 工作目录 | 结果 |
|---|---|---|
| 76.3333 分基线原样运行 | `development/baseline selftest/` | 46/46，全部通过 |
| 仅样本量功能后的候选 | `development/candidate selftest r1/` | 50/50，全部通过 |
| 加 tspan 导出路径后的最终候选 | `development/candidate selftest r2/` | 52/52，全部通过 |

新增 6 项判别覆盖：非均匀 n 拒绝、唯一 n 图例、逐行来源映射保留、图例结果核验、tspan 导出真实文件、可用工具下 PDF 路径选择。46 项原有行为均保留。测试数不换算为正式得分预测。

## 真实产物和视觉核验

同输入 A/B 覆盖数据图、合成机制图和保源 SVG 编辑。真实生成全部 SVG/PNG/PDF，使用当前环境 Noto Sans CJK SC、ImageMagick、LibreOffice、Poppler `pdfinfo`/`pdftoppm`。

- 数据图 B 清楚显示 `A (n=3)`、`B (n=4)`，A/B 数据几何与逐行 mapping 相同。
- 机制图 A/B PNG 字节一致，方向和端符未改变。
- 基线编辑 PNG 的 `Keep me` 错渲为 `rKep`；最终候选的 PNG 和 PDF 均正确，源 SVG 在 A/B 间字节一致。
- 已实际查看受影响图形的 PNG 和 PDF 页面。自动检查没有冒充 OCR 或科学真实性证明。
- A/B 两个合成 complete 结果最终均 `ok=true`，无缺失/越界文件，视觉状态为 pass。

首次 complete 校验因 result 未明确声明 `svg/png/pdf` artifact 键得到 `ok=false`，保留在早期 `final-result-check` 运行日志语境中；修正结果声明后重新校验成功，未将失败轮次计为通过。这是结果组装错误，不用改动生成器解决。

证据汇总见 `AB_COMPARISON.md`，原始文件位于 `development/ab-run/`。

## 独立只读审查

最终独立审查结论：**ACCEPT，未发现可复现高严重性问题**。核查范围包括实际 Agent 可用性、900 秒预算、输出契约、图例宽度、非均匀 n 写图前失败、tspan 路径仅限 PNG、回退逻辑、导出新鲜度、尺寸/哈希、包内容。

审查时 result 尚未完成最终契约更新，因此其“仍为 partial”观察随后已由两个 `final-result-check.json: ok=true` 解决。缺工具时的 tspan 回退经过代码审查，未在移除工具的环境中动态复现；这是明确的验证边界。

## 包、trace 和主体 dry-run

- 冻结主体：6 个文件，164,935 字节。
- UTF-8、frontmatter、JSON、Python 语法、引用、文件数/大小、符号链接、凭据和个人绝对路径检查全部通过。
- 不包含 `GITHUB_URL.txt`，因为用户尚未上传第三轮版本。
- 本轮真实 conversation record：12 events、12 usable events，`valid=true`；未复用前两轮 trace。原生代理日志不可得，使用官方 CLI 支持的自定义框架记录。
- 官方主体 dry-run：`status=dry_run`，成功。
- 主体 bundle SHA-256：`0f8ce6f231a37c3a6794b7db9e786aaee61f303dac4d3801378826a29ef06347`。
- Bundle 大小：354,579 字节，只含 6 个预期 outputs，无 GitHub URL。
- dry-run 后逐文件冻结哈希复核通过，bundle 与冻结副本一致。
- dry-run 后 Attempt 历史仍只有 157979、158859，没有提交或 Git push。

## 未验证事项

三个平台固定案例、正式白板、与基础 Agent 的比较以及第三轮实际分数均未验证。本地 A/B 产物改善不等于正式提分，最终结论只能由后续获授权的正式提交结果确定。
