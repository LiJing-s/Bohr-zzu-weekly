"""Build a synthetic, clearly-labelled self-test fixture.

Produces (all under --out):
  template.pptx   a real 2-layout template (master + layouts + theme + footer/page-number)
  paper.pdf       a short synthetic paper (PDF, no pre-extracted answer layer)
  paper.md        the same text as plain markdown (for human checking)
  figures/*.png   two synthetic charts
  case.json       a case in the shape the Skill expects

Everything here is ILLUSTRATIVE ONLY. It is a local development fixture, not an
official case, not a whiteboard and not a prepared answer.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import zipfile

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"

W, H = 12192000, 6858000  # 16:9, EMU


def emu(cm: float) -> int:
    return int(cm * 360000)


def ph_sp(pid: int, name: str, phtype: str, idx: str, x: int, y: int, cx: int, cy: int,
          size: int, extra: str = "") -> str:
    return f"""<p:sp><p:nvSpPr><p:cNvPr id="{pid}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="{phtype}" idx="{idx}"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm></p:spPr><p:txBody><a:bodyPr anchor="t"/><a:lstStyle/><a:p><a:pPr algn="l"/><a:r><a:rPr lang="zh-CN" sz="{size}"/></a:r></a:p></p:txBody></p:sp>{extra}"""


def footer_boxes() -> str:
    """Footer + slide-number live in the LAYOUT, so every slide inherits them."""
    return f"""<p:sp><p:nvSpPr><p:cNvPr id="20" name="Footer"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="ftr" idx="10"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{emu(1.2)}" y="{emu(17.4)}"/><a:ext cx="{emu(15.0)}" cy="{emu(0.7)}"/></a:xfrm></p:spPr><p:txBody><a:bodyPr/><a:lstStyle><a:lvl1pPr algn="l"><a:defRPr sz="1000"><a:solidFill><a:schemeClr val="tx1"><a:lumMod val="65000"/></a:schemeClr></a:solidFill></a:defRPr></a:lvl1pPr></a:lstStyle><a:p><a:r><a:rPr lang="zh-CN"/><a:t>硅基负极容量衰减机理 · 组会汇报</a:t></a:r></a:p></p:txBody></p:sp>
<p:sp><p:nvSpPr><p:cNvPr id="21" name="Slide Number"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldNum" idx="11"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="{emu(29.0)}" y="{emu(17.4)}"/><a:ext cx="{emu(1.8)}" cy="{emu(0.7)}"/></a:xfrm></p:spPr><p:txBody><a:bodyPr/><a:lstStyle><a:lvl1pPr algn="r"><a:defRPr sz="1000"><a:solidFill><a:schemeClr val="tx1"><a:lumMod val="65000"/></a:schemeClr></a:solidFill></a:defRPr></a:lvl1pPr></a:lstStyle><a:p><a:fld id="{{5C1B2A3D-4E5F-4060-9A7B-8C9D0E1F2A3B}}" type="slidenum"><a:rPr lang="en-US"/><a:t>1</a:t></a:fld></a:p></p:txBody></p:sp>"""


def master_xml() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}">
<p:cSld>
 <p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>
 <p:spTree>
  <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
  <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
  {ph_sp(2, "Title Placeholder 1", "title", "0", emu(1.9), emu(1.6), emu(21.6), emu(3.2), 3200)}
  {ph_sp(3, "Text Placeholder 2", "body", "1", emu(1.9), emu(5.2), emu(21.6), emu(11.5), 1800)}
  {footer_boxes()}
 </p:spTree>
</p:cSld>
<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/><p:sldLayoutId id="2147483650" r:id="rId2"/></p:sldLayoutIdLst>
<p:txStyles>
 <p:titleStyle><a:lvl1pPr algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:defRPr sz="3200" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mj-lt"/><a:ea typeface="+mj-ea"/></a:defRPr></a:lvl1pPr></p:titleStyle>
 <p:bodyStyle><a:lvl1pPr marL="342900" indent="-342900" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:defRPr sz="1800" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl1pPr><a:lvl2pPr marL="742950" indent="-285750" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:defRPr sz="1600" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl2pPr></p:bodyStyle>
 <p:otherStyle><a:defPPr><a:defRPr lang="zh-CN"/></a:defPPr></p:otherStyle>
</p:txStyles>
</p:sldMaster>"""


def layout_title_slide() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}" type="title" preserve="1">
<p:cSld name="封面 Title Slide">
 <p:spTree>
  <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
  <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
  {ph_sp(2, "Title", "ctrTitle", "0", emu(1.9), emu(5.0), emu(21.6), emu(4.6), 4000)}
  {ph_sp(3, "Subtitle", "subTitle", "1", emu(1.9), emu(10.2), emu(21.6), emu(3.2), 2000)}
  {footer_boxes()}
 </p:spTree>
</p:cSld>
<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>"""


def layout_title_content() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}">
<p:cSld name="标题和内容 Title and Content">
 <p:spTree>
  <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
  <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
  {ph_sp(2, "Title", "title", "0", emu(1.9), emu(1.6), emu(21.6), emu(3.0), 3200)}
  {ph_sp(3, "Content", "body", "1", emu(1.9), emu(5.0), emu(21.6), emu(11.8), 1800)}
  {footer_boxes()}
 </p:spTree>
</p:cSld>
<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>"""


def theme_xml() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="{A}" name="学术汇报">
<a:themeElements>
<a:clrScheme name="学术蓝">
<a:dk1><a:srgbClr val="1A1A1A"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>
<a:dk2><a:srgbClr val="1F3864"/></a:dk2><a:lt2><a:srgbClr val="EDF2F9"/></a:lt2>
<a:accent1><a:srgbClr val="1F4E79"/></a:accent1><a:accent2><a:srgbClr val="2E75B6"/></a:accent2>
<a:accent3><a:srgbClr val="5B9BD5"/></a:accent3><a:accent4><a:srgbClr val="A5A5A5"/></a:accent4>
<a:accent5><a:srgbClr val="C00000"/></a:accent5><a:accent6><a:srgbClr val="ED7D31"/></a:accent6>
<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink>
</a:clrScheme>
<a:fontScheme name="学术">
<a:majorFont><a:latin typeface="Times New Roman"/><a:ea typeface="Source Han Serif SC"/><a:cs typeface=""/></a:majorFont>
<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface="Source Han Sans SC"/><a:cs typeface=""/></a:minorFont>
</a:fontScheme>
<a:fmtScheme name="学术">
<a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>
<a:lnStyleLst><a:ln w="6350" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln><a:ln w="12700" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln><a:ln w="19050" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln></a:lnStyleLst>
<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>
</a:fmtScheme>
</a:themeElements>
</a:theme>"""


def build_template(path: str) -> None:
    pres = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}" saveSubsetFonts="1">
<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>
<p:sldIdLst/><p:sldSz cx="{W}" cy="{H}"/><p:notesSz cx="6858000" cy="9144000"/>
</p:presentation>"""
    root_rels = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{PKG}">
<Relationship Id="rId1" Type="{R}/officeDocument" Target="ppt/presentation.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
<Relationship Id="rId3" Type="{R}/extended-properties" Target="docProps/app.xml"/>
</Relationships>"""
    pres_rels = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{PKG}">
<Relationship Id="rId1" Type="{R}/slideMaster" Target="slideMasters/slideMaster1.xml"/>
</Relationships>"""
    master_rels = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{PKG}">
<Relationship Id="rId1" Type="{R}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
<Relationship Id="rId2" Type="{R}/slideLayout" Target="../slideLayouts/slideLayout2.xml"/>
<Relationship Id="rId3" Type="{R}/theme" Target="../theme/theme1.xml"/>
</Relationships>"""
    layout1_rels = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{R}/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>"""
    core = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>Academic Template Fixture</dc:title><dc:creator>selftest fixture</dc:creator></cp:coreProperties>"""
    app = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="{R}/extended-properties" xmlns:vt="{R}/docPropsVTypes"><Application>Playground selftest</Application></Properties>"""
    ct = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout2.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("docProps/core.xml", core)
        zf.writestr("docProps/app.xml", app)
        zf.writestr("ppt/presentation.xml", pres)
        zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        zf.writestr("ppt/slideMasters/slideMaster1.xml", master_xml())
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", master_rels)
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", layout_title_slide())
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", layout1_rels)
        zf.writestr("ppt/slideLayouts/slideLayout2.xml", layout_title_content())
        zf.writestr("ppt/slideLayouts/_rels/slideLayout2.xml.rels", layout1_rels)
        zf.writestr("ppt/theme/theme1.xml", theme_xml())


PAPER_MD = """# 硅基负极嵌锂过程中的容量衰减机理

**作者**：示例作者（合成材料，仅用于自测）
**单位**：示例大学 材料学院

## 摘要

本文以 Si/C 复合负极为对象，研究嵌锂过程中颗粒开裂与固体电解质界面（SEI）生长对容量衰减的贡献。通过原位 XRD 与恒流充放电测试，在 0.05C–1C 倍率区间内量化了两种机理的相对贡献。

## 1 引言

硅的理论比容量为 3579 mAh/g，约为石墨（372 mAh/g）的 9.6 倍，但嵌锂体积膨胀可达 280%。现有研究多关注单次循环的形貌变化，对倍率依赖的衰减分量划分仍不清晰。本文要回答的问题是：在不同倍率下，颗粒开裂与 SEI 生长各自贡献多少容量损失？

## 2 方法

材料制备：Si 纳米颗粒（粒径 80–120 nm）与沥青前驱体按 3:7 质量比复合，经 950 °C 碳化 2 h 得到 Si/C 复合负极。

电化学测试：半电池，金属锂对电极，电解液 1 M LiPF6 / EC:DMC（体积比 1:1），电压窗口 0.01–1.5 V。倍率设置为 0.05C、0.1C、0.2C、0.5C、1C，每档循环 20 次。

表征：原位 XRD 记录 (111) 衍射峰位移，据此计算晶格应变；SEM 观察循环前后颗粒形貌。

## 3 结果

### 3.1 倍率性能

0.05C 下首次放电比容量为 1820 mAh/g，1C 下为 1150 mAh/g，容量保持率为 63.2%（图 1）。

### 3.2 衰减分量分解

将容量损失按不可逆容量与倍率相关容量分开。0.05C 时，SEI 生长导致的不可逆损失占 62%，颗粒开裂占 38%；1C 时开裂占比升至 71%（图 2）。晶格应变在 1C 下达到 0.42%，约为 0.05C 时的 1.8 倍。

### 3.3 形貌证据

循环 100 次后，0.05C 样品颗粒保持完整，1C 样品出现明显裂纹，裂纹密度约为 0.05C 样品的 3 倍。

## 4 讨论与限制

开裂主导的高倍率衰减与临界电流密度有关，本文的倍率区间尚未覆盖 2C 以上，外推需谨慎。原位 XRD 的采样间隔为 10 min，可能低估快速应变松弛。本文未区分电解液分解与 SEI 生长的独立贡献。

## 5 结论

倍率升高使衰减机理由 SEI 生长主导转为颗粒开裂主导，1C 时开裂贡献达 71%。该结果为高倍率硅负极的颗粒尺寸设计提供了定量依据。

## 参考文献

[1] 示例文献一. 示例期刊, 2024, 12: 34-40.
[2] 示例文献二. 示例会议论文集, 2023: 112-118.
"""


def make_figures(outdir: str) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    os.makedirs(outdir, exist_ok=True)
    fig1 = os.path.join(outdir, "fig1_rate.png")
    rates = ["0.05C", "0.1C", "0.2C", "0.5C", "1C"]
    caps = [1820, 1745, 1660, 1380, 1150]
    plt.figure(figsize=(5.2, 3.2), dpi=200)
    plt.plot(rates, caps, marker="o", color="#1F4E79", linewidth=1.8)
    plt.ylabel("Discharge capacity (mAh/g)")
    plt.title("Rate performance of Si/C anode")
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(fig1)
    plt.close()

    fig2 = os.path.join(outdir, "fig2_mechanism.png")
    labels = ["SEI growth", "Particle cracking"]
    low_rate = [62, 38]
    high_rate = [29, 71]
    fig, ax = plt.subplots(figsize=(5.2, 3.2), dpi=200)
    x = [0, 1]
    ax.bar([i - 0.18 for i in x], low_rate, width=0.36, label="0.05C", color="#2E75B6")
    ax.bar([i + 0.18 for i in x], high_rate, width=0.36, label="1C", color="#C00000")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Share of capacity loss (%)")
    ax.set_title("Loss contribution by mechanism")
    ax.legend(frameon=False)
    plt.tight_layout()
    plt.savefig(fig2)
    plt.close()
    return [fig1, fig2]


def md_to_pdf(md_path: str, outdir: str) -> str:
    html = os.path.join(outdir, "paper.html")
    body = []
    for line in PAPER_MD.splitlines():
        esc = (line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        if line.startswith("# "):
            body.append(f"<h1>{esc[2:]}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{esc[3:]}</h2>")
        elif line.startswith("### "):
            body.append(f"<h3>{esc[4:]}</h3>")
        elif line.strip():
            body.append(f"<p>{esc}</p>")
    with open(html, "w", encoding="utf-8") as fh:
        fh.write("<html><head><meta charset='utf-8'><style>"
                 "body{font-family:'Noto Sans CJK SC',sans-serif;font-size:11pt;line-height:1.6}"
                 "h1{font-size:16pt}h2{font-size:13pt}h3{font-size:11.5pt}</style></head><body>"
                 + "".join(body) + "</body></html>")
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", outdir, html],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180)
    pdf = os.path.join(outdir, "paper.pdf")
    if not os.path.exists(pdf):
        raise RuntimeError("LibreOffice could not build the fixture PDF")
    return pdf


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    template = os.path.join(args.out, "template.pptx")
    build_template(template)
    figs = make_figures(os.path.join(args.out, "figures"))
    md_path = os.path.join(args.out, "paper.md")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write(PAPER_MD)
    pdf = md_to_pdf(md_path, args.out)

    case = {
        "case_id": "selftest-sic-anode-001",
        "_notice": "SYNTHETIC SELF-TEST CASE - illustrative only, not an official case",
        "title": "硅基负极容量衰减机理",
        "task": "把论文组织成 8-10 页学术汇报，套用给定模板，保留页级证据映射",
        "source": {
            "type": "paper",
            "pdf": "paper.pdf",
            "markdown": "paper.md",
            "language": "zh",
        },
        "template": {"path": "template.pptx", "note": "must be applied, master/layout inheritance required"},
        "figures": [{"path": "figures/fig1_rate.png", "label": "图1"},
                    {"path": "figures/fig2_mechanism.png", "label": "图2"}],
        "constraints": {
            "audience": "课题组组会",
            "duration_minutes": 10,
            "slide_count_min": 8,
            "slide_count_max": 10,
            "language": "zh",
            "required_sections": ["研究问题", "方法", "结果", "限制", "结论"],
        },
        "output_contract": {
            "result_json": "result.json",
            "fields": ["case_id", "status", "slides", "pptx", "rendered", "evidence_map",
                       "template_inheritance", "consistency_report", "uncertainty", "change_log"],
        },
    }
    with open(os.path.join(args.out, "case.json"), "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": True, "out": args.out, "template": template,
                      "pdf": pdf, "figures": figs}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
