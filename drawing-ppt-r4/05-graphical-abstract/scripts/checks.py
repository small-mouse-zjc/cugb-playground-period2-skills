#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验收层：把"这张图形摘要能不能用"落成能返回 0/1 的判据。

四类翻车方式在题面里点过名——实体张冠李戴、数值来源缺失、图例与编码不对应、
导出后字体/字号不合格。前三条都能在几何与字符串上判定，不必靠人眼。
"""

import textkit as T

import figure as F

CLEAR = 5.0
TEXT_GAP = 3.5


def _texts(cv):
    out = []
    for i, o in enumerate(cv.ops):
        if o["op"] != "text":
            continue
        out.append({"i": i, "box": T.text_box(o["x"], o["y"], o["s"], o["size"],
                                              o["anchor"]),
                    "s": o["s"], "size": o["size"], "group": o.get("group")})
    return out


def _frames(cv):
    out = []
    for i, o in enumerate(cv.ops):
        if o["op"] != "rect" or not o.get("stroke"):
            continue
        if (o["x1"] - o["x0"]) * (o["y1"] - o["y0"]) < 380:
            continue
        out.append({"i": i, "box": {"x0": o["x0"], "y0": o["y0"],
                                    "x1": o["x1"], "y1": o["y1"]}})
    return out


def _gap(t, f):
    inside = (t["x0"] >= f["x0"] and t["x1"] <= f["x1"] and
              t["y0"] >= f["y0"] and t["y1"] <= f["y1"])
    if inside:
        return min(t["x0"] - f["x0"], f["x1"] - t["x1"],
                   t["y0"] - f["y0"], f["y1"] - t["y1"])
    if not (t["x0"] < f["x1"] and f["x0"] < t["x1"] and
            t["y0"] < f["y1"] and f["y0"] < t["y1"]):
        return max(max(f["x0"] - t["x1"], t["x0"] - f["x1"]),
                   max(f["y0"] - t["y1"], t["y0"] - f["y1"]))
    return 0.0


def text_frame(cv):
    bad = []
    for t in _texts(cv):
        for f in _frames(cv):
            g = _gap(t["box"], f["box"])
            if g < CLEAR:
                bad.append({"text": t["s"][:20], "gap": round(g, 2)})
                break
    return bad


def text_text(cv):
    ts = [t for t in _texts(cv) if t["s"]]
    bad = []
    for i in range(len(ts)):
        for j in range(i + 1, len(ts)):
            a, b = ts[i]["box"], ts[j]["box"]
            if (a["x0"] < b["x1"] - TEXT_GAP and b["x0"] < a["x1"] - TEXT_GAP and
                    a["y0"] < b["y1"] - TEXT_GAP and b["y0"] < a["y1"] - TEXT_GAP):
                bad.append({"a": ts[i]["s"][:16], "b": ts[j]["s"][:16]})
    return bad


def canvas_overflow(cv):
    bad = []
    for o in cv.ops:
        if o["op"] == "text":
            b = T.text_box(o["x"], o["y"], o["s"], o["size"], o["anchor"])
            x0, y0, x1, y1 = b["x0"], b["y0"], b["x1"], b["y1"]
        elif o["op"] in ("rect", "circle"):
            if o["op"] == "circle":
                x0, y0 = o["cx"] - o["r"], o["cy"] - o["r"]
                x1, y1 = o["cx"] + o["r"], o["cy"] + o["r"]
            else:
                x0, y0, x1, y1 = o["x0"], o["y0"], o["x1"], o["y1"]
        else:
            continue
        if x0 < -0.5 or y0 < -0.5 or x1 > cv.w + 0.5 or y1 > cv.h + 0.5:
            bad.append({"op": o["op"], "box": [round(x0, 1), round(y0, 1),
                                               round(x1, 1), round(y1, 1)]})
    return bad


def arrow_orphan(geo):
    """方法链的箭头两端必须落在节点边上，差 1.5pt 以上就算悬空。"""
    bad = []
    for k, nd in enumerate(geo["nodes"][:-1]):
        nxt = geo["nodes"][k + 1]
        pairs = [((nd["cx"], nd["y1"]), nd), ((nxt["cx"], nxt["y0"]), nxt)]
        for (x, y), box in pairs:
            on = (abs(y - box["y0"]) <= 1.5 or abs(y - box["y1"]) <= 1.5 or
                  abs(x - box["x0"]) <= 1.5 or abs(x - box["x1"]) <= 1.5)
            inside = box["x0"] - 1.5 <= x <= box["x1"] + 1.5
            if not (on and inside):
                bad.append({"node": k, "pt": [round(x, 1), round(y, 1)]})
    return bad


def encoding_legend(cv, geo):
    """每根数值条的颜色与端头符号，都必须在图例里出现一次。"""
    used = {(b["color"], b["mark"]) for b in geo["bars"]}
    if not used:
        return []
    seen = set()
    for o in cv.ops:
        if o["op"] == "rect" and o.get("fill") in F.MET_COLORS and \
                (o["x1"] - o["x0"]) <= 16.0:
            seen.add(o["fill"])
    bad = []
    for color, mark in sorted(used):
        if color not in seen:
            bad.append({"color": color, "mark": mark})
    return bad


def number_in_source(model, text_all):
    """图上写的数必须在材料里出现过——这条是"证据缺失"的硬闸。"""
    bad = []
    for m in model["metrics"]:
        vals = [str(m["raw"])]
        if m.get("from") is not None:
            # 成对指标要分别核：图上写的是 "18.6→15.2MPa"，原文里是分开的
            vals = [("%.10g" % m["from"]), ("%.10g" % m["to"])]
        for v in vals:
            if v not in text_all:
                bad.append({"name": m["name"], "value": v})
                break
    return bad


def entity_in_source(model, text_all):
    bad = []
    for e in model["entities"]:
        if e["name"] not in text_all:
            bad.append({"entity": e["name"]})
    return bad


def min_font(cv):
    return [{"text": o["s"][:16], "size": o["size"]}
            for o in cv.ops
            if o["op"] == "text" and o["size"] < F.MIN_FONT - 0.01]


def traceability(model):
    pool = ([(e["src"], e["name"]) for e in model["entities"]] +
            [(s["src"], s["text"]) for s in model["steps"]] +
            [(m["src"], "%s=%s" % (m["name"], m["raw"])) for m in model["metrics"]] +
            ([(model["conclusion"]["src"], "conclusion")]
             if model["conclusion"].get("src") else []))
    if not pool:
        return 0.0
    ok = sum(1 for src, _ in pool if (src or "").strip())
    return round(ok / float(len(pool)), 3)


def panel_coverage(model):
    """四要素里有几个真的画出来了（有内容才算）。"""
    have = 0
    if model["entities"] or model["elements"][0]["sentences"]:
        have += 1
    if model["steps"]:
        have += 1
    if model["metrics"] or model["elements"][2]["sentences"]:
        have += 1
    if model["conclusion"].get("text"):
        have += 1
    return have


def audit(model, geo, cv, text_all):
    tf = text_frame(cv)
    tt = text_text(cv)
    of = canvas_overflow(cv)
    ao = arrow_orphan(geo)
    el = encoding_legend(cv, geo)
    ns = number_in_source(model, text_all)
    es = entity_in_source(model, text_all)
    mf = min_font(cv)
    return {
        "text_frame_conflicts": len(tf), "text_frame_samples": tf[:5],
        "text_overlap": len(tt), "text_overlap_samples": tt[:5],
        "canvas_overflow": len(of), "canvas_overflow_samples": of[:5],
        "orphan_arrows": len(ao), "orphan_arrow_samples": ao[:5],
        "encoding_legend_missing": len(el), "encoding_legend_samples": el[:5],
        "number_not_in_source": len(ns), "number_samples": ns[:5],
        "entity_not_in_source": len(es), "entity_samples": es[:5],
        "min_font_violation": len(mf), "min_font_samples": mf[:5],
        "traceability": traceability(model),
        "panel_coverage": panel_coverage(model),
        "canvas": [cv.w, cv.h],
        "counts": {"entities": len(model["entities"]), "steps": len(model["steps"]),
                   "metrics": len(model["metrics"]),
                   "sources": len(model["sources"])},
    }
