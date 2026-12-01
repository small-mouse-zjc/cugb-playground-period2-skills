# -*- coding: utf-8 -*-
"""生成 07 题示例用的流程图（化学式下标用 mathtext，避免栅格后丢下标）。"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "Noto Sans SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

INK, SUB, RULE = "#1A1F26", "#5B6472", "#D5DAE1"
ACC, ACC2, PAPER = "#1D4E89", "#0F766E", "#FFFFFF"

STEPS = [
    ("1", "Ce 浸渍", r"$\mathrm{Ce(NO_3)_3}$ 等体积浸渍 $\gamma$-$\mathrm{Al_2O_3}$，静置 4 h", ACC),
    ("2", "干燥焙烧", r"110 $^\circ$C / 12 h $\rightarrow$ 550 $^\circ$C / 4 h，$\mathrm{CeO_2}$ 8.0 wt%", ACC2),
    ("3", "Ni 二次浸渍", r"$\mathrm{Ni(NO_3)_2}$ 浸渍，Ni 固定 5.0 wt%，同样干燥焙烧", ACC),
    ("4", "还原活化", r"750 $^\circ$C、10% $\mathrm{H_2}$/Ar，2 h", ACC2),
]

W, H = 7.2, 5.4
fig = plt.figure(figsize=(W, H), dpi=210)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, W)
ax.set_ylim(0, H)
ax.axis("off")
ax.add_patch(plt.Rectangle((0, 0), W, H, facecolor=PAPER, edgecolor="none"))

x0, bw, bh = 0.42, W - 0.84, 0.86
for i, (no, title, body, color) in enumerate(STEPS):
    y = H - 0.62 - bh - i * (bh + 0.30)
    ax.add_patch(FancyBboxPatch((x0, y), bw, bh, boxstyle="round,pad=0,rounding_size=0.06",
                                facecolor="#F7F9FB", edgecolor=RULE, linewidth=0.9))
    ax.add_patch(plt.Rectangle((x0, y), 0.055, bh, facecolor=color, edgecolor="none"))
    ax.text(x0 + 0.16, y + bh * 0.55, no, fontsize=13, color="#9AA3B0",
            ha="left", va="center")
    ax.text(x0 + 0.44, y + bh * 0.66, title, fontsize=13.5, color=INK,
            ha="left", va="center", fontweight="bold")
    ax.text(x0 + 0.44, y + bh * 0.28, body, fontsize=10.6, color=SUB,
            ha="left", va="center")
    if i < len(STEPS) - 1:
        ax.annotate("", xy=(W / 2, y - 0.26), xytext=(W / 2, y - 0.06),
                    arrowprops=dict(arrowstyle="-|>", color="#8A94A6", lw=1.1,
                                    shrinkA=0, shrinkB=0))

dst = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples", "fig_process.png")
dst = os.path.abspath(dst)
fig.savefig(dst, facecolor=PAPER)
plt.close(fig)
print(dst, os.path.getsize(dst))
