# 最小调用示例

> 本页的输入与输出都是**示例**，用于说明接口与流程，不是平台固定案例的结果，也不是预制答案。

## 输入（示例）

`selftest/make_fixture.py` 会生成一套合成材料：一份 2 页的合成论文 `paper.pdf`、一个含封面与内容两个版式的 `template.pptx`、两张合成图，以及描述任务的 `case.json`。全部内容为虚构，仅用于自测。

```bash
python3 selftest/make_fixture.py --out /tmp/fixture
```

生成的目录：

```
/tmp/fixture/
├── case.json
├── paper.pdf
├── paper.md
├── template.pptx
└── figures/fig1_rate.png, fig2_mechanism.png
```

`case.json`（示例）：

```json
{
  "case_id": "selftest-sic-anode-001",
  "source": {"pdf": "paper.pdf", "markdown": "paper.md"},
  "template": {"path": "template.pptx"},
  "figures": [{"path": "figures/fig1_rate.png", "label": "图1"},
              {"path": "figures/fig2_mechanism.png", "label": "图2"}],
  "constraints": {"slide_count_min": 8, "slide_count_max": 10,
                  "required_sections": ["研究问题", "方法", "结果", "限制", "结论"]},
  "output_contract": {"fields": ["case_id", "status", "slides", "pptx", "rendered",
                                 "evidence_map", "template_inheritance",
                                 "consistency_report", "uncertainty", "change_log"]}
}
```

## 调用（示例）

```bash
python3 scripts/ppt_fit.py --case-dir /tmp/fixture --work /tmp/work --out /tmp/out
```

## 输出（示例）

一次实际运行的输出摘要：

```json
{
  "status": "complete",
  "slides": 9,
  "pptx": "/tmp/out/deck.pptx",
  "rendered": {"status": "ok", "pdf": "/tmp/out/deck.pdf", "pdf_pages": 9, "images": 2},
  "issues": []
}
```

`result.json` 中的证据映射片段（示例）：

```json
{
  "slide": 5,
  "title": "结果 · 3.1 倍率性能",
  "evidence": [{
    "section": "3.1 倍率性能",
    "pages": "1-1",
    "claims": ["0.05C 下首次放电比容量为 1820 mAh/g，1C 下为 1150 mAh/g，容量保持率为 63.2%（图 1）。"]
  }]
}
```

继承审计片段（示例）：

```
slides w/o layout    : none
run-level overrides  : 2
verdict              : inheritance-ok
```

## 复跑

同一输入重复运行，`result.json` 的 `slides` 与 `evidence_map` 应一致；`deck.pptx` 的字节可能因 zip 时间戳不同而不同，但页面内容与继承关系一致。
