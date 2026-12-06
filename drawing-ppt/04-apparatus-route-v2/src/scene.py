"""Backend-neutral scene graph.

Layout writes primitives in PostScript points with a top-left origin (SVG
convention); render_svg and render_pdf both consume the same primitives, so the
two exports cannot drift apart.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from fonts import METRICS, FAMILY_STACK

INK = "#1a1a1a"
MUTED = "#5b6770"
GRID = "#c9d1d6"
PAPER = "#ffffff"


LAYER_ORDER = ["background", "header", "apparatus", "connectors", "labels", "route", "legend", "footer"]


@dataclass
class Style:
    fill: str | None = None
    stroke: str | None = INK
    lw: float = 0.9
    dash: tuple[float, ...] | None = None
    opacity: float = 1.0


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float
    style: Style
    rx: float = 0.0


@dataclass
class Ellipse:
    cx: float
    cy: float
    rx: float
    ry: float
    style: Style


@dataclass
class Poly:
    pts: list[tuple[float, float]]
    style: Style
    closed: bool = True


@dataclass
class Path:
    """Polyline with an optional arrow head at either end."""

    pts: list[tuple[float, float]]
    style: Style
    arrow_start: bool = False
    arrow_end: bool = False


@dataclass
class Text:
    x: float
    y: float
    s: str
    size: float = 8.0
    anchor: str = "start"  # start | middle | end
    color: str = INK
    weight: str = "normal"
    family: list[str] = field(default_factory=lambda: list(FAMILY_STACK))
    tag: str = ""
    maxw: float | None = None

    def width(self) -> float:
        return METRICS.width(self.s, self.size)


class Scene:
    def __init__(self, width: float, height: float, title: str = ""):
        self.width = width
        self.height = height
        self.title = title
        self.items: list[object] = []
        self._layer = "background"
        self.meta: dict = {}
        self.texts: list[Text] = []
        self.paths: list[Path] = []

    def set_layer(self, name: str):
        self._layer = name

    def grouped(self):
        buckets: dict[str, list] = {}
        for it in self.items:
            buckets.setdefault(getattr(it, "layer", "background"), []).append(it)
        order = [l for l in LAYER_ORDER if l in buckets]
        order += [l for l in buckets if l not in LAYER_ORDER]
        return [(l, buckets[l]) for l in order]

    def add(self, item):
        item.layer = self._layer
        self.items.append(item)
        if isinstance(item, Text):
            self.texts.append(item)
        elif isinstance(item, Path):
            self.paths.append(item)
        return item

    def rect(self, x, y, w, h, style, rx=0.0):
        return self.add(Rect(x, y, w, h, style, rx))

    def text(self, x, y, s, **kw):
        return self.add(Text(x, y, s, **kw))

    def path(self, pts, style, arrow_start=False, arrow_end=False):
        return self.add(Path(pts, style, arrow_start, arrow_end))


def arrow_head(tip: tuple[float, float], prev: tuple[float, float], size: float = 5.2) -> list[tuple[float, float]]:
    import math
    dx, dy = tip[0] - prev[0], tip[1] - prev[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    px, py = -uy, ux
    bx, by = tip[0] - ux * size, tip[1] - uy * size
    return [tip, (bx + px * size * 0.42, by + py * size * 0.42), (bx - px * size * 0.42, by - py * size * 0.42)]
