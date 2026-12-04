# Nanopub Assertion Extractor

面向真实科研材料的原子断言、页级证据与来源追溯 Skill。版本 2.0.0。

## 内容

- `SKILL.md`：运行时入口与完整调用顺序。
- `references/`：字段字典、拆解/证据规则、契约适配、异常处理、导出映射。
- `assets/nanopub.schema.json`：规范输出的 JSON Schema（draft-07）。
- `assets/example-output.json`：3 条合成断言的最小示例。
- `assets/example-corpus.json`：20 条合成断言及边界情形，配套 `example-corpus-paper.txt`。
- `scripts/`：输入盘点、分页提取、证据绑定、结构与契约校验、JSONL/TriG 导出。
- `tests/run_tests.py`：8 组合成回归测试，含必须失败的异常路径。

**所有 examples 和 tests 都是合成数据，不是平台正式案例、答案或成绩。**

## 环境与依赖

- Python 3.8+；除 PDF 原生文本提取外，脚本只使用 Python 标准库。
- PDF 原生文本提取调用 `pdftotext -layout -enc UTF-8`。无文本层时使用运行环境提供的渲染/OCR 工具。
- 不需要联网、API token、第三方 Python 包或作者本地文件。
- JSON Schema 文件可由下游 `jsonschema` 工具使用，但运行时脚本不依赖该包。

## 快速验证

在本目录执行：

```bash
python3 tests/run_tests.py
python3 scripts/extract_pages.py --source assets/example-paper.txt --work /tmp/nanopub-demo
python3 scripts/validate_result.py --result assets/example-output.json --pages /tmp/nanopub-demo/pages.jsonl
python3 scripts/export_nanopub.py --result assets/example-output.json --out-dir /tmp/nanopub-demo/export
```

正式运行以 `/skills/weekly-skill` 为 Skill 目录、以 `/input/case.json` 和 `/input/task.md` 为事实入口，详见 `SKILL.md`。

## 可复核性设计

每条证据记录原文 quote、页码、唯一字符区间、匹配方式（精确/规范化）和偏移基准；每条来源记录真实文件 SHA-256。校验脚本独立复核绑定结果。自动检查不替代语义充分性判断，也不能证明论文结论本身正确。

## 限制

- 当前规范模型、校验器和导出器以单一主来源为核心；多文档须分别提取、逐来源校验并保持各自来源链，合并输出须按案例契约另行复核。
- 未实际渲染图像时，不从图注推断图中数值或趋势。
- TriG 是 Nanopublication 风格的本地序列化，不包含签名、可信时间戳或网络发布。
- 案例 `output_contract` 的自然语言描述和完整类型约束仍需 Agent 阅读；契约脚本报「无法识别」时必须人工复核。
