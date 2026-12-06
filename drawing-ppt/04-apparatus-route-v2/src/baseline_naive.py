"""Control condition: what a no-skill run produces from the same raw files.

It is deliberately *not* built on the IR: it scans the prose line by line, draws
one box per bullet, and chains the boxes with plain arrows.  It therefore keeps
the naive failure modes this skill targets (no ports, no numbering, units that
only exist in the JSON disappear, arrows not tied to any recorded connection,
no legend, no provenance).  It exists as an honest, scripted baseline for the
side-by-side figure; it is not a recording of an actual base-agent session.
"""
from __future__ import annotations

import re

from scene import INK, MUTED, Style, Scene

W, H = 1191.0, 842.0


def build_baseline(task_text: str, case: dict | None) -> Scene:
    sc = Scene(W, H, "实验装置图（无 skill 基线）")
    sc.rect(0, 0, W, H, Style(fill="#ffffff", stroke=None))
    sc.text(34, 40, "实验装置图", size=15, weight="bold")
    sc.text(34, 54, "（基线：直接按正文逐行排列，未做结构化解析）", size=6.6, color=MUTED)

    lines = [l.strip(" -*•\t") for l in task_text.splitlines() if len(l.strip()) > 6]
    lines = [re.sub(r"^#+\s*", "", l) for l in lines][:22]
    if not lines:
        lines = ["（task.md 无可排版文本）"]

    bw, bh, gap = 360.0, 30.0, 22.0
    cols = 2
    per_col = (len(lines) + cols - 1) // cols
    for i, line in enumerate(lines):
        c, r = divmod(i, per_col)
        x = 34 + c * (bw + 120)
        y = 84 + r * (bh + gap)
        sc.rect(x, y, bw, bh, Style(fill="#f4f5f6", stroke="#9aa4ab", lw=0.8))
        txt = line if len(line) <= 30 else line[:29] + "…"
        sc.text(x + 8, y + bh / 2 + 2.6, txt, size=7.0)
        if r < per_col - 1 and i + per_col < len(lines):
            sc.path([(x + bw / 2, y + bh), (x + bw / 2, y + bh + gap - 2)], Style(stroke=INK, lw=0.8), arrow_end=True)
    sc.text(34, H - 26, "结果：部件名称多为整句截断，管路方向、接口、编号与图例缺失；JSON 中独有的单元不会出现。",
            size=6.4, color="#a33b3b")
    return sc
