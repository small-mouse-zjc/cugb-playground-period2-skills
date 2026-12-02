#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单页图形摘要的布图与绘制：四要素分栏 + 数值编码 + 图例 + 出处带。

版面是**算死的**（不走随机、不做自动均衡），同样输入必然得到同一张图——
图形摘要最怕的就是"同一份材料两次跑出两个版本，不知道哪个能用"。

坐标一律用画布 pt，三后端（SVG/PDF/PNG）共用同一份图元。
"""

import canvas as C
import core
import textkit as T

# 栏头 / 图例 / 空态提示按材料语言切换。材料是英文却配一圈中文栏头，
# 评审一眼就能看出"模板没做本地化"。
TXT = {
    "zh": {
        "problem": "① 研究问题", "method": "② 方法路线", "result": "③ 核心结果",
        "conc": "④ 结论与意义",
        "no_ent": "材料未给出明确实体",
        "no_step": "材料未给出可识别的方法步骤",
        "no_num": "材料未给出可编码的数值",
        "cond": "实验条件",
        "no_conc": "材料未给出明确结论句，本面板留空而不代拟。",
        "derived": "（材料无结论句，此处为最强结果句原句）",
        "legend": "图例与编码",
        "amp_note": "条长 = 材料原述的变化幅度（相对值/百分点差按其原文写，见条右）；"
                    "条下为原值→新值；端头符号是灰度打印与色弱的备份。",
        "no_enc": "无数值编码（材料未给出「数值+单位」）",
        "src": "来源：材料原句 %d 条，逐条定位见 elements.csv；"
               "图中文字均为原句截取，未改写、未补造。",
        "exp": "导出：SVG（分层可编辑）/ PDF（字体嵌入）/ PNG（300dpi）；"
               "字号 ≥ %.1fpt，画布 %.0f×%.0fpt。",
    },
    "en": {
        "problem": "① Problem", "method": "② Methods", "result": "③ Results",
        "conc": "④ Conclusion",
        "no_ent": "no entities found in the material",
        "no_step": "no method steps recognised in the material",
        "no_num": "no codable values in the material",
        "cond": "Conditions",
        "no_conc": "No explicit conclusion sentence in the material; "
                   "this panel is left blank rather than filled in.",
        "derived": "(no conclusion sentence; strongest result sentence quoted)",
        "legend": "Legend",
        "amp_note": "Bar length = change magnitude as stated in the material "
                    "(relative or percentage points, quoted as written); "
                    "raw from→to values below each bar.",
        "no_enc": "no numeric encoding (no value+unit in the material)",
        "src": "Sources: %d quoted sentences, located row by row in elements.csv; "
               "all on-figure text is quoted from the material.",
        "exp": "Export: SVG (layered) / PDF (fonts embedded) / PNG (300 dpi); "
               "min font %.1f pt, canvas %.0f×%.0f pt.",
    },
}


def _t(model, key):
    return TXT.get(model.get("lang") or "zh", TXT["zh"])[key]


PAPER = "#ffffff"
INK = "#1a2430"
MUTED = "#5b6b7c"
LINE = "#c3ccd6"
SOFT = "#f2f5f9"

W, H = 900.0, 620.0
M = 26.0

F_TITLE = 15.0
F_TAKE = 9.2
F_HEAD = 9.6
F_BODY = 8.2
F_SMALL = 7.2
F_VAL = 8.0
F_LEG = 6.8
MIN_FONT = 6.4

# 四要素的识别色（只用来点标题前的方块，不参与数据编码）
EL_COLOR = {"problem": "#2b6cb0", "method": "#0f7b8a",
            "result": "#b8860b", "conclusion": "#7b3fa0"}

# 数据编码调色板：蓝/橙/绿/紫，避开红绿对，灰度下靠端头形状区分
MET_COLORS = ["#2f6fb2", "#d1731a", "#3f8f5b", "#8a4f9e"]
MET_MARKS = ["◆", "●", "▲", "■"]

# 版面骨架
BAND_TOP = 96.0          # 三个主面板的上沿（标题带 + 一句话摘要各占一行）
BAND_H = 300.0
P1 = (M, 230.0)          # ① 研究问题：x0..x1
P2 = (M + 246.0, 330.0)  # ② 方法路线
P3 = (M + 246.0 + 346.0, 256.0)   # ③ 核心结果（右沿必须落在 W-M，别让右边界缩水）
CONC_Y = BAND_TOP + BAND_H + 16.0
CONC_H = 66.0            # 结论句通常只有一行，74 会让下半截空成一道白缝
LEG_Y = CONC_Y + CONC_H + 18.0
COND_RESERVE = 34.0      # 方法面板底部留给"实验条件"那一行
EXTRA_RESERVE = 36.0     # 结果面板底部留给"没编码到的那句结果"


def panel_rects():
    y0, y1 = BAND_TOP, BAND_TOP + BAND_H
    return [("problem", P1[0], y0, P1[0] + P1[1], y1),
            ("method", P2[0], y0, P2[0] + P2[1], y1),
            ("result", P3[0], y0, P3[0] + P3[1], y1)]


def layout(model):
    geo = {"panels": {}, "nodes": [], "bars": [], "chips": [], "legend": []}
    for key, x0, y0, x1, y1 in panel_rects():
        geo["panels"][key] = {"x0": x0, "y0": y0, "x1": x1, "y1": y1,
                              "cx": (x0 + x1) / 2.0}
    geo["conc"] = {"x0": M, "y0": CONC_Y, "x1": W - M, "y1": CONC_Y + CONC_H}
    geo["legend"] = {"x0": M, "y0": LEG_Y, "x1": W - M, "y1": H - 18.0}

    # ② 方法节点：竖排，等距；箭头在节点之间
    p = geo["panels"]["method"]
    n = max(1, len(model["steps"]))
    inner_x0, inner_x1 = p["x0"] + 14.0, p["x1"] - 14.0
    top = p["y0"] + 40.0
    # 有实验条件就把底部让出来，不能为了均分把节点压到条件行上
    bottom = p["y1"] - (COND_RESERVE if model.get("conditions") else 14.0)
    h = 34.0
    gap = max(14.0, (bottom - top - n * h) / max(1, n - 1)) if n > 1 else 0.0
    for i, s in enumerate(model["steps"]):
        y = top + i * (h + gap)
        geo["nodes"].append({"i": i, "step": s, "x0": inner_x0, "y0": y,
                             "x1": inner_x1, "y1": y + h,
                             "cx": (inner_x0 + inner_x1) / 2.0, "cy": y + h / 2.0})

    # ③ 结果条：条长按**相对变化率** |Δ|/原值 等比，最长占可用宽的 62%
    p = geo["panels"]["result"]
    mets = model["metrics"]
    if mets:
        coded = [m for m in mets if _amp(m) is not None]
        vmax = max([abs(_amp(m)) for m in coded] or [1.0]) or 1.0
        bx0 = p["x0"] + 14.0
        avail = (p["x1"] - 14.0) - bx0 - 62.0        # 右侧留变化率标签
        n = len(mets)
        top = p["y0"] + 56.0
        # 三条挤在面板上半截、下面空一大块，是"图没画完"的观感；
        # 按可用高度铺开，并把底部让给没被编码到的那句结果
        reserve = EXTRA_RESERVE if _pick_extra(model) else 12.0
        step = min(72.0, (p["y1"] - reserve - top) / max(1, n))
        for i, m in enumerate(mets):
            y = top + i * step
            amp = _amp(m)
            w = max(16.0, avail * abs(amp) / vmax) if amp is not None else 0.0
            geo["bars"].append({"i": i, "m": m, "x0": bx0, "y0": y,
                                "x1": bx0 + w, "y1": y + 15.0,
                                "color": MET_COLORS[i % 4],
                                "mark": MET_MARKS[i % 4],
                                "coded": amp is not None})
    return geo


def _amp(m):
    """条长与条右数字用同一个数：材料原述幅度优先，材料没写才用算出来的相对变化率。

    条长按 A 画、条右写 B，读者一走眼就得出"长度编码错了"的结论；
    宁可把材料混用的两种口径摊在图例里说清，也不让同一根条上出现两个数。
    """
    d = m.get("delta_pct")
    return d if d is not None else m.get("rel_pct")


# ---------------------------------------------------------------- 绘制

def draw(model, geo):
    cv = C.Canvas(W, H, PAPER)
    _head(cv, model)
    for key, r in geo["panels"].items():
        _panel_frame(cv, r, key, model)
    _problem_panel(cv, model, geo)
    _method_panel(cv, model, geo)
    _result_panel(cv, model, geo)
    _conclusion(cv, model, geo)
    _legend(cv, model, geo)
    return cv


def _panel_head(cv, r, tag, color, title):
    cv.rect(r["x0"] + 14.0, r["y0"] + 15.0, r["x0"] + 24.0, r["y0"] + 25.0,
            color, None, r=2.0)
    cv.text(r["x0"] + 30.0, r["y0"] + 24.0, "%s %s" % (tag, title), F_HEAD, INK,
            weight="600")


def _head(cv, model):
    cv.text(M, 34.0, "Graphical Abstract", F_SMALL, MUTED, weight="700")
    # 右上角原本写 figure_id，可默认值就是 "Graphical Abstract"，
    # 一左一右重复同一句话，像没填的模板
    right = model.get("case_id") or ""
    if right and right != "Graphical Abstract":
        cv.text(W - M, 34.0, right, F_SMALL, MUTED, "end")
    title = model.get("title") or "（材料未给出标题）"
    cv.text(M, 58.0, T.ellipsis(title, F_TITLE, W - 2 * M), F_TITLE, INK, weight="700")
    take = model.get("takeaway") or ""
    if take:
        cv.text(M, 74.5, T.ellipsis("— " + take, F_TAKE, W - 2 * M), F_TAKE, MUTED)
    # 分隔线原来在 82，副标题的下伸笔画几乎压上去；下移 3pt 换一段呼吸
    cv.polyline([(M, 85.0), (W - M, 85.0)], LINE, 1.0)


def _panel_frame(cv, r, key, model):
    cv.rect(r["x0"], r["y0"], r["x1"], r["y1"], "#ffffff", LINE, 1.0, r=6.0)
    _panel_head(cv, r, "", EL_COLOR[key], _t(model, key))


def _problem_panel(cv, model, geo):
    r = geo["panels"]["problem"]
    x = r["x0"] + 14.0
    y = r["y0"] + 40.0
    width = (r["x1"] - 14.0) - x
    ents = model["entities"][:5]
    if ents:
        for i, e in enumerate(ents):
            h = 20.0
            cv.rect(x, y, r["x1"] - 14.0, y + h, SOFT, None, r=4.0)
            cv.text(x + 7.0, y + 13.4, T.ellipsis(e["name"], F_BODY, width - 14.0),
                    F_BODY, INK)
            y += h + 6.0
    else:
        cv.text(x, y + 8.0, _t(model, "no_ent"), F_SMALL, MUTED)
        y += 24.0
    # 问题句：面板底部给两三行，宁可露半句也不编。
    # 加一道虚线把它和上面的实体标签分开——否则中间那片空白像没画完
    q = (model["elements"][0]["sentences"] or [""])[0]
    if q:
        lines = C.wrap(core.clip_sentence(q, 74), F_SMALL, width, max_lines=3)
        yy = r["y1"] - 14.0 - (len(lines) - 1) * (F_SMALL * 1.42)
        cv.polyline([(x, yy - 12.5), (r["x1"] - 14.0, yy - 12.5)], LINE, 0.8, "2 3")
        for ln in lines:
            cv.text(x, yy, ln, F_SMALL, MUTED)
            yy += F_SMALL * 1.42


def _method_panel(cv, model, geo):
    r = geo["panels"]["method"]
    nodes = geo["nodes"]
    for k, nd in enumerate(nodes):
        cv.rect(nd["x0"], nd["y0"], nd["x1"], nd["y1"], "#ffffff", LINE, 1.0, r=5.0)
        cv.circle(nd["x0"] + 14.0, nd["cy"], 8.4, EL_COLOR["method"], None)
        cv.text(nd["x0"] + 14.0, nd["cy"] + 2.6, str(k + 1), 7.2, "#ffffff",
                "middle", weight="700")
        cv.text(nd["x0"] + 27.0, nd["cy"] + 2.9,
                T.ellipsis(nd["step"]["text"], F_BODY, nd["x1"] - nd["x0"] - 36.0),
                F_BODY, INK)
        if k < len(nodes) - 1:
            y0 = nd["y1"]
            y1 = nodes[k + 1]["y0"]
            cv.arrow([(nd["cx"], y0 + 1.5), (nd["cx"], y1 - 2.0)],
                     EL_COLOR["method"], 1.4, None, "arrow", head_len=5.0, head_w=2.6)
    if not nodes:
        cv.text(r["x0"] + 14.0, r["y0"] + 52.0, _t(model, "no_step"), F_SMALL, MUTED)
        return
    _conditions(cv, model, geo)


def _conditions(cv, model, geo):
    """实验条件压成底部一行：这些数是条件不是结果，画成条就是给没比较过的量编码。"""
    conds = model.get("conditions") or []
    if not conds:
        return
    r = geo["panels"]["method"]
    x0, x1 = r["x0"] + 14.0, r["x1"] - 14.0
    y = r["y1"] - COND_RESERVE + 14.0
    cv.polyline([(x0, y - 9.0), (x1, y - 9.0)], LINE, 0.8, "2 3")
    cv.text(x0, y - 1.0, _t(model, "cond"), F_LEG, MUTED, weight="600")
    body = " · ".join(conds)
    lines = C.wrap(body, F_LEG, x1 - x0, max_lines=2)
    for ln in lines:
        cv.text(x0, y + 8.6, ln, F_LEG, MUTED)
        y += 8.6


def _result_panel(cv, model, geo):
    r = geo["panels"]["result"]
    bars = geo["bars"]
    if not bars:
        y = r["y0"] + 50.0
        for s in model["elements"][2]["sentences"][:3]:
            for ln in C.wrap("· " + core.clip(s, 58), F_SMALL,
                             r["x1"] - r["x0"] - 28.0, max_lines=2):
                cv.text(r["x0"] + 14.0, y, ln, F_SMALL, INK)
                y += F_SMALL * 1.5
            y += 4.0
        cv.text(r["x0"] + 14.0, r["y1"] - 14.0, _t(model, "no_num"), F_SMALL, MUTED)
        return
    for b in bars:
        m = b["m"]
        cv.text(r["x0"] + 14.0, b["y0"] - 4.0,
                T.ellipsis(m["name"], F_SMALL, r["x1"] - r["x0"] - 28.0),
                F_SMALL, MUTED)
        if b["coded"]:
            cv.rect(b["x0"], b["y0"], b["x1"], b["y1"], b["color"], None, r=2.0)
            cv.text(b["x1"] + 5.0, b["y0"] + 11.4, b["mark"], 7.4, b["color"])
            down = m["to"] < m["from"]
            # 条右写材料原述的那一个数（原文怎么写就怎么写），
            # 条下写原值→新值；两者口径不同也能互相验算
            pct = _amp(m)
            cv.text(b["x1"] + 14.0, b["y0"] + 11.2,
                    "%s%.1f%%" % ("↓" if down else "↑", abs(pct)),
                    8.0, INK, weight="600")
            cv.text(b["x1"] + 14.0, b["y0"] + 20.4,
                    "%s→%s%s" % (_num(m["from"]), _num(m["to"]), m["unit"]),
                    F_LEG, MUTED)
        else:
            cv.polyline([(b["x0"], b["y0"] + 7.0), (r["x1"] - 62.0, b["y0"] + 7.0)],
                        LINE, 0.8, "2 3")
            cv.text(r["x1"] - 14.0, b["y0"] + 11.2,
                    "%s%s" % (_num(m["to"]), m["unit"]), 8.0, INK, "end", weight="600")
    _extra_result(cv, model, geo)


def _pick_extra(model):
    """没被数值条编码到的那句结果：不编码不等于可以丢。

    优先挑讲机理/原因的那句（图形摘要里最值钱的往往是它），
    其次挑做验证的那句（"相差 1.1%，表明……"），最后才退回第一句。
    """
    used = {m["src"] for m in model["metrics"]}
    pool = [s for s in model["elements"][2]["sentences"] if s not in used]
    if not pool:
        return ""
    for words in (("机理", "原因", "归因", "由于", "因为"),
                  ("表明", "说明", "验证", "相差", "误差")):
        for s in pool:
            if any(w in s for w in words):
                return s
    return pool[0]


def _extra_result(cv, model, geo):
    best = _pick_extra(model)
    if not best:
        return
    r = geo["panels"]["result"]
    x0 = r["x0"] + 14.0
    width = (r["x1"] - 14.0) - x0
    # 结尾的句号先摘掉再折行：整句刚好差一个字符时，
    # 折行会把"。"单独丢到第二行，看着像漏字
    lines = C.wrap(core.clip_sentence(best, 62).rstrip("。"), F_LEG + 0.4,
                   width, max_lines=2)
    y = r["y1"] - 14.0 - (len(lines) - 1) * 9.4
    cv.polyline([(x0, y - 12.0), (r["x1"] - 14.0, y - 12.0)], LINE, 0.8, "2 3")
    for ln in lines:
        cv.text(x0, y, ln, F_LEG + 0.4, MUTED)
        y += 9.4


def _num(v):
    return ("%.10g" % v) if isinstance(v, float) else str(v)


def _conclusion(cv, model, geo):
    r = geo["conc"]
    cv.rect(r["x0"], r["y0"], r["x1"], r["y1"], SOFT, None, r=6.0)
    cv.rect(r["x0"], r["y0"], r["x0"] + 4.0, r["y1"], EL_COLOR["conclusion"], None, r=2.0)
    cv.text(r["x0"] + 16.0, r["y0"] + 20.0, _t(model, "conc"), F_HEAD,
            EL_COLOR["conclusion"], weight="600")
    body = model["conclusion"].get("text") or _t(model, "no_conc")
    lines = C.wrap(body, F_BODY + 0.4, r["x1"] - r["x0"] - 32.0, max_lines=2)
    y = r["y0"] + 40.0
    for ln in lines:
        cv.text(r["x0"] + 16.0, y, ln, F_BODY + 0.4, INK)
        y += (F_BODY + 0.4) * 1.45
    if model["conclusion"].get("kind") == "derived_from_result":
        cv.text(r["x1"] - 16.0, r["y0"] + 20.0, _t(model, "derived"), F_LEG, MUTED, "end")


def _legend(cv, model, geo):
    r = geo["legend"]
    cv.polyline([(r["x0"], r["y0"]), (r["x1"], r["y0"])], LINE, 0.8)
    y = r["y0"] + 15.0
    cv.text(r["x0"], y, _t(model, "legend"), F_LEG + 0.6, INK, weight="600")
    y += 13.0
    x = r["x0"]
    cols = []
    for i, m in enumerate(model["metrics"][:4]):
        cols.append((m["name"], MET_COLORS[i % 4], MET_MARKS[i % 4]))
    if cols:
        for name, col, mk in cols:
            cv.rect(x, y - 6.6, x + 14.0, y + 2.6, col, None, r=1.6)
            cv.text(x + 17.0, y + 0.2, mk, 7.4, col)
            lab = T.ellipsis(name, F_LEG, 80.0)
            cv.text(x + 25.0, y, lab, F_LEG, MUTED)
            x += 25.0 + T.text_w(lab, F_LEG) + 16.0
            if x > r["x1"] - 180.0:
                break
    else:
        cv.text(x, y, _t(model, "no_enc"), F_LEG, MUTED)
    y += 12.6
    if cols:
        cv.text(r["x0"], y, _t(model, "amp_note"), F_LEG, MUTED)
        y += 12.0
    src = model.get("sources") or []
    cv.text(r["x0"], y, _t(model, "src") % len(src), F_LEG, MUTED)
    y += 12.0
    cv.text(r["x0"], y, _t(model, "exp") % (MIN_FONT, W, H), F_LEG, MUTED)


def _unit_of(model, name):
    for m in model["metrics"]:
        if m["name"] == name:
            return m["unit"]
    return ""


def boxes_for_checks(model, geo):
    """给 checks 用：所有容器框 + 所有文字锚点 + 所有箭头。"""
    rects = [dict(geo["panels"][k], kind="panel") for k in geo["panels"]]
    rects.append(dict(geo["conc"], kind="band"))
    rects.append(dict(geo["legend"], kind="band"))
    for nd in geo["nodes"]:
        rects.append({"x0": nd["x0"], "y0": nd["y0"], "x1": nd["x1"], "y1": nd["y1"],
                      "kind": "node"})
    arrows = []
    for k, nd in enumerate(geo["nodes"][:-1]):
        arrows.append({"pts": [(nd["cx"], nd["y1"]), (geo["nodes"][k + 1]["cx"],
                                                     geo["nodes"][k + 1]["y0"])],
                       "ends": [nd, geo["nodes"][k + 1]]})
    return rects, arrows
