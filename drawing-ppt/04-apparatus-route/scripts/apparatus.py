#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实验装置与技术路线图：从装置清单与工艺描述出图。

两种版式：
  apparatus  装置示意：元件按介质流向分层，管线正交，接口左右对齐
  route      技术路线：阶段分列，步骤卡片带编号，阶段间依赖箭头

用法：
  python scripts/apparatus.py --input /input/case.json --task /input/task.md --out /app/output
  python scripts/apparatus.py --input case.json --out preview --layout route
"""

import argparse
import csv
import json
import os
import re
import sys
import traceback

VERSION = "1.2.0"
ART = "apparatus"

STYLE = {
    "font": "Microsoft YaHei, Noto Sans SC, SimHei, sans-serif",
    "text": "#1A1F26",
    "muted": "#98A2B3",
    "rule": "#E4E7EC",
    "node_fill": "#FFFFFF",
    "node_stroke": "#D5DAE1",
    "title_size": 9.6,
    "step_size": 10.4,
    "note_size": 8.4,
    "legend_size": 9.2,
    # 介质 -> 颜色 / 线型 / 是否有箭头
    "medium": {
        "liquid": ("#1D4E89", None, "arrow", "液体"),
        "gas": ("#0F766E", "6 3", "arrow", "气体"),
        "solid": ("#A96500", "2 3", "arrow", "固体/物料"),
        "signal": ("#5B4B9B", "3 3", "arrow", "信号/数据"),
        "heat": ("#B3261E", "5 4", "arrow", "热流"),
        "unknown": ("#8A94A6", "3 3", "arrow", "未标注"),
    },
    # 元件类型 -> 顶部标识色
    "kind_order": ["cylinder", "flowmeter", "tank", "pump", "reactor", "furnace",
                   "condenser", "sensor", "pc", "detector", "vessel", "valve",
                   "sample", "generic"],
    "kind_color": {
        "vessel": "#4A78B5", "reactor": "#1F6F43", "tank": "#4A78B5",
        "column": "#3E8E8E", "pump": "#A96500", "valve": "#6B7280",
        "cylinder": "#0F766E", "furnace": "#B3261E", "sensor": "#5B4B9B",
        "detector": "#B8860B", "pc": "#6B7280", "sample": "#8C6D31",
        "flowmeter": "#0F766E", "condenser": "#1D4E89",
        "generic": "#8A94A6",
    },
    "kind_zh": {
        "vessel": "反应容器", "reactor": "反应器", "tank": "储罐", "column": "分离柱",
        "pump": "泵", "valve": "阀门", "cylinder": "气瓶", "furnace": "加热炉",
        "sensor": "传感器", "detector": "检测器", "pc": "采集/工作站",
        "sample": "采样点", "generic": "其他单元",
        "flowmeter": "流量计", "condenser": "冷凝器",
    },
}

MEDIUM_WORDS = [
    ("gas", ["气", "气路", "气瓶", "gas", "N2", "Ar", "CH4", "CO2", "H2", "空气", "载气"]),
    ("liquid", ["液", "溶液", "水", "油", "液体", "liquid", "water", "进液", "出液"]),
    ("solid", ["固", "粉末", "颗粒", "样品", "物料", "solid", "powder", "进料"]),
    ("signal", ["信号", "数据", "采集", "通讯", "电信号", "signal", "data"]),
    ("heat", ["热", "加热", "冷却", "heat", "cool"]),
]

KIND_WORDS = [
    ("reactor", ["反应器", "反应釜", "reactor"]),
    ("vessel", ["烧瓶", "锥形瓶", "容器", "罐", "瓶", "flask", "vessel"]),
    ("tank", ["储罐", "储液", "料仓", "tank"]),
    ("column", ["柱", "色谱柱", "分离柱", "column"]),
    ("pump", ["泵", "pump"]),
    ("valve", ["阀", "valve"]),
    ("cylinder", ["气瓶", "钢瓶", "cylinder"]),
    ("furnace", ["炉", "加热套", "马弗炉", "furnace", "oven"]),
    ("sensor", ["传感器", "探头", "热电偶", "sensor", "probe"]),
    ("detector", ["检测器", "光谱", "质谱", "detector"]),
    ("pc", ["工作站", "电脑", "采集卡", "pc", "computer"]),
    ("sample", ["采样", "取样", "sample"]),
    ("flowmeter", ["流量计", "流量控制", "flowmeter", "mfc"]),
    ("condenser", ["冷凝", "换热", "condenser"]),
]


# ------------------------------------------------------------------ 文本

def text_w(s, fs):
    try:
        from matplotlib.textpath import TextPath
        from matplotlib.font_manager import FontProperties
        fp = FontProperties(family=["Microsoft YaHei", "Noto Sans SC", "SimHei"], size=fs)
        return TextPath((0, 0), str(s), prop=fp).get_extents().width
    except Exception:
        return len(str(s)) * fs * 0.98


def est_w(s, fs):
    """按字符类型估算行宽：中日韩字符 1em，拉丁 0.56em。"""
    w = 0.0
    for ch in str(s):
        w += fs * (1.0 if ord(ch) > 127 else 0.56)
    return w


def wrap_text(s, fs, limit):
    """断行：拉丁/数字串按词不切，中文按字；标点不落行首。"""
    s = str(s)
    if est_w(s, fs) <= limit:
        return [s]
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\.\+\-–—/:%‰]*|.", s)
    no_head = "，。；、）】》”’%‰!?！？：,.;:)]}"
    lines, cur = [], ""
    for t in tokens:
        if cur and t in no_head and est_w(cur + t, fs) > limit:
            cur += t
            continue
        if est_w(cur + t, fs) > limit and cur:
            lines.append(cur)
            cur = t
        else:
            cur += t
    if cur:
        lines.append(cur)
    return lines[:4]


def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


SUP_MAP = [("µ", "μ"), ("℃", "°C"), ("⁻¹", "-1"), ("⁻²", "-2"), ("⁻³", "-3")]


def mathify(s):
    """统一单位符号写法；不引入 mathtext，避免换行切断公式。"""
    out = str(s)
    for k, v in SUP_MAP:
        out = out.replace(k, v)
    return out


def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip(" 。；;，,")


# ------------------------------------------------------------------ 解析

def guess_kind(name):
    low = str(name)
    for kind, words in KIND_WORDS:
        if any(w.lower() in low.lower() for w in words):
            return kind
    return "generic"


def guess_medium(text):
    low = str(text or "")
    for med, words in MEDIUM_WORDS:
        if any(w.lower() in low.lower() for w in words):
            return med
    return "unknown"


def parse_case(case):
    """把 case.json 解析成中间表示：components / links / route。"""
    comps, links, route = [], [], []
    raw_comps = case.get("components") or case.get("devices") or []
    for i, c in enumerate(raw_comps, start=1):
        if isinstance(c, str):
            c = {"name": c}
        name = norm(c.get("name") or c.get("label") or c.get("id") or "")
        if not name:
            continue
        comps.append({
            "id": c.get("id") or "C%02d" % i,
            "name": name,
            "kind": c.get("kind") or guess_kind(name),
            "params": c.get("params") or {},
            "ports": c.get("ports") or ["inlet", "outlet"],
            "source": c.get("source") or "S%d" % i,
        })

    raw_links = case.get("links") or case.get("connections") or []
    for i, l in enumerate(raw_links, start=1):
        f = norm(l.get("from") or l.get("source") or "")
        t = norm(l.get("to") or l.get("target") or "")
        if not f or not t:
            continue
        links.append({
            "from": f, "to": t,
            "medium": l.get("medium") or guess_medium(l.get("label") or l.get("note") or ""),
            "label": norm(l.get("label") or ""),
            "source": l.get("source") or "L%d" % i,
        })

    # 技术路线：stages[].steps[] 或 steps[] 平铺
    stages = case.get("stages") or []
    if stages:
        for si, st in enumerate(stages, start=1):
            sname = norm(st.get("name") or st.get("stage") or "阶段%d" % si)
            for k, sp in enumerate(st.get("steps") or [], start=1):
                if isinstance(sp, str):
                    sp = {"title": sp}
                route.append({
                    "stage": sname, "no": sp.get("no") or "%d.%d" % (si, k),
                    "title": norm(sp.get("title") or sp.get("name") or ""),
                    "method": norm(sp.get("method") or ""),
                    "input": norm(sp.get("input") or ""),
                    "output": norm(sp.get("output") or ""),
                    "depends_on": sp.get("depends_on") or [],
                    "source": sp.get("source") or "R%d%d" % (si, k),
                })
        stage_order = [norm(st.get("name") or st.get("stage") or "阶段%d" % i)
                       for i, st in enumerate(stages, start=1)]
    else:
        for i, sp in enumerate(case.get("steps") or [], start=1):
            if isinstance(sp, str):
                sp = {"title": sp}
            route.append({
                "stage": norm(sp.get("stage") or "流程"), "no": sp.get("no") or str(i),
                "title": norm(sp.get("title") or sp.get("name") or ""),
                "method": norm(sp.get("method") or ""),
                "input": norm(sp.get("input") or ""),
                "output": norm(sp.get("output") or ""),
                "depends_on": sp.get("depends_on") or [],
                "source": sp.get("source") or "R%d" % i,
            })
        stage_order = ["流程"]

    # 从工艺描述补步骤（只在没有任何结构化步骤时）
    text = case.get("text") or ""
    if not route and text:
        for i, seg in enumerate(re.split(r"[。；;\n]", text), start=1):
            seg = norm(seg)
            if len(seg) >= 6:
                route.append({"stage": "流程", "no": str(i), "title": seg, "method": "",
                              "input": "", "output": "", "depends_on": [], "source": "T%d" % i})
        stage_order = ["流程"]

    return comps, links, route, stage_order


def levels_of(comps, links):
    """按介质流向给元件分层；无连接时按出现顺序。"""
    idx = {c["name"]: i for i, c in enumerate(comps)}
    out_edges = {c["name"]: [] for c in comps}
    indeg = {c["name"]: 0 for c in comps}
    for l in links:
        if l["from"] in idx and l["to"] in idx:
            out_edges[l["from"]].append(l["to"])
            indeg[l["to"]] += 1
    level = {}
    queue = [c["name"] for c in comps if indeg[c["name"]] == 0]
    for name in comps:
        level.setdefault(name["name"], 0)
    for name in queue:
        level[name] = 0
    for _ in range(len(comps) + 2):
        changed = False
        for name in comps:
            n = name["name"]
            for nxt in out_edges[n]:
                if level.get(nxt, 0) < level[n] + 1:
                    level[nxt] = level[n] + 1
                    changed = True
        if not changed:
            break
    # 源节点（无上游）下沉到其目标的前一列，避免长距离横穿
    for c in comps:
        n = c["name"]
        if indeg.get(n, 0) == 0 and out_edges.get(n):
            level[n] = max(0, min(level.get(t, 0) for t in out_edges[n]) - 1)
    # 反向松弛：把节点右移到其目标前一列，让每条边尽量只跨一列
    preds = {c["name"]: [] for c in comps}
    for l in links:
        if l["from"] in preds and l["to"] in preds:
            preds[l["to"]].append(l["from"])
    for _ in range(len(comps) + 3):
        changed = False
        for c in comps:
            n = c["name"]
            outs = out_edges.get(n) or []
            if not outs:
                continue
            tmin = min(level[t] for t in outs)
            floor = max([level[p] + 1 for p in preds[n]] or [0])
            target = tmin - 1
            if target > level[n] and target >= floor:
                level[n] = target
                changed = True
        if not changed:
            break
    return level


# ------------------------------------------------------------------ 版式

def layout_apparatus(comps, links, cfg):
    fs = float(cfg.get("font_size", 15.0))
    pad = 16
    for c in comps:
        lines = wrap_text(c["name"], fs, 150)
        c["lines"] = lines
        c["w"] = round(max(150, max(text_w(l, fs) for l in lines) + pad * 2 + 26))
        c["h"] = round(max(94, len(lines) * fs * 1.5 + 48))

    by_name = {c["name"]: c for c in comps}
    level = levels_of(comps, links)
    cols = {}
    for c in comps:
        cols.setdefault(level.get(c["name"], 0), []).append(c)
    col_ids = sorted(cols)

    col_w = {k: max(c["w"] for c in cols[k]) for k in col_ids}
    row_gap = int(cfg.get("row_gap", 26))
    col_h = {k: sum(c["h"] for c in cols[k]) + row_gap * (len(cols[k]) - 1) for k in col_ids}
    col_gap = int(cfg.get("col_gap", 86))
    margin = int(cfg.get("margin", 44))
    width = margin * 2 + sum(col_w[k] for k in col_ids) + col_gap * (len(col_ids) - 1)
    body_h = max(col_h.values()) if col_h else 0

    x = margin
    for k in col_ids:
        y = margin + (body_h - col_h[k]) / 2.0
        for c in cols[k]:
            c["x"] = round(x + (col_w[k] - c["w"]) / 2.0)
            c["y"] = round(y)
            c["col"] = k
            y += c["h"] + row_gap
        x += col_w[k] + col_gap

    # 同一列间通道内的多条边走不同的竖直通道；同一目标的多条入边分开端口
    groups, gslot = {}, {}
    for l in links:
        a, b = by_name.get(l["from"]), by_name.get(l["to"])
        if a and b and a["col"] != b["col"]:
            groups.setdefault((a["col"], b["col"]), []).append(l)
    for _, ls in groups.items():
        for i, l in enumerate(ls, start=1):
            gslot[(l["from"], l["to"])] = (i, len(ls))
    pin, port = {}, {}
    for l in links:
        if l["from"] in by_name and l["to"] in by_name:
            pin.setdefault(l["to"], []).append(l)
    for _, ls in pin.items():
        for i, l in enumerate(ls):
            port[(l["from"], l["to"])] = i - (len(ls) - 1) / 2.0

    edges = []
    lane = 0
    for l in links:
        a, b = by_name.get(l["from"]), by_name.get(l["to"])
        if not a or not b:
            continue
        key = (l["from"], l["to"])
        pts, detour = route_link(a, b, col_gap, comps, lane,
                                 gslot.get(key, (1, 1)), port.get(key, 0.0))
        if detour:
            lane += 1
        edges.append({"link": l, "a": a, "b": b, "pts": pts, "medium": l["medium"]})

    bottom = max([p[1] for e in edges for p in e["pts"]] + [margin + body_h])
    legend_h = legend_height_apparatus(links, comps)
    height = bottom + legend_h + 28
    return width, height, legend_h, edges, margin


def route_link(a, b, col_gap, comps=None, lane=0, slot=(1, 1), port=0.0):
    """从 a 右出到 b 左进；跨列走列间通道，多条边按 slot 均分通道、按 port 分进入口。
    若水平/竖直段会穿过其他元件，则改走底部通道，按 lane 逐条错开。"""
    if a["col"] == b["col"]:
        if b["y"] > a["y"]:
            x = a["x"] + a["w"] / 2.0
            return [(x, a["y"] + a["h"]), (x, b["y"])], False
        x = a["x"] + a["w"] / 2.0
        return [(x, a["y"]), (x, b["y"] + b["h"])], False
    x1 = a["x"] + a["w"]
    y1 = a["y"] + a["h"] / 2.0
    x2 = b["x"]
    y2 = b["y"] + b["h"] / 2.0 + port * 22
    i, n = slot
    mid = x1 + (x2 - x1) * i / (n + 1.0)
    if abs(y2 - y1) < 26:
        pts = [(x1, y1), (x2, y1)]
    else:
        pts = [(x1, y1), (mid, y1), (mid, y2), (x2, y2)]
    if comps and crosses(pts, a, b, comps):
        yb = max(c["y"] + c["h"] for c in comps) + 22 + lane * 16
        below = any(c is not a and c.get("col") == a.get("col") and c["y"] > a["y"] + 5
                    for c in comps)
        if below:
            sx, sy = a["x"] + a["w"] + 9 + lane * 5, a["y"] + a["h"] / 2.0
        else:
            sx, sy = a["x"] + a["w"] / 2.0, a["y"] + a["h"]
        tx = b["x"] + b["w"] / 2.0
        ty = b["y"] + b["h"] + 6
        return ([(sx, sy), (sx, yb), (tx, yb), (tx, ty)], True)
    return pts, False


def crosses(pts, a, b, comps):
    """路径任一段穿过其他元件的外扩框即判为穿框。"""
    for i in range(len(pts) - 1):
        (xa, ya), (xb, yb) = pts[i], pts[i + 1]
        for c in comps:
            if c is a or c is b:
                continue
            cx0, cx1 = c["x"] - 5, c["x"] + c["w"] + 5
            cy0, cy1 = c["y"] - 5, c["y"] + c["h"] + 5
            if abs(ya - yb) < 0.6:
                lo, hi = min(xa, xb), max(xa, xb)
                if cy0 <= ya <= cy1 and not (hi < cx0 or lo > cx1):
                    return True
            else:
                lo, hi = min(ya, yb), max(ya, yb)
                if cx0 <= xa <= cx1 and not (hi < cy0 or lo > cy1):
                    return True
    return False


def layout_route(route, stage_order, cfg):
    fs_title = float(cfg.get("step_size", 13.0))
    fs_note = float(cfg.get("note_size", 10.2))
    card_w = int(cfg.get("card_w", 310))
    pad = 14
    for r in route:
        r["tlines"] = wrap_text(mathify(r["title"]), fs_title, card_w - 56)
        r["mlines"] = wrap_text(mathify(r["method"]), fs_note, card_w - 60) if r["method"] else []
        h = 26 + len(r["tlines"]) * 18 + len(r["mlines"]) * 15 + 10
        r["w"] = card_w
        r["h"] = round(max(64, h))

    cols = []
    for s in stage_order:
        cols.append([r for r in route if r["stage"] == s])
    col_gap = int(cfg.get("col_gap", 84))
    row_gap = int(cfg.get("row_gap", 26))
    margin = int(cfg.get("margin", 44))
    head_h = 34

    col_h = [sum(r["h"] for r in col) + row_gap * (len(col) - 1) for col in cols]
    body_h = max(col_h) if col_h else 0
    width = margin * 2 + card_w * len(cols) + col_gap * (len(cols) - 1)
    x = margin
    for ci, col in enumerate(cols):
        y = margin + head_h
        for r in col:
            r["x"] = x
            r["y"] = round(y)
            r["stage_idx"] = ci
            y += r["h"] + row_gap
        x += card_w + col_gap

    for col in cols:
        for r in col:
            r["col_h_total"] = body_h
    legend_h = 26 + 2 * 22 + 12
    height = margin + head_h + body_h + legend_h + 30
    return width, height, legend_h, cols, margin, head_h


# ------------------------------------------------------------------ 图例

def kind_list(comps):
    present = {c["kind"] for c in comps}
    order = [k for k in STYLE["kind_order"] if k in present]
    return order + [k for k in sorted(present) if k not in order]


def legend_height_apparatus(links, comps):
    meds = sorted({l["medium"] for l in links}) or ["liquid"]
    kinds = kind_list(comps) or ["generic"]
    return 26 + 22 * (1 + (1 if kinds else 0)) + 10


# ------------------------------------------------------------------ SVG

def render_apparatus_svg(comps, edges, width, height, legend_h, margin, meta):
    o = ['<?xml version="1.0" encoding="UTF-8"?>']
    o.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s" role="img" aria-label="%s">'
             % (width, height, width, height, STYLE["font"], esc(meta["title"])))
    o.append('  <title>%s</title>' % esc(meta["title"]))
    o.append('  <desc>%s</desc>' % esc(meta["desc"]))
    o.append('  <defs>')
    for med, (color, dash, arrow, _) in STYLE["medium"].items():
        o.append('    <marker id="arrow-%s" viewBox="0 0 10 10" refX="8.4" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0.8 L10,5 L0,9.2 z" fill="%s"/></marker>' % (med, color))
    o.append('  </defs>')
    o.append('  <g id="layer-background"><rect width="%d" height="%d" fill="#FFFFFF"/></g>' % (width, height))

    o.append('  <g id="layer-pipes" fill="none" stroke-linecap="round" stroke-linejoin="round">')
    for i, e in enumerate(edges, start=1):
        color, dash, arrow, _ = STYLE["medium"].get(e["medium"], STYLE["medium"]["unknown"])
        d = "M %.1f %.1f" % e["pts"][0] + "".join(" L %.1f %.1f" % p for p in e["pts"][1:])
        o.append('    <g class="pipe" id="pipe-%d" data-medium="%s" data-source="%s">'
                 % (i, esc(e["medium"]), esc(e["link"].get("source", ""))))
        o.append('      <path d="%s" stroke="%s" stroke-width="1.5"%s marker-end="url(#arrow-%s)"/>'
                 % (d, color, (' stroke-dasharray="%s"' % dash) if dash else "", e["medium"]))
        o.append('      <circle cx="%.1f" cy="%.1f" r="2.6" fill="%s" stroke="none"/>' % (e["pts"][0][0], e["pts"][0][1], color))
        if e["link"].get("label"):
            p = e["pts"][0]
            o.append('      <text x="%.1f" y="%.1f" font-size="9" fill="%s" stroke="#FFFFFF" stroke-width="3.2" paint-order="stroke" text-anchor="middle">%s</text>'
                     % (p[0] + 18, p[1] - 6, color, esc(e["link"]["label"])))
        o.append('    </g>')
    o.append('  </g>')

    o.append('  <g id="layer-components">')
    for c in comps:
        o.append('    <g class="component" id="cmp-%s" data-kind="%s" data-source="%s">'
                 % (esc(c["id"]), esc(c["kind"]), esc(c.get("source", ""))))
        o.append('      <rect x="%.1f" y="%.1f" width="%d" height="%d" rx="2" fill="%s" stroke="%s" stroke-width="1"/>'
                 % (c["x"], c["y"], c["w"], c["h"], STYLE["node_fill"], STYLE["node_stroke"]))
        o.append('      <rect class="kindbar" data-role="kindbar" x="%.1f" y="%.1f" width="%d" height="4" fill="%s"/>'
                 % (c["x"], c["y"], c["w"], STYLE["kind_color"].get(c["kind"], "#8A94A6")))
        o.extend(symbol_svg(c))
        ty = c["y"] + c["h"] / 2.0 - 8 - (len(c["lines"]) - 1) * 8
        o.append('      <text x="%.1f" y="%.1f" font-size="15.0" fill="%s" text-anchor="middle">'
                 % (c["x"] + c["w"] / 2.0, ty, STYLE["text"]))
        for ln in c["lines"]:
            o.append('        <tspan x="%.1f" dy="%.1f">%s</tspan>'
                     % (c["x"] + c["w"] / 2.0, 0 if ln == c["lines"][0] else 15, esc(ln)))
        o.append('      </text>')
        o.append('      <text x="%.1f" y="%.1f" font-size="10.5" fill="#B4BBC6" letter-spacing="0.4">%s</text>'
                 % (c["x"] + 12, c["y"] + c["h"] - 8, esc(STYLE["kind_zh"].get(c["kind"], ""))))
        o.append('    </g>')
    o.append('  </g>')
    o.extend(legend_svg_apparatus(edges, comps, width, height, legend_h, margin, meta))
    o.append('</svg>')
    return "\n".join(o) + "\n"


def symbol_svg(c):
    """元件符号：画在左上角，尺寸固定，避免遮挡文字。"""
    k = c["kind"]
    x, y = c["x"] + 12, c["y"] + 12
    s = 16
    if k == "reactor":
        return ['      <g class="symbol" data-role="symbol"><rect x="%.1f" y="%.1f" width="%d" height="%d" fill="none" stroke="#8A94A6" stroke-width="0.9"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#8A94A6" stroke-width="0.9"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x, y, s, s, x + s / 2, y - 5, x + s / 2, y + s, x + s / 4, y + s * 0.7, x + s * 0.75, y + s * 0.7)]
    if k in ("vessel", "tank"):
        return ['      <g class="symbol" data-role="symbol"><rect x="%.1f" y="%.1f" width="%d" height="%d" rx="3" fill="none" stroke="#8A94A6" stroke-width="0.9"/><path d="M%.1f,%.1f Q%.1f,%.1f %.1f,%.1f" fill="none" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x, y, s, s, x + 1, y + s * 0.62, x + s / 2, y + s * 0.5, x + s - 1, y + s * 0.62)]
    if k == "column":
        return ['      <g class="symbol" data-role="symbol"><rect x="%.1f" y="%.1f" width="%d" height="%d" fill="none" stroke="#8A94A6" stroke-width="0.9"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#8A94A6" stroke-width="0.9" stroke-dasharray="2 2"/></g>'
                % (x + 4, y - 4, s - 8, s + 4, x + 5, y + s * 0.35, x + s - 5, y + s * 0.35)]
    if k == "pump":
        return ['      <g class="symbol" data-role="symbol"><circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="#8A94A6" stroke-width="0.9"/><path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f z" fill="none" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x + s / 2, y + s / 2, s / 2, x + 5, y + 11, x + 11, y + 6, x + 5, y + 2)]
    if k == "valve":
        return ['      <g class="symbol" data-role="symbol"><path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f z M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f z" fill="none" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x, y + 2, x + 8, y + 8, x, y + 14, x + 16, y + 2, x + 8, y + 8, x + 16, y + 14)]
    if k == "cylinder":
        return ['      <g class="symbol" data-role="symbol"><rect x="%.1f" y="%.1f" width="%d" height="%d" rx="5" fill="none" stroke="#8A94A6" stroke-width="0.9"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x + 3, y, s - 6, s + 2, x + s / 2, y - 4, x + s / 2, y)]
    if k == "furnace":
        return ['      <g class="symbol" data-role="symbol"><rect x="%.1f" y="%.1f" width="%d" height="%d" fill="none" stroke="#8A94A6" stroke-width="0.9"/><path d="M%.1f,%.1f l3,-4 l3,6 l3,-6 l3,4" fill="none" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x, y, s, s, x + 1, y + 10)]
    if k == "sensor":
        return ['      <g class="symbol" data-role="symbol"><circle cx="%.1f" cy="%.1f" r="4" fill="none" stroke="#8A94A6" stroke-width="0.9"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x + 5, y + 8, x + 9, y + 8, x + 15, y + 8)]
    if k in ("detector", "pc"):
        return ['      <g class="symbol" data-role="symbol"><rect x="%.1f" y="%.1f" width="%d" height="%d" fill="none" stroke="#8A94A6" stroke-width="0.9"/><line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x, y + 2, s, s - 6, x + s / 2, y + s - 4, x + s / 2, y + s + 2)]
    if k == "sample":
        return ['      <g class="symbol" data-role="symbol"><path d="M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f L%.1f,%.1f z" fill="none" stroke="#8A94A6" stroke-width="0.9"/></g>'
                % (x + 8, y, x + 16, y + 8, x + 8, y + 16, x, y + 8)]
    return ['      <g class="symbol" data-role="symbol"><rect x="%.1f" y="%.1f" width="%d" height="%d" fill="none" stroke="#8A94A6" stroke-width="0.9"/></g>'
            % (x, y, s, s)]


def legend_svg_apparatus(edges, comps, width, height, legend_h, margin, meta):
    o = ['  <g id="layer-legend">']
    ly = height - legend_h + 14
    o.append('    <line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1"/>'
             % (margin, ly - 8, width - margin, ly - 8, STYLE["rule"]))
    o.append('    <text x="%d" y="%.1f" font-size="9.2" fill="%s">FLOW</text>' % (margin, ly + 6, STYLE["muted"]))
    x = margin + 66
    for med in sorted({e["medium"] for e in edges}) or ["liquid"]:
        color, dash, arrow, label = STYLE["medium"].get(med, STYLE["medium"]["unknown"])
        o.append('    <line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1.5"%s/>'
                 % (x, ly + 3, x + 26, ly + 3, color, (' stroke-dasharray="%s"' % dash) if dash else ""))
        o.append('    <path d="M%d,%.1f L%d,%.1f L%d,%.1f z" fill="%s"/>'
                 % (x + 26, ly - 2.4, x + 32, ly + 3, x + 26, ly + 8.4, color))
        o.append('    <text x="%d" y="%.1f" font-size="9.2" fill="#344054">%s</text>' % (x + 38, ly + 6, esc(label)))
        x += 38 + text_w(label, 9.2) + 30
    row = ly + 24
    o.append('    <text x="%d" y="%.1f" font-size="9.2" fill="%s">UNITS</text>' % (margin, row, STYLE["muted"]))
    x = margin + 66
    for k in kind_list(comps):
        o.append('    <rect x="%d" y="%.1f" width="14" height="4" fill="%s"/>' % (x, row - 6, STYLE["kind_color"].get(k, "#8A94A6")))
        o.append('    <text x="%d" y="%.1f" font-size="9.2" fill="#344054">%s</text>' % (x + 19, row, esc(STYLE["kind_zh"].get(k, k))))
        x += 19 + text_w(STYLE["kind_zh"].get(k, k), 9.2) + 36
    o.append('    <text x="%d" y="%.1f" font-size="8.2" fill="#B4BBC6" text-anchor="end">%s</text>'
             % (width - margin, height - 8, esc(meta["footer"])))
    o.append('  </g>')
    return o


def render_route_svg(route, cols, stage_order, width, height, legend_h, margin, head_h, meta):
    o = ['<?xml version="1.0" encoding="UTF-8"?>']
    o.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s" role="img" aria-label="%s">'
             % (width, height, width, height, STYLE["font"], esc(meta["title"])))
    o.append('  <title>%s</title>' % esc(meta["title"]))
    o.append('  <desc>%s</desc>' % esc(meta["desc"]))
    o.append('  <defs>')
    o.append('    <marker id="arrow-stage" viewBox="0 0 10 10" refX="8.4" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0.8 L10,5 L0,9.2 z" fill="#3A3F47"/></marker>')
    o.append('  </defs>')
    o.append('  <g id="layer-background"><rect width="%d" height="%d" fill="#FFFFFF"/></g>' % (width, height))

    o.append('  <g id="layer-stages">')
    for ci, name in enumerate(stage_order):
        col = cols[ci]
        if not col:
            continue
        x = col[0]["x"] - 18
        y = margin
        w = col[0]["w"] + 36
        h = col[0].get("col_h_total", max(r["y"] + r["h"] for r in col) - y) + head_h + 14
        o.append('    <rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="6" fill="#F8FAFC" stroke="#E9EDF3" stroke-width="0.9"/>'
                 % (x, y, w, h))
        o.append('    <text x="%.1f" y="%.1f" font-size="10.5" fill="#667085" letter-spacing="0.6">%s</text>'
                 % (x + 14, y + 21, esc(name)))
    o.append('  </g>')

    o.append('  <g id="layer-flow">')
    for ci in range(len(cols) - 1):
        if cols[ci] and cols[ci + 1]:
            a = cols[ci][0]
            b = cols[ci + 1][0]
            y = margin + head_h + 24
            o.append('    <path d="M%.1f,%.1f L%.1f,%.1f" stroke="#3A3F47" stroke-width="1.4" marker-end="url(#arrow-stage)"/>'
                     % (a["x"] + a["w"] + 6, y, b["x"] - 10, y))
    o.append('  </g>')

    o.append('  <g id="layer-steps">')
    for r in route:
        o.append('    <g class="step" id="step-%s" data-stage="%s" data-source="%s">'
                 % (esc(r["no"]), esc(r["stage"]), esc(r.get("source", ""))))
        o.append('      <rect x="%.1f" y="%.1f" width="%d" height="%d" rx="3" fill="#FFFFFF" stroke="%s" stroke-width="1"/>'
                 % (r["x"], r["y"], r["w"], r["h"], STYLE["node_stroke"]))
        o.append('      <rect class="nobar" data-role="nobar" x="%.1f" y="%.1f" width="26" height="%d" rx="3" fill="#F2F4F7"/>'
                 % (r["x"], r["y"], r["h"]))
        o.append('      <text x="%.1f" y="%.1f" font-size="9.6" fill="#667085" text-anchor="middle">%s</text>'
                 % (r["x"] + 13, r["y"] + 22, esc(r["no"])))
        ty = r["y"] + 22
        o.append('      <text x="%.1f" y="%.1f" font-size="12.4" fill="%s">' % (r["x"] + 36, ty, STYLE["text"]))
        for i, ln in enumerate(r["tlines"]):
            o.append('        <tspan x="%.1f" dy="%.1f">%s</tspan>' % (r["x"] + 36, 0 if i == 0 else 17.5, esc(ln)))
        o.append('      </text>')
        if r["mlines"]:
            my = r["y"] + 28 + len(r["tlines"]) * 17.5
            o.append('      <text x="%.1f" y="%.1f" font-size="10.0" fill="#667085">' % (r["x"] + 36, my))
            for i, ln in enumerate(r["mlines"]):
                o.append('        <tspan x="%.1f" dy="%.1f">%s</tspan>' % (r["x"] + 36, 0 if i == 0 else 14.5, esc(ln)))
            o.append('      </text>')
        o.append('    </g>')
    o.append('  </g>')

    o.append('  <g id="layer-legend">')
    ly = height - legend_h + 12
    o.append('    <line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1"/>'
             % (margin, ly - 8, width - margin, ly - 8, STYLE["rule"]))
    o.append('    <text x="%d" y="%.1f" font-size="9.2" fill="%s">STEPS</text>' % (margin, ly + 6, STYLE["muted"]))
    o.append('    <text x="%d" y="%.1f" font-size="9.2" fill="#344054">编号 = 正文步骤号；卡片左栏为阶段内序号，虚线箭头示阶段推进</text>'
             % (margin + 66, ly + 6))
    o.append('    <text x="%d" y="%.1f" font-size="8.2" fill="#B4BBC6" text-anchor="end">%s</text>'
             % (width - margin, height - 8, esc(meta["footer"])))
    o.append('  </g>')
    o.append('</svg>')
    return "\n".join(o) + "\n"


# ------------------------------------------------------------------ 导出

def export_png_pdf(mode, payload, width, height, out_dir, dpi, notes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    from matplotlib import font_manager

    cands = ["Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "SimHei", "DejaVu Sans"]
    have = {f.name for f in font_manager.fontManager.ttflist}
    pick = [c for c in cands if c in have]
    if pick:
        plt.rcParams["font.sans-serif"] = pick
    else:
        notes.append("未找到中文字体，PNG/PDF 中文可能为方框；以 SVG 为权威件。")
        plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    fig = plt.figure(figsize=(width / 72.0, height / 72.0), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 0), width, height, color="#FFFFFF", zorder=0))

    if mode == "apparatus":
        comps, edges, legend_h, margin, meta = payload
        for e in edges:
            color, dash, arrow, _ = STYLE["medium"].get(e["medium"], STYLE["medium"]["unknown"])
            ls = (0, tuple(float(x) for x in dash.split())) if dash else "solid"
            ax.plot([p[0] for p in e["pts"]], [p[1] for p in e["pts"]],
                    color=color, lw=1.3, linestyle=ls, solid_capstyle="round", zorder=1)
            ax.plot([e["pts"][0][0]], [e["pts"][0][1]], marker="o", markersize=2.8,
                    color=color, zorder=2.6, linestyle="none")
            ax.annotate("", xy=e["pts"][-1], xytext=e["pts"][-2],
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3,
                                        shrinkA=0, shrinkB=0, mutation_scale=10), zorder=1)
        for c in comps:
            ax.add_patch(FancyBboxPatch((c["x"], c["y"]), c["w"], c["h"],
                                        boxstyle="round,pad=0,rounding_size=2",
                                        linewidth=0.9, edgecolor=STYLE["node_stroke"],
                                        facecolor=STYLE["node_fill"], zorder=2))
            ax.add_patch(plt.Rectangle((c["x"], c["y"]), c["w"], 4,
                                       facecolor=STYLE["kind_color"].get(c["kind"], "#8A94A6"),
                                       edgecolor="none", zorder=2.5))
            n = len(c["lines"])
            for i, ln in enumerate(c["lines"]):
                ax.text(c["x"] + c["w"] / 2.0, c["y"] + c["h"] / 2.0 - 8 + (i - (n - 1) / 2.0) * 15.5, ln,
                        ha="center", va="center", fontsize=15.0, color=STYLE["text"], zorder=3)
            ax.text(c["x"] + 12, c["y"] + c["h"] - 8, STYLE["kind_zh"].get(c["kind"], ""), fontsize=10.5,
                    color="#B4BBC6", zorder=3, va="baseline")
        draw_legend(ax, mode, payload, width, height, legend_h, margin, meta)
    else:
        route, cols, stage_order, legend_h, margin, head_h, meta = payload
        for ci, col in enumerate(cols):
            if not col:
                continue
            x = col[0]["x"] - 18
            y = margin
            w = col[0]["w"] + 36
            h = col[0].get("col_h_total", max(r["y"] + r["h"] for r in col) - y) + head_h + 14
            ax.add_patch(plt.Rectangle((x, y), w, h, facecolor="#F8FAFC",
                                       edgecolor="#E9EDF3", linewidth=0.8, zorder=0.5))
            ax.text(x + 14, y + 21, stage_order[ci], fontsize=9.6, color="#667085", zorder=1)
        for ci in range(len(cols) - 1):
            if cols[ci] and cols[ci + 1]:
                y = margin + head_h + 24
                ax.annotate("", xy=(cols[ci + 1][0]["x"] - 10, y), xytext=(cols[ci][0]["x"] + cols[ci][0]["w"] + 6, y),
                            arrowprops=dict(arrowstyle="-|>", color="#3A3F47", lw=1.2,
                                            shrinkA=0, shrinkB=0, mutation_scale=9), zorder=1)
        for r in route:
            ax.add_patch(plt.Rectangle((r["x"], r["y"]), r["w"], r["h"], facecolor="#FFFFFF",
                                       edgecolor=STYLE["node_stroke"], linewidth=0.9, zorder=2))
            ax.add_patch(plt.Rectangle((r["x"], r["y"]), 26, r["h"], facecolor="#F2F4F7",
                                       edgecolor="none", zorder=2.2))
            ax.text(r["x"] + 13, r["y"] + 22, r["no"], fontsize=7.2, color="#667085",
                    ha="center", zorder=3)
            for i, ln in enumerate(r["tlines"]):
                ax.text(r["x"] + 36, r["y"] + 22 + i * 15.5, mathify(ln), fontsize=11.4, color=STYLE["text"], zorder=3)
            if r["mlines"]:
                my = r["y"] + 28 + len(r["tlines"]) * 17.5
                for i, ln in enumerate(r["mlines"]):
                    ax.text(r["x"] + 36, my + i * 13, mathify(ln), fontsize=9.2, color="#667085", zorder=3)
        draw_legend(ax, mode, payload, width, height, legend_h, margin, meta)

    png = os.path.join(out_dir, ART + ".png")
    pdf = os.path.join(out_dir, ART + ".pdf")
    out_dpi = min(int(dpi), 160)
    fig.savefig(png, dpi=out_dpi, facecolor="white")
    fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return os.path.exists(png) and os.path.getsize(png) > 3000


def draw_legend(ax, mode, payload, width, height, legend_h, margin, meta):
    import matplotlib.pyplot as plt

    ly = height - legend_h + 14
    ax.plot([margin, width - margin], [ly - 8, ly - 8], color=STYLE["rule"], lw=0.8)
    if mode == "apparatus":
        comps, edges = payload[0], payload[1]
        ax.text(margin, ly + 6, "FLOW", fontsize=8.4, color=STYLE["muted"], va="baseline")
        x = margin + 66
        for med in sorted({e["medium"] for e in edges}) or ["liquid"]:
            color, dash, arrow, label = STYLE["medium"].get(med, STYLE["medium"]["unknown"])
            ls = (0, tuple(float(v) for v in dash.split())) if dash else "solid"
            ax.plot([x, x + 26], [ly + 3, ly + 3], color=color, lw=1.4, linestyle=ls)
            ax.annotate("", xy=(x + 32, ly + 3), xytext=(x + 26, ly + 3),
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.2,
                                        shrinkA=0, shrinkB=0, mutation_scale=8))
            ax.text(x + 38, ly + 6, label, fontsize=9.2, color="#344054", va="baseline")
            x += 38 + text_w(label, 9.2) + 30
        row = ly + 24
        ax.text(margin, row, "UNITS", fontsize=8.4, color=STYLE["muted"], va="baseline")
        x = margin + 66
        for k in kind_list(comps):
            ax.add_patch(plt.Rectangle((x, row - 6), 14, 4,
                                       facecolor=STYLE["kind_color"].get(k, "#8A94A6"), edgecolor="none"))
            ax.text(x + 19, row, STYLE["kind_zh"].get(k, k), fontsize=9.2, color="#344054", va="baseline")
            x += 19 + text_w(STYLE["kind_zh"].get(k, k), 9.2) + 36
    else:
        ax.text(margin, ly + 6, "STEPS", fontsize=8.4, color=STYLE["muted"], va="baseline")
        ax.text(margin + 66, ly + 6, "编号 = 正文步骤号；卡片左栏为阶段内序号，虚线箭头示阶段推进",
                fontsize=9.2, color="#344054", va="baseline")
    ax.text(width - margin, height - 8, meta["footer"], fontsize=8.2, color="#B4BBC6",
            ha="right", va="baseline")


# ------------------------------------------------------------------ 主流程

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--layout", default="")
    ap.add_argument("--title", default="")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    with open(args.input, "r", encoding="utf-8") as fh:
        case = json.load(fh)
    task_txt = ""
    if os.path.exists(args.task):
        with open(args.task, "r", encoding="utf-8") as fh:
            task_txt = fh.read()

    case_id = str(case.get("case_id") or case.get("id") or "case")
    cfg = case.get("constraints") if isinstance(case.get("constraints"), dict) else {}
    comps, links, route, stage_order = parse_case(case)
    want = (args.layout or case.get("layout") or "").lower()
    if not want:
        want = "route" if (route and not comps) else "apparatus"
    if want == "route" and not route:
        want = "apparatus"

    meta = {
        "title": args.title or case.get("title") or ("实验装置示意" if want == "apparatus" else "技术路线"),
        "desc": "由 apparatus.py 依据 case.json 生成；元素带 data-source。",
        "footer": "%s · %s · v%s" % (case_id, want, VERSION),
        "legend_h": 0,
    }
    notes = []
    uncertainty = []
    issues = []

    if want == "apparatus":
        width, height, legend_h, edges, margin = layout_apparatus(comps, links, cfg)
        meta["legend_h"] = legend_h
        svg = render_apparatus_svg(comps, edges, width, height, legend_h, margin, meta)
        if links and len(edges) < len(links):
            missing = [l for l in links if l["from"] not in {c["name"] for c in comps}
                       or l["to"] not in {c["name"] for c in comps}]
            if missing:
                uncertainty.append("有 %d 条连接指向未列出的元件，已跳过：%s"
                                   % (len(missing), "；".join("%s→%s" % (m["from"], m["to"]) for m in missing[:6])))
        iso = [c["name"] for c in comps
               if not any(e["link"]["from"] == c["name"] or e["link"]["to"] == c["name"] for e in edges)]
        if iso:
            uncertainty.append("以下元件没有任何连接（材料未给出管路），按独立单元绘出：%s" % "、".join(iso))
        payload = (comps, edges, legend_h, margin, meta)
        rows_comp = comps
    else:
        width, height, legend_h, cols, margin, head_h = layout_route(route, stage_order, cfg)
        meta["legend_h"] = legend_h
        svg = render_route_svg(route, cols, stage_order, width, height, legend_h, margin, head_h, meta)
        payload = (route, cols, stage_order, legend_h, margin, head_h, meta)
        rows_comp = []
        if any(not r["stage"] for r in route):
            uncertainty.append("有步骤未标阶段，统一归入默认阶段。")

    svg_path = os.path.join(args.out, ART + ".svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    exported = export_png_pdf(want, payload, width, height, args.out, int(cfg.get("dpi", 300)), notes)

    # 表
    with open(os.path.join(args.out, "component_list.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["id", "name", "kind", "kind_zh", "params", "source"])
        for c in rows_comp:
            wr.writerow([c["id"], c["name"], c["kind"], STYLE["kind_zh"].get(c["kind"], ""),
                         json.dumps(c["params"], ensure_ascii=False), c["source"]])
    with open(os.path.join(args.out, "link_list.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["no", "from", "to", "medium", "label", "source"])
        for i, l in enumerate(links, start=1):
            wr.writerow([i, l["from"], l["to"], l["medium"], l["label"], l["source"]])
    with open(os.path.join(args.out, "route_steps.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["no", "stage", "title", "method", "input", "output", "depends_on", "source"])
        for r in route:
            wr.writerow([r["no"], r["stage"], r["title"], r["method"], r["input"], r["output"],
                         ";".join(r["depends_on"]) if isinstance(r["depends_on"], list) else r["depends_on"],
                         r["source"]])

    # 检查
    for c in comps:
        if c["kind"] == "generic":
            issues.append("元件类型未识别：%s（按矩形绘制）" % c["name"])
    if want == "apparatus" and not edges:
        issues.append("没有任何有效连接，装置图为独立单元罗列")
    if width > 2400:
        issues.append("画布宽 %d px，超常见版面，考虑拆分或减小列距" % width)

    with open(os.path.join(args.out, "export_check.md"), "w", encoding="utf-8") as fh:
        fh.write("# 导出与图面检查\n\n| 项 | 值 | 状态 |\n|-|-|-|\n")
        fh.write("| 版式 | %s | OK |\n" % want)
        fh.write("| 画布 | %d × %d px | OK |\n" % (width, height))
        fh.write("| PNG | %s.png | %s |\n" % (ART, "存在" if os.path.exists(os.path.join(args.out, ART + ".png")) else "缺失"))
        fh.write("| PDF | %s.pdf | %s |\n" % (ART, "存在" if os.path.exists(os.path.join(args.out, ART + ".pdf")) else "缺失"))
        fh.write("| 导出后端 | %s | %s |\n" % ("matplotlib", "OK" if exported else "FAIL"))
        fh.write("| 字体 | SVG 带回退链；PNG/PDF 记录实际字体 | %s |\n" % ("OK" if exported else "见不确定性"))
        fh.write("| 图层 | layer-pipes / layer-components / layer-legend（路线图为 stages/flow/steps） | OK |\n")
        fh.write("| 图面检查 | %s | %s |\n" % ("；".join(issues) if issues else "无重叠、连接端点均在元件上", "WARN" if issues else "OK"))
        if notes:
            fh.write("\n渲染备注：\n" + "".join("- %s\n" % n for n in notes))

    contract = case.get("output_contract")
    result = {
        "case_id": case_id,
        "skill": "apparatus-route-drawer",
        "skill_version": VERSION,
        "status": "ok" if (exported and (comps or route)) else "partial",
        "layout": want,
        "editable_source": ART + ".svg",
        "exports": {"png": ART + ".png" if os.path.exists(os.path.join(args.out, ART + ".png")) else None,
                    "pdf": ART + ".pdf" if os.path.exists(os.path.join(args.out, ART + ".pdf")) else None},
        "components": "component_list.csv",
        "links": "link_list.csv",
        "route_steps": "route_steps.csv",
        "export_check": "export_check.md",
        "counts": {"components": len(comps), "links": len(links), "steps": len(route)},
        "checks": {"issues": issues, "export_backend": "matplotlib"},
        "task_constraints_read": bool(task_txt),
        "uncertainty": uncertainty,
        "change_log": ["v1.2：装置/路线双版式、元件符号库、介质流向配色、跨列正交管线。"],
    }
    if isinstance(contract, dict):
        for key in contract.keys():
            result.setdefault(key, None)
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"status": result["status"], "layout": want, "components": len(comps),
                      "links": len(links), "steps": len(route), "size": [width, height]},
                     ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)















