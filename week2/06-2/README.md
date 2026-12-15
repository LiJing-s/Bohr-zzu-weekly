# Paper to Evidenced Academic PPT

赛题：`ppt-c7b80f0d`  
官方题目：https://play.bohrium.com/challenge/ppt-c7b80f0d

把实际论文或研究材料转换为**主线成立、逐页可追溯、模板内可编辑且经过真实渲染检查**
的学术 PPT。核心接口是页级 `claim → evidence → visual → notes` 映射，而不是把论文段落
机械切成文本框。

## 适用与不适用范围

适用：论文转学术汇报、组会、文献研讨、会议报告、学位答辩；尤其适用于给定模板、
页数上限、图表来源或逐页复核要求。  
不适用：预制正式答案、替代论文精读判断、制造科研数据/图、纯装饰性海报或不需演示文件的任务。

## 文件结构

- `SKILL.md`：触发条件、完整工作流和强制质量门。
- `references/`：计划 JSON Schema、证据/主线规则、模板渲染规则、失败处理、输出说明和空白模板。
- `scripts/`：实际使用的清点、校验、回退生成、结构审计、渲染、结果及提交包检查脚本。
- `examples/`：一组明确标注的合成最小输入、调用方法和示意输出；不是组织方案例或正式结果。
- `docs/`：公平对照协议及能力边界。
- `SUBMISSION.md`：好任务、好作品、好效果说明。
- `VALIDATION.md`：真实自测命令、环境、结果和未验证范围。
- `GITHUB_URL.txt`：第一阶段为待填写状态；最终包必须由作品所有者替换为真实公开链接。

## 安装与依赖

平台评测会将本目录安装为 `/skills/weekly-skill`。独立使用时，将整个文本目录复制到希望的
Skill 加载位置，保持相对路径不变。无需从私有路径读取任何文件。

| 组件 | 依赖 | 用途 |
| --- | --- | --- |
| 核心 Skill 工作流 | Agent 可用的原文/PDF阅读与实际PPT编辑能力 | 从真实材料形成可信计划并适配模板 |
| 标准库脚本 | Python 3.9+ | 输入清点、计划/PPTX/结果/提交包检查；`check_submission.py`有PyYAML时会额外完整解析frontmatter |
| UNO回退生成器 `/usr/bin/python3 scripts/uno_deck.py` | LibreOffice及可`import uno`的Python；解释器路径按实际调整 | 从已验证计划生成可编辑PPTX、嵌入图形和备注 |
| 渲染器 | LibreOffice、Poppler（`pdftoppm`、`pdfinfo`；`pdffonts`可选） | 真正导出PDF、逐页PNG和字体观察 |

不要假定某路径存在；先读 `environment/resources.yaml` 或检查实际环境。版本记录只写
实际 `tool --version` 的输出。复杂模板应优先使用题目指定的PPT工具，不能为了使用回退脚本
而更换核心软件或降低模板要求。

## 真实任务调用

1. Agent 根据 `description` 加载本 Skill，读 `/input/case.json`、`task.md` 和实际材料。
2. 运行 `inspect_case.py`，确认原输出契约、模板、起始 deck、论文和运行资源。
3. 逐页查阅实际来源，按 `references/slide_plan.schema.json` 生成 `/app/work/slide_plan.json`。
4. 运行 `validate_plan.py`，先消除错误，再处理警告。
5. 使用题目指定工具在实际模板中生成/编辑演示文件；简单场景可测试后选用UNO回退生成器。
6. 输出证据映射和页级金标准，并保留编辑性、来源短引和分离讲解备注。
7. 运行 `pptx_audit.py` 和 `render_deck.py`，逐页视觉检查，修复并复核。
8. 按原契约写 `/app/output/result.json`，运行 `verify_result.py`，完成 `run_record.json`。

完整命令见 `SKILL.md`；最小独立调用见 `examples/README.md`。任何脚本成功均不自动证明
科研正确、模板语义合规或视觉效果达标。

## 标准输出

每个真实案例应产生原契约要求的结构化结果、`case_id`、可编辑演示文件、页级证据映射、
页级金标准、真实PDF/PNG预览、结构审计、渲染记录、视觉复核及运行/修改记录。
材料缺失、无法判断和运行失败分别标注；部分结果必须明确未完成的检查。

## 提交包自查

第一阶段（尚未取得GitHub链接）：

```bash
python3 scripts/check_submission.py --root . \
  --report /tmp/pre_github_package_check.json --allow-pending-github
```

最终阶段（已填写真实链接）：

```bash
python3 scripts/check_submission.py --root . \
  --report /tmp/final_package_check.json
```

工具限制严格采用最多50个文件、单文件500,000字节、总量2,000,000字节，且全部可解码为
UTF-8文本、无符号链接。ZIP只是交付容器，解压根目录必须直接出现三个必需根文件。
最终还需在未登录GitHub窗口实际打开链接；语法校验不代替公开访问验证。

## 能力边界与维护

- 本包不包含正式3案例、基础Agent白板、预生成PPT或二进制模板。
- UNO不是完整OOXML编辑器，复杂占位符、SmartArt、动画、嵌入图表及严格布局ID需专用工具。
- 脚本不能自动保证事实正确、图形不重叠或跨机器完全一致，必须保留原文回查和逐页渲染复核。
- 新增资源须沿用UTF-8和相对路径，更新示例、方法说明和版本记录后不提交缓存。
- 版本：`0.1.0-pre-github`。取得真实公开链接并完成最终复核前，不标记为正式可提交版本。

