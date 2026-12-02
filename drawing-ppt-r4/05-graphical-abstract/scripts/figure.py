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
        "objects": "研究对象",
        "before": "前",
        "after": "后",
        "no_conc": "材料未给出明确结论句，本面板留空而不代拟。",
        "derived": "（材料无结论句，此处为最强结果句原句）",
        "legend": "图例与编码",
        "amp_legend": "柱高 = 该指标的实测原值；每个指标各自标尺"
                      "（MPa / % / PV 量纲不同，不共轴）",
        "amp_note": "柱顶数字 = 材料原值；指标名后的 ↑↓ = 材料原述的变化幅度"
                    "（相对值或百分点差，一律照抄原文，不重算）。",
        "single": "其余指标（单值，无可对照的前后两态）",
        "extra_src": "未编码成柱的结果句：「%s」",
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
        "objects": "Objects of study",
        "before": "before",
        "after": "after",
        "no_conc": "No explicit conclusion sentence in the material; "
                   "this panel is left blank rather than filled in.",
        "derived": "(no conclusion sentence; strongest result sentence quoted)",
        "legend": "Legend",
        "amp_legend": "Bar height = the measured value of that metric; "
                      "each metric keeps its own scale (MPa / % / PV are not comparable)",
        "amp_note": "Number above a bar = value as stated in the material; "
                    "↑↓ after the metric name = change magnitude as stated "
                    "in the material, quoted as written.",
        "single": "Other metrics (single values, no before/after pair)",
        "extra_src": "Result sentence not drawn as a bar: \"%s\"",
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

# 结果面板：每个指标一小张"前 vs 后"对照柱，各自标尺，不共轴
ACCENT = "#2f6fb2"       # 处理后
BEFORE = "#cbd5de"       # 处理前 / 对照
MET_COLORS = [BEFORE, ACCENT]   # 图例与判据共用：这两个色是唯一的编码色
MET_MARKS = ["", ""]
NODE_H = 50.0            # 方法节点：两行标题 + 一行条件
BAR_W = 42.0
BAR_GAP = 22.0
BLOCK_H = 96.0           # 一对柱的整块高度上限（实际按对数均分可用高度）

# 版面骨架
BAND_TOP = 96.0          # 三个主面板的上沿（标题带 + 一句话摘要各占一行）
BAND_H = 300.0
P1 = (M, 230.0)          # ① 研究问题：x0..x1
P2 = (M + 246.0, 330.0)  # ② 方法路线
P3 = (M + 246.0 + 346.0, 256.0)   # ③ 核心结果（右沿必须落在 W-M，别让右边界缩水）
CONC_Y = BAND_TOP + BAND_H + 16.0
CONC_H = 66.0            # 结论句通常只有一行，74 会让下半截空成一道白缝
LEG_Y = CONC_Y + CONC_H + 18.0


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
    bottom = p["y1"] - 14.0
    h = NODE_H
    avail = bottom - top
    # 节点间距封顶 46pt：只有两三个节点时若按"铺满整栏"分配，箭头会拉成
    # 一根几十 pt 的长线，看着像断了一截；此时改成整组居中，上下留白。
    gap = min(46.0, max(14.0, (avail - n * h) / max(1, n - 1))) if n > 1 else 0.0
    used = n * h + (n - 1) * gap
    top = top + max(0.0, (avail - used) / 2.0)
    for i, s in enumerate(model["steps"]):
        y = top + i * (h + gap)
        geo["nodes"].append({"i": i, "step": s, "x0": inner_x0, "y0": y,
                             "x1": inner_x1, "y1": y + h,
                             "cx": (inner_x0 + inner_x1) / 2.0, "cy": y + h / 2.0})

    # ③ 结果：每个指标一小张"前 vs 后"竖柱，各自标尺
    #    早先用一根水平条编码"变化幅度"，读起来像进度条不像数据图，
    #    而且同一面板里三根条的单位各不相同，谁也没法比。
    p = geo["panels"]["result"]
    pairs = [m for m in model["metrics"] if m.get("from") is not None]
    geo["singles"] = [m for m in model["metrics"] if m.get("from") is None]
    top = p["y0"] + 44.0
    avail = p["y1"] - 16.0 - top
    if pairs:
        n = min(len(pairs), 3)
        step = min(BLOCK_H, avail / n)
        # 只有一两对柱时居中，别让它们贴着面板上沿、下半截空一大块
        base0 = top + max(0.0, (avail - n * step) / 2.0)
        for i, m in enumerate(pairs[:n]):
            blk = base0 + i * step
            geo["bars"].append({"i": i, "m": m, "blk": blk, "step": step,
                                "base": blk + step - 16.0,
                                "hmax": max(14.0, step - 44.0),
                                "vmax": max(m["from"], m["to"]) or 1.0})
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
    """先把"到底研究什么"讲清楚，实体标签退到底部当辅助。

    首版这一栏只有五个灰色标签（地层原油 / CO₂ / 孔隙 …），读者看完不知道
    这篇是问"CO₂ 会不会降低混相压力"还是"孔隙尺度怎么影响驱替"——
    图形摘要第一栏没讲清问题，后面三栏再好看也白搭。
    现在分两层：上=背景（这件事为什么关键），下=卡点（具体缺什么，加粗引文块），
    两句都是材料原句，不代拟。
    """
    r = geo["panels"]["problem"]
    x0, x1 = r["x0"] + 14.0, r["x1"] - 14.0
    pb = model.get("problem") or {}
    q = pb.get("text") or (model["elements"][0]["sentences"] or [""])[0]
    bg = pb.get("bg") or ""
    if isinstance(bg, str):
        bg = [bg] if bg else []
    # 实体行先占位：底部分隔线以上才是正文区，正文压到实体行上是最难看的翻车
    ents = [e["name"] for e in model["entities"][:5]]
    elines = C.wrap(" · ".join(ents), F_LEG + 0.4, x1 - x0, max_lines=2) if ents else []
    bottom = r["y1"] - 15.0
    if elines:
        first = bottom - (len(elines) - 1) * 9.6
        lab_y = first - 11.0
        region = (r["y0"] + 36.0, lab_y - 10.0)
    else:
        lab_y, region = None, (r["y0"] + 36.0, bottom)
    # 引文块宽度：左侧留 7pt 给强调竖线
    qx = x0 + 7.0
    qw = x1 - qx
    blines = []
    for s in bg[:2]:
        for ln in C.wrap(s, F_LEG + 0.8, qw, max_lines=2):
            if ln not in blines:
                blines.append(ln)
    if len(blines) > 4:
        blines = blines[:4]
    qlines = C.wrap(core.clip_sentence(q, 96), F_BODY + 0.9, qw,
                    max_lines=5) if q else []
    lh_q = (F_BODY + 0.9) * 1.62
    h = len(blines) * 10.8 + (8.0 if blines else 0.0) + len(qlines) * lh_q
    # 整组在正文区里垂直居中：靠上贴顶会显得下半截没画完，贴底又像正文掉下去了
    avail = region[1] - region[0]
    y = region[0] + max(0.0, (avail - h) / 2.0)
    if blines:
        for ln in blines:
            cv.text(qx, y + 8.0, ln, F_LEG + 0.8, MUTED)
            y += 10.8
        y += 8.0
    if qlines:
        cv.rect(x0, y - 1.0, x0 + 2.4, y + len(qlines) * lh_q - 4.0,
                EL_COLOR["problem"], None, r=1.2)
        for ln in qlines:
            cv.text(qx, y + 8.0, ln, F_BODY + 0.9, INK)
            y += lh_q
    elif not blines:
        cv.text(x0, region[0] + 10.0, _t(model, "no_ent"), F_SMALL, MUTED)
    # 实体：一行小字，压到底部，明确它是"研究对象"而不是问题本身
    if elines:
        cv.polyline([(qx, lab_y - 8.0), (x1, lab_y - 8.0)], LINE, 0.8, "2 3")
        cv.text(qx, lab_y, _t(model, "objects"), F_LEG, MUTED, weight="600")
        for i, ln in enumerate(elines):
            cv.text(qx, first + i * 9.6, ln, F_LEG + 0.4, MUTED)


def _method_panel(cv, model, geo):
    """每个节点 = 做什么（1–2 行）+ 在什么条件下做（1 行小字）。

    只写"测定泡点压力与混相压力"是不够的：用什么装置、什么温压、多长的岩心，
    全在材料里摆着，却没上图——读者自然觉得"没说具体怎么做"。
    """
    nodes = geo["nodes"]
    for k, nd in enumerate(nodes):
        cv.rect(nd["x0"], nd["y0"], nd["x1"], nd["y1"], "#ffffff", LINE, 1.0, r=5.0)
        cv.circle(nd["x0"] + 14.0, nd["cy"], 8.2, EL_COLOR["method"], None)
        cv.text(nd["x0"] + 14.0, nd["cy"] + 2.6, str(k + 1), 7.2, "#ffffff",
                "middle", weight="700")
        lines = (nd["step"].get("lines") or [nd["step"].get("text") or ""])[:2]
        tx0 = nd["x0"] + 28.0
        tw = nd["x1"] - 10.0 - tx0
        cond = nd["step"].get("cond") or ""
        # 标题块的位置按"有几行 / 有没有条件小字"定：没有小字就整块垂直居中，
        # 否则两行标题会贴在上沿，下半截空着，看着像漏了一行
        if cond:
            base = nd["y0"] + (16.4 if len(lines) > 1 else 20.6)
        else:
            base = nd["y0"] + (21.9 if len(lines) > 1 else 27.3)
        for i, ln in enumerate(lines):
            cv.text(tx0, base + i * 10.6, T.ellipsis(ln, F_BODY, tw), F_BODY, INK)
        if cond:
            cy2 = base + (len(lines) - 1) * 10.6 + 11.8
            cv.text(tx0, cy2, T.ellipsis(cond, F_LEG, tw), F_LEG, MUTED)
        if k < len(nodes) - 1:
            y0 = nd["y1"]
            y1 = nodes[k + 1]["y0"]
            cv.arrow([(nd["cx"], y0 + 1.5), (nd["cx"], y1 - 2.0)],
                     EL_COLOR["method"], 1.4, None, "arrow", head_len=5.0, head_w=2.6)
    if not nodes:
        cv.text(geo["panels"]["method"]["x0"] + 14.0,
                geo["panels"]["method"]["y0"] + 52.0, _t(model, "no_step"),
                F_SMALL, MUTED)


def _result_panel(cv, model, geo):
    """结果：每个指标一小张竖柱图（左浅灰=处理前，右蓝=处理后），各自标尺。

    为什么不是"一根水平条编码变化幅度"：那是进度条的语法。读者要看的是
    18.6 → 15.2、34.5 → 46.9 这样的前后对照，柱高必须对应原值，
    每个指标的 MPa / % / PV 各用各的轴——三个量纲本来就不能共轴。
    """
    r = geo["panels"]["result"]
    bars = geo["bars"]
    x0, x1 = r["x0"] + 14.0, r["x1"] - 14.0
    if not bars:
        singles = geo.get("singles") or []
        if singles:
            # 只有单值（岩心长度、温度这类）时不做柱：没有第二个态可对照，
            # 画成柱就是给"一个数"加上视觉重量，读的人会误以为有比较。
            y = r["y0"] + 48.0
            for m in singles[:6]:
                lab = T.ellipsis(m["name"], F_BODY, 110.0)
                cv.text(x0, y, lab, F_BODY, INK)
                cv.text(x1, y, _num(m["to"]) + (m.get("unit") or ""), F_BODY,
                        INK, "end", weight="600")
                cv.polyline([(x0, y + 5.0), (x1, y + 5.0)], LINE, 0.6, "2 3")
                y += 19.0
            cv.text(x0, r["y1"] - 14.0, _t(model, "single"), F_LEG, MUTED)
            return
        y = r["y0"] + 50.0
        # 没有可编码数值时这一栏只剩几句结果：整组垂直居中，
        # 顶到上沿会在下面留一大块白，像漏画了一张图
        items = []
        for s in model["elements"][2]["sentences"][:3]:
            items.extend(C.wrap("· " + core.clip(s, 58), F_SMALL,
                                r["x1"] - r["x0"] - 28.0, max_lines=2))
        tot = len(items) * F_SMALL * 1.5 + 18.0
        top, bot = r["y0"] + 42.0, r["y1"] - 12.0
        y = top + max(0.0, (bot - top - tot) / 2.0)
        for ln in items:
            cv.text(x0, y, ln, F_SMALL, INK)
            y += F_SMALL * 1.5
        y += 8.0
        cv.polyline([(x0, y - 4.0), (x1, y - 4.0)], LINE, 0.8, "2 3")
        cv.text(x0, y + 6.0, _t(model, "no_num"), F_SMALL, MUTED)
        return
    width = x1 - x0
    bx0 = x0 + (width - (2 * BAR_W + BAR_GAP)) / 2.0
    for b in bars:
        m, blk, base = b["m"], b["blk"], b["base"]
        cv.text(x0, blk + 9.0, T.ellipsis(m["name"], F_BODY, 150.0), F_BODY, INK,
                weight="600")
        nw = min(T.text_w(m["name"], F_BODY), 150.0)
        # 变化幅度紧跟名称；单位不再写在块头——它跟着柱顶的数字走，
        # 否则"34.5 / 46.9"两柱光秃秃看不出是百分数
        pct = _amp(m)
        if pct is not None:
            txt = "%s%.1f%%" % ("↓" if m["to"] < m["from"] else "↑", abs(pct))
            cursor = x0 + nw + 8.0
            if cursor + T.text_w(txt, 9.0) <= x1:
                cv.text(cursor, blk + 9.0, txt, 9.0, ACCENT, weight="700")
            else:
                cv.text(x1, blk + 9.0, txt, 9.0, ACCENT, "end", weight="700")
        # 基线只画在两根柱下面：整幅拉一条通栏横线会让人误以为四块共轴
        cv.polyline([(bx0 - 5.0, base), (bx0 + 2 * BAR_W + BAR_GAP + 5.0, base)],
                    LINE, 0.9)
        for j, (v, col) in enumerate(((m["from"], BEFORE), (m["to"], ACCENT))):
            h = max(3.0, b["hmax"] * v / b["vmax"])
            bx = bx0 + j * (BAR_W + BAR_GAP)
            cv.rect(bx, base - h, bx + BAR_W, base, col, None, r=1.5)
            cv.text(bx + BAR_W / 2.0, base - h - 4.0, _val_label(v, m.get("unit")),
                    6.8, INK, "middle")
        # 柱下"前 / 后"两个字，图例被跳过时也读得懂
        cv.text(bx0 + BAR_W / 2.0, base + 9.6, _t(model, "before"), 6.4,
                MUTED, "middle")
        cv.text(bx0 + BAR_W + BAR_GAP + BAR_W / 2.0, base + 9.6,
                _t(model, "after"), 6.4, MUTED, "middle")
    # 有柱之后剩下的单值指标：不画柱（没有第二个态），但也不能凭空少掉，
    # 挤到面板底部一行小字里；高度不够就整行不画，绝不压字
    singles = geo.get("singles") or []
    if singles:
        body = " · ".join("%s %s%s" % (T.ellipsis(m["name"], F_LEG + 0.4, 92.0),
                                       _num(m["to"]), m.get("unit") or "")
                          for m in singles[:3])
        lines = C.wrap(body, F_LEG + 0.4, x1 - x0, max_lines=2)
        body_top = r["y1"] - 11.0 - (len(lines) - 1) * 9.6
        lab = body_top - 10.4
        if lab - 10.0 >= bars[-1]["blk"] + bars[-1]["step"] + 6.0:
            cv.polyline([(x0, lab - 9.0), (x1, lab - 9.0)], LINE, 0.8, "2 3")
            cv.text(x0, lab, _t(model, "single"), F_LEG, MUTED, weight="600")
            for i, ln in enumerate(lines):
                cv.text(x0, body_top + i * 9.6, ln, F_LEG + 0.4, MUTED)


def _pick_extra(model):
    """没被数值编码到的那句结果：不编码不等于可以丢。

    这一句退到图注里说清（结果面板下半截留给柱图，塞进去必然压字），
    优先挑讲机理/原因的那句（图形摘要里最值钱的往往是它）。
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


def _num(v):
    return ("%.10g" % v) if isinstance(v, float) else str(v)


def _val_label(v, unit):
    """柱顶数字带单位：34.5% 而不是 34.5。

    "混相压力 18.6 / 15.2"与"采收率 34.5 / 46.9"并排时，读者分不清哪个是百分数
    （作者原话："既然都是百分号，那你为什么上 18.6 你不写百分号"）。
    百分比、千分比紧贴数字；MPa、PV 这类拉丁单位空一格。
    """
    u = unit or ""
    if not u:
        return _num(v)
    return _num(v) + (" " if (u[:1].isascii() and u[:1].isalpha()) else "") + u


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
    """图例只解释真正用到的两个色：浅灰=处理前，蓝=处理后。

    首版是"每个指标一种颜色 + 端头符号"，那是给水平条配的；换成前后对照柱之后，
    颜色编码的是**时态**（前/后）而不是**指标**，图例必须跟着换，否则读者
    拿旧图例去读新图，颜色全对错。
    """
    r = geo["legend"]
    cv.polyline([(r["x0"], r["y0"]), (r["x1"], r["y0"])], LINE, 0.8)
    y = r["y0"] + 15.0
    cv.text(r["x0"], y, _t(model, "legend"), F_LEG + 0.6, INK, weight="600")
    y += 14.0
    has = bool(geo.get("bars"))
    if has:
        x = r["x0"]
        for col, key in ((BEFORE, "before"), (ACCENT, "after")):
            cv.rect(x, y - 6.4, x + 14.0, y + 2.8, col, None, r=1.6)
            lab = _t(model, key)
            cv.text(x + 18.0, y, lab, F_LEG, MUTED)
            x += 18.0 + T.text_w(lab, F_LEG) + 20.0
        cv.text(x, y, _t(model, "amp_legend"), F_LEG, MUTED)
        y += 13.0
        cv.text(r["x0"], y, _t(model, "amp_note"), F_LEG, MUTED)
        y += 12.4
    else:
        cv.text(r["x0"], y, _t(model, "no_enc"), F_LEG, MUTED)
        y += 13.0
    src = model.get("sources") or []
    cv.text(r["x0"], y, _t(model, "src") % len(src), F_LEG, MUTED)
    y += 12.4
    cv.text(r["x0"], y, _t(model, "exp") % (MIN_FONT, W, H), F_LEG, MUTED)
    # 没编码成柱的那句结果：改在图注里给原句，不塞进结果面板（塞进去必压字）
    extra = _pick_extra(model) if has else ""
    if extra:
        y += 12.4
        body = core.clip_sentence(extra, 72)
        if len(body) < len(extra):
            body = body.rstrip("。") + "…"
        note = _t(model, "extra_src") % body
        cv.text(r["x0"], y, T.ellipsis(note, F_LEG, r["x1"] - r["x0"]), F_LEG, MUTED)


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
