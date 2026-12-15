# 最小调用示例（内容为虚构，仅说明接口）

三个示例分别对应装置图、技术路线图/流程图和数据图表。每个示例目录包含 `materials.txt`（或 `data.csv`，虚构的输入材料）和 `ir.json`（按材料抽取的中间表示）。`example_01_apparatus/` 另附一次真实运行输出的 `figure.svg`（提交包只允许文本文件，PNG/PDF 请按下面的命令重新生成），**为示例输出，不是正式测试案例结果**。

## 运行方式

在本目录下执行（`$SKILL_DIR` 为本 Skill 所在目录）：

```bash
python3 $SKILL_DIR/scripts/build_figure.py \
  --ir example_01_apparatus/ir.json \
  --materials example_01_apparatus \
  --outdir /tmp/dg_example_01 --dpi 150
```

输出目录包含 `figure.svg`、`figure.pdf`、`figure.png`、`provenance.json`、`validation_report.json`、`export_report.json`、`layout.json`、`result.json`。示例 01 的预期校验结果为 `pass`（37 个元素全部回查到 `materials.txt`）。

仅校验 IR：

```bash
python3 $SKILL_DIR/scripts/validate_ir.py --ir example_02_process/ir.json --materials example_02_process
```

## 示例说明

| 示例 | kind | 覆盖的功能 |
|---|---|---|
| 01_apparatus | apparatus | 4 条泳道、1 个分组、汇合节点、物料/能量/信号/控制四类连接、参数标注 |
| 02_process | process | 步骤编号 1–9、判断节点、回流边、跨泳道数据边、`uncertainties[]` 记录 |
| 03_chart | chart | 两序列折线图，系列来源指向 CSV 列名 |

材料中的数值与装置均为虚构，与任何真实论文无关。
