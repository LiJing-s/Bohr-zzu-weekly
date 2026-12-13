# 验证记录

## 证据范围

本文件仅记录本地合成用例与工程检查，不包含官方隐藏案例、平台评分或预置答案。`examples/` 和 `tests/fixtures/` 均明确使用合成来源；静态 `examples/minimal_output.json` 标有 `example_only`，不是正式案例运行结果。

验证环境：Python 3.12.14、Matplotlib 3.11.2、Windows；实际导出后端为 Matplotlib。未将其他可选后端的可导出性记为已验证结果。

## 自动测试

最终测试报告为外部工作产物，不随 Skill 打包。

| 测试集 | 通过 | 失败 | 跳过 |
|---|---:|---:|---:|
| `tests/run_selftests.py` | 19 | 0 | 0 |
| `tests/run_regressions.py` | 22 | 0 | 0 |
| 合计 | 41 | 0 | 0 |

复现命令（工作目录需预先创建且可写）：

```bash
python -B "$SKILL_ROOT/tests/run_selftests.py" \
  --work-dir /path/to/selftest-work \
  --exporter matplotlib \
  --report /path/to/selftest-report.json

python -B "$SKILL_ROOT/tests/run_regressions.py" \
  --work-dir /path/to/regression-work \
  --exporter matplotlib \
  --report /path/to/regression-report.json
```

基础测试覆盖：确定性重复渲染、可编辑 SVG 结构、分支与反馈、区室、基因斜体、数值颜色/大小编码、完整单词换行与节点纵向边界、歧义与无来源拒绝、未知方向、数据域冲突、字体警告、来源保留编辑、失败编辑不扩大范围、空导出禁止完成、契约缺项、真实 PNG/PDF 和导出失败路径。

回归测试覆盖：严格完整流程、空结果/空模型/空路径拒绝完成、case 身份禁止回退、契约字段与诊断键冲突、未知区室独立区域、未知方向无目标端标记、有向 binding 与无向 other 拒绝、编辑来源和报告合并、陈旧模型/编辑/导出报告拒绝、陈旧导出清理、长标签截断拒绝、图例一致性，以及 transform、嵌套 SVG、混合文本和自定义 marker 的 Matplotlib 明确失败路径。

## 实际导出与目检

对合成分支反馈图和多区室数据编码图执行了真实 SVG → PNG/PDF 导出，并用 `pdftoppm` 将生成的 PDF 首页栅格化后检查。最终检查确认：

- 激活、抑制、结合、磷酸化、招募与转录符号可辨，反馈曲线不穿越中间节点；
- 区室标签、数值色阶、缺失值样式、节点形状和基因斜体与 SVG 语义一致；
- 三行节点标签保持完整单词并位于节点纵向边界内，双行标签未越出节点；
- 图例无重叠，动态图例区域能够容纳实际条目。

本地 Matplotlib 对 SimHei 的 bold 字重发出回退警告；最终预览中的中英文文字可读，但目标运行时的字体可用性和字重仍须按实际 PNG/PDF 复核。

## 产物一致性

`render`、`edit`、`export` 报告记录模型或 SVG 哈希。`finalize` 重新验证当前模型和 SVG，并核对模型、SVG、编辑后文件及 PNG/PDF 的 SHA-256。报告或导出与当前产物不匹配时不得标为 `complete`。

`complete` 还要求正式 case 身份、可读契约、非空必需字段、有效输出路径、真实 SVG、有效 validation/export 报告和指定格式导出。`--allow-partial` 只改变部分结果的进程退出行为，不提升状态。

## 资源检查

`scripts/check_skill.py` 在删除已定位的 Python 字节码缓存后通过，错误和警告均为 0。提交工作副本包含 16 个 UTF-8 文本文件；单文件均小于 500 KiB，总大小低于 2 MiB，无符号链接、凭据或个人路径。本阶段按要求不包含 `GITHUB_URL.txt`。

## 限制

- Matplotlib 后端不是通用 SVG 浏览器；不支持的结构会明确失败，不能据此推断任意外部 SVG 均可导出。
- 布局是确定性的领域定向布局，不保证任意大型或高密度网络均无重叠；复杂案例仍需科学语义与实际渲染双重审查。
- 本记录不证明官方隐藏案例的通过率或分数，也不构成 GitHub 公开链接或平台提交记录。
