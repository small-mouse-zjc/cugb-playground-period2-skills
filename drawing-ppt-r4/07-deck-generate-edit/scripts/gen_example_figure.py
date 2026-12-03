# -*- coding: utf-8 -*-
"""现场生成示例用图（不随包分发二进制）。

四张图：制备流程、转化率对比、50 h 稳定性、积碳与粒径。
字体分工：数字与西文走 Times New Roman，中文回落到微软雅黑；
化学式直接用 Times 自带的下标字形（₂₃₄），不依赖 mathtext。
用法：python gen_example_figure.py --out <图片目录>
"""
from __future__ import annotations

import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

INK, SUB, RULE = "#1A1F26", "#5B6472", "#D5DAE1"
GRID, ACC, ACC2, PAPER = "#E7EBF0", "#1D4E89", "#0F766E", "#FFFFFF"

plt.rcParams["font.family"] = ["Times New Roman", "Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["axes.linewidth"] = 0.8

W, H = 5.96, 3.63          # 与页面图框 5.96 x 3.63 英寸一致
DPI = 260                   # 1550 x 944 px
FAM_A = "Ni/CeO₂-Al₂O₃"
FAM_B = "Ni/Al₂O₃"


def _canvas():
    fig = plt.figure(figsize=(W, H), dpi=DPI)
    fig.patch.set_facecolor(PAPER)
    return fig


def _clean(ax, grid_axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(RULE)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.7, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(colors=SUB, labelsize=9.5, length=2.5, width=0.8, pad=3)


def _save(fig, outdir, name):
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, name)
    fig.savefig(path, facecolor=PAPER, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    return path


# ---------------------------------------------------------------- 1 流程
def fig_process(outdir):
    steps = [
        ("1", "Ce 浸渍", "等体积浸渍 γ-Al₂O₃，静置 4 h", ACC),
        ("2", "干燥焙烧", "110 °C / 12 h → 550 °C / 4 h，CeO₂ 8.0 wt%", ACC2),
        ("3", "Ni 二次浸渍", "Ni 浸渍固定 5.0 wt%，同样干燥焙烧", ACC),
        ("4", "还原活化", "750 °C、10% H₂/Ar，2 h", ACC2),
    ]
    fig = _canvas()
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")

    x0, bw, bh, gap, pad = 0.26, W - 0.52, 0.70, 0.15, 0.24
    for i, (no, title, body, color) in enumerate(steps):
        y = H - pad - bh - i * (bh + gap)
        ax.add_patch(FancyBboxPatch((x0, y), bw, bh,
                                    boxstyle="round,pad=0,rounding_size=0.05",
                                    facecolor="#F7F9FB", edgecolor=RULE, linewidth=0.8))
        ax.add_patch(plt.Rectangle((x0, y), 0.042, bh, facecolor=color, edgecolor="none"))
        ax.text(x0 + 0.13, y + bh * 0.55, no, fontsize=11.0, color="#9AA3B0",
                ha="left", va="center")
        ax.text(x0 + 0.36, y + bh * 0.68, title, fontsize=10.6, color=INK,
                ha="left", va="center")
        ax.text(x0 + 0.36, y + bh * 0.27, body, fontsize=8.9, color=SUB,
                ha="left", va="center")
        if i < len(steps) - 1:
            ax.annotate("", xy=(W / 2, y - gap + 0.012), xytext=(W / 2, y - 0.012),
                        arrowprops=dict(arrowstyle="-|>", color="#8A94A6",
                                        lw=1.0, shrinkA=0, shrinkB=0))
    return _save(fig, outdir, "fig_process.png")


# ---------------------------------------------------------------- 2 转化率
def fig_bar(outdir):
    fig = _canvas()
    ax = fig.add_axes([0.105, 0.155, 0.855, 0.725])
    groups = ["甲烷转化率", "二氧化碳转化率"]
    a = [71.2, 78.5]
    b = [63.5, 68.1]
    pos = [0.0, 1.0]
    width = 0.30

    ax.bar([p - 0.17 for p in pos], a, width=width, color=ACC, label=FAM_A, zorder=3)
    ax.bar([p + 0.17 for p in pos], b, width=width, color=ACC2, label=FAM_B, zorder=3)
    for p, v in zip([p - 0.17 for p in pos], a):
        ax.text(p, v + 1.6, "%.1f" % v, ha="center", va="bottom", fontsize=9.5, color=INK)
    for p, v in zip([p + 0.17 for p in pos], b):
        ax.text(p, v + 1.6, "%.1f" % v, ha="center", va="bottom", fontsize=9.5, color=INK)

    ax.set_xticks(pos)
    ax.set_xticklabels(groups, fontsize=10.5, color=INK)
    ax.tick_params(axis="x", length=0)
    ax.set_xlim(-0.52, 1.52)
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel("转化率 / %", fontsize=10.5, color=INK, labelpad=6)
    _clean(ax)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.15), ncol=2,
              frameon=False, fontsize=9, handlelength=1.0, handleheight=0.9,
              columnspacing=1.4, handletextpad=0.5)
    return _save(fig, outdir, "fig_bar.png")


# ---------------------------------------------------------------- 3 稳定性
def fig_stability(outdir):
    fig = _canvas()
    ax = fig.add_axes([0.11, 0.15, 0.815, 0.735])
    t = [0, 10, 20, 30, 40, 50]
    a = [71.2, 70.9, 70.5, 70.1, 69.8, 69.3]
    b = [62.4, 60.1, 57.6, 55.2, 52.9, 50.9]

    ax.plot(t, a, color=ACC, linewidth=1.8, marker="o", markersize=4.2,
            markerfacecolor=ACC, markeredgecolor="white", markeredgewidth=0.8,
            label=FAM_A, zorder=3)
    ax.plot(t, b, color=ACC2, linewidth=1.8, marker="o", markersize=4.2,
            markerfacecolor=ACC2, markeredgecolor="white", markeredgewidth=0.8,
            label=FAM_B, zorder=3)

    ax.annotate("%.1f" % a[-1], xy=(50, a[-1]), xytext=(7, 1), textcoords="offset points",
                va="center", ha="left", fontsize=9.5, color=ACC)
    ax.annotate("%.1f" % b[-1], xy=(50, b[-1]), xytext=(7, 1), textcoords="offset points",
                va="center", ha="left", fontsize=9.5, color=ACC2)

    ax.set_xlabel("运行时间 / h", fontsize=10.5, color=INK, labelpad=5)
    ax.set_ylabel("甲烷转化率 / %", fontsize=10.5, color=INK, labelpad=6)
    ax.set_xlim(-2, 56)
    ax.set_ylim(48, 74)
    ax.set_xticks(t)
    ax.set_yticks([50, 55, 60, 65, 70])
    _clean(ax)
    ax.legend(loc="lower left", frameon=False, fontsize=9,
              handlelength=1.8, handletextpad=0.5, borderaxespad=0.2)
    return _save(fig, outdir, "fig_stability.png")


# ---------------------------------------------------------------- 4 积碳与粒径
def fig_carbon(outdir):
    fig = _canvas()
    ax = fig.add_axes([0.105, 0.245, 0.855, 0.635])
    groups = ["积碳量 / wt%", "Ni 粒径 / nm"]
    a = [2.1, 4.8]
    b = [6.4, 11.2]
    pos = [0.0, 1.0]
    width = 0.30

    ax.bar([p - 0.17 for p in pos], a, width=width, color=ACC, label=FAM_A, zorder=3)
    ax.bar([p + 0.17 for p in pos], b, width=width, color=ACC2, label=FAM_B, zorder=3)
    for p, v in zip([p - 0.17 for p in pos], a):
        ax.text(p, v + 0.30, "%.1f" % v, ha="center", va="bottom", fontsize=9.5, color=INK)
    for p, v in zip([p + 0.17 for p in pos], b):
        ax.text(p, v + 0.30, "%.1f" % v, ha="center", va="bottom", fontsize=9.5, color=INK)

    ax.set_xticks(pos)
    ax.set_xticklabels(groups, fontsize=10.5, color=INK)
    ax.tick_params(axis="x", length=0)
    ax.set_xlim(-0.52, 1.52)
    ax.set_ylim(0, 13.2)
    ax.set_yticks([0, 2, 4, 6, 8, 10, 12])
    _clean(ax)
    # 图例压在图框下方，避免与 11.2 的数值标签抢位置
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.155), ncol=2,
              frameon=False, fontsize=9, handlelength=1.0, handleheight=0.9,
              columnspacing=1.4, handletextpad=0.5)
    return _save(fig, outdir, "fig_carbon.png")


def build_all(outdir):
    return [fig_process(outdir), fig_bar(outdir),
            fig_stability(outdir), fig_carbon(outdir)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="图片输出目录")
    args = ap.parse_args(argv)
    for p in build_all(os.path.abspath(args.out)):
        print(p, os.path.getsize(p))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
