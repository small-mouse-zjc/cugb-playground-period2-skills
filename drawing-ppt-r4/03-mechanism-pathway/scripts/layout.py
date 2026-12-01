#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""布局层：区室分层 → 节点成行 → 正交走线 → 文字净空自证。

这一层只做一件事：**把所有坐标算死**，三个渲染器照着画，谁都不许自己估。
其中"文字净空"不是渲染完再挑毛病，而是在这里就算进尺寸：
节点宽度按文字实宽给（不是拍脑袋 96pt），区室带高度按行数与行间距给，
连线通道从行间空隙里挑。所以渲染出来的图不会出现"字压框"——
真出现了，是这里的数值错了，能被 `checks.clearance()` 抓住并定位到具体元素。
"""

import math

import naming
import textkit as T

F_TITLE = 16.0
F_SUB = 10.0
F_NODE = 11.5
F_BAND = 10.5
F_LEG = 9.5

CLEAR = 5.0          # 文字与任何框线的最小净空（pt）
TEXT_GAP = 3.5       # 文字与文字的最小净空（pt）

INK = "#16202b"
MUTED = "#5b6b7a"
BAND_FILL = "#f4f7fa"
BAND_EDGE = "#c9d6e2"
NODE_FILL = "#ffffff"
MEMBRANE = "#b9c6d3"

BAND_ORDER = ["extracellular", "membrane", "cytosol", "nucleus", "phenotype"]
BAND_LABEL = {"extracellular": "细胞外", "membrane": "细胞膜",
              "cytosol": "细胞质", "nucleus": "细胞核",
              "phenotype": "表型"}


def band_of(e):
    """实体画在哪条带上。

    表型/细胞类型不是"位置"而是**结果**：它们默认写在核内（很多表型是转录程序的产物），
    但把"肌成纤维细胞活化"画在核里，读者会以为它是核内分子。
    所以这里单独给一条"表型"带，实体自己的 compartment 保持不动。
    """
    if e.get("kind") in ("phenotype", "celltype"):
        return "phenotype"
    return e.get("compartment") or "cytosol"


def _lines(label, font, max_w):
    """按实宽折行；中文按字断，英文按词断，绝不让字超出盒子。"""
    s = (label or "").strip()
    if T.text_w(s, font) <= max_w:
        return [s]
    out, cur = [], ""
    for ch in s:
        if T.text_w(cur + ch, font) > max_w and cur:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out[:3]


def node_size(label, font=F_NODE, pad_x=11.0, pad_y=8.0, min_w=76.0, max_w=176.0):
    w = min(max_w, max(min_w, T.text_w(label or "", font) + 2 * pad_x))
    lines = _lines(label, font, w - 2 * pad_x)
    while len(lines) > 1 and w < max_w:
        # 两行比一行窄更难看：能一行放下就放宽一点
        need = max(T.text_w(x, font) for x in lines) + 2 * pad_x
        if need <= max_w:
            w = need
            lines = [label]
            break
        break
    h = max(30.0, len(lines) * (font * 1.28) + 2 * pad_y)
    return w, h, lines


def _dfs_order(ids, edges):
    """DFS 后序 + 断环：遇到"正在栈上"的节点就判为回边，反馈环不会把分层搅乱。"""
    adj = {i: [] for i in ids}
    for idx, e in enumerate(edges):
        if e["src"] in adj and e["dst"] in adj and e["src"] != e["dst"]:
            adj[e["src"]].append((e["dst"], idx))
    state, post, back = {}, [], set()

    def dfs(u):
        state[u] = 1
        for v, idx in adj[u]:
            if state.get(v) == 1:
                back.add(idx)
                continue
            if not state.get(v):
                dfs(v)
        state[u] = 2
        post.append(u)

    for i in ids:
        if not state.get(i):
            dfs(i)
    return list(reversed(post)), back


def rank_layers(ids, edges):
    """拓扑分层：层号决定上下顺序；回边不参与分层，单独走右侧走廊。"""
    topo, back = _dfs_order(ids, edges)
    layer = {i: 0 for i in ids}
    for u in topo:
        for idx, e in enumerate(edges):
            if e["src"] == u and idx not in back and e["dst"] in layer:
                layer[e["dst"]] = max(layer[e["dst"]], layer[u] + 1)
    return layer, back


def layout(model, min_w=620.0, margin=34.0, label_col=58.0):
    ents = model["entities"]
    edges = model["edges"]
    ids = [e["id"] for e in ents]
    if not ids:
        return {"width": min_w, "height": 200.0, "bands": [], "nodes": {},
                "edges": [], "legend": {"items": [], "rows": 0, "height": 0.0},
                "title": {"text": model.get("title") or "", "x": margin, "y": 28.0,
                          "font": F_TITLE},
                "clear_targets": [], "empty": True}

    layer, back = rank_layers(ids, edges)

    # —— 区室：只画用到的，膜带只在有受体时出现
    used_bands = []
    for e in ents:
        e["band"] = band_of(e)
    for b in BAND_ORDER:
        if any(e["band"] == b for e in ents):
            used_bands.append(b)
    for e in ents:
        if e["band"] not in BAND_ORDER:
            used_bands.append("cytosol")
            e["band"] = "cytosol"
            break
    used_bands = [b for b in BAND_ORDER if b in used_bands] or ["cytosol"]

    # —— 节点尺寸
    sizes = {}
    for e in ents:
        w, h, lines = node_size(e["display"] or e["label"])
        sizes[e["id"]] = {"w": w, "h": h, "lines": lines}

    # —— 内容宽度：每行最多放几个由最长行决定；先按区室分层排
    per_band = {b: [] for b in used_bands}
    for e in ents:
        per_band.setdefault(e["band"], []).append(e)
    for b in per_band:
        per_band[b].sort(key=lambda x: (layer.get(x["id"], 0), x["label"]))

    hgap = 30.0
    row_gap = 44.0
    band_pad = 16.0

    # 先估一个 canvas 宽度：取"最大区室单行总宽"与最小宽度
    def row_width(items):
        return sum(sizes[x["id"]]["w"] for x in items) + hgap * max(0, len(items) - 1)

    widest = max([row_width(v) for v in per_band.values() if v] + [0.0])
    cw = max(min_w, widest + 2 * margin + label_col)

    # —— 逐带成行
    bands, node_geo, y = [], {}, 92.0
    for b in used_bands:
        items = per_band.get(b) or []
        # 行内左右顺序按"上游重心的 x"排（barycenter）：上图已经放好了，
        # 让下游节点尽量正对它的上游，跨行的线就少拐两个弯、少交叉两处。
        _keys = {}
        for it in items:
            srcs = [node_geo[x["src"]]["cx"] for x in edges
                    if x["dst"] == it["id"] and x["src"] in node_geo]
            if srcs:
                _keys[it["id"]] = (0, sum(srcs) / len(srcs))
            else:
                # 没有上游（或上游还没放）就反过来看它指向谁的重心：
                # SKI 只出边进 SMAD4，按"指向谁"排，SKI 才会落在 SMAD4 正下方，
                # 否则一颗抑制边要从最右边横穿半个图回到左边。
                dsts = [node_geo[x["dst"]]["cx"] for x in edges
                        if x["src"] == it["id"] and x["dst"] in node_geo]
                _keys[it["id"]] = (1, sum(dsts) / len(dsts)) if dsts else \
                    (2, layer.get(it["id"], 0))
        items = sorted(items, key=lambda it: (_keys[it["id"]], it["label"]))
        rows, cur, cur_w = [], [], 0.0
        avail = cw - 2 * margin - label_col
        for it in items:
            w = sizes[it["id"]]["w"]
            if cur and cur_w + hgap + w > avail:
                rows.append(cur)
                cur, cur_w = [], 0.0
            cur_w += (hgap if cur else 0) + w
            cur.append(it)
        if cur:
            rows.append(cur)
        is_mem = (b == "membrane")
        row_h = (max(sizes[x["id"]]["h"] for r in rows for x in r) if rows else 30.0)
        band_top = y
        if is_mem:
            # 膜带要能容下跨膜的受体形状：上下各让 10pt
            band_h = max(26.0, row_h + 20.0)
        else:
            band_h = band_pad * 2 + (len(rows) * row_h + max(0, len(rows) - 1) * row_gap)
        bands.append({"id": b, "label": BAND_LABEL.get(b, b), "y0": band_top,
                      "y1": band_top + band_h, "rows": len(rows)})
        ry = band_top + (band_h - (len(rows) * row_h + max(0, len(rows) - 1) * row_gap)) / 2.0
        for row in rows:
            total = row_width(row)
            x = margin + label_col + (avail - total) / 2.0
            for it in row:
                s = sizes[it["id"]]
                h = row_h if is_mem else s["h"]
                cy = ry + h / 2.0
                node_geo[it["id"]] = {
                    "x0": x, "y0": cy - s["h"] / 2.0, "x1": x + s["w"],
                    "y1": cy + s["h"] / 2.0, "cx": x + s["w"] / 2.0, "cy": cy,
                    "w": s["w"], "h": s["h"], "lines": s["lines"], "band": b,
                    "kind": it["kind"], "italic": it["italic"],
                    "display": it["display"] or it["label"],
                }
                x += s["w"] + hgap
            ry += row_h + row_gap
        y = band_top + band_h + 46.0      # 带间留 46pt：横线走中场，两侧还要放得下 P/Ub 徽章

    content_bottom = max([g["y1"] for g in node_geo.values()] + [y + 18.0]) + 16.0

    # —— 走线
    edge_geo = _route(edges, node_geo, bands, back, cw)
    _place_badges(edge_geo, node_geo, bands)

    # —— 图例（关系 + 编码 + 形状），放在底部
    leg = _legend(model, margin, content_bottom, cw)

    width = cw
    height = leg["bottom"] + margin * 0.6

    # 标题与副标题（物种/区室说明）：副标题只在有多种物种时出现
    title = {"text": model.get("title") or "", "x": margin, "y": 30.0, "font": F_TITLE}
    sub = model.get("subtitle") or ""

    targets = _clear_targets(bands, node_geo, leg, width, height)

    return {
        "width": width, "height": height, "bands": bands, "nodes": node_geo,
        "edges": edge_geo, "legend": leg, "title": title, "subtitle": sub,
        "sub_y": 50.0, "clear_targets": targets, "layer": layer,
    }


def _route(edges, nodes, bands, back, cw):
    """正交走线：先试竖直、再试行间通道、最后走右侧走廊；每一步都验"不穿盒子"。

    穿盒不是"难看"，是"看不清边从哪来到哪去"，所以这里宁可多绕一段也不穿。
    """
    boxes = list(nodes.items())

    def hits(x0, y0, x1, y1):
        lo_x, hi_x = min(x0, x1), max(x0, x1)
        lo_y, hi_y = min(y0, y1), max(y0, y1)
        for _k, g in boxes:
            if lo_x < g["x1"] - 0.5 and g["x0"] + 0.5 < hi_x and \
               lo_y < g["y1"] - 0.5 and g["y0"] + 0.5 < hi_y:
                return True
        return False

    def path_ok(pts):
        for i in range(len(pts) - 1):
            if hits(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]):
                return False
        return True

    # —— 竖直接点（port）：同一个盒子上、下沿往往连着好几条边，
    # 全都从中心出发就会**两条线画在同一条轨迹上**（SKI⊣SMAD4 与 SMAD4→SERPINE1
    # 就整段重合，看着像一根线走到底）。按对方的左右顺序把接点摊开。
    from collections import defaultdict
    buckets = defaultdict(list)
    for i, e in enumerate(edges):
        a, b = nodes.get(e["src"]), nodes.get(e["dst"])
        if not a or not b:
            continue
        if b["y0"] >= a["y1"] - 0.5:
            buckets[(e["src"], "b")].append((b["cx"], i, "s"))
            buckets[(e["dst"], "t")].append((a["cx"], i, "d"))
        elif a["y0"] >= b["y1"] - 0.5:
            buckets[(e["src"], "t")].append((b["cx"], i, "s"))
            buckets[(e["dst"], "b")].append((a["cx"], i, "d"))
    attach = {}
    for (nid, _side), lst in buckets.items():
        g = nodes[nid]
        lst.sort(key=lambda x: (x[0], x[1]))
        n = len(lst)
        span = min(g["w"] - 24.0, 10.0 * (n - 1))
        for k, (_o, i, which) in enumerate(lst):
            off = 0.0 if n == 1 else (-span / 2.0 + span * k / (n - 1))
            attach[(i, which)] = g["cx"] + off

    # 走线通道去重：两条线的同一段贴在一起（最多差 4.5pt）时，读者看到的是
    # "一条粗线/一条线走到底"，会读错边的走向。8pt 一档的候选里换一档即可。
    used_h = []
    used_v = []

    def clash(pts):
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            if abs(y1 - y0) <= 0.5:
                if abs(x1 - x0) < 0.5:
                    continue
                lo, hi = min(x0, x1), max(x0, x1)
                for u0, u1, uy in used_h:
                    if abs(y0 - uy) < 4.5 and min(hi, u1) - max(lo, u0) > 6.0:
                        return True
            elif abs(x1 - x0) <= 0.5:
                lo, hi = min(y0, y1), max(y0, y1)
                for ux, u0, u1 in used_v:
                    if abs(x0 - ux) < 4.5 and min(hi, u1) - max(lo, u0) > 6.0:
                        return True
        return False

    def register(pts):
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            if abs(y1 - y0) <= 0.5 and abs(x1 - x0) > 0.5:
                used_h.append((min(x0, x1), max(x0, x1), y0))
            elif abs(x1 - x0) <= 0.5 and abs(y1 - y0) > 0.5:
                used_v.append((x0, min(y0, y1), max(y0, y1)))

    def _clash_score(pts):
        """并线段数：只用来在"怎么走都要并线"时挑损失最小的一条。"""
        n = 0
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            if abs(y1 - y0) <= 0.5 and abs(x1 - x0) > 0.5:
                lo, hi = min(x0, x1), max(x0, x1)
                n += sum(1 for u0, u1, uy in used_h
                         if abs(y0 - uy) < 4.5 and min(hi, u1) - max(lo, u0) > 6.0)
            elif abs(x1 - x0) <= 0.5 and abs(y1 - y0) > 0.5:
                lo, hi = min(y0, y1), max(y0, y1)
                n += sum(1 for ux, u0, u1 in used_v
                         if abs(x0 - ux) < 4.5 and min(hi, u1) - max(lo, u0) > 6.0)
        return n

    out = []
    gutter_w = 0
    for i, e in enumerate(edges):
        a, b = nodes.get(e["src"]), nodes.get(e["dst"])
        if not a or not b:
            continue
        down = b["y0"] >= a["y1"] - 0.5
        same_row = abs(a["cy"] - b["cy"]) < 1.0
        sx = attach.get((i, "s"), a["cx"])
        tx = attach.get((i, "d"), b["cx"])
        cands = []
        if abs(sx - tx) < 0.6 and down:
            cands.append([[sx, a["y1"]], [tx, b["y0"]]])
        if down:
            ya, yb = a["y1"], b["y0"]
            # 先在靠近起点的一侧逐档找空位，再试靠近终点的一侧。
            # 先前是"同档里先试起点侧、再试终点侧"，两条同源边会在同一档撞车，
            # 后一条被迫跳到带内（离带边框只剩 4pt）——P 徽章就没地方站了。
            for lo in (ya + 12.0, yb - 12.0):
                step = 8.0 if lo == ya + 12.0 else -8.0
                for k in range(0, 8):
                    cy = lo + step * k
                    if not (ya + 6 <= cy <= yb - 6):
                        continue
                    cands.append([[sx, ya], [sx, cy], [tx, cy], [tx, yb]])
        if same_row:
            rightward = b["cx"] >= a["cx"]
            ax_ = a["x1"] if rightward else a["x0"]
            bx_ = b["x0"] if rightward else b["x1"]
            sgn = 1.0 if rightward else -1.0
            # 同一行、中间又是空白：直接一条水平线最干净（先前一律往上绕，
            # 结果 TGFBR2↔TGFBR1 之间多出一个"回钩"，像画错了）
            if (bx_ - ax_) * sgn > 8.0:
                cands.append([[ax_, a["cy"]], [bx_, b["cy"]]])
            for k in range(1, 5):
                cy = a["y0"] - 8 - k * 7
                x1_, x2_ = ax_ + sgn * (10 + k * 3), bx_ - sgn * (10 + k * 3)
                cands.append([[ax_, a["cy"]], [x1_, a["cy"]], [x1_, cy],
                              [x2_, cy], [x2_, b["cy"]], [bx_, b["cy"]]])
        if not down:
            ya, yb = a["y0"], b["y1"]
            for k in range(0, 6):
                cy = ya - 12 - k * 8
                cands.append([[sx, ya], [sx, cy], [tx, cy], [tx, yb]])
        pts = next((c for c in cands if path_ok(c) and not clash(c)), None)
        if pts is None:
            # 全部候选都有"并线"时，别拿第一条了事：挑重叠最少的，
            # 否则两条线会恰好平行贴在一起（磷酸化与泛素化两条横线只差 3pt）。
            ok = [c for c in cands if path_ok(c)]
            if ok:
                pts = min(ok, key=_clash_score)
        if pts is None:
            # 走廊兜底：左右两侧都试、横着出去和竖着出去都试。
            # 只往右绕、只横着绕时，右边一路堵过去就只能画出一条横穿 SMURF2 的线——
            # "宁可绕远也不穿盒"这条底线不能靠运气，所以先把候选铺开再挑。
            tries = []
            sgn = 1.0 if b["cy"] >= a["cy"] else -1.0
            y_exit = a["y1"] if sgn > 0 else a["y0"]
            y_far = a["y1"] + 12.0 if sgn > 0 else a["y0"] - 12.0
            for k in range(0, 8):
                d = (gutter_w + k) * 10.0
                for gx in (cw - 22.0 - d, 26.0 + d):
                    ax_ = a["x1"] if gx > a["cx"] else a["x0"]
                    bx_ = b["x1"] if gx > b["cx"] else b["x0"]
                    # 先横后竖
                    tries.append([[ax_, a["cy"]], [gx, a["cy"]],
                                  [gx, b["cy"]], [bx_, b["cy"]]])
                    # 先竖后横：从节点下/上沿出，走带间通道，绕到外侧再过去
                    for cy in (y_far + sgn * k * 8.0, y_far + sgn * (k * 8.0 + 26.0)):
                        tries.append([[sx, y_exit], [sx, cy], [gx, cy],
                                      [gx, b["cy"]], [bx_, b["cy"]]])
            pts = next((c for c in tries if path_ok(c) and not clash(c)), None) or \
                next((c for c in tries if path_ok(c)), None)
            if pts is None:
                # 真的没路了：挑"穿盒最少"的那条，并让 checks 把它报出来
                pts = min(tries, key=lambda c: sum(
                    1 for j in range(len(c) - 1) if hits(c[j][0], c[j][1],
                                                         c[j + 1][0], c[j + 1][1])))
            gutter_w += 1
        register(pts)
        spec = e.get("spec") or {}
        out.append({"pts": pts, "type": e["type"], "color": spec.get("color", "#333"),
                    "dash": spec.get("dash"), "head": spec.get("head", "arrow"),
                    "width": spec.get("width", 1.6), "badge": spec.get("badge", ""),
                    "mid": _mid(pts), "back": i in back})
    return out


def _rect_gap(px, py, r):
    """点到矩形的距离（点在框内为 0）。徽章要挑"离所有框线都远"的位置。"""
    inside = (r["x0"] <= px <= r["x1"]) and (r["y0"] <= py <= r["y1"])
    if inside:
        # 点在框内：到最近边框的距离（框内不等于安全，贴边一样算压框）
        return min(px - r["x0"], r["x1"] - px, py - r["y0"], r["y1"] - py)
    dx = max(r["x0"] - px, px - r["x1"], 0.0)
    dy = max(r["y0"] - py, py - r["y1"], 0.0)
    return math.hypot(dx, dy)


L_CLEAR = 5.0        # 徽章圆心到**框线**的最小距离（半径之外再留这么多）
L_BADGE = 6.0        # 徽章圆边到**别的线**的视觉净空；太小会看着"贴着"


def _poly_dist(px, py, pts):
    """点到折线的最短距离。徽章还要躲开**别的线**，不只躲框。"""
    best = 1e9
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        if L2 < 1e-9:
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / L2))
        d = math.hypot(px - (x0 + dx * t), py - (y0 + dy * t))
        if d < best:
            best = d
    return best


def _place_badges(edge_geo, nodes, bands):
    """P/Ub/T 徽章不能压在框线上，也不能骑在别的线上：沿路径采样取最优解。"""
    frames = [{"x0": g["x0"], "y0": g["y0"], "x1": g["x1"], "y1": g["y1"]}
              for g in nodes.values()]
    frames += [{"x0": 18.0, "y0": b["y0"], "x1": 1e9, "y1": b["y1"]} for b in bands]
    frames = [{"x0": f["x0"], "y0": f["y0"], "x1": f["x1"], "y1": f["y1"]} for f in frames]
    for e in edge_geo:
        if not e.get("badge"):
            continue
        pts = e["pts"]
        # 别人的线：徽章骑在别的线上，等于把那根线从中间截断
        others = [o["pts"] for o in edge_geo if o is not e]
        samples = []
        total = 0.0
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            seg = math.hypot(x1 - x0, y1 - y0)
            # 2pt 一采：5pt 的网格会跳过"夹在两条线正中间"的位置，
            # 而那恰好是徽章唯一能左右各留 7pt 的点。
            n = max(2, int(seg / 2.0))
            for k in range(n + 1):
                t = k / float(n)
                samples.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, total + seg * t))
            total += seg
        if not samples:
            continue
        mid_t = total / 2.0

        R = 7.2 + L_CLEAR   # 徽章半径 + 要求净空：圆心离框线至少这么远
        verts = pts[1:-1]

        def frame_gap(sp):
            return min(_rect_gap(sp[0], sp[1], f) for f in frames)

        def line_gap(sp):
            return min([_poly_dist(sp[0], sp[1], o) for o in others] or [1e9])

        def score(sp):
            x, y, t = sp
            g = frame_gap(sp)
            lg = line_gap(sp)
            # 别压在拐角上：徽章盖住拐弯，读者会以为线在那儿断了
            bend = min([math.hypot(x - vx, y - vy) for vx, vy in verts] or [1e9])
            # 离"别的线"必须进分数，不能只当门槛用：
            # 否则"离框更远"会把徽章一路推到紧贴别人的线（刚好过线就选它）。
            return (min(g, R + 6.0) * 2.0 + min(lg, R + 14.0) * 2.0
                    - abs(t - mid_t) * 0.06 - (26.0 if bend < 9.0 else 0.0))

        # 净空是硬约束：先筛"离框够远"，再在剩下的点里挑"别骑线"的。
        # 早先只把离框当加分项，结果为了让开别的线，徽章被挪到区室带边框上（距 0pt）。
        # 圆心距的下限 = 半径 7.2 + 线半宽 1.1 + 想留的视觉净空 BADGE_CLEAR。
        # 只做到"不重叠"（9.5）不够：缩到 A4 单栏后 4pt 的缝看起来还是贴着，作者一眼就指出来了。
        in_frame = [sp for sp in samples if frame_gap(sp) >= R]
        pool = [sp for sp in in_frame if line_gap(sp) >= 7.2 + 1.1 + L_BADGE] or \
               [sp for sp in in_frame if line_gap(sp) >= 7.2 + 1.1 + L_BADGE * 0.6] or \
               [sp for sp in in_frame if line_gap(sp) >= 9.5] or \
               in_frame or samples
        best = max(pool, key=score)
        e["mid"] = [best[0], best[1]]


def _mid(pts):
    if len(pts) < 2:
        return pts[0] if pts else [0, 0]
    # 取最长一段的中点，徽章/标签放这儿最不容易压别的线
    best, bl = (pts[0], pts[1]), -1.0
    for i in range(len(pts) - 1):
        d = abs(pts[i + 1][0] - pts[i][0]) + abs(pts[i + 1][1] - pts[i][1])
        if d > bl:
            bl, best = d, (pts[i], pts[i + 1])
    (x0, y0), (x1, y1) = best
    return [(x0 + x1) / 2.0, (y0 + y1) / 2.0]


def _legend(model, margin, top, cw):
    leg = model["legend"]
    x0 = margin
    y = top
    rows = []
    items = []          # 每个图例项：{kind, label, box, ...}
    font = F_LEG
    row_h = 26.0
    cur_x = x0
    for it in leg["relations"]:
        w = 34.0 + T.text_w(it["label"], font) + 16.0
        badge = 10.0 if it.get("badge") else 0.0
        w += badge
        if cur_x + w > cw - margin:
            cur_x = x0
            y += row_h
        items.append({"kind": "rel", "key": it["key"], "label": it["label"],
                      "x": cur_x, "y": y, "w": w,
                      "swatch": [cur_x, y - 5.0, cur_x + 30.0, y + 5.0],
                      "spec": it})
        cur_x += w + 8.0
    if items:
        y += row_h
    # 编码：填充（表达量）与线宽（证据）
    cur_x = x0
    for f in leg["fills"]:
        w = 118.0 + T.text_w(f["label"], font) + 14.0
        if cur_x + w > cw - margin:
            cur_x = x0
            y += row_h
        items.append({"kind": "fill", "x": cur_x, "y": y, "w": w,
                      "bar": [cur_x, y - 6.0, cur_x + 96.0, y + 6.0],
                      "label": f["label"], "stops": f["stops"],
                      "note": f.get("note") or ""})
        cur_x += w + 14.0
    if leg["fills"]:
        y += row_h
    cur_x = x0
    for wd in leg["widths"]:
        w = 44.0 + T.text_w(wd["label"], font) + 16.0
        if cur_x + w > cw - margin:
            cur_x = x0
            y += row_h
        items.append({"kind": "width", "x": cur_x, "y": y, "w": w,
                      "line": [cur_x, y, cur_x + 32.0, y], "label": wd["label"],
                      "lw": wd["width"]})
        cur_x += w + 8.0
    if leg["widths"]:
        y += row_h
    # 形状（实体类别）
    cur_x = x0
    for kd in leg["kinds"]:
        w = 26.0 + T.text_w(kd["label"], font) + 14.0
        if cur_x + w > cw - margin:
            cur_x = x0
            y += row_h
        items.append({"kind": "shape", "x": cur_x, "y": y, "w": w,
                      "box": [cur_x, y - 7.0, cur_x + 18.0, y + 7.0],
                      "label": kd["label"], "shape": kd["shape"],
                      "italic": kd.get("italic")})
        cur_x += w + 8.0
    if leg["kinds"]:
        y += row_h
    return {"items": items, "top": top, "bottom": y, "font": font,
            "rule": [x0, top - 8.0, cw - margin, top - 8.0]}


def _clear_targets(bands, nodes, leg, w, h):
    """所有"框线"：画布、区室带、节点盒、图例色块与色条、图例分隔线。"""
    frames = []
    for b in bands:
        frames.append({"name": "区室带·" + b["label"], "x0": 18.0, "y0": b["y0"],
                       "x1": w - 14.0, "y1": b["y1"]})
    for k, g in nodes.items():
        frames.append({"name": "节点·" + g["display"], "x0": g["x0"], "y0": g["y0"],
                       "x1": g["x1"], "y1": g["y1"], "node": k})
    for it in leg["items"]:
        for key in ("swatch", "bar", "box"):
            if it.get(key):
                b = it[key]
                frames.append({"name": "图例·" + it.get("label", ""), "x0": b[0],
                               "y0": b[1], "x1": b[2], "y1": b[3]})
    return frames


def text_box(x, y, s, size, anchor="start"):
    w = T.text_w(s or "", size)
    x0 = {"middle": x - w / 2.0, "end": x - w}.get(anchor, x)
    return {"x0": x0, "y0": y - size * 0.86, "x1": x0 + w, "y1": y + size * 0.26}
