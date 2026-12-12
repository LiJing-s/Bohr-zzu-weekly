# 主体包验证与 dry-run 报告

## 范围

- 赛事题目：科研数据图表生成与编辑 Skill
- Challenge ID：`challenge-1bd90d8a`
- 实际下载版本：`ARMI:2611.000059v3`
- 作品：`source-bound-scientific-figures`
- 本阶段只完成主体包预检；未正式提交、未创建 Attempt、未执行 Git push。

## 实际完成的检查

### 题面与契约

- 通过官方 CLI 重新下载并完整读取 `task.md`、`challenge.json`、`config.json`。
- 核对三个正式案例、每条件三次重复、官方 DeepSeek Harness、`/skills/weekly-skill` 安装路径、输入/工作/输出目录、64 次模型请求、900 秒和 16384 tokens 限制。
- 当前公开状态为 `open`；`roundEndAt=null`。截止时间和提交次数均未确认。
- 下载包未提供 `environment/resources.yaml` 或具体 `output_contract`，未编造其内容。Skill 在运行时读取实际契约并支持 honest partial。

### 静态与包约束

- Skill 校验器：`OK: 6 files, 157237 bytes`。
- YAML frontmatter 只含合法 `name` 和 `description`，名称与目录一致。
- Python AST 语法、JSON、UTF-8、相对引用、个人绝对路径和凭据模式检查通过。
- 6 个文本文件，总计 157,237 字节，单文件最大 98,856 字节；符合最多 50 文件、单文件 500 KB、总计 2 MB 限制。
- 无符号链接、二进制资源、缓存或正式案例答案。独立审查产生的 `__pycache__` 已在预检前删除，随后重新完成全部静态检查。

### 最终合成自测

最终运行：46/46 通过，退出码 0。

覆盖：

- 分组柱状图、热图、关系示意图和已有 SVG 局部保源编辑；
- 真实 SVG/PNG/PDF、源行字段映射、柱高/色阶、误差线及端帽、显著性标记位置；
- 激活/抑制/因果关系符号、箭头尖端和底边方向；
- 非目标语义不变、tspan 可见文字替换、继承字体、严格缺字体；
- 空映射、错位误差线/端帽、反向箭头、跨案例导出、陈旧导出、组编辑、直接及 CSS 几何绕过、重复柱、非零柱基线、坐标截断等对抗失败用例；
- 含空格路径、重复运行、显式覆盖、符号链接替换、缺列、损坏 SVG 和渲染失败；
- JSON Schema 字段/类型/闭合契约、case_id、路径边界、partial/complete 门槛及 SVG/PNG/PDF/export 绑定。

自测仅证明合成输入上的脚本行为，未使用正式案例。

### 真实视觉与契约检查

- 实际 PNG 渲染器：ImageMagick。
- 实际 PDF 渲染器：LibreOffice；`pdfinfo` 确认各 PDF 为 1 页且可打开。
- 使用 `pdftoppm` 重新渲染最终 PDF 页面，并实际查看最终柱状图、热图、关系图和编辑图的 PNG/PDF 预览。
- 最终视觉记录：中文、轴标题、图例、误差线及端帽、显著性符号、热图色阶、激活/因果箭头、抑制端符和编辑目标均可见，未见裁切或重叠；关系科学内容仅为合成示例。
- 最终合成 complete `result.json`：全部契约字段、正确 case_id、非空来源、输出路径、自动/视觉状态以及 SVG/PNG/PDF/export 报告绑定检查通过。

### 独立审查

进行了三轮独立只读模型审查，并据此修复了分组误差线位置、导出绑定、非目标编辑、空映射、坐标截断、结果契约、陈旧文件、箭头方向、CSS 几何授权等问题。第三轮发现的 CSS 注释绕过已修复，并在最终 46 项自测中加入对应失败用例。

## 官方 CLI 主体包 dry-run

实际状态：`dry_run`，退出码 0。

- Bundle：`main-body-precheck.zip`
- Bundle SHA-256：`3d9402ff32aaa110c01648fe2583f44bb8a5123f0d706d1d2d7909464de570cb`
- Bundle 大小：335,986 字节
- 有效 trace steps：10
- 主体输出：6 个，清单与冻结目录一致
- Bundle 凭据扫描：未发现问题
- dry-run 前后主体 SHA-256：完全一致
- dry-run 后官方 Attempt 查询：仍为空，确认未创建正式 Attempt

本环境没有 Codex、Claude Code、OpenCode 或原生会话文件。依据当前 CLI 的自定义框架接口，导出本轮真实用户/助手消息为 conversation-record JSONL；`trace validate` 显示 10/10 events 可用，`valid=true`。dry-run 使用 `--raw-messages`，没有伪造原生日志。

## 尚未确认与限制

1. `GITHUB_URL.txt` 尚待真实 GitHub 公开链接补入；当前不是最终完整包的最后一次 dry-run。
2. 截止时间、提交次数未确认；当前及历史 Attempt 均为空，因此不存在可报告的上次未出分状态。
3. 下载包未含 `environment/resources.yaml` 和具体 `output_contract`，正式运行时仍须读取实际文件。
4. 未获得或运行平台三个正式案例，未验证 `figure03` 的真实生物学内容，不声称正式案例通过或获得成绩。
5. 渲染实测覆盖 ImageMagick PNG、LibreOffice PDF 和 Poppler 检查；未逐一实测 CairoSVG、librsvg、Inkscape 分支。
6. 路径和 SHA-256 记录可发现正常流程错配，但不是防恶意篡改的数字签名。

收到真实公开链接及明确“确认提交”后，仍须免登录验证链接、核对远端与本地 SHA-256、写入 `GITHUB_URL.txt`、重新执行完整检查和最终 dry-run；最终 dry-run 成功后才可正式提交一次。
