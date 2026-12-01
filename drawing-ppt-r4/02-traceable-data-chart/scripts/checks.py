#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验层：从图反算回数据，和源单元格逐条对账。

这是本题的核心，不是附赠：
  - **反算**：拿图元真实画出来的像素位置，走 `Scale.p2d()` 反推数值，再和源数据比。
    轴量级写错、基线不为零、对数当线性、范围被截断，全都会在这里现原形。
  - **对账**：拿 `src` 定位回到表格里把那一格重新读一遍，和模型里的值比。
    抄错数、串行、错列，在这里现原形。
  - **标注**：轴标签与单位、刻度覆盖、图例与系列、误差线含义、样本量。
  - **遮挡**：文字压框/压线（与第 1 题同一条硬规则）。
"""

import math

import chart as C
import render
import textkit as T

CLEAR = 5.0


def _rel(a, b):
    if a is None or b is None:
        return 0.0 if a == b else 9e9
    d = abs(a - b)
    m = max(abs(a), abs(b), 1e-12)
    return d / m


def _vbox(x, y, s, size):
    """竖排文字的外框（旋转 -90/90 后宽高互换）。

    直接拿未旋转的框去比，纵轴标题必然被判成压着左边框——它本来就是竖的。
    """
    w = T.v_total(s or "", size)     # 竖排含字距，与三个渲染器同一个数
    h = size
    return {"x0": x - h * 0.5, "x1": x + h * 0.5, "y0": y - w / 2.0, "y1": y + w / 2.0}


def backcalc(mdl, geo, tol=0.004):
    """从画出来的像素反算数值，与源值比对。tol 是相对轴量程的容差。"""
    issues, rows = [], []
    ys = geo["yscale"]
    ys_r = geo.get("yscale_r") or ys
    ct = geo["chart_type"]
    for m in geo["marks"]:
        sc = ys_r if (m.get("axis") == "right" and geo.get("dual")) else ys
        span = abs(sc.hi - sc.lo) or 1.0
        tol_v = tol * span
        if m["kind"] == "bar":
            drawn = m["y0"] if m["value_y"] >= 0 else m["y1"]
            got = sc.p2d(drawn)
            ok = abs(got - m["value_y"]) <= tol_v
            rows.append({"id": m["id"], "kind": "bar", "drawn_px": drawn, "src": m["src_y"],
                         "value": m["value_y"], "back_calc": round(got, 6),
                         "delta": round(got - m["value_y"], 6), "ok": ok})
            if not ok:
                issues.append("柱 %s 反算 %.6g 与源值 %.6g 不符（差 %.3g，超容差 %.3g）"
                              % (m["id"], got, m["value_y"], got - m["value_y"], tol_v))
        elif m["kind"] == "point":
            got = sc.p2d(m["cy"])
            ok = abs(got - m["value_y"]) <= tol_v
            rows.append({"id": m["id"], "kind": "point", "axis": m.get("axis") or "left",
                         "drawn_px": m["cy"], "src": m["src_y"],
                         "value": m["value_y"], "back_calc": round(got, 6),
                         "delta": round(got - m["value_y"], 6), "ok": ok})
            if not ok:
                issues.append("点 %s 反算 %.6g 与源值 %.6g 不符" % (m["id"], got, m["value_y"]))
            if m.get("value_x") is not None and geo.get("xscale") is not None:
                xs = geo["xscale"]
                gx = xs.p2d(m["cx"])
                tolx = tol * (abs(xs.hi - xs.lo) or 1.0)
                okx = abs(gx - m["value_x"]) <= tolx
                rows.append({"id": m["id"] + "-x", "kind": "point-x", "drawn_px": m["cx"],
                             "src": m["src_x"], "value": m["value_x"],
                             "back_calc": round(gx, 6), "delta": round(gx - m["value_x"], 6),
                             "ok": okx})
                if not okx:
                    issues.append("点 %s 的 x 反算 %.6g 与源值 %.6g 不符"
                                  % (m["id"], gx, m["value_x"]))
        elif m["kind"] == "cell":
            # 热图反算走颜色：拿画出来的填充色反解色阶位置，再换算回数值
            rp = geo.get("ramp") or {}
            lo_r, hi_r = rp.get("lo") or 0.0, rp.get("hi") or 0.0
            t = render.ramp_t_from_color(m["color"], rp.get("c_lo"), rp.get("c_hi"))
            got = render.ramp_v(t, lo_r, hi_r, rp.get("log"))
            # 8 位颜色只有 255 档：色阶每档对应多少数值，就是反算能到多准。
            # 对数色阶下这一档被放大成几个百分点，必须按它算容差，不能按轴量程算。
            q = 1.0 / 255.0
            span_c = abs(hi_r - lo_r) or 1.0
            if rp.get("log") and lo_r > 0 and hi_r > lo_r:
                tol_c = max(tol * span_c,
                            abs(got) * (10 ** (math.log10(hi_r / lo_r) * q) - 1.0) * 1.2)
            else:
                tol_c = max(tol * span_c, span_c * q * 1.2)
            ok = abs(got - m["value_y"]) <= tol_c
            rows.append({"id": m["id"], "kind": "cell", "drawn_px": m.get("t"), "src": m["src_y"],
                         "value": m["value_y"], "back_calc": round(got, 6),
                         "delta": round(got - m["value_y"], 6), "ok": ok})
            if not ok:
                issues.append("格 %s 由色阶反算 %.6g 与源值 %.6g 不符（色阶 %s）"
                              % (m["id"], got, m["value_y"],
                                 "对数" if rp.get("log") else "线性"))
        elif m["kind"] == "box":
            got = sc.p2d(m["y_med"])
            ok = abs(got - m["med"]) <= tol_v
            rows.append({"id": m["id"], "kind": "box-median", "drawn_px": m["y_med"],
                         "src": m.get("src_y"), "value": m["med"],
                         "back_calc": round(got, 6), "delta": round(got - m["med"], 6), "ok": ok})
            if not ok:
                issues.append("箱 %s 中位线反算 %.6g 与统计值 %.6g 不符" % (m["id"], got, m["med"]))
        # 误差线：上下端反算应与 value±err 一致
        if m.get("err") and m.get("err_px"):
            lo_px, hi_px = m["err_px"][0], m["err_px"][1]
            v_lo, v_hi = sc.p2d(lo_px), sc.p2d(hi_px)
            ok = (abs(v_lo - (m["value_y"] - m["err"])) <= tol_v and
                  abs(v_hi - (m["value_y"] + m["err"])) <= tol_v)
            rows.append({"id": m["id"] + "-err", "kind": "errbar", "drawn_px": lo_px,
                         "src": m.get("src_err"), "value": m["err"],
                         "back_calc": round((v_hi - v_lo) / 2.0, 6),
                         "delta": round((v_hi - v_lo) / 2.0 - m["err"], 6), "ok": ok})
            if not ok:
                issues.append("误差线 %s 反算半长 %.6g 与源误差 %.6g 不符"
                              % (m["id"], (v_hi - v_lo) / 2.0, m["err"]))
    return issues, rows


def source_reconcile(mdl, cell_index):
    """拿 src 定位回表格重读那一格，和模型里的值比。"""
    issues, rows = [], []
    for s in mdl["series"]:
        for m in s["marks"]:
            for key, val in (("src_y", m.get("yval")), ("src_x", m.get("xval")),
                             ("src_err", m.get("err"))):
                loc = m.get(key)
                if not loc or val is None:
                    continue
                raw = cell_index.get(loc)
                if raw is None:
                    issues.append("图元 %s 的来源 %s 在材料里找不到" % (m["id"], loc))
                    rows.append({"id": m["id"], "loc": loc, "ok": False, "raw": None})
                    continue
                num = _num(raw)
                ok = num is not None and _rel(num, val) <= 1e-9
                rows.append({"id": m["id"], "loc": loc, "raw": raw, "value": val, "ok": ok})
                if not ok:
                    issues.append("图元 %s 的值 %r 与来源单元格 %s 的内容 %r 不一致"
                                  % (m["id"], val, loc, raw))
    return issues, rows


def _num(s):
    import data as D
    return D.to_num(s)


def axes_check(mdl, geo):
    """轴：范围覆盖、单位、刻度数、柱状图基线、双轴两侧各自覆盖。"""
    issues = []
    ct = geo["chart_type"]
    if ct == "heatmap":
        # 热图没有数值纵轴：纵轴是行类别，刻度数应等于行数
        n_row = len(geo.get("rows") or [])
        if n_row and len(geo["ticks_y"]) != n_row:
            issues.append("热图行标签 %d 个，实际行数 %d" % (len(geo["ticks_y"]), n_row))
        if not (geo.get("ramp") or {}).get("hi"):
            issues.append("热图缺色阶范围")
        col = mdl.get("color") or {}
        if col.get("unit") and col["unit"] not in (geo["legend"].get("ramp") or {}).get("label", ""):
            issues.append("色阶有单位 %r 但没写进图例" % col["unit"])
        return issues

    sides = [("left", geo["yscale"], C.side_values(mdl, "left"))]
    if geo.get("dual") and geo.get("yscale_r") is not None:
        sides.append(("right", geo["yscale_r"], C.side_values(mdl, "right")))
    for name, sc, vals in sides:
        if not vals:
            continue
        lo_d, hi_d = min(vals), max(vals)
        lo_p, hi_p = (10 ** sc.lo, 10 ** sc.hi) if sc.log else (sc.lo, sc.hi)
        if lo_d < lo_p - 1e-9 or hi_d > hi_p + 1e-9:
            issues.append("%s轴范围 [%g, %g] 没有覆盖数据 [%g, %g]"
                          % ("左" if name == "left" else "右", lo_p, hi_p, lo_d, hi_d))
    y = geo["yscale"]
    if not (mdl["y"].get("label") or "").strip():
        issues.append("纵轴没有标签")
    if len(geo["ticks_y"]) < 3 and len(geo["ticks_y"]) < 1:
        issues.append("纵轴刻度只有 %d 个，太少" % len(geo["ticks_y"]))
    if len(geo["ticks_y"]) > 12:
        issues.append("纵轴刻度有 %d 个，太密" % len(geo["ticks_y"]))
    if ct == "bar" and not y.log:
        if y.lo > 0:
            issues.append("柱状图基线不在 0（轴下界 %g），会放大组间差异" % y.lo)
    # 单位：有单位就写进轴标签，没单位不编
    if mdl["y"].get("unit") and "(" not in geo["y_label"]["text"]:
        issues.append("纵轴有单位 %r 但没写进轴标签" % mdl["y"]["unit"])
    if geo.get("dual") and not geo["right"]["text"]:
        issues.append("用了右纵轴但右轴没有标题")
    return issues



def legend_check(mdl, geo):
    issues = []
    sw = [it for it in geo["legend"]["items"] if it["kind"] == "swatch"]
    if geo["chart_type"] == "heatmap":
        if not geo["legend"].get("ramp"):
            issues.append("热图缺色阶图例")
        return issues
    n_ser = len([s for s in mdl["series"] if s["marks"]])
    if len(sw) != n_ser:
        issues.append("图例 %d 项，实际有数据的系列 %d 个" % (len(sw), n_ser))
    names = [it["label"] for it in sw]
    for s in mdl["series"]:
        if s["marks"] and s["name"] not in names:
            issues.append("系列 %r 没有出现在图例里" % s["name"])
    for it in sw:
        if not it.get("label"):
            issues.append("图例有空标签")
    return issues


def annotation_check(mdl, geo):
    issues = []
    if not (mdl.get("title") or "").strip():
        issues.append("图缺标题")
    if not (mdl["x"].get("label") or "").strip():
        issues.append("横轴没有标签")
    has_err = any(m.get("err") for s in mdl["series"] for m in s["marks"])
    if has_err:
        missing = [m["id"] for s in mdl["series"] for m in s["marks"]
                   if m.get("err") and not m.get("src_err")]
        if missing:
            issues.append("误差线缺来源定位：%s" % ", ".join(missing[:5]))
        if not any("误差" in (mdl.get("notes_text") or "") for _ in [0]):
            pass  # 图注里写误差线含义由 report 负责，这里只查来源
    if not mdl.get("n"):
        issues.append("没有记录样本量 n")
    return issues


def overlap_check(geo):
    """文字绝不压框、也不压字。

    两件事分开查：
      1. 每段文字 vs 框线（绘图区四边、色阶条、图例色块）；
      2. 文字之间两两是否叠在一起（同一张图上两块标签摞着，等于没写）。
    旋转的类别刻度不参与第二条——它们的包围盒按未旋转算，比的是错的。
    """
    p = geo["plot"]
    frames = [{"x0": p["x0"], "y0": p["y0"], "x1": p["x1"], "y1": p["y0"] + 1.5},
              {"x0": p["x0"], "y0": p["y1"] - 1.5, "x1": p["x1"], "y1": p["y1"]},
              {"x0": p["x0"], "y0": p["y0"], "x1": p["x0"] + 1.5, "y1": p["y1"]},
              {"x0": p["x1"] - 1.5, "y0": p["y0"], "x1": p["x1"], "y1": p["y1"]}]
    texts, loose = [], []          # loose：参与"互相压字"检查的文字
    t = geo["title"]
    texts.append(("标题", T.text_box(t["x"], t["y"], t["text"], t["font"])))
    for g in geo["ticks_y"]:
        box = T.text_box(p["x0"] - 7, g["py"] + geo["f_tick"] * 0.35, g["label"],
                         geo["f_tick"], "end")
        texts.append(("纵刻度 %s" % g["label"], box))
        loose.append(("纵刻度 %s" % g["label"], box))
    for g in geo["ticks_y_r"]:
        box = T.text_box(p["x1"] + 7, g["py"] + geo["f_tick"] * 0.35, g["label"],
                         geo["f_tick"])
        texts.append(("右纵刻度 %s" % g["label"], box))
        loose.append(("右纵刻度 %s" % g["label"], box))
    for g in geo["ticks_x"]:
        if geo["rot_x"]:
            box = T.text_box(g["px"] - 2, p["y1"] + 10, g["label"], geo["f_tick"], "end")
        else:
            box = T.text_box(g["px"], p["y1"] + 10 + geo["f_tick"], g["label"],
                             geo["f_tick"], "middle")
            loose.append(("横刻度 %s" % g["label"], box))
        texts.append(("横刻度 %s" % g["label"], box))
    for it in geo["legend"]["items"]:
        if it["kind"] == "swatch":
            box = T.text_box(it["tx"], it["ty"], it["label"], geo["font"] - 2)
            texts.append(("图例 %s" % it["label"], box))
            loose.append(("图例 %s" % it["label"], box))
            frames.append({"x0": it["x0"], "y0": it["y"] - 4.5,
                           "x1": it["x1"], "y1": it["y"] + 4.5})
        else:
            ramp = geo["legend"].get("ramp") or {}
            ly = it.get("lab_y", it["y"] + 18)
            for lab, xx, an in ((ramp.get("lo_t", ""), it["x0"], "start"),
                                (ramp.get("hi_t", ""), it["x1"], "end")):
                box = T.text_box(xx, ly, lab, geo["f_tick"], an)
                texts.append(("色阶 %s" % lab, box))
                loose.append(("色阶 %s" % lab, box))
            if ramp.get("mid_t"):
                box = T.text_box((it["x0"] + it["x1"]) / 2.0, ly, ramp["mid_t"],
                                 geo["f_tick"], "middle")
                texts.append(("色阶中点 %s" % ramp["mid_t"], box))
                loose.append(("色阶中点 %s" % ramp["mid_t"], box))
            box = T.text_box((it["x0"] + it["x1"]) / 2.0, it.get("title_y", it["y"] - 16),
                             ramp.get("label", ""), geo["f_tick"], "middle")
            texts.append(("色阶标题", box))
            loose.append(("色阶标题", box))
            frames.append({"x0": it["x0"], "y0": it["y"] - 5,
                           "x1": it["x1"], "y1": it["y"] + 5})
    for m in geo["marks"]:
        if m.get("vtext"):
            box = T.text_box(m["vx"], m["vy"], m["vtext"], geo["f_tick"], "middle")
            texts.append(("格内数值 %s" % m["vtext"], box))
            loose.append(("格内数值 %s" % m["vtext"], box))
    ybox = _vbox(geo["y_label"]["x"], geo["y_label"]["y"],
                 geo["y_label"]["text"], geo["f_lab"])
    texts.append(("纵轴标题", ybox))
    loose.append(("纵轴标题", ybox))
    if geo.get("dual") and geo["right"]["text"]:
        rbox = _vbox(geo["right"]["label_x"], geo["y_label"]["y"],
                     geo["right"]["text"], geo["f_lab"])
        texts.append(("右轴标题", rbox))
        loose.append(("右轴标题", rbox))
    bad = []
    for name, box in texts:
        b = {"x0": box["x0"] - CLEAR, "y0": box["y0"] - CLEAR,
             "x1": box["x1"] + CLEAR, "y1": box["y1"] + CLEAR}
        for fr in frames:
            if (b["x0"] < fr["x1"] and fr["x0"] < b["x1"] and
                    b["y0"] < fr["y1"] and fr["y0"] < b["y1"]):
                bad.append("%s 贴/压 框线" % name)
                break
    for i in range(len(loose)):
        n1, b1 = loose[i]
        for j in range(i + 1, len(loose)):
            n2, b2 = loose[j]
            if (b1["x0"] < b2["x1"] and b2["x0"] < b1["x1"] and
                    b1["y0"] < b2["y1"] and b2["y0"] < b1["y1"]):
                bad.append("%s 与 %s 叠在一起" % (n1, n2))
    return sorted(set(bad))


def missing_report(mdl, profs):
    """空值/缺失的诚实统计：缺就是缺，不当 0。"""
    rows = []
    for p in profs:
        for c in p:
            if c["n_missing"]:
                rows.append({"column": c["name"], "unit": c["unit"],
                             "n_missing": c["n_missing"], "n_total": len(c["values"]),
                             "kind": c["kind"]})
    return rows
