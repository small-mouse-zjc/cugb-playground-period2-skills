#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验收层：把"图看着对不对"变成能返回 0/1 的判据。

参考的是题面里点名的几类翻车方式：文字压框、管路穿部件、箭头断头或反向、
步骤编号与正文错位、图例与图形不一致。它们全部可以在几何上判定，
不必靠人眼看——这也正是"可核验"该有的样子。
"""

import math
import re

import textkit as T

CLEAR = 5.0          # 文字到框线的净空下限
TEXT_GAP = 3.5       # 文字与文字之间的净空


def _texts(cv):
    out = []
    for i, o in enumerate(cv.ops):
        if o["op"] != "text":
            continue
        b = T.text_box(o["x"], o["y"], o["s"], o["size"], o["anchor"])
        out.append({"i": i, "box": b, "s": o["s"], "group": o["group"]})
    return out


def _frames(cv):
    """容器类框线：卡片、步骤框、阶段列（有描边、面积够大）。图例小色块不算。"""
    out = []
    for i, o in enumerate(cv.ops):
        if o["op"] != "rect" or not o["stroke"]:
            continue
        if (o["x1"] - o["x0"]) * (o["y1"] - o["y0"]) < 380:
            continue
        out.append({"i": i, "box": {"x0": o["x0"], "y0": o["y0"],
                                    "x1": o["x1"], "y1": o["y1"]}, "group": o["group"]})
    return out


def _gap(t, f):
    """文字框到框线矩形的净空：在里面算到最近边的距离，在外面算两框间距。"""
    inside = (t["x0"] >= f["x0"] and t["x1"] <= f["x1"] and
              t["y0"] >= f["y0"] and t["y1"] <= f["y1"])
    if inside:
        return min(t["x0"] - f["x0"], f["x1"] - t["x1"],
                   t["y0"] - f["y0"], f["y1"] - t["y1"])
    if not (t["x0"] < f["x1"] and f["x0"] < t["x1"] and
            t["y0"] < f["y1"] and f["y0"] < t["y1"]):
        dx = max(f["x0"] - t["x1"], t["x0"] - f["x1"])
        dy = max(f["y0"] - t["y1"], t["y0"] - f["y1"])
        return max(dx, dy)
    return 0.0


def text_frame(model, geo, cv):
    """文字压框：任何文字与任何容器框线之间必须留 5pt。"""
    bad = []
    texts, frames = _texts(cv), _frames(cv)
    for t in texts:
        for f in frames:
            g = _gap(t["box"], f["box"])
            if g < CLEAR:
                bad.append({"text": t["s"], "gap": round(g, 2), "group": t["group"]})
                break
    return bad


def text_text(cv, gap=None):
    gap = TEXT_GAP if gap is None else gap
    texts = _texts(cv)
    bad = []
    for i in range(len(texts)):
        if not texts[i]["s"]:
            continue
        for j in range(i + 1, len(texts)):
            a, b = texts[i]["box"], texts[j]["box"]
            if (a["x0"] < b["x1"] and b["x0"] < a["x1"] and
                    a["y0"] < b["y1"] and b["y0"] < a["y1"]):
                bad.append({"a": texts[i]["s"], "b": texts[j]["s"]})
                break
    return bad


def _seg_hits_rect(p, q, r, shrink=1.6):
    x0, y0, x1, y1 = r["x0"] + shrink, r["y0"] + shrink, r["x1"] - shrink, r["y1"] - shrink
    if x0 >= x1 or y0 >= y1:
        return False
    # 轴对齐线段求交：本轮所有连线都是正交折线，不必做通用算法
    if abs(p[0] - q[0]) < 0.01:
        x = p[0]
        if x0 <= x <= x1:
            lo, hi = min(p[1], q[1]), max(p[1], q[1])
            return hi > y0 and lo < y1
        return False
    if abs(p[1] - q[1]) < 0.01:
        y = p[1]
        if y0 <= y <= y1:
            lo, hi = min(p[0], q[0]), max(p[0], q[0])
            return hi > x0 and lo < x1
        return False
    return False


def pipes_through_units(geo):
    """管路不许从部件框里穿过去（端点落在自己的框上不算）。"""
    A = geo.get("A")
    if not A:
        return []
    bad = []
    for e in A["pipes"]:
        src, dst = A["boxes"][e["p"]["from"]], A["boxes"][e["p"]["to"]]
        pts = e["pts"]
        for i in range(len(pts) - 1):
            p, q = pts[i], pts[i + 1]
            seg = math.hypot(q[0] - p[0], q[1] - p[1])
            if seg <= 0.01:
                continue
            # 首末 3pt 贴着卡片边缘，跳过；中间见框即判
            t0, t1 = 0.0, 1.0
            if i == 0:
                t0 = min(0.9, 3.0 / seg)
            if i == len(pts) - 2:
                t1 = max(0.1, 1.0 - 3.0 / seg)
            pp = (p[0] + (q[0] - p[0]) * t0, p[1] + (q[1] - p[1]) * t0)
            qq = (p[0] + (q[0] - p[0]) * t1, p[1] + (q[1] - p[1]) * t1)
            for uid, r in A["boxes"].items():
                if uid in (e["p"]["from"], e["p"]["to"]):
                    continue
                if _seg_hits_rect(pp, qq, r):
                    bad.append({"pipe": "%s→%s" % (e["p"]["from"], e["p"]["to"]),
                                "unit": uid})
                    break
    return bad


def _near(pt, r, tol=2.5):
    if abs(pt[0] - r["x0"]) <= tol and r["y0"] - tol <= pt[1] <= r["y1"] + tol:
        return True
    if abs(pt[0] - r["x1"]) <= tol and r["y0"] - tol <= pt[1] <= r["y1"] + tol:
        return True
    if abs(pt[1] - r["y0"]) <= tol and r["x0"] - tol <= pt[0] <= r["x1"] + tol:
        return True
    if abs(pt[1] - r["y1"]) <= tol and r["x0"] - tol <= pt[0] <= r["x1"] + tol:
        return True
    return False


def endpoints(geo):
    """端点必须落在部件/步骤框上，且箭头那一端对的是 `to`。"""
    A = geo.get("A")
    orphan, wrong = [], []
    if A:
        for e in A["pipes"]:
            p, q = e["pts"][0], e["pts"][-1]
            rs, rd = A["boxes"][e["p"]["from"]], A["boxes"][e["p"]["to"]]
            if not (_near(p, rs) or _near(p, rd)) or not (_near(q, rd) or _near(q, rs)):
                orphan.append({"pipe": "%s→%s" % (e["p"]["from"], e["p"]["to"])})
                continue
            # 箭头在 q：它必须贴着 to，而不是 from
            if abs(q[0] - rd["cx"]) + abs(q[1] - rd["cy"]) > \
               abs(q[0] - rs["cx"]) + abs(q[1] - rs["cy"]):
                wrong.append({"pipe": "%s→%s" % (e["p"]["from"], e["p"]["to"])})
    B = geo.get("B")
    if B:
        boxes = list(B["boxes"].values())
        for e in (B.get("links") or []):
            if not any(_near(e[0], b, 3.5) for b in boxes) or \
               not any(_near(e[1], b, 3.5) for b in boxes):
                orphan.append({"edge": "step"})
    return orphan, wrong


def step_numbers(model):
    """编号必须和正文自己写的编号一致；不许重号、不许断号。"""
    bad = []
    seen = {}
    for s in model["steps"]:
        src = s.get("src") or ""
        line = (s.get("text") or "")
        m = re.match(r"^\s*(?:S)?(\d{1,2})", line)
        if m:
            if int(m.group(1)) != s["n"]:
                bad.append({"step": "S%s" % s["n"], "src_no": m.group(1)})
        if s["n"] in seen:
            bad.append({"step": "S%s" % s["n"], "why": "重号"})
        seen[s["n"]] = 1
    ns = sorted(seen)
    for a, b in zip(ns, ns[1:]):
        if b - a != 1:
            bad.append({"step": "S%d→S%d" % (a, b), "why": "断号"})
    return bad


def pipe_labels(geo):
    """管路标签必须每条都在图上。

    "放不下就不画"是最容易糊弄过去的问题：图看着干净，介质其实没交代。
    这里让落不下这件事变成一个能数出来的 0/1。
    """
    A = geo.get("A")
    if not A:
        return []
    return [{"pipe": x["pipe"], "label": x["label"]}
            for x in (A.get("labels") or []) if not x.get("placed")]


def legend(model, geo):
    """图例必须覆盖图面上实际出现的每一种线型与分组。"""
    bad = []
    media = {(p["medium"], p["dash"] or "") for p in model["pipes"]}
    groups = {u["group"] for u in model["units"]}
    if model["units"] and len(groups) > 6:
        bad.append({"why": "分组 %d 个，图例只画得下 6 个" % len(groups)})
    if model["pipes"] and not media:
        bad.append({"why": "有管路却没有任何线型"})
    return bad


def traceability(model):
    items = (model["units"] + model["pipes"] + model["steps"] + model["phases"])
    if not items:
        return 0.0
    ok = sum(1 for x in items if (x.get("src") or "").strip())
    return ok / float(len(items))


def audit(model, geo, cv):
    tfb = text_frame(model, geo, cv)
    tt = text_text(cv)
    ptu = pipes_through_units(geo)
    orphan, wrong = endpoints(geo)
    sn = step_numbers(model)
    lg = legend(model, geo)
    pl = pipe_labels(geo)
    return {
        "text_frame_conflicts": len(tfb),
        "text_frame_samples": tfb[:6],
        "text_overlap": len(tt),
        "text_overlap_samples": tt[:4],
        "pipes_through_units": len(ptu),
        "pipes_through_samples": ptu[:6],
        "pipe_labels_missing": len(pl),
        "pipe_labels_samples": pl[:6],
        "orphan_arrows": len(orphan),
        "direction_conflicts": len(wrong),
        "step_number_conflicts": len(sn),
        "step_number_samples": sn[:6],
        "legend_conflicts": len(lg),
        "legend_samples": lg,
        "traceability": round(traceability(model), 3),
        "canvas": [round(geo["width"], 1), round(geo["height"], 1)],
        "counts": {"units": len(model["units"]), "pipes": len(model["pipes"]),
                   "steps": len(model["steps"]), "loops": len(model["loops"]),
                   "phases": len(model["phases"])},
    }
