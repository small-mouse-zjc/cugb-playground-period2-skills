"""figure layer: draw slide-ready charts / schematics from declared figure specs.

Every figure must come from somewhere: either a vector extracted from the source
PDF, or a spec in case.json that names its data and its locator in the paper.
Nothing here invents numbers; if a spec has no values, the figure is skipped and
the page falls back to text only.
"""
from __future__ import annotations

import os
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

CJK = "Microsoft YaHei"
INK = "#1A1F26"
SUB = "#5B6472"
ACCENT = "#1D4E89"
ACCENT2 = "#0F766E"
WARN = "#A96500"
RULE = "#D5DAE1"
BG = "#F7F9FB"

CHEM = re.compile(r"(?<![A-Za-z])((?:[A-Z][a-z]?)(\d+))(?![a-z])")


def mpl(s: str) -> str:
    """chemical subscripts for matplotlib mathtext."""
    return CHEM.sub(lambda m: "%s$_%s$" % (m.group(1)[:-len(m.group(2))], m.group(2)), s)


plt.rcParams.update({
    "font.family": CJK,
    "axes.unicode_minus": False,
    "mathtext.fontset": "dejavusans",
    "axes.edgecolor": RULE,
    "axes.labelcolor": INK,
    "text.color": INK,
    "xtick.color": SUB,
    "ytick.color": SUB,
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
})


def _frame(ax, ylabel=None):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(RULE)
        ax.spines[side].set_linewidth(1.0)
    ax.tick_params(length=0, labelsize=11)
    if ylabel:
        ax.set_ylabel(mpl(ylabel), fontsize=12, color=SUB)


def _title(fig, caption):
    fig.text(0.012, 0.965, mpl(caption), fontsize=13.5, color=INK, weight="bold", va="top")


def bar(spec, path):
    labels = [mpl(x) for x in spec["labels"]]
    series = spec["series"]
    n = len(series)
    width = 0.72 / n
    fig, ax = plt.subplots(figsize=(7.4, 4.5))
    fig.subplots_adjust(left=0.11, right=0.985, top=0.95, bottom=0.13)
    for i, s in enumerate(series):
        xs = [j + (i - (n - 1) / 2) * width for j in range(len(labels))]
        color = ACCENT if i == 0 else ACCENT2
        bars = ax.bar(xs, s["values"], width=width * 0.92, color=color,
                      label=mpl(s["name"]), zorder=3)
        for b, v in zip(bars, s["values"]):
            ax.text(b.get_x() + b.get_width() / 2, v, ("%g" % v),
                    ha="center", va="bottom", fontsize=10.5, color=INK)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, fontsize=11.5)
    ax.grid(axis="y", color=RULE, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    _frame(ax, spec.get("ylabel"))
    if spec.get("ylim"):
        ax.set_ylim(*spec["ylim"])
    if n > 1:
        ax.legend(frameon=False, fontsize=11, loc="upper right", ncol=n)
    fig.savefig(path, dpi=210)
    plt.close(fig)


def line(spec, path):
    fig, ax = plt.subplots(figsize=(7.4, 4.5))
    fig.subplots_adjust(left=0.11, right=0.985, top=0.95, bottom=0.14)
    for i, s in enumerate(spec["series"]):
        color = ACCENT if i == 0 else ACCENT2
        ax.plot(spec["x"], s["values"], color=color, linewidth=2.2,
                marker="o", markersize=4.5, label=mpl(s["name"]), zorder=3)
        ax.text(spec["x"][-1], s["values"][-1], " %g" % s["values"][-1],
                fontsize=10.5, color=color, va="center")
    ax.set_xticks(spec["x"])
    ax.grid(color=RULE, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    _frame(ax, spec.get("ylabel"))
    ax.set_xlabel(mpl(spec.get("xlabel", "")), fontsize=12, color=SUB)
    if len(spec["series"]) > 1:
        ax.legend(frameon=False, fontsize=11, loc="lower left")
    fig.savefig(path, dpi=210)
    plt.close(fig)


def flow(spec, path):
    steps = spec["steps"]
    fig, ax = plt.subplots(figsize=(7.4, 4.5))
    fig.subplots_adjust(left=0.01, right=0.99, top=0.97, bottom=0.02)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.axis("off")
    n = len(steps)
    h = 1.55
    gap = (8.4 - n * h) / max(1, n - 1) if n > 1 else 0
    top = 8.2
    for i, st in enumerate(steps):
        y = top - i * (h + gap) - h
        ax.add_patch(FancyBboxPatch((0.55, y), 8.9, h,
                                    boxstyle="round,pad=0,rounding_size=0.12",
                                    facecolor=BG, edgecolor=RULE, linewidth=1.0))
        ax.add_patch(Rectangle((0.55, y), 0.10, h, facecolor=ACCENT if i % 2 == 0 else ACCENT2,
                               edgecolor="none"))
        ax.text(1.05, y + h / 2, "%d" % (i + 1), fontsize=15, color=SUB, va="center")
        ax.text(1.72, y + h * 0.66, mpl(st["name"]), fontsize=14, color=INK,
                va="center", weight="bold")
        ax.text(1.72, y + h * 0.28, mpl(st.get("detail", "")), fontsize=11.5, color=SUB, va="center")
        if i < n - 1:
            ax.add_patch(FancyArrowPatch((5.0, y - 0.02), (5.0, y - gap + 0.02),
                                         arrowstyle="-|>", mutation_scale=13,
                                         color=SUB, linewidth=1.2))
    fig.savefig(path, dpi=210)
    plt.close(fig)


BUILDERS = {"bar": bar, "line": line, "flow": flow}


def build(specs, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    made, skipped = {}, []
    for sp in specs or []:
        fn = BUILDERS.get(sp.get("type"))
        kind = sp.get("type")
        has_data = ((kind == "bar" and sp.get("labels") and sp.get("series"))
                    or (kind == "line" and sp.get("x") and sp.get("series"))
                    or (kind == "flow" and sp.get("steps")))
        if not fn or not has_data or not sp.get("caption"):
            skipped.append({"id": sp.get("id"), "reason": "未声明可绘制数据"})
            continue
        path = os.path.join(out_dir, "fig_%s.png" % sp["id"])
        fn(sp, path)
        made[sp["id"]] = path
    return made, skipped
