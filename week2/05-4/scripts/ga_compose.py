#!/usr/bin/env python3
"""ga_compose.py - compose a layered, editable graphical abstract from a blueprint + evidence claims.

  python3 ga_compose.py --blueprint B.json --claims C.jsonl --out OUT_DIR [--case-json /input/case.json] [--notes N.json]

Blueprint items reference claim ids; nothing is drawn without a claim. Positions are fractions of the
panel body (0..1), so the same blueprint re-flows when the canvas size changes. Text is measured with the
real font file (PIL + fc-match) and shrunk/wrapped to fit; every shrink is recorded.
Outputs under OUT_DIR/<case_id>/: graphical_abstract.svg/.png/.pdf, provenance.json, checks.json, result.json
"""
import argparse, datetime, hashlib, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def jload(p, d=None):
    if p and os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return d


def jdump(o, p):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2, sort_keys=True)


def load_claims(path):
    claims = {}
    with open(path, encoding="utf-8") as f:
        for ln, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            c = json.loads(line)
            c.setdefault("id", f"L{ln}")
            claims[c["id"]] = c
    return claims


# ----------------------------------------------------------------------------- fonts & metrics
class Fonts:
    """Resolve font files with fc-match and measure text with PIL. Falls back to an approximation."""

    def __init__(self, preferred, weights):
        self.report, self.files = [], {}
        fam = preferred[0]
        for fam in preferred:
            for wname, pats in weights.items():
                path = self._match(fam, pats)
                if path:
                    self.files[wname] = path
                    self.report.append({"family": fam, "weight": wname, "file": path})
                    break
            if "regular" in self.files:
                break
        self.family = fam
        self.exact = any(r["family"] == fam for r in self.report)
        try:
            from PIL import ImageFont  # noqa
            self.pil = True
        except Exception:
            self.pil = False
        self._cache = {}

    def _match(self, fam, pats):
        if not shutil.which("fc-match"):
            return None
        for pat in pats:
            try:
                out = subprocess.run(["fc-match", "-f", "%{file}\t%{family}\t%{style}", f"{fam}:style={pat}"],
                                     capture_output=True, text=True, timeout=10).stdout.strip()
            except Exception:
                continue
            parts = out.split("\t")
            if len(parts) == 3 and parts[0].endswith((".ttf", ".otf", ".ttc")) and parts[1].split(",")[0].strip().lower() == fam.lower():
                return parts[0]
        return None

    def width(self, text, size, bold=False):
        if self.pil:
            from PIL import ImageFont
            key = (bold, size)
            if key not in self._cache:
                path = self.files.get("bold" if bold else "bold") or next(iter(self.files.values()), None)
                self._cache[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
            try:
                return self._cache[key].getlength(text)
            except Exception:
                pass
        return sum((1.0 if _cjk(ch) else 0.32 if ch in "iljtfr.,:;'|! " else 0.6 if ch.isupper() else 0.52) for ch in text) * size

    def wrap(self, text, size, max_w, bold=False):
        tokens = re.findall(r"[A-Za-z0-9\-_%.]+|\s+|.", text)
        lines, cur = [], ""
        for t in tokens:
            cand = cur + t
            if not cur.strip() or self.width(cand.strip(), size, bold) <= max_w:
                cur = cand
            else:
                lines.append(cur.strip()); cur = t if t.strip() else ""
        if cur.strip():
            lines.append(cur.strip())
        return lines or [""]

    def fit(self, text, size, max_w, max_h, lh, min_size, bold=False):
        s = size
        while True:
            lines = self.wrap(text, s, max_w, bold)
            ok = all(self.width(l, s, bold) <= max_w for l in lines) and len(lines) * s * lh <= max_h
            if ok or s <= min_size:
                return s, lines, s < size
            s -= 1


def fmt_num(v):
    """Human-readable number: thousands separators for large integers, 3 significant digits otherwise."""
    if abs(v) >= 100 and float(v).is_integer():
        return f"{int(v):,}"
    if abs(v) >= 100:
        return f"{v:.0f}"
    return f"{v:.3g}"


def _cjk(ch):
    o = ord(ch)
    return 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF or 0x3000 <= o <= 0x303F


# ----------------------------------------------------------------------------- svg
def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


DEFS = """
<marker id="head-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="context-stroke"/></marker>
<marker id="head-open" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto-start-reverse"><path d="M1,1 L9,5 L1,9" fill="none" stroke="context-stroke" stroke-width="1.6" stroke-linecap="round"/></marker>
<marker id="head-inhibit" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><rect x="7" y="0" width="3" height="10" fill="context-stroke"/></marker>
<marker id="head-diamond" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,5 L5,0 L10,5 L5,10 z" fill="context-stroke"/></marker>
"""


class Canvas:
    """SVG writer that also records flat drawing primitives (for the optional PPTX export)."""

    def __init__(self, w, h, family):
        self.w, self.h, self.family, self.p = w, h, family, []
        self.prims, self.stack = [], []

    def add(self, s):
        self.p.append(s)

    def prim(self, kind, **kw):
        kw["kind"] = kind
        kw["panel"] = next((g for g in self.stack if g.startswith("panel_")), None)
        self.prims.append(kw)

    def g(self, gid, **attrs):
        a = " ".join(f'data-{k.replace("_", "-")}="{esc(v)}"' for k, v in attrs.items() if v is not None)
        self.add(f'<g id="{gid}"{(" " + a) if a else ""}>')
        self.stack.append(gid)

    def end(self):
        self.add("</g>")
        if self.stack:
            self.stack.pop()

    def text(self, x, y, s, size, fill, bold=False, anchor="start", cls=None, italic=False):
        cl = f' class="{cls}"' if cls else ""
        fw = ' font-weight="bold"' if bold else ""
        fs = ' font-style="italic"' if italic else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"{fw}{fs}{cl} xml:space="preserve">{esc(s)}</text>')
        self.prim("text", x=x, y=y, text=s, size=size, fill=fill, bold=bold, anchor=anchor)

    def block(self, x, y, lines, size, fill, lh, bold=False, anchor="start", cls=None):
        for i, ln in enumerate(lines):
            self.text(x, y + i * size * lh, ln, size, fill, bold, anchor, cls)

    def rect(self, x, y, w, h, fill, stroke="none", sw=1, rx=0, cls=None, dash=None, op=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' opacity="{op}"' if op is not None else ""
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" rx="{rx}"{d}{o} class="{cls or ""}"/>')
        self.prim("rect", x=x, y=y, w=w, h=h, fill=fill, stroke=stroke, sw=sw, rx=rx, op=op)

    def ell(self, cx, cy, rx, ry, fill, stroke="none", sw=1, cls=None, op=None):
        o = f' opacity="{op}"' if op is not None else ""
        self.add(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{o} class="{cls or ""}"/>')
        self.prim("ellipse", cx=cx, cy=cy, rx=rx, ry=ry, fill=fill, stroke=stroke, sw=sw, op=op)

    def path(self, d, stroke, sw, head=None, dash=None, cls=None):
        m = f' marker-end="url(#head-{head})"' if head else ""
        dd = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"{m}{dd} class="{cls or ""}"/>')
        if head or cls == "arrow":
            pts = [(float(a), float(b)) for a, b in re.findall(r"(-?[\d.]+),(-?[\d.]+)", d)]
            if len(pts) >= 2:
                self.prim("line", pts=pts, stroke=stroke, sw=sw, head=head, dash=dash)

    def poly(self, pts, fill, stroke, sw, cls=None):
        self.add(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" class="{cls or ""}"/>')
        self.prim("poly", pts=pts, fill=fill, stroke=stroke, sw=sw)

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" '
                f'font-family="{esc(self.family)}">\n<defs>{DEFS}</defs>\n' + "\n".join(self.p) + "\n</svg>\n")


# ----------------------------------------------------------------------------- composer
class Composer:
    def __init__(self, bp, claims, style, fonts, notes):
        self.bp, self.claims, self.st, self.f, self.notes = bp, claims, style, fonts, notes or {}
        self.cv = style["canvas"]; self.ts = style["type_scale"]; self.col = style["colours"]
        self.lang = bp.get("figure", {}).get("language", "zh")
        self.labels = style["stage_labels"]["zh" if self.lang.startswith("zh") else "en"]
        self.checks, self.prov, self.unc, self.used = [], [], list(self.notes.get("uncertainty", [])), set()
        self.boxes, self.series_used, self.legend_series = [], {}, {}
        W, H = int(bp.get("figure", {}).get("width", self.cv["width"])), int(bp.get("figure", {}).get("height", self.cv["height"]))
        self.c = Canvas(W, H, fonts.family)

    def check(self, name, status, detail=""):
        self.checks.append({"check": name, "status": status, "detail": detail})

    def colour(self, ref, default):
        if not ref:
            return default
        if ref in self.col["series"]:
            return self.col["series"][ref]
        if ref in self.col["neutral"]:
            return self.col["neutral"][ref]
        return ref if re.match(r"^#[0-9a-fA-F]{6}$", ref) else default

    def claim(self, cid, ctx):
        c = self.claims.get(cid)
        if not c:
            self.check(f"claim:{ctx}", "fail", f"unknown claim id {cid}")
            return None
        self.used.add(cid)
        return c

    def text_of(self, item, c, key="text"):
        if item.get("text"):
            return item["text"]
        if c:
            return c.get("text") or c.get("label") or ""
        return ""

    # ------------------------------------------------------------------ build
    def build(self):
        cv, c, ts, f = self.cv, self.c, self.ts, self.f
        m = cv["margin"]
        c.rect(0, 0, c.w, c.h, self.col["neutral"]["bg"], cls="background")
        fig = self.bp.get("figure", {})
        # title band
        c.g("layer_title")
        title = fig.get("title", {})
        tc = self.claim(title["claim"], "figure.title") if isinstance(title, dict) and title.get("claim") else None
        ttext = title.get("text") if isinstance(title, dict) else title
        ttext = ttext or (tc or {}).get("text", "")
        size, lines, shrunk = f.fit(ttext, ts["title"], c.w - 2 * m - 420, cv["title_band"] * 0.55, ts["line_height"], ts["min"], True)
        c.block(m, m * 0.55 + size, lines, size, self.col["neutral"]["border"], ts["line_height"], True, cls="ga-title")
        if shrunk:
            self.check("layout:title_fit", "warn", f"title shrunk to {size}px")
        sub = fig.get("subtitle", "")
        if isinstance(sub, dict):
            sub = sub.get("text") or (self.claims.get(sub.get("claim"), {}).get("text"))
        if sub:
            c.text(m, m * 0.55 + size * len(lines) * ts["line_height"] + ts["subtitle"] * 0.9, sub, ts["subtitle"], self.col["neutral"]["muted"], cls="ga-subtitle")
        x = c.w - m
        for st in reversed(self.st["stages"]):
            lab = self.labels[st]; wch = f.width(lab, 13, True) + 22
            c.rect(x - wch, m * 0.55 + 2, wch, 24, self.col["stages"][st], rx=12, cls="stage-chip", op=0.15)
            c.text(x - wch / 2, m * 0.55 + 19, lab, 13, self.col["stages"][st], True, "middle", "stage-chip")
            x -= wch + 8
        c.end()
        # footer
        c.g("layer_footer")
        foot = fig.get("footer") or "Source-bound graphical abstract · element → claim → quote in provenance.json"
        c.text(m, c.h - m * 0.55, foot, 11, self.col["neutral"]["muted"], cls="ga-footer")
        c.text(c.w - m, c.h - m * 0.55, f"{c.w}×{c.h} px · {c.w / 96 * 25.4:.0f}×{c.h / 96 * 25.4:.0f} mm", 11, self.col["neutral"]["muted"], anchor="end", cls="ga-footer")
        c.end()
        # panels
        rects = self.panel_rects()
        c.g("layer_panels")
        for p in self.bp.get("panels", []):
            if p["id"] not in rects:
                self.check(f"panel:{p['id']}:slot", "fail", "no slot"); continue
            self.panel(p, rects[p["id"]])
        c.end()
        # hidden provenance layer: the editable file carries its own evidence list
        c.add('<g id="layer_sources" display="none">')
        for cid in sorted(self.used):
            cl = self.claims.get(cid, {})
            c.add("<desc>" + esc(json.dumps({"claim": cid, "kind": cl.get("kind"), "file": cl.get("file"), "locator": cl.get("locator"), "quote": cl.get("quote")}, ensure_ascii=False)) + "</desc>")
        c.add("</g>")
        return rects

    def panel_rects(self):
        cv, c = self.cv, self.c
        cols, rows = (int(v) for v in self.bp.get("layout", "2x2").lower().split("x"))
        top = cv["title_band"] + cv["margin"] * 0.4
        aw, ah = c.w - 2 * cv["margin"], c.h - top - cv["footer_band"] - cv["margin"] * 0.8
        pw, ph = (aw - cv["panel_gap"] * (cols - 1)) / cols, (ah - cv["panel_gap"] * (rows - 1)) / rows
        rects, free = {}, [(r, k) for r in range(rows) for k in range(cols)]
        for p in self.bp.get("panels", []):
            slot = p.get("slot")
            if slot and tuple(slot) in free:
                free.remove(tuple(slot))
            elif slot:
                self.check(f"panel:{p['id']}:slot", "warn", f"slot {slot} taken; auto-assigned")
                slot = None
            if not slot:
                slot = free.pop(0) if free else (0, 0)
            sp = p.get("span", [1, 1])
            r, k = slot
            rects[p["id"]] = (cv["margin"] + k * (pw + cv["panel_gap"]), top + r * (ph + cv["panel_gap"]),
                              pw * sp[0] + cv["panel_gap"] * (sp[0] - 1), ph * sp[1] + cv["panel_gap"] * (sp[1] - 1))
        return rects

    def panel(self, p, rect):
        cv, c, ts, f = self.cv, self.c, self.ts, self.f
        x, y, w, h = rect
        st = p.get("stage", "problem")
        stc = self.col["stages"].get(st, self.col["neutral"]["muted"])
        c.g(f"panel_{p['id']}", stage=st)
        c.rect(x, y, w, h, "#FFFFFF", self.col["neutral"]["rule"], 1.2, 10, "panel-bg")
        c.rect(x, y, 6, h, stc, rx=3, cls="stage-bar")
        t = p.get("title", {})
        tc = self.claim(t["claim"], f"panel:{p['id']}:title") if isinstance(t, dict) and t.get("claim") else None
        ttext = (t.get("text") if isinstance(t, dict) else t) or (tc or {}).get("text") or self.labels[st]
        size, lines, shrunk = f.fit(ttext, ts["panel_title"], w - 170, cv["panel_header"], ts["line_height"], ts["min"], True)
        c.text(x + 18, y + cv["panel_header"] * 0.68, lines[0], size, self.col["neutral"]["border"], True, cls="panel-title")
        c.text(x + w - 14, y + cv["panel_header"] * 0.68, f"{self.st['stages'].index(st) + 1} · {self.labels[st]}", 12, stc, True, "end", "panel-stage")
        c.path(f"M{x + 12:.1f},{y + cv['panel_header']:.1f} L{x + w - 12:.1f},{y + cv['panel_header']:.1f}", self.col["neutral"]["rule"], 1, cls="panel-rule")
        bx, by = x + cv["panel_pad"], y + cv["panel_header"] + 6
        bw, bh = w - 2 * cv["panel_pad"], h - cv["panel_header"] - cv["panel_pad"] - 6
        c.g(f"panel_{p['id']}_body")
        boxes = {}
        for it in p.get("items", []):
            try:
                self.item(it, bx, by, bw, bh, boxes, p)
            except Exception as e:
                self.check(f"item:{it.get('id', it.get('item'))}", "fail", f"{type(e).__name__}: {e}")
        c.end(); c.end()

    def at(self, it, bx, by, bw, bh):
        a = it.get("at", [0, 0, 1, 1])
        return bx + a[0] * bw, by + a[1] * bh, a[2] * bw, a[3] * bh

    def item(self, it, bx, by, bw, bh, boxes, p):
        c, ts, f = self.c, self.ts, self.f
        kind = it["item"]
        cid = it.get("claim")
        cl = self.claim(cid, f"{p['id']}/{it.get('id', kind)}") if cid else None
        if kind in ("entity", "arrow", "chart", "text", "legend") and not cid and kind != "legend":
            self.check(f"item:{it.get('id', kind)}:claim", "fail", "item without claim reference")
        gid = f"item_{it.get('id') or kind + '_' + str(cid)}"
        x, y, w, h = self.at(it, bx, by, bw, bh)
        c.g(gid, claim=cid, kind=kind)
        if cl is not None:
            c.add("<desc>" + esc(json.dumps({"claim": cid, "file": cl.get("file"), "locator": cl.get("locator"), "quote": (cl.get("quote") or "")[:300], "confidence": cl.get("confidence", "established")}, ensure_ascii=False)) + "</desc>")
        if kind == "chart":
            for b in it.get("bars", []):
                self.series_used.setdefault(p["id"], set()).add(b.get("series", "S1"))
        if kind == "legend":
            self.legend_series[p["id"]] = {e.get("series") for e in it.get("entries", [])}
        if kind == "text":
            role = it.get("role", "note")
            size0 = it.get("size", ts.get({"headline": "headline", "note": "note", "label": "label"}.get(role, "note")))
            text = self.text_of(it, cl)
            size, lines, shrunk = f.fit(text, size0, w, h, ts["line_height"], ts["min"], role == "headline")
            c.block(x, y + size, lines, size, self.colour(it.get("fill"), self.col["neutral"]["border"]), ts["line_height"], role == "headline", cls=f"text-{role}")
            self.boxes.append({"item": gid, "x": x, "y": y, "w": min(w, max(f.width(l, size, role == "headline") for l in lines) if lines else 0), "h": len(lines) * size * ts["line_height"]})
            if shrunk:
                self.check(f"layout:{gid}:fit", "warn", f"shrunk to {size}px")
            self.prov.append({"item": gid, "panel": p["id"], "kind": kind, "claim": cid, "text": text[:120], "source": self.src(cl)})
        elif kind == "entity":
            fill = self.colour(it.get("fill"), self.col["neutral"]["fill"]); stroke = self.colour(it.get("stroke"), self.col["neutral"]["border"])
            shape = it.get("shape", "box"); rx, ry = w / 2, h / 2
            if shape == "box":
                c.rect(x, y, w, h, fill, stroke, 1.4, 8, "entity")
            elif shape in ("cell", "circle", "sample"):
                c.ell(x + rx, y + ry, rx, ry, fill, stroke, 1.4, "entity")
                if shape == "cell":
                    c.ell(x + rx - w * 0.08, y + ry, w * 0.16, h * 0.2, stroke, op=0.35, cls="nucleus")
                if shape == "sample":
                    c.ell(x + rx, y + ry, w * 0.18, h * 0.18, stroke, op=0.5, cls="core")
            elif shape == "material":
                c.poly([(x + w * k, y + h * v) for k, v in [(0.25, 0), (0.75, 0), (1, .5), (.75, 1), (.25, 1), (0, .5)]], fill, stroke, 1.4, "entity")
            elif shape == "tissue":
                c.poly([(x + w * k, y + h * v) for k, v in [(.5, 0), (.9, .2), (1, .6), (.8, 1), (.3, .95), (0, .6), (.1, .2)]], fill, stroke, 1.4, "entity")
            elif shape == "device":
                c.rect(x, y, w, h, fill, stroke, 1.4, 4, "entity"); c.rect(x + w * .12, y + h * .78, w * .76, h * .12, stroke, "none", 0, cls="inner", op=0.25)
            label = it.get("label") or (cl or {}).get("text", "")
            size, lines, shrunk = f.fit(label, ts["label"], w - 12, h - 8, 1.2, ts["min"])
            outside = shape in ("cell", "circle", "sample") and len(lines) * size * 1.2 > h - 10
            ty = y + h + size + 2 if outside else y + h / 2 - len(lines) * size * 1.2 / 2 + size * 0.95
            c.block(x + w / 2, ty, lines, size, self.col["neutral"]["border"], 1.2, anchor="middle", cls="entity-label")
            if shrunk:
                self.check(f"layout:{gid}:fit", "warn", f"label shrunk to {size}px")
            boxes[it["id"]] = {"x": x, "y": y, "w": w, "h": h}
            self.boxes.append({"item": gid, "x": x, "y": y, "w": w, "h": h})
            self.prov.append({"item": gid, "panel": p["id"], "kind": kind, "claim": cid, "text": label, "source": self.src(cl)})
        elif kind == "arrow":
            a, b = boxes.get(it["from"]), boxes.get(it["to"])
            if not a or not b:
                raise RuntimeError(f"endpoint {it['from'] if not a else it['to']} not drawn before arrow")
            head = self.st["arrow_heads"].get(it.get("head", "activate"), "arrow")
            dashed = it.get("dashed") or (cl or {}).get("confidence") == "inferred"
            via = [(bx + vx * bw, by + vy * bh) for vx, vy in it.get("via", [])]
            acx, acy, bcx, bcy = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2, b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
            if via:
                fx, fy = via[0][0] - acx, via[0][1] - acy; lx, ly = via[-1][0] - bcx, via[-1][1] - bcy
                s = (acx, a["y"] + a["h"]) if abs(fy) >= abs(fx) and fy > 0 else (acx, a["y"]) if abs(fy) >= abs(fx) else (a["x"] + a["w"] if fx > 0 else a["x"], acy)
                e = (bcx, b["y"] + b["h"]) if abs(ly) >= abs(lx) and ly > 0 else (bcx, b["y"]) if abs(ly) >= abs(lx) else (b["x"] + b["w"] if lx > 0 else b["x"], bcy)
                pts = [s] + via + [e]
            else:
                dx, dy = bcx - acx, bcy - acy
                if abs(dx) >= abs(dy):
                    s = (a["x"] + a["w"] if dx > 0 else a["x"], acy); e = (b["x"] if dx > 0 else b["x"] + b["w"], bcy)
                else:
                    s = (acx, a["y"] + a["h"] if dy > 0 else a["y"]); e = (bcx, b["y"] if dy > 0 else b["y"] + b["h"])
                pts = [s, e]
            col = self.colour(it.get("stroke"), self.col["neutral"]["border"])
            c.path("M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts), col, float(it.get("width", 1.8)), head, "6 5" if dashed else None, "arrow")
            if it.get("bidirectional"):
                c.path("M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts), col, float(it.get("width", 1.8)), "arrow", "6 5" if dashed else None, "arrow")
            lab = it.get("label") or ""
            if not lab and cl and len(cl.get("text", "")) <= 24:
                lab = cl["text"]
            if lab:
                mid = pts[len(pts) // 2] if len(pts) > 2 else ((pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2)
                lw = f.width(lab, ts["arrow"]) + 10
                c.rect(mid[0] - lw / 2, mid[1] - ts["arrow"] * 0.95, lw, ts["arrow"] * 1.25, "#fff", rx=4, cls="arrow-label-bg", op=0.92)
                c.text(mid[0], mid[1], lab, ts["arrow"], col, anchor="middle", cls="arrow-label")
            self.prov.append({"item": gid, "panel": p["id"], "kind": kind, "claim": cid, "from": it["from"], "to": it["to"], "head": head, "dashed": bool(dashed), "text": lab, "source": self.src(cl)})
        elif kind == "chart":
            self.chart(it, x, y, w, h, p, gid)
        elif kind == "legend":
            lx = x
            for en in it.get("entries", []):
                c.rect(lx, y, 11, 11, self.colour(en.get("series"), "#777"), self.col["neutral"]["border"], 0.6, cls="legend-swatch")
                c.text(lx + 15, y + 10, en["label"], ts["axis"], self.col["neutral"]["border"], cls="legend-label")
                lx += f.width(en["label"], ts["axis"]) + 36
        c.end()

    def chart(self, it, x, y, w, h, p, gid):
        c, ts, f = self.c, self.ts, self.f
        bars = it.get("bars", [])
        vals = []
        for b in bars:
            bc = self.claim(b["claim"], f"{gid}/bar")
            if bc is None:
                continue
            v = b.get("value", bc.get("value"))
            if v is None:
                self.check(f"{gid}:{b['claim']}:value", "fail", "bar has no numeric value in blueprint or claim"); continue
            vals.append((b, bc, float(v)))
        if not vals:
            self.check(f"{gid}:bars", "fail", "no drawable bars"); return
        pl, pb, pt = 48, 40, 24
        pw, ph = w - pl - 10, h - pb - pt
        vmax = max(abs(v) for _, _, v in vals) or 1.0
        base = y + pt + ph
        c.path(f"M{x + pl:.1f},{y + pt:.1f} L{x + pl:.1f},{base:.1f} L{x + pl + pw:.1f},{base:.1f}", self.col["neutral"]["muted"], 1, cls="axis")
        for i in range(5):
            yy = base - ph * i / 4
            c.path(f"M{x + pl - 4:.1f},{yy:.1f} L{x + pl:.1f},{yy:.1f}", self.col["neutral"]["muted"], 1, cls="tick")
            c.text(x + pl - 6, yy + 4, fmt_num(vmax * i / 4), ts["axis"], self.col["neutral"]["muted"], anchor="end", cls="tick-label")
        unit = it.get("unit") or (vals[0][1].get("unit") or "")
        if unit:
            us = ts["axis"]
            while f.width(unit, us) > pw and us > 8:
                us -= 1
            c.text(x + pl, y + pt - 8, unit, us, self.col["neutral"]["muted"], cls="axis-unit")
        n = len(vals); slot = pw / n; bw_ = min(slot * 0.56, 70)
        for i, (b, bc, v) in enumerate(vals):
            x0 = x + pl + slot * i + (slot - bw_) / 2
            bh_ = ph * abs(v) / vmax
            col = self.colour(b.get("series"), self.col["series"]["S1"])
            c.g(f"{gid}_bar{i}", claim=b["claim"])
            c.rect(x0, base - bh_, bw_, bh_, col, self.col["neutral"]["border"], 0.6, 2, "bar")
            c.text(x0 + bw_ / 2, base - bh_ - 4, fmt_num(v), ts["axis"], self.col["neutral"]["border"], anchor="middle", cls="value-label")
            c.text(x0 + bw_ / 2, base + 16, b.get("label") or bc.get("label", ""), 11, self.col["neutral"]["border"], anchor="middle", cls="bar-label")
            c.end()
            self.prov.append({"item": f"{gid}_bar{i}", "panel": p["id"], "kind": "value", "claim": b["claim"], "value": v, "unit": unit, "text": bc.get("text", ""), "source": self.src(bc)})
        if it.get("caption"):
            c.text(x + pl, y + h + 4, it["caption"], ts["axis"], self.col["neutral"]["muted"], cls="chart-caption")

    def src(self, cl):
        if not cl:
            return None
        return {"file": cl.get("file"), "locator": cl.get("locator"), "quote": cl.get("quote"), "confidence": cl.get("confidence", "established")}

    # ------------------------------------------------------------------ finish
    def finish(self, out_dir, case_json, dpi):
        svg = self.c.svg()
        with open(os.path.join(out_dir, "graphical_abstract.svg"), "w", encoding="utf-8") as fh:
            fh.write(svg)
        exp = {"renderer": None, "png": None, "pdf": None, "errors": []}
        try:
            import cairosvg
            cairosvg.svg2png(bytestring=svg.encode(), write_to=os.path.join(out_dir, "graphical_abstract.png"), scale=dpi / 96)
            cairosvg.svg2pdf(bytestring=svg.encode(), write_to=os.path.join(out_dir, "graphical_abstract.pdf"))
            exp.update(renderer=f"cairosvg {cairosvg.__version__}", png="graphical_abstract.png", pdf="graphical_abstract.pdf")
        except Exception as e:
            exp["errors"].append(f"cairosvg: {type(e).__name__}: {e}")
            if shutil.which("rsvg-convert"):
                try:
                    subprocess.run(["rsvg-convert", "-d", str(dpi), "-p", str(dpi), "-o", os.path.join(out_dir, "graphical_abstract.png"), os.path.join(out_dir, "graphical_abstract.svg")], check=True, timeout=120)
                    subprocess.run(["rsvg-convert", "-f", "pdf", "-o", os.path.join(out_dir, "graphical_abstract.pdf"), os.path.join(out_dir, "graphical_abstract.svg")], check=True, timeout=120)
                    exp.update(renderer="rsvg-convert", png="graphical_abstract.png", pdf="graphical_abstract.pdf")
                except Exception as e2:
                    exp["errors"].append(f"rsvg-convert: {e2}")
        self.check("export:png", "pass" if exp["png"] else "fail", exp["png"] or "; ".join(exp["errors"]))
        self.check("export:pdf", "pass" if exp["pdf"] else "fail", exp["pdf"] or "; ".join(exp["errors"]))
        self.check("export:svg_editable", "pass", "text as <text>; panels/items in <g id> with data-claim")
        groups = re.findall(r'<g id="item_[^>]*>', svg)
        no_claim = [m for m in groups if 'data-claim="' not in m and 'data-kind="legend"' not in m]
        self.check("traceability:items_have_claim", "pass" if not no_claim else "fail", f"{len(groups)} item groups; {len(no_claim)} drawable items without claim")
        self.check("fonts:resolved", "pass" if self.f.exact else "warn", json.dumps(self.f.report, ensure_ascii=False))
        self.check("fonts:metrics", "pass" if self.f.pil else "warn", "PIL real font metrics" if self.f.pil else "PIL missing; approximate widths")
        stages = {p.get("stage") for p in self.bp.get("panels", [])}
        miss = [s for s in self.st["stages"] if s not in stages]
        self.check("coverage:stages", "pass" if not miss else "warn", "four stages present" if not miss else f"missing {miss}")
        # legend must cover every series used in the same panel; one colour per series
        for pid, used_s in self.series_used.items():
            leg = self.legend_series.get(pid, set())
            missing = sorted(s for s in used_s if s not in leg)
            self.check(f"encoding:legend_covers_series:{pid}", "pass" if not missing else "fail", "all chart series in legend" if not missing else f"series without legend: {missing}")
        # overlapping text/entity boxes
        overlaps = []
        for i in range(len(self.boxes)):
            for j in range(i + 1, len(self.boxes)):
                a, b = self.boxes[i], self.boxes[j]
                ox, oy = max(0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])), max(0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
                if ox * oy > 0.15 * min(a["w"] * a["h"], b["w"] * b["h"]):
                    overlaps.append(f"{a['item']}×{b['item']}")
        self.check("layout:overlap", "pass" if not overlaps else "warn", "no overlapping text/entity boxes" if not overlaps else "; ".join(overlaps[:6]))
        # PNG ink ratio (detects blank or fully flooded renders)
        if exp["png"]:
            try:
                from PIL import Image
                im = Image.open(os.path.join(out_dir, exp["png"])).convert("L"); im.thumbnail((600, 600))
                px = im.tobytes(); ink = sum(1 for v in px if v < 235) / max(1, len(px))
                self.check("export:png_ink", "pass" if 0.02 <= ink <= 0.8 else "warn", f"non-white pixel share {ink:.1%}")
            except Exception as e:
                self.check("export:png_ink", "warn", f"could not measure: {e}")
        # optional editable PPTX companion
        pptx_path = os.path.join(out_dir, "graphical_abstract.pptx")
        try:
            sys.path.insert(0, HERE); import ga_pptx  # noqa
            ga_pptx.export(self.c, pptx_path, self.lang)
            exp["pptx"] = "graphical_abstract.pptx"
            self.check("export:pptx", "pass", "editable PowerPoint companion written (shapes + text boxes, grouped by panel)")
        except ImportError:
            self.check("export:pptx", "warn", "python-pptx not installed; pip install python-pptx to enable the PPTX companion")
        except Exception as e:
            self.check("export:pptx", "warn", f"{type(e).__name__}: {e}")
        unused = [cid for cid in self.claims if cid not in self.used]
        if unused:
            self.unc.append(f"claims not drawn: {unused}")
        summary = {s: sum(1 for k in self.checks if k["status"] == s) for s in ("pass", "warn", "fail")}
        cj = jload(case_json, {}) or {}
        contract = cj.get("output_contract") or cj.get("outputs") or {}
        case_id = self.bp.get("case_id") or cj.get("case_id") or cj.get("id")
        fails = summary["fail"]
        status = self.notes.get("status") or ("success" if fails == 0 and exp["png"] else "partial")
        jdump({"case_id": case_id, "summary": summary, "checks": self.checks, "fonts": self.f.report, "renderer": exp["renderer"], "dpi": dpi}, os.path.join(out_dir, "checks.json"))
        jdump({"case_id": case_id, "items": self.prov}, os.path.join(out_dir, "provenance.json"))
        result = {"case_id": case_id, "status": status, "status_reason": self.notes.get("status_reason") or ("all checks passed" if status == "success" else f"{fails} failed checks; see checks.json"),
                  "outputs": {"editable_source": "graphical_abstract.svg", "png": exp["png"], "pdf": exp["pdf"], "pptx": exp.get("pptx"), "provenance": "provenance.json", "checks": "checks.json"},
                  "export": {"renderer": exp["renderer"], "dpi": dpi, "canvas_px": [self.c.w, self.c.h], "canvas_mm": [round(self.c.w / 96 * 25.4), round(self.c.h / 96 * 25.4)], "font_family": self.f.family, "font_files": self.f.files, "colour_mode": "RGB"},
                  "sources": [{"item": r["item"], "file": (r.get("source") or {}).get("file"), "locator": (r.get("source") or {}).get("locator")} for r in self.prov if r.get("source")],
                  "uncertainty": self.unc, "change_log": self.notes.get("change_log") or [{"step": "compose", "detail": f"{len(self.prov)} items from {len(self.used)} claims"}],
                  "output_contract": contract, "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                  "tool": {"name": "ga_compose.py", "version": "1.1.0", "blueprint_sha256": hashlib.sha256(open(self.bp_path, 'rb').read()).hexdigest()}}
        jdump(result, os.path.join(out_dir, "result.json"))
        return status, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blueprint", required=True); ap.add_argument("--claims", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--case-json", default=None); ap.add_argument("--notes", default=None); ap.add_argument("--dpi", type=int, default=None)
    a = ap.parse_args()
    bp = jload(a.blueprint); claims = load_claims(a.claims)
    style = jload(os.path.join(ROOT, "templates", "style.json"))
    fonts = Fonts(style["fonts"]["preferred"], style["fonts"]["weights"])
    comp = Composer(bp, claims, style, fonts, jload(a.notes, {}) or {})
    comp.bp_path = a.blueprint
    comp.build()
    case_id = bp.get("case_id") or "case"
    out = os.path.join(a.out, case_id); os.makedirs(out, exist_ok=True)
    status, summary = comp.finish(out, a.case_json, a.dpi or style["export"]["dpi"])
    print(json.dumps({"ok": True, "case_id": case_id, "status": status, "out_dir": out, "summary": summary}, ensure_ascii=False))


if __name__ == "__main__":
    main()
