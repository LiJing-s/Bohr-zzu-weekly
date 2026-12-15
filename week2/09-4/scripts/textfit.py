#!/usr/bin/env python3
"""Measured text metrics for layout decisions.

Instead of estimating glyph widths (1 em for CJK, 0.55 em for Latin), resolve the
theme fonts through fontconfig and measure with Pillow. Falls back to the estimate
only when no font file can be resolved, and says so in `metrics.source`.

Usage (as a module):
    m = Metrics("Calibri", "Noto Sans CJK SC")
    m.text_width_pt("研究问题 abc", 20)      # width in points
    m.wrap("long text ...", 20, width_pt)    # list of lines
    m.block_height_pt([...], 20, width_pt)   # height in points, incl. spacing
"""
import functools
import shutil
import subprocess

LINE_SPACING = 1.15
PARA_SPACE_EM = 0.4
INSET_PT = 7.2  # 0.1 in left/right inset of a text frame


def is_cjk(ch):
    o = ord(ch)
    return (0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFFEF
            or 0x3400 <= o <= 0x4DBF)


def _resolve_font(family):
    """fontconfig: family -> file path (None when unresolved)."""
    if not family or not shutil.which("fc-match"):
        return None
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", family], capture_output=True, text=True, timeout=10)
        path = out.stdout.strip()
        return path or None
    except (subprocess.SubprocessError, OSError):
        return None


class Metrics:
    def __init__(self, latin_family=None, ea_family=None):
        try:
            from PIL import ImageFont  # python-pptx depends on Pillow
            self._ImageFont = ImageFont
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("Pillow is required for text metrics") from exc
        self.latin_path = _resolve_font(latin_family) or _resolve_font("Noto Sans CJK SC") or _resolve_font("DejaVu Sans")
        self.ea_path = _resolve_font(ea_family) or self.latin_path
        self.source = "measured" if (self.latin_path or self.ea_path) else "estimated"
        self.fonts = {"latin": latin_family or "Noto Sans CJK SC", "ea": ea_family or "Noto Sans CJK SC"}

    @functools.lru_cache(maxsize=64)
    def _font(self, path, size_pt):
        return self._ImageFont.truetype(path, size=int(round(size_pt * 4)))  # 4x for sub-point precision

    def _char_width_pt(self, ch, size_pt):
        path = self.ea_path if is_cjk(ch) and self.ea_path else self.latin_path
        if not path:
            return (1.0 if is_cjk(ch) else 0.55) * size_pt
        return self._font(path, size_pt).getlength(ch) / 4.0

    def text_width_pt(self, text, size_pt):
        return sum(self._char_width_pt(c, size_pt) for c in text)

    def _tokens(self, text):
        """CJK chars are individual tokens; Latin words (with trailing spaces) stay together."""
        tokens, buf = [], ""
        for ch in text:
            if is_cjk(ch):
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(ch)
            elif ch == " ":
                tokens.append(buf + " ")
                buf = ""
            else:
                buf += ch
        if buf:
            tokens.append(buf)
        return tokens

    def wrap(self, text, size_pt, width_pt):
        """Greedy wrap; returns the list of lines."""
        lines = []
        for para in str(text).split("\n"):
            if not para:
                lines.append("")
                continue
            line, width = "", 0.0
            for tok in self._tokens(para):
                w = self.text_width_pt(tok, size_pt)
                if line and width + w > width_pt:
                    lines.append(line.rstrip())
                    line, width = "", 0.0
                    if tok == " ":
                        continue
                line += tok
                width += w
            lines.append(line.rstrip())
        return lines

    def line_count(self, text, size_pt, width_in):
        return len(self.wrap(text, size_pt, max(width_in * 72.0 - 2 * INSET_PT, 10)))

    def block_height_pt(self, items, size_pt, width_in, line_spacing=LINE_SPACING):
        usable = max(width_in * 72.0 - 2 * INSET_PT, 10)
        h = 0.0
        for item in items:
            n = len(self.wrap(item, size_pt, usable))
            h += n * size_pt * line_spacing + PARA_SPACE_EM * size_pt
        return h
