# academic-template-adapter

面向学术演示文稿的模板套用与格式适配 Skill。输入真实论文/研究材料、指定 PPTX 模板、可选起始 deck 和图文件，输出可编辑 PPTX、PDF、逐页 PNG，以及从模板解析到导出复核的机器可读证据。

## 适用与不适用

**适用**：从零套模板、既有 deck 迁移、格式修整、母版/版式/占位符继承、批量字体与页脚统一、图表等比适配、PPTX→PDF/PNG 逐页 QA。

**不适用**：没有来源材料的科研内容编造、只生成不可编辑页面图片、用 HTML/浏览器截图替代 PPTX 导出、把偏好设置冒充字体嵌入。

## 环境与权限

- Python 3、`python-pptx`、Pillow、lxml；
- LibreOffice/soffice、Poppler `pdfinfo/pdftotext/pdftoppm`；
- 可选 fontconfig `fc-match`，缺失时必须记录字体发现限制；
- 默认读取 `/input/case.json`、`/input/task.md` 与 `environment/resources.yaml`；
- 只写 work/output，不修改 Skill 源目录，不自动安装依赖，不访问网络或凭证。

依赖名称只是声明，实际以评测环境 resources 为准。版本差异或缺失必须在 `result.partial.json` / `uncertainty` 记录。

## 方法概览

```text
case + task + resources
        │
        ▼
prepare：输入清单、材料文本缓存、母版/版式/占位符/主题解析
        │  结构门
        ▼
Agent：从真实证据撰写 deck_plan.json
        │  页数与引用检查
        ▼
build：真实继承模板 → 可编辑文本 → 等比图 → 字体/布局/来源记录
        │
        ▼
export：保存后的 PPTX → PDF → 每页 PNG + 自动检查
        │  全页实际视觉复核
        ▼
finalize：视觉门 + output_contract + 来源/不确定性/变更/复跑信息
```

完整操作契约见 `SKILL.md`。最小命令见 `examples/minimal-invoke.md`。

## 维护与扩展

1. 修改布局偏好、字号阶梯或安全边距：更新 `resources/layout_rules.json`，并运行临时自测。
2. 修改字体候选：更新 `resources/typography.json`；不要把本机字体文件放进文本提交包。
3. 修改页计划字段：同步 JSON Schema、SKILL、README 与适配器校验。
4. 修改导出逻辑：必须重跑保存后 PPTX 的 PDF/PNG 导出和逐页视觉检查，不能只测 Python 返回值。
5. 两次独立 work/output 复跑应产生相同的 `template_spec.json` 与 `deck_plan.json`。
6. 新增解析器或渲染器时，保留原输入、工具名、错误日志与差异记录，不降低现有质量门。

## 自检

```bash
# 提交目录纯文本合规检查；阶段 A 允许明确的 GitHub 占位链接
python3 scripts/check_submission.py . --phase A

# 可选：临时合成功能自测，不在包内生成 fixture；视觉门必须拒绝自动批准
python3 scripts/selftest.py
```

自测只验证机制，不是官方测试案例，不产生 benchmark 分数，也不证明基础 Agent 对照增益。

## 已知边界

- 相同 LibreOffice 渲染链不能证明独立渲染器的像素一致性，因此保留 `pixel_diff:null`，要求真实逐页视觉复核。
- 自动文本覆盖不能替代图表科学内容审读；OCR 和复杂公式仍需看原页。
- 只有真实 `ppt/fonts/*.fntdata` 才判定字体已嵌入。未嵌入但任务强制要求时会阻止最终化。
- 输出契约特有字段应由 Agent 在 `result_fields` 中提供有证据的值；缺字段会生成 partial，而不是造值。
