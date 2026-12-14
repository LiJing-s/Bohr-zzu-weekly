# 本地验证记录

日期：2026-12-14。以下仅记录明确合成技术小样的实际执行，不是平台固定案例、基线对照或科学结果。小样、PDF/PPTX/PNG 和完整运行 JSON 均位于提交目录之外，不包含在 Skill ZIP 中。

## 环境与依赖

- Windows，Python 3.12 运行时。
- python-pptx 1.0.2；Pillow 12.3.0。
- Poppler 26.02.0（pdftotext/pdftoppm）；Microsoft PowerPoint 16.0 用于真实 Office 渲染。
- 本机没有 pdffonts，后续经授权安装 PyMuPDF 1.26.7 核心包，直接读取 PDF 字体对象和内嵌字体程序；不以页面可显示替代嵌入实测。

## build-from-scratch

已执行并通过下列步骤：

1. 盘点 4 个实际输入文件并记录 SHA-256、原始 output_contract 与 4 页上限。
2. 从 4 页合成 PDF 获取 4 个分页文本和 4 张原始页面图，扫描 1 个 master 与 11 个 layouts。
3. 大纲、4 页 deck plan、嵌入 schema/语义/引文/数字检查：`plan_validation.status=pass`，0 errors、0 warnings。
4. `generator_template.py` 生成 4 页可编辑 PPTX；`check_deck.status=pass`，0 errors、0 warnings。
5. PowerPoint 实际导出 4 页 PDF 和 4 张 PNG，页数相等且预览非空。
6. 全部 4 张 PNG 逐页查看。第一次预览发现 Fig. 2 crop 上部坐标缺失；将 crop 改为保留图名、完整纵轴与刻度、两根柱和类别标签后，重新生成、检查、渲染并再次查看全部页面。最终 `visual_review.status=pass`，reviewed_pages=[1,2,3,4]。
7. 使用真实 renderer_name/version、实际命令和当前 PPTX/PDF 路径及 SHA-256 组成导出清单，inspect-only 复核通过该来源链。
8. finalize 保留并实际填充 pptx_path、pdf_path、png_paths，contract_compliance=pass；PPTX/PDF 哈希与检查报告一致。

PyMuPDF 在最终 PDF 中检测到 3 个字体对象（Calibri 两个字体程序及 ArialMT），字体数据均非空，`all_embedded=true`。最终 export_check=pass，finalize 返回 success，`critical_failures=[]`；视觉通过与字体通过由不同检查分别支持。

## edit-adapt

以新建模式的 4 页实际 PPTX 为起始 deck：

- 原第 1、3 页 keep；原第 2 页仅 update title；原第 4 页明确 delete，用于测试原页删除。该合成编辑不表示真实汇报应删除 limitations，计划 uncertainty 已明确此限制。
- 计划校验通过；最终 3 页，`deck_check.status=pass`，0 errors、0 warnings。
- 两个 keep 页的 slide XML 均未变，相关 notes/media/layout 部件哈希均未变。
- PowerPoint 实际导出 3 页 PDF 与 3 张 PNG；全部查看后 reviewed_pages=[1,2,3]，视觉检查 pass，标题更新与保留页外观一致。
- 同一 PyMuPDF 字体对象检查确认 PDF 字体均嵌入，export_check=pass。

## 有意义的失败测试

- 将源引文替换为论文中不存在的句子：validate_plan 返回 exit 2，报告 1 个引文错误。
- 将最终两页指向同一个 original_page：validate_plan 返回 exit 2，报告重复原页及原页集合不完整。
- 将 extraction report 指向不存在的文件：新增最终回归返回 exit 2，6 个页级来源和报告缺失错误，quote/cross-reference 检查为 fail。
- 前两条失败路径均未进入 PPT 生成；缺失 report 的回归同样停止在生成前。

## 复现与对照的证据边界

本次没有独立生成第二份科学页计划，result.reproducibility.repeat_status=not-run；未声称复现完成。没有在本机用 DeepSeek Harness 执行基础 Agent 对照，因此不报告质量增益、耗时下降、人工修改页数或平台分数。

静态阶段 A 检查实际验证 frontmatter、触发词、资源引用、UTF-8、无 symlink、无二进制、文件数和体积；GITHUB_URL.txt 阶段 B 待公开链接。
