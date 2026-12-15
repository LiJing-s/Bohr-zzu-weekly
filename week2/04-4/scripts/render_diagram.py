#!/usr/bin/env python3
"""render_diagram.py — turn a diagram IR (JSON) into a layered, editable SVG.

Usage:
  python3 render_diagram.py --ir work/ir.json --out output/figure.svg \
      [--layout-out work/layout.json] [--canvas 1600x1000] [--font-size 13]

Design rules (see ../references/figure_spec.md):
  * Every node/edge/lane/group is a <g> with id, data-id, data-source and
    data-kind, so a reviewer can trace any drawn element back to the IR.
  * Layers: canvas, lanes, groups, edges, nodes, legend, title.  Text is real
    <text>; nothing is rasterised, so the file stays editable.
  * Legend entries are generated from the SAME style tables used for drawing.
  * The complete IR is embedded in <metadata id="ir-embedded"> so the figure
    can be re-rendered byte-identically from the SVG alone.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dg_common import (EDGE_STYLES, FONT_FAMILY_CSS, FONT_SIZE, NODE_STYLES, PALETTE,  # noqa: E402
                       RENDERER_VERSION, SCHEMA_VERSION, esc, ir_summary, text_width, wrap_text)

NODE_MIN_W, NODE_MIN_H = 96, 44
PAD_X, PAD_Y = 12, 8
LINE_H = 1.25
PARAM_SIZE = 11
MARGIN = 40
TITLE_SIZE, SUB_SIZE = 20, 12
COL_GAP, ROW_GAP = 70, 34
LANE_HEADER_W = 120
BADGE_R = 9


# ------------------------------------------------------------------ nodes ---
class Node:
    def __init__(self, spec: dict, fs: float):
        self.spec = spec
        self.id = spec["id"]
        self.type = spec.get("type", "entity")
        style = NODE_STYLES.get(self.type, NODE_STYLES["entity"])
        self.fill = spec.get("fill", style["fill"])
        self.stroke = spec.get("stroke", style["stroke"])
        self.shape = spec.get("shape", style["shape"])
        self.label = str(spec.get("label", self.id))
        self.fs = fs if not spec.get("font_size") else float(spec["font_size"])
        maxw = float(spec.get("max_label_width", 220))
        self.lines = wrap_text(self.label, maxw, self.fs, max_lines=int(spec.get("max_lines", 4)))
        params = spec.get("params") or {}
        self.plines = [f"{k}: {v}" for k, v in params.items()] if isinstance(params, dict) else [str(params)]
        self.lane = spec.get("lane")
        self.order = spec.get("order")
        self.source = spec.get("source")
        self.uncertain = bool(spec.get("uncertain"))
        self.group = spec.get("group")
        tw = max(text_width(l, self.fs) for l in self.lines) if self.lines else 0
        pw = max((text_width(l, PARAM_SIZE) for l in self.plines), default=0)
        w = max(tw, pw) + 2 * PAD_X
        h = (2 * PAD_Y + len(self.lines) * self.fs * LINE_H
             + (0.5 * PARAM_SIZE + len(self.plines) * PARAM_SIZE * LINE_H if self.plines else 0) + 2)
        if self.order is not None:
            w += BADGE_R  # room for the order badge
        if self.shape == "diamond":
            w, h = w * 1.9, h * 2.1
        if self.shape == "circle":
            w = max(tw + 2 * PAD_X, 36)
            h = 28 + 6 + len(self.lines) * self.fs * LINE_H + PAD_Y
        if self.shape == "wide":
            w = max(w, 200)
        if spec.get("size"):
            w, h = float(spec["size"][0]), float(spec["size"][1])
        self.w = max(NODE_MIN_W, math.ceil(w))
        self.h = max(NODE_MIN_H, math.ceil(h))
        self.x = self.y = 0.0

    # anchor points ---------------------------------------------------------
    @property
    def cx(self): return self.x + self.w / 2
    @property
    def cy(self): return self.y + self.h / 2
    def port(self, side):
        if self.shape == "circle" and side in ("left", "right"):
            return (self.x, self.y + 14) if side == "left" else (self.x + self.w, self.y + 14)
        return {"left": (self.x, self.cy), "right": (self.x + self.w, self.cy),
                "top": (self.cx, self.y), "bottom": (self.cx, self.y + self.h)}[side]


# ------------------------------------------------------------------ layout --
def _forward_edges(edges):
    return [e for e in edges if e.get("direction", "forward") != "back"]


def _tarjan_scc(ids, succ):
    """Iterative Tarjan; returns a list of SCCs (lists of node ids)."""
    index, low, on_stack, stack, sccs = {}, {}, set(), [], []
    counter = [0]
    for root in ids:
        if root in index:
            continue
        work = [(root, iter(succ.get(root, [])))]
        index[root] = low[root] = counter[0]; counter[0] += 1
        stack.append(root); on_stack.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]; counter[0] += 1
                    stack.append(w); on_stack.add(w)
                    work.append((w, iter(succ.get(w, []))))
                    advanced = True
                    break
                elif w in on_stack:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                pv = work[-1][0]
                low[pv] = min(low[pv], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop(); on_stack.discard(w); comp.append(w)
                    if w == v:
                        break
                sccs.append(comp)
    return sccs


def layout_layered(nodes, edges, ir, lanes):
    """Layered (Sugiyama-lite) layout: columns = longest path, rows = lanes."""
    by_id = {n.id: n for n in nodes}
    fwd = _forward_edges(edges)
    indeg = {n.id: 0 for n in nodes}
    succ = defaultdict(list)
    for e in fwd:
        succ[e["from"]].append(e["to"])
        indeg[e["to"]] += 1
    layer = {n.id: 0 for n in nodes}
    q = deque([nid for nid, d in indeg.items() if d == 0])
    seen = 0

    def drain():
        nonlocal seen
        while q:
            u = q.popleft()
            seen += 1
            for v in succ[u]:
                layer[v] = max(layer[v], layer[u] + 1)
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)
    drain()
    # Cycles the modeller did not mark with direction:"back" are broken inside
    # each strongly connected component: for every SCC member after the first,
    # drop one incoming intra-SCC edge.  Dropped edges are routed as return
    # paths so the loop stays visible.  Nodes outside the cycle keep all edges.
    broken = set()
    sccs = _tarjan_scc([n.id for n in nodes], {u: [e["to"] for e in fwd if e["from"] == u] for u in by_id})
    for comp in sccs:
        if len(comp) < 2:
            continue
        comp_set = set(comp)
        for v in comp[1:]:
            for e in fwd:
                if e["to"] == v and e["from"] in comp_set and e.get("id") not in broken:
                    broken.add(e.get("id"))
                    break
    if broken:
        layer = {n.id: 0 for n in nodes}
        indeg = {n.id: 0 for n in nodes}
        succ2 = defaultdict(list)
        for e in fwd:
            if e.get("id") in broken:
                continue
            succ2[e["from"]].append(e["to"])
            indeg[e["to"]] += 1
        succ = succ2
        q = deque([nid for nid, d in indeg.items() if d == 0])
        seen = 0
        drain()
    fwd = [e for e in fwd if e.get("id") not in broken]
    max_layer = max(layer.values()) if layer else 0

    lane_ids = [l["id"] for l in lanes]
    lane_of = {n.id: (n.lane if n.lane in lane_ids else None) for n in nodes}
    if lanes and any(v is None for v in lane_of.values()):
        lane_ids.insert(0, "__default__")
        for nid, v in list(lane_of.items()):
            if v is None:
                lane_of[nid] = "__default__"
    elif not lanes:
        lane_ids = [None]

    cols = defaultdict(list)
    for n in nodes:
        cols[layer[n.id]].append(n)
    # barycentre ordering inside each column (two sweeps) to reduce crossings
    pos_idx = {}
    for _ in range(2):
        for l in range(max_layer + 1):
            def key(n):
                preds = [pos_idx.get(e["from"], 0) for e in fwd if e["to"] == n.id]
                return (lane_ids.index(lane_of[n.id]) if lane_of[n.id] in lane_ids else 0,
                        sum(preds) / len(preds) if preds else 0)
            cols[l].sort(key=key)
            pos_idx.update({n.id: i for i, n in enumerate(cols[l])})

    # stack nodes per (lane, layer)
    stacks = defaultdict(list)
    for l in range(max_layer + 1):
        for n in cols[l]:
            stacks[(lane_of[n.id], l)].append(n)
    lane_h = defaultdict(float)
    for (ln, l), ns in stacks.items():
        lane_h[ln] = max(lane_h[ln], sum(n.h for n in ns) + ROW_GAP * (len(ns) - 1))
    header = LANE_HEADER_W if lanes else 0
    col_w = {l: max(n.w for n in cols[l]) for l in cols}
    lane_top, y = {}, 0
    for ln in lane_ids:
        lane_top[ln] = MARGIN + 70 + y
        y += lane_h[ln] + (ROW_GAP + 14 if lanes else ROW_GAP)
    x = MARGIN + header
    col_x = {}
    for l in range(max_layer + 1):
        col_x[l] = x
        x += col_w[l] + COL_GAP
    for (ln, l), ns in stacks.items():
        yy = lane_top[ln]
        for n in ns:
            n.x = col_x[l] + (col_w[l] - n.w) / 2
            n.y = yy
            yy += n.h + ROW_GAP
    return {"mode": "layered", "lanes": [(ln, lane_top[ln], lane_h[ln]) for ln in lane_ids if ln not in ("__default__", None)],
            "col_x": col_x, "broken": broken}


def layout_grid(nodes, edges, ir):
    """Grid layout for apparatus/mechanism: reading order following the main
    flow, groups kept contiguous, explicit pos overrides honoured."""
    by_id = {n.id: n for n in nodes}
    fwd = _forward_edges(edges)
    succ = defaultdict(list)
    indeg = {n.id: 0 for n in nodes}
    for e in fwd:
        succ[e["from"]].append(e["to"])
        indeg[e["to"]] += 1
    ordered, visited = [], set()
    groups = ir.get("groups") or []
    members = {m for g in groups for m in g.get("members", [])}
    start = [n for n in nodes if indeg[n.id] == 0 and n.id not in members] or list(nodes)

    def visit(n):
        if n.id in visited:
            return
        visited.add(n.id)
        ordered.append(n)
        for v in sorted(succ[n.id], key=lambda t: -indeg[t]):
            visit(by_id[v])
    for n in start:
        visit(n)
    for g in groups:
        for m in g.get("members", []):
            if m in by_id and m not in visited:
                visit(by_id[m])
    for n in nodes:
        visit(n)

    n = len(ordered)
    cols = int(ir.get("layout", {}).get("cols") or max(3, min(6, round(math.sqrt(n * 1.6)))))
    col_w, row_h = defaultdict(float), defaultdict(float)
    grid = {}
    for i, node in enumerate(ordered):
        c, r = i % cols, i // cols
        if node.spec.get("pos"):
            c, r = node.spec["pos"]
        grid[node.id] = (c, r)
        col_w[c] = max(col_w[c], node.w)
        row_h[r] = max(row_h[r], node.h)
    x = MARGIN
    col_x = {}
    for c in sorted(col_w):
        col_x[c] = x
        x += col_w[c] + COL_GAP + 40
    y = MARGIN + 70
    row_y = {}
    for r in sorted(row_h):
        row_y[r] = y
        y += row_h[r] + ROW_GAP + 46
    for node in ordered:
        c, r = grid[node.id]
        node.x = col_x[c] + (col_w[c] - node.w) / 2
        node.y = row_y[r] + (row_h[r] - node.h) / 2
    return {"mode": "grid", "col_x": col_x, "col_w": col_w, "row_y": row_y, "row_h": row_h,
            "col_gap": COL_GAP + 40, "row_gap": ROW_GAP + 46}


# ----------------------------------------------------------------- routing --
def orth_path(pts, r=8):
    """Polyline through pts with rounded corners."""
    if len(pts) < 3:
        return "M " + " L ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
    d = [f"M {pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1 = (p1[0] - p0[0], p1[1] - p0[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = math.hypot(*v1) or 1
        l2 = math.hypot(*v2) or 1
        rr = min(r, l1 / 2, l2 / 2)
        a = (p1[0] - v1[0] / l1 * rr, p1[1] - v1[1] / l1 * rr)
        b = (p1[0] + v2[0] / l2 * rr, p1[1] + v2[1] / l2 * rr)
        d.append(f"L {a[0]:.1f},{a[1]:.1f} Q {p1[0]:.1f},{p1[1]:.1f} {b[0]:.1f},{b[1]:.1f}")
    d.append(f"L {pts[-1][0]:.1f},{pts[-1][1]:.1f}")
    return " ".join(d)


def route_layered(s, t, back, idx):
    if not back:
        p0, p1 = s.port("right"), t.port("left")
        dx = max(40, (p1[0] - p0[0]) / 2)
        return ("curve", f"M {p0[0]:.1f},{p0[1]:.1f} C {p0[0] + dx:.1f},{p0[1]:.1f} "
                          f"{p1[0] - dx:.1f},{p1[1]:.1f} {p1[0]:.1f},{p1[1]:.1f}",
                ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2))
    off = 28 + 14 * (idx % 4)
    a, b = s.port("bottom"), t.port("bottom")   # loops return below the row they leave
    pts = [a, (a[0], a[1] + off), (b[0], b[1] + off), b]
    return ("poly", orth_path(pts), (min(a[0], b[0]) + abs(a[0] - b[0]) / 2, max(a[1], b[1]) + off))


def route_grid(s, t, e, geo, idx):
    """Orthogonal routing through column gutters and row gutters."""
    fp = e.get("from_port", "auto")
    tp = e.get("to_port", "auto")
    if fp != "auto" and tp != "auto":
        p0, p1 = s.port(fp), t.port(tp)
        vec = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}
        v0, v1 = vec[fp], vec[tp]
        stub = 18
        a = (p0[0] + v0[0] * stub, p0[1] + v0[1] * stub)
        b = (p1[0] + v1[0] * stub, p1[1] + v1[1] * stub)
        pts = [p0, a]
        if abs(v0[1]) == 1 and abs(v1[1]) == 1:      # vertical out, vertical in
            my = (a[1] + b[1]) / 2
            pts += [(a[0], my), (b[0], my)]
        elif abs(v0[0]) == 1 and abs(v1[0]) == 1:    # horizontal out, horizontal in
            mx = (a[0] + b[0]) / 2
            pts += [(mx, a[1]), (mx, b[1])]
        else:                                        # mixed: one corner
            pts += [(b[0], a[1])] if abs(v0[0]) == 1 else [(a[0], b[1])]
        pts.append(b)
        pts.append(p1)
        return ("poly", orth_path(pts), pts[len(pts) // 2])

    sx, sy = s.x + s.w, s.cy
    tx, ty = t.x, t.cy
    back = e.get("direction", "forward") == "back"
    same_col = abs(s.x - t.x) < 1
    if back or t.x + t.w < s.x:                       # loop or target to the left
        p0 = (s.x, sy)
        cx = s.x - geo["col_gap"] / 2 - 6 * (idx % 5)
        p1 = (t.x + t.w, ty)
        if abs(ty - sy) < 1:
            return ("poly", orth_path([p0, (cx, sy), (cx, ty), p1]), (cx, (sy + ty) / 2))
        return ("poly", orth_path([p0, (cx, sy), (cx, ty), p1]), (cx, (sy + ty) / 2))
    cx1 = sx + geo["col_gap"] / 2 + 6 * (idx % 5)
    if same_col:
        cx1 = s.x + s.w + geo["col_gap"] / 2
    if abs(ty - sy) < 1 and not same_col:
        return ("poly", f"M {sx:.1f},{sy:.1f} L {tx:.1f},{ty:.1f}", ((sx + tx) / 2, sy))
    p0 = (sx, sy)
    p1 = (tx, ty)
    if same_col:
        pts = [p0, (cx1, sy), (cx1, ty), p1]
        return ("poly", orth_path(pts), (cx1, (sy + ty) / 2))
    cx2 = tx - geo["col_gap"] / 2 - 6 * (idx % 5)
    gy = (s.y + s.h + geo["row_gap"] / 2) if ty > sy else (s.y - geo["row_gap"] / 2)
    pts = [p0, (cx1, sy), (cx1, gy), (cx2, gy), (cx2, ty), p1]
    return ("poly", orth_path(pts), ((cx1 + cx2) / 2, gy))


# ------------------------------------------------------------------ shapes --
def shape_svg(n: Node):
    fill, stroke = n.fill, n.stroke
    dash = ' stroke-dasharray="6,4"' if n.uncertain else ""
    common = f'fill="{fill}" stroke="{stroke}" stroke-width="1.6"{dash}'
    if n.shape == "diamond":
        pts = [(n.cx, n.y), (n.x + n.w, n.cy), (n.cx, n.y + n.h), (n.x, n.cy)]
        return f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" {common}/>'
    if n.shape == "circle":
        return f'<circle cx="{n.cx:.1f}" cy="{n.y + 14:.1f}" r="14" {common}/>'
    if n.shape == "cylinder":
        ry = 7
        return (f'<path d="M {n.x:.1f},{n.y + ry:.1f} A {n.w / 2:.1f},{ry} 0 0 1 {n.x + n.w:.1f},{n.y + ry:.1f} '
                f'L {n.x + n.w:.1f},{n.y + n.h - ry:.1f} A {n.w / 2:.1f},{ry} 0 0 1 {n.x:.1f},{n.y + n.h - ry:.1f} Z" {common}/>'
                f'<ellipse cx="{n.cx:.1f}" cy="{n.y + ry:.1f}" rx="{n.w / 2:.1f}" ry="{ry}" fill="none" stroke="{stroke}" stroke-width="1.2"/>')
    if n.shape == "document":
        fold = 12
        return (f'<path d="M {n.x:.1f},{n.y:.1f} L {n.x + n.w - fold:.1f},{n.y:.1f} L {n.x + n.w:.1f},{n.y + fold:.1f} '
                f'L {n.x + n.w:.1f},{n.y + n.h:.1f} L {n.x:.1f},{n.y + n.h:.1f} Z" {common}/>'
                f'<path d="M {n.x + n.w - fold:.1f},{n.y:.1f} L {n.x + n.w - fold:.1f},{n.y + fold:.1f} L {n.x + n.w:.1f},{n.y + fold:.1f}" fill="none" stroke="{stroke}" stroke-width="1"/>')
    rx = 8 if n.shape in ("rounded", "wide") else 2
    return f'<rect x="{n.x:.1f}" y="{n.y:.1f}" width="{n.w:.1f}" height="{n.h:.1f}" rx="{rx}" {common}/>'


SUB_MAP = {c: str(i) for i, c in enumerate("₀₁₂₃₄₅₆₇₈₉")}
SUB_MAP.update({"₊": "+", "₋": "-"})
SUP_MAP = {c: str(i) for i, c in enumerate("⁰¹²³⁴⁵⁶⁷⁸⁹")}
SUP_MAP.update({"⁺": "+", "⁻": "-"})


def _segments(line: str):
    """Split a line into (mode, text) with mode in n/sub/sup.  Unicode
    sub/superscript glyphs are missing from many CJK fonts, so they are drawn
    as shifted <tspan>s instead."""
    segs, buf, mode = [], "", "n"
    for ch in line:
        m = "sub" if ch in SUB_MAP else "sup" if ch in SUP_MAP else "n"
        if m != mode and buf:
            segs.append((mode, buf))
            buf = ""
        mode = m
        buf += ch if m == "n" else (SUB_MAP if m == "sub" else SUP_MAP)[ch]
    if buf:
        segs.append((mode, buf))
    return segs


def rich_tspans(x, line, size, lh=LINE_H, anchor="middle"):
    """Emit <tspan>s for one line, shifting sub/superscripts.  With
    text-anchor="middle" only the first tspan would be centred, so for
    centred/right text the start position is computed from the measured width
    and the text is emitted left-aligned."""
    segs = _segments(line)
    width = sum(text_width(t, size * (0.72 if m != "n" else 1)) for m, t in segs)
    if anchor == "middle":
        x, anchor = x - width / 2, "start"
    elif anchor == "end":
        x, anchor = x - width, "start"
    shift = size * 0.32
    out, first, prev = [], True, "n"
    for mode, txt in segs:
        attrs = []
        if first:
            attrs.append(f'x="{x:.1f}" dy="{size * lh:.1f}"')
            first = False
        else:
            if mode == "sub":
                attrs.append(f'dy="{shift:.1f}"')
            elif mode == "sup":
                attrs.append(f'dy="{-shift:.1f}"')
            elif prev == "sub":
                attrs.append(f'dy="{-shift:.1f}"')
            elif prev == "sup":
                attrs.append(f'dy="{shift:.1f}"')
        small = f' font-size="{size * 0.72:.1f}"' if mode != "n" else ""
        out.append(f'<tspan {" ".join(attrs)}{small}>{esc(txt)}</tspan>')
        prev = mode
    return "".join(out), anchor


def text_block(x, y, lines, size, anchor="middle", fill="#1a1a1a", weight=None, lh=LINE_H):
    weight_attr = f' font-weight="{weight}"' if weight else ""
    parts = [rich_tspans(x, l, size, lh, anchor) for l in lines]
    anchor_attr = parts[0][1] if parts else anchor
    spans = "".join(p[0] for p in parts)
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor_attr}" fill="{fill}"{weight_attr}>{spans}</text>'


def node_svg(n: Node):
    out = [f'<g id="node-{esc(n.id)}" data-id="{esc(n.id)}" data-type="{esc(n.type)}" '
           f'data-source="{esc(_src(n.source))}">']
    out.append(shape_svg(n))
    y = n.y + PAD_Y                                   # top of the first label line box
    if n.shape == "circle":
        y = n.y + 28 + 6
    out.append(text_block(n.cx, y, n.lines, n.fs))
    if n.plines:
        out.append(text_block(n.cx, y + len(n.lines) * n.fs * LINE_H + PARAM_SIZE * 0.25, n.plines, PARAM_SIZE, fill="#444444"))
    if n.order is not None:
        bx, by = n.x + 2, n.y + 2
        out.append(f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{BADGE_R}" fill="#333333"/>')
        out.append(f'<text x="{bx:.1f}" y="{by + 4:.1f}" font-size="11" text-anchor="middle" fill="#ffffff" font-weight="bold">{esc(n.order)}</text>')
    if n.uncertain:
        out.append(f'<text x="{n.x + n.w - 6:.1f}" y="{n.y + 13:.1f}" font-size="12" text-anchor="end" fill="#b8860b" font-weight="bold">?</text>')
    out.append("</g>")
    return "".join(out)


def _src(src):
    if not src:
        return ""
    return " | ".join(str(v) for v in (src.get("file", ""), src.get("locator", "")) if v)


# ------------------------------------------------------------------ legend --
def legend_svg(used_types, used_kinds, x, y):
    items = []
    for t in used_types:
        st = NODE_STYLES.get(t, NODE_STYLES["entity"])
        items.append(("node", t, st["label_zh"], st))
    for k in used_kinds:
        st = EDGE_STYLES.get(k, EDGE_STYLES["sequence"])
        items.append(("edge", k, st["label_zh"], st))
    row_h, w = 20, 230
    h = len(items) * row_h + 26
    out = [f'<g id="layer-legend" inkscape:groupmode="layer" label="图例">',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#ffffff" fill-opacity="0.92" stroke="#999999"/>',
           f'<text x="{x + 10}" y="{y + 17}" font-size="12" font-weight="bold" fill="#333">图例</text>']
    for i, (kind, key, label, st) in enumerate(items):
        yy = y + 30 + i * row_h
        if kind == "node":
            out.append(f'<rect x="{x + 10}" y="{yy - 9}" width="26" height="14" rx="3" fill="{st["fill"]}" stroke="{st["stroke"]}" stroke-width="1.4"/>')
        else:
            dash = f' stroke-dasharray="{st["dash"]}"' if st.get("dash") else ""
            out.append(f'<line x1="{x + 10}" y1="{yy - 2}" x2="{x + 36}" y2="{yy - 2}" stroke="{st["color"]}" stroke-width="2"{dash}/>')
            out.append(f'<polygon points="{x + 36},{yy - 2} {x + 29},{yy - 6} {x + 29},{yy + 2}" fill="{st["color"]}"/>')
        out.append(f'<text x="{x + 46}" y="{yy + 2}" font-size="12" fill="#222">{esc(label)}</text>')
    out.append("</g>")
    return "".join(out), w, h


# ------------------------------------------------------------------- chart --
def _nice_range(lo, hi, ticks=5):
    """Return (lo, hi) rounded to 'nice' numbers with `ticks` clean steps."""
    import math as _m
    raw = (hi - lo) or 1
    mag = _m.floor(_m.log10(raw / ticks))
    for mult in (1, 2, 2.5, 5, 10):
        step = mult * 10 ** mag
        if raw / step <= ticks:
            break
    lo = _m.floor(lo / step) * step
    hi = _m.ceil(hi / step) * step
    return lo, hi


def render_chart(ir, fs, canvas):
    ch = ir.get("chart") or {}
    ctype = ch.get("type", "bar")
    W, H = canvas
    L, R, T, B = 110, 40, 90, 90
    px0, py0, px1, py1 = L, T, W - R, H - B
    cats = ch.get("categories") or []
    series = ch.get("series") or []
    vals = []
    for s in series:
        d = s.get("data", [])
        vals += [v if not isinstance(v, dict) else v.get("y", 0) for v in d]
    vmax = max(vals) if vals else 1
    vmin = min(vals) if vals else 0
    if ctype == "bar":
        vmin = min(vmin, 0)                      # bars must start at zero
    span = (vmax - vmin) or abs(vmax) or 1
    vmin, vmax_nice = _nice_range(vmin - span * 0.05, vmax + span * 0.05, ticks=5)
    def Y(v): return py1 - (v - vmin) / (vmax_nice - vmin or 1) * (py1 - py0)
    out = [f'<g id="layer-chart" inkscape:groupmode="layer" label="图表">']
    for i in range(6):
        v = vmin + (vmax_nice - vmin) * i / 5
        yy = Y(v)
        v = round(v, 6)
        out.append(f'<line x1="{px0}" y1="{yy:.1f}" x2="{px1}" y2="{yy:.1f}" stroke="#dddddd"/>')
        out.append(f'<text x="{px0 - 8}" y="{yy + 4:.1f}" font-size="11" text-anchor="end" fill="#444">{v:g}</text>')
    out.append(f'<line x1="{px0}" y1="{py1}" x2="{px1}" y2="{py1}" stroke="#333" stroke-width="1.2"/>')
    out.append(f'<line x1="{px0}" y1="{py0}" x2="{px0}" y2="{py1}" stroke="#333" stroke-width="1.2"/>')
    n = max(len(cats), max((len(s.get("data", [])) for s in series), default=1)) or 1
    slot = (px1 - px0) / n
    xlabels = cats or [str(i + 1) for i in range(n)]
    for i, lab in enumerate(xlabels):
        xc = px0 + slot * (i + 0.5)
        out.append(f'<text x="{xc:.1f}" y="{py1 + 18}" font-size="11" text-anchor="middle" fill="#333">{esc(lab)}</text>')
    bw = slot * 0.7 / max(1, len(series))
    for si, s in enumerate(series):
        color = s.get("color") or PALETTE[si % len(PALETTE)]
        sid = esc(s.get("id", f"s{si}"))
        out.append(f'<g id="series-{sid}" data-source="{esc(_src(s.get("source")))}">')
        pts = []
        for i, v in enumerate(s.get("data", [])):
            xv, yv = (v.get("x"), v.get("y")) if isinstance(v, dict) else (None, v)
            xc = px0 + slot * (i + 0.5) if xv is None else px0 + slot * (xlabels.index(xv) + 0.5) if xv in xlabels else px0 + slot * (i + 0.5)
            yc = Y(yv)
            if ctype == "bar":
                bx = xc - bw * len(series) / 2 + si * bw
                out.append(f'<rect x="{bx:.1f}" y="{yc:.1f}" width="{bw:.1f}" height="{py1 - yc:.1f}" fill="{color}" fill-opacity="0.85" stroke="{color}"/>')
                if n * len(series) <= 16:
                    out.append(f'<text x="{bx + bw / 2:.1f}" y="{yc - 4:.1f}" font-size="10" text-anchor="middle" fill="#333">{yv:g}</text>')
            pts.append((xc, yc))
        if ctype in ("line", "scatter") and pts:
            if ctype == "line":
                out.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{color}" stroke-width="2"/>')
            for x, y in pts:
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{color}"/>')
        out.append("</g>")
    # legend
    lx, ly = px1 - 20, py0 + 10
    for si in reversed(range(len(series))):
        s = series[si]
        color = s.get("color") or PALETTE[si % len(PALETTE)]
        lx -= text_width(str(s.get("name", f"series {si + 1}")), 12) + 46
        out.append(f'<rect x="{lx:.1f}" y="{ly - 9}" width="16" height="10" fill="{color}"/>')
        out.append(f'<text x="{lx + 21:.1f}" y="{ly}" font-size="12" fill="#222">{rich_tspans(lx + 21, str(s.get("name", f"series {si + 1}")), 12, 0, "start")[0]}</text>')
    out.append(f'<text x="{(px0 + px1) / 2:.1f}" y="{H - 30}" font-size="12" text-anchor="middle" fill="#333">{esc((ch.get("x") or {}).get("label", ""))} {esc((ch.get("x") or {}).get("unit", ""))}</text>')
    out.append(f'<text transform="translate(28,{(py0 + py1) / 2:.1f}) rotate(-90)" font-size="12" text-anchor="middle" fill="#333">{esc((ch.get("y") or {}).get("label", ""))} {esc((ch.get("y") or {}).get("unit", ""))}</text>')
    out.append("</g>")
    return "".join(out), {}


# -------------------------------------------------------------------- main --
def render(ir: dict, canvas=(1600, 1000), font_size=FONT_SIZE):
    kind = ir.get("kind", "apparatus")
    nodes = [Node(s, font_size) for s in ir.get("nodes", [])]
    by_id = {n.id: n for n in nodes}
    edges = ir.get("edges", [])
    lanes = sorted(ir.get("lanes") or [], key=lambda l: l.get("order", 0))
    if kind == "chart":
        W, H = canvas
        body, geo = render_chart(ir, font_size, canvas)
        nodes_out, edges_out, lanes_out, groups_out = body, "", "", ""
        legend_html = ""
    else:
        mode = (ir.get("layout") or {}).get("mode", "auto")
        if mode == "auto":
            # Layered (longest-path columns, branches stacked) reads correctly for
            # every flow-like figure; the grid is only for edge-free or explicit use.
            mode = "grid" if not edges else "layered"
        geo = layout_layered(nodes, edges, ir, lanes) if mode == "layered" else layout_grid(nodes, edges, ir)
        # lanes
        lanes_out = []
        if geo.get("lanes"):
            xmin = min(n.x for n in nodes) - 30
            xmax = max(n.x + n.w for n in nodes) + 30
            for i, (lid, top, h) in enumerate(geo["lanes"]):
                lab = next((l for l in lanes if l["id"] == lid), {})
                fill = "#f7f7fb" if i % 2 == 0 else "#ffffff"
                lanes_out.append(f'<g id="lane-{esc(lid)}" data-id="{esc(lid)}" data-source="{esc(_src(lab.get("source")))}">'
                                 f'<rect x="{xmin - LANE_HEADER_W + 10:.1f}" y="{top - 12:.1f}" width="{xmax - xmin + LANE_HEADER_W - 10:.1f}" height="{h + 24:.1f}" fill="{fill}" stroke="#cccccc"/>'
                                 f'<text transform="translate({xmin - LANE_HEADER_W / 2 - 5:.1f},{top + h / 2:.1f}) rotate(-90)" font-size="13" text-anchor="middle" fill="#333" font-weight="bold">{esc(lab.get("label", lid))}</text></g>')
        lanes_out = "".join(lanes_out)
        # groups
        groups_out = []
        for g in ir.get("groups") or []:
            mem = [by_id[m] for m in g.get("members", []) if m in by_id]
            if not mem:
                continue
            gx, gy = min(m.x for m in mem) - 14, min(m.y for m in mem) - 14
            gw, gh = max(m.x + m.w for m in mem) - gx + 14, max(m.y + m.h for m in mem) - gy + 14
            groups_out.append(f'<g id="group-{esc(g.get("id", "g"))}" data-source="{esc(_src(g.get("source")))}">'
                              f'<rect x="{gx:.1f}" y="{gy:.1f}" width="{gw:.1f}" height="{gh:.1f}" rx="10" fill="none" stroke="#666666" stroke-dasharray="6,4"/>'
                              f'<text x="{gx + 8:.1f}" y="{gy - 5:.1f}" font-size="12" fill="#555">{esc(g.get("label", ""))}</text></g>')
        groups_out = "".join(groups_out)
        # edges
        edges_out, routes = [], {}
        back_idx = 0
        for i, e in enumerate(edges):
            s, t = by_id.get(e.get("from")), by_id.get(e.get("to"))
            if not s or not t:
                continue
            k = e.get("kind", "sequence")
            st = EDGE_STYLES.get(k, EDGE_STYLES["sequence"])
            back = e.get("direction", "forward") == "back" or e.get("id") in geo.get("broken", set())
            if geo["mode"] == "layered":
                style, d, lp = route_layered(s, t, back, back_idx if back else 0)
                back_idx += back
            else:
                style, d, lp = route_grid(s, t, e, geo, i)
            dash = f' stroke-dasharray="{st["dash"]}"' if st.get("dash") else ""
            uncertain = ' stroke-opacity="0.55"' if e.get("uncertain") else ""
            label = str(e.get("label", "")).strip()
            routes[e.get("id", f"e{i}")] = {"from": s.id, "to": t.id, "label_pos": [round(lp[0], 1), round(lp[1], 1)], "back": back}
            g = [f'<g id="edge-{esc(e.get("id", f"e{i}"))}" data-id="{esc(e.get("id", f"e{i}"))}" data-kind="{esc(k)}" '
                 f'data-from="{esc(s.id)}" data-to="{esc(t.id)}" data-source="{esc(_src(e.get("source")))}">']
            g.append(f'<path d="{d}" fill="none" stroke="{st["color"]}" stroke-width="2"{dash}{uncertain} marker-end="url(#arrow-{esc(k)})"/>')
            if label:
                lw = text_width(label, 11) + 8
                g.append(f'<rect x="{lp[0] - lw / 2:.1f}" y="{lp[1] - 15:.1f}" width="{lw:.1f}" height="15" fill="#ffffff" fill-opacity="0.9" rx="3"/>')
                g.append(f'<text x="{lp[0]:.1f}" y="{lp[1] - 3.5:.1f}" font-size="11" text-anchor="middle" fill="{st["color"]}">{rich_tspans(lp[0], label, 11, 0)[0]}</text>')
            g.append("</g>")
            edges_out.append("".join(g))
        edges_out = "".join(edges_out)
        nodes_out = "".join(node_svg(n) for n in nodes)
        legend_html = None

    # canvas ---------------------------------------------------------------
    W, H = canvas
    if kind != "chart":
        right = max((n.x + n.w for n in nodes), default=0) + MARGIN
        bottom = max((n.y + n.h for n in nodes), default=0) + MARGIN
        left = min((n.x for n in nodes), default=MARGIN) - (LANE_HEADER_W if geo.get("lanes") else 0) - 10
        if legend_html is None:
            used_t = sorted({n.type for n in nodes}, key=lambda t: list(NODE_STYLES).index(t) if t in NODE_STYLES else 99)
            used_k = sorted({e.get("kind", "sequence") for e in edges}, key=lambda k: list(EDGE_STYLES).index(k) if k in EDGE_STYLES else 99)
            lx = left + 10
            ly = bottom + 44
            legend_html, lw, lh = legend_svg(used_t, used_k, lx, ly)
            bottom += lh + 10
        right = max(right, left + 700)
        W2, H2 = max(W, math.ceil(right)), max(H, math.ceil(bottom))
        expanded = (W2, H2) != (W, H)
    else:
        W2, H2, expanded = W, H, False
        left = MARGIN

    title = str(ir.get("title", "")).strip() or f"{kind} diagram"
    subtitle = str(ir.get("subtitle", "") or f"case: {ir.get('case_id', '')} · kind: {kind} · {RENDERER_VERSION}")
    defs = "".join(
        f'<marker id="arrow-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
        f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{st["color"]}"/></marker>' for k, st in EDGE_STYLES.items())
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           f'width="{W2}" height="{H2}" viewBox="0 0 {W2} {H2}" data-kind="{esc(kind)}" data-case-id="{esc(ir.get("case_id", ""))}" '
           f'data-renderer="{esc(RENDERER_VERSION)}" data-ir-schema="{esc(SCHEMA_VERSION)}" font-family="{FONT_FAMILY_CSS}">\n'
           f'<title>{esc(title)}</title>\n'
           f'<metadata id="ir-embedded">{esc(json.dumps(ir, ensure_ascii=False))}</metadata>\n'
           f'<defs>{defs}</defs>\n'
           f'<g id="layer-canvas" inkscape:groupmode="layer" label="画布"><rect x="0" y="0" width="{W2}" height="{H2}" fill="#ffffff"/></g>\n'
           f'<g id="layer-title" inkscape:groupmode="layer" label="标题">'
           f'<text x="{left + 10}" y="{MARGIN + 8}" font-size="{TITLE_SIZE}" font-weight="bold" fill="#111">{rich_tspans(left + 10, title, TITLE_SIZE, 0, "start")[0]}</text>'
           f'<text x="{left + 10}" y="{MARGIN + 30}" font-size="{SUB_SIZE}" fill="#666">{esc(subtitle)}</text></g>\n'
           f'<g id="layer-lanes" inkscape:groupmode="layer" label="阶段/泳道">{lanes_out}</g>\n'
           f'<g id="layer-groups" inkscape:groupmode="layer" label="分组">{groups_out}</g>\n'
           f'<g id="layer-edges" inkscape:groupmode="layer" label="连接/流向">{edges_out}</g>\n'
           f'<g id="layer-nodes" inkscape:groupmode="layer" label="实体/部件/图表">{nodes_out}</g>\n'
           f'{legend_html}\n'
           f'</svg>\n')
    layout = {"mode": geo.get("mode"), "canvas": [W2, H2], "canvas_expanded": expanded,
              "nodes": {n.id: [round(n.x, 1), round(n.y, 1), n.w, n.h] for n in nodes},
              "edges": routes if kind != "chart" else {}}
    return svg, layout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--layout-out")
    ap.add_argument("--canvas", default="1600x1000")
    ap.add_argument("--font-size", type=float, default=FONT_SIZE)
    a = ap.parse_args()
    ir = json.load(open(a.ir, encoding="utf-8"))
    canvas = tuple(float(v) for v in a.canvas.lower().split("x"))
    svg, layout = render(ir, canvas, a.font_size)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(svg, encoding="utf-8")
    if a.layout_out:
        Path(a.layout_out).parent.mkdir(parents=True, exist_ok=True)
        json.dump(layout, open(a.layout_out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"svg": a.out, "canvas": layout["canvas"], "canvas_expanded": layout["canvas_expanded"],
                      "mode": layout["mode"], "summary": ir_summary(ir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
