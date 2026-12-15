# 异常处置与降级边界

| 异常 | 处理 | 不得做的事 |
|---|---|---|
| 模板无可用版式/解析失败 | 用 resources 中另一兼容 PPTX 解析器核实；仍失败则保留 partial 与错误 | 用默认空白 deck 冒充模板 |
| 缺标题/正文/图片占位符 | 选最近版式；用主题风格替代框；记录 fallback | 隐藏 fallback 或谎报继承 |
| 长标题/正文溢出 | 缩短、换行、移至备注、拆页、使用字体阶梯 | 缩到最小字号以下或删掉关键限定 |
| 字体缺失 | fc-match 选实际可用替代；记录 East Asian 与 Latin 替换；全册复查 | 只改请求名、不看导出替换 |
| 任务强制嵌入字体 | 用已有 Office 能力实际嵌入并检查 fntdata；否则 partial/阻塞最终化 | 把 embed 偏好标志当作字体文件 |
| PDF 无文本层 | PDF render + OCR，回看原页；记录 OCR 不确定性 | 凭论文标题补全结果 |
| 图源失效 | 回到原论文对应页重新提取；保留图号；仍缺则记录 | 用装饰图或生成图替代科研结果 |
| 图片变形 | contain；确实需要裁切时用对称 crop 并记录 | 直接拉到目标宽高 |
| EMF/WMF 或图片丢失 | 用已声明 Office/图像工具转换；核对 PDF/PNG | 静默丢图后仍写通过 |
| LibreOffice 导出失败 | 查 work/export.log；隔离 profile；换 resources 中真实 Office 兼容渲染器并重跑所有检查 | 用 HTML 浏览器截图冒充 PPTX 渲染 |
| PDF 与 PPTX 页数/文本不一致 | 回修字体、元素、备注或导出设置；重新 build/export | 手工修改 check 字段 |
| output_contract 缺字段值 | 在 result_fields 补有证据的值；无法获得则 status:partial 与 uncertainty | 编造字段值使字段“非空” |
| 900 秒预算不足 | 先保存 partial、可编辑 PPTX、已完成页和日志；列出剩余门 | 跳过全册检查后宣称完成 |

## 本地路径与日志

所有缓存位于 work，最终工件位于 output。导出日志会记录渲染器输出；若日志可能含用户敏感信息，不复制进最终报告。适配器无网络请求，不读凭证目录，不运行动态字符串代码。

## 重新运行

变更 deck_plan、图文件或模板后必须重新 build/export/finalize，旧 export_check 与 visual_review 不得沿用。仅修复文档说明不需要重跑 PPTX；仅修复 PNG 说明不能修复 deck 本身。
