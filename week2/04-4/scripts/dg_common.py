#!/usr/bin/env python3
"""dg_common.py — shared constants and helpers for the diagram skill.

The style tables here are the single source of truth for colours, line styles
and shapes.  The renderer AND the legend generator both read them, so the legend
can never disagree with the drawing.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

SCHEMA_VERSION = "1.0"
RENDERER_VERSION = "dg-render 1.0"

# ---------------------------------------------------------------- styles ----
# Edge kinds -> (colour, dash pattern, arrowhead).  Dash "None" = solid line.
EDGE_STYLES = {
    "material":   {"color": "#1f77b4", "dash": None,           "label_zh": "物料流",   "label_en": "material flow"},
    "energy":     {"color": "#d62728", "dash": "8,5",          "label_zh": "能量流",   "label_en": "energy flow"},
    "signal":     {"color": "#2ca02c", "dash": "2,4",          "label_zh": "信号",     "label_en": "signal"},
    "control":    {"color": "#9467bd", "dash": "10,4,2,4",     "label_zh": "控制",     "label_en": "control"},
    "sequence":   {"color": "#4d4d4d", "dash": None,           "label_zh": "步骤顺序", "label_en": "sequence"},
    "dependency": {"color": "#8c564b", "dash": "6,4",          "label_zh": "依赖",     "label_en": "dependency"},
    "data":       {"color": "#17becf", "dash": "4,3",          "label_zh": "数据",     "label_en": "data"},
}

# Node types -> (fill, stroke, default shape, legend label)
NODE_STYLES = {
    "unit":      {"fill": "#dbe9f6", "stroke": "#1f77b4", "shape": "rounded", "label_zh": "装置单元",   "label_en": "unit"},
    "material":  {"fill": "#e8f3e4", "stroke": "#2ca02c", "shape": "box",     "label_zh": "原料/物料", "label_en": "material"},
    "product":   {"fill": "#fff3cd", "stroke": "#b8860b", "shape": "box",     "label_zh": "产物",      "label_en": "product"},
    "waste":     {"fill": "#f3e3dc", "stroke": "#8c564b", "shape": "box",     "label_zh": "废料/排放", "label_en": "waste"},
    "step":      {"fill": "#eeeeee", "stroke": "#4d4d4d", "shape": "rounded", "label_zh": "步骤",      "label_en": "step"},
    "phase":     {"fill": "#fde9d9", "stroke": "#ff7f0e", "shape": "wide",    "label_zh": "阶段",      "label_en": "phase"},
    "milestone": {"fill": "#fff2b3", "stroke": "#b8860b", "shape": "diamond", "label_zh": "里程碑",   "label_en": "milestone"},
    "entity":    {"fill": "#ffffff", "stroke": "#333333", "shape": "rounded", "label_zh": "实体",      "label_en": "entity"},
    "junction":  {"fill": "#ffffff", "stroke": "#333333", "shape": "circle",  "label_zh": "汇合/三通", "label_en": "junction"},
    "record":    {"fill": "#f7f7f7", "stroke": "#555555", "shape": "document","label_zh": "记录/数据", "label_en": "record"},
}

# Default font stack.  export_figure.py resolves it against fontconfig before
# producing PDF/PNG so the embedded PDF names a font that exists on the host.
FONT_STACK = ("Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
              "PingFang SC", "Microsoft YaHei", "DejaVu Sans", "sans-serif")
FONT_FAMILY_CSS = ", ".join(f"'{f}'" if " " in f else f for f in FONT_STACK)
FONT_SIZE = 13  # default body font size (px) for node labels

PALETTE = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#17becf", "#e377c2"]

KINDS = ("apparatus", "process", "technical_route", "mechanism", "chart")
REQUIRED_IR_KEYS = ("schema_version", "kind", "nodes", "edges")


# ------------------------------------------------------------- utilities ----
def esc(text) -> str:
    """XML-escape text for use in element content and attributes."""
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def cjk(ch) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F")


def text_width(text: str, size: float) -> float:
    """Rough advance width: CJK glyphs are 1.0 em, most Latin glyphs ~0.58 em."""
    return sum((1.0 if cjk(c) else 0.58) for c in text) * size


def wrap_text(text: str, max_width: float, size: float, max_lines: int = 4):
    """Greedy wrap that works for Chinese (per character) and Latin (per word).

    Returns a list of lines.  Long words are hard-broken so nothing overflows.
    """
    text = str(text).strip()
    if not text:
        return [""]
    tokens = []
    buf = ""
    for ch in text:
        if cjk(ch) or ch in " ，。；：、（）()/-,;:":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        else:
            buf += ch
    if buf:
        tokens.append(buf)
    lines, cur = [], ""
    for tok in tokens:
        cand = cur + tok
        if text_width(cand, size) <= max_width or not cur:
            if text_width(tok, size) > max_width:          # hard-break a long token
                for ch in tok:
                    if text_width(cur + ch, size) > max_width and cur:
                        lines.append(cur)
                        cur = ""
                    cur += ch
            else:
                cur = cand
        else:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
    if cur.strip() or not lines:
        lines.append(cur.rstrip())
    if len(lines) > max_lines:                              # ellipsis, keep width
        lines = lines[:max_lines]
        last = lines[-1]
        while last and text_width(last + "…", size) > max_width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


def normalize_for_match(s: str) -> str:
    """Lower-case, strip all whitespace and unify dashes/quotes, so a quote
    survives PDF line breaks and hyphenation."""
    s = unicodedata.normalize("NFKC", str(s)).lower()
    s = s.replace("–", "-").replace("—", "-").replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", "", s)


def quote_found(quote: str, haystack: str) -> bool:
    q, h = normalize_for_match(quote), normalize_for_match(haystack)
    return bool(q) and q in h


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def source_str(src) -> str:
    if not src:
        return ""
    parts = [str(src.get("file", "")), str(src.get("locator", ""))]
    return " | ".join(p for p in parts if p)


def ir_summary(ir: dict) -> dict:
    """Compact statistics written to result.json and the SVG metadata."""
    from collections import Counter
    return {
        "kind": ir.get("kind"),
        "nodes": len(ir.get("nodes", [])),
        "edges": len(ir.get("edges", [])),
        "lanes": len(ir.get("lanes", [])),
        "groups": len(ir.get("groups", [])),
        "node_types": dict(Counter(n.get("type", "entity") for n in ir.get("nodes", []))),
        "edge_kinds": dict(Counter(e.get("kind", "sequence") for e in ir.get("edges", []))),
        "chart": bool(ir.get("chart")),
    }


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
