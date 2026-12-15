# 可运行题集示例（合成接口测试）

本例演示四面板、两种关系编码、两组数据、原文数值/单位转录、图文交叉核对和逐图元来源映射。所有实体和数值均为合成接口数据，不是科研结论、正式测试答案或平台成绩证据。

从 Skill 根目录运行完整自检（输出目录必须不存在或为空，且不能位于 Skill 包内）：

```bash
python scripts/self_test.py --work-dir /tmp/editable-graphical-abstract-selftest
```

脚本会实际执行：静态检查 → 同一输入两次生成 → 规格关键字段/layout/SVG 结构哈希比较 → PNG/PDF 导出 → 图例/溯源/六要素审计 → `result.json` 合并 → edit 保留性检查 → 三组负向注入测试。没有可用渲染后端时会诚实报告失败或部分结果，不伪造预览。

输入文件为 `source_notes.txt`、`case.json` 和 `spec.json`。输出仅写入 `--work-dir`，包括两次运行、真实导出记录、复现比较、效率记录、负向测试和命令日志。
