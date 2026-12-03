#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""布局层：分层有向图布局 + 分组外框 + 标题/图例几何 + 几何硬伤检测。

只做"够用且可解释"的布局，不追求最优：
1. 分层：按最长路径定层号，回边（来自环）单独标记，画成绕行折线，不改变层序；
2. 层内：按出现顺序均分，整层在画布内水平居中，父子尽量同轴以减少折线；
3. 尺寸：先按文本宽度算盒子，再统一层高，避免文字溢出（溢出是硬伤，宁可盒子大）；
4. 分组：同组节点共用一个虚线外框，框上留标题位，框内留内边距；
5. 图面三块——标题带、图例带、图形区——**先算占位再摆节点**，从结构上杜绝
   "标题压图例""图例压分组框"这类只在渲染后才发现的叠字（这是本层的核心约束，
   不是事后打补丁）。

坐标一律用 SVG 的左上原点 + y 向下；渲染层负责换算成 PDF 的左下原点。
"""

import math
import re

CJK_W = 1.0     # 中文字宽 ≈ 字号
ASCII_W = 0.55  # 西文字宽 ≈ 0.55 字号（含字间自然间隙）
LINE_H = 1.45

# 下标/上标：渲染层与度量层都必须按同一规则处理，否则盒宽与字形对不上。
SUB_MAP = {chr(0x2080 + i): str(i) for i in range(10)}
SUP_MAP = {chr(0x2070 + i): str(i) for i in range(10)}
SUP_MAP.update({"\u00b2": "2", "\u00b3": "3", "\u00b9": "1"})
SUB_SCALE = 0.72
SUP_SCALE = 0.72

GROUP_TOP_PAD = 32   # 分组框顶边相对节点顶部的留白（分组标题要站在这条带里，且不许贴到节点框）
TEXT_CLEAR = 5.0     # 文字与任何框线之间必须留出的净空（pt），压框=硬伤


def segments(s):
    """拆成 [(char, size_factor, dy_factor)]。

    下标（₂ 等）换成等宽数字并缩小下移、上标（² 等）缩小上移——
    Unicode 上下标字形在中文 CID 字体里常缺失，直接排会掉字或变成方块；
    换成"数字 + 缩小 + 位移"既保住了 CO₂ 的语义，又保证任何字体都能出字。
    """
    out = []
    for ch in (s or ""):
        if ch in SUB_MAP:
            out.append((SUB_MAP[ch], SUB_SCALE, 0.22))
        elif ch in SUP_MAP:
            out.append((SUP_MAP[ch], SUP_SCALE, -0.36))
        else:
            out.append((ch, 1.0, 0.0))
    return out


def _char_w(ch, font, size_factor=1.0):
    if ord(ch) > 0x2E80:
        k = CJK_W
    else:
        k = ASCII_W
        if ch in " -–—":
            k = 0.34 if ch != " " else 0.30
        elif ch in ".,:;'`!|":
            k = 0.30
        elif ch in "()[]{}":
            k = 0.38
        elif ch in "/\\+=":
            k = 0.42
    return font * size_factor * k


def text_w(s, font):
    return sum(_char_w(ch, font, k) for ch, k, _dy in segments(s))


def runs(s, font):
    """把字符合并成连续段：[(text, size, dy_px, kind)]，kind 用于 PDF 的 Tz 补偿。

    段的分界有四类：字号/基线变化（上下标）、字符集变化（CJK↔西文）、
    字宽档位变化（连字符/标点比字母窄）、显式换行。
    **必须按字宽档位拆段**：PDF 的 Tz 是整段统一横向缩放，
    把 "·" 和 "M" 放在同一段里，只能取平均，窄字符边上就会空出一块。
    """
    out = []
    for ch, k, dy in segments(s):
        kind = "cjk" if ord(ch) > 0x2E80 else "lat"
        wclass = round(_char_w(ch, 1.0, k), 4)
        sig = (round(k, 4), round(dy, 4), kind, wclass)
        if out and out[-1][0] == sig:
            out[-1] = (sig, out[-1][1] + ch)
        else:
            out.append((sig, ch))
    res = []
    for (k, dy, kind, _wc), txt in out:
        res.append({"text": txt, "size": font * k, "dy": dy * font, "kind": kind})
    return res


def wrap(label, font, max_w):
    """按宽度折行；中文按字断，西文按词断。返回行列表。"""
    label = (label or "").strip()
    if not label:
        return [""]
    if text_w(label, font) <= max_w:
        return [label]
    lines, cur = [], ""
    for ch in label:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if text_w(cur + ch, font) > max_w and cur:
            if ord(ch) < 0x2E80 and " " in cur:
                head, tail = cur.rsplit(" ", 1)
                lines.append(head)
                cur = tail + ch
            else:
                lines.append(cur)
                cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines or [""]


def node_size(label, font=13, pad_x=12, pad_y=10, min_w=96, max_w=210):
    lines = wrap(label, font, max_w - 2 * pad_x)
    w = max(min_w, min(max_w, max(text_w(l, font) for l in lines) + 2 * pad_x))
    h = int(len(lines) * font * LINE_H + 2 * pad_y)
    return w, h, lines


# ---------------------------------------------------------------- 判断节点（菱形）

# 流程图里"判断/分支"必须是菱形，方框会被读成处理步骤。判定只认材料里的线索，
# 不猜：分组叫"判断/决策/条件"，或标签本身就是个条件式（带 ? ≥ <= 若 是否）。
JUDGE_GROUPS = ("判断", "决策", "判定", "条件", "分支", "闸门",
                "decision", "branch", "condition", "gate", "check")
JUDGE_LABEL_RE = re.compile(r"[?？]|≥|<=|>=|≤|是否|^若|^如果|^当")


def is_judge(node):
    g = (node.get("group") or "").strip().lower()
    if g and any(w in g for w in JUDGE_GROUPS):
        return True
    return bool(JUDGE_LABEL_RE.search(node.get("label") or ""))


def judge_size(label, font=13, max_w=132):
    """判断节点的外接框。

    菱形内能放下的矩形最多只有外接矩形的一半（面积 0.5·W·H），所以文字必须
    先收窄折行——否则四个字角一定顶出菱形斜边，就变成"文字压框"了。
    """
    pad_x = 10
    lines = wrap(label, font, max_w - 2 * pad_x)
    tw = max(text_w(l, font) for l in lines)
    th = len(lines) * font * LINE_H
    return (int(math.ceil(2.15 * tw + 14)), int(math.ceil(2.15 * th + 14)), lines)


def ranks(nodes, edges):
    """最长路径分层；环通过 DFS 断开（被断的边记为回边）。"""
    ids = [n["id"] for n in nodes]
    out = {i: [] for i in ids}
    for e in edges:
        if e["src"] in out and e["dst"] in out and e["src"] != e["dst"]:
            out[e["src"]].append(e["dst"])
    color = {i: 0 for i in ids}
    back = set()

    def dfs(u):
        color[u] = 1
        for v in out[u]:
            if color.get(v) == 1:
                back.add((u, v))
            elif color.get(v) == 0:
                dfs(v)
        color[u] = 2

    for i in ids:
        if color[i] == 0:
            dfs(i)

    indeg2 = {i: 0 for i in ids}
    for u in out:
        for v in out[u]:
            if (u, v) not in back:
                indeg2[v] += 1
    rank = {i: 0 for i in ids}
    queue = [i for i in ids if indeg2[i] == 0] or ids[:1]
    seen = 0
    while queue:
        u = queue.pop(0)
        seen += 1
        for v in out[u]:
            if (u, v) in back:
                continue
            rank[v] = max(rank[v], rank[u] + 1)
            indeg2[v] -= 1
            if indeg2[v] == 0:
                queue.append(v)
    if seen < len(ids):  # 还有孤立环，按出现顺序摊平到最后一层之后
        base = max(rank.values()) + 1 if rank else 0
        for i in ids:
            if indeg2[i] > 0:
                rank[i] = base
    return rank, back


# ---------------------------------------------------------------- 图例几何

def legend_geom(items, font=13, x0=40, y0=68, max_w=760,
                swatch=30, pad_text=8, gap_item=24):
    """图例排成横向条带，超宽自动换行。返回每条图例的**确定坐标**。

    图例位置在这里算死，渲染层只负责照着画——这样 SVG 与 PDF 不可能各画各的
    （旧版就是 SVG 放底部、PDF 放顶部，两个文件打开看到两张不同的图）。
    """
    row_h = font + 12
    out, cx, cy, row = [], x0, y0, 0
    for it in items:
        tw = text_w(it["label"], font - 2)
        need = swatch + pad_text + tw
        if cx > x0 and cx + need > max_w:
            row += 1
            cx = x0
        y_mid = y0 + row * row_h + row_h / 2.0
        out.append({"key": it["key"], "label": it["label"], "color": it["color"],
                    "dash": it.get("dash") or "", "head": it.get("head") or "arrow",
                    "x0": cx, "x1": cx + swatch, "y": y_mid,
                    "tx": cx + swatch + pad_text, "ty": y_mid + (font - 2) * 0.35})
        cx += need + gap_item
    rows = row + 1 if items else 0
    width = (cx - gap_item - x0) if items else 0
    return {"items": out, "rows": rows, "row_h": row_h, "x0": x0,
            "y0": y0, "y1": y0 + rows * row_h, "width": width}


# ---------------------------------------------------------------- 主布局

def layout(model, min_width=560, margin=40, font=13, hgap=42, vgap=64,
           legend_max_w=760):
    """返回几何：节点框、组框、边路径、标题/图例占位、画布尺寸。"""
    nodes = model["nodes"]
    edges = model["edges"]
    rank, back = ranks(nodes, edges)

    sizes = {}
    for n in nodes:
        if is_judge(n):
            w, h, lines = judge_size(n["label"], font)
            sizes[n["id"]] = {"w": w, "h": h, "lines": lines, "shape": "diamond"}
        else:
            w, h, lines = node_size(n["label"], font)
            sizes[n["id"]] = {"w": w, "h": h, "lines": lines, "shape": "box"}

    by_rank = {}
    for n in nodes:
        by_rank.setdefault(rank[n["id"]], []).append(n)
    max_rank = max(by_rank) if by_rank else 0

    layer_h, layer_w = {}, {}
    for r, ns in by_rank.items():
        layer_h[r] = max(sizes[n["id"]]["h"] for n in ns)
        layer_w[r] = sum(sizes[n["id"]]["w"] for n in ns) + hgap * (len(ns) - 1)
    max_layer_w = max(layer_w.values()) if layer_w else 0

    # ---- 1) 标题带 + 图例带先占位（顺序：标题 → 图例 → 图形）
    title_font = font + 5
    title = model.get("title") or ""
    fig_id = model.get("figure_id") or ""
    title_y = margin - 4
    title_w = text_w(title, title_font)
    fig_w = text_w(fig_id, font - 1)

    leg = legend_geom(model.get("legend") or [], font=font, x0=margin,
                      y0=title_y + title_font + 14, max_w=legend_max_w)
    # 图形区起点要给"分组框顶边留白（26）"再留 4pt 余量：
    # 否则分组框会往上顶进图例带，虚线正好从图例文字底下穿过去——字压框。
    body_top = leg["y1"] + 18
    node_top = body_top + GROUP_TOP_PAD + 4

    # ---- 2) 画布宽：由「最宽面板」决定（面板化后不再按层宽算）
    rank_of = {}
    for r, ns in by_rank.items():
        for n in ns:
            rank_of[n["id"]] = r
    # 面板宽上限 / 同排总宽按目标宽高比自适应：避免面板一路下堆成竖长条
    gidx, node_group = _group_index(model, rank_of)
    panel_edge = _panel_edges(model, gidx, node_group)
    wrap_w, row_max_w = _choose_layout(model, sizes, rank_of, hgap, panel_edge)
    plan0 = _panel_plan(model, sizes, rank_of, hgap, wrap_w)
    rows0 = _pack(plan0, panel_edge, row_max_w)
    widest = max([sum(plan0[i]["w"] for i in row) + PANEL_GAP * (len(row) - 1)
                  for row in rows0] or [0])
    canvas_w = max(widest + 2 * margin,
                   leg["width"] + 2 * margin,
                   title_w + fig_w + 2 * margin + 40,
                   min_width)
    canvas_w = int(math.ceil(canvas_w))

    # ---- 3) 先摆一遍；侧车道绕行会往右突出，量出来再重摆一次（保证水平居中）
    pos, groups, paths, canvas_h = _place(by_rank, layer_h, layer_w, sizes, edges, back,
                                          model, canvas_w, max_rank, margin, hgap, vgap,
                                          node_top, font, wrap_w, row_max_w)
    need_w = margin
    for p in paths:
        need_w = max(need_w, max(x for x, _y in p["points"]) + margin)
    if need_w > canvas_w:
        canvas_w = int(math.ceil(need_w))
        pos, groups, paths, canvas_h = _place(by_rank, layer_h, layer_w, sizes, edges, back,
                                              model, canvas_w, max_rank, margin, hgap, vgap,
                                              node_top, font, wrap_w, row_max_w)

    geo = {"pos": pos, "groups": groups, "paths": paths,
           "width": canvas_w, "height": canvas_h, "font": font,
           "back_edges": len(back),
           "title": {"x": margin, "y": title_y, "font": title_font,
                     "text": title, "fig": fig_id, "fig_w": fig_w},
           "legend": leg, "content_top": body_top}
    # 边标签避让：压到节点框、或压到分组框的**边框线**就换个位置。
    # 注意只避边框不避框内——标签本来就该落在分组框里，把整框当障碍会把它顶到节点上去。
    obstacles = [_rect(p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"])
                 for p in pos.values()]
    for g in groups:
        obstacles += _border_strips(_rect(g["x0"], g["y0"], g["x1"], g["y1"]), t=5.0)
    placed = []
    for p in paths:
        _place_label(p, obstacles + placed, font)
        if p.get("label_box"):
            placed.append(p["label_box"])

    # 画布必须装得下所有东西：标签被推到远离主干的位置后，可能顶出右边界，
    # 渲染时就变成半个字（以前自检只查重叠不查越界，这种残字一直没被发现）。
    right, bottom = margin, margin
    for q in pos.values():
        right = max(right, q["x"] + q["w"])
        bottom = max(bottom, q["y"] + q["h"])
    for b in placed:
        if b:
            right = max(right, b["x1"])
            bottom = max(bottom, b["y1"])
    geo["width"] = int(math.ceil(max(geo["width"], right + margin)))
    geo["height"] = int(math.ceil(max(geo["height"], bottom + margin)))
    return geo


def canvas_overflow(geo):
    """统计被画布边界裁掉的东西。返回可读清单，空表示没有越界。"""
    W, H = geo["width"], geo["height"]
    bad = []
    for nid, q in geo["pos"].items():
        if q["x"] < 0 or q["y"] < 0 or q["x"] + q["w"] > W or q["y"] + q["h"] > H:
            bad.append("节点 %s 超出画布" % nid)
    for p in geo["paths"]:
        b = p.get("label_box")
        if b and (b["x0"] < 0 or b["y0"] < 0 or b["x1"] > W or b["y1"] > H):
            bad.append("关系标签「%s」超出画布" % (p["edge"].get("label") or ""))
    return bad


PANEL_PAD_X = 20        # 面板左右内边距
PANEL_PAD_BOTTOM = 16   # 面板底部内边距
ROW_GAP = 34            # 面板内多行节点之间的行距（要容得下一行关系标签）
PANEL_GAP = 48          # 面板之间的纵向间距（走线净空带）
LANE_GAP = 26           # 侧车道距最右面板的距离
WRAP_W = 760            # 单个面板内一行的宽度上限（默认值，实际取 TARGET_RATIO 自适应结果）
WRAP_CANDIDATES = (620, 760, 900, 1040, 1180, 1320, 1480, 1660, 1860)
ROW_W_FACTORS = (1.0, 1.5, 2.0, 2.6, 3.2, 4.0)   # 同排面板总宽 = 最宽面板 × 系数
TARGET_RATIO = 1.42    # 目标宽高比：接近 PPT 正文区，竖长条投影时会被缩得看不清


def _pack(plan, panel_edge, max_row_w):
    """把面板排成若干"排"，同排面板左右并排，排与排上下堆叠。

    关键约束：**同一排里的面板之间不允许有连线**。这样跨面板连线只会发生在
    不同排之间，走向仍是"上一排 → 排间净空带 → 下一排"，原有的竖向走线逻辑
    不用改，也不会出现横穿面板内部的线。

    不满足就另起一排。面板宽窄差别很大时这样会留下横向空隙，但换来的是
    组框在几何上永不相交、连线永不穿框。
    """
    rows, cur, cur_w = [], [], 0.0
    for i, p in enumerate(plan):
        clash = any(panel_edge.get((min(i, j), max(i, j))) for j in cur)
        add = p["w"] + (PANEL_GAP if cur else 0)
        if cur and (cur_w + add > max_row_w or clash):
            rows.append(cur)
            cur, cur_w = [i], p["w"]
        else:
            cur.append(i)
            cur_w += add
    if cur:
        rows.append(cur)
    return rows


def _aspect(plan, rows):
    """按排布结果估算整幅图的宽高比。"""
    if not plan or not rows:
        return 0.0
    w = 0.0
    for row in rows:
        w = max(w, sum(plan[i]["w"] for i in row) + PANEL_GAP * (len(row) - 1))
    h = 0.0
    for row in rows:
        h += max(plan[i]["h"] for i in row) + PANEL_GAP
    h -= PANEL_GAP
    return (w / h) if h > 0 else 0.0


def _choose_layout(model, sizes, rank_of, hgap, panel_edge):
    """挑「面板内宽上限 × 同排总宽」的组合，使整幅图尽量接近 TARGET_RATIO。

    面板化把图从摊开变成了纵向堆叠，全部单排堆下来会得到一根 0.65 的竖条；
    放进 PPT 正文区只能占中间一条，节点反而比朴素画法更小。所以这里同时搜
    面板内换行宽度和同排允许的总宽，让面板既能"宽而扁"，又能左右并排。
    """
    best, best_cost = (WRAP_W, 1e9), None
    for wrap in WRAP_CANDIDATES:
        plan = _panel_plan(model, sizes, rank_of, hgap, wrap)
        widest = max([p["w"] for p in plan] or [1.0])
        for f in ROW_W_FACTORS:
            rows = _pack(plan, panel_edge, widest * f)
            r = _aspect(plan, rows)
            if r <= 0:
                continue
            cost = abs(math.log(r / TARGET_RATIO))
            cost += 0.02 * sum(len(p["rows"]) for p in plan)     # 面板内行多 → 标签易撞线
            cost += 0.05 * (len(rows) - 1)                       # 排数多 → 跨排走线多
            if best_cost is None or cost < best_cost:
                best, best_cost = (wrap, widest * f), cost
    return best


def _panel_plan(model, sizes, rank_of, hgap, wrap_w=None):
    """把节点按 group 切成**互不相交的面板**，面板内按层序排行、超宽换行。

    旧实现是"按层摆一行，分组框取成员包围盒"，成员跨层时包围盒必然互相穿插
    （真文献压力测试里 phenotype 组框被 metabolism 压掉半个字）。面板化之后，
    每个 group 独占一块横向区域，组框在几何上不可能重叠。
    """
    limit = wrap_w or WRAP_W
    buckets = _group_buckets(model)
    plan = []
    for lab in _group_order(model, rank_of, buckets):
        ms = sorted(buckets[lab], key=lambda n: (rank_of.get(n["id"], 0), n["id"]))
        rows, cur, cur_w = [], [], 0.0
        for n in ms:
            w = sizes[n["id"]]["w"]
            add = w + (hgap if cur else 0)
            if cur and cur_w + add > limit:
                rows.append(cur)
                cur, cur_w = [n], w
            else:
                cur.append(n)
                cur_w += add
        if cur:
            rows.append(cur)
        row_w = [sum(sizes[n["id"]]["w"] for n in r) + hgap * (len(r) - 1) for r in rows]
        row_h = [max(sizes[n["id"]]["h"] for n in r) for r in rows]
        pw = (max(row_w) if row_w else 0) + 2 * PANEL_PAD_X
        ph = (GROUP_TOP_PAD + sum(row_h) + ROW_GAP * (len(rows) - 1) + PANEL_PAD_BOTTOM)
        plan.append({"label": lab, "rows": rows, "w": pw, "h": ph, "row_h": row_h})
    return plan


def _group_buckets(model):
    b = {}
    for n in model["nodes"]:
        b.setdefault(n.get("group") or "", []).append(n)
    return b


def _group_order(model, rank_of, buckets=None):
    """面板顺序 = 组内最小层序，同层按 groups 声明顺序。"""
    buckets = buckets if buckets is not None else _group_buckets(model)
    order = {g["label"]: i for i, g in enumerate(model.get("groups") or [])}

    def key(lab):
        ms = buckets.get(lab) or []
        mr = min([rank_of.get(n["id"], 99) for n in ms] or [99])
        return (mr, order.get(lab, 999))

    return sorted(buckets, key=key)


def _group_index(model, rank_of):
    labs = _group_order(model, rank_of)
    gidx = {lab: i for i, lab in enumerate(labs)}
    node_group = {n["id"]: (n.get("group") or "") for n in model["nodes"]}
    return gidx, node_group


def _panel_edges(model, gidx, node_group):
    """面板两两之间的连线存在性。同排并排的前提就是这里没有 True。"""
    pe = {}
    for e in model["edges"]:
        ga, gb = node_group.get(e["src"]), node_group.get(e["dst"])
        if not ga or not gb or ga == gb:
            continue
        i, j = gidx.get(ga), gidx.get(gb)
        if i is None or j is None:
            continue
        pe[(min(i, j), max(i, j))] = True
    return pe


def _seg_hits_rect(p0, p1, r, pad=4.0):
    """轴对齐线段是否穿过矩形（含 pad 外扩）。"""
    x0, y0 = p0
    x1, y1 = p1
    rx0, ry0 = r["x"] - pad, r["y"] - pad
    rx1, ry1 = r["x"] + r["w"] + pad, r["y"] + r["h"] + pad
    if abs(y0 - y1) < 0.5:                       # 水平段
        if not (ry0 < y0 < ry1):
            return False
        a, b = min(x0, x1), max(x0, x1)
        return b > rx0 and a < rx1
    if abs(x0 - x1) < 0.5:                       # 竖直段
        if not (rx0 < x0 < rx1):
            return False
        a, b = min(y0, y1), max(y0, y1)
        return b > ry0 and a < ry1
    return False


def _near_back(a, b, pos):
    """回边（环/回流）的就近折回路线。

    以前一律拉到"全局最右车道"再回来：化学催化循环、工艺回流这类图里，
    一条回边要横穿整幅图，又长又容易和别的线交叉，读者看不出它是"绕回来"。

    现在按代价从小到大试四类通道，取第一条不穿任何节点的：
      1. 右侧就近外挪；2. 左侧就近外挪；
      3. 抬到全图顶部空白带再横过去；4. 压到全图底部空白带再横过去。
    化学循环回左上角的催化剂、工艺回流回前段，靠的就是 3/4 这两类。
    """
    others = [q for q in pos.values() if q is not a and q is not b]
    ay, by = a["y"] + a["h"] / 2.0, b["y"] + b["h"] / 2.0
    right_edge, left_edge = a["x"] + a["w"], a["x"]
    cands = []

    for st in (20, 32, 46, 64, 86, 112, 144, 180):
        x = max(a["x"] + a["w"], b["x"] + b["w"]) + st
        cands.append(([(right_edge, ay), (x, ay), (x, by), (b["x"] + b["w"], by)], x))
    for st in (20, 32, 46, 64, 86, 112, 144, 180):
        x = min(a["x"], b["x"]) - st
        cands.append(([(left_edge, ay), (x, ay), (x, by), (b["x"], by)], x))

    if others:
        lefts = [q["x"] for q in others] + [a["x"], b["x"]]
        rights = [q["x"] + q["w"] for q in others] + [right_edge, b["x"] + b["w"]]
        tops = [q["y"] for q in others] + [a["y"], b["y"]]
        bots = [q["y"] + q["h"] for q in others] + [a["y"] + a["h"], b["y"] + b["h"]]
        for side_x in (min(lefts) - 22, max(rights) + 22):
            for up in (True, False):
                yline = (min(tops) - 22) if up else (max(bots) + 22)
                sx = a["x"] if side_x < a["x"] else right_edge
                sy = a["y"] if up else a["y"] + a["h"]
                ey = b["y"] if up else b["y"] + b["h"]
                cands.append(([(sx, ay), (side_x, ay), (side_x, yline),
                               (b["cx"], yline), (b["cx"], ey)], side_x))

    for pts, x in cands:
        if not any(_seg_hits_rect(p0, p1, q)
                   for p0, p1 in zip(pts, pts[1:]) for q in others):
            return pts, x
    return None, None


def _back_label(pts, bx, pos):
    """回边标签挂在最长竖段的外侧：通道在图的左边就挂左边，否则挂右边。"""
    best, best_len = None, 0.0
    for p0, p1 in zip(pts, pts[1:]):
        if abs(p0[0] - p1[0]) < 0.5 and abs(p1[1] - p0[1]) > best_len:
            best, best_len = (p0, p1), abs(p1[1] - p0[1])
    if not best:
        return (bx, pts[0][1])
    lefts = [q["x"] for q in pos.values()]
    x = bx - 15.0 if (lefts and bx <= min(lefts)) else bx + 15.0
    return (x, (best[0][1] + best[1][1]) / 2.0)


def _xoverlap(a, b):
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]


def _blocked(pos, ids, node, down=True):
    """同面板内，node 的下方（或上方）有没有挡路的节点。"""
    for oid in ids:
        q = pos.get(oid)
        if q is None or q is node:
            continue
        if down and q["y"] > node["y"] + 1 and _xoverlap(node, q):
            return True
        if (not down) and q["y"] + q["h"] < node["y"] - 1 and _xoverlap(node, q):
            return True
    return False


def _place(by_rank, layer_h, layer_w, sizes, edges, back, model, canvas_w,
           max_rank, margin, hgap, vgap, body_top, font, wrap_w=None, row_max_w=None):
    """面板化摆放：每个 group 一块互不相交的区域，跨面板走线走净空带/侧车道。"""
    rank_of = {}
    for r, ns in by_rank.items():
        for n in ns:
            rank_of[n["id"]] = r

    plan = _panel_plan(model, sizes, rank_of, hgap, wrap_w)
    gidx, node_group = _group_index(model, rank_of)
    panel_edge = _panel_edges(model, gidx, node_group)
    rows = _pack(plan, panel_edge, row_max_w or 1e9)

    row_w = [sum(plan[i]["w"] for i in row) + PANEL_GAP * (len(row) - 1) for row in rows]
    fig_w = max(row_w) if row_w else 0.0
    x_left = max(margin, (canvas_w - fig_w) / 2.0)

    pos = {}
    panels = [None] * len(plan)
    row_of = [0] * len(plan)
    y = body_top
    for ri, row in enumerate(rows):
        x = x_left + (fig_w - row_w[ri]) / 2.0
        for i in row:
            p = plan[i]
            panels[i] = {"x0": x, "y0": y, "x1": x + p["w"], "y1": y + p["h"]}
            row_of[i] = ri
            x += p["w"] + PANEL_GAP
        y += max(plan[i]["h"] for i in row) + PANEL_GAP

    for i, p in enumerate(plan):
        box, yy = panels[i], panels[i]["y0"] + GROUP_TOP_PAD
        for row, rh in zip(p["rows"], p["row_h"]):
            rw = sum(sizes[n["id"]]["w"] for n in row) + hgap * (len(row) - 1)
            x = box["x0"] + (p["w"] - rw) / 2.0
            for n in row:
                s = sizes[n["id"]]
                pos[n["id"]] = {"x": x, "y": yy + (rh - s["h"]) / 2.0,
                                "w": s["w"], "h": s["h"], "lines": s["lines"],
                                "rank": rank_of[n["id"]], "cx": x + s["w"] / 2.0,
                                "cy": yy + (rh - s["h"]) / 2.0 + s["h"] / 2.0,
                                "shape": s.get("shape", "box")}
                x += s["w"] + hgap
            yy += rh + ROW_GAP
    canvas_h = int(math.ceil(y - PANEL_GAP + margin))

    # 人工微调位移（edit.py 的 move 操作落在这里）：只挪被点名的节点，
    # 其余节点与分组框按新位置重算——图注/Caption 不会被顺手改掉
    for nid, off in (model.get("overrides") or {}).items():
        if nid in pos:
            pos[nid]["x"] += float(off.get("dx") or 0)
            pos[nid]["y"] += float(off.get("dy") or 0)
            pos[nid]["cx"] = pos[nid]["x"] + pos[nid]["w"] / 2.0
            pos[nid]["cy"] = pos[nid]["y"] + pos[nid]["h"] / 2.0
    if model.get("caption"):
        canvas_h += 26

    src_of = {g["label"]: g.get("source") for g in (model.get("groups") or [])}
    groups = []
    for p, box in zip(plan, panels):
        if not p["rows"] or not p["label"]:
            continue
        groups.append({"label": p["label"], "x0": box["x0"], "y0": box["y0"],
                       "x1": box["x1"], "y1": box["y1"],
                       "label_x": box["x0"] + 12, "label_y": box["y0"] + 20,
                       "source": src_of.get(p["label"])})

    pid, panel_ids = {}, []
    for i, p in enumerate(plan):
        ids = [n["id"] for row in p["rows"] for n in row]
        panel_ids.append(ids)
        for nid in ids:
            pid[nid] = i
    lane_base = max([b["x1"] for b in panels] or [canvas_w - margin]) + LANE_GAP
    lane_of, lane_n = {}, [0]

    def lane(key):
        """同一个源共用一条主干车道：一个扇出 8 条的枢纽只占一根竖线，
        不会变成 8 根平行线织成的窗帘。不同源才各占一条。"""
        if key in lane_of:
            return lane_of[key]
        x = lane_base + lane_n[0] * 16.0
        lane_n[0] += 1
        lane_of[key] = x
        return x

    band_seen = {}

    def band_slot(ra, rb, src):
        """净空带里同一排间区间内，给不同源分配不同槽位（0..3）。"""
        d = band_seen.setdefault((ra, rb), {})
        if src not in d:
            d[src] = len(d)
        return min(d[src], 3)

    paths = []
    for e in edges:
        a, b = pos.get(e["src"]), pos.get(e["dst"])
        if not a or not b:
            continue
        ia, ib = pid.get(e["src"]), pid.get(e["dst"])
        ra = row_of[ia] if ia is not None else None
        rb = row_of[ib] if ib is not None else None
        is_back = ((ra is not None and rb is not None and rb < ra)
                   or (e["src"], e["dst"]) in back or a["rank"] > b["rank"])
        if is_back:
            segs, bx = _near_back(a, b, pos)
            if segs:
                pts = segs
                la = _back_label(pts, bx, pos)
            else:
                # 就近找不到通道才退到全局右侧主干
                lx = lane(e["src"])
                pts = [(a["x"] + a["w"], a["y"] + a["h"] / 2.0),
                       (lx, a["y"] + a["h"] / 2.0),
                       (lx, b["y"] + b["h"] / 2.0),
                       (b["x"] + b["w"], b["y"] + b["h"] / 2.0)]
                la = (lx + 15.0, (a["y"] + a["h"] / 2.0 + b["y"] + b["h"] / 2.0) / 2.0)
        elif ia == ib:
            same_row = (min(a["y"] + a["h"], b["y"] + b["h"]) -
                        max(a["y"], b["y"])) > 2
            if a["rank"] == b["rank"]:
                ymid = max(a["y"] + a["h"], b["y"] + b["h"]) + 18
                pts = [(a["cx"], a["y"] + a["h"]), (a["cx"], ymid),
                       (b["cx"], ymid), (b["cx"], b["y"])]
                la = _label_point(pts)
            elif same_row:
                # 同一排左右相邻/跨越：先看两点之间隔着别的节点吗
                y = (max(a["y"], b["y"]) +
                     min(a["y"] + a["h"], b["y"] + b["h"])) / 2.0
                lo, hi = min(a["cx"], b["cx"]), max(a["cx"], b["cx"])
                between = [q for q in pos.values()
                           if q is not a and q is not b
                           and q["x"] > lo - 1 and q["x"] + q["w"] < hi + 1
                           and q["y"] < y + 4 and q["y"] + q["h"] > y - 4]
                if between:
                    # 中间隔着节点：横连会从那个框里穿过去。绕到这一排下面走。
                    ylo = max(a["y"] + a["h"], b["y"] + b["h"]) + 22
                    pts = [(a["cx"], a["y"] + a["h"]), (a["cx"], ylo),
                           (b["cx"], ylo), (b["cx"], b["y"] + b["h"])]
                    la = ((a["cx"] + b["cx"]) / 2.0, ylo - 10)
                else:
                    if b["cx"] >= a["cx"]:
                        pts = [(a["x"] + a["w"], y), (b["x"], y)]
                        gap = b["x"] - (a["x"] + a["w"])
                    else:
                        pts = [(a["x"], y), (b["x"] + b["w"], y)]
                        gap = a["x"] - (b["x"] + b["w"])
                    midx = (pts[0][0] + pts[1][0]) / 2.0
                    lab = (e.get("label") or "").strip()
                    wlab = text_w(lab, font - 3) + 8 if lab else 0
                    if wlab and wlab + 11 <= gap:
                        # 缝隙塞得下就放正中：白底断线，一眼看出属于这根短连线
                        la = (midx, y)
                    else:
                        # 塞不下就抬到框顶之上（分组框的留白带里），绝不压框边
                        la = (midx, min(a["y"], b["y"]) - 11)
            else:
                p0, p1 = (a["cx"], a["y"] + a["h"]), (b["cx"], b["y"])
                if abs(a["cx"] - b["cx"]) < 2:
                    pts = [p0, p1]
                else:
                    mid = (p0[1] + p1[1]) / 2.0
                    pts = [p0, (p0[0], mid), (p1[0], mid), p1]
                la = _label_point(pts)
        else:
            # 跨面板：先看上下游在本面板内有没有被同组节点挡住
            down = _blocked(pos, panel_ids[ia], a, down=True)
            up = _blocked(pos, panel_ids[ib], b, down=False)
            if down or up:
                lx = lane(e["src"])
                s0 = (a["x"] + a["w"], a["y"] + a["h"] / 2.0) if down else (a["cx"], a["y"] + a["h"])
                e0 = (b["x"] + b["w"], b["y"] + b["h"] / 2.0) if up else (b["cx"], b["y"])
                pts = [s0, (lx, s0[1]), (lx, e0[1]), e0]
                la = (lx + 15.0, (s0[1] + e0[1]) / 2.0)
            else:
                # 排间净空带里，不同源各占一条横干线，避免两根线几何上完全重合
                # （重合时读者只看见一根线，却挂着两条关系标签）
                slot = band_slot(ra, rb, e["src"])
                off = slot * 9.0 - 13.5
                gap1 = panels[ia]["y1"] + PANEL_GAP / 2.0 + off
                gap2 = panels[ib]["y0"] - PANEL_GAP / 2.0 + off
                p0, p1 = (a["cx"], a["y"] + a["h"]), (b["cx"], b["y"])
                if rb == ra + 1:
                    pts = [p0, (p0[0], gap1), (p1[0], gap1), p1]
                    # 标签落在「干线」与「目标面板顶边」之间的净空带里：一定不压框，
                    # 又正对着自己那根下扎的箭头，归属清楚
                    la = (p1[0], (gap1 + panels[ib]["y0"]) / 2.0)
                else:
                    # 跨两排以上：先在"起点/终点右侧"就近找竖向通道，找不到才拉全局主干。
                    # 一律用全局主干的话，这类边会横穿整幅图，和最右侧那一束线搅在一起。
                    others = [q for q in pos.values() if q is not a and q is not b]
                    pts, chx = None, None
                    for st in (26, 40, 58, 80, 108, 140, 180, 230):
                        x = max(a["x"] + a["w"], b["x"] + b["w"]) + st
                        cand = [p0, (p0[0], gap1), (x, gap1),
                                (x, gap2), (p1[0], gap2), p1]
                        if not any(_seg_hits_rect(u, v, q)
                                   for u, v in zip(cand, cand[1:]) for q in others):
                            pts, chx = cand, x
                            break
                    if pts is None:
                        lx = lane(e["src"])
                        pts, chx = [p0, (p0[0], gap1), (lx, gap1),
                                    (lx, gap2), (p1[0], gap2), p1], lx
                    la = _back_label(pts, chx, pos)
        paths.append({"edge": e, "points": pts, "back": is_back,
                      "label_at": la})
    return pos, groups, paths, canvas_h


def by_rank_items(by_rank):
    out = []
    for _r, ns in sorted(by_rank.items()):
        out.extend(ns)
    return out


def _border_strips(r, t=5.0):
    """把一个矩形拆成四条窄带（上下左右边框），用于"别压框线"的碰撞检测。"""
    x0, y0, x1, y1 = r["x0"], r["y0"], r["x1"], r["y1"]
    return [_rect(x0, y0, x1, y0 + t), _rect(x0, y1 - t, x1, y1),
            _rect(x0, y0, x0 + t, y1), _rect(x1 - t, y0, x1, y1)]


def _path_cands(pts):
    """沿整条连线均匀撒候选点：首选靠近目标的那几段，再退到主干上找空位。"""
    out = []
    for a, b in reversed(list(zip(pts, pts[1:]))):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 26:
            continue
        for t in (0.5, 0.35, 0.65, 0.25, 0.78):
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def _place_label(p, obstacles, font):
    """把关系标签放到连线上不压框的位置。

    先在着力点附近小步挪（读起来最贴线），挪不开就沿着整条连线找空位——
    真文献里常有「分组框之间只剩一条窄缝」的情况，只在原地 ±20pt 里试是
    试不出来的，最后会退回原坐标硬压框线上。
    """
    if not (p["edge"].get("label") or "").strip():
        p["label_box"] = None
        return
    base = p["label_at"]
    offs = ((0, 0), (0, -11), (0, 11), (13, 0), (-13, 0), (0, -22), (0, 22),
            (26, 0), (-26, 0), (0, -34), (0, 34), (14, -18), (-14, -18))
    # 避让口径必须和自检的 TEXT_CLEAR 一致：否则"以为放开了"的地方
    # 在 checks.json 里仍被判成压框（净空 3pt < 5pt）
    need = TEXT_CLEAR + 0.5
    for (x, y) in [base] + _path_cands(p["points"]):
        for dx, dy in offs:
            p["label_at"] = (x + dx, y + dy)
            box = _label_box(p, font)
            if not any(_hit(_expand(box, need), r) for r in obstacles):
                p["label_box"] = box
                return
    # 兜底：小半径环形搜索。半径必须收紧——大半径会让标签跑到别的线上去，
    # 读者会把它读成另一条关系的标签，那比压框更坏。
    for rad in (30, 46):
        for ang in range(0, 360, 24):
            a = math.radians(ang)
            p["label_at"] = (base[0] + rad * math.cos(a), base[1] + rad * math.sin(a))
            box = _label_box(p, font)
            if not any(_hit(_expand(box, need), r) for r in obstacles):
                p["label_box"] = box
                return
    p["label_at"] = base
    p["label_box"] = _label_box(p, font)


def _label_box(p, font):
    e = p["edge"]
    lab = (e.get("label") or "").strip()
    if not lab:
        return None
    lx, ly = p["label_at"]
    w = text_w(lab, font - 3) + 8
    return {"x0": lx - w / 2.0, "y0": ly - (font - 3) - 2, "x1": lx + w / 2.0, "y1": ly + 4}


def _mid(pts):
    """取路径中点（按段长比例），用于放关系标签。"""
    if len(pts) == 2:
        return ((pts[0][0] + pts[1][0]) / 2.0, (pts[0][1] + pts[1][1]) / 2.0)
    lens = []
    for a, b in zip(pts, pts[1:]):
        lens.append(math.hypot(b[0] - a[0], b[1] - a[1]))
    half = sum(lens) / 2.0
    acc = 0.0
    for (a, b), L in zip(zip(pts, pts[1:]), lens):
        if acc + L >= half:
            t = (half - acc) / L if L else 0
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        acc += L
    return pts[-1]


def _label_point(pts):
    """标签落点：优先取**进入目标前那段竖线**的中点，退而取最后一段水平段。

    多根边共用一个源时，它们在同一条水平主干上并排并行，若按水平段取点，
    标签会被挤成一串「包含 包含 包含」「促进 促进 促进」——每个词都对不上线。
    改落在各自「往下扎进目标框」的竖线上，标签与目标一一对应，归属一眼可见。
    """
    if len(pts) >= 2:
        a, b = pts[-2], pts[-1]
        # 竖线要有足够长度才敢往中间放标签：短竖线上放，标签必然贴到上下两个框
        if abs(b[0] - a[0]) < 0.5 and abs(b[1] - a[1]) >= 46:
            t = 0.58 if b[1] >= a[1] else 0.42
            return (a[0], a[1] + (b[1] - a[1]) * t)
    for a, b in reversed(list(zip(pts, pts[1:]))):
        if abs(b[1] - a[1]) < 0.5 and abs(b[0] - a[0]) >= 12:
            t = 0.72 if b[0] >= a[0] else 0.28
            return (a[0] + (b[0] - a[0]) * t, a[1])
    return _mid(pts)


# ---------------------------------------------------------------- 几何硬伤

def _hit(a, b, pad=0.0):
    return (a["x0"] < b["x1"] - pad and b["x0"] < a["x1"] - pad and
            a["y0"] < b["y1"] - pad and b["y0"] < a["y1"] - pad)


def _rect(x0, y0, x1, y1):
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}


def _expand(r, d):
    return _rect(r["x0"] - d, r["y0"] - d, r["x1"] + d, r["y1"] + d)


def _anchor_x(x, total, anchor):
    if anchor == "middle":
        return x - total / 2.0
    if anchor == "end":
        return x - total
    return x


def text_box(x, y, s, size, anchor="start"):
    """文字的占位盒（近似）：上边界按 0.86em 升部、下边界按 0.24em 降部。"""
    w = text_w(s or "", size)
    x0 = _anchor_x(x, w, anchor)
    return _rect(x0, y - size * 0.86, x0 + w, y + size * 0.24)


def text_frame(geo, need=None):
    """**文字绝不能压框**。

    逐条检查每一个文字元素（标题/图号/图例文字/分组名/节点名/关系标签）与
    所有「框线」之间是否有净空：
      - 框线 = 分组框的四条窄带 + 节点框的整框；
      - 净空 = need（默认 TEXT_CLEAR=5pt），即文字盒外扩 need 后仍不得与框线相交。
    自己盒子里的字（节点名在自己节点框内、分组名在自己分组框内）不算压框，但跨元素一律算。
    """
    need = TEXT_CLEAR if need is None else need
    font = geo["font"]
    t = geo["title"]
    texts = [("标题", text_box(t["x"], t["y"], t["text"], t["font"]), None)]
    if t["fig"]:
        texts.append(("图号", text_box(geo["width"] - t["x"], t["y"], t["fig"], font - 1, "end"), None))
    for it in geo["legend"]["items"]:
        texts.append(("图例「%s」" % it["label"],
                      text_box(it["tx"], it["ty"], it["label"], font - 2), None))
    for g in geo["groups"]:
        texts.append(("分组名「%s」" % g["label"],
                      text_box(g.get("label_x", g["x0"] + 10),
                               g.get("label_y", g["y0"] + 19), g["label"], font - 2),
                      ("group", g["label"])))
    for nid, p in geo["pos"].items():
        base = p["y"] + (p["h"] - len(p["lines"]) * font * LINE_H) / 2.0 + font
        for i, ln in enumerate(p["lines"]):
            texts.append(("节点名「%s」" % ln,
                          text_box(p["x"] + p["w"] / 2.0, base + i * font * LINE_H, ln, font, "middle"),
                          ("node", nid)))
    for p in geo["paths"]:
        lb = p.get("label_box")
        if lb:
            texts.append(("关系标签「%s」" % p["edge"].get("label", ""), lb, None))

    frames = []
    for g in geo["groups"]:
        for strip in _border_strips(_rect(g["x0"], g["y0"], g["x1"], g["y1"]), t=1.5):
            frames.append((strip, ("group", g["label"]), "分组框"))
    for nid, p in geo["pos"].items():
        frames.append((_rect(p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"]),
                       ("node", nid), "节点框"))

    bad = []
    for name, box, owner in texts:
        for fr, fr_owner, kind in frames:
            if owner == fr_owner:
                continue          # 自己的框，跳过
            if _hit(_expand(box, need), fr):
                bad.append("%s 贴/压 %s%s" % (name, kind,
                                              fr_owner[1] if fr_owner else ""))
    return sorted(set(bad))


def overlaps(geo):
    """节点框两两重叠（硬伤）。"""
    items = list(geo["pos"].items())
    bad = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i][1], items[j][1]
            if (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and
                    a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]):
                bad.append((items[i][0], items[j][0]))
    return bad


def text_fits(geo):
    """标签是否都在盒内（折行后行宽不超过盒宽）。"""
    bad = []
    for nid, p in geo["pos"].items():
        for line in p["lines"]:
            if text_w(line, geo["font"]) > p["w"] - 6:
                bad.append(nid)
                break
    return bad


def text_overlap(geo):
    """边标签压节点框/压分组标题（读不清，硬伤）。"""
    bad = []
    for ax, p in geo["pos"].items():
        box = _rect(p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"])
        for q in geo["paths"]:
            lb = q.get("label_box")
            if lb and _hit(box, lb):
                bad.append("%s^label(%s->%s)" % (ax, q["edge"]["src"], q["edge"]["dst"]))
    return sorted(set(bad))


def chrome_overlap(geo):
    """标题/图例条带压到图形区或分组框（旧版正是在这里出的叠字）。"""
    bad = []
    t = geo["title"]
    title_box = _rect(t["x"], t["y"] - t["font"], t["x"] + text_w(t["text"], t["font"]),
                      t["y"] + 6)
    fig_box = _rect(geo["width"] - 40 - t["fig_w"], t["y"] - t["font"],
                    geo["width"] - 40, t["y"] + 6) if t["fig"] else None
    for g in geo["groups"]:
        gb = _rect(g["x0"], g["y0"], g["x1"], g["y1"])
        if _hit(title_box, gb):
            bad.append("title^group(%s)" % g["label"])
        if fig_box and _hit(fig_box, gb):
            bad.append("figure-id^group(%s)" % g["label"])
    for nid, p in geo["pos"].items():
        nb = _rect(p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"])
        if _hit(title_box, nb):
            bad.append("title^node(%s)" % nid)
    leg = geo["legend"]
    for it in leg["items"]:
        # 图例项 = 色块线 + 文字，整体当一条横带
        lb = _rect(it["x0"], it["y"] - geo["font"], it["tx"] + text_w(it["label"], geo["font"] - 2),
                   it["y"] + 6)
        for g in geo["groups"]:
            if _hit(lb, _rect(g["x0"], g["y0"], g["x1"], g["y1"])):
                bad.append("legend(%s)^group(%s)" % (it["key"], g["label"]))
        for nid, p in geo["pos"].items():
            if _hit(lb, _rect(p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"])):
                bad.append("legend(%s)^node(%s)" % (it["key"], nid))
    # 元素是否越出画布
    for nid, p in geo["pos"].items():
        if p["x"] < 2 or p["y"] < 2 or p["x"] + p["w"] > geo["width"] - 2 \
                or p["y"] + p["h"] > geo["height"] - 2:
            bad.append("node(%s) 越出画布" % nid)
    for it in leg["items"]:
        if it["tx"] + text_w(it["label"], geo["font"] - 2) > geo["width"] - 4:
            bad.append("legend(%s) 越出画布右侧" % it["key"])
    return sorted(set(bad))
