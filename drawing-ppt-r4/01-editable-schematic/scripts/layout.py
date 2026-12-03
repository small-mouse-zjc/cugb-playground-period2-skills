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

def layout(model, min_width=560, margin=40, font=13, hgap=34, vgap=64,
           legend_max_w=760):
    """返回几何：节点框、组框、边路径、标题/图例占位、画布尺寸。"""
    nodes = model["nodes"]
    edges = model["edges"]
    rank, back = ranks(nodes, edges)

    sizes = {}
    for n in nodes:
        w, h, lines = node_size(n["label"], font)
        sizes[n["id"]] = {"w": w, "h": h, "lines": lines}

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
    plan0 = _panel_plan(model, sizes, rank_of, hgap)
    widest = max([p["w"] for p in plan0] or [0])
    canvas_w = max(widest + 2 * margin,
                   leg["width"] + 2 * margin,
                   title_w + fig_w + 2 * margin + 40,
                   min_width)
    canvas_w = int(math.ceil(canvas_w))

    # ---- 3) 先摆一遍；侧车道绕行会往右突出，量出来再重摆一次（保证水平居中）
    pos, groups, paths, canvas_h = _place(by_rank, layer_h, layer_w, sizes, edges, back,
                                          model, canvas_w, max_rank, margin, hgap, vgap,
                                          node_top, font)
    need_w = margin
    for p in paths:
        need_w = max(need_w, max(x for x, _y in p["points"]) + margin)
    if need_w > canvas_w:
        canvas_w = int(math.ceil(need_w))
        pos, groups, paths, canvas_h = _place(by_rank, layer_h, layer_w, sizes, edges, back,
                                              model, canvas_w, max_rank, margin, hgap, vgap,
                                              node_top, font)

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
    return geo


PANEL_PAD_X = 20        # 面板左右内边距
PANEL_PAD_BOTTOM = 16   # 面板底部内边距
ROW_GAP = 26            # 面板内多行节点之间的行距
PANEL_GAP = 48          # 面板之间的纵向间距（走线净空带）
LANE_GAP = 26           # 侧车道距最右面板的距离
WRAP_W = 760            # 单个面板内一行的宽度上限，超了换行


def _panel_plan(model, sizes, rank_of, hgap):
    """把节点按 group 切成**互不相交的面板**，面板内按层序排行、超宽换行。

    旧实现是"按层摆一行，分组框取成员包围盒"，成员跨层时包围盒必然互相穿插
    （真文献压力测试里 phenotype 组框被 metabolism 压掉半个字）。面板化之后，
    每个 group 独占一块横向区域，组框在几何上不可能重叠。
    """
    order = {g["label"]: i for i, g in enumerate(model.get("groups") or [])}
    buckets = {}
    for n in model["nodes"]:
        buckets.setdefault(n.get("group") or "", []).append(n)

    def key(lab):
        ms = buckets.get(lab) or []
        mr = min([rank_of.get(n["id"], 99) for n in ms] or [99])
        return (mr, order.get(lab, 999))

    plan = []
    for lab in sorted(buckets, key=key):
        ms = sorted(buckets[lab], key=lambda n: (rank_of.get(n["id"], 0), n["id"]))
        rows, cur, cur_w = [], [], 0.0
        for n in ms:
            w = sizes[n["id"]]["w"]
            add = w + (hgap if cur else 0)
            if cur and cur_w + add > WRAP_W:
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
           max_rank, margin, hgap, vgap, body_top, font):
    """面板化摆放：每个 group 一块互不相交的区域，跨面板走线走净空带/侧车道。"""
    rank_of = {}
    for r, ns in by_rank.items():
        for n in ns:
            rank_of[n["id"]] = r

    plan = _panel_plan(model, sizes, rank_of, hgap)
    widest = max([p["w"] for p in plan] or [0])
    x_left = max(margin, (canvas_w - widest) / 2.0)

    pos = {}
    panels = []
    y = body_top
    for p in plan:
        x0 = x_left + (widest - p["w"]) / 2.0
        panels.append({"x0": x0, "y0": y, "x1": x0 + p["w"], "y1": y + p["h"]})
        yy = y + GROUP_TOP_PAD
        for row, rh in zip(p["rows"], p["row_h"]):
            rw = sum(sizes[n["id"]]["w"] for n in row) + hgap * (len(row) - 1)
            x = x0 + (p["w"] - rw) / 2.0
            for n in row:
                s = sizes[n["id"]]
                pos[n["id"]] = {"x": x, "y": yy + (rh - s["h"]) / 2.0,
                                "w": s["w"], "h": s["h"], "lines": s["lines"],
                                "rank": rank_of[n["id"]], "cx": x + s["w"] / 2.0}
                x += s["w"] + hgap
            yy += rh + ROW_GAP
        y += p["h"] + PANEL_GAP
    canvas_h = int(math.ceil(y - PANEL_GAP + margin))

    # 人工微调位移（edit.py 的 move 操作落在这里）：只挪被点名的节点，
    # 其余节点与分组框按新位置重算——图注/Caption 不会被顺手改掉
    for nid, off in (model.get("overrides") or {}).items():
        if nid in pos:
            pos[nid]["x"] += float(off.get("dx") or 0)
            pos[nid]["y"] += float(off.get("dy") or 0)
            pos[nid]["cx"] = pos[nid]["x"] + pos[nid]["w"] / 2.0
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

    paths = []
    for e in edges:
        a, b = pos.get(e["src"]), pos.get(e["dst"])
        if not a or not b:
            continue
        ia, ib = pid.get(e["src"]), pid.get(e["dst"])
        is_back = ((ia is not None and ib is not None and ib < ia)
                   or (e["src"], e["dst"]) in back or a["rank"] > b["rank"])
        if is_back:
            lx = lane(e["src"])
            pts = [(a["x"] + a["w"], a["y"] + a["h"] / 2.0),
                   (lx, a["y"] + a["h"] / 2.0),
                   (lx, b["y"] + b["h"] / 2.0),
                   (b["x"] + b["w"], b["y"] + b["h"] / 2.0)]
        elif ia == ib:
            if a["rank"] == b["rank"]:
                ymid = max(a["y"] + a["h"], b["y"] + b["h"]) + 18
                pts = [(a["cx"], a["y"] + a["h"]), (a["cx"], ymid),
                       (b["cx"], ymid), (b["cx"], b["y"])]
            else:
                p0, p1 = (a["cx"], a["y"] + a["h"]), (b["cx"], b["y"])
                if abs(a["cx"] - b["cx"]) < 2:
                    pts = [p0, p1]
                else:
                    mid = (p0[1] + p1[1]) / 2.0
                    pts = [p0, (p0[0], mid), (p1[0], mid), p1]
        else:
            # 跨面板：先看上下游在本面板内有没有被同组节点挡住
            down = _blocked(pos, panel_ids[ia], a, down=True)
            up = _blocked(pos, panel_ids[ib], b, down=False)
            if down or up:
                lx = lane(e["src"])
                s0 = (a["x"] + a["w"], a["y"] + a["h"] / 2.0) if down else (a["cx"], a["y"] + a["h"])
                e0 = (b["x"] + b["w"], b["y"] + b["h"] / 2.0) if up else (b["cx"], b["y"])
                pts = [s0, (lx, s0[1]), (lx, e0[1]), e0]
            else:
                gap1 = panels[ia]["y1"] + PANEL_GAP / 2.0
                gap2 = panels[ib]["y0"] - PANEL_GAP / 2.0
                p0, p1 = (a["cx"], a["y"] + a["h"]), (b["cx"], b["y"])
                if ib == ia + 1:
                    pts = [p0, (p0[0], gap1), (p1[0], gap1), p1]
                else:
                    lx = lane(e["src"])
                    pts = [p0, (p0[0], gap1), (lx, gap1),
                           (lx, gap2), (p1[0], gap2), p1]
        paths.append({"edge": e, "points": pts, "back": is_back,
                      "label_at": _label_point(pts)})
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


def _place_label(p, obstacles, font):
    """把关系标签放到路径中点；压到框线/节点就换个位置，最多试 6 个候选。

    候选顺序是"先原地、再上移、最后下移"——上移优先，因为两个分组框之间的
    窄缝里放标签虽然不重叠，但读起来像贴在两条虚线中间，很难看。
    """
    if not (p["edge"].get("label") or "").strip():
        p["label_box"] = None
        return
    x, y0 = p["label_at"]
    for dx in (0, 20, -20, 40, -40, 62, -62):
        for dy in (0, -16, -30, 14, 28, -46):
            p["label_at"] = (x + dx, y0 + dy)
            box = _label_box(p, font)
            if not any(_hit(_expand(box, 3.0), r) for r in obstacles):
                p["label_box"] = box
                return
    p["label_at"] = (x, y0)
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
    """标签落点：取**最后一段水平段**（最靠近目标的那段）的 0.72 处。

    取几何中点时，跨面板绕行的边标签会落在长横线中段、离目标很远，
    读者分不清这个标签属于哪条线。贴着目标端放，归属一眼可见。
    """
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
