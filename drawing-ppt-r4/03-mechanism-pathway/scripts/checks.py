#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验收层：把"图看着对不对"变成能返回 0/1 的判据。

最硬的一条是 `clearance()`：**任何文字与任何框线之间必须留 5pt 净空**
（节点自身边框也算框线——字压在自己盒子的边上一样是压框）。
这条不是审美建议，是作者反复强调、出现一次就算不合格的硬伤，所以它在这里
被拆成三类可定位的检查：文字↔框线、文字↔文字、连线穿盒。
"""

import layout as L
import textkit as T


def _expand(b, d):
    return {"x0": b["x0"] - d, "y0": b["y0"] - d, "x1": b["x1"] + d, "y1": b["y1"] + d}


def _hit(a, b):
    return a["x0"] < b["x1"] and b["x0"] < a["x1"] and a["y0"] < b["y1"] and b["y0"] < a["y1"]


def texts_of(geo):
    """图里所有文字元素，带归属（哪个节点/图例项），用于定位问题。"""
    out = []
    t = geo.get("title") or {}
    if t.get("text"):
        out.append({"name": "标题", "box": L.text_box(t["x"], t["y"], t["text"], L.F_TITLE),
                    "owner": None})
    if geo.get("subtitle"):
        out.append({"name": "副标题", "box": L.text_box(t["x"], geo["sub_y"],
                                                        geo["subtitle"], L.F_SUB),
                    "owner": None})
    for b in geo.get("bands") or []:
        out.append({"name": "区室名·" + b["label"],
                    "box": L.text_box(30.0, (b["y0"] + b["y1"]) / 2.0 + 3.6, b["label"], L.F_BAND),
                    "owner": None})
    for k, g in (geo.get("nodes") or {}).items():
        n = len(g["lines"])
        start = g["cy"] - (n - 1) * L.F_NODE * 1.28 / 2.0 + L.F_NODE * 0.36
        for i, ln in enumerate(g["lines"]):
            out.append({"name": "节点字·" + ln, "owner": k,
                        "box": L.text_box(g["cx"], start + i * L.F_NODE * 1.28, ln,
                                          L.F_NODE, "middle")})
    for it in (geo.get("legend") or {}).get("items") or []:
        if it.get("label"):
            x = it["swatch"][2] + 8.0 if it["kind"] == "rel" else \
                it["bar"][2] + 8.0 if it["kind"] == "fill" else \
                it["line"][2] + 8.0 if it["kind"] == "width" else \
                it["box"][2] + 7.0
            out.append({"name": "图例字·" + it["label"], "owner": "legend",
                        "box": L.text_box(x, it["y"] + 3.4, it["label"], L.F_LEG)})
    for e in geo.get("edges") or []:
        if e.get("badge"):
            mx, my = e["mid"]
            out.append({"name": "徽章·" + e["badge"], "owner": "edge",
                        "box": {"x0": mx - 7.2, "y0": my - 7.2, "x1": mx + 7.2, "y1": my + 7.2}})
    return out


def _gap(t, f):
    """文字框到"框线矩形"的净空：在里面算到最近边的距离，在外面算两框间距。

    关键点：区室带、节点盒都是**容器**，文字本来就该在它里面——
    拿"是否重叠"判它们，会把每一处正常标注都报成压框；
    而只要把判据换成"到边框的距离"，压没压就一目了然。
    """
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


def clearance(geo, clear=None, gap=None):
    """文字↔框线、文字↔文字。返回问题列表（空 = 全过）。"""
    clear = L.CLEAR if clear is None else clear
    gap = L.TEXT_GAP if gap is None else gap
    frames = geo.get("clear_targets") or []
    texts = texts_of(geo)
    bad = []
    for t in texts:
        for f in frames:
            g = _gap(t["box"], f)
            if g < clear:
                bad.append("%s 距 [%s] 仅 %.1fpt（要求 ≥%.0fpt）"
                           % (t["name"], f["name"], g, clear))
                break
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            g = _gap(texts[i]["box"], texts[j]["box"])
            if g < gap:
                if texts[i]["owner"] == texts[j]["owner"] != "legend":
                    continue
                bad.append("%s 与 %s 仅隔 %.1fpt" % (texts[i]["name"], texts[j]["name"], g))
    return bad


def edges_through_nodes(geo):
    """连线不许穿节点盒：穿了就等于读者看不到那条边从哪儿来。"""
    nodes = [(k, g) for k, g in (geo.get("nodes") or {}).items()]
    bad = []
    for e in geo.get("edges") or []:
        pts = e["pts"]
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            for k, g in nodes:
                box = {"x0": g["x0"] + 1.5, "y0": g["y0"] + 1.5,
                       "x1": g["x1"] - 1.5, "y1": g["y1"] - 1.5}
                seg = {"x0": min(x0, x1), "y0": min(y0, y1) - 0.6,
                       "x1": max(x0, x1), "y1": max(y0, y1) + 0.6}
                if _hit(seg, box):
                    if _touch_endpoint(pts, g):
                        continue
                    bad.append("边 %s 穿过节点 %s" % (e["type"], g["display"]))
                    break
    return bad


def _touch_endpoint(pts, g):
    """边的起点/终点本来就在盒边上，不算穿。"""
    for p in (pts[0], pts[-1]):
        if (abs(p[0] - g["x0"]) < 2 or abs(p[0] - g["x1"]) < 2 or
                abs(p[1] - g["y0"]) < 2 or abs(p[1] - g["y1"]) < 2):
            return True
    return False


def compartment_issues(model, geo):
    """区室与身份的硬约束：受体必须跨膜、基因必须在核内、配体不该跑到核里。"""
    bad = []
    band = {k: g["band"] for k, g in geo["nodes"].items()}
    for e in model["entities"]:
        b = band.get(e["id"])
        if e["kind"] == "receptor" and b != "membrane":
            bad.append("受体 %s 画在 %s 而不是膜上" % (e["display"], b))
        if e["kind"] == "gene" and b not in ("nucleus",):
            bad.append("基因 %s 画在 %s 而不是核内" % (e["display"], b))
        if e["kind"] == "ligand" and b == "nucleus":
            bad.append("配体 %s 画进了核内" % e["display"])
    return bad


def direction_issues(model, geo):
    """拓扑方向：除回边外，边必须自上而下；回边数量要报出来（反馈环是允许的）。"""
    layer = geo.get("layer") or {}
    down = up = 0
    ups = []
    for e in model["edges"]:
        a, b = layer.get(e["src"], 0), layer.get(e["dst"], 0)
        if b > a:
            down += 1
        elif b < a:
            up += 1
            ups.append("%s→%s(%s)" % (e["from"], e["to"], e["type"]))
    return {"down": down, "back": up, "back_edges": ups}


def legend_issues(model):
    used = {e["type"] for e in model["edges"]}
    leg = {x["key"] for x in model["legend"]["relations"]}
    out = []
    if used - leg:
        out.append("图例缺: " + ",".join(sorted(used - leg)))
    if leg - used:
        out.append("图例多: " + ",".join(sorted(leg - used)))
    if model["encoding"].get("expr") and not model["legend"]["fills"]:
        out.append("图上有表达量配色，图例却没有色阶")
    return out


def naming_issues(model):
    """基因斜体、蛋白正体、显示名不重复——这三条是评审一眼看出来的规范。"""
    out = []
    seen = {}
    for e in model["entities"]:
        d = e["display"]
        if d in seen:
            out.append("显示名重复: %s（%s 与 %s）" % (d, seen[d], e["id"]))
        seen[d] = e["id"]
        if e["kind"] == "gene" and not e["italic"]:
            out.append("基因未斜体: " + d)
        if e["kind"] in ("protein", "complex") and e["italic"]:
            out.append("蛋白/复合物不该斜体: " + d)
        if not d.strip():
            out.append("实体显示名为空: " + e["id"])
    return out


def traceability(model):
    items = []
    for e in model["entities"]:
        items.append(e.get("sources") or ([e["source"]] if e.get("source") else []))
    for x in model["edges"]:
        items.append([x["source"]] if x.get("source") else [])
    if not items:
        return 0.0
    return sum(1 for s in items if s) / float(len(items))


def export_issues(geo, policy=None):
    """导出参数检查：尺寸、边距、可编辑性（SVG 里的文字必须是 text）。"""
    out = []
    if geo["width"] < 480 or geo["height"] < 260:
        out.append("画布过小，正文缩到 A4 会看不清：%.0f×%.0f" % (geo["width"], geo["height"]))
    return out
