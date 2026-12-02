#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""布局与绘制：面板 A 装置结构 / B 步骤顺序 / C 技术路线。

一条原则贯穿三个面板：**几何先算完、再统一画**。文字位置在布局阶段就定死，
绘制阶段只按指令落笔，这样"文字压不压框"可以在布局里查、在绘制里不可能出意外。

净空是硬约束而不是加分项：卡片、步骤框、阶段列之间留的间距，都是按
"最长的那个标签放得下 + 5pt 净空"反推出来的（作者反复强调的那一条）。
"""

import math

import canvas as C
import textkit as T

# ---------------------------------------------------------------- 版式常量

INK = "#1f2933"
MUTED = "#5b6b7c"
LINE = "#8794a3"
SOFT = "#eef2f7"

W = 940.0                 # 画布宽上限：装置链最长 6 列，再宽就摊成一条线
PANEL_HEAD = 22.0         # 面板小标题占用，避免标题压到卡片
MARGIN = 26.0
F_TITLE = 15.0
F_SUB = 8.6
F_PANEL = 10.0
F_CARD = 8.6
F_ID = 7.2
F_SPEC = 6.6
F_STEP = 8.6
F_DETAIL = 7.0
F_PHASE = 8.8
F_BODY = 7.0
F_LEG = 7.2
CLEAR = 5.0

CARD_W, CARD_H = 94.0, 56.0
COL_GAP = 62.0            # 列间要塞下"气液混相"5 字标签(28.8)＋白底(3.8)＋箭头(6.2)＋两侧各 5 净空
ROW_GAP = 34.0
BAND_GAP = 40.0           # 主流路带与附属带之间的净空（信号线走这里）
STEP_W, STEP_H = 244.0, 54.0
STEP_GAP = 18.0
LINK_OFF = 16.0           # 跨列衔接线的接入点：从 cy 下移，让开编号圈
LOOP_OFF = -16.0          # 回边的接入点：从 cy 上移，两条线不重合
PHASE_W = 134.0
PHASE_GAP = 28.0
HEAD_BAND = 24.0

GROUP_COLORS = ["#2b6cb0", "#0f7b8a", "#7b3fa0", "#b8860b", "#3d6b8e", "#8a5a44"]


def group_color(name, groups):
    if name not in groups:
        groups.append(name)
    return GROUP_COLORS[groups.index(name) % len(GROUP_COLORS)]


# ---------------------------------------------------------------- 面板 A

def _depths(model):
    """列号 = 最长路径，再做一次"尽量靠右"。

    只做最长路径的话，中间容器这种"没有上游"的部件会停在第 0 列，
    连线要从整张图左侧横穿过来，和正文里"先泵后釜"的顺序也对不上。
    """
    ids = [u["id"] for u in model["units"]]
    depth = dict((i, 0) for i in ids)
    flow = [p for p in model["pipes"] if p["medium"] != "signal"]
    succ = {}
    for p in flow:
        a, b = (p["to"], p["from"]) if p["reversed"] else (p["from"], p["to"])
        succ.setdefault(a, []).append(b)
    for _ in range(len(ids) + 1):
        moved = False
        for a, bs in succ.items():
            for b in bs:
                if depth.get(b, 0) < depth.get(a, 0) + 1:
                    depth[b] = depth[a] + 1
                    moved = True
        if not moved:
            break
    for _ in range(len(ids) + 1):
        moved = False
        for a, bs in succ.items():
            if not bs:
                continue
            tgt = min(depth[b] for b in bs) - 1
            if tgt > depth[a]:
                depth[a] = tgt
                moved = True
        if not moved:
            break
    return depth, flow


def layout_units(model):
    """主流路带（走介质的部件）+ 附属带（只连信号线或压根没连接的部件）。

    分带是这张图的关键：把恒温箱、传感器、计算机塞进主流路的列里，
    连线必然从别的卡片身上穿过去；分成上下两带后，信号线只需走带间总线。
    """
    depth, flow = _depths(model)
    flow_ids = set()
    for p in flow:
        flow_ids.add(p["from"])
        flow_ids.add(p["to"])
    main = [u for u in model["units"] if u["id"] in flow_ids]
    aux = [u for u in model["units"] if u["id"] not in flow_ids]

    cols = {}
    for u in main:
        cols.setdefault(depth[u["id"]], []).append(u)
    for d in cols:
        cols[d].sort(key=lambda u: (u["group"], u["id"]))
    ncol = (max(cols) + 1) if cols else 1
    rows = max(len(v) for v in cols.values()) if cols else 0

    content_w = ncol * CARD_W + (ncol - 1) * COL_GAP
    x0 = MARGIN + max(0.0, (W - 2 * MARGIN - content_w) / 2.0)
    boxes = {}

    for d, items in cols.items():
        cx = x0 + d * (CARD_W + COL_GAP)
        total = len(items) * CARD_H + (len(items) - 1) * ROW_GAP
        top = (rows * CARD_H + (rows - 1) * ROW_GAP - total) / 2.0
        for i, u in enumerate(items):
            y = top + i * (CARD_H + ROW_GAP)
            boxes[u["id"]] = {"x0": cx, "y0": y, "x1": cx + CARD_W, "y1": y + CARD_H,
                              "cx": cx + CARD_W / 2.0, "cy": y + CARD_H / 2.0,
                              "unit": u, "band": "main"}

    main_h = rows * CARD_H + (rows - 1) * ROW_GAP
    aux_top = main_h + BAND_GAP
    aux_h = 0.0
    if aux:
        # 用画布可用宽算每行几个，不要用主流路的宽：材料里只有部件清单、
        # 没有管路时 content_w 只有一个卡片宽，附属带会被排成一条竖列。
        per_row = max(1, min(len(aux), int((W - 2 * MARGIN + COL_GAP) // (CARD_W + COL_GAP))))
        nrow = int(math.ceil(len(aux) / float(per_row)))
        row_w = per_row * CARD_W + (per_row - 1) * COL_GAP
        ax0 = MARGIN + max(0.0, (W - 2 * MARGIN - row_w) / 2.0)
        for i, u in enumerate(aux):
            r, c = i // per_row, i % per_row
            x = ax0 + c * (CARD_W + COL_GAP)
            y = aux_top + r * (CARD_H + ROW_GAP)
            boxes[u["id"]] = {"x0": x, "y0": y, "x1": x + CARD_W, "y1": y + CARD_H,
                              "cx": x + CARD_W / 2.0, "cy": y + CARD_H / 2.0,
                              "unit": u, "band": "aux"}
        aux_h = nrow * CARD_H + (nrow - 1) * ROW_GAP

    # 附属带下面留 16pt 写注释，别让注释挤到下一个面板的标题
    h = main_h + (BAND_GAP + aux_h + 20.0 if aux else 0.0)
    label = None
    if aux:
        label = {"x": ax0, "y": aux_top + aux_h + 14.0,
                 "text": "附属单元：材料中未给出管路连接，只按清单列出（数量与规格照原文）"}
    return boxes, h, main_h, label


def _ports(model, boxes):
    """同一侧的多条线按对方位置排序后摊开，各占一个端口，不叠在一处。"""
    bucket = {"out": {}, "in": {}}
    for p in model["pipes"]:
        if p["medium"] == "signal":
            continue
        a_id, b_id = (p["to"], p["from"]) if p["reversed"] else (p["from"], p["to"])
        A, B = boxes.get(a_id), boxes.get(b_id)
        if not A or not B:
            continue
        if A["cx"] <= B["cx"]:
            bucket["out"].setdefault((a_id, "R"), []).append((B["cy"], id(p)))
            bucket["in"].setdefault((b_id, "L"), []).append((A["cy"], id(p)))
        else:
            bucket["out"].setdefault((a_id, "L"), []).append((B["cy"], id(p)))
            bucket["in"].setdefault((b_id, "R"), []).append((A["cy"], id(p)))
    off = {}
    for side in bucket:
        for key, lst in bucket[side].items():
            lst.sort()
            n = len(lst)
            # 端口间距：9pt 时两条线的箭头几乎咬在一起，而且中间那条的介质标签
            # （11pt 高、还得带白底断线）会被下一条线顶掉——放到 13pt 才够。
            step = min(13.0, (CARD_H - 18.0) / (n - 1)) if n > 1 else 0.0
            for i, (_y, pid) in enumerate(lst):
                off[(side, pid)] = (key[1], (i - (n - 1) / 2.0) * step)
    return off


def route_pipes(model, boxes, main_h):
    """正交走线：同带内走列间通道，信号线走带间总线。

    每条线先生成几条候选，再按"穿卡片重罚、与已有线重叠轻罚"打分选一条，
    所以不会出现从卡片身上穿过去的连线（首版就穿了两条）。
    """
    off = _ports(model, boxes)
    used_h, used_v = [], []
    geo = []
    sig_bus = main_h + BAND_GAP / 2.0
    nsig = 0
    in_port = {}

    for p in model["pipes"]:
        a_id, b_id = (p["to"], p["from"]) if p["reversed"] else (p["from"], p["to"])
        A, B = boxes.get(a_id), boxes.get(b_id)
        if not A or not B:
            continue
        if p["medium"] == "signal":
            bus = sig_bus - SIG_LANE * nsig
            nsig += 1
            # 端口按"来源在左还是在右"分：左边的进左端口、右边的进右端口。
            # 按出现顺序分（首版就是这么写的）会让左边来的线绕到右边端口、
            # 右边来的线绕到左边端口，两条必然在卡片上方交叉——本来就一左一右，
            # 顺着接下去就行，没必要交叉。
            side = -1.0 if A["cx"] < B["cx"] else 1.0
            key = (b_id, side)
            k = in_port.get(key, 0)
            in_port[key] = k + 1
            b = (B["cx"] + side * (13.0 + 12.0 * k), B["y0"])
            if B["band"] == "aux" and A["band"] == "main":
                a = (A["cx"], A["y1"])
                pts = [a, (a[0], bus), (b[0], bus), b]
            elif A["band"] == "aux" and B["band"] == "aux":
                # 同一条附属带里横着连：走带子中间的通道，别从卡片身上横穿过去
                y = A["cy"]
                if B["cx"] > A["cx"]:
                    pts = [(A["x1"], y), (A["x1"] + 14.0, y),
                           (A["x1"] + 14.0, B["cy"]), (B["x0"], B["cy"])]
                else:
                    pts = [(A["x0"], y), (A["x0"] - 14.0, y),
                           (A["x0"] - 14.0, B["cy"]), (B["x1"], B["cy"])]
            else:
                a = (A["cx"], A["y1"])
                pts = [a, (a[0], A["y1"] + 16.0), (b[0], B["y1"] + 16.0), b]
            geo.append({"p": p, "pts": _dedupe(pts)})
            continue

        sd, so = off.get(("out", id(p)), ("R", 0.0))
        td, to = off.get(("in", id(p)), ("L", 0.0))
        ax = A["x1"] if sd == "R" else A["x0"]
        bx = B["x0"] if td == "L" else B["x1"]
        a = (ax, A["cy"] + so)
        b = (bx, B["cy"] + to)
        cands = []          # [(pts, 加减分)]：加分只用来表达"这条走法更清爽"
        if bx > ax + 8.0:
            # 竖段尽量落在通道中线上：介质标签要压在竖线上（白底把线断开），
            # 竖段贴着一侧时，标签居中就会顶到卡片，只能退回去贴线旁边——
            # 于是同一张图上出现"一处在线上、一处在旁边"两种写法。
            mid = (ax + bx) / 2.0
            for k in range(8):
                mx = ax + 8.0 + (bx - ax - 16.0) * (k + 1) / 9.0
                cands.append(([a, (mx, a[1]), (mx, b[1]), b],
                              MID_PULL * abs(mx - mid)))
            # 源头在目标**上方**时从顶边进：三条管子都从左侧挤进来，端口间距
            # 只剩 9pt，介质标签（约 12pt 高）根本插不进去。
            if B["cy"] - A["cy"] > 20.0:
                for k in range(4):
                    mx = ax + 10.0 + 6.0 * k
                    ty = B["y0"] - 12.0 - 5.0 * k
                    if ty < 8.0 or mx > B["cx"] - 12.0:
                        continue
                    cands.append(([a, (mx, a[1]), (mx, ty), (B["cx"], ty),
                                   (B["cx"], B["y0"])], -TOP_IN_BONUS))
        elif bx < ax - 8.0:
            for k in range(6):
                my = max(A["y1"], B["y1"]) + 14.0 + 9.0 * k
                cands.append(([a, (a[0], my), (b[0], my), b], 0.0))
        else:
            for k in range(6):
                dx = A["x1"] + 16.0 + 9.0 * k
                cands.append(([a, (dx, a[1]), (dx, b[1]), b], 0.0))
        best, bs = None, 1e9
        for c, bonus in cands:
            sc = _score(c, boxes, (a_id, b_id), used_h, used_v) + bonus
            if sc < bs:
                best, bs = c, sc
        pts = best or cands[0][0]
        # 同一行上的两个部件，折点会跟起点/终点重合——零长段会让"标签放最长一段"
        # 选中一段 0 长的竖线，标签就没地方落。直接去掉连续重复点。
        pts = _dedupe(pts)
        _claim(pts, used_h, used_v)
        geo.append({"p": p, "pts": pts})
    return geo


def _dedupe(pts):
    """去掉重复点，再去掉"直线上的中间点"。

    同一行的两个部件，折点会跟起点/终点重合，留下 0 长段；而对齐到通道中线后，
    B3→B6 这种还会多出一个"没拐弯的共线点"，把 48pt 的一段拆成 22+26，
    "标签放最长一段"就只能在半段里找位置，自然放不下。
    """
    out = []
    for q in pts:
        if not out or abs(q[0] - out[-1][0]) > 0.01 or abs(q[1] - out[-1][1]) > 0.01:
            out.append(q)
    if len(out) < 3:
        return out or list(pts)
    res = [out[0]]
    for i in range(1, len(out) - 1):
        a, b, c = res[-1], out[i], out[i + 1]
        if (abs(a[0] - b[0]) < 0.01 and abs(b[0] - c[0]) < 0.01) or \
           (abs(a[1] - b[1]) < 0.01 and abs(b[1] - c[1]) < 0.01):
            continue
        res.append(b)
    res.append(out[-1])
    return res


def _score(pts, boxes, ends, used_h, used_v):
    s = 0.0
    for i in range(len(pts) - 1):
        p, q = pts[i], pts[i + 1]
        for uid, r in boxes.items():
            if uid in ends:
                continue
            if abs(p[0] - q[0]) < 0.01:
                if r["x0"] - 1.0 <= p[0] <= r["x1"] + 1.0 and \
                   min(p[1], q[1]) < r["y1"] and max(p[1], q[1]) > r["y0"]:
                    s += 1000.0
            elif abs(p[1] - q[1]) < 0.01:
                if r["y0"] - 1.0 <= p[1] <= r["y1"] + 1.0 and \
                   min(p[0], q[0]) < r["x1"] and max(p[0], q[0]) > r["x0"]:
                    s += 1000.0
        if abs(p[0] - q[0]) < 0.01:
            for (x, y0, y1) in used_v:
                if abs(x - p[0]) < 6.0 and min(p[1], q[1]) < y1 and max(p[1], q[1]) > y0:
                    s += 60.0
        elif abs(p[1] - q[1]) < 0.01:
            for (y, x0, x1) in used_h:
                if abs(y - p[1]) < 6.0 and min(p[0], q[0]) < x1 and max(p[0], q[0]) > x0:
                    s += 60.0
    s += 0.4 * len(pts)
    return s


def _claim(pts, used_h, used_v):
    for i in range(len(pts) - 1):
        p, q = pts[i], pts[i + 1]
        if abs(p[0] - q[0]) < 0.01:
            used_v.append((p[0], min(p[1], q[1]), max(p[1], q[1])))
        elif abs(p[1] - q[1]) < 0.01:
            used_h.append((p[1], min(p[0], q[0]), max(p[0], q[0])))


LP_PAD_X = 1.9            # 白底比文字左/右各宽出多少
LP_PAD_Y = 1.7            # 白底比文字上/下各高出多少
LP_OFF = 4.6              # 竖线标签离开线心的距离（>LP_PAD_X，白底不压线）
WIRE_PAD = 2.5            # 标签白底到"别人的线"的净空：够盖不住笔画即可
TOP_IN_BONUS = 15.0       # 从顶边进比从左侧挤更清爽——给个固定的偏好分
MID_PULL = 0.9            # 竖段偏离通道中线的惩罚（每 pt）
SIG_LANE = 13.0           # 两条信号线并行时的道距（7pt 会让虚线看着像重影）


def _lab_box(cx, base, tw):
    """白底框严格由"文字基线 + 字宽"推出来。

    早先的写法是"框按 mx±tw/2 给、文字按 mx+6.6 起排"——两者不同的锚点，
    一旦文字比 tw 宽或锚点从 start 换成 middle，文字就从白底左边漏出去，
    看着就压到旁边的卡片上了。
    """
    return {"x0": cx - tw / 2.0 - LP_PAD_X,
            "y0": base - F_LEG * 0.86 - LP_PAD_Y,
            "x1": cx + tw / 2.0 + LP_PAD_X,
            "y1": base + F_LEG * 0.24 + LP_PAD_Y}


def _label_spot(pts, cards, wires, taken, tw, prefer=None):
    """标签放在最长的一段的正中，返回 (cx, baseline, box)。

    **一律居中压线**：横线竖线用同一套规则，白底把线在标签处断开。
    首版是"横线压线、竖线贴到线旁边"，同一张图上出现两种写法，作者指出"不统一"。

    第二版还有个更隐蔽的毛病：候选点从 t=0.1 起挨着端点试，第一个能放下的就收，
    于是标签永远落在"拐角边上"——B1→B2 的标签压在竖线底端、看着像写在线外面，
    B2→B6 的标签压在横线起点、看着像写在线里面，作者一眼就看出"一会在里一会在外"。
    真正管用的不是"压不压线"，而是"标签有没有落在这一段的当间"：
    只有两头都留着线头，白底才像个"缺口"，字才像写在线的断口里。
    所以候选点按 |t-0.5| 从小到大排，先试正中，再往两边退。

    prefer="h"/"v" 只在回边上用：回边的竖段和主衔接线挤在同一条走廊里，
    标签压上去会把主线的垂直段切断，所以优先挑横的那一段。
    """
    segs = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        d = abs(b[0] - a[0]) + abs(b[1] - a[1])
        if d >= 6.0:
            segs.append((d, a, b))
    if prefer:
        segs.sort(key=lambda t: (0 if (abs(t[1][1] - t[2][1]) < 0.5) == (prefer == "h")
                                 else 1, -t[0]))
    else:
        segs.sort(key=lambda t: -t[0])
    ts = [0.5]
    for i in range(1, 12):
        ts.append(0.5 - 0.04 * i)
        ts.append(0.5 + 0.04 * i)
    for d, a, b in segs:
        horiz = abs(a[1] - b[1]) < 0.5
        for t in ts:
            mx, my = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            # 横竖一个写法：白底框以线为中线（上下各 5.66），字落在线的断口正中，
            # 线从左/从下伸到白底边上就断，过了白底再接上——"字写在线的口子里"。
            cx, base = mx, my + 0.31 * F_LEG
            box = _lab_box(cx, base, tw)
            if not _clear_of(box, cards):
                continue
            if not _clear_of(box, wires, pad=WIRE_PAD):
                continue
            if not _clear_of(box, taken, pad=WIRE_PAD):
                continue
            return cx, base, box
    return None



def _clear_of(box, rects, pad=CLEAR):
    for r in rects:
        if not (box["x0"] > r["x1"] + pad or box["x1"] < r["x0"] - pad or
                box["y0"] > r["y1"] + pad or box["y1"] < r["y0"] - pad):
            return False
    return True


def draw_panel_a(cv, model, geo, groups):
    boxes = geo["boxes"]
    for b in sorted(boxes.values(), key=lambda x: (x["band"] != "main", x["y0"], x["x0"])):
        u = b["unit"]
        col = group_color(u["group"], groups)
        cv.rect(b["x0"], b["y0"], b["x1"], b["y1"], "#ffffff", col, 1.0, r=5.0)
        cv.rect(b["x0"], b["y0"] + 1.2, b["x0"] + 3.0, b["y1"] - 1.2, col, None, r=1.5)
        cv.text(b["x0"] + 8.6, b["y0"] + 12.6, u["id"], F_ID, MUTED, weight="600")
        _card_text(cv, b, u)

    for e in geo["pipes"]:
        p = e["p"]
        cv.arrow(e["pts"], p["color"], 1.5, p["dash"], "arrow", head_len=6.2, head_w=3.1)

    taken = []
    wires = []
    for e in geo["pipes"]:
        for i in range(len(e["pts"]) - 1):
            a, b = e["pts"][i], e["pts"][i + 1]
            wires.append({"x0": min(a[0], b[0]) - 1.0, "y0": min(a[1], b[1]) - 1.0,
                          "x1": max(a[0], b[0]) + 1.0, "y1": max(a[1], b[1]) + 1.0,
                          "owner": id(e)})
    labels = []
    # 箭头三角也是"看得见的墨"：标签白底压上去，箭头就像被啃掉一块。
    # 这里按箭头实际尺寸给它一个包围盒，标签必须绕开——只绕开别人的线是不够的。
    heads = []
    for e in geo["pipes"]:
        pts = e["pts"]
        if len(pts) < 2:
            continue
        q, r = pts[-1], pts[-2]
        dx, dy = q[0] - r[0], q[1] - r[1]
        n = (dx * dx + dy * dy) ** 0.5 or 1.0
        ux, uy = dx / n, dy / n
        heads.append({"x0": min(q[0], q[0] - ux * 6.2) - 3.1 * abs(uy),
                      "x1": max(q[0], q[0] - ux * 6.2) + 3.1 * abs(uy),
                      "y0": min(q[1], q[1] - uy * 6.2) - 3.1 * abs(ux),
                      "y1": max(q[1], q[1] - uy * 6.2) + 3.1 * abs(ux)})
    for e in geo["pipes"]:
        p = e["p"]
        if not p["label"] or p["medium"] == "signal":
            continue
        others = [w for w in wires if w["owner"] != id(e)]
        spot = _label_spot(e["pts"], list(boxes.values()), others + heads, taken,
                           T.text_w(p["label"], F_LEG))
        if not spot:
            # 落不下就如实记下来，由 checks 报，不偷偷画到别人的线上
            labels.append({"pipe": "%s→%s" % (p["from"], p["to"]),
                           "label": p["label"], "placed": False})
            continue
        tx, ty, box = spot
        taken.append(box)
        geo.setdefault("label_boxes", []).append(
            {"box": box, "pipe": "%s→%s" % (p["from"], p["to"])})
        labels.append({"pipe": "%s→%s" % (p["from"], p["to"]),
                       "label": p["label"], "placed": True})
        cv.rect(box["x0"], box["y0"], box["x1"], box["y1"], "#ffffff", None)
        # cx 就是白底的中线，锚点固定 middle——这样文字永远在白底正中
        cv.text(tx, ty, p["label"], F_LEG, p["color"], "middle")
    geo["labels"] = labels


def _card_text(cv, b, u):
    """卡片内两行：名称（可折 2 行）+ 规格（可折 2 行）。

    以前规格只给一行 + 省略号，图上是"0–70 MPa，恒流 0.01–…"这种半截话，
    看着像溢出。宁可把卡片加高，也不砍信息。
    """
    inner = CARD_W - 15.0
    lines = C.wrap(u["name"], F_CARD, inner, max_lines=2)
    spec = C.wrap(u.get("spec") or "", F_SPEC, inner, max_lines=2)
    name_lh = F_CARD * 1.16
    spec_lh = F_SPEC * 1.25
    total = len(lines) * name_lh + (len(spec) * spec_lh + 2.4 if spec else 0.0)
    # 编号徽章占住卡片左上角，正文从它下面起排，再在剩余高度里居中
    top = b["y0"] + 18.5
    avail = (b["y1"] - 4.0) - top
    y = top + max(0.0, (avail - total) / 2.0) + F_CARD * 0.72
    for ln in lines:
        cv.text(b["cx"] + 1.4, y, ln, F_CARD, INK, "middle")
        y += name_lh
    if spec:
        y += 2.2
        for ln in spec:
            cv.text(b["cx"] + 1.4, y, ln, F_SPEC, MUTED, "middle")
            y += spec_lh


# ---------------------------------------------------------------- 面板 B

def layout_steps(model):
    """步骤主序列竖排；超过 6 步折成两列，否则整张图会拉成 1:1.6 的长条。"""
    steps = model["steps"]
    main = [s for s in steps if s["branch"] != "parallel"]
    para = [s for s in steps if s["branch"] == "parallel"]
    cols = 2 if len(main) > 6 else 1
    per = int(math.ceil(len(main) / float(cols)))
    need = cols * STEP_W + (cols - 1) * 96.0
    x0 = MARGIN + 96.0 + max(0.0, (W - 2 * MARGIN - 96.0 - need) / 2.0)
    boxes = {}
    for i, s in enumerate(main):
        c, r = i // per, i % per
        x = x0 + c * (STEP_W + 96.0)
        y = r * (STEP_H + STEP_GAP)
        boxes[s["n"]] = {"x0": x, "y0": y, "x1": x + STEP_W, "y1": y + STEP_H,
                         "cx": x + STEP_W / 2.0, "cy": y + STEP_H / 2.0, "step": s}
    order = [s["n"] for s in main]
    for s in para:
        prev = None
        for n in order:
            if n < s["n"]:
                prev = n
        base = boxes.get(prev)
        if base is None:
            continue
        bx0 = base["x1"] + 36.0
        boxes[s["n"]] = {"x0": bx0, "y0": base["y0"] + 4.0, "x1": bx0 + 148.0,
                         "y1": base["y0"] + STEP_H - 4.0,
                         "cx": bx0 + 74.0, "cy": base["cy"], "step": s}
    h = per * STEP_H + (per - 1) * STEP_GAP
    return boxes, h


def draw_panel_b(cv, model, geo):
    boxes = geo["boxes"]
    order = [s["n"] for s in model["steps"] if s["branch"] != "parallel"]
    lane = _lane_x(boxes)
    for a, b in zip(order, order[1:]):
        A, B = boxes.get(a), boxes.get(b)
        if not A or not B:
            continue
        if abs(A["cx"] - B["cx"]) < 1.0:
            pts = [(A["cx"], A["y1"]), (B["cx"], B["y0"])]
        else:
            # 跨列的衔接线在框侧上下错开：编号圈就压在 cy 上，
            # 线和圈叠在一起时圈会被"穿过"，看着像圈上划了一道。
            ya, yb = A["cy"] + LINK_OFF, B["cy"] + LINK_OFF
            pts = [(A["x1"], ya), (lane, ya), (lane, yb), (B["x0"], yb)]
        cv.arrow(pts, LINE, 1.2, None, "arrow", head_len=5.5, head_w=2.8)
        geo.setdefault("links", []).append((pts[0], pts[-1]))

    for n in sorted(boxes, key=lambda k: (boxes[k]["y0"], boxes[k]["x0"])):
        b = boxes[n]
        s = b["step"]
        end = s.get("kind") == "end"
        cv.rect(b["x0"], b["y0"], b["x1"], b["y1"], SOFT if end else "#ffffff",
                INK if end else LINE, 1.1, r=STEP_H / 2.0 if end else 5.0)
        cv.circle(b["x0"] - 13.4, b["cy"], 8.0, "#ffffff", LINE, 1.0)
        cv.text(b["x0"] - 13.4, b["cy"] + 2.2, "S%d" % n, 6.4, INK, "middle", weight="700")
        _step_text(cv, b, s)

    lane = _lane_x(boxes)
    for lp in model["loops"]:
        A, B = boxes.get(lp["from"]), boxes.get(lp["to"])
        if not A or not B:
            continue
        if abs(A["cx"] - B["cx"]) < 1.0:
            # 同一列的回边走左侧走廊
            x = min(b["x0"] for b in boxes.values()) - 40.0
            ya, yb = A["cy"] + LOOP_OFF, B["cy"] + LOOP_OFF
            pts = [(A["x0"], ya), (x, ya), (x, yb), (B["x0"], yb)]
        else:
            # 跨列的回边走两列之间的通道：从左边出、下去、再从左进，
            # 别从上一行横穿过去（首版正是从 S1 的框上压过去的）
            x = lane - 30.0
            ya, yb = A["cy"] + LOOP_OFF, B["cy"] + LOOP_OFF
            pts = [(A["x0"], ya), (x, ya), (x, yb), (B["x1"], yb)]
        cv.arrow(pts, "#7b3fa0", 1.2, "5 3", "arrow", head_len=5.5, head_w=2.8)
        _loop_label(cv, pts, boxes, "返回 S%d" % lp["to"])


def _loop_label(cv, pts, boxes, body):
    """回边标签：和管路标签同一套规矩——落在最长一段的当间，白底把线切断。

    首版是"字放在横线上方 4.8pt"，横线照旧连着；管路标签改成"字在断口正中"以后，
    同一张图上又出现两种写法（管路压线、回边悬浮），作者最烦的就是这个。
    所以这里直接复用 _label_spot，不另写一套。
    """
    spot = _label_spot(pts, list(boxes.values()), [], [], T.text_w(body, F_LEG),
                       prefer="h")
    if not spot:
        return
    cx, base, box = spot
    cv.rect(box["x0"], box["y0"], box["x1"], box["y1"], "#ffffff", None)
    cv.text(cx, base, body, F_LEG, "#7b3fa0", "middle")


def _lane_x(boxes):
    """两列之间的竖向通道：取左列右边与右列左边之间的中线。"""
    xs = sorted({round(b["x1"], 1) for b in boxes.values()})
    gaps = []
    lefts = sorted({round(b["x0"], 1) for b in boxes.values()})
    for r in xs:
        nxt = [l for l in lefts if l > r + 20.0]
        if nxt:
            gaps.append((r, min(nxt)))
    if not gaps:
        return max(b["x1"] for b in boxes.values()) + 30.0
    g = max(gaps, key=lambda t: t[1] - t[0])
    return (g[0] + g[1]) / 2.0


def _step_text(cv, b, s):
    """步骤框：标题一行 + 说明最多两行。

    说明只给一行时，"检查压降小于 0.01 MPa/30 min"会被砍成"小于 0…"，
    读者拿不到判据；宁可把框加高，也不砍掉条件。
    """
    w = b["x1"] - b["x0"] - 20.0
    title = C.wrap(s["title"], F_STEP, w, max_lines=1)[0]
    det = C.wrap(s["detail"], F_DETAIL, w, max_lines=2) if s["detail"] else []
    lh_d = F_DETAIL * 1.34
    block = F_STEP * 1.2 + (len(det) * lh_d + 1.6 if det else 0.0)
    y = b["cy"] - block / 2.0 + F_STEP * 0.82
    cv.text(b["x0"] + 10.0, y, title, F_STEP, INK, weight="600")
    y += F_STEP * 1.2 + 1.6
    for ln in det:
        cv.text(b["x0"] + 10.0, y, ln, F_DETAIL, MUTED)
        y += lh_d


# ---------------------------------------------------------------- 面板 C

def layout_phases(model):
    phases = model["phases"]
    n = len(phases)
    content_w = n * PHASE_W + (n - 1) * PHASE_GAP
    x0 = MARGIN + max(0.0, (W - 2 * MARGIN - content_w) / 2.0)
    boxes, heights = [], []
    for i, p in enumerate(phases):
        lines = []
        if p["goal"]:
            lines += ["g" + s for s in C.wrap("目标：" + p["goal"], F_BODY,
                                              PHASE_W - 16.0, max_lines=3)]
        for title, key in (("方法", "methods"), ("输入", "inputs"), ("输出", "outputs")):
            items = p.get(key) or []
            if not items:
                continue
            lines.append("t" + title)
            for it in items:
                lines += ["i" + s for s in C.wrap("· " + it, F_BODY - 0.2,
                                                  PHASE_W - 22.0, max_lines=2)]
        heights.append(len(lines))
        boxes.append({"x0": x0 + i * (PHASE_W + PHASE_GAP), "y0": 0.0,
                      "x1": x0 + i * (PHASE_W + PHASE_GAP) + PHASE_W, "y1": 0.0,
                      "cx": x0 + i * (PHASE_W + PHASE_GAP) + PHASE_W / 2.0, "cy": 0.0,
                      "phase": p, "lines": lines})
    maxl = max(heights) if heights else 6
    # 跨阶段依赖的虚线要从列顶绕过，先给它留出高度，否则会压到面板标题
    dep = 0
    for i, p in enumerate(phases):
        for it in (p.get("inputs") or []):
            for k in range(i):
                if i - k >= 2 and \
                   (("阶段%d" % phases[k]["n"]) in it or
                        ("阶段%s" % _cn(phases[k]["n"])) in it):
                    dep = max(dep, i - k - 1)
    pad = 8.0 + 7.0 * dep if dep else 0.0
    col_h = HEAD_BAND + 12.0 + maxl * (F_BODY * 1.42) + 28.0
    for b in boxes:
        b["y0"] = pad
        b["y1"] = pad + col_h
        b["cy"] = pad + col_h / 2.0
    return boxes, col_h + pad


def draw_panel_c(cv, model, geo, groups):
    boxes = geo["boxes"]
    for b in boxes:
        p = b["phase"]
        cv.rect(b["x0"], b["y0"], b["x1"], b["y1"], "#ffffff", LINE, 1.0, r=5.0)
        cv.rect(b["x0"], b["y0"], b["x1"], b["y0"] + HEAD_BAND, SOFT, LINE, 0.8, r=5.0)
        cv.rect(b["x0"] + 0.6, b["y0"] + HEAD_BAND - 5.0, b["x1"] - 0.6,
                b["y0"] + HEAD_BAND, SOFT, None, 0.0)
        cv.text(b["x0"] + 7.0, b["y0"] + 16.0, "P%d" % p["n"], 7.0, MUTED, weight="700")
        nm = T.ellipsis(p["name"], F_PHASE, PHASE_W - 30.0)
        cv.text(b["x1"] - 7.0, b["y0"] + 16.0, nm, F_PHASE - 0.4, INK, "end", weight="600")
        y = b["y0"] + HEAD_BAND + 12.0
        for ln in b["lines"]:
            tag, body = ln[0], ln[1:]
            if tag == "t":
                cv.text(b["x0"] + 8.0, y, body, 6.4, "#2b6cb0", weight="600")
                y += F_BODY * 1.24
            else:
                cv.text(b["x0"] + (11.0 if tag == "i" else 8.0), y, body, F_BODY - 0.2, INK)
                y += F_BODY * 1.42
        if p["milestone"]:
            cv.text(b["cx"], b["y1"] - 7.0,
                    T.ellipsis(p["milestone"], 6.4, PHASE_W - 14.0), 6.4, "#b8860b",
                    "middle", weight="600")
    for A, B in zip(boxes, boxes[1:]):
        y = A["cy"]
        cv.arrow([(A["x1"] + 3.0, y), (B["x0"] - 3.0, y)], INK, 1.3, None, "arrow",
                 head_len=6.0, head_w=3.0)
        xm = (A["x1"] + B["x0"]) / 2.0
        cv.poly([(xm, y - 4.2), (xm + 4.2, y), (xm, y + 4.2), (xm - 4.2, y)],
                "#b8860b", None)
    for i, b in enumerate(boxes):
        for it in (b["phase"].get("inputs") or []):
            for k, src in enumerate(boxes):
                # 相邻阶段的推进已经用列间粗箭头画过了，再补一道虚线就成了
                # 横贯全图的"导轨"，反而看不出哪一跳是跨阶段的。
                if i - k < 2:
                    continue
                if ("阶段%d" % src["phase"]["n"]) in it or \
                   ("阶段%s" % _cn(src["phase"]["n"])) in it:
                    y = src["y0"] - 10.0 - 7.0 * (i - k - 1)
                    cv.arrow([(src["cx"], src["y0"]), (src["cx"], y),
                              (b["cx"], y), (b["cx"], b["y0"] - 3.0)],
                             "#b8860b", 1.0, "4 3", "arrow", head_len=5.0, head_w=2.6)


def _cn(n):
    tab = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八"}
    return tab.get(n, str(n))


# ---------------------------------------------------------------- 总装

def canvas_width(model):
    """画布宽按内容算，不硬撑 860。

    三个部件的线性装置占不到半张画布，右边会留一大片白——评审看着像"没画完"。
    上限还是 860：装置链超过 6 列就得靠走线通道，再宽就摊成一条线了。
    """
    w = 520.0
    if model["units"]:
        depth, _flow = _depths(model)
        ncol = max(depth.values()) + 1 if depth else 1
        if not any(p.get("medium") != "signal" for p in model["pipes"]):
            # 只有部件清单、没有管路：附属带按每行最多 4 个排，画布别按 1 列算
            ncol = min(4, len(model["units"]))
        ncol = min(6, max(1, ncol))
        w = max(w, ncol * CARD_W + (ncol - 1) * COL_GAP + 2 * MARGIN)
    if model["steps"]:
        main = [s for s in model["steps"] if s["branch"] != "parallel"]
        cols = 2 if len(main) > 6 else 1
        extra = 190.0 if len(main) < len(model["steps"]) else 0.0
        w = max(w, cols * STEP_W + (cols - 1) * 96.0 + 96.0 + extra + 2 * MARGIN)
    if model["phases"]:
        n = len(model["phases"])
        w = max(w, n * PHASE_W + (n - 1) * PHASE_GAP + 2 * MARGIN)
    return min(W, w)


def layout(model):
    """三个面板共用一个坐标系：面板函数算局部坐标，这里统一平移。"""
    global W
    W = canvas_width(model)
    geo = {"panels": [], "title": model.get("title") or "实验装置与技术路线图",
           "subtitle": subtitle_of(model)}
    y = 26.0
    geo["title_y"] = y
    y += 16.0
    geo["sub_y"] = y
    y += 24.0

    if model["units"]:
        boxes, h, main_h, aux_label = layout_units(model)
        pipes = route_pipes(model, boxes, main_h)
        geo["A"] = {"boxes": boxes, "pipes": pipes, "h": h, "y": y,
                    "aux_label": aux_label}
        geo["panels"].append("A")
        y += h + PANEL_HEAD
    if model["steps"]:
        boxes, hh = layout_steps(model)
        geo["B"] = {"boxes": boxes, "h": hh, "y": y}
        geo["panels"].append("B")
        y += hh + PANEL_HEAD
    if model["phases"]:
        boxes, col_h = layout_phases(model)
        geo["C"] = {"boxes": boxes, "h": col_h, "y": y}
        geo["panels"].append("C")
        y += col_h + PANEL_HEAD

    for k in ("A", "B", "C"):
        if k in geo:
            _shift(geo[k], geo[k]["y"] + PANEL_HEAD)

    geo["legend_h"] = legend_height(model)
    geo["legend_y"] = y + (12.0 if geo["legend_h"] else -4.0)
    geo["height"] = geo["legend_y"] + geo["legend_h"] + 14.0
    geo["width"] = W
    return geo


def _shift(d, dy):
    boxes = d.get("boxes")
    for b in (boxes.values() if isinstance(boxes, dict) else (boxes or [])):
        b["y0"] += dy
        b["y1"] += dy
        b["cy"] += dy
    for e in d.get("pipes") or []:
        e["pts"] = [(p[0], p[1] + dy) for p in e["pts"]]
    if d.get("aux_label"):
        d["aux_label"]["y"] += dy


def subtitle_of(model):
    bits = []
    if model["units"]:
        bits.append("%d 个部件 / %d 条管路" % (len(model["units"]), len(model["pipes"])))
    if model["steps"]:
        bits.append("%d 个步骤" % len(model["steps"]))
    if model["phases"]:
        bits.append("%d 个阶段" % len(model["phases"]))
    return "　".join(bits)


def group_list(model):
    """材料里给过的部件分组（按出现顺序），图例与配色都从这里来。"""
    out = []
    for u in model["units"]:
        g = (u.get("group") or "").strip()
        if g and g not in out:
            out.append(g)
    return out


def legend_height(model):
    """图例行数要跟实际画出来的行数一致：没有管路就别留一行空的"介质"。

    一行都凑不出来时返回 0——图面上只剩"图例"两个字，比没有图例更奇怪。
    """
    rows = 0                      # 标题行
    if model["pipes"]:
        rows += 1                 # 线型
    if model["steps"]:
        rows += 1
    if model["phases"]:
        rows += 1
    if [g for g in group_list(model) if g]:
        rows += 1                 # 分组色块
    if not rows:
        return 0.0
    return 8.0 + (rows + 1) * 15.0


def draw(model, geo):
    cv = C.Canvas(geo["width"], geo["height"])
    cv.layer("title")
    cv.text(MARGIN, geo["title_y"], geo["title"], F_TITLE, INK, weight="600")
    cv.text(MARGIN, geo["sub_y"], geo["subtitle"], F_SUB, MUTED)
    groups = []

    if "A" in geo["panels"]:
        A = geo["A"]
        cv.layer("panel-a-apparatus")
        _panel_head(cv, MARGIN, A["y"] + 8.0, "A", "装置结构与管路连接")
        draw_panel_a(cv, model, A, groups)
        if A.get("aux_label"):
            lb = A["aux_label"]
            cv.text(lb["x"], lb["y"], lb["text"], 6.6, MUTED)
        cv.end()
    if "B" in geo["panels"]:
        B = geo["B"]
        cv.layer("panel-b-steps")
        _panel_head(cv, MARGIN, B["y"] + 8.0, "B", "实验步骤与循环")
        draw_panel_b(cv, model, B)
        cv.end()
    if "C" in geo["panels"]:
        Cc = geo["C"]
        cv.layer("panel-c-route")
        _panel_head(cv, MARGIN, Cc["y"] + 8.0, "C", "技术路线与里程碑")
        draw_panel_c(cv, model, Cc, groups)
        cv.end()
    if geo.get("legend_h"):
        cv.layer("legend")
        draw_legend(cv, model, geo, groups)
        cv.end()
    return cv


def _panel_head(cv, x, y, tag, text):
    cv.rect(x, y - 8.0, x + 13.0, y + 4.0, INK, None, r=2.0)
    cv.text(x + 6.5, y, tag, 8.0, "#ffffff", "middle", weight="700")
    cv.text(x + 18.0, y, text, F_PANEL, INK, weight="600")


def draw_legend(cv, model, geo, groups):
    """图例与图面同源：线型、颜色全部从 model 里读，不另写一份。"""
    y = geo["legend_y"] + 8.0
    cv.text(MARGIN, y + 2.0, "图例", F_LEG, MUTED, weight="600")
    y += 15.0
    if model["pipes"]:
        # "气路"既是介质名又是部件分组名，两行都出现会让人以为是同一件事，
        # 各加一个前缀把它们分开。
        cv.text(MARGIN, y + 2.6, "介质", F_LEG - 0.4, MUTED, weight="600")
        x = MARGIN + 30.0
        seen = []
        for p in model["pipes"]:
            key = (p["medium"], p["dash"] or "")
            if key in seen:
                continue
            seen.append(key)
            label = {"gas": "气路", "liquid": "液路", "mix": "气液混相",
                     "signal": "信号/数据"}.get(p["medium"], p["medium"])
            cv.arrow([(x, y), (x + 24.0, y)], p["color"], 1.5, p["dash"], "arrow",
                     head_len=6.0, head_w=3.0)
            cv.text(x + 29.0, y + 2.6, label, F_LEG, INK)
            x += 29.0 + T.text_w(label, F_LEG) + 20.0
        y += 15.0
    if model["steps"]:
        x = MARGIN
        cv.circle(x + 6.0, y - 2.6, 5.6, "#ffffff", LINE, 1.0)
        cv.text(x + 6.0, y - 0.4, "S1", 6.2, INK, "middle", weight="700")
        t1 = "步骤编号（与材料正文编号一致）"
        cv.text(x + 15.0, y + 0.6, t1, F_LEG, INK)
        x += 15.0 + T.text_w(t1, F_LEG) + 18.0
        cv.arrow([(x, y - 2.0), (x + 22.0, y - 2.0)], "#7b3fa0", 1.2, "5 3", "arrow",
                 head_len=5.5, head_w=2.8)
        cv.text(x + 27.0, y + 0.6, "循环回流（条件取材料原文）", F_LEG, INK)
        y += 15.0
    if model["phases"]:
        x = MARGIN
        cv.poly([(x + 6.0, y - 7.4), (x + 11.2, y - 2.8), (x + 6.0, y + 1.8),
                 (x + 0.8, y - 2.8)], "#b8860b", None)
        cv.text(x + 17.0, y + 0.6, "里程碑", F_LEG, INK)
        x += 17.0 + T.text_w("里程碑", F_LEG) + 18.0
        cv.arrow([(x, y - 2.0), (x + 22.0, y - 2.0)], "#b8860b", 1.0, "4 3", "arrow",
                 head_len=5.0, head_w=2.6)
        cv.text(x + 27.0, y + 0.6, "跨阶段依赖", F_LEG, INK)
        y += 15.0
    if [g for g in groups if g]:
        cv.text(MARGIN, y + 0.4, "分组", F_LEG - 0.4, MUTED, weight="600")
        x = MARGIN + 30.0
        for gi, g in enumerate(groups[:6]):
            cv.rect(x, y - 6.4, x + 7.0, y + 1.0, GROUP_COLORS[gi % len(GROUP_COLORS)],
                    None, r=1.5)
            name = g or "未分组"
            cv.text(x + 11.0, y + 0.4, name, F_LEG - 0.2, INK)
            x += 11.0 + T.text_w(name, F_LEG - 0.2) + 16.0
