# 郑大分站赛第一期：`source-bound-schematics` 主体开发与预检交接

## 1. 当前状态与强制停点

- Challenge ID：`challenge-98e5a474`；最新下载版本仍为 `ARMI:2611.000058v2`。
- 已完成：最新题面复核、Skill 与必要文本资源开发、14 项真实合成回归、真实 SVG/PNG/PDF 生成和预览检查、提交包静态检查及逐文件 SHA-256 核验。
- **未完成：官方 `playground submit --dry-run`。原因是当前运行环境未提供本轮真实原生会话日志；没有伪造、转换或复用历史 trace。**
- `GITHUB_URL.txt` 尚未创建。本阶段不是最终完整包的 dry-run，也不存在“最终完整包预检通过”的结论。
- 未正式提交，未创建正式 Attempt，未执行 Git push，未创建或登录 GitHub 仓库，未发布任何作品。

收到真实、可读取的本轮原生 trace 后，可继续执行而非正式提交的命令：

```bash
playground submit \
  --challenge-id challenge-98e5a474 \
  --outputs /bohr-workspace/session-files/0ad16dc4-e9b7-496a-b139-fd8939d66017/bohrium/source-bound-schematics \
  --trace <本轮真实原生会话日志> \
  --dry-run
```

必须在 dry-run 成功后才可执行冻结验收；当前目录以本文件的 SHA-256 清单标识版本，不把静态检查冒充官方 dry-run。

## 2. 主体目录与交付文件

主体目录：

`/bohr-workspace/session-files/0ad16dc4-e9b7-496a-b139-fd8939d66017/bohrium/source-bound-schematics`

传输归档：

`/bohr-workspace/session-files/0ad16dc4-e9b7-496a-b139-fd8939d66017/bohrium/source-bound-schematics-main.zip`

归档 SHA-256：`64229dbebe031686d9c109f7be0b5053970829b32fb8ab531c5885551f425420`。

此 ZIP 只是便于下载和转移的主体文本文件归档，**不是 CLI 生成的正式提交 bundle**。上传 GitHub 时应解压并保持以下相对结构，不要把 ZIP 本身当作 Skill 主体。

| 相对路径 | UTF-8 字节数 | SHA-256 |
|---|---:|---|
| `SKILL.md` | 12777 | `f9456d71ade6bab52bdd7cefeb1cd50dd0138876ce34b0bef197584f038b2944` |
| `SUBMISSION.md` | 4894 | `ac7e88097143b3308be0bfd2ab90bd25673a3cfe304ff90232429ba5b8727bf8` |
| `assets/synthetic_case.json` | 644 | `0333ff6b4025fda6fad5abb70bffdd10eacc2482ac929da3593af1b270748b01` |
| `assets/synthetic_edits.json` | 376 | `712eccec426854bdf375ff7bec15f2755f1ff68e77d2d7fd068ee147638d4a57` |
| `assets/synthetic_source.md` | 760 | `db8bad1068f4a9cb8f9f9d918d75289cfc48a58f1c256f101e36ce068370d2d4` |
| `assets/synthetic_spec.json` | 2250 | `d63ef90cf72e4adfa2185dad53b11e4bf3e1c66af5c8f20927e5e578c1028247` |
| `references/quality_and_recovery.md` | 4932 | `c19704488c51f6a0b0dee6fc01ca30083675255a75192759d3cb4d2a58ecf051` |
| `references/specification.md` | 9396 | `3ee6dfecbea38d2ae1decadaf3760f33b9415e24cf2909334c3e8dd519121a45` |
| `scripts/case_result.py` | 12445 | `218a7f1354aa1d0fcb2aff5ce900eb856c0499dc893d6ef312243643563cb4ce` |
| `scripts/check_package.py` | 7864 | `5805294e166c6f50e9681d54b97295b98a5e92831f3624f29b316e0446e7e40a` |
| `scripts/diagram.py` | 54673 | `24e16206fcdd97419122da1270c892df9d1f7eff81d0ff77308cd7d2f003f95d` |

合计 11 个文本文件、111011 字节。不包含开发 trace、凭据、渲染缓存、正式案例答案或合成 PNG/PDF。`MANIFEST.sha256` 已通过 `sha256sum -c` 逐项验证。

## 3. 题面与资源事实

最新下载目录：

`/bohr-workspace/session-files/0ad16dc4-e9b7-496a-b139-fd8939d66017/bohrium/challenge-recheck-20261213`

其中仍只有 `task.md`、`challenge.json`、`config.json`。题面引用 `environment/resources.yaml`，但该文件未随当前任务包提供；实际案例 `input/output_contract` 也未提供。已明确记录为未完整核验，未声称读取过这些缺失文件，未创造官方字段。随 Skill 的 `assets/synthetic_case.json` 明确标注为合成测试契约。

公开状态为 `open`，`roundEndAt=null`，**截止时间未确认**。题面和 CLI 未给出提交次数上限，**提交次数上限未确认**。评分策略为 `harbor_external_verifier`，`expected_artifacts` 为空、`contract_status=unknown`，未据此猜测平台交付文件名。

运行契约确认：评测把实际 Skill 安装至 `/skills/weekly-skill`；正式输入为 `/input/case.json` 与 `task.md`；工作文件在 `/app/work`，最终结果在 `/app/output`；预算为 64 次模型请求、900 秒、每次响应含推理最多 16384 tokens；平台负责 3 个固定案例、每条件 3 次重复及基础 Agent 对照和白板。

## 4. 历史 Attempt 与认证

认证已通过；此处不记录任何凭据。只读查到：

| Attempt | `status` / `outcome` | `scoringState.state` | `scoreIsFinal` | `displayScore` |
|---|---|---|---|---:|
| 158204 | scored / partial | final | true | 63.3333 |
| 157502 | scored / partial | final | true | 77.3333 |
| 157253 | scored / partial | final | true | 78 |

这些是历史结果，不是本轮效果，也没有将 `outcome=partial` 误写为评测未完成。主体开发后再次只读查询，仍只有上述最近三次正式 Attempt，本轮未新增正式 Attempt。

## 5. 环境与工具探测

开始时实测：Node.js 26.5.0、npm 11.17.0、Playground CLI 0.1.61、Bohrium CLI 2.10.2、Python 3.12.4；本地存在 ImageMagick、LibreOffice、PDF 文本/渲染工具和 `fc-list`，不存在 CairoSVG、rsvg-convert 或 Inkscape。此清单仅说明开发机状态，不代表评测环境保证。

过程中沙箱实例发生一次替换，工作区文件经读取确认保留。替换导致根文件系统中的 Playground CLI 和登录状态丢失，随后按官方安装脚本恢复同版本 CLI 0.1.61，并用本会话已授权凭据恢复认证。主体目录、回归输出和校验值均保留，随后重新执行了结构、清单及状态检查。

## 6. 真实合成自测

验证根目录：

`/bohr-workspace/session-files/0ad16dc4-e9b7-496a-b139-fd8939d66017/bohrium/validation/contract tests v2`

汇总：`summary.json` 中 14 项全部按预期退出并通过断言，`passed=14`、`failed=0`。全部输入为自造合成示例，不代表平台正式案例通过或科学正确性获外部确认。

覆盖内容：

1. 含空格路径下生成可编辑 SVG；4 个实体、3 条关系、16 个可编辑文本元素，无嵌入位图、无实体框重叠。
2. activation 与 inhibition 的关系类型、源/目标方向和符号检查通过；随后实际目检渲染预览。
3. 局部标签编辑成功，原 SVG 的 SHA-256 未变，`non_target_changes=[]`。
4. LibreOffice 实际渲染 PNG 1101 × 621 像素；PDF 为 1 页，`pdfinfo` 成功打开，`pdffonts` 显示 DejaVu Sans 字体嵌入。PDF 还经 `pdftotext` 和 `pdftoppm` 实际解析/渲染，提取到图题、实体与图例文本。
5. 人工预览检查发现 ImageMagick 的 marker 呈现不足，并发现原布局两条入向连接共点可能遮挡抑制端点；已修改代码分离目标端口并重跑 14 项回归，最终 PNG 和 PDF 栅格预览均已查看。
6. 合成 `result.json` 完成 partial 初始化、partial 校验和 complete 校验；原合成字段齐全，`case_id=synthetic-relay-001`，3 个真实产物路径均有效。
7. 故意失败用例均按预期非零退出：无效关系引用、预期文本不匹配、原地修改、重复输出未授权覆盖、无渲染器、缺字体、错误 `case_id`、complete 结果遗留空字段。

SVG、PNG、PDF 及这些日志只用于本地开发验证，不属于 GitHub 主体文件。

## 7. 静态检查

- 自编 `scripts/check_package.py` 主体模式：`status=pass`，11 文件、111011 字节，无错误；唯一警告是 `GITHUB_URL.txt` 按本轮要求暂缺，因此 `final_package_ready=false`。
- `skill-creator` 的 `check_skill.py`：`OK: 11 files, 111011 bytes`。仅采用其结构与文本检查，没有把本赛事 Skill 注册成个人云端 Skill。
- `--final` 模式因缺少真实 GitHub URL 返回 1，并明确报告 `Final package requires GITHUB_URL.txt`，属于预期失败用例。
- `MANIFEST.sha256`：11/11 文件 `OK`。
- Python 语法通过实际执行和 `ast.parse`；YAML frontmatter、UTF-8、相对引用、文件数量/大小、符号链接、缓存、凭据、未声明个人路径均按脚本检查。

报告路径：

- `validation/package-check.json`
- `validation/final-mode-expected-failure.json`
- `validation/MANIFEST.sha256`

## 8. Trace 检查与 dry-run 阻塞

已检查 CLI 文档指向的 `/logs/agent`、Claude/Codex/OpenCode 常见目录、`PLAYGROUND_TRACE` 设置、当前会话目录及若干常见运行时位置，未找到本轮真实原生 JSONL 会话。沙箱替换后再次进行受限检查，仍未发现。

真实 trace 文件路径：**未找到，无路径可报**。

因此没有执行 `playground trace validate`，也没有执行 `playground submit --dry-run`，没有生成官方 dry-run bundle 或其 trace steps 摘要。历史 Attempt 自带 raw messages 不是本轮开发会话，不能替代。

## 9. 尚待处理事项

1. 需要可读取、真实且属于本轮开发过程的原生 trace，才能进行官方主体包 dry-run；成功后才能执行冻结验收。
2. 真实 GitHub 公开链接和 `GITHUB_URL.txt` 待用户上传后提供；本轮没有编造占位链接。
3. 截止时间未确认；提交次数上限未确认。
4. `environment/resources.yaml` 未随任务包提供，评测工具声明未完整核验。
5. 正式案例的实例 `input/output_contract` 未随任务包提供，尚不能核验正式 `result.json` 的具体字段。

在用户后续提供真实公开链接并明确说“确认提交”之前，不进入补链后的最终 dry-run 和正式发布阶段。
