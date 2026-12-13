# 第二轮优化验证与主体 dry-run 报告

## 范围与官方证据

- Challenge：`challenge-1bd90d8a`
- 最新下载题面：`ARMI:2611.000059v3`，与上一轮一致
- 挑战赛状态：`open`
- 上一轮 Attempt：157979，最终分数 **76.3333/100**
- 本轮正式提交：未执行；新 Attempt：未创建
- 本轮工作只使用合成输入，未读取或携带平台三个正式案例

最新下载包仍只有 `task.md`、`challenge.json` 和 `config.json`，未提供 `environment/resources.yaml` 或具体案例 `output_contract`。官方评分日志读取被拒绝：仅题目所有者、协作者和管理员可用。除总分和概括性评价外，没有逐案例、逐重复或逐评分项失分证据。

## 基线与最终回归

- 六个基线主体 SHA-256 与上一轮冻结清单全部一致。
- 上一轮冻结目录保持不变，本轮使用独立开发目录。
- 基线复现：46/46。
- 最终候选：**66/66，退出码 0**。
- 最终运行目录：`development/round2 selftest r4/`。
- 独立窄范围门禁在同一候选上再次得到 66/66，指定范围内 **0 个高严重性问题**。

66 项覆盖既有分组柱状图、热图、关系图和保源编辑，以及以下新增或加强场景：

- 来源数据/关系 SVG 缺 mapping 时拒绝 verify；complete 必须声明并绑定 mapping；
- 旧 verification 缺新字段时不能绕过 mapping，缺少绑定证据须重验；
- 普通保源编辑脱离 `.changes.json`、错输出哈希、非目标语义保护失败时拒绝；
- complete 编辑结果必须声明同一 change record；带 mapping 的新图不误要求 changes；
- 超长旋转文字生成和 verify 均拒绝；相对字体单位 `1em` 不再误拒；
- 正负坐标刻度不再产生重复 ID；
- `artifacts`、`outputs`、`deliverables`、`files` 容器和 `file` 等路径键的缺失/越界检查；
- JSON Schema `properties` 和 `fields` 对象的字符串 uncertainty 初始化；
- 既有误差线端帽、图例系列位置、关系方向、CSS 几何授权、真实导出、陈旧输出和路径边界测试。

这些结果只证明合成输入上的实现行为，不能换算为下一轮正式分数。

## 真实导出、视觉和 complete 验证

- 最终自测生成真实 SVG、ImageMagick PNG 和 LibreOffice PDF，PDF 通过实际检查。
- 在 r3 运行中实际查看了柱状图、热图、关系图、保源编辑图和正负散点图的 PNG 及 PDF 页面。
- 在最终 r4 运行中再次查看柱状图 PNG 和由本次 PDF 渲染的页面：分组柱、误差线及端帽、显著性标记、中文和图例清晰，未见裁切或重叠。
- r3/r4 对应核心 SVG 与 PNG 哈希一致；重新生成的 PDF 哈希不同，因此没有声称 PDF 跨运行字节一致，只绑定各自本次文件。
- 独立编辑门禁实际查看编辑 PNG 和 PDF，并确认声明、绑定同一 changes 的 complete 结果为 `ok=true`；省略 changes 返回 4。
- 最终 r4 合成 `result.json` 的 `status=complete`，其原始契约字段、case_id、来源、输出路径、视觉状态以及 SVG/PNG/PDF/export/mapping 路径与 SHA-256 检查全部通过。证据：`development/round2 selftest r4/chart output/final-result-check.json`。

## 静态检查

- Skill 校验器：`OK: 6 files, 179383 bytes`。
- 全部为 UTF-8 文本；总字节 179,383，单文件最大 108,215。
- frontmatter、Python AST、JSON、引用、个人路径和凭据模式检查通过。
- 无符号链接、缓存、二进制资源、预制正式答案或旧 `GITHUB_URL.txt`。

## 官方主体 dry-run

- 状态：`dry_run`，退出码 0
- 主体输出：6 个，清单与冻结目录一致
- 有效 trace steps：12
- Bundle：`development/round2-main-body-precheck.zip`
- Bundle SHA-256：`8382ed3eb7e31d75b613b6e4fc7488593b1176d681fe87058aa686d98a6e6b79`
- Bundle 大小：429,282 字节，24 entries
- Bundle 输出逐文件哈希与冻结副本一致；凭据扫描无问题
- dry-run 前后冻结哈希完全一致
- dry-run 后官方 Attempt 列表仍只有 157979，未创建新 Attempt

本环境仍无 Codex、Claude Code、OpenCode 或原生 agent 日志。本轮重新导出真实用户/助手消息，没有复用上一轮 trace；CLI `trace validate` 为 **12/12 events 可用，valid=true**，dry-run 使用 `--raw-messages` 并披露该替代路径。

## 未确认事项和限制

1. 尚未取得新 commit 的 GitHub 链接，因此当前只是主体预检，不是补入 `GITHUB_URL.txt` 后的最终完整包 dry-run。
2. 截止时间与提交次数限制仍未确认；公开 `roundEndAt=null`。当前只有上一轮已评分 Attempt。
3. 正式案例、白板、基础 Agent 对照、平台 output_contract 和具体评分明细不可得，未验证本轮正式案例表现或预计提分。
4. 长标签当前采用明确拒绝而不是自动换行；单行文字边界是保守估算，多行 tspan 和未支持 transform 仍需真实视觉复核。
5. SVG/PDF/PNG/mapping/changes 的哈希用于发现正常流程错配，不是防恶意伪造的数字签名。
6. ImageMagick、LibreOffice 和 Poppler 路径经过实际渲染；未逐一实测所有可选渲染后端。

## 下一阶段的必要顺序

上传本清单中的 6 个冻结文件到 GitHub，提供新 commit 的公开固定目录链接并再次明确写“确认提交”。之后才可核验公开访问和远端哈希、写入新 `GITHUB_URL.txt`、重跑完整检查和最终 dry-run，并在成功且确认无重复提交后正式提交一次。
