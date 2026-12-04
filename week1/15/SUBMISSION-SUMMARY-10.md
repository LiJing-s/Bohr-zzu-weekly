# 阅读15｜文献知识图谱构建 提交摘要（含 GitHub 链接）

- **Challenge ID**: `product-arena-10-760d1a0b`（阅读15｜文献知识图谱构建）
- **Attempt ID**: `140748`（重新提交，含 GitHub 链接；旧提交 140236 不含链接）
- **提交时间**: `2026-12-04T03:58:03+00:00`
- **作者**: `bohr64b3a4`（id 4768499）
- **Harness**: SciMaster
- **Skill**: `literature-kg-builder/`（15 文件，71.2KB）
- **Bundle**: `playground-arm.zip`，SHA256 `aefab1fd303fdcf2b2463e2ad7cc0d800e9d970b3fe0e68658046df03267839c`，262713 字节，59 条目
- **会话日志**: `trace-submit-10.jsonl`（22 事件）

## GitHub 公开作品链接（5 分附加项）

- **链接**：https://github.com/LiJing-s/Bohr-zzu-weekly/tree/main/week1/15
- **GITHUB_URL.txt**：已置于提交目录根（`literature-kg-builder/GITHUB_URL.txt`），第一行为直接指向作品目录的链接。
- **核验**：仓库经 GitHub API 确认为 public、default_branch=main；`week1/15` 含 SKILL.md、playground-arm.zip、submission-result-10.json、trace-submit-10.jsonl、SUBMISSION-SUMMARY-10.md。

## Skill 覆盖方向

实体识别（7 类实体）+ 关系抽取（9 类关系）+ 来源绑定（source_id + JATS paragraph_id + 逐字短引）+ 实体对齐（别名归一/合并/不合并判定）+ 图谱查询（≥3 个真实查询）+ 增量更新（第一篇基线 → 第二篇增量）。

## 评测状态

- `state = queued`（排队中，非评测中）
- `queue_position = 1148`
- `provisional_score = null`，`score_is_final = false`
- 评分策略：`human_review_only`（人工评审，满分 100 + GitHub 链接 5 分）

## 状态查询

```bash
playground status --attempt-id 140748
playground attempt list
```

## 说明

- 正式 3 个固定案例、对照白板与测评结果由平台提供；本提交未包含预制答案或伪造成绩。
- 以本次提交（140748）为准；旧提交 140236 不含 GITHUB_URL.txt。
