# 运行时与 output_contract 适配

## 两层产物

- **内部规范层**：`/app/work/extraction.json` → 绑定后的 `extraction.bound.json`。固定使用 schema 2.0，便于校验、复用和导出。
- **最终契约层**：`/app/output/result.json`。必须含真实 `case_id`，并逐字满足案例 `output_contract` 与 `task.md`。

不要先假定固定案例字段。`inspect_case.py` 会递归查找 `output_contract/outputContract/required_fields/requiredFields`，但仍须阅读其内容和任务说明。

## 无显式契约

把通过校验的规范结果复制为 `/app/output/result.json`。至少包含 case_id、主结果、证据/来源定位、status 与 uncertainty；可附 answers 和导出文件。

## 有显式契约

1. 先列出 required 字段、类型、嵌套路径、数组项结构和是否允许额外字段。
2. 将规范字段映射到案例字段。例如：案例主结果字段承载 assertions/answers；证据字段承载 quote+locator+match；来源字段承载 paper+provenance；状态与不确定字段保留相同语义。
3. 契约只要求某个主结果字段时，把完整规范结果放在该字段中，而不是在顶层添加一套可能不被读取的平行字段。
4. 顶层 `case_id` 始终保留。若契约另指定状态枚举或字段格式，以契约为准，同时在允许的说明字段中记录限制。
5. 必需字段无法完成时仍保留字段，使用符合契约的空值/空数组，并在任务允许的状态/不确定字段说明原因；不要用虚构值填坑。
6. 若契约是 JSON Schema，除 `check_contract.py` 的必填检查外，还应按类型逐项人工复核；脚本不是完整 JSON Schema 运行时。

`check_contract.py` 识别 JSON-Schema-like required/properties、fields 列表/映射和 required_fields 列表。无法识别的自然语言或其他结构会退出 2，此时必须人工逐字段核对，不得将警告解释为通过。

## 多材料与预算

- 多份 PDF 分别在独立工作目录提取，记录各自源哈希；合并时每条 provenance 指向自己的来源，页码只在同一来源内解释。当前校验器面向单一主来源：先逐来源校验，再按案例契约合并；不要把未适配的多来源合并文件宣称为已通过本校验器。
- 优先完成契约字段、显式问题和目标章节，再扩展背景断言与可选导出。
- 每批写入磁盘；中断前保证 result.json 是合法 JSON，而非未闭合的流式片段。
- 预算不足时保留已验证断言，status=partial，并列出未覆盖页/章节。不要为了数量跳过绑定和校验。
