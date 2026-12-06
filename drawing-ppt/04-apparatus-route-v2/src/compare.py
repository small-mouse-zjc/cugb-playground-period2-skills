"""Compose the no-skill / with-skill side-by-side comparison figure."""
from __future__ import annotations

import json

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["pdf.fonttype"] = 42
import matplotlib.pyplot as plt
import matplotlib.image as mpimg
from fonts import find_font
from matplotlib.font_manager import FontProperties
_FP = FontProperties(fname=find_font()) if find_font() else FontProperties()


def compose(left_png: str, right_png: str, out_png: str, report: dict, diff_lines: list[str]):
    fig = plt.figure(figsize=(16.2, 7.4), dpi=140)
    gs = fig.add_gridspec(2, 2, height_ratios=[1, 0.16], hspace=0.04, wspace=0.02)
    for i, (path, cap) in enumerate([(left_png, "A  不加载 skill（脚本化基线）"), (right_png, "B  加载 skill（IR → 布图 → 自检）")]):
        ax = fig.add_subplot(gs[0, i])
        ax.imshow(mpimg.imread(path))
        ax.axis("off")
        ax.set_title(cap, fontsize=13, loc="left", pad=6, fontproperties=_FP)
    ax = fig.add_subplot(gs[1, :])
    ax.axis("off")
    txt = (f"结构化中间表示：实体 {report['counts']['entities']} · 连接 {report['counts']['connections']} · "
           f"步骤 {report['counts']['steps']} · 流向 {report['counts']['flows']} · 阶段 {report['counts']['stages']}    |    "
           f"自检：{report['passed']}/{report['total']} 通过（{report['status']}）\n" + "    ".join(diff_lines))
    ax.text(0.005, 0.72, txt, fontsize=9.0, va="top", wrap=True, fontproperties=_FP)
    fig.savefig(out_png, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
