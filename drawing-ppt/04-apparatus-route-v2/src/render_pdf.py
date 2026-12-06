"""PDF export through matplotlib's PDF backend.

pdf.fonttype=42 embeds a subsetted TrueType font (CID TrueType / Identity-H), so
Chinese text stays selectable and never degrades to boxes on machines without
CJK fonts.  The same scene primitives as the SVG export are replayed 1:1 at
72 dpi, therefore both files share geometry.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("pdf")
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["ps.fonttype"] = 42
matplotlib.rcParams["pdf.compression"] = 6

import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle, Ellipse as MEllipse
from matplotlib.font_manager import FontProperties, fontManager

from fonts import find_font
from scene import Ellipse, Path, Poly, Rect, Scene, Text, arrow_head

_FONT_PATH = find_font()
if _FONT_PATH:
    try:
        fontManager.addfont(_FONT_PATH)
    except Exception:
        pass
FP = FontProperties(fname=_FONT_PATH) if _FONT_PATH else FontProperties(family="sans-serif")


def write_pdf(scene: Scene, path: str, title: str = ""):
    fig = plt.figure(figsize=(scene.width / 72.0, scene.height / 72.0), dpi=72)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, scene.width)
    ax.set_ylim(scene.height, 0)
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), scene.width, scene.height, facecolor="#ffffff", edgecolor="none", zorder=-10))

    items = [it for _, group in scene.grouped() for it in group]
    for it in items:
        if isinstance(it, Rect):
            if it.w >= scene.width - 0.5 and it.style.fill == "#ffffff":
                continue
            ax.add_patch(Rectangle((it.x, it.y), it.w, it.h, facecolor=it.style.fill or "none",
                                   edgecolor=it.style.stroke or "none", linewidth=it.style.lw,
                                   linestyle=(0, it.style.dash) if it.style.dash else "solid",
                                   joinstyle="round", zorder=2))
        elif isinstance(it, Ellipse):
            ax.add_patch(MEllipse((it.cx, it.cy), it.rx * 2, it.ry * 2, facecolor=it.style.fill or "none",
                                  edgecolor=it.style.stroke or "none", linewidth=it.style.lw))
        elif isinstance(it, Poly):
            ax.add_patch(Polygon(it.pts, closed=it.closed, facecolor=it.style.fill or "none",
                                 edgecolor=it.style.stroke or "none", linewidth=it.style.lw,
                                 joinstyle="round"))
        elif isinstance(it, Path):
            xs = [p[0] for p in it.pts]
            ys = [p[1] for p in it.pts]
            ax.plot(xs, ys, color=it.style.stroke or "#000000", linewidth=it.style.lw,
                    linestyle=(0, it.style.dash) if it.style.dash else "solid",
                    solid_capstyle="round", solid_joinstyle="round", zorder=1)
            if it.arrow_end and len(it.pts) >= 2:
                tri = arrow_head(it.pts[-1], it.pts[-2])
                ax.add_patch(Polygon(tri, closed=True, facecolor=it.style.stroke, edgecolor="none", zorder=3))
            if it.arrow_start and len(it.pts) >= 2:
                tri = arrow_head(it.pts[0], it.pts[1])
                ax.add_patch(Polygon(tri, closed=True, facecolor=it.style.stroke, edgecolor="none", zorder=3))
        elif isinstance(it, Text):
            ax.text(it.x, it.y, it.s, fontproperties=FP, fontsize=it.size, color=it.color,
                    ha={"start": "left", "middle": "center", "end": "right"}[it.anchor],
                    va="baseline", fontweight="bold" if it.weight == "bold" else "normal", zorder=5)

    fig.savefig(path, format="pdf", dpi=72, facecolor="white")
    plt.close(fig)
