"""Font discovery and metrics for CJK-safe vector output.

The same TrueType font is used for the PDF backend (embedded subset) and for
text-width estimation in the layout/self-check stages.  SVG output refers to
the font by name with a fallback stack, so the file stays small and editable.
"""
from __future__ import annotations

import os
import sys

# Candidate fonts: TrueType outlines with full CJK + Latin + arrows + symbols.
CANDIDATES = [
    "/usr/share/fonts/truetype/arphic-gbsn00lp/gbsn00lp.ttf",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts-droid-fallback/truetype/DroidSansFallback.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "C:/Windows/Fonts/simhei.ttf",
]

FAMILY_STACK = ["AR PL SungtiL GB", "Noto Sans CJK SC", "Source Han Sans SC",
                "WenQuanYi Zen Hei", "Microsoft YaHei", "sans-serif"]


def find_font() -> str | None:
    env = os.environ.get("ARM_FONT")
    if env and os.path.exists(env):
        return env
    for p in CANDIDATES:
        if os.path.exists(p):
            return p
    return None


class Metrics:
    """Advance-width lookup for a TrueType font (units scaled to em)."""

    def __init__(self, path: str | None):
        self.path = path
        self._cmap = {}
        self._hmtx = {}
        self._upem = 1000
        self._ok = False
        if not path:
            return
        try:
            from fontTools.ttLib import TTFont, TTCollection
            f = TTCollection(path).fonts[0] if path.lower().endswith(".ttc") else TTFont(path, fontNumber=0)
            self._cmap = f.getBestCmap()
            self._upem = f["head"].unitsPerEm
            self._hmtx = {g: f["hmtx"][g][0] for g in f.getGlyphOrder()}
            self._ok = True
        except Exception as exc:  # pragma: no cover - font problems must not abort drawing
            print(f"[fonts] metrics unavailable ({exc}); falling back to em-box estimate", file=sys.stderr)

    def width(self, text: str, size: float) -> float:
        if not self._ok:
            return sum(size * (1.0 if ord(c) > 0x2E80 else 0.58) for c in text)
        adv = 0.0
        for ch in text:
            g = self._cmap.get(ord(ch))
            adv += self._hmtx.get(g, self._upem) if g else self._upem
        return adv / self._upem * size

    def missing(self, text: str) -> list[str]:
        if not self._ok:
            return []
        return sorted({c for c in text if ord(c) not in self._cmap and c not in " \n\t"})


METRICS = Metrics(find_font())
