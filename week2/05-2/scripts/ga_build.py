#!/usr/bin/env python3
"""ga_build.py - render a figure_spec.json into an editable, layered graphical abstract.

Usage:
  python3 ga_build.py --spec SPEC.json --out OUT_DIR [--skill-root DIR] [--dpi 300]

Inputs : figure_spec.json (see docs/SPEC_SCHEMA.md), templates/layout_rules.json,
         templates/palette_cvd.json, font stack discovered on this machine.
Outputs: OUT_DIR/<case_id>/graphical_abstract.svg   (editable, grouped by panel and element)
         OUT_DIR/<case_id>/graphical_abstract.png   (300 dpi preview)
         OUT_DIR/<case_id>/graphical_abstract.pdf   (vector export, fonts referenced)
         OUT_DIR/<case_id>/provenance.json          (element -> source mapping)
         OUT_DIR/<case_id>/checks.json              (export / layout / font / traceability checks)
         OUT_DIR/<case_id>/result.json              (structured run result, incl. output_contract)
Deterministic: no randomness, no timestamps inside the SVG; the only time field is in result.json.
"""
import argparse, json, os, shutil, subprocess, sys, hashlib, datetime, math, re

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)

STAGE_ORDER = ["problem", "method", "result", "conclusion"]
STAGE_LABEL_ZH = {"problem": "研究问题", "method": "方法路线", "result": "核心结果", "conclusion": "结论"}
STAGE_LABEL_EN = {"problem": "Research question", "method": "Methods", "result": "Key results", "conclusion": "Conclusion"}


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def dump_json(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=True)


# ----------------------------------------------------------------------------- text metrics
def is_cjk(ch):
    o = ord(ch)
    return 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF or 0x3000 <= o <= 0x303F


def text_width(text, size):
    """Approximate advance width in px. CJK ~1.0 em, Latin ~0.55 em (0.32 for narrow glyphs)."""
    w = 0.0
    for ch in text:
        if is_cjk(ch):
            w += 1.0
        elif ch in "iljtfr.,:;'|! ":
            w += 0.32
        elif ch.isupper():
            w += 0.68
        else:
            w += 0.55
    return w * size


def wrap_text(text, size, max_width):
    """Greedy wrap that breaks CJK per character and Latin per word."""
    lines, cur = [], ""
    tokens = re.findall(r"[A-Za-z0-9\-_%./°μµ]+|\s+|.", text)
    for tok in tokens:
        cand = cur + tok
        if text_width(cand.strip(), size) <= max_width or not cur.strip():
            cur = cand
        else:
            lines.append(cur.strip())
            cur = tok if tok.strip() else ""
    if cur.strip():
        lines.append(cur.strip())
    return lines or [""]


def fit_text(text, size, max_width, max_height, line_height=1.25, min_size=9):
    """Shrink font until wrapped text fits the box. Returns (size, lines, shrunk)."""
    s = size
    while True:
        lines = wrap_text(text, s, max_width)
        h = len(lines) * s * line_height
        if (h <= max_height and all(text_width(l, s) <= max_width for l in lines)) or s <= min_size:
            return s, lines, s < size
        s -= 1


# ----------------------------------------------------------------------------- svg helpers
def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def attr(d):
    return " ".join(f'{k.replace("_", "-")}="{esc(v)}"' for k, v in d.items() if v is not None)


class SVG:
    def __init__(self, w, h, font_family, defs=""):
        self.w, self.h, self.parts = w, h, []
        self.font_family = font_family
        self.defs = defs

    def add(self, s):
        self.parts.append(s)

    def render(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
                f'font-family="{esc(self.font_family)}">\n<defs>{self.defs}</defs>\n' + "\n".join(self.parts) + "\n</svg>\n")

    # primitives -----------------------------------------------------------
    def text(self, x, y, s, size, fill="#1f2933", weight="normal", anchor="start", cls=None, italic=False, extra=""):
        st = ' font-style="italic"' if italic else ""
        cl = f' class="{cls}"' if cls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
                 f'text-anchor="{anchor}"{st}{cl} xml:space="preserve"{extra}>{esc(s)}</text>')

    def multiline(self, x, y, lines, size, fill="#1f2933", weight="normal", anchor="start", line_height=1.25, cls=None, italic=False):
        for i, ln in enumerate(lines):
            self.text(x, y + i * size * line_height, ln, size, fill, weight, anchor, cls, italic)

    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1, rx=0, cls=None, dash=None, opacity=None):
        d = dict(x=x, y=y, width=w, height=h, fill=fill, stroke=stroke, stroke_width=sw, rx=rx)
        if dash:
            d["stroke_dasharray"] = dash
        if opacity is not None:
            d["opacity"] = opacity
        cl = f' class="{cls}"' if cls else ""
        self.add(f"<rect {attr(d)}{cl}/>")

    def ellipse(self, cx, cy, rx, ry, fill="none", stroke="none", sw=1, cls=None, dash=None, opacity=None):
        d = dict(cx=cx, cy=cy, rx=rx, ry=ry, fill=fill, stroke=stroke, stroke_width=sw)
        if dash:
            d["stroke_dasharray"] = dash
        if opacity is not None:
            d["opacity"] = opacity
        cl = f' class="{cls}"' if cls else ""
        self.add(f"<ellipse {attr(d)}{cl}/>")

    def path(self, d, stroke="#1f2933", sw=1.5, fill="none", marker_end=None, marker_start=None, dash=None, cls=None, opacity=None):
        dd = dict(d=d, stroke=stroke, stroke_width=sw, fill=fill, stroke_linecap="round", stroke_linejoin="round")
        if marker_end:
            dd["marker_end"] = marker_end
        if marker_start:
            dd["marker_start"] = marker_start
        if dash:
            dd["stroke_dasharray"] = dash
        if opacity is not None:
            dd["opacity"] = opacity
        cl = f' class="{cls}"' if cls else ""
        self.add(f"<path {attr(dd)}{cl}/>")

    def line(self, x1, y1, x2, y2, stroke="#1f2933", sw=1, dash=None, cls=None, marker_end=None, opacity=None):
        self.path(f"M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}", stroke, sw, dash=dash, cls=cls, marker_end=marker_end, opacity=opacity)

    def polygon(self, pts, fill="none", stroke="none", sw=1, cls=None):
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        cl = f' class="{cls}"' if cls else ""
        self.add(f'<polygon points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{cl}/>')

    def group(self, gid, extra="", open_=True):
        self.add(f'<g id="{gid}"{(" " + extra) if extra else ""}>')

    def end(self):
        self.add("</g>")


ARROW_DEFS = """
<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="context-stroke"/></marker>
<marker id="arrow-open" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M1,1 L9,5 L1,9" fill="none" stroke="context-stroke" stroke-width="1.6" stroke-linecap="round"/></marker>
<marker id="inhibit" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><rect x="7" y="0" width="3" height="10" fill="context-stroke"/></marker>
<marker id="diamond" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,5 L5,0 L10,5 L5,10 z" fill="context-stroke"/></marker>
"""
HEAD_FOR = {"arrow": "url(#arrow)", "open": "url(#arrow-open)", "inhibit": "url(#inhibit)", "diamond": "url(#diamond)", "none": None}


# ----------------------------------------------------------------------------- fonts
def discover_fonts(preferred):
    """Return (stack, report). Uses fc-match when available; never claims a font is present unless fc-match says so."""
    report, stack = [], []
    have_fc = shutil.which("fc-match") is not None
    for fam in preferred:
        if have_fc:
            try:
                got = subprocess.run(["fc-match", "-f", "%{family}", fam], capture_output=True, text=True, timeout=10).stdout.strip()
            except Exception:
                got = ""
            ok = bool(got) and got.split(",")[0].strip().lower() == fam.lower()
            report.append({"requested": fam, "resolved": got or None, "exact_match": ok})
            if ok and fam not in stack:
                stack.append(fam)
        else:
            report.append({"requested": fam, "resolved": None, "exact_match": None, "note": "fc-match unavailable; cannot verify"})
    if not stack:
        stack = preferred[:1]
    return stack, report


# ----------------------------------------------------------------------------- builder
class Builder:
    def __init__(self, spec, rules, palette, font_stack):
        self.spec, self.rules, self.palette, self.fonts = spec, rules, palette, font_stack
        self.checks = []
        self.prov = []
        self.uncertainty = []
        self.warnings = []
        self.svg = None
        self.palette_map = {c["id"]: c for c in palette["colors"]}
        self.stage_color = palette["stages"]

    # bookkeeping ---------------------------------------------------------
    def check(self, name, status, detail=""):
        self.checks.append({"check": name, "status": status, "detail": detail})

    def color(self, ref):
        if not ref:
            return "#4b5563"
        if ref.startswith("palette:"):
            cid = ref.split(":", 1)[1]
            c = self.palette_map.get(cid)
            return c["hex"] if c else "#4b5563"
        return ref

    def record(self, el, panel, kind, geom):
        src = el.get("source") or {}
        self.prov.append({
            "element_id": el["id"], "panel": panel["id"], "stage": panel.get("stage"), "kind": kind,
            "label": el.get("label") or el.get("text") or "",
            "source_file": src.get("file"), "locator": src.get("locator"), "quote": src.get("quote"),
            "evidence_status": el.get("evidence_status", "established" if src.get("quote") else "unverified"),
            "geometry": geom,
        })

    # layout --------------------------------------------------------------
    def build(self):
        s = self.spec
        cv = s.get("canvas", {})
        W, H = int(cv.get("width", 1800)), int(cv.get("height", 1000))
        lang = cv.get("language", "zh")
        L = STAGE_LABEL_ZH if lang.startswith("zh") else STAGE_LABEL_EN
        self.svg = SVG(W, H, ", ".join(self.fonts), ARROW_DEFS)
        m = self.rules["margin"]
        self.svg.rect(0, 0, W, H, fill=cv.get("background", "#ffffff"))

        # title band
        head = self.rules["title_band_height"]
        self.svg.group("layer_title")
        tsize, tlines, shrunk = fit_text(cv.get("title", ""), self.rules["font"]["title"], W - 2 * m - 360, head * 0.5)
        self.svg.text(m, m * 0.6 + tsize, cv.get("title", ""), tsize, weight="bold", cls="ga-title")
        if shrunk:
            self.warnings.append("title shrunk to fit")
        if cv.get("subtitle"):
            ssize = self.rules["font"]["subtitle"]
            self.svg.text(m, m * 0.6 + tsize + ssize * 1.4, cv["subtitle"], ssize, fill="#52606d", cls="ga-subtitle")
        # reading-order chips on the right
        cx = W - m
        for stage in reversed(STAGE_ORDER):
            label = L[stage]
            c = self.stage_color[stage]
            wch = text_width(label, 13) + 22
            self.svg.rect(cx - wch, m * 0.6 + 4, wch, 24, fill=c, rx=12, opacity=0.15, cls="ga-stage-chip")
            self.svg.text(cx - wch / 2, m * 0.6 + 21, label, 13, fill=c, weight="bold", anchor="middle", cls="ga-stage-chip")
            cx -= wch + 8
        self.svg.end()

        # footer
        self.svg.group("layer_footer")
        foot = cv.get("footer") or "Generated from source-bound figure spec · every element carries provenance (see provenance.json)"
        self.svg.text(m, H - m * 0.5, foot, 11, fill="#7b8794", cls="ga-footer")
        self.svg.text(W - m, H - m * 0.5, f"{W}×{H} px · {W/96*25.4:.0f}×{H/96*25.4:.0f} mm", 11, fill="#7b8794", anchor="end", cls="ga-footer")
        self.svg.end()

        # panels
        rects = self.panel_rects(W, H, m, head)
        self.svg.group("layer_panels")
        for p in s["panels"]:
            if p["id"] not in rects:
                self.check(f"panel:{p['id']}:slot", "fail", "no slot assigned"); continue
            self.draw_panel(p, rects[p["id"]], L)
        self.svg.end()
        return rects

    def panel_rects(self, W, H, m, head):
        s = self.spec
        grid = s.get("grid", {})
        cols, rows = int(grid.get("cols", 2)), int(grid.get("rows", 2))
        gap = self.rules["panel_gap"]
        top = head + m * 0.4
        avail_w, avail_h = W - 2 * m, H - top - m * 1.2
        pw = (avail_w - gap * (cols - 1)) / cols
        ph = (avail_h - gap * (rows - 1)) / rows
        rects = {}
        auto = [p for p in s["panels"] if "slot" not in p]
        used = {tuple(p["slot"]) for p in s["panels"] if "slot" in p}
        free = [(c, r) for r in range(rows) for c in range(cols) if (c, r) not in used]
        for p in s["panels"]:
            if "slot" in p:
                c, r = p["slot"]
            elif free:
                c, r = free.pop(0)
            else:
                c, r = 0, 0
                self.check(f"panel:{p['id']}:slot", "fail", "grid has no free slot")
            span_c, span_r = int(p.get("span", [1, 1])[0]), int(p.get("span", [1, 1])[1])
            rects[p["id"]] = (m + c * (pw + gap), top + r * (ph + gap), pw * span_c + gap * (span_c - 1), ph * span_r + gap * (span_r - 1))
        return rects

    def draw_panel(self, p, r, L):
        x, y, w, h = r
        stage = p.get("stage", "problem")
        col = self.stage_color.get(stage, "#52606d")
        g = self.svg
        g.group(f"panel_{p['id']}", f'data-stage="{stage}" data-title="{esc(p.get("title", ""))}"')
        g.rect(x, y, w, h, fill="#ffffff", stroke="#d9e2ec", sw=1.2, rx=10, cls="panel-bg")
        g.rect(x, y, 6, h, fill=col, rx=3, cls="panel-stage-bar")
        hh = self.rules["panel_header_height"]
        tsize, tlines, shrunk = fit_text(p.get("title") or L[stage], self.rules["font"]["panel_title"], w - 150, hh)
        g.text(x + 18, y + hh * 0.68, p.get("title") or L[stage], tsize, weight="bold", cls="panel-title")
        if shrunk:
            self.warnings.append(f"panel {p['id']} title shrunk")
        g.text(x + w - 14, y + hh * 0.68, f"{STAGE_ORDER.index(stage)+1} · {L[stage]}", 12, fill=col, anchor="end", weight="bold", cls="panel-stage")
        g.line(x + 12, y + hh, x + w - 12, y + hh, stroke="#e4e7eb", sw=1, cls="panel-rule")

        # body coordinate origin
        bx, by = x + self.rules["panel_padding"], y + hh + 8
        bw, bh = w - 2 * self.rules["panel_padding"], h - hh - self.rules["panel_padding"] - 8
        g.group(f"panel_{p['id']}_body")
        entities = {}
        for el in p.get("elements", []):
            kind = el.get("type")
            try:
                if kind == "entity":
                    entities[el["id"]] = self.draw_entity(el, bx, by, p)
                elif kind == "relation":
                    self.draw_relation(el, entities, bx, by, p)
                elif kind == "data":
                    self.draw_data(el, bx, by, bw, bh, p)
                elif kind == "text":
                    self.draw_text(el, bx, by, bw, bh, p)
                else:
                    self.check(f"element:{el.get('id')}", "warn", f"unknown element type {kind}")
            except Exception as e:  # keep rendering other elements; record the failure
                self.check(f"element:{el.get('id')}", "fail", f"{type(e).__name__}: {e}")
        g.end()
        g.end()

    def draw_entity(self, el, bx, by, p):
        g = self.svg
        x, y, w, h = bx + el["x"], by + el["y"], el.get("w", 140), el.get("h", 56)
        fill = self.color(el.get("fill")) if el.get("fill") else "#f5f7fa"
        stroke = self.color(el.get("stroke")) if el.get("stroke") else "#323f4b"
        shape = el.get("shape", "rounded_box")
        g.group(f"el_{el['id']}", f'data-source-file="{esc((el.get("source") or {}).get("file") or "")}" data-locator="{esc((el.get("source") or {}).get("locator") or "")}"')
        if shape == "rounded_box":
            g.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.4, rx=8, cls="entity")
        elif shape == "rect":
            g.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.4, cls="entity")
        elif shape == "circle":
            g.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, fill=fill, stroke=stroke, sw=1.4, cls="entity")
        elif shape == "cell":
            g.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, fill=fill, stroke=stroke, sw=1.4, cls="entity")
            g.ellipse(x + w / 2 - w * 0.08, y + h / 2, w * 0.16, h * 0.2, fill=stroke, opacity=0.35, cls="entity-nucleus")
        elif shape == "tissue":
            pts = [(x + w * kx, y + h * ky) for kx, ky in [(0.5, 0), (0.9, 0.2), (1, 0.6), (0.8, 1), (0.3, 0.95), (0, 0.6), (0.1, 0.2)]]
            g.polygon(pts, fill=fill, stroke=stroke, sw=1.4, cls="entity")
        elif shape == "material":
            pts = [(x + w * kx, y + h * ky) for kx, ky in [(0.25, 0), (0.75, 0), (1, 0.5), (0.75, 1), (0.25, 1), (0, 0.5)]]
            g.polygon(pts, fill=fill, stroke=stroke, sw=1.4, cls="entity")
        elif shape == "device":
            g.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.4, cls="entity")
            g.rect(x + w * 0.15, y + h * 0.3, w * 0.7, h * 0.4, fill="#ffffff", stroke=stroke, sw=1, cls="entity-inner")
        elif shape == "sample":
            g.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, fill=fill, stroke=stroke, sw=1.2, cls="entity")
            g.ellipse(x + w / 2, y + h / 2, w * 0.18, h * 0.18, fill=stroke, opacity=0.5, cls="entity-inner")
        label = el.get("label", "")
        size, lines, shrunk = fit_text(label, el.get("font_size", self.rules["font"]["label"]), w - 12, h - 8)
        if shrunk:
            self.warnings.append(f"entity {el['id']} label shrunk to {size}px")
        total = len(lines) * size * 1.2
        y0 = y + h / 2 - total / 2 + size * 0.95
        if shape in ("circle", "cell", "tissue", "sample") and (total > h - 10):
            y0 = y + h + size + 4  # put label below the shape when it cannot fit inside
        g.multiline(x + w / 2, y0, lines, size, fill="#1f2933", anchor="middle", cls="entity-label")
        if el.get("sub_label"):
            g.text(x + w / 2, y + h + 14, el["sub_label"], 11, fill="#52606d", anchor="middle", cls="entity-sublabel")
        g.end()
        self.record(el, p, "entity", {"x": x, "y": y, "w": w, "h": h, "shape": shape})
        return {"x": x, "y": y, "w": w, "h": h, "shape": shape}

    def draw_relation(self, el, entities, bx, by, p):
        g = self.svg
        a, b = entities.get(el["from"]), entities.get(el["to"])
        if not a or not b:
            self.check(f"relation:{el['id']}", "fail", f"endpoint missing: {el['from'] if not a else el['to']}")
            return
        # anchor on the facing sides (horizontal dominant axis) or top/bottom (vertical)
        acx, acy, bcx, bcy = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2, b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
        dx, dy = bcx - acx, bcy - acy
        wps = [(bx + wx, by + wy) for wx, wy in el.get("waypoints", [])]
        if wps:
            # anchor on the side that faces the first / last waypoint so the path leaves orthogonally
            fx, fy = wps[0][0] - acx, wps[0][1] - acy
            lx, ly = wps[-1][0] - bcx, wps[-1][1] - bcy
            start = (acx, a["y"] + a["h"]) if abs(fy) >= abs(fx) and fy > 0 else (acx, a["y"]) if abs(fy) >= abs(fx) else (a["x"] + a["w"] if fx > 0 else a["x"], acy)
            end = (bcx, b["y"] + b["h"]) if abs(ly) >= abs(lx) and ly > 0 else (bcx, b["y"]) if abs(ly) >= abs(lx) else (b["x"] + b["w"] if lx > 0 else b["x"], bcy)
            pts = [start] + wps + [end]
            d = "M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts)
            label_at = pts[len(pts) // 2]
        else:
            if abs(dx) >= abs(dy):
                start = (a["x"] + a["w"] if dx > 0 else a["x"], acy)
                end = (b["x"] if dx > 0 else b["x"] + b["w"], bcy)
            else:
                start = (acx, a["y"] + a["h"] if dy > 0 else a["y"])
                end = (bcx, b["y"] if dy > 0 else b["y"] + b["h"])
            d = f"M{start[0]:.1f},{start[1]:.1f} L{end[0]:.1f},{end[1]:.1f}"
            label_at = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
        head = HEAD_FOR[el.get("head", "arrow")]
        stroke = self.color(el.get("stroke")) if el.get("stroke") else "#323f4b"
        dash = el.get("evidence_status") == "inferred" or el.get("style") == "dashed"
        sw = float(el.get("stroke_width", 1.8))
        g.group(f"el_{el['id']}", f'data-from="{el["from"]}" data-to="{el["to"]}" data-head="{el.get("head", "arrow")}" data-evidence="{el.get("evidence_status", "established")}"')
        g.path(d, stroke=stroke, sw=sw, marker_end=head, dash="6 5" if dash else None, cls="relation")
        if el.get("bidirectional"):
            g.path(d, stroke=stroke, sw=sw, marker_start=HEAD_FOR["arrow"], dash="6 5" if dash else None, cls="relation")
        if el.get("label"):
            size = el.get("font_size", self.rules["font"]["relation"])
            lw = text_width(el["label"], size) + 10
            g.rect(label_at[0] - lw / 2, label_at[1] - size * 0.95, lw, size * 1.25, fill="#ffffff", opacity=0.9, rx=4, cls="relation-label-bg")
            g.text(label_at[0], label_at[1], el["label"], size, fill=stroke, anchor="middle", cls="relation-label")
        g.end()
        self.record(el, p, "relation", {"from": el["from"], "to": el["to"], "head": el.get("head", "arrow"), "dashed": bool(dash)})

    def draw_data(self, el, bx, by, bw, bh, p):
        g = self.svg
        x, y, w, h = bx + el["x"], by + el["y"], el.get("w", 240), el.get("h", 160)
        values = el.get("values", [])
        if not values:
            self.check(f"data:{el['id']}", "fail", "no values"); return
        kind = el.get("kind", "bar")
        enc = el.get("encoding", {})
        channel = enc.get("channel", "length")
        if channel not in ("length", "area", "color"):
            self.check(f"data:{el['id']}:encoding", "fail", f"unsupported channel {channel}"); return
        unit = el.get("unit", "")
        vmax = max([abs(float(v["value"])) for v in values] + [1e-9])
        g.group(f"el_{el['id']}", f'data-kind="{kind}" data-channel="{channel}" data-unit="{esc(unit)}"')
        pad_l, pad_b, pad_t = 46, 34, 22
        plot_w, plot_h = w - pad_l - 10, h - pad_b - pad_t
        base_y = y + pad_t + plot_h
        # y axis with 4 ticks
        g.line(x + pad_l, y + pad_t, x + pad_l, base_y, stroke="#7b8794", sw=1, cls="axis")
        g.line(x + pad_l, base_y, x + pad_l + plot_w, base_y, stroke="#7b8794", sw=1, cls="axis")
        for i in range(5):
            tv = vmax * i / 4
            yy = base_y - plot_h * i / 4
            g.line(x + pad_l - 4, yy, x + pad_l, yy, stroke="#7b8794", sw=1, cls="axis-tick")
            lab = f"{tv:.3g}"
            g.text(x + pad_l - 6, yy + 4, lab, 10, fill="#52606d", anchor="end", cls="axis-tick-label")
        if unit:
            # unit sits above the axis, left-aligned with the axis line; shrink if wider than the plot
            usize = 10
            while text_width(unit, usize) > plot_w and usize > 8:
                usize -= 1
            g.text(x + pad_l, y + pad_t - 8, unit, usize, fill="#52606d", anchor="start", cls="axis-unit")
        n = len(values)
        slot = plot_w / n
        bar_w = min(slot * 0.56, 70)
        if kind == "grouped_bar":
            groups = max(len(v.get("series", [])) for v in values) if values and "series" in values[0] else 1
        else:
            groups = 1
        sub = bar_w / groups if groups else bar_w
        for i, v in enumerate(values):
            series = v.get("series") if kind == "grouped_bar" and "series" in v else [{"label": None, "value": v["value"], "fill": v.get("fill"), "source": v.get("source")}]
            x0 = x + pad_l + slot * i + (slot - bar_w) / 2
            for j, sv in enumerate(series):
                val = float(sv["value"])
                bh_ = plot_h * abs(val) / vmax
                fill = self.color(sv.get("fill") or v.get("fill")) if (sv.get("fill") or v.get("fill")) else self.color("palette:C1")
                xx = x0 + j * sub
                g.rect(xx, base_y - bh_, sub - 2, bh_, fill=fill, stroke="#323f4b", sw=0.6, rx=2, cls="bar")
                g.group(f"el_{el['id']}_value_{i}_{j}", 'class="data-value"')
                g.text(xx + (sub - 2) / 2, base_y - bh_ - 4, f"{val:.3g}", 10, fill="#1f2933", anchor="middle", cls="value-label")
                g.end()
                src = sv.get("source") or v.get("source") or {}
                self.prov.append({"element_id": f"{el['id']}.value[{i}][{j}]", "panel": p["id"], "stage": p.get("stage"), "kind": "data_value",
                                  "label": f"{v.get('label', '')} {sv.get('label') or ''}".strip(), "value": val, "unit": unit,
                                  "source_file": src.get("file"), "locator": src.get("locator"), "quote": src.get("quote"),
                                  "evidence_status": "established" if src.get("quote") else "unverified", "geometry": {"x": xx, "y": base_y - bh_, "w": sub - 2, "h": bh_}})
            g.text(x0 + bar_w / 2, base_y + 16, str(v.get("label", "")), 11, fill="#1f2933", anchor="middle", cls="bar-label")
        # legend for color encoding / series
        legend_items = []
        if kind == "grouped_bar" and values and "series" in values[0]:
            legend_items = [(sv.get("label"), self.color(sv.get("fill"))) for sv in values[0]["series"]]
        elif el.get("legend"):
            legend_items = [(li["label"], self.color(li["fill"])) for li in el["legend"]]
        if legend_items:
            lx = x + pad_l
            for lab, col in legend_items:
                g.rect(lx, y + h - 10, 10, 10, fill=col, stroke="#323f4b", sw=0.6, cls="legend-swatch")
                g.text(lx + 14, y + h - 1, lab, 10, fill="#323f4b", cls="legend-label")
                lx += text_width(lab, 10) + 34
        if el.get("caption"):
            g.text(x + pad_l, y + h + 14, el["caption"], 10, fill="#52606d", cls="data-caption")
        g.end()
        self.record({**el, "label": el.get("title") or el.get("caption") or "data"}, p, "data", {"x": x, "y": y, "w": w, "h": h, "kind": kind, "channel": channel})
        if enc.get("field") and enc["field"] != "value":
            self.check(f"data:{el['id']}:encoding", "warn", f"encoding field '{enc['field']}' rendered as bar length of 'value'")

    def draw_text(self, el, bx, by, bw, bh, p):
        g = self.svg
        role = el.get("role", "note")
        size = el.get("font_size", self.rules["font"].get({"caption": "caption", "note": "note", "label": "label", "headline": "headline"}.get(role, "note")))
        maxw = el.get("w", bw)
        x, y = bx + el["x"], by + el["y"]
        size, lines, shrunk = fit_text(el.get("text", ""), size, maxw, el.get("h", bh))
        if shrunk:
            self.warnings.append(f"text {el['id']} shrunk to {size}px")
        g.group(f"el_{el['id']}", f'data-role="{role}"')
        g.multiline(x, y + size, lines, size, fill=el.get("fill", "#323f4b"), weight="bold" if role == "headline" else "normal", cls=f"text-{role}", line_height=1.3)
        g.end()
        self.record(el, p, "text", {"x": x, "y": y, "w": maxw, "lines": len(lines)})
        if el.get("text") and not el.get("source"):
            self.uncertainty.append(f"text element {el['id']} has no source locator (role={role})")


# ----------------------------------------------------------------------------- export
def export(svg_text, out_dir, name, dpi):
    res = {"svg": None, "png": None, "pdf": None, "renderer": None, "errors": []}
    svg_path = os.path.join(out_dir, name + ".svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(svg_text)
    res["svg"] = os.path.basename(svg_path)
    scale = dpi / 96.0
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), write_to=os.path.join(out_dir, name + ".png"), scale=scale)
        cairosvg.svg2pdf(bytestring=svg_text.encode("utf-8"), write_to=os.path.join(out_dir, name + ".pdf"))
        res.update(png=name + ".png", pdf=name + ".pdf", renderer=f"cairosvg {cairosvg.__version__}")
        return res
    except Exception as e:
        res["errors"].append(f"cairosvg: {type(e).__name__}: {e}")
    if shutil.which("rsvg-convert"):
        try:
            subprocess.run(["rsvg-convert", "-d", str(dpi), "-p", str(dpi), "-o", os.path.join(out_dir, name + ".png"), svg_path], check=True, timeout=120)
            subprocess.run(["rsvg-convert", "-f", "pdf", "-o", os.path.join(out_dir, name + ".pdf"), svg_path], check=True, timeout=120)
            res.update(png=name + ".png", pdf=name + ".pdf", renderer="rsvg-convert")
            return res
        except Exception as e:
            res["errors"].append(f"rsvg-convert: {e}")
    res["renderer"] = "none"
    return res


def inspect_png(path):
    """Return pixel size without external libs (PNG IHDR)."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            import struct
            w, h = struct.unpack(">II", head[16:24])
            return w, h
    except Exception:
        pass
    return None


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True, help="output root; files go to OUT/<case_id>/")
    ap.add_argument("--skill-root", default=SKILL_ROOT)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--case-json", default=None, help="original /input/case.json; its output_contract is copied into result.json")
    ap.add_argument("--run-notes", default=None, help="optional JSON file with status/uncertainty/change_log from the agent")
    a = ap.parse_args()

    spec = load_json(a.spec)
    if not spec:
        print(json.dumps({"ok": False, "error": f"cannot read spec {a.spec}"})); sys.exit(2)
    rules = load_json(os.path.join(a.skill_root, "templates", "layout_rules.json"), {"margin": 40, "title_band_height": 80, "panel_header_height": 40, "panel_gap": 22, "panel_padding": 18, "font": {"title": 28, "subtitle": 15, "panel_title": 18, "label": 14, "relation": 12, "caption": 12, "note": 13, "headline": 16}})
    palette = load_json(os.path.join(a.skill_root, "templates", "palette_cvd.json"), {"colors": [{"id": "C1", "hex": "#0072B2"}], "stages": {s: "#52606d" for s in STAGE_ORDER}})
    pref = rules.get("fonts", ["Noto Sans CJK SC", "Noto Sans", "Source Han Sans SC", "WenQuanYi Micro Hei", "DejaVu Sans", "Arial"])
    fonts, font_report = discover_fonts(pref)

    b = Builder(spec, rules, palette, fonts)
    rects = b.build()

    # layout checks: element bounds inside panel body
    for p in spec["panels"]:
        if p["id"] not in rects:
            continue
        x, y, w, h = rects[p["id"]]
        body_bottom = y + h - rules["panel_padding"]
        body_right = x + w - rules["panel_padding"]
        for el in p.get("elements", []):
            ex, ey, ew, eh = el.get("x", 0), el.get("y", 0), el.get("w", 0), el.get("h", 0)
            ox, oy = x + rules["panel_padding"], y + rules["panel_header_height"] + 8
            if ox + ex + ew > body_right + 1 or oy + ey + eh > body_bottom + 1:
                b.check(f"bounds:{el['id']}", "warn", f"element extends beyond panel body ({ew}x{eh} at {ex},{ey})")

    # traceability checks
    unverified = [r["element_id"] for r in b.prov if r["evidence_status"] != "established"]
    b.check("traceability:elements_have_source_quote", "pass" if not unverified else "warn", f"{len(b.prov) - len(unverified)}/{len(b.prov)} elements carry a source quote" + (f"; missing: {unverified}" if unverified else ""))
    stages = [p.get("stage") for p in spec["panels"]]
    missing = [s for s in STAGE_ORDER if s not in stages]
    b.check("coverage:four_stages", "pass" if not missing else "warn", "all four stages present" if not missing else f"missing stages: {missing}")
    b.check("fonts:requested_stack_resolved", "pass" if any(r.get("exact_match") for r in font_report) else "warn", json.dumps(font_report, ensure_ascii=False))
    b.check("palette:cvd_safe", "pass" if palette.get("cvd_safe") else "warn", palette.get("note", ""))
    for w_ in b.warnings:
        b.check("layout:text_fit", "warn", w_)
    if not b.warnings:
        b.check("layout:text_fit", "pass", "all text fits without shrinking")

    case_id = spec.get("case_id") or os.path.splitext(os.path.basename(a.spec))[0]
    out_dir = os.path.join(a.out, case_id)
    os.makedirs(out_dir, exist_ok=True)
    svg_text = b.svg.render()
    exp = export(svg_text, out_dir, "graphical_abstract", a.dpi)
    if exp["png"]:
        px = inspect_png(os.path.join(out_dir, exp["png"]))
        b.check("export:png_size", "pass", f"{px[0]}x{px[1]} px at {a.dpi} dpi" if px else "png written")
    else:
        b.check("export:png", "fail", "; ".join(exp["errors"]) or "no renderer")
    b.check("export:pdf", "pass" if exp["pdf"] else "fail", exp["pdf"] or "; ".join(exp["errors"]))
    b.check("export:svg_editable", "pass", "text kept as <text>, panels/elements in <g id=...> groups, no rasterized layers")

    dump_json({"case_id": case_id, "font_stack": fonts, "font_report": font_report, "renderer": exp["renderer"], "dpi": a.dpi,
               "canvas_px": [b.svg.w, b.svg.h], "canvas_mm": [round(b.svg.w / 96 * 25.4), round(b.svg.h / 96 * 25.4)],
               "checks": b.checks, "summary": {s: sum(1 for c in b.checks if c["status"] == s) for s in ("pass", "warn", "fail")}},
              os.path.join(out_dir, "checks.json"))
    dump_json({"case_id": case_id, "elements": b.prov}, os.path.join(out_dir, "provenance.json"))

    # result.json: keep the original output_contract fields
    contract, case_meta = {}, {}
    if a.case_json and os.path.exists(a.case_json):
        cj = load_json(a.case_json) or {}
        contract = cj.get("output_contract") or cj.get("outputs") or {}
        case_meta = {k: cj.get(k) for k in ("case_id", "id", "title", "task", "instruction") if k in cj}
    notes = load_json(a.run_notes, {}) if a.run_notes else {}
    fails = sum(1 for c in b.checks if c["status"] == "fail")
    status = notes.get("status") or ("success" if fails == 0 and exp["png"] else "partial")
    result = {
        "case_id": case_id,
        "status": status,
        "status_reason": notes.get("status_reason") or ("all checks passed" if status == "success" else f"{fails} failed checks; see checks.json"),
        "outputs": {"editable_source": exp["svg"], "export_png": exp["png"], "export_pdf": exp["pdf"], "provenance": "provenance.json", "checks": "checks.json"},
        "export": {"renderer": exp["renderer"], "dpi": a.dpi, "canvas_px": [b.svg.w, b.svg.h], "canvas_mm": [round(b.svg.w / 96 * 25.4), round(b.svg.h / 96 * 25.4)], "font_stack": fonts, "color_mode": "RGB", "fonts_embedded_in": "pdf (cairo embeds)" if exp["pdf"] else None},
        "sources": [{"element_id": r["element_id"], "file": r["source_file"], "locator": r["locator"]} for r in b.prov if r.get("source_file")],
        "uncertainty": (notes.get("uncertainty") or []) + b.uncertainty,
        "change_log": notes.get("change_log") or [{"step": "build", "detail": f"rendered {len(b.prov)} elements from spec {os.path.basename(a.spec)}"}],
        "output_contract": contract,
        "case_meta": case_meta,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "tool": {"name": "ga_build.py", "version": "1.0.0", "sha256_spec": hashlib.sha256(open(a.spec, 'rb').read()).hexdigest()},
    }
    dump_json(result, os.path.join(out_dir, "result.json"))
    print(json.dumps({"ok": True, "case_id": case_id, "status": status, "out_dir": out_dir, "summary": {s: sum(1 for c in b.checks if c["status"] == s) for s in ("pass", "warn", "fail")}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
