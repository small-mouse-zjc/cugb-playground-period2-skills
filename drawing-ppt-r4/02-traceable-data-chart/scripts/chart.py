#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图型层：数据画像 → 图型选择 → 轴角色 → 图元（mark）模型。

每个 mark 都带三样东西：**值、来源单元格、系列归属**（位置由渲染层填）。
有值没来源的 mark 不许进模型——这是"图元能回到源数据"的结构保证。

轴角色优先听任务说明，而不是按列序猜：作者写了"纵轴为孔隙度"，
就不该因为"雷诺数"排在前面把雷诺数画成纵轴。
"""

import re

import data as D

# 图型关键词。顺序即优先级：先说箱线就画箱线，不被"柱"字带走。
TYPE_WORDS = [
    ("box", ["箱线", "箱型", "box", "四分位", "中位数"]),
    ("heatmap", ["热图", "heatmap", "热力", "矩阵", "色阶"]),
    ("line", ["折线", "曲线", "趋势", "时间序列", "line chart", "line plot", "走势"]),
    ("scatter", ["散点", "相关", "scatter", "回归"]),
    ("bar", ["柱状", "条形", "柱形", "直方", "bar", "column", "对比"]),
]

PALETTE = ["#1f6fb4", "#d1495b", "#2e8b57", "#8e6bbf", "#d98c1f", "#4a8f9c",
           "#b5651d", "#6b7a8f"]
# 与第 1 题同一条规矩：颜色只做加速，识读靠形状/线型/位置

# 轴角色的说法。多写几种，免得只认"纵轴"两个字。
Y_WORDS = ("纵轴", "纵坐标", "竖轴", "y 轴", "y轴", "Y轴", "行为", "每行")
X_WORDS = ("横轴", "横坐标", "x 轴", "x轴", "X轴", "列为", "每列")
R_WORDS = ("色阶", "色标", "色带", "颜色映射", "colorbar")
_ALL_AXIS_WORDS = X_WORDS + Y_WORDS + R_WORDS

GENES = re.compile(r"^(?:[A-Z][A-Z0-9]{1,9}|[A-Za-z]+\d+[A-Za-z]?)$")


def pick_type(task_text, cols):
    t = (task_text or "").lower()
    for kind, words in TYPE_WORDS:
        for w in words:
            if w.lower() in t:
                return kind
    nums = [c for c in cols if c["kind"] == "num"]
    cats = [c for c in cols if c["kind"] in ("cat", "time")]
    if len(nums) >= 2 and not cats:
        return "scatter"
    if cats and nums:
        return "bar"
    if len(nums) == 1:
        return "bar"
    return "bar"


def split_roles(cols):
    """分出 类别轴列 / 数值列 / 误差列。误差列不参与画柱高。"""
    cats = [c for c in cols if c["kind"] in ("cat", "time")]
    nums = [c for c in cols if c["kind"] == "num"]
    errs = [c for c in nums if D.is_err_name(c["name"])]
    vals = [c for c in nums if c not in errs]
    return cats, vals, errs


# ---------------------------------------------------------------- 读任务说明

def _clauses(text, words):
    """取关键词后面那一小句。

    只在句末/分号/下一个轴关键词处截断，**不在括号处截断**：
    真实题面常写"纵轴为孔隙度（Porosity）"，列名就在括号里，
    按括号切会把列名切掉，角色只能退回按列序猜。
    """
    t = text or ""
    out = []
    for w in words:
        start = 0
        while True:
            i = t.find(w, start)
            if i < 0:
                break
            head = i + len(w)
            seg = t[head: head + 90]
            cut = len(seg)
            for stop in _ALL_AXIS_WORDS:
                j = seg.find(stop)
                if 0 <= j < cut:
                    cut = j
            for ch in ("。", "；", ";", "\n", "|"):
                j = seg.find(ch)
                if 0 <= j < cut:
                    cut = j
            out.append(seg[:cut].strip(" ：:为是、，,"))
            start = head
    return [s for s in out if s.strip()]


def _names_in(text, cols):
    """这段文字里点名的列，按出现先后排。"""
    hits = []
    for c in cols:
        for nm in (c["name"], c["raw_name"]):
            if not nm:
                continue
            i = (text or "").find(nm)
            if i >= 0:
                hits.append((i, c))
                break
    hits.sort(key=lambda p: p[0])
    seen, out = set(), []
    for _i, c in hits:
        if c["idx"] not in seen:
            seen.add(c["idx"])
            out.append(c)
    return out


def _pair_err(ycols, errs):
    """误差列按名字配对：'孔隙度 SD' 归 '孔隙度'。配不上但只有一个误差列时兜底给它。"""
    m = {}
    for e in errs:
        low = e["name"].lower()
        for v in ycols:
            vn = v["name"].lower()
            if vn and vn in low:
                m[v["idx"]] = e
                break
    if not m and len(errs) == 1 and ycols:
        m[ycols[0]["idx"]] = errs[0]
    return m


def _axis_text_label(text, fallback):
    """题面把物理量写出来了、但没点名任何列时，就用这段话当轴标题。

    只取第一个括号前的主干，去掉"取…三档"这类补充说明，长度封顶 26 字。
    比"拿第一个系列名当纵轴"准确得多：系列名是方法名（GMRES + Diag），
    不是物理量（Average solver iteration per MD step）。
    """
    s = (text or "").split("（")[0].split("(")[0]
    for ch in ("，", ",", "；", ";", "。"):
        s = s.split(ch)[0]
    s = s.strip(" ：:为是、")
    return s[:26] if s else fallback


def resolve_roles(task_text, prof, cats, vals, errs):
    """从任务说明里读"谁是横轴、谁是纵轴、谁是色阶、谁的误差线"。"""
    t = task_text or ""
    num_all = [c for c in prof if c["kind"] == "num"]
    cat_all = [c for c in prof if c["kind"] in ("cat", "time")]
    yseg = " ".join(_clauses(t, Y_WORDS))
    xseg = " ".join(_clauses(t, X_WORDS))
    rseg = " ".join(_clauses(t, R_WORDS))

    role = {"x": None, "ycat": None, "y": [], "ramp": None, "err": {}, "said": {}}
    xs = _names_in(xseg, num_all + cat_all)
    ys = [c for c in _names_in(yseg, num_all) if not D.is_err_name(c["name"])]
    rs = [c for c in _names_in(rseg, num_all) if not D.is_err_name(c["name"])]

    if xs:
        role["x"] = xs[0]
        role["said"]["x"] = True
    yc = _names_in(yseg, cat_all)
    if yc:
        role["ycat"] = yc[0]
    role["y"] = ys
    if rs:
        role["ramp"] = rs[0]
    role["err"] = _pair_err(ys or vals, errs)
    role["x_text"] = xseg
    role["y_text"] = yseg
    return role


# ---------------------------------------------------------------- 建模型

def build(tables, profs, task_text, figure_id="Figure", title=""):
    """返回 (chart_model, notes)。没有可用数值列时返回 None。"""
    notes = []
    best = None
    for t, p in zip(tables, profs):
        cats, vals, errs = split_roles(p)
        if not vals:
            continue
        score = len(vals) * 2 + len(cats) * 3
        if best is None or score > best[0]:
            best = (score, t, p, cats, vals, errs)
    if best is None:
        return None, ["材料里没有可解析的数值列，无法成图"]
    _s, table, prof, cats, vals, errs = best

    kind = pick_type(task_text, prof)
    role = resolve_roles(task_text, prof, cats, vals, errs)
    xcol = role["x"]
    xnum = xcol if (xcol is not None and xcol["kind"] == "num") else None
    xcat = xcol if (xcol is not None and xcol["kind"] in ("cat", "time")) else None
    cat = xcat or role["ycat"] or (cats[0] if cats else None)
    mixed_x = False
    if xnum is not None and kind == "line":
        toks = [v for v in xnum["values"]
                if v["value"] is None and D.norm(v["raw"])]
        if toks:
            # 物理/化学图常见"计算值 2→1.6 + 末端 Exp."：横轴是数值档位，
            # 但末尾多一列实验值。按类别轴等距排，文本档位只标点不连线。
            notes.append("横轴 %s 混有文本档位（%s），按类别轴等距排；该档位只标点不连线"
                         % (xnum["name"],
                            "、".join(sorted({D.norm(v["raw"]) for v in toks}))))
            mixed_x = True
            cat = xnum
            xnum = None
    if xnum is not None and kind == "bar":
        # 数值型横轴（对数档位、温度点、pH 梯度）在柱状图里本来就是刻度文本序列。
        # 保留它当类别轴，用单元格原文做刻度，别退回"序号 R1/R2/R3"。
        notes.append("横轴 %s 是数值列，柱状图按它的刻度原文作类别轴" % xnum["name"])
        cat = xnum
        xnum = None
    if xcat is not None:
        cat = xcat

    mdl = {
        "figure_id": figure_id,
        "title": title or (table["file"] + " 数据图"),
        "chart_type": kind,
        "source_file": table["file"],
        "x": {"label": cat["name"] if cat else "序号",
              "unit": cat["unit"] if cat else "",
              "kind": "cat" if cat else "index"},
        "y": {"label": vals[0]["name"], "unit": vals[0]["unit"], "log": False},
        "series": [],
        "n": len(table["rows"]),
        "style": {"font": 12, "palette": PALETTE},
        "notes": [],
    }

    # ---------------- 热图
    if kind == "heatmap":
        rcol = role["ycat"] or (cats[0] if cats else None)
        ccol = xcat if (xcat is not None and xcat is not rcol) else \
            next((c for c in cats if c is not rcol), None)
        vcol = role["ramp"] or (role["y"][0] if role["y"] else (vals[0] if vals else None))
        if rcol is not None and ccol is not None and vcol is not None:
            rows = list(dict.fromkeys([D.norm(v["raw"]) for v in rcol["values"]
                                       if D.norm(v["raw"])]))
            colsx = list(dict.fromkeys([D.norm(v["raw"]) for v in ccol["values"]
                                        if D.norm(v["raw"])]))
            cells = []
            for v in vcol["values"]:
                if v["value"] is None:
                    continue
                rv = next((D.norm(q["raw"]) for q in rcol["values"] if q["row"] == v["row"]), "")
                cv = next((D.norm(q["raw"]) for q in ccol["values"] if q["row"] == v["row"]), "")
                cells.append({"id": "C%d" % (len(cells) + 1), "row": rv, "col": cv,
                              "yval": v["value"], "src_y": v["loc"], "row_no": v["row"]})
            mdl["x"] = {"label": ccol["name"], "unit": ccol["unit"], "kind": "cat"}
            mdl["y"] = {"label": rcol["name"], "unit": rcol["unit"], "kind": "cat"}
            mdl["color"] = {"label": vcol["name"], "unit": vcol["unit"]}
            mdl["rows"] = rows
            mdl["cols"] = colsx
            vv = [c["yval"] for c in cells]
            lo, hi = (min(vv), max(vv)) if vv else (0.0, 1.0)
            lg = _ramp_log(lo, hi)
            mdl["ramp"] = {"lo": lo, "hi": hi, "log": lg}
            mdl["series"].append({"name": vcol["name"], "col": vcol["name"],
                                  "unit": vcol["unit"], "color": PALETTE[0],
                                  "marks": cells})
            if lg:
                notes.append("色阶数值跨 %.0f 倍，改用对数分色（图例中点标几何均值），"
                             "否则小值全挤在最浅一档" % (hi / max(lo, 1e-12)))
            unused = [c["name"] for c in vals if c is not vcol]
            if unused:
                notes.append("热图只画色阶列 %s，未用到的数值列：%s"
                             % (vcol["name"], "、".join(unused)))
            assign_axes(mdl, notes)
            return mdl, notes
        notes.append("退化｜热图需要两个类别列（行/列）+ 一个数值列，材料不满足，改画柱状图")
        mdl["chart_type"] = kind = "bar"

    # ---------------- 箱线
    if kind == "box":
        ycols = role["y"] or [vals[0]]
        if cat is None:
            notes.append("退化｜箱线图需要分组列，材料里没有，改画柱状图")
            mdl["chart_type"] = kind = "bar"
        else:
            groups = {}
            for idx, v in enumerate(cat["values"]):
                g = D.norm(v["raw"]) or "(空)"
                yv = ycols[0]["values"][idx] if idx < len(ycols[0]["values"]) else None
                if yv and yv["value"] is not None:
                    groups.setdefault(g, []).append((yv["value"], yv["loc"]))
            marks = []
            for g, items in groups.items():
                vs = sorted(q[0] for q in items)
                q = _quartiles(vs)
                marks.append({"id": "B%d" % (len(marks) + 1), "cat": g,
                              "q1": q[0], "med": q[1], "q3": q[2],
                              "lo": vs[0], "hi": vs[-1], "n": len(vs),
                              "src_y": items[0][1]})
            mdl["x"] = {"label": cat["name"], "unit": cat["unit"], "kind": "cat"}
            mdl["y"] = {"label": ycols[0]["name"], "unit": ycols[0]["unit"], "log": False}
            mdl["series"].append({"name": ycols[0]["name"], "col": ycols[0]["name"],
                                  "unit": ycols[0]["unit"], "color": PALETTE[0],
                                  "marks": marks})
            mdl["box"] = True
            assign_axes(mdl, notes)
            return mdl, notes

    # ---------------- 散点
    if kind == "scatter":
        xc = role["x"] if xcol is not None else None
        if xc is None or xc["kind"] != "num":
            ycols = role["y"] or vals
            xc = ycols[0] if ycols else vals[0]
            yc = ycols[1] if len(ycols) > 1 else (vals[1] if len(vals) > 1 else xc)
        else:
            rest = [c for c in (role["y"] or vals) if c is not xc]
            yc = rest[0] if rest else (vals[1] if len(vals) > 1 else xc)
        mdl["x"] = {"label": xc["name"], "unit": xc["unit"], "kind": "num"}
        mdl["y"] = {"label": yc["name"], "unit": yc["unit"], "log": False}
        marks = []
        for v in xc["values"]:
            if v["value"] is None:
                continue
            yv = next((q for q in yc["values"] if q["row"] == v["row"]), None)
            if not yv or yv["value"] is None:
                continue
            marks.append({"id": "P%d" % (len(marks) + 1), "cat": None,
                          "xval": v["value"], "yval": yv["value"],
                          "src_x": v["loc"], "src_y": yv["loc"], "row": v["row"]})
        mdl["series"].append({"name": "%s vs %s" % (yc["name"], xc["name"]),
                              "col": yc["name"], "unit": yc["unit"],
                              "color": PALETTE[0], "marks": marks})
        assign_axes(mdl, notes)
        return mdl, notes

    # ---------------- 柱状 / 折线
    ycols = list(role["y"])
    if not ycols:
        if xnum is not None:
            ycols = [c for c in vals if c is not xnum]
        else:
            ycols = vals[:]
    if cat is not None:
        ycols = [c for c in ycols if c is not cat]
    if not ycols:
        notes.append("除横轴外没有可画的数值列，只画第一列")
        ycols = vals[:1]
    if xnum is not None and kind == "line":
        mdl["x"] = {"label": xnum["name"], "unit": xnum["unit"], "kind": "num"}
    else:
        mdl["x"] = {"label": cat["name"] if cat else "序号",
                    "unit": cat["unit"] if cat else "",
                    "kind": "cat" if cat else "index"}
        if cat is None:
            notes.append("材料没有类别列，横轴用行号代替；若这是分组数据，请补一列分组名")
    ylab = ycols[0]["name"]
    yunit = ycols[0]["unit"]
    if not role["y"]:
        ylab = _axis_text_label(role.get("y_text", ""), ylab)
        # 题面把单位写在括号里（"…宽度（meV）"）时，单位要单独拿出来，
        # 否则轴标题只剩中文长句、图里没有任何量纲信息。
        mu = re.search(r"[（(]\s*([^）)]{1,12})\s*[）)]", role.get("y_text", "") or "")
        if mu and not yunit and D._looks_like_unit(mu.group(1)):
            yunit = mu.group(1)
    mdl["y"] = {"label": ylab, "unit": yunit, "log": False}

    # 类别值序列：有类别列就用它，没有就用行号
    if cat is not None and xnum is None:
        xvals = cat["values"]
    else:
        xvals = [{"row": v["row"], "raw": "R%d" % (i + 1), "loc": v["loc"]}
                 for i, v in enumerate(ycols[0]["values"])]

    for si, vc in enumerate(ycols):
        err_col = role["err"].get(vc["idx"])
        marks = []
        pre = "B" if kind == "bar" else "L"
        for idx, v in enumerate(vc["values"]):
            if v["value"] is None:
                continue
            rec = {"id": "%s%d" % (pre, len(marks) + 1), "cat": None,
                   "yval": v["value"], "src_y": v["loc"], "row": v["row"],
                   "err": None, "src_err": ""}
            if xnum is not None:
                q = next((x for x in xnum["values"] if x["row"] == v["row"]), None)
                if not q or q["value"] is None:
                    continue
                rec["xval"] = q["value"]
                rec["src_x"] = q["loc"]
            else:
                if idx >= len(xvals):
                    break
                cv = xvals[idx]
                rec["cat"] = D.norm(cv["raw"])
                rec["src_x"] = cv["loc"]
                if mixed_x and cv.get("value") is None:
                    rec["isolated"] = True      # 实验值那一档：只能标点，不能连进曲线
            if err_col is not None:
                rec["err"], rec["src_err"] = _err_for([err_col], v["row"])
            marks.append(rec)
        if kind == "line" and xnum is not None:
            marks.sort(key=lambda m: m.get("xval") or 0.0)
        if marks:
            mdl["series"].append({"name": vc["name"], "col": vc["name"],
                                  "unit": vc["unit"],
                                  "color": PALETTE[si % len(PALETTE)], "marks": marks})

    # 点名之外的数值列：明说丢了什么，不静默
    used = {c["idx"] for c in ycols}
    if xnum is not None:
        used.add(xnum["idx"])
    for e in role["err"].values():
        used.add(e["idx"])
    dropped = [c for c in prof if c["kind"] == "num" and c["idx"] not in used]
    if dropped and len(role["y"]) > 0:
        notes.append("任务只点名画 %s，未画 %s（保留在原表；要一起画请说明用双轴）"
                     % ("、".join(c["name"] for c in ycols),
                        "、".join(c["name"] for c in dropped)))
    if len(ycols) > 1 and not role["y"]:
        # 只是提示"我是按全画处理的"，任务点名了就不用再说
        notes.append("任务没点明画哪几列，按 %d 个数值列并排放" % len(ycols))
    if errs and not any(m.get("err") is not None for s in mdl["series"] for m in s["marks"]):
        notes.append("检测到疑似误差列（%s），但没有能对上行的值，未画误差线"
                     % ", ".join(e["name"] for e in errs))

    if kind == "bar" and re.search(r"标注|标出|标数值|数值标签|数据标签|柱顶|顶上标", task_text or ""):
        mdl["bar_labels"] = True
        notes.append("按任务要求在柱顶标注数值")

    assign_axes(mdl, notes)
    assign_break(mdl, notes)
    return mdl, notes


def assign_break(mdl, notes):
    """量级跨度大、且中段真的空着时，改用断轴。

    判据（三条同时满足才动）：
    1. 排序后相邻两值之间有 >= 28% 全跨度 的空档；
    2. 空档两端比值 >= 1.8（确实跳了一档，不是连续过渡）；
    3. 空档下方至少 2 个点、上方至少 1 个点（否则断了个没意义的口）。

    只对折线图启用：柱状图的基线必须在 0，断开会骗人。
    """
    if mdl["chart_type"] != "line" or mdl.get("dual_axis") or mdl.get("box"):
        return False
    vals = sorted({round(m["yval"], 12) for s in mdl["series"] for m in s["marks"]
                   if m.get("yval") is not None})
    if len(vals) < 4 or vals[0] < 0:
        return False
    lo, hi = vals[0], vals[-1]
    span = hi - lo
    if span <= 0:
        return False
    gap, a, b = max(((y - x, x, y) for x, y in zip(vals, vals[1:])), key=lambda t: t[0])
    below = [v for v in vals if v <= a]
    above = [v for v in vals if v >= b]
    if len(below) < 2 or not above:
        return False
    if gap / span < 0.28 or (b / a if a > 0 else 1e9) < 1.8:
        return False
    pad = gap * 0.12
    mdl["break"] = {"lo": round(a + pad, 6), "hi": round(b - pad, 6),
                    "gap_lo": a, "gap_hi": b}
    notes.append("量级跨度 %.0f 倍、中段 %.0f%% 是空档（%.3g–%.3g），改用断轴："
                 "上下两段各自刻刻度，低值曲线不再被压成一条线"
                 % (hi / max(1e-12, lo), 100.0 * gap / span, a, b))
    return True


def _ramp_log(lo, hi):
    """色阶要不要按对数分：正数且跨两个数量级半以上才转，否则线性更好读。"""
    try:
        if lo is None or hi is None or lo <= 0 or hi <= lo:
            return False
    except TypeError:
        return False
    return hi / lo >= 50.0


def assign_axes(mdl, notes):
    """系列量级差太大时改双纵轴：不然小量级那条会被压成一条直线。

    分轴的前提是**量级上真有断档**（相邻两档差 ≥8 倍），而不是"比最大值小 8 倍"。
    否则 15–22 meV 的两条通道会被劈到左右两个轴上：数值几乎一样却分属两个坐标，
    读者没法横向比较，比压扁更糟。
    """
    ser = [s for s in mdl["series"] if s["marks"]]
    for s in mdl["series"]:
        s["axis"] = "left"
    mdl["dual_axis"] = False
    if len(ser) < 2:
        return False
    mags = []
    for s in ser:
        vs = [abs(m["yval"]) for m in s["marks"] if m.get("yval") is not None]
        mags.append((max(vs) if vs else 0.0, s))
    mags.sort(key=lambda p: -p[0])
    if mags[0][0] <= 0:
        return False

    gap_i, gap_ratio = None, 1.0
    for i in range(len(mags) - 1):
        hi_v, lo_v = mags[i][0], mags[i + 1][0]
        if lo_v <= 0:
            continue
        r = hi_v / lo_v
        if r > gap_ratio:
            gap_ratio, gap_i = r, i
    if gap_i is None or gap_ratio < 8.0:
        spread = mags[0][0] / max(1e-12, mags[-1][0])
        if spread >= 8.0:
            notes.append("系列量级差 %.0f 倍，但数值是连续过渡、没有清晰断档，仍用同一纵轴："
                         "分轴会把量级相近的系列劈开，反而没法比较；低值系列会贴近底部，"
                         "论文里这种情况通常用断轴，本工具暂不支持断轴" % spread)
        return False
    small = mags[gap_i + 1:]
    for _v, s in small:
        s["axis"] = "right"
    mdl["dual_axis"] = True
    notes.append("系列量级差 %.0f 倍，用左右双纵轴：%s 走右轴，避免被压成直线；"
                 "引用时记得在正文写明哪条曲线对哪个轴"
                 % (mags[0][0] / max(1e-12, max(v for v, _ in small)),
                    "、".join(s["name"] for _v, s in small)))
    return True


def _err_for(errs, row):
    for e in errs:
        for v in e["values"]:
            if v["row"] == row and v["value"] is not None:
                return v["value"], v["loc"]
    return None, ""


def _quartiles(vs):
    """四分位（线性插值），只用于箱线图的描述性统计。"""
    if not vs:
        return (0.0, 0.0, 0.0)
    n = len(vs)
    if n == 1:
        return (vs[0], vs[0], vs[0])

    def q(p):
        pos = (n - 1) * p
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        return vs[lo] + (vs[hi] - vs[lo]) * (pos - lo)

    return (q(0.25), q(0.5), q(0.75))


def side_values(mdl, side):
    """某一侧纵轴要覆盖的值（含误差线、箱线端点）。"""
    out = []
    for s in mdl["series"]:
        if (s.get("axis") or "left") != side:
            continue
        for m in s["marks"]:
            if m.get("yval") is not None:
                out.append(m["yval"])
                if m.get("err"):
                    out.extend([m["yval"] - m["err"], m["yval"] + m["err"]])
            for k in ("lo", "hi", "q1", "q3", "med"):
                if m.get(k) is not None:
                    out.append(m[k])
    return out


def bounds(mdl):
    """所有图元的取值范围（含误差线），用于定轴。"""
    xs, ys = [], []
    for s in mdl["series"]:
        for m in s["marks"]:
            if m.get("yval") is not None:
                ys.append(m["yval"])
                if m.get("err"):
                    ys.extend([m["yval"] - m["err"], m["yval"] + m["err"]])
            if m.get("xval") is not None:
                xs.append(m["xval"])
            for k in ("lo", "hi", "q1", "q3", "med"):
                if m.get(k) is not None:
                    ys.append(m[k])
    return (min(xs) if xs else None, max(xs) if xs else None,
            min(ys) if ys else None, max(ys) if ys else None)


def n_marks(mdl):
    return sum(len(s["marks"]) for s in mdl["series"])
