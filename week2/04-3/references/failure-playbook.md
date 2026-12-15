# 失败处理与增量交付

## 材料缺失

表现：没有接口、参数、步骤、源数据或源文件。  
处理：保留可确认实体；将问题写为 `missing`，使用 `unknown`/虚线或注释，不补造值。缺失关键输入时可只交付 partial。

## 描述歧义

表现：同一编号对应多个部件、代词指向不明、并联/串联不明确。  
处理：列出可能解释及各自证据定位，不选择“最像常识”的一种冒充事实。若歧义影响箭头或连接，优先保留不确定性。

## 证据冲突

表现：正文和图、两个表格、标签与实际数值不一致。  
处理：记录双方来源、版本和定位；不要用覆盖或静默平均消除冲突。任务要求指定优先级时才按该优先级处理，并保留修改记录。

## IR 校验失败

- `unknown_source`：补齐真实 source inventory，不删除 source_refs 逃避检查。
- `missing_source_ref`：回到原材料补证据；仅草稿可用 `--allow-missing-source-refs` 降级为 warning。
- `dangling_relation`：核对原实体 ID 和连接，不自动创建目标部件。
- `duplicate_step_order`：回到正文核对编号。
- `empty_series` / `nonnumeric_y`：读取真实 CSV 列，不填 0 或均值。

## 布局失败

- `Node overlap`：检查显式坐标、rank 和画布；复杂结构使用人工指定的 x/y/width/height。
- `Canvas overflow`：若尺寸可调整，关闭 strict_size 或增加画布；若合同固定尺寸，必须重新布局，不能忽略。
- 图例拥挤：减少无关图元、增加画布，不能删除必要科学实体。
- 自动布局碰撞检查失败时仍可保留预览用于修复，但 result 为 partial。

## 字体缺失或乱码

1. 检查实际字体和字符，不只运行 fc-match 的默认回退。
2. 中文优先 Noto Sans CJK SC；西文、希腊字母和上标使用 DejaVu Sans。
3. 查看 PNG 和 PDF 再渲染图。若字符仍缺失，更换实际覆盖该字符的已授权字体并记录。
4. 不把特殊字符静默改成含义不同的字符；不能确认时保留问题。

## 渲染或 PDF 检查失败

读取 `/app/work/export_record.json` 的实际 returncode/stdout/stderr。确认选择的引擎确实存在，SVG 可解析，Cairo 系统库可用。工具不可用时把对应检查设为 not_checked；没有矢量 PDF 引擎时不要生成栅格 PDF 冒充。

## output_contract 未覆盖

`contract_coverage.unmapped_fields` 非空时状态为 partial。读取实际 case 的字段定义，将真实状态、产物、证据、不确定性映射到对应名称。不要凭空填字段，也不要把未知字段删除。若合同本身矛盾，记录问题并保留可复核产物。

## 时间与预算

先保存 input_manifest、source_map、SVG 和诚实的 partial result，再进行导出、复核和改进。900 秒内优先科学关系正确、可编辑源文件和真实预览，不用大量模型请求装饰已经正确的图。

