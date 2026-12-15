"""Dependency-free OOXML writer for template-faithful .pptx generation.

Design rule (the core of this Skill)
------------------------------------
The template's `ppt/slideMasters/**`, `ppt/slideLayouts/**` and `ppt/theme/**`
parts are copied byte-for-byte into the output. New slides are appended and
only *reference* an existing layout through a relationship. Therefore every
font, colour, bullet and geometry decision in the output is inherited from the
organiser's template rather than re-declared by us, and the inheritance chain
slide -> layout -> master -> theme stays inspectable in the saved file.

Only the Python standard library is used (zipfile + xml.etree), so the pipeline
runs in a bare container. python-pptx is *not* required.
"""

from __future__ import annotations

import io
import re
import struct
import zipfile
from dataclasses import dataclass, field
from typing import Iterable
from xml.etree import ElementTree as ET

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
REL = PKG
CT = "http://schemas.openxmlformats.org/package/2006/content-types"

NSMAP = {"a": A, "p": P, "r": R}


def q(tag: str) -> str:
    """'p:sp' -> '{uri}sp'"""
    prefix, local = tag.split(":")
    return "{%s}%s" % (NSMAP[prefix], local)


def parse(data: bytes) -> ET.Element:
    return ET.fromstring(data)


def dump(elem: ET.Element) -> bytes:
    ET.register_namespace("a", A)
    ET.register_namespace("p", P)
    ET.register_namespace("r", R)
    return ET.tostring(elem, encoding="UTF-8", xml_declaration=True)


def sub(parent: ET.Element, tag: str, **attrs) -> ET.Element:
    el = ET.SubElement(parent, q(tag))
    for key, value in attrs.items():
        el.set(key, str(value))
    return el


def text_of(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    return "".join(elem.itertext()).strip()


# --------------------------------------------------------------------------
# image geometry (PNG / JPEG only, no third-party library)
# --------------------------------------------------------------------------

def image_size(data: bytes) -> tuple[int, int] | None:
    """Return (width, height) in pixels for PNG or JPEG bytes, else None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 24:
        width, height = struct.unpack(">II", data[16:24])
        return int(width), int(height)
    if data[:2] == b"\xff\xd8":
        offset = 2
        while offset + 9 < len(data):
            if data[offset] != 0xFF:
                offset += 1
                continue
            marker = data[offset + 1]
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                offset += 2
                continue
            length = struct.unpack(">H", data[offset + 2:offset + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                          0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                height, width = struct.unpack(">HH", data[offset + 5:offset + 9])
                return int(width), int(height)
            offset += 2 + length
    return None


# --------------------------------------------------------------------------
# template model
# --------------------------------------------------------------------------

@dataclass
class Placeholder:
    type: str          # title | body | subTitle | ctrTitle | sldNum | ftr | dt
    idx: str           # placeholder index within the layout
    offset: tuple[int, int] | None
    extent: tuple[int, int] | None


@dataclass
class Layout:
    index: int                 # 0-based position in the template
    part: str                  # ppt/slideLayouts/slideLayout2.xml
    rel_id: str                # rId of the layout inside presentation.xml.rels
    name: str
    placeholders: list[Placeholder] = field(default_factory=list)

    def ph(self, kinds: Iterable[str]) -> Placeholder | None:
        for kind in kinds:
            for item in self.placeholders:
                if item.type == kind:
                    return item
        return None


@dataclass
class ThemeInfo:
    part: str
    major_latin: str
    major_ea: str
    minor_latin: str
    minor_ea: str
    colors: dict[str, str]


class TemplatePptx:
    """Reads a template .pptx and appends slides that inherit from its layouts."""

    def __init__(self, path: str):
        self.path = path
        with zipfile.ZipFile(path) as zf:
            self.parts: dict[str, bytes] = {
                name: zf.read(name) for name in zf.namelist() if not name.endswith("/")}
        self.presentation = parse(self.parts["ppt/presentation.xml"])
        self.pres_rels = self._read_rels("ppt/presentation.xml")
        self._slide_ids = self._existing_slide_ids()
        self._next_id = max(self._slide_ids, default=255) + 1
        self.layouts = self._read_layouts()
        self.slide_no = 0
        self.added: list[dict] = []

    # -- reading -----------------------------------------------------------
    def _read_rels(self, part: str) -> dict[str, tuple[str, str]]:
        directory, base = part.rsplit("/", 1)
        name = "%s/_rels/%s.rels" % (directory, base)
        if name not in self.parts:
            return {}
        out: dict[str, tuple[str, str]] = {}
        root = parse(self.parts[name])
        for rel in root.findall("{%s}Relationship" % PKG):
            out[rel.get("Id")] = (rel.get("Type").rsplit("/", 1)[-1], rel.get("Target"))
        return out

    def _resolve(self, base_part: str, target: str) -> str:
        """Resolve a relationship target relative to the part that declares it."""
        target = target.split("#", 1)[0]
        if target.startswith("/"):
            return target.lstrip("/")
        base_dir = base_part.rsplit("/", 1)[0]
        parts: list[str] = []
        for segment in ("%s/%s" % (base_dir, target)).split("/"):
            if segment in ("", "."):
                continue
            if segment == "..":
                if parts:
                    parts.pop()
                continue
            parts.append(segment)
        return "/".join(parts)

    def _existing_slide_ids(self) -> list[int]:
        ids = []
        lst = self.presentation.find(q("p:sldIdLst"))
        if lst is not None:
            for sld in lst.findall(q("p:sldId")):
                ids.append(int(sld.get("id")))
        return ids

    def _read_layouts(self) -> list[Layout]:
        masters = [rid for rid, (kind, _) in self.pres_rels.items() if kind == "slideMaster"]
        layouts: list[Layout] = []
        for master_rid in masters:
            master_part = self._resolve("ppt/presentation.xml", self.pres_rels[master_rid][1])
            if master_part not in self.parts:
                continue
            master = parse(self.parts[master_part])
            master_rels = self._read_rels(master_part)
            layout_ids = [rid for rid, (kind, _) in master_rels.items() if kind == "slideLayout"]
            for lid in layout_ids:
                layout_part = self._resolve(master_part, master_rels[lid][1])
                if layout_part not in self.parts:
                    continue
                root = parse(self.parts[layout_part])
                name = ""
                cSld = root.find(q("p:cSld"))
                if cSld is not None:
                    name = cSld.get("name", "")
                placeholders = []
                for sp in root.iter(q("p:sp")):
                    nv = sp.find(q("p:nvSpPr"))
                    if nv is None:
                        continue
                    ph = nv.find(q("p:nvPr") + "/" + q("p:ph"))
                    if ph is None:
                        continue
                    xfrm = sp.find(q("p:spPr") + "/" + q("a:xfrm"))
                    offset = extent = None
                    if xfrm is not None:
                        off = xfrm.find(q("a:off"))
                        ext = xfrm.find(q("a:ext"))
                        if off is not None and ext is not None:
                            offset = (int(off.get("x", 0)), int(off.get("y", 0)))
                            extent = (int(ext.get("cx", 0)), int(ext.get("cy", 0)))
                    placeholders.append(Placeholder(ph.get("type", "body"), ph.get("idx", "0"),
                                                    offset, extent))
                layouts.append(Layout(len(layouts), layout_part, lid, name, placeholders))
        return layouts

    def theme(self) -> ThemeInfo:
        theme_parts = [n for n in self.parts if re.match(r"ppt/theme/theme\d+\.xml$", n)]
        part = sorted(theme_parts)[0] if theme_parts else ""
        if not part:
            return ThemeInfo("", "", "", "", "", {})
        root = parse(self.parts[part])
        scheme = root.find(q("a:themeElements") + "/" + q("a:fontScheme"))

        def fonts(prefix: str) -> tuple[str, str]:
            if scheme is None:
                return ("", "")
            node = scheme.find(q("a:" + prefix + "Font"))
            if node is None:
                return ("", "")
            latin = node.find(q("a:latin"))
            ea = node.find(q("a:ea"))
            return (latin.get("typeface", "") if latin is not None else "",
                    ea.get("typeface", "") if ea is not None else "")

        major_latin, major_ea = fonts("major")
        minor_latin, minor_ea = fonts("minor")
        colors: dict[str, str] = {}
        clr = root.find(q("a:themeElements") + "/" + q("a:clrScheme"))
        if clr is not None:
            for child in list(clr):
                srgb = child.find(q("a:srgbClr"))
                sys = child.find(q("a:sysClr"))
                if srgb is not None:
                    colors[child.tag.rsplit("}", 1)[-1]] = srgb.get("val", "")
                elif sys is not None:
                    colors[child.tag.rsplit("}", 1)[-1]] = sys.get("lastClr", "")
        return ThemeInfo(part, major_latin, major_ea, minor_latin, minor_ea, colors)

    # -- writing -----------------------------------------------------------
    def _next_rid(self, rels: dict[str, tuple[str, str]]) -> str:
        used = {int(k[3:]) for k in rels if k.startswith("rId") and k[3:].isdigit()}
        return "rId%d" % (max(used, default=0) + 1)

    def add_slide(self, layout: Layout, body: ET.Element, notes: str | None = None,
                  images: list[tuple[str, str]] | None = None) -> int:
        """Append one slide. `body` is a fully built <p:spTree> content element."""
        self.slide_no += 1
        part = "ppt/slides/slide%d.xml" % self.slide_no
        sld = ET.Element(q("p:sld"))
        cSld = sub(sld, "p:cSld")
        tree = sub(cSld, "p:spTree")
        nv = sub(tree, "p:nvGrpSpPr")
        sub(nv, "p:cNvPr", id="1", name="")
        sub(nv, "p:cNvGrpSpPr")
        sub(nv, "p:nvPr")
        grp = sub(tree, "p:grpSpPr")
        xfrm = sub(grp, "a:xfrm")
        sub(xfrm, "a:off", x="0", y="0")
        sub(xfrm, "a:ext", cx="0", cy="0")
        sub(xfrm, "a:chOff", x="0", y="0")
        sub(xfrm, "a:chExt", cx="0", cy="0")
        for child in list(body):
            tree.append(child)
        sub(sld, "p:clrMapOvr").append(ET.Element(q("a:masterClrMapping")))
        self.parts[part] = dump(sld)

        rels_part = "ppt/slides/_rels/slide%d.xml.rels" % self.slide_no
        rels: dict[str, tuple[str, str]] = {}
        layout_target = "../slideLayouts/%s" % layout.part.rsplit("/", 1)[-1]
        rels["rId1"] = ("slideLayout", layout_target)
        next_rid = 2
        for image_part, _ in images or []:
            rels["rId%d" % next_rid] = ("image", "../media/%s" % image_part.rsplit("/", 1)[-1])
            next_rid += 1
        if notes:
            rels["rId%d" % next_rid] = ("notesSlide", "../notesSlides/notesSlide%d.xml" % self.slide_no)
            next_rid += 1
        self._write_rels(rels_part, rels)

        if notes:
            self._write_notes(self.slide_no, notes)

        # register in presentation.xml + its rels
        sld_id = self._next_id
        self._next_id += 1
        rid = self._next_rid(self.pres_rels)
        self.pres_rels[rid] = ("slide", "slides/slide%d.xml" % self.slide_no)
        lst = self.presentation.find(q("p:sldIdLst"))
        if lst is None:
            lst = ET.Element(q("p:sldIdLst"))
            self.presentation.insert(0, lst)
        sub(lst, "p:sldId", id=sld_id)
        lst[-1].set(q("r:id"), rid)
        self.added.append({"slide": self.slide_no, "part": part, "layout": layout.name,
                           "layout_part": layout.part, "layout_rid": "rId1",
                           "sldId": sld_id, "pres_rid": rid})
        return self.slide_no

    def _write_rels(self, part: str, rels: dict[str, tuple[str, str]]) -> None:
        root = ET.Element("{%s}Relationships" % PKG)
        for rid, (kind, target) in rels.items():
            rel = ET.SubElement(root, "{%s}Relationship" % PKG)
            rel.set("Id", rid)
            rel.set("Type", "%s/%s" % (R, kind))
            rel.set("Target", target)
        ET.register_namespace("", PKG)
        self.parts[part] = dump(root)

    def _write_notes(self, number: int, notes: str) -> None:
        part = "ppt/notesSlides/notesSlide%d.xml" % number
        notes_el = ET.Element(q("p:notes"))
        cSld = sub(notes_el, "p:cSld")
        tree = sub(cSld, "p:spTree")
        nv = sub(tree, "p:nvGrpSpPr")
        sub(nv, "p:cNvPr", id="1", name="")
        sub(nv, "p:cNvGrpSpPr")
        sub(nv, "p:nvPr")
        grp = sub(tree, "p:grpSpPr")
        xfrm = sub(grp, "a:xfrm")
        sub(xfrm, "a:off", x="0", y="0")
        sub(xfrm, "a:ext", cx="0", cy="0")
        sub(xfrm, "a:chOff", x="0", y="0")
        sub(xfrm, "a:chExt", cx="0", cy="0")
        sp = sub(tree, "p:sp")
        spnv = sub(sp, "p:nvSpPr")
        sub(spnv, "p:cNvPr", id="2", name="Notes Placeholder")
        sub(spnv, "p:cNvSpPr")
        spnvpr = sub(spnv, "p:nvPr")
        sub(spnvpr, "p:ph", type="body", idx="1")
        sub(sp, "p:spPr")
        tx = sub(sp, "p:txBody")
        sub(tx, "a:bodyPr")
        sub(tx, "a:lstStyle")
        for line in notes.split("\n"):
            para = sub(tx, "a:p")
            run = sub(para, "a:r")
            rpr = sub(run, "a:rPr", lang="zh-CN")
            sub(rpr, "a:latin", typeface="+mn-lt")
            sub(run, "a:t").text = line
        self.parts[part] = dump(notes_el)
        rels_part = "ppt/notesSlides/_rels/notesSlide%d.xml.rels" % number
        self._write_rels(rels_part, {
            "rId1": ("slide", "../slides/slide%d.xml" % number),
            "rId2": ("notesMaster", "../notesMasters/notesMaster1.xml"),
        })
        if "ppt/notesMasters/notesMaster1.xml" not in self.parts:
            self._write_notes_master()

    def _write_notes_master(self) -> None:
        part = "ppt/notesMasters/notesMaster1.xml"
        master = ET.Element(q("p:notesMaster"))
        cSld = sub(master, "p:cSld")
        tree = sub(cSld, "p:spTree")
        nv = sub(tree, "p:nvGrpSpPr")
        sub(nv, "p:cNvPr", id="1", name="")
        sub(nv, "p:cNvGrpSpPr")
        sub(nv, "p:nvPr")
        grp = sub(tree, "p:grpSpPr")
        xfrm = sub(grp, "a:xfrm")
        sub(xfrm, "a:off", x="0", y="0")
        sub(xfrm, "a:ext", cx="0", cy="0")
        sub(xfrm, "a:chOff", x="0", y="0")
        sub(xfrm, "a:chExt", cx="0", cy="0")
        for pid, ptype, name in ((2, "sldImg", "Slide Image Placeholder"),
                                 (3, "body", "Notes Placeholder")):
            sp = sub(tree, "p:sp")
            spnv = sub(sp, "p:nvSpPr")
            sub(spnv, "p:cNvPr", id=str(pid), name=name)
            sub(spnv, "p:cNvSpPr")
            spnvpr = sub(spnv, "p:nvPr")
            sub(spnvpr, "p:ph", type=ptype, idx=str(pid - 1))
            sub(sp, "p:spPr")
            tx = sub(sp, "p:txBody")
            sub(tx, "a:bodyPr")
            sub(tx, "a:lstStyle")
            sub(tx, "a:p")
        clr = sub(master, "p:clrMap", bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2",
                  accent1="accent1", accent2="accent2", accent3="accent3",
                  accent4="accent4", accent5="accent5", accent6="accent6",
                  hlink="hlink", folHlink="folHlink")
        self.parts[part] = dump(master)
        self._write_rels("ppt/notesMasters/_rels/notesMaster1.xml.rels",
                         {"rId1": ("theme", "../theme/theme1.xml")})
        if "ppt/theme/theme1.xml" not in self.parts:
            self.parts["ppt/theme/theme1.xml"] = minimal_theme()
        # register notesMaster in presentation.xml
        lst = self.presentation.find(q("p:notesMasterIdLst"))
        if lst is None:
            lst = ET.Element(q("p:notesMasterIdLst"))
            anchor = self.presentation.find(q("p:sldIdLst"))
            if anchor is None:
                anchor = self.presentation.find(q("p:sldSz"))
            if anchor is not None:
                self.presentation.insert(list(self.presentation).index(anchor), lst)
            else:
                self.presentation.append(lst)
        rid = self._next_rid(self.pres_rels)
        self.pres_rels[rid] = ("notesMaster", "notesMasters/notesMaster1.xml")
        node = ET.SubElement(lst, q("p:notesMasterId"))
        node.set(q("r:id"), rid)

    def add_image(self, data: bytes, ext: str) -> str:
        part = "ppt/media/image%d.%s" % (len([n for n in self.parts if n.startswith("ppt/media/")]) + 1, ext)
        self.parts[part] = data
        return part

    def save(self, out_path: str) -> None:
        self.parts["ppt/presentation.xml"] = dump(self.presentation)
        self._write_rels("ppt/_rels/presentation.xml.rels", self.pres_rels)
        self.parts["[Content_Types].xml"] = self._content_types()
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in sorted(self.parts):
                zf.writestr(name, self.parts[name])

    def _content_types(self) -> bytes:
        root = ET.Element("{%s}Types" % CT)
        ET.register_namespace("", CT)
        defaults = {
            "rels": "application/vnd.openxmlformats-package.relationships+xml",
            "xml": "application/xml",
        }
        for name in self.parts:
            ext = name.rsplit(".", 1)[-1].lower()
            if ext == "png":
                defaults.setdefault("png", "image/png")
            elif ext in ("jpg", "jpeg"):
                defaults.setdefault("jpeg", "image/jpeg")
            elif ext == "emf":
                defaults.setdefault("emf", "image/x-emf")
        for ext, mime in sorted(defaults.items()):
            node = ET.SubElement(root, "{%s}Default" % CT)
            node.set("Extension", ext)
            node.set("ContentType", mime)
        overrides = {
            "ppt/presentation.xml": "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
            "ppt/slideMasters/slideMaster1.xml": "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml",
            "ppt/notesMasters/notesMaster1.xml": "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml",
            "ppt/theme/theme1.xml": "application/vnd.openxmlformats-officedocument.theme+xml",
            "docProps/core.xml": "application/vnd.openxmlformats-package.core-properties+xml",
            "docProps/app.xml": "application/vnd.openxmlformats-officedocument.extended-properties+xml",
        }
        for name in self.parts:
            if re.match(r"ppt/slides/slide\d+\.xml$", name):
                overrides[name] = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
            elif re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", name):
                overrides[name] = "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"
            elif re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", name):
                overrides[name] = "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"
            elif re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", name):
                overrides[name] = "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"
            elif re.match(r"ppt/theme/theme\d+\.xml$", name):
                overrides[name] = "application/vnd.openxmlformats-officedocument.theme+xml"
        for name in sorted(overrides):
            if name in self.parts:
                node = ET.SubElement(root, "{%s}Override" % CT)
                node.set("PartName", "/" + name)
                node.set("ContentType", overrides[name])
        return dump(root)


def minimal_theme() -> bytes:
    """A small but structurally complete theme, used only when the template has none."""
    theme = ET.Element(q("a:theme"), {"name": "Office Theme"})
    ele = sub(theme, "a:themeElements")
    clr = sub(ele, "a:clrScheme", name="Office")
    for name, val in (("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "1F3864"),
                      ("lt2", "EEECE1"), ("accent1", "1F4E79"), ("accent2", "2E75B6"),
                      ("accent3", "5B9BD5"), ("accent4", "A5A5A5"), ("accent5", "FCBF4B"),
                      ("accent6", "ED7D31"), ("hlink", "0563C1"), ("folHlink", "954F72")):
        node = sub(clr, "a:" + name)
        sub(node, "a:srgbClr", val=val)
    fonts = sub(ele, "a:fontScheme", name="Office")
    for kind, latin, ea in (("major", "Calibri Light", "Microsoft YaHei"),
                            ("minor", "Calibri", "Microsoft YaHei")):
        node = sub(fonts, "a:" + kind + "Font")
        sub(node, "a:latin", typeface=latin)
        sub(node, "a:ea", typeface=ea)
        sub(node, "a:cs", typeface="")
    fmt = sub(ele, "a:fmtScheme", name="Office")
    fills = sub(fmt, "a:fillStyleLst")
    for _ in range(3):
        grad = sub(fills, "a:gradFill", rotWithShape="1")
        gs = sub(grad, "a:gsLst")
        for pos, color in ((0, "FFFFFF"), (100000, "E7E6E6")):
            stop = sub(gs, "a:gs", pos=pos)
            sub(stop, "a:srgbClr", val=color)
        sub(grad, "a:lin", ang="5400000", scaled="0")
    lines = sub(fmt, "a:lnStyleLst")
    for width in (6350, 12700, 19050):
        ln = sub(lines, "a:ln", w=str(width), cap="flat", cmpd="sng", algn="ctr")
        fill = sub(ln, "a:solidFill")
        sub(fill, "a:schemeClr", val="phClr")
        sub(ln, "a:prstDash", val="solid")
        sub(ln, "a:miter", lim="800000")
    effects = sub(fmt, "a:effectStyleLst")
    for _ in range(3):
        eff = sub(effects, "a:effectStyle")
        sub(eff, "a:effectLst")
    bgs = sub(fmt, "a:bgFillStyleLst")
    for _ in range(3):
        fill = sub(bgs, "a:solidFill")
        sub(fill, "a:schemeClr", val="phClr")
    return dump(theme)
