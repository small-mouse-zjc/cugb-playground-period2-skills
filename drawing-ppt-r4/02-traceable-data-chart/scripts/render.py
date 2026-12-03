#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染层：图型模型 → 分层 SVG → 矢量 PDF → 300dpi PNG。

三条和第 1 题一致的硬规矩：
1. **文字是文字**（SVG `<text>`、PDF 真字形、PNG 真字体），不转曲、不成图；
2. **几何先算定**：绘图区、刻度、图例、每个图元的像素位置都在 `layout_plot()` 里算死，
   三个渲染器只照着画，不各自估坐标；
3. **文字绝不压框**：所有文字与轴框/图例框之间留 ≥5pt 净空，由 `checks.py` 校验。

额外一条本题特有的：每个图元的像素位置要留在 `geo["marks"]` 里，
好让 `checks.py` 拿它**反算**回数值，和源数据单元格对账。
"""

import io
import math

import axes
import chart as C
import textkit as T

FONT_STACK = "'Noto Sans SC','Source Han Sans SC','Microsoft YaHei','PingFang SC',sans-serif"

INK = "#1a2430"
MUTED = "#5b6b7a"
AXIS = "#333f4a"
GRID = "#dde3e9"
PLOT_BG = "#ffffff"
CLEAR = 5.0          # 文字与框线的最小净空（pt）


def _rgb(h):
    h = (h or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _mix(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    r = [(a[i] + (b[i] - a[i]) * t) for i in range(3)]
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in r)


C_LO, C_HI = "#f2f7fb", "#0b4a8f"


def lum(color):
    """相对亮度：决定格子里的数字该用白字还是深字，不能靠猜。"""
    r, g, b = _rgb(color)
    return 0.299 * r + 0.587 * g + 0.114 * b


def ramp_t(v, lo, hi, log=False):
    """数值 → 色阶位置 0..1。对数色阶时按数量级摊，而不是按绝对值。"""
    if hi == lo:
        return 0.0
    if log and lo > 0 and v > 0:
        return (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    return (v - lo) / (hi - lo)


def ramp_v(t, lo, hi, log=False):
    """色阶位置 → 数值。热图反算走这条路：从画出来的颜色回到源数据。"""
    if log and lo > 0:
        return 10 ** (math.log10(lo) + t * (math.log10(hi) - math.log10(lo)))
    return lo + t * (hi - lo)


def ramp_t_from_color(color, c_lo=C_LO, c_hi=C_HI):
    """从画出来的颜色反解色阶位置（取 R 通道，两端差最大，抗舍入）。"""
    a, b = _rgb(c_lo), _rgb(c_hi)
    if abs(b[0] - a[0]) < 1e-9:
        return 0.0
    t = (_rgb(color)[0] - a[0]) / (b[0] - a[0])
    return min(1.0, max(0.0, t))


def _fmt_val(v):
    """色阶端点的数字：跨量级用科学计数，否则按有效位收一收。"""
    if v is None:
        return ""
    a = abs(v)
    if a and (a >= 1e4 or a < 1e-2):
        return "%.1e" % v
    if a >= 100:
        return "%g" % round(v, 0)
    return "%g" % round(v, 3)


# ---------------------------------------------------------------- 图例几何

def legend_geom(mdl, font, x0, y0, max_w=720):
    """图例条带：热图给色阶条，其余给"色块 + 系列名"。"""
    row_h = font + 12
    items, cx, cy, row = [], x0, y0, 0
    if mdl["chart_type"] == "heatmap":
        w = 132.0
        bar_h = 10.0
        title_y = y0 + font * 0.95                      # 色阶名：色条正上方
        bar_cy = title_y + 9 + bar_h / 2.0              # 色条中心
        # 端点数字压在色条下面，留够字号高度 + 6pt 净空（压框检查按 5pt 判）
        lab_y = bar_cy + bar_h / 2.0 + (font - 2) * 0.86 + 6.0
        items.append({"kind": "ramp", "x0": cx, "x1": cx + w, "y": bar_cy,
                      "title_y": title_y, "lab_y": lab_y, "bar_h": bar_h})
        return {"items": items, "rows": 1, "row_h": row_h, "x0": x0,
                "y0": y0, "y1": lab_y + 4, "width": w}
    for s in mdl["series"]:
        tw = T.text_w(s["name"], font - 2)
        need = 26 + 8 + tw
        if cx > x0 and cx + need > max_w:
            row += 1
            cx = x0
        ym = y0 + row * row_h + row_h / 2.0
        items.append({"kind": "swatch", "color": s["color"], "label": s["name"],
                      "x0": cx, "x1": cx + 22, "y": ym,
                      "tx": cx + 30, "ty": ym + (font - 2) * 0.35})
        cx += need + 22
    rows = row + 1 if mdl["series"] else 0
    return {"items": items, "rows": rows, "row_h": row_h, "x0": x0, "y0": y0,
            "y1": y0 + rows * row_h, "width": (cx - 22 - x0) if items else 0}


# ---------------------------------------------------------------- 布局

def _make_scale(lo, hi, log=False, target=6, snap=True):
    """造一根轴。snap=True 时把范围对齐到刻度整值，刻度就不会跑到框外面去；
    snap=False 用于作者显式指定了范围（编辑操作 set_range），此时范围一个数都不许动。

    返回 (Scale, 刻度值列表)。刻度文本由 Scale.fmt 出。
    """
    if log:
        sc = axes.Scale(max(lo, 1e-12), hi, 0, 1, log=True)
        lo_v, hi_v = 10 ** sc.lo, 10 ** sc.hi
        ticks = [v for v in sc.ticks(target) if lo_v * 0.999 <= v <= hi_v * 1.001]
        return sc, (ticks or [lo_v, hi_v])
    vals, _a, _b = axes.nice_ticks(lo, hi, target)
    if not snap:
        keep = [v for v in vals if lo - 1e-9 <= v <= hi + 1e-9]
        return axes.Scale(lo, hi, 0, 1), (keep or [lo, hi])
    return axes.Scale(_a, _b, 0, 1), vals


def _frame_rects(geo):
    """绘图区边框：断轴时拆成上下两个框，中间那条边就是断口。"""
    p = geo["plot"]
    if geo.get("bands"):
        return [(p["x0"], y0, p["x1"], y1) for (y0, y1) in geo["bands"]]
    return [(p["x0"], p["y0"], p["x1"], p["y1"])]


def _break_marks(geo):
    """断口的两道斜杠：上段下沿、下段上沿各一道，左右轴都画。"""
    p = geo["plot"]
    b = geo.get("bands") or []
    if len(b) < 2:
        return []
    out = []
    for y in (b[0][1], b[1][0]):
        for x in (p["x0"], p["x1"]):
            out.append((x - 5.0, y - 3.2, x + 5.0, y + 3.2))
    return out


def _line_runs(pts):
    """折线切段：跨断口不连，实验值那一档（isolated）只标点不连线。"""
    runs, cur = [], []
    for m in pts:
        if m.get("isolated"):
            if cur:
                runs.append(cur)
            cur = []
            continue
        if cur and m.get("band") != cur[-1].get("band"):
            runs.append(cur)
            cur = []
        cur.append(m)
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) >= 2]


def layout_plot(mdl, style=None):
    """算死所有几何，返回 geo。"""
    st = dict(mdl.get("style") or {})
    if style:
        st.update(style)
    base = int(st.get("font") or 12)
    f_tick, f_lab, f_title = base - 2, base - 1, base + 3
    margin = 30
    chart_type = mdl["chart_type"]
    geo_ramp = {"lo": 0.0, "hi": 0.0, "log": False, "c_lo": C_LO, "c_hi": C_HI}

    # ---- 1) 轴范围（双轴时左右各算各的）
    xmin, xmax, ymin, ymax = C.bounds(mdl)
    logy = bool(mdl["y"].get("log")) or bool(st.get("logy"))
    if chart_type == "heatmap":
        vals = [m["yval"] for s in mdl["series"] for m in s["marks"]]
        ymin, ymax = (min(vals), max(vals)) if vals else (0.0, 1.0)
    dual = bool(mdl.get("dual_axis")) and chart_type != "heatmap"
    if dual:
        lv, rv = C.side_values(mdl, "left"), C.side_values(mdl, "right")
        if not lv or not rv:                 # 某一侧没数据就不做双轴
            dual = False
        else:
            ymin, ymax = min(lv), max(lv)
    ylo, yhi = (ymin, ymax) if ymin is not None else (0.0, 1.0)

    def _forced(key):
        v = mdl.get(key)
        try:
            return (float(v[0]), float(v[1])) if isinstance(v, (list, tuple)) and len(v) == 2 else None
        except (TypeError, ValueError):
            return None

    fl, fr = _forced("range_left"), _forced("range_right")
    if chart_type == "bar" and fl is None:
        # 柱状图基线必须落在 0：截断轴会放大组间差异（作者显式指定范围时听作者的）
        ylo = 0.0 if (ymin is None or ymin >= 0) else ylo
    if fl:
        ylo, yhi = fl
    if mdl.get("bar_labels") and chart_type == "bar" and fl is None and yhi > ylo:
        # 柱顶要写字，顶上留 8% 余量，否则最高的那根标签压着上边框
        yhi = yhi + (yhi - ylo) * 0.08
    brk = (mdl.get("break") or None) if not dual else None
    if brk:
        yscale = axes.BreakScale()
        ticks_y, tick_labels = [], []
    else:
        yscale, ticks_y = _make_scale(ylo, yhi, logy, 6, snap=fl is None)
        tick_labels = [yscale.fmt(v) for v in ticks_y]

    yscale_r, ticks_yr = None, []
    if dual:
        rlo, rhi = fr if fr else (min(rv), max(rv))
        yscale_r, ticks_yr = _make_scale(rlo, rhi, False, 6, snap=fr is None)
    tick_labels_r = [yscale_r.fmt(v) for v in ticks_yr] if dual else []

    # ---- 2) 横向：类别数或数值范围
    cats = []
    rows = []
    if chart_type == "heatmap":
        cats = mdl.get("cols") or []
        rows = mdl.get("rows") or []
    else:
        cats = list(dict.fromkeys([m.get("cat") for s in mdl["series"]
                                   for m in s["marks"] if m.get("cat") is not None]))
    xkind = (mdl["x"] or {}).get("kind", "cat")
    n_cat = max(1, len(cats))
    n_row = max(1, len(rows))
    # 类别带宽（px）。数值轴与热图用不到它，但必须先定住：
    # 早前这里漏赋值，热图一进来就在下面 tick_x 处 UnboundLocalError。
    band = 0.0
    plot_w_std = float(st.get("plot_w") or (460.0 if chart_type == "heatmap" else 420.0))
    if xkind == "num":
        xmin2 = xmin if xmin is not None else 0.0
        xmax2 = xmax if xmax is not None else 1.0
        xscale = axes.Scale(xmin2, xmax2, 0, 1, log=bool(st.get("logx")))
        ticks_x = xscale.ticks(6)
        xlabels = [xscale.fmt(v) for v in ticks_x]
    else:
        xscale = None
        ticks_x = []
        xlabels = cats
        if chart_type == "heatmap":
            band = plot_w_std / float(n_cat)   # 热图：一格宽 = 一个类别带宽

    # ---- 3) 边距（先按文字量算）
    ylab = mdl["y"]["label"] + ((" (%s)" % mdl["y"]["unit"]) if mdl["y"]["unit"] else "")
    xlab = mdl["x"]["label"] + ((" (%s)" % mdl["x"]["unit"]) if mdl["x"]["unit"] else "")
    if chart_type == "heatmap":
        # 热图左侧是行类别名，不是数值刻度
        tick_w = max([T.text_w(r or "", f_tick) for r in rows] or [20])
    else:
        tick_w = max([T.text_w(t, f_tick) for t in tick_labels] or [20])
    left = margin + f_lab + 8 + tick_w + 8
    if xkind == "num" or chart_type == "heatmap":
        plot_w = plot_w_std
        if chart_type == "heatmap":
            # 热图的列标签要挤在一格宽里，挤不下就转 -38 度
            longest = max([T.text_w(t or "", f_tick) for t in xlabels] or [10])
            rot_x = -38 if longest > band * 0.94 else 0
            bottom_labels = (min(longest, 90) * math.sin(math.radians(38))
                             + f_tick * math.cos(math.radians(38))) if rot_x else f_tick
            bottom_lab_h = bottom_labels
        else:
            rot_x = 0
            bottom_labels = max([T.text_w(t, f_tick) for t in xlabels] or [20])
            bottom_lab_h = f_tick
    else:
        # 类别轴：一个类别至少 44pt 才排得下标签
        band_min = float(st.get("band_min") or 46.0)
        plot_w = max(320.0, n_cat * band_min)
        band = plot_w / float(n_cat)
        longest = max([T.text_w(t or "", f_tick) for t in xlabels] or [10])
        rot_x = -38 if longest > band * 0.94 else 0
        bottom_labels = (min(longest, 90) * math.sin(math.radians(abs(rot_x)))
                         + f_tick * math.cos(math.radians(abs(rot_x)))) if rot_x else f_tick
        bottom_lab_h = bottom_labels
    # 右轴要占地方：刻度文字 + 轴标题，一个字都不许挤进绘图区
    tick_w_r = max([T.text_w(t, f_tick) for t in tick_labels_r] or [0])
    right = margin + ((f_lab + 8 + tick_w_r + 8) if dual else 0)
    title = mdl.get("title") or ""
    title_y = 26
    leg = legend_geom(mdl, base, margin, title_y + f_title + 10, max_w=plot_w + left)
    plot_top = leg["y1"] + (24 if leg["rows"] else 18) + f_title * 0.0
    plot_h = float(st.get("plot_h") or 250.0)
    plot_x0 = left
    plot_x1 = left + plot_w
    plot_y1 = plot_top + plot_h
    canvas_w = int(math.ceil(plot_x1 + right))
    canvas_h = int(math.ceil(plot_y1 + 8 + bottom_lab_h + 8 + base + margin * 0.7))

    # 标题不能被画布截断：按可用宽度逐级收字号，仍放不下才省略。
    # 早前固定 f_title，长中文标题会直接冲出右边界，既难看又触发不了压框检查。
    fig_t = mdl.get("figure_id") or ""
    avail_t = canvas_w - margin * 2 - (T.text_w(fig_t, max(8, f_title - 1)) + 24 if fig_t else 0)
    while f_title > max(9, f_tick) and T.text_w(title, f_title) > avail_t:
        f_title -= 1
    if T.text_w(title, f_title) > avail_t:
        title = T.ellipsis(title, f_title, avail_t)

    bands = []
    if brk:
        # 断轴：绘图区切成上下两块，中间留 26px 画断口
        g_lo, g_hi = float(brk["lo"]), float(brk["hi"])
        d_lo, d_hi = float(ylo), float(yhi)
        pad = (d_hi - d_lo) * 0.04
        lo_p = max(0.0, d_lo - pad) if d_lo >= 0 else d_lo - pad
        hi_p = d_hi + pad
        d_lo, d_hi = lo_p, hi_p
        gap_px = 26.0
        total = max(80.0, (plot_y1 - plot_top) - gap_px)
        up_share = (d_hi - g_hi) / max(1e-9, (d_hi - g_hi) + (g_lo - d_lo))
        h_up = total * up_share
        t0, t1 = plot_top, plot_top + h_up
        b0, b1 = t1 + gap_px, plot_y1
        yscale.set_parts([(axes.Scale(g_hi, d_hi, t0, t1), g_hi, d_hi),
                          (axes.Scale(d_lo, g_lo, b0, b1), d_lo, g_lo)])
        bands = [(t0, t1), (b0, b1)]
        ticks_y = yscale.ticks(6)
        tick_labels = [yscale.fmt(v) for v in ticks_y]
    else:
        yscale.p0, yscale.p1 = plot_top, plot_y1
    if yscale_r is not None:
        yscale_r.p0, yscale_r.p1 = plot_top, plot_y1
    if xscale is not None:
        # d2p 的约定是 "p0 对应上界、p1 对应下界"（纵轴口径）。
        # 横轴要反过来给：p0=右端、p1=左端，数值才会从左往右增大。
        xscale.p0, xscale.p1 = plot_x1, plot_x0

    def scale_of(s):
        return yscale_r if (dual and (s.get("axis") == "right")) else yscale

    # ---- 4) 图元落位
    base_val = 0.0 if (ylo <= 0 <= yhi) else ylo
    base_px = yscale.d2p(base_val)
    marks = []
    if chart_type in ("bar", "line", "scatter"):
        n_ser = max(1, len(mdl["series"]))
        if xscale is not None:
            centers = {None: None}
        elif chart_type == "heatmap":
            centers = {}
        else:
            centers = {c: plot_x0 + (i + 0.5) * band for i, c in enumerate(cats)}
        bw_inner = band * 0.76 if band else 0
        bw = bw_inner / n_ser if n_ser else 0
        for si, s in enumerate(mdl["series"]):
            ys = scale_of(s)
            b_px = ys.d2p(0.0 if ys.lo <= 0 <= ys.hi else ys.lo)
            for m in s["marks"]:
                if m.get("xval") is not None and xscale is not None:
                    px = xscale.d2p(m["xval"])
                else:
                    px = centers.get(m.get("cat"), plot_x0 + band / 2.0)
                py = ys.d2p(m["yval"])
                rec = {"id": m["id"], "series": s["name"], "color": s["color"],
                       "axis": s.get("axis") or "left",
                       "cat": m.get("cat"), "value_y": m["yval"],
                       "value_x": m.get("xval"), "src_y": m.get("src_y"),
                       "src_x": m.get("src_x"), "src_err": m.get("src_err"),
                       "row": m.get("row")}
                if brk:
                    rec["band"] = 0 if m["yval"] >= float(brk["hi"]) else 1
                if chart_type == "bar":
                    x0 = px - bw_inner / 2.0 + si * bw
                    rec.update({"kind": "bar", "x0": round(x0, 1), "x1": round(x0 + bw * 0.9, 1),
                                "y0": round(min(py, b_px), 1), "y1": round(max(py, b_px), 1),
                                "base_px": round(b_px, 1), "value_px_raw": round(py, 1)})
                else:
                    rec.update({"kind": "point", "cx": round(px, 1), "cy": round(py, 1)})
                if m.get("err"):
                    rec["err"] = m["err"]
                    rec["err_px"] = [round(ys.d2p(m["yval"] - m["err"]), 1),
                                     round(ys.d2p(m["yval"] + m["err"]), 1)]
                marks.append(rec)
    elif chart_type == "box":
        band = plot_w / float(max(1, len(cats)))
        for si, s in enumerate(mdl["series"]):
            for m in s["marks"]:
                ci = cats.index(m["cat"]) if m["cat"] in cats else 0
                cx = plot_x0 + (ci + 0.5) * band
                w = band * 0.44
                rec = {"id": m["id"], "kind": "box", "series": s["name"], "color": s["color"],
                       "cat": m["cat"], "cx": round(cx, 1),
                       "x0": round(cx - w / 2, 1), "x1": round(cx + w / 2, 1),
                       "y_q1": round(yscale.d2p(m["q1"]), 1),
                       "y_q3": round(yscale.d2p(m["q3"]), 1),
                       "y_med": round(yscale.d2p(m["med"]), 1),
                       "y_lo": round(yscale.d2p(m["lo"]), 1),
                       "y_hi": round(yscale.d2p(m["hi"]), 1),
                       "value_y": m["med"], "q1": m["q1"], "q3": m["q3"], "med": m["med"],
                       "src_y": m.get("src_y"), "n": m.get("n")}
                marks.append(rec)
    elif chart_type == "heatmap":
        rows = mdl.get("rows") or []
        nr, nc = max(1, len(rows)), max(1, len(cats))
        cw, ch = plot_w / nc, plot_h / nr
        rp_cfg = mdl.get("ramp") or {}
        ramp_log = bool(rp_cfg.get("log")) and ymin > 0 and ymax > ymin
        for s in mdl["series"]:
            for m in s["marks"]:
                ci = cats.index(m["col"]) if m["col"] in cats else 0
                ri = rows.index(m["row"]) if m["row"] in rows else 0
                t = ramp_t(m["yval"], ymin, ymax, ramp_log)
                marks.append({"id": m["id"], "kind": "cell", "series": s["name"],
                              "color": _mix("#f2f7fb", "#0b4a8f", t), "t": round(t, 6),
                              "x0": round(plot_x0 + ci * cw, 1),
                              "y0": round(plot_top + ri * ch, 1),
                              "x1": round(plot_x0 + (ci + 1) * cw, 1),
                              "y1": round(plot_top + (ri + 1) * ch, 1),
                              "value_y": m["yval"], "cat": m["col"], "row": m["row"],
                              "src_y": m["src_y"]})
        # 格子里的数值：小矩阵直接标出来，读图不用去猜色阶
        vtexts = [_fmt_val(m["value_y"]) for m in marks]
        fits = (bool(marks) and len(marks) <= 60
                and all(T.text_w(t, f_tick) <= cw - 12 for t in vtexts)
                and f_tick < ch * 0.55)
        if fits:
            for m, vtxt in zip(marks, vtexts):
                m["vtext"] = vtxt
                m["vx"] = round((m["x0"] + m["x1"]) / 2.0, 1)
                m["vy"] = round((m["y0"] + m["y1"]) / 2.0 + f_tick * 0.35, 1)
                m["vc"] = "#ffffff" if lum(m["color"]) < 0.55 else INK
        col = mdl.get("color") or mdl["y"]
        clab = col.get("label") or ""
        if col.get("unit"):
            clab = "%s (%s)" % (clab, col["unit"])
        leg["ramp"] = {"lo": ymin, "hi": ymax, "log": ramp_log,
                       "lo_t": _fmt_val(ymin), "hi_t": _fmt_val(ymax),
                       "mid_t": _fmt_val(math.sqrt(ymin * ymax)) if ramp_log else "",
                       "label": clab}
        geo_ramp = {"lo": ymin, "hi": ymax, "log": ramp_log,
                    "c_lo": "#f2f7fb", "c_hi": "#0b4a8f"}

    # ---- 5) 刻度像素
    if chart_type == "heatmap":
        # 热图纵轴是行类别：刻度落在每格中心，不是数值刻度
        cell_h = plot_h / float(n_row)
        lab_room = max(72.0, plot_x0 - margin - f_lab - 12)
        tick_px = [{"v": r, "label": T.ellipsis(r or "", f_tick, lab_room),
                    "py": round(plot_top + (i + 0.5) * cell_h, 1)}
                   for i, r in enumerate(rows)]
    else:
        tick_px = [{"v": v, "label": lab, "py": round(yscale.d2p(v), 1)}
                   for v, lab in zip(ticks_y, tick_labels)]
    if xscale is not None:
        tick_x = [{"v": v, "label": lab, "px": round(xscale.d2p(v), 1)}
                  for v, lab in zip(ticks_x, xlabels)]
    else:
        tick_x = []
        # 类别轴上一条标签最多占这么宽；转角度后可用宽度放宽
        avail = (band * 2.6) if (rot_x and band) else (band * 0.92 if band else 60)
        for i, c in enumerate(cats):
            tick_x.append({"v": c, "label": T.ellipsis(c or "", f_tick, avail),
                           "px": round(plot_x0 + (i + 0.5) * band, 1)})

    tick_px_r = [{"v": v, "label": lab, "py": round(yscale_r.d2p(v), 1)}
                 for v, lab in zip(ticks_yr, tick_labels_r)] if dual else []
    ylab_r = ""
    if dual:
        rs = next((s for s in mdl["series"] if s.get("axis") == "right"), None)
        if rs is not None:
            ylab_r = rs["name"] + ((" (%s)" % rs["unit"]) if rs.get("unit") else "")

    return {"width": canvas_w, "height": canvas_h,
            "plot": {"x0": plot_x0, "y0": plot_top, "x1": plot_x1, "y1": plot_y1},
            "bands": bands, "break": brk,
            "font": base, "f_tick": f_tick, "f_lab": f_lab, "f_title": f_title,
            "title": {"x": margin, "y": title_y, "text": title, "font": f_title,
                      "fig": mdl.get("figure_id") or ""},
            "legend": leg, "yscale": yscale, "xscale": xscale,
            "dual": dual, "yscale_r": yscale_r,
            "ticks_y": tick_px, "ticks_y_r": tick_px_r, "ticks_x": tick_x, "rot_x": rot_x,
            "right": {"x0": plot_x1, "tick_x": plot_x1 + 7,
                      "label_x": plot_x1 + 7 + tick_w_r + 8 + f_lab * 0.55,
                      "text": ylab_r},
            "grid": chart_type != "heatmap",   # 热图格子自带分隔线，不再叠网格
            "ramp": geo_ramp,
            "x_label": {"text": xlab, "x": (plot_x0 + plot_x1) / 2.0},
            "y_label": {"text": ylab, "x": margin + f_lab, "y": (plot_top + plot_y1) / 2.0},
            "marks": marks, "chart_type": chart_type,
            "base_px": round(base_px, 1), "cats": cats, "rows": rows}


# ---------------------------------------------------------------- SVG

def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _svg_text(x, y, s, size, color=INK, anchor="start", rot=0, weight=None):
    """一段文字：**旋转时锚点沿基线方向退**，不是沿水平方向退。

    早前竖排轴标题是 `rotate(rot, x - 宽/2, y)`：宽度减在水平上，可旋转之后
    水平位移变成了纵向位移，标题就整体偏了半条长度（PNG 那边更是把字序画反了）。
    这里与 PDF 用同一套：基线方向 (cos, sin)，锚点 = 给定点沿基线回退 off。
    """
    if not (s or "").strip():
        return ""
    segs = T.runs(s, size)
    total = T.text_w(s, size)
    if rot:
        total = T.v_total(s, size)     # 竖排要给汉字加字距，否则字贴字
    attrs = 'font-size="%.1f" fill="%s"' % (size, color)
    if weight:
        attrs += ' font-weight="%s"' % weight
    if rot:
        th = math.radians(rot)                 # 屏幕坐标：顺时针为正
        dx, dy = math.cos(th), math.sin(th)
        off = {"middle": total / 2.0, "end": total}.get(anchor, 0.0)
        sx, sy = x - dx * off, y - dy * off
        attrs += ' transform="rotate(%.1f %.1f %.1f)"' % (rot, sx, sy)
    else:
        sx, sy = T.anchor_x(x, total, anchor), y
    if len(segs) == 1 and abs(segs[0]["dy"]) < 1e-6 and not (rot and T.track_of(segs[0])):
        return '<text x="%.1f" y="%.1f" %s>%s</text>' % (sx, sy, attrs, esc(segs[0]["text"]))
    # 竖排要给汉字加字距：整段再拆成单字 tspan，否则 SVG 也贴着排
    if rot:
        chars = []
        for sg in segs:
            for ch in sg["text"]:
                one = {"text": ch, "size": sg["size"], "dy": sg["dy"], "kind": sg["kind"]}
                chars.append(one)
        segs = chars
    cur, parts = sx, []
    for sg in segs:
        parts.append('<tspan x="%.1f" y="%.1f" font-size="%.1f">%s</tspan>'
                     % (cur, sy + sg["dy"], sg["size"], esc(sg["text"])))
        cur += T.text_w(sg["text"], sg["size"]) + (T.track_of(sg) if rot else 0.0)
    return '<text %s>%s</text>' % (attrs, "".join(parts))


def svg(mdl, geo):
    W, H = geo["width"], geo["height"]
    p = geo["plot"]
    out = []
    a = out.append
    a('<?xml version="1.0" encoding="UTF-8"?>')
    a('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
      'font-family="%s">' % (W, H, W, H, FONT_STACK))
    a('<title>%s</title>' % esc(mdl.get("title") or "chart"))
    a('<desc>Data chart generated from tabular sources. Every mark carries a source cell '
      'reference in data_map.csv; geometry is reproducible by rerunning scripts/run.py.</desc>')

    # 标题
    t = geo["title"]
    a('<g id="layer-title">')
    a(_svg_text(t["x"], t["y"], t["text"], t["font"], INK, weight="600"))
    if t["fig"]:
        a(_svg_text(W - t["x"], t["y"], t["fig"], geo["font"] - 1, MUTED, "end"))
    a('</g>')

    # 图例
    a('<g id="layer-legend">')
    for it in geo["legend"]["items"]:
        if it["kind"] == "swatch":
            a('<rect x="%.1f" y="%.1f" width="%.1f" height="9" rx="2" fill="%s"/>'
              % (it["x0"], it["y"] - 4.5, it["x1"] - it["x0"], it["color"]))
            a(_svg_text(it["tx"], it["ty"], it["label"], geo["font"] - 2, MUTED))
        else:
            ramp = geo["legend"].get("ramp") or {}
            n = 40
            for i in range(n):
                c = _mix(C_LO, C_HI, i / float(n - 1))
                a('<rect x="%.2f" y="%.1f" width="%.2f" height="10" fill="%s"/>'
                  % (it["x0"] + (it["x1"] - it["x0"]) * i / n, it["y"] - 5,
                     (it["x1"] - it["x0"]) / n + 0.4, c))
            ly = it.get("lab_y", it["y"] + 18)
            a(_svg_text(it["x0"], ly, ramp.get("lo_t", ""), geo["f_tick"], MUTED))
            a(_svg_text(it["x1"], ly, ramp.get("hi_t", ""), geo["f_tick"], MUTED, "end"))
            if ramp.get("mid_t"):
                a(_svg_text((it["x0"] + it["x1"]) / 2.0, ly, ramp["mid_t"],
                            geo["f_tick"], MUTED, "middle"))
            a(_svg_text((it["x0"] + it["x1"]) / 2.0, it.get("title_y", it["y"] - 16),
                        ramp.get("label", ""), geo["f_tick"], MUTED, "middle"))
    a('</g>')

    # 网格 + 轴
    a('<g id="layer-axis">')
    if geo.get("grid", True):
        for g in geo["ticks_y"]:
            a('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="0.8"/>'
              % (p["x0"], g["py"], p["x1"], g["py"], GRID))
    for (rx0, ry0, rx1, ry1) in _frame_rects(geo):
        a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="%s" '
          'stroke-width="1"/>' % (rx0, ry0, rx1 - rx0, ry1 - ry0, AXIS))
    for (bx0, by0, bx1, by1) in _break_marks(geo):
        a('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.2"/>'
          % (bx0, by0, bx1, by1, AXIS))
    a('</g>')

    # 刻度文字
    a('<g id="layer-ticks">')
    for g in geo["ticks_y"]:
        a(_svg_text(p["x0"] - 7, g["py"] + geo["f_tick"] * 0.35, g["label"],
                    geo["f_tick"], MUTED, "end"))
    for g in geo["ticks_y_r"]:
        a('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="0.8"/>'
          % (p["x1"], g["py"], p["x1"] + 4, g["py"], AXIS))
        a(_svg_text(p["x1"] + 7, g["py"] + geo["f_tick"] * 0.35, g["label"],
                    geo["f_tick"], MUTED))
    for g in geo["ticks_x"]:
        if geo["rot_x"]:
            a(_svg_text(g["px"] - 2, p["y1"] + 10, g["label"], geo["f_tick"], MUTED,
                        "end", rot=geo["rot_x"]))
        else:
            a(_svg_text(g["px"], p["y1"] + 10 + geo["f_tick"], g["label"],
                        geo["f_tick"], MUTED, "middle"))
    a('</g>')

    # 轴标题
    a('<g id="layer-axislabel">')
    a(_svg_text(geo["y_label"]["x"], geo["y_label"]["y"], geo["y_label"]["text"],
                geo["f_lab"], INK, "middle", rot=-90))
    if geo.get("dual") and geo["right"]["text"]:
        a(_svg_text(geo["right"]["label_x"], geo["y_label"]["y"], geo["right"]["text"],
                    geo["f_lab"], INK, "middle", rot=90))
    a(_svg_text(geo["x_label"]["x"], H - 10, geo["x_label"]["text"], geo["f_lab"], INK, "middle"))
    a('</g>')

    # 图元
    a('<g id="layer-marks">')
    for m in geo["marks"]:
        k = m["kind"]
        if k == "bar":
            a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.9" '
              'stroke="%s" stroke-width="0.6"/>'
              % (m["x0"], m["y0"], m["x1"] - m["x0"], max(0.6, m["y1"] - m["y0"]),
                 m["color"], m["color"]))
            if (mdl.get("bar_labels") and (m["y1"] - m["y0"]) > 6
                    and (m["x1"] - m["x0"]) > 12):
                a(_svg_text((m["x0"] + m["x1"]) / 2.0, m["y0"] - 4,
                            _fmt_val(m.get("value_y")), geo["f_tick"], INK, "middle"))
        elif k == "point":
            a('<circle cx="%.1f" cy="%.1f" r="3.2" fill="%s" stroke="#ffffff" '
              'stroke-width="0.8"/>' % (m["cx"], m["cy"], m["color"]))
        elif k == "box":
            a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" fill-opacity="0.18" '
              'stroke="%s" stroke-width="1"/>'
              % (m["x0"], m["y_q3"], m["x1"] - m["x0"], max(1.0, m["y_q1"] - m["y_q3"]),
                 m["color"], m["color"]))
            a('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.6"/>'
              % (m["x0"], m["y_med"], m["x1"], m["y_med"], m["color"]))
            for yy in (m["y_lo"], m["y_hi"]):
                a('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1"/>'
                  % (m["cx"], m["y_q1"] if yy == m["y_lo"] else m["y_q3"], m["cx"], yy, m["color"]))
                a('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1"/>'
                  % (m["cx"] - 7, yy, m["cx"] + 7, yy, m["color"]))
        elif k == "cell":
            a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="#ffffff" '
              'stroke-width="0.6"/>' % (m["x0"], m["y0"], m["x1"] - m["x0"],
                                         m["y1"] - m["y0"], m["color"]))
            if m.get("vtext"):
                a(_svg_text(m["vx"], m["vy"], m["vtext"], geo["f_tick"], m["vc"], "middle"))
    a('</g>')

    # 折线（画在点下面，先画线再画点更好看，这里单独一层）
    lines = []
    for s in mdl["series"]:
        pts = [m for m in geo["marks"] if m.get("series") == s["name"] and m["kind"] == "point"]
        if len(pts) >= 2 and geo["chart_type"] == "line":
            for run in _line_runs(pts):
                d = "M " + " L ".join("%.1f,%.1f" % (m["cx"], m["cy"]) for m in run)
                lines.append('<path d="%s" fill="none" stroke="%s" stroke-width="1.6"/>'
                             % (d, s["color"]))
    if lines:
        a('<g id="layer-lines">' + "".join(lines) + '</g>')

    # 误差线
    errs = []
    for m in geo["marks"]:
        if m.get("err_px") and m["kind"] in ("bar", "point"):
            cx = (m["x0"] + m["x1"]) / 2.0 if m["kind"] == "bar" else m["cx"]
            y_lo, y_hi = sorted(m["err_px"])
            errs.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" '
                        'stroke-width="1.1"/>' % (cx, y_lo, cx, y_hi, INK))
            for yy in (y_lo, y_hi):
                errs.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" '
                            'stroke-width="1.1"/>' % (cx - 3.5, yy, cx + 3.5, yy, INK))
    if errs:
        a('<g id="layer-error">' + "".join(errs) + '</g>')
    a('</svg>')
    return "\n".join(out)


# ---------------------------------------------------------------- PDF

# STSong-Light(GB1) 里没有这几个符号，直接写会变成方框：换成等价 ASCII 写法
# 只替换 STSong-Light(Adobe-GB1) 真的缺字形的：实测 ℃℉‰≈－×±≤→ 都在，别乱换
# （早前把 ℃ 换成 "°C"，结果 ° 在 11pt 下几乎看不见，横轴写成"温度 ( ) C"）
PDF_SAFE = {"µ": "μ", "å": "a", "Å": "A", "\u00a0": " "}


def _pdf_hex(s):
    for k, v in PDF_SAFE.items():
        s = s.replace(k, v)
    return s.encode("utf-16-be").hex().upper()


def pdf(mdl, geo):
    W, H = geo["width"], geo["height"]
    ops = []

    def fill(c):
        r, g, b = _rgb(c)
        ops.append("%.4f %.4f %.4f rg" % (r, g, b))

    def stroke(c):
        r, g, b = _rgb(c)
        ops.append("%.4f %.4f %.4f RG" % (r, g, b))

    def rect(x, y, w, h, fc=None, sc=None, lw=1.0, op=None):
        if fc:
            fill(fc)
        if sc:
            stroke(sc)
        ops.append("%.2f w" % lw)
        ops.append("%.2f %.2f %.2f %.2f re" % (x, H - y - h, w, h))
        if fc and sc:
            ops.append("B")
        elif fc:
            ops.append("f")
        else:
            ops.append("S")

    def line(x1, y1, x2, y2, c, lw=1.0):
        stroke(c)
        ops.append("%.2f w" % lw)
        ops.append("%.2f %.2f m %.2f %.2f l S" % (x1, H - y1, x2, H - y2))

    def circle(cx, cy, r, fc, sc="#ffffff", lw=0.8):
        fill(fc)
        stroke(sc)
        ops.append("%.2f w" % lw)
        k = 0.5523 * r
        y = H - cy
        ops.append("%.2f %.2f m" % (cx + r, y))
        ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c" % (cx + r, y + k, cx + k, y + r, cx, y + r))
        ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c" % (cx - k, y + r, cx - r, y + k, cx - r, y))
        ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c" % (cx - r, y - k, cx - k, y - r, cx, y - r))
        ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c" % (cx + k, y - r, cx + r, y - k, cx + r, y))
        ops.append("B")

    def text(x, y, s, size, c=INK, anchor="start", rot=0):
        """一段文字：按我们自己的字宽逐段定位（每段一个 Tm），不用 PDF 的自动推进。

        自动推进看起来省事，但 Tz/字体宽度一有出入，上下标就会叠到前一个字上
        （CO₂ 的 2 压在 O 上）。这里把"沿基线走多少"和"抬降多少"都自己算：
        基线方向 (dx,dy) 由 rot 定，法向 (dy,-dx) 用来抬降，上下标就落得准。
        """
        if not (s or "").strip():
            return
        w_all = T.text_w(s, size)
        if rot:
            w_all = T.v_total(s, size)             # 竖排汉字加字距，三个渲染器同一个数
            th = math.radians(-rot)                # PDF 逆时针为正，界面顺时针为正
            dx, dy = math.cos(th), -math.sin(th)   # 屏幕坐标下的基线方向
        else:
            th, dx, dy = 0.0, 1.0, 0.0
        off = {"middle": w_all / 2.0, "end": w_all}.get(anchor, 0.0)
        x0, y0 = x - dx * off, y - dy * off
        fill(c)
        ops.append("BT")
        cur = 0.0
        segs = T.runs(s, size)
        if rot:                                    # 竖排：整段拆成单字，好逐字加字距
            segs = [{"text": ch, "size": sg["size"], "dy": sg["dy"], "kind": sg["kind"]}
                    for sg in segs for ch in sg["text"]]
        for sg in segs:
            # 法向朝"屏幕下方"= (-dy, dx)；正 dy 表示下标，要往下压
            px = x0 + dx * cur - dy * sg["dy"]
            py = y0 + dy * cur + dx * sg["dy"]
            if rot:
                ca, sa = math.cos(th), math.sin(th)
                ops.append("%.4f %.4f %.4f %.4f %.2f %.2f Tm"
                           % (ca, sa, -sa, ca, px, H - py))
            else:
                ops.append("1 0 0 1 %.2f %.2f Tm" % (px, H - py))
            seg_w = T.text_w(sg["text"], sg["size"])
            ops.append("/F1 %.2f Tf" % sg["size"])
            # 不再做 Tz 横向压缩：每个字已经用自己的 Tm 定位，字形按字体本来宽度画
            # 就与 SVG 一致。之前用"估算宽度/字体宽度"反算 Tz，把括号这类窄 ASCII
            # 压到 76%，"(MPa)" 在 PDF 里挤成一团（PNG/SVG 却是好的）。
            ops.append("<%s> Tj" % _pdf_hex(sg["text"]))
            cur += seg_w + (T.track_of(sg) if rot else 0.0)
        ops.append("ET")

    p = geo["plot"]
    t = geo["title"]
    text(t["x"], t["y"], t["text"], t["font"])
    if t["fig"]:
        text(W - t["x"], t["y"], t["fig"], geo["font"] - 1, MUTED, "end")
    for it in geo["legend"]["items"]:
        if it["kind"] == "swatch":
            rect(it["x0"], it["y"] - 4.5, it["x1"] - it["x0"], 9, fc=it["color"])
            text(it["tx"], it["ty"], it["label"], geo["font"] - 2, MUTED)
        else:
            ramp = geo["legend"].get("ramp") or {}
            n = 40
            for i in range(n):
                rect(it["x0"] + (it["x1"] - it["x0"]) * i / n, it["y"] - 5,
                     (it["x1"] - it["x0"]) / n + 0.4, 10,
                     fc=_mix("#f2f7fb", "#0b4a8f", i / float(n - 1)))
            ly = it.get("lab_y", it["y"] + 18)
            text(it["x0"], ly, ramp.get("lo_t", ""), geo["f_tick"], MUTED)
            text(it["x1"], ly, ramp.get("hi_t", ""), geo["f_tick"], MUTED, "end")
            if ramp.get("mid_t"):
                text((it["x0"] + it["x1"]) / 2.0, ly, ramp["mid_t"],
                     geo["f_tick"], MUTED, "middle")
            text((it["x0"] + it["x1"]) / 2.0, it.get("title_y", it["y"] - 16),
                 ramp.get("label", ""), geo["f_tick"], MUTED, "middle")
    if geo.get("grid", True):
        for g in geo["ticks_y"]:
            line(p["x0"], g["py"], p["x1"], g["py"], GRID, 0.8)
    for (rx0, ry0, rx1, ry1) in _frame_rects(geo):
        rect(rx0, ry0, rx1 - rx0, ry1 - ry0, sc=AXIS, lw=1.0)
    for (bx0, by0, bx1, by1) in _break_marks(geo):
        line(bx0, by0, bx1, by1, AXIS, 1.2)
    for g in geo["ticks_y"]:
        text(p["x0"] - 7, g["py"] + geo["f_tick"] * 0.35, g["label"], geo["f_tick"],
             MUTED, "end")
    for g in geo["ticks_y_r"]:
        line(p["x1"], g["py"], p["x1"] + 4, g["py"], AXIS, 0.8)
        text(p["x1"] + 7, g["py"] + geo["f_tick"] * 0.35, g["label"], geo["f_tick"], MUTED)
    for g in geo["ticks_x"]:
        if geo["rot_x"]:
            text(g["px"] - 2, p["y1"] + 10, g["label"], geo["f_tick"], MUTED, "end",
                 rot=geo["rot_x"])
        else:
            text(g["px"], p["y1"] + 10 + geo["f_tick"], g["label"], geo["f_tick"], MUTED, "middle")
    text(geo["y_label"]["x"], geo["y_label"]["y"], geo["y_label"]["text"], geo["f_lab"],
         INK, "middle", rot=-90)
    if geo.get("dual") and geo["right"]["text"]:
        text(geo["right"]["label_x"], geo["y_label"]["y"], geo["right"]["text"],
             geo["f_lab"], INK, "middle", rot=90)
    text(geo["x_label"]["x"], H - 10, geo["x_label"]["text"], geo["f_lab"], INK, "middle")

    for m in geo["marks"]:
        k = m["kind"]
        if k == "bar":
            rect(m["x0"], m["y0"], m["x1"] - m["x0"], max(0.6, m["y1"] - m["y0"]),
                 fc=m["color"], sc=m["color"], lw=0.6)
            if (mdl.get("bar_labels") and (m["y1"] - m["y0"]) > 6
                    and (m["x1"] - m["x0"]) > 12):
                text((m["x0"] + m["x1"]) / 2.0, m["y0"] - 4,
                     _fmt_val(m.get("value_y")), geo["f_tick"], INK, "middle")
        elif k == "point":
            circle(m["cx"], m["cy"], 3.2, m["color"])
        elif k == "box":
            rect(m["x0"], m["y_q3"], m["x1"] - m["x0"], max(1.0, m["y_q1"] - m["y_q3"]),
                 fc=_mix("#ffffff", m["color"], 0.18), sc=m["color"], lw=1.0)
            line(m["x0"], m["y_med"], m["x1"], m["y_med"], m["color"], 1.6)
            for yy in (m["y_lo"], m["y_hi"]):
                line(m["cx"], m["y_q1"] if yy == m["y_lo"] else m["y_q3"], m["cx"], yy,
                     m["color"], 1.0)
                line(m["cx"] - 7, yy, m["cx"] + 7, yy, m["color"], 1.0)
        elif k == "cell":
            rect(m["x0"], m["y0"], m["x1"] - m["x0"], m["y1"] - m["y0"],
                 fc=m["color"], sc="#ffffff", lw=0.6)
            if m.get("vtext"):
                text(m["vx"], m["vy"], m["vtext"], geo["f_tick"], m["vc"], "middle")
    # 折线
    for s in mdl["series"]:
        pts = [m for m in geo["marks"] if m.get("series") == s["name"] and m["kind"] == "point"]
        if len(pts) >= 2 and geo["chart_type"] == "line":
            stroke(s["color"])
            ops.append("1.6 w")
            for run in _line_runs(pts):
                ops.append("%.2f %.2f m" % (run[0]["cx"], H - run[0]["cy"]))
                for m in run[1:]:
                    ops.append("%.2f %.2f l" % (m["cx"], H - m["cy"]))
                ops.append("S")
    # 误差线
    for m in geo["marks"]:
        if m.get("err_px") and m["kind"] in ("bar", "point"):
            cx = (m["x0"] + m["x1"]) / 2.0 if m["kind"] == "bar" else m["cx"]
            y_lo, y_hi = sorted(m["err_px"])
            line(cx, y_lo, cx, y_hi, INK, 1.1)
            for yy in (y_lo, y_hi):
                line(cx - 3.5, yy, cx + 3.5, yy, INK, 1.1)

    stream = "\n".join(ops).encode("latin-1", "replace")
    import zlib
    comp = zlib.compress(stream)
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
         "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>" % (W, H)).encode(),
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(comp) + comp + b"\nendstream",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H "
        b"/DescendantFonts [6 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 4 >> "
        b"/FontDescriptor 7 0 R /DW 1000 /W [1 95 500] >>",
        b"<< /Type /FontDescriptor /FontName /STSong-Light /Flags 4 "
        b"/FontBBox [-25 -254 1000 880] /ItalicAngle 0 /Ascent 880 /Descent -120 "
        b"/CapHeight 880 /StemV 93 >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, body in enumerate(objs, 1):
        offs.append(len(out))
        out += ("%d 0 obj\n" % i).encode() + body + b"\nendobj\n"
    xref = len(out)
    n = len(objs) + 1
    out += ("xref\n0 %d\n" % n).encode() + b"0000000000 65535 f \n"
    for o in offs:
        out += ("%010d 00000 n \n" % o).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (n, xref)).encode()
    return bytes(out)


# ---------------------------------------------------------------- PNG

def png_raster(mdl, geo, dpi=300):
    """300dpi 预览：按 layout_plot 算好的几何直接栅格化，不靠 PDF 转图。

    字体用系统 CJK 字体（微软雅黑/思源），所以 CO2 的 2 不会粘到 C 上。
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None, ""
    fp = _font_path()
    if not fp:
        return None, "no-cjk-font"
    sc = dpi / 72.0
    W, H = int(round(geo["width"] * sc)), int(round(geo["height"] * sc))
    img = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    cache = {}

    def F(px):
        k = max(6, int(round(px)))
        if k not in cache:
            cache[k] = ImageFont.truetype(fp, k)
        return cache[k]

    def text(x, y, s, size, color=INK, anchor="start", rot=0):
        if not (s or "").strip():
            return
        import os as _o
        if _o.environ.get("DBG"):
            print("DBGtxt %-18r x=%.1f y=%.1f size=%.1f anchor=%s rot=%s"
                  % (s, x, y, size, anchor, rot))
        parts = []
        for sg in T.runs(s, size):
            f = F(sg["size"] * sc)
            parts.append((sg, f, d.textlength(sg["text"], font=f)))
        total = sum(p[2] for p in parts)
        if rot:      # 竖排汉字加字距（与 SVG/PDF 同一个数），否则字贴字
            total += sum(T.track_of(sg) for sg, _f, _w in parts) * sc
        if not rot:
            cx = T.anchor_x(x, total / sc, anchor) * sc
            for sg, f, w in parts:
                d.text((cx, (y + sg["dy"]) * sc), sg["text"], font=f, fill=color,
                       anchor="ls")
                cx += w
            return
        # 旋转文字：先按未旋转状态画在一张"足够大的正方画布"正中，再绕锚点转。
        # 早前直接铺在整幅图上去转，横向排的字还没转就已经超出画布右边界，
        # 右轴长标题只剩前三个字（"溶解态"）。方画布边长按字长算足，永不切字。
        if rot:
            th = math.radians(rot)                    # 屏幕坐标：顺时针为正
            dx, dy = math.cos(th), math.sin(th)
            off = {"middle": total / sc / 2.0, "end": total / sc}.get(anchor, 0.0)
            sx = (x - dx * off) * sc
            sy = (y - dy * off) * sc
            # 半边长要盖住"整条长度"（字从锚点起往基线方向铺开），不是半个长度
            half = total / sc + size * 2.5 + 2.0
            lp = max(8, int(math.ceil(2.0 * half * sc)))
            tmp = Image.new("RGBA", (lp, lp), (0, 0, 0, 0))
            td = ImageDraw.Draw(tmp)
            ax = ay = lp / 2.0
            cc = ax
            # 竖排要逐字排：T.runs 对"岩性"只给一段，整段画就没法加字距，
            # 会贴成一片（SVG/PDF 那边同样逐字发）。
            for sg0, _f0, _w0 in parts:
                for ch in sg0["text"]:
                    sg = {"text": ch, "size": sg0["size"], "dy": sg0["dy"],
                          "kind": sg0["kind"]}
                    f = F(sg["size"] * sc)
                    td.text((cc, ay + sg["dy"] * sc), ch, font=f, fill=color,
                            anchor="ls")
                    cc += d.textlength(ch, font=f) + T.track_of(sg) * sc
            # PIL 逆时针为正，界面顺时针为正 → 取 -rot
            tmp = tmp.rotate(-rot, center=(ax, ay), resample=Image.BICUBIC)
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            layer.paste(tmp, (int(round(sx - ax)), int(round(sy - ay))))
            img.paste(Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB"),
                      (0, 0))
            return

    def rect(x0, y0, x1, y1, fc=None, sc_=None, lw=1.0):
        d.rectangle([x0 * sc, y0 * sc, x1 * sc, y1 * sc],
                    fill=fc, outline=sc_, width=max(1, int(round(lw * sc))))

    def line(x0, y0, x1, y1, color, lw=1.0):
        d.line([x0 * sc, y0 * sc, x1 * sc, y1 * sc], fill=color,
               width=max(1, int(round(lw * sc))))

    def dot(cx, cy, r, color):
        d.ellipse([(cx - r) * sc, (cy - r) * sc, (cx + r) * sc, (cy + r) * sc], fill=color)

    p = geo["plot"]
    t = geo["title"]
    text(t["x"], t["y"], t["text"], t["font"])
    if t["fig"]:
        text(geo["width"] - t["x"], t["y"], t["fig"], geo["font"] - 1, MUTED, "end")

    # 图例
    for it in geo["legend"]["items"]:
        if it["kind"] == "swatch":
            rect(it["x0"], it["y"] - 4.5, it["x1"], it["y"] + 4.5, fc=it["color"])
            text(it["tx"], it["ty"], it["label"], geo["font"] - 2, MUTED)
        else:
            ramp = geo["legend"].get("ramp") or {}
            n = 40
            for i in range(n):
                x0 = it["x0"] + (it["x1"] - it["x0"]) * i / n
                rect(x0, it["y"] - 5, x0 + (it["x1"] - it["x0"]) / n + 0.4, it["y"] + 5,
                     fc=_mix(C_LO, C_HI, i / float(n - 1)))
            ly = it.get("lab_y", it["y"] + 18)
            text(it["x0"], ly, ramp.get("lo_t", ""), geo["f_tick"], MUTED)
            text(it["x1"], ly, ramp.get("hi_t", ""), geo["f_tick"], MUTED, "end")
            if ramp.get("mid_t"):
                text((it["x0"] + it["x1"]) / 2.0, ly, ramp["mid_t"],
                     geo["f_tick"], MUTED, "middle")
            text((it["x0"] + it["x1"]) / 2.0, it.get("title_y", it["y"] - 16),
                 ramp.get("label", ""), geo["f_tick"], MUTED, "middle")

    # 网格 + 框
    if geo.get("grid", True):
        for g in geo["ticks_y"]:
            line(p["x0"], g["py"], p["x1"], g["py"], GRID, 0.8)
    for (rx0, ry0, rx1, ry1) in _frame_rects(geo):
        rect(rx0, ry0, rx1, ry1, fc=None, sc_=AXIS, lw=1.0)
    for (bx0, by0, bx1, by1) in _break_marks(geo):
        line(bx0, by0, bx1, by1, AXIS, 1.2)

    # 刻度
    for g in geo["ticks_y"]:
        text(p["x0"] - 7, g["py"] + geo["f_tick"] * 0.35, g["label"], geo["f_tick"],
             MUTED, "end")
    for g in geo["ticks_y_r"]:
        line(p["x1"], g["py"], p["x1"] + 4, g["py"], AXIS, 0.8)
        text(p["x1"] + 7, g["py"] + geo["f_tick"] * 0.35, g["label"], geo["f_tick"], MUTED)
    for g in geo["ticks_x"]:
        if geo["rot_x"]:
            text(g["px"] - 2, p["y1"] + 10, g["label"], geo["f_tick"], MUTED, "end",
                 rot=geo["rot_x"])
        else:
            text(g["px"], p["y1"] + 10 + geo["f_tick"], g["label"], geo["f_tick"],
                 MUTED, "middle")

    # 轴标题
    text(geo["y_label"]["x"], geo["y_label"]["y"], geo["y_label"]["text"], geo["f_lab"],
         INK, "middle", rot=-90)
    if geo.get("dual") and geo["right"]["text"]:
        text(geo["right"]["label_x"], geo["y_label"]["y"], geo["right"]["text"],
             geo["f_lab"], INK, "middle", rot=90)
    text(geo["x_label"]["x"], H / sc - 10, geo["x_label"]["text"], geo["f_lab"], INK,
         "middle")

    # 折线（先线后点，线头被点盖住）
    for s in mdl["series"]:
        pts = [m for m in geo["marks"]
               if m.get("series") == s["name"] and m["kind"] == "point"]
        if len(pts) >= 2 and geo["chart_type"] == "line":
            for a, b in zip(pts, pts[1:]):
                if a.get("band") != b.get("band"):
                    continue        # 跨断口不连，否则一条线横穿缺口
                if a.get("isolated") or b.get("isolated"):
                    continue        # 实验值那一档只标点
                line(a["cx"], a["cy"], b["cx"], b["cy"], s["color"], 1.6)

    # 图元
    for m in geo["marks"]:
        k = m["kind"]
        if k == "bar":
            rect(m["x0"], m["y0"], m["x1"], max(m["y0"] + 0.6, m["y1"]),
                 fc=m["color"], sc_=m["color"], lw=0.6)
            if (mdl.get("bar_labels") and (m["y1"] - m["y0"]) > 6
                    and (m["x1"] - m["x0"]) > 12):
                text((m["x0"] + m["x1"]) / 2.0, m["y0"] - 4,
                     _fmt_val(m.get("value_y")), geo["f_tick"], INK, "middle")
        elif k == "point":
            dot(m["cx"], m["cy"], 3.2, m["color"])
        elif k == "box":
            rect(m["x0"], m["y_q3"], m["x1"], max(m["y_q3"] + 1.0, m["y_q1"]),
                 fc=_mix("#ffffff", m["color"], 0.18), sc_=m["color"], lw=1.0)
            line(m["x0"], m["y_med"], m["x1"], m["y_med"], m["color"], 1.6)
            for yy in (m["y_lo"], m["y_hi"]):
                line(m["cx"], m["y_q1"] if yy == m["y_lo"] else m["y_q3"], m["cx"], yy,
                     m["color"], 1.0)
                line(m["cx"] - 7, yy, m["cx"] + 7, yy, m["color"], 1.0)
        elif k == "cell":
            rect(m["x0"], m["y0"], m["x1"], m["y1"], fc=m["color"], sc_="#ffffff", lw=0.6)
            if m.get("vtext"):
                text(m["vx"], m["vy"], m["vtext"], geo["f_tick"], m["vc"], "middle")

    # 误差线
    for m in geo["marks"]:
        if m.get("err_px") and m["kind"] in ("bar", "point"):
            cx = (m["x0"] + m["x1"]) / 2.0 if m["kind"] == "bar" else m["cx"]
            y_lo, y_hi = sorted(m["err_px"])
            line(cx, y_lo, cx, y_hi, INK, 1.1)
            for yy in (y_lo, y_hi):
                line(cx - 3.5, yy, cx + 3.5, yy, INK, 1.1)

    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(dpi, dpi), optimize=True)
    return buf.getvalue(), "pillow-geometry@%ddpi" % dpi


def png_from_pdf(pdf_bytes, dpi=300):
    try:
        try:
            import pymupdf as fitz
        except Exception:
            import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        data = doc[0].get_pixmap(dpi=dpi).tobytes("png")
        doc.close()
        return data, "pymupdf@%ddpi" % dpi
    except Exception:
        return None, ""


def _font_path():
    import os
    for c in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhl.ttc",
              r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
              "/System/Library/Fonts/PingFang.ttc"):
        if os.path.isfile(c):
            return c
    return None
