# 阅读15｜文献知识图谱构建 提交摘要

- **Challenge ID**: `product-arena-10-760d1a0b`（阅读15｜文献知识图谱构建）
- **Attempt ID**: `140236`
- **提交时间**: `2026-12-03T16:41:34+00:00`
- **作者**: `bohr64b3a4`（id 4768499）
- **Harness**: SciMaster
- **Skill**: `literature-kg-builder/`（14 文件，71.1KB）
- **Bundle**: `playground-arm.zip`，SHA256 `8f8370ba488b8d317cc13a670bdaf5526b61dcb86451073812ae054168eb4658`，256177 字节，56 条目
- **会话日志**: `trace-submit-10.jsonl`（16 事件）

## Skill 覆盖方向

实体识别（7 类实体）+ 关系抽取（9 类关系）+ 来源绑定（source_id + JATS paragraph_id + 逐字短引）+ 实体对齐（别名归一/合并/不合并判定）+ 图谱查询（≥3 个真实查询）+ 增量更新（第一篇基线 → 第二篇增量）。

## 评测状态

- `state = queued`（排队中，非评测中）
- `queue_position = 1187`
- `provisional_score = null`，`score_is_final = false`
- 评分策略：`human_review_only`（人工评审，满分 100）

## 状态查询

```bash
playground status --attempt-id 140236
playground attempt list
```

## 说明

- 正式 3 个固定案例、对照白板与测评结果由平台提供；本提交未包含预制答案或伪造成绩。
- GitHub 公开链接项未放置 `GITHUB_URL.txt`，按题面该项缺交仅该项 0 分。
