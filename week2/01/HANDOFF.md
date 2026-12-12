# challenge-98e5a474 主体冻结与交接记录

## 强制停点状态

本轮仅完成 Skill 主体开发、合成自测和官方 CLI dry-run。未正式提交、未创建正式 Attempt、未执行 Git push 或其他发布操作。dry-run 后再次查询当前账号本题 Attempt，结果仍为空。

**`GITHUB_URL.txt` 是唯一待补文件。当前不是最终完整包的最后一次 dry-run。**

## 1. 事实来源、状态与冲突

- 实际 CLI 下载目录：`/bohr-workspace/session-files/69a6c3eb-62f1-4de0-9e50-e1b0873c1cf9/bohrium/challenge-98e5a474/task/`，只有 `task.md`、`challenge.json`、`config.json`，无论文、数据、草图或正式案例。
- 最新版本：`ARMI:2611.000058v2`，commit `9a926cbffc0bf43107f25b341911de27074ef74d`。ARMI 仓库只有 `README.md` 与 `task.json`。
- 题面状态为 `open`；评分策略为 `harbor_external_verifier`，`contract_status=unknown`，`expected_artifacts=null`。开发与打包采用实际下载题面中的 Harbor Runtime contract，不猜测其他交付文件名。
- 题面写明工具列于 `environment/resources.yaml`，但 CLI 下载和 ARMI v2 均未提供该文件，公开资源路径探测也未取得它。影响：评测环境的具体可执行命令与版本未确认；Skill 只作运行时探测，不静默安装。
- 郑大公开页面配置把本题列入 `p2`，与本轮“第一期”的口述不一致。**截止时间：未确认。**不把通用排期当作本题截止承诺。
- 官方通用文档写明赛事题每位参赛者每题最多 10 次计分提交；未计分的失败不占用。郑大本分站的实际配额/剩余次数未获独立接口确认。
- 当前凭据账号本题历史 Attempt 为空，因此没有可查询的 Attempt ID、`scoringState.state`、`scoreIsFinal` 或 `displayScore`。“上次未出分状态”在当前账号下不适用；没有把顶层 score 当作成绩。
- Playground 与 Bohrium 认证均有效。未在交付文件中保存任何令牌、密码或 AccessKey。

## 2. 运行契约摘要

正式评测安装 Skill 到 `/skills/weekly-skill`，运行 `/input/case.json`、`task.md` 和实际材料。工作文件在 `/app/work`；可编辑源、导出件、预览、验证记录及 `result.json` 在 `/app/output`。`result.json` 必须保留原 `output_contract` 全字段和正确 `case_id`。

平台负责 3 个固定案例、每条件 3 次重复、基础 Agent 对照和白板。运行预算为 64 次模型请求、900 秒、单次响应含推理最多 16384 tokens。主体最多 50 个 UTF-8 文本文件，单文件不超过 500 KB，总计不超过 2 MB，无符号链接或二进制文件。

最终根目录还需 `GITHUB_URL.txt`：第一行为可直接定位本作品的真实 GitHub 公开链接；如需指定位置，第二行为提交目录内相对路径。必须无登录公开访问。

## 3. 冻结主体

- 名称：`source-grounded-scientific-diagrams`
- 本地冻结目录：`/bohr-workspace/session-files/69a6c3eb-62f1-4de0-9e50-e1b0873c1cf9/bohrium/challenge-98e5a474/submission/`
- 文件数：13；总大小：78,737 字节。
- GitHub 上传压缩包：`/bohr-workspace/session-files/69a6c3eb-62f1-4de0-9e50-e1b0873c1cf9/bohrium/challenge-98e5a474/delivery/source-grounded-scientific-diagrams-main.zip`
- 压缩包 SHA-256：`221dd44c8dc1a3135f8ea26fcb073f96f7c1ad94d566835f642dbb69c2f7c514`
- 各文件 SHA-256：见同目录 `SHA256SUMS.txt`。

目录：

```text
SKILL.md
SUBMISSION.md
assets/synthetic_case.json
assets/synthetic_edit_input.svg
assets/synthetic_edit_operations.json
assets/synthetic_relation_spec.json
assets/synthetic_source.md
references/runtime_and_validation.md
references/specification.md
scripts/edit_svg.py
scripts/render_and_verify.py
scripts/result_contract.py
scripts/spec_to_svg.py
```

## 4. 实际检查结果

- Node.js `v26.5.0`、npm `11.17.0`、curl `8.5.0`、tar `1.35`、Playground CLI `0.1.61`、Bohrium CLI `2.10.0`；`playground doctor` 通过。
- YAML frontmatter 仅含合法 `name`/`description`；相对引用、JSON、Python 语法、UTF-8、文件数量/大小、无符号链接、无缓存、无凭据、无个人绝对路径检查均通过。
- `skill-creator` 的 `check_skill.py` 通过；开发检查器对缺少 SKILL.md 的负例非零退出。
- 合成生成：4 个实体、4 条关系、3 个分类、16 个可编辑文本元素，无嵌入位图。
- 首轮 PNG 目检发现 marker 箭头未显示；改为显式矢量端符号后，激活/因果箭头、抑制 T 形端、相关虚线在 PNG 与 PDF 第一页预览中可见，未观察到节点重叠或裁切。
- 4 条关系的 source/target/type/符号断言通过；已有 SVG 局部编辑仅改变 `label-control`，非目标 XML 内容未变。
- ImageMagick `convert` 实际生成 1200×600 PNG 和 1 页 PDF；魔数、PNG IHDR、PDF EOF、`pdfinfo` 页数及 `pdftoppm` 第一页渲染均通过，DejaVu Sans 字体匹配。
- `result.json` 的 partial 初始化、契约全字段、case_id、路径、魔数和 SHA-256 校验通过；完整合成结果校验通过。
- 无效关系规格 exit=2；编辑旧值不匹配、缺字体、缺渲染器、错误 case_id、输入覆盖保护均为 exit=1，并保存错误报告。

这些仅证明合成输入上的脚本行为，不代表正式案例通过、科学判断自动正确、基础 Agent 对照增益或平台成绩。

## 5. 轨迹与主体 dry-run

当前沙箱没有 `/logs/agent`、Claude Code 或 Codex 原生日志。按 CLI 官方自定义框架回退格式，保存了本次实际对话的脱敏 conversation-record JSONL；**它不是原生 Harness 日志**。

- trace：`/bohr-workspace/session-files/69a6c3eb-62f1-4de0-9e50-e1b0873c1cf9/bohrium/challenge-98e5a474/development/development-conversation.jsonl`
- trace SHA-256：`5eae05c6ecbc3b4b4e8983b18e609f1b97c37b95ac31e05315c685c1b9675851`
- `playground trace validate`：`jsonl_events=18`、`usable_events=18`、`valid=true`。

实际主体预检命令：

```bash
playground submit \
  --challenge-id challenge-98e5a474 \
  --outputs bohrium/challenge-98e5a474/submission \
  --trace bohrium/challenge-98e5a474/development/development-conversation.jsonl \
  --bundle-out bohrium/challenge-98e5a474/dry-run/playground-arm-main-scimaster.zip \
  --no-auto-skills \
  --harness SciMaster \
  --dry-run
```

真实结果：`status=dry_run`，18 个 trace steps，13 个主体文件，包完整性检查通过；未含凭据或 GITHUB_URL 占位文件。

- dry-run bundle：`/bohr-workspace/session-files/69a6c3eb-62f1-4de0-9e50-e1b0873c1cf9/bohrium/challenge-98e5a474/dry-run/playground-arm-main-scimaster.zip`
- bundle SHA-256：`d682202f984fb139360e7b4301cfb5f95fca79967234b257604fe1691a625427`
- bundle 大小：202,542 字节。
- provenance：`harness=SciMaster`；模型为 `unknown`，未编造模型名。
- dry-run 前后主体文件哈希一致；dry-run 后当前账号 Attempt 列表仍为空。

## 6. 后续解锁条件

上传 GitHub 时只使用上述 13 个主体文本文件；不要上传开发 trace、检查器、dry-run bundle、自测 SVG/PNG/PDF、缓存或日志。

收到真实公开链接并明确“确认提交”后，才可：无凭据验证公开访问、核对远端与本地 SHA-256、写入 `GITHUB_URL.txt`、重跑完整文件检查与最终 dry-run。只有最终 dry-run 成功，才对同一冻结版本去掉 `--dry-run` 正式提交一次，并保存真实回执与 Attempt ID。

若赛事方强制要求原生 Harness trace，需先在其指定 Harness 中形成真实开发/运行日志，再重新执行 dry-run；当前 conversation-record 不应被描述为原生日志。
