#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从参考图（论文原图）里取样式：配色、物理宽度、分辨率、字号比例。

只做**可测量**的事，测不准的写清楚是估计值：

- 配色：去掉近白/近黑后按出现频次聚类，取前若干个饱和色 → 系列配色，可靠；
- 分辨率：优先读 PNG/JPEG 的 dpi 元数据；没有就按 300dpi 假设并在报告里注明；
- 物理宽度：width_px / dpi * 25.4 = mm，再折算成排版点（1pt = 1/72in）；
- 字号：不猜 pt，而是量"字高 / 图高"的比例。这个比例与 dpi 无关，
  映射到重绘图时让刻度字高占同样比例，视觉字号自然对得上。

数值、刻度、映射一律不动——样式可以学，数据不能编。
"""

import os
from collections import Counter

try:
    from PIL import Image
except Exception:                        # 没有 PIL 就整体降级
    Image = None


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, c))) for c in rgb[:3])


def _dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])) ** 0.5


def palette(im, k=6):
    """取前 k 个主色：去背景、去近黑，按频次从高到低。

    灰阶不一律丢：论文里常用"灰 + 蓝 + 橙"这种搭配，把灰扔掉会整体错位。
    规则是灰阶占比 ≥12% 才收，网格线和阴影的灰太淡太碎，进不来。
    """
    small = im.convert("RGB")
    if max(small.size) > 480:
        r = 480.0 / max(small.size)
        small = small.resize((max(1, int(small.width * r)), max(1, int(small.height * r))))
    px = list(small.getdata())
    chroma, grays = Counter(), Counter()
    total = 0
    for (r, g, b) in px:
        mx, mn = max(r, g, b), min(r, g, b)
        if mx > 243 and mn > 228:          # 近白背景
            continue
        if mx < 70:                        # 近黑文字/轴线
            continue
        total += 1
        if mx - mn < 26:
            if mx > 150:                   # 太浅的灰是网格线，不要
                grays[(r // 12 * 12, g // 12 * 12, b // 12 * 12)] += 1
            continue
        chroma[(r // 12 * 12, g // 12 * 12, b // 12 * 12)] += 1

    def pick(cnt, kk):
        out = []
        for c, n in cnt.most_common(40):
            if n < 12:
                break
            if any(_dist(c, o[0]) < 46 for o in out):
                continue
            out.append((c, n))
            if len(out) >= kk:
                break
        return out

    cols = pick(chroma, k)
    if grays:
        g_top = pick(grays, 1)
        if g_top and g_top[0][1] >= max(20, total * 0.12):
            cols = sorted(cols + g_top, key=lambda t: -t[1])
    return [_hex(c) for c, _n in cols[:k]]


def _runs_in(g, x0, x1, y0, y1, hi_cap):
    px = g.load()
    runs, start = [], None
    for y in range(y0, y1):
        n = 0
        for x in range(x0, x1):
            if px[x, y] < 110:
                n += 1
        if n > 0 and start is None:
            start = y
        elif n == 0 and start is not None:
            runs.append(y - start)
            start = None
    if start is not None:
        runs.append(y1 - start)
    return [r for r in runs if 5 <= r <= hi_cap]


def text_ratio(im):
    """字高 / 图高。先量纵轴刻度区，量不到再量横轴刻度区。

    两处都没有填充图元，只有刻度数字；不用 OCR，只用行向连通段的中位高度。
    旋转的轴标题高度会被 4.5% 图高的上限滤掉。
    """
    g = im.convert("L")
    w, h = g.size
    if max(w, h) > 900:
        r = 900.0 / max(w, h)
        g = g.resize((max(1, int(w * r)), max(1, int(h * r))))
        w, h = g.size
    hi_cap = max(10.0, h * 0.045)
    bands = [(int(w * 0.04), int(w * 0.16), 0, h),
             (0, w, int(h * 0.86), h)]
    for (x0, x1, y0, y1) in bands:
        if x1 - x0 < 6:
            continue
        cand = sorted(_runs_in(g, x0, max(x0 + 6, x1), y0, y1, hi_cap))
        if cand:
            return cand[len(cand) // 2] / float(h)
    return None


def legend_colors(im):
    """按图例色块的**排列顺序**取色，而不是按面积大小。

    图例里第一个色块就是第一个系列——论文原图是"黑、红、蓝、绿、紫"，
    按面积排序会得到完全不同的顺序，重绘图就整体错位。
    做法：找实心小矩形（宽 8–70、高 5–34、填充率 >0.8），按"先上后左"读出来。
    """
    s = im.convert("RGB")
    if max(s.size) > 620:
        r = 620.0 / max(s.size)
        s = s.resize((max(1, int(s.width * r)), max(1, int(s.height * r))))
    w, h = s.size
    px = s.load()
    seen = [[False] * w for _ in range(h)]
    boxes = []
    for y0 in range(h):
        for x0 in range(w):
            if seen[y0][x0]:
                continue
            base = px[x0, y0]
            if min(base) > 235:                 # 白底
                continue
            if max(base) - min(base) < 18 and max(base) < 80:
                continue                        # 近黑：多半是文字/轴线
            stack = [(x0, y0)]
            seen[y0][x0] = True
            xs, ys, n = [], [], 0
            while stack:
                x, y = stack.pop()
                xs.append(x)
                ys.append(y)
                n += 1
                if n > 20000:
                    break
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx]:
                        c = px[nx, ny]
                        if _dist(c, base) <= 12:
                            seen[ny][nx] = True
                            stack.append((nx, ny))
            bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
            solid = n / float(bw * bh)
            # 方块色块（8–70 × 5–34，填充饱满）或图例里的粗线段（细但实）
            ok = (8 <= bw <= 70 and 5 <= bh <= 34 and solid > 0.8) or \
                 (14 <= bw <= 70 and 2 <= bh < 5 and solid > 0.6)
            if ok:
                boxes.append((min(ys), min(xs), bw, bh, base))
    # 图例常分两列排（matplotlib ncol=2）：按列优先读，列内自上而下，
    # 才是真正的系列顺序；按行读会把第 2、3 个系列对调。
    cols = []
    for b in sorted(boxes, key=lambda t: t[1]):
        if cols and abs(b[1] - cols[-1][0]) <= 12:
            cols[-1][1].append(b)
        else:
            cols.append([b[1], [b]])
    boxes = [b for _x, items in cols for b in sorted(items, key=lambda t: t[0])]
    out = []
    for (_y, _x, _bw, _bh, c) in boxes:
        hx = _hex(c)
        if not any(_dist([int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)],
                         [int(o[1:3], 16), int(o[3:5], 16), int(o[5:7], 16)]) < 40 for o in out):
            out.append(hx)
    return out


def chart_like(im):
    """这张图是不是"图表"而不是照片/示意图。

    两条硬指标：背景大片留白（≥55% 近白），且主色集中（前 6 色占非背景像素 ≥55%）。
    照片和自然图像过不了这两条，避免把照片配色学进图表。
    """
    small = im.convert("RGB")
    if max(small.size) > 360:
        r = 360.0 / max(small.size)
        small = small.resize((max(1, int(small.width * r)), max(1, int(small.height * r))))
    px = list(small.getdata())
    n = float(len(px)) or 1.0
    white = sum(1 for (r, g, b) in px if min(r, g, b) > 228) / n
    if white < 0.55:
        return False
    cnt = Counter((r // 16 * 16, g // 16 * 16, b // 16 * 16) for (r, g, b) in px
                  if min(r, g, b) <= 228)
    keep = sum(c for _k, c in cnt.most_common(6))
    total = sum(cnt.values()) or 1
    # 主色集中度定的松（0.40）：多系列折线图色阶多，太严会把真图表判成照片。
    # 真正拦照片的是上面那条"背景 ≥55% 留白"，自然图像过不了。
    return keep / float(total) >= 0.40


def extract(path):
    """返回样式字典；读不到就返回 {}，调用方按默认样式继续。"""
    if not Image or not path or not os.path.isfile(path):
        return {}
    try:
        im = Image.open(path)
        im.load()
    except Exception:
        return {}
    if not chart_like(im):
        return {}
    w, h = im.size
    dpi = None
    try:
        d = im.info.get("dpi")
        if d and d[0]:
            dpi = float(d[0])
    except Exception:
        dpi = None
    # 元数据缺失时按投稿常见 300dpi 假设，后面报告里会注明是假设
    dpi_est, dpi_src = (dpi, "metadata") if dpi else (300.0, "assumed")
    width_mm = w / dpi_est * 25.4
    return {
        "ref": os.path.basename(path),      # 只留文件名，绝对路径不进交付物
        "size_px": [w, h],
        "dpi": round(dpi_est, 2),
        "dpi_source": dpi_src,
        "width_mm": round(width_mm, 1),
        "aspect": round(w / float(h), 4),
        "colors": palette(im),
        "legend_colors": legend_colors(im),
        "text_ratio": text_ratio(im),
    }


IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp")


def pick_reference(docs):
    """材料里挑一张参考图：优先 case.json 的 style_ref 字段，否则第一张图片。

    只认"图"，不认 PDF——PDF 里既可能有数据也可能有别的插图，容易学错。
    """
    for d in docs:
        if (d.get("kind") or "") == "json" and isinstance(d.get("data"), dict):
            v = d["data"].get("style_ref")
            if isinstance(v, str) and v.lower().endswith(IMG_EXT):
                p = v if os.path.isabs(v) else os.path.join(os.path.dirname(d["path"]), v)
                if os.path.isfile(p):
                    return p
    for d in docs:
        p = d.get("path") or ""
        if p.lower().endswith(IMG_EXT) and os.path.isfile(p):
            return p
    return None


def apply_style(mdl, style, ref):
    """把参考图样式落到模型/样式上。只动样式键，不动数据。"""
    if not ref:
        return []
    notes = []
    cols = []
    explicit = ref.get("series_colors") or {}
    series = mdl.get("series") or []
    if explicit and all(s["name"] in explicit for s in series):
        # 作者显式点名"哪个系列用哪个色"，优先级最高
        cols = [explicit[s["name"]] for s in series]
        notes.append("系列配色按 case.json 的 series_colors 指定")
    else:
        lc = ref.get("legend_colors") or []
        if len(lc) >= len(series):
            # 图例色块顺序就是系列顺序；两列排布按列优先读
            cols = lc[:len(series)]
            notes.append("配色按参考图图例顺序取：%s" % "、".join(cols))
        elif ref.get("colors") and len(ref["colors"]) >= 2:
            cols = ref["colors"]
            notes.append("图例没能完整识别，配色按主色频次兜底（可能与原图顺序不一致）")

    if cols:
        for i, s in enumerate(series):
            s["color"] = cols[i % len(cols)]
        if mdl.get("style") is None:
            mdl["style"] = {}
        mdl["style"]["palette"] = cols

    ratio = ref.get("text_ratio")
    if ratio:
        # 参考图多是"只有绘图区"的裁切件，所以拿绘图区高度比，而不是整张画布
        plot_h = float(style.get("plot_h") or 250.0)
        f_tick = max(7.0, min(14.0, ratio * plot_h / 0.74))
        style["font"] = int(round(f_tick + 2))
        notes.append("字号按参考图字高占比 %.1f%% 折算（非 OCR，估读）" % (ratio * 100))

    mm = ref.get("width_mm")
    if mm:
        pt = mm / 25.4 * 72.0
        style["plot_w"] = max(240.0, min(620.0, pt * 0.72))
        notes.append("版心按参考图 %.0fmm 宽（%s dpi）折算，绘图区宽 %.0fpt"
                     % (mm, ref.get("dpi_source"), style["plot_w"]))
    return notes
