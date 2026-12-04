# 质量门槛与异常处置

## 交付前逐条门槛

- 粒度：一个关系实例；无未拆并列、因果链或不同条件的合并。
- 忠实：主体/客体方向正确；相关未变因果；否定、数值、单位、比较基准和 hedges 完整。
- 证据：quote 在指定来源与页真实存在，且语义上充分支持；不是只含相同关键词。
- 定位：页码和唯一偏移通过 bind/validate；无法确定的段/句位置为 null。
- 来源：源路径与 SHA-256 一致；论文元数据真实；derived_from 和答案 assertion_ids 不悬空。
- 导出：JSON 可解析，ID 唯一，受控词表合法；若生成 JSONL/TriG，其条数与 assertions 一致。
- 诚实：不确定项不被写成事实；change_log 只记实际操作。

自动脚本可强制结构、匹配和部分一致性；语义原子性、证据充分性和科学合理性仍需阅读者判断。

## 异常矩阵

| 情况 | 处置与状态 |
|-|-|
| case.json 缺失/损坏 | 无法识别案例；result.json 若可写则说明具体错误，status=unable；不得猜 case_id |
| task.md 缺失 | 以真实 case.json 为限，记录 contract_limit；若范围不明则 partial/unable |
| PDF 无文本层 | 渲染/OCR 目标页；text_quality=ocr，记录 ocr_limit；OCR 不可用则 unable/partial |
| 仅部分页为空 | 保留其他页已验证结果，渲染空页；未覆盖范围写入 status_reason |
| 原文/材料缺失 | 不补造内容；列出实际查找路径，status=unable |
| quote 找不到 | 回到原文复制连续片段；仍无支撑则移入 missing_evidence |
| 页码冲突/重复匹配 | 修正页码或增加唯一定位；不能解决则标 ambiguity 并降级/移除 |
| 证据跨句或跨图表 | 多个 evidence 条目；标 indirect，保留各自定位，不拼接 quote |
| 图中数值无法辨认 | 不报告该数值，写 cannot_judge；不能由图注臆测趋势 |
| 断言与证据冲突 | 保留 supports/contradicts 双方，quality.flags=conflict，confidence 降级，并写 uncertainty |
| 作者/年份/DOI 未报告 | 填 null/[]，写 not_reported；不得从记忆补齐 |
| 契约字段缺失或类型不识别 | 保留真实 case_id 与已有结果，人工映射；check_contract 退出 2 时不算通过 |
| 预算/时间不足 | 保存合法的部分 JSON 和已验证导出，status=partial，列未完成范围 |
| 工具失败 | 记录真实工具、退出码/错误摘要和替代路径；不得写成成功运行 |

## 常见误判

- 「匹配成功」不等于「证据充分」。
- 「原文有相同关键词」不等于支持该关系方向。
- 「案例状态 success」不等于论文结论被外部独立验证。
- 「文件已生成」不等于 output_contract 已满足。
