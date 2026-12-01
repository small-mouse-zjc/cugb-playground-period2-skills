#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""材料 → 结构化中间表示（IR）。

这一层只做一件事：把"人写的材料"变成"图能用的结构"——
部件、管路、步骤、阶段，各自带**来源定位**。凡是材料没写的，一律留空，
并记进 uncertainties，绝不替作者补一个"看起来合理"的连接。

三条自守规则（对应题面里最常翻车的地方）：
1. 部件名称照材料原文，不规范化成"专业叫法"；只做同义名合并，且合并要登记。
2. 管路方向只按材料写明的方向；写了"A 进入 B"就是 A→B，不因为"图上好看"反着画。
3. 步骤编号只按材料给的编号；材料没编号就按行序编号，并在修订记录里说明。
"""

import re

import core

# ---------------------------------------------------------------- 词表

# 部件类型 → 图元。长词在前，先匹配到的赢。
KINDS = [
    ("chromatograph", ["气相色谱", "色谱", "质谱", "分析仪", "gc-ms", "gcms", "gc",
                       "chromatograph", "spectrometer", "analyzer"]),
    ("separator", ["气液分离器", "气液分离", "分离器", "分离罐", "分离瓶", "separator",
                   "knockout"]),
    ("valve", ["回压阀", "背压阀", "减压阀", "针阀", "单向阀", "球阀", "阀", "valve",
               "regulator"]),
    ("pump", ["增压泵", "计量泵", "柱塞泵", "平流泵", "蠕动泵", "真空泵", "泵", "pump"]),
    ("oven", ["恒温箱", "烘箱", "加热炉", "水浴", "恒温槽", "oven", "furnace", "bath"]),
    ("cylinder", ["气瓶", "钢瓶", "储气", "中间容器", "储罐", "罐", "瓶", "cylinder",
                  "tank", "reservoir"]),
    ("sensor", ["压力表", "压力传感器", "温度传感器", "热电偶", "变送器", "传感器",
                "sensor", "transducer", "gauge"]),
    # "取样/采样/收集/出口"是动作和方位，不是设备——留着它们会把
    # 路线表里的"阶段一 取样"认成一个部件。只收带名词后缀的。
    ("collector", ["取样器", "采样器", "收集瓶", "收集罐", "废液瓶", "取样阀",
                   "collector", "sampling"]),
    ("computer", ["计算机", "电脑", "工作站", "数据采集", "采集卡", "computer", "daq"]),
    ("filter", ["过滤器", "过滤罐", "干燥器", "filter", "drier"]),
    # "视窗"曾经列在这里，于是"观察视窗内是否出现混相"被认成一个叫"观察视窗"的部件，
    # 图上多出一张孤零零的卡片。视窗是釜的构造特征，不是独立单元。
    ("vessel", ["可视化釜", "高压釜", "反应釜", "反应器", "岩心夹持器", "夹持器",
                "容器", "釜", "vessel", "reactor", "cell", "core holder"]),
]

# 介质 → 线色 + 线型（线型同时编码，不只靠颜色）
MEDIA = [
    ("signal", ["信号", "数据", "电信号", "采集", "通讯", "signal", "data", "control"],
     "#5b6b7c", "1.5 3"),
    ("gas", ["co2", "co₂", "二氧化碳", "气", "甲烷", "ch4", "n2", "氮气", "蒸汽", "气相",
             "gas", "vapor"], "#0f7b8a", "6 3"),
    ("liquid", ["水", "盐水", "卤水", "油", "原油", "液相", "溶液", "驱替液", "brine",
                "water", "oil", "liquid"], "#2b6cb0", None),
    ("mix", ["气液", "混相", "两相", "混合", "mixture", "two-phase"], "#7b3fa0", "6 3"),
]

UNIT_COLS = ["部件号", "编号", "id", "位号", "tag", "unit", "序号"]
NAME_COLS = ["名称", "部件", "设备", "name", "component", "device"]
KIND_COLS = ["类型", "类别", "kind", "type", "category"]
QTY_COLS = ["数量", "台数", "qty", "count"]
SPEC_COLS = ["规格", "参数", "材质", "型号", "spec", "model", "note", "备注"]
GROUP_COLS = ["分组", "回路", "系统", "group", "loop", "circuit", "path"]

FROM_COLS = ["起点", "上游", "从", "from", "source", "out"]
TO_COLS = ["终点", "下游", "到", "to", "target", "sink", "in"]
MED_COLS = ["介质", "物料", "流体", "medium", "media", "fluid", "material"]
DIR_COLS = ["方向", "流向", "direction", "flow"]


def _norm(s):
    return core.norm_ws(str(s or "")).strip()


def _pick(row, names, avoid=()):
    """按表头关键词取列值。avoid 用来挡住"部件号"被当成"名称"。"""
    for k in row:
        kk = _norm(k).lower()
        if any(a in kk for a in avoid):
            continue
        for n in names:
            if n.lower() in kk:
                return _norm(row[k])
    return ""


def kind_of(name, hint=""):
    t = (_norm(name) + " " + _norm(hint)).lower()
    for kind, words in KINDS:
        for w in words:
            if w in t:
                return kind
    return "vessel"


def medium_of(text):
    t = (_norm(text) or "").lower()
    for med, words, color, dash in MEDIA:
        for w in words:
            if w in t:
                return med, color, dash
    return "liquid", "#2b6cb0", None


# ---------------------------------------------------------------- 表格类材料

def _rows_of(doc_blocks):
    """把材料里的表格块整理成 [(header, rows, locator_prefix)]。"""
    out = []
    for d in doc_blocks:
        for i, b in enumerate(d.get("blocks") or [], 1):
            rows = b.get("rows") or []
            if b.get("kind") != "table" and not rows:
                continue
            if len(rows) < 2:
                continue
            out.append((rows[0], rows[1:], "%s#T%d" % (d["rel"], i)))
    return out


def units_from_tables(tables):
    units, used = [], []
    for header, rows, loc in tables:
        cols = [_norm(h) for h in header]
        if not any(any(n.lower() in c.lower() for n in NAME_COLS) for c in cols):
            continue
        has_pipe = any(any(n.lower() in c.lower() for n in FROM_COLS) for c in cols) and \
                   any(any(n.lower() in c.lower() for n in TO_COLS) for c in cols)
        if has_pipe and not any(any(n.lower() in c.lower() for n in UNIT_COLS) for c in cols):
            continue
        for j, r in enumerate(rows, 1):
            row = dict(zip(cols, r))
            # 名称列要排除"部件号/编号"：两个表头都含"部件"，取错就是整列错位。
            name = _pick(row, NAME_COLS, avoid=("号", "id", "tag", "编号"))
            if not name or len(name) > 40:
                continue
            uid = _pick(row, UNIT_COLS) or ("B%d" % (len(units) + 1))
            hint = _pick(row, KIND_COLS)
            spec = _pick(row, SPEC_COLS)
            grp = _pick(row, GROUP_COLS)
            try:
                qty = int(float(re.sub(r"[^\d.]", "", _pick(row, QTY_COLS)) or 1))
            except Exception:
                qty = 1
            units.append({"id": uid, "name": name, "kind": kind_of(name, hint),
                          "spec": spec, "group": grp, "qty": max(1, qty),
                          "src": "%sR%d" % (loc, j)})
        if units:
            used.append(loc)
    return units


def pipes_from_tables(tables, units):
    by_name = {}
    for u in units:
        by_name[_key(u["name"])] = u["id"]
        by_name[_key(u["id"])] = u["id"]
    pipes = []
    for header, rows, loc in tables:
        cols = [_norm(h) for h in header]
        if not (any(any(n.lower() in c.lower() for n in FROM_COLS) for c in cols) and
                any(any(n.lower() in c.lower() for n in TO_COLS) for c in cols)):
            continue
        for j, r in enumerate(rows, 1):
            row = dict(zip(cols, r))
            a, b = _pick(row, FROM_COLS), _pick(row, TO_COLS)
            a, b = _match_unit(a, by_name), _match_unit(b, by_name)
            if not a or not b or a == b:
                continue
            med_txt = _pick(row, MED_COLS)
            med, color, dash = medium_of(med_txt)
            d = _pick(row, DIR_COLS)
            pipes.append({"from": a, "to": b, "medium": med, "color": color, "dash": dash,
                          "dir": "forward", "label": med_txt, "reversed": "反" in d,
                          "src": "%sR%d" % (loc, j)})
    return pipes


def _key(s):
    return re.sub(r"[\s\-_/（）()·、,，.。]", "", _norm(s)).lower()


def _match_unit(text, by_name):
    k = _key(text)
    if not k:
        return None
    if k in by_name:
        return by_name[k]
    # 允许"A（缓冲罐）"这种带注释的写法
    for name, uid in by_name.items():
        if len(name) >= 2 and (name in k or k in name):
            return uid
    return None


# ---------------------------------------------------------------- 叙述类材料

STEP_HEAD = re.compile(r"^\s*(?:步骤\s*)?(?:[（(]\s*(\d{1,2})\s*[)）]|(\d{1,2})\s*[.、)）]|"
                       r"[Ss](\d{1,2})\b|第\s*(\d{1,2})\s*步|([①②③④⑤⑥⑦⑧⑨⑩]))\s*[:：]?\s*(.*)$")
ROUTE_HEAD = re.compile(r"^\s*(?:阶段\s*([一二三四五六七八九十\d]+)|第\s*([一二三四五六七八九十\d]+)\s*阶段|"
                        r"[Pp]hase\s*(\d+)|[Pp](\d{1,2})\b)\s*[:：.、]?\s*(.*)$")
LOOP_HINT = ["返回", "回到", "重复", "直至", "直到", "循环", "若不", "否则返回", "repeat", "until"]
PARA_HINT = ["同时", "并行", "与此同时", "并行进行", "并列", "in parallel", "meanwhile"]
END_HINT = ["结束", "终止", "完成", "停机", "结束实验", "end", "terminate"]
FIELD_KEYS = [("goal", ["目标", "目的", "goal", "objective"]),
              ("methods", ["方法", "手段", "内容", "研究内容", "method", "work"]),
              ("inputs", ["输入", "输入条件", "input", "依赖输入"]),
              ("outputs", ["输出", "产出", "output", "deliverable"]),
              ("milestone", ["里程碑", "节点", "milestone", "checkpoint"]),
              ("condition", ["条件", "要求", "condition"])]


def _cn_num(s):
    tab = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s in tab:
        return tab[s]
    return None


def _circled(ch):
    order = "①②③④⑤⑥⑦⑧⑨⑩"
    return order.index(ch) + 1 if ch in order else None


def steps_from_blocks(blocks, max_steps=24):
    """编号步骤：主序列 + 并行支路 + 循环回流 + 终止条件。"""
    steps = []
    for b in blocks:
        t = _norm(b["text"])
        if not t or len(t) > 90:
            continue
        m = STEP_HEAD.match(t)
        if m:
            num = _cn_num(m.group(1) or m.group(2) or m.group(3) or m.group(4)) or \
                _circled(m.group(5) or "")
            body = _norm(m.group(6))
            if not body:
                continue
            title, detail = body, ""
            m2 = re.match(r"^(.{2,16}?)\s*[：:]\s*(.+)$", body)
            if m2:
                title, detail = m2.group(1), m2.group(2)
            else:
                # 没有冒号就用第一个逗号前的短句当标题，否则整句塞进标题栏会溢出框
                m3 = re.match(r"^(.{4,12}?)[，,；;]\s*(.+)$", body)
                if m3:
                    title, detail = m3.group(1), m3.group(2)
            steps.append({"n": num, "title": title, "detail": detail, "text": body,
                          "src": b["locator"], "kind": "op", "branch": "main", "note": ""})
        elif steps and t.startswith(("同时", "并行", "与此同时")):
            steps.append({"n": None, "title": t[:14], "detail": t, "text": t,
                          "src": b["locator"], "kind": "op",
                          "branch": "parallel", "note": ""})
    # 编号缺失就按行序补，并如实记在 note 里
    for i, s in enumerate(steps, 1):
        if not s["n"]:
            s["n"] = i
            s["note"] = "材料未给编号，按行序补"
        # 注意：只有"没有编号、且以'同时/并行'开头"的行才算并行支路。
        # 早先还按关键词把带编号的行也改成并行，结果"同时记录平衡压力"这种
        # 细节句被拎出来变成支路，画到另一列上还压住了别的步骤框。
        if any(h in s["text"] for h in END_HINT):
            s["kind"] = "end"
    steps = steps[:max_steps]
    # 循环：把"返回第 k 步"抽成回边，条件取该句
    loops = []
    for s in steps:
        m = re.search(r"(?:返回|回到)\s*(?:第)?\s*(\d{1,2})\s*步", s["text"])
        if m:
            loops.append({"from": s["n"], "to": int(m.group(1)), "cond": s["text"],
                          "src": s["src"]})
            s["kind"] = "loop"
        elif any(h in s["text"] for h in ("重复", "循环", "until", "直至")) and s["n"] > 1:
            loops.append({"from": s["n"], "to": max(1, s["n"] - 1), "cond": s["text"],
                          "src": s["src"]})
            s["kind"] = "loop"
    return steps, loops


def phases_from_blocks(blocks, max_phases=6):
    """技术路线：阶段 + 目标/方法/输入/输出/里程碑。"""
    phases = []
    cur = None
    for b in blocks:
        t = _norm(b["text"])
        if not t or len(t) > 120:
            continue
        m = ROUTE_HEAD.match(t)
        if m:
            num = _cn_num(m.group(1) or m.group(2) or m.group(3) or m.group(4))
            name = _norm(m.group(5)) or ("阶段 %s" % (num or len(phases) + 1))
            if num is None:
                num = len(phases) + 1
            cur = {"n": num, "name": name, "goal": "", "methods": [], "inputs": [],
                   "outputs": [], "milestone": "", "condition": "", "src": b["locator"]}
            phases.append(cur)
            continue
        if cur is None:
            continue
        hit = False
        for key, words in FIELD_KEYS:
            for w in words:
                mm = re.match(r"^\s*[·\-•*]?\s*%s\s*[:：]\s*(.+)$" % re.escape(w), t, re.I)
                if mm:
                    val = _norm(mm.group(1))
                    if key == "methods":
                        cur["methods"].extend(_split_items(val))
                    elif key == "inputs":
                        cur["inputs"].extend(_split_items(val))
                    elif key == "outputs":
                        cur["outputs"].extend(_split_items(val))
                    else:
                        cur[key] = val
                    hit = True
                    break
            if hit:
                break
        if hit:
            continue
        if t.startswith(("·", "-", "•", "*")) and cur is not None:
            cur["methods"].extend(_split_items(t.lstrip("·-•* ")))
    return phases[:max_phases]


def _split_items(s):
    parts = re.split(r"[、,，;；/]|和|与|及", s)
    return [p.strip() for p in parts if len(p.strip()) >= 1]


# ---------------------------------------------------------------- 叙述抽取（无表格时兜底）

# 单字泛称（"阀""泵""釜"）才需要往前找修饰字；遇到这些字就停，说明前面是动词/介词
PRE_STOP = "，。；、：:（）()　 的经入至与和及或在为是接从对把被进出上下内外后前时由"


def units_from_text(blocks, limit=14):
    """没有装置清单时，从叙述里认部件：只认设备词本身，不把整句拖进来。

    首版是"抓设备词前面 8 个字"，于是"气瓶经增压泵送入高压釜"被拆成
    "气瓶经增压泵""经增压泵送入高压釜"两张卡片——名字是句子片段，图上没法看。
    现在改成：长词优先匹配、互不重叠；只有单字泛称才往前补一两个字。
    """
    seen, units = {}, []
    for b in blocks:
        t = _norm(b["text"])
        hits = []
        for kind, words in KINDS:
            for w in words:
                for m in re.finditer(re.escape(w), t):
                    hits.append((m.start(), m.end(), kind, w))
        hits.sort(key=lambda h: (-(h[1] - h[0]), h[0]))   # 长词优先："增压泵"胜过"泵"
        taken = []
        for s, e, kind, w in hits:
            if any(not (e <= s2 or s >= e2) for s2, e2 in taken):
                continue
            taken.append((s, e))
            name = w
            if len(w) < 2:
                i, pre = s, ""
                while i > 0 and len(pre) < 2 and t[i - 1] not in PRE_STOP \
                        and ord(t[i - 1]) > 0x2E80:
                    pre = t[i - 1] + pre
                    i -= 1
                name = pre + w
            k = _key(name)
            if k in seen or len(name) < 2:
                continue
            seen[k] = 1
            units.append({"id": "B%d" % (len(units) + 1), "name": name,
                          "kind": kind, "spec": "", "group": "", "qty": 1,
                          "src": b["locator"]})
            if len(units) >= limit:
                return units
    return units


def pipes_from_text(blocks, units):
    by_name = {}
    for u in units:
        by_name[_key(u["name"])] = u["id"]
    pipes = []
    for b in blocks:
        t = _norm(b["text"])
        for m in re.finditer(r"([^，。；、]{2,12}?)\s*(?:→|->|进入|流入|通入|送至|进入至)\s*"
                             r"([^，。；、]{2,12})", t):
            a = _match_unit(m.group(1)[-8:], by_name)
            c = _match_unit(m.group(2)[:8], by_name)
            if a and c and a != c:
                med, color, dash = medium_of(t)
                pipes.append({"from": a, "to": c, "medium": med, "color": color, "dash": dash,
                              "dir": "forward", "label": "", "reversed": False,
                              "src": b["locator"]})
    return pipes


# ---------------------------------------------------------------- 汇总

def build(input_dir, docs, blocks, case, task_text):
    """返回 (model, uncertainties, checks_hint)。"""
    unc = []
    tables = _rows_of(docs)
    units = units_from_tables(tables)
    from_table = bool(units)
    if not units:
        units = units_from_text(blocks)
        if units:
            unc.append("材料未提供装置清单表，部件从叙述中识别（%d 个），已逐个标注出处" % len(units))
    pipes = pipes_from_tables(tables, units)
    if not pipes:
        pipes = pipes_from_text(blocks, units)

    # 数量 >1 的部件：图面按"1 个代表件 + ×N"画，不重复画 N 个
    for u in units:
        if u["qty"] > 1:
            u["name"] = "%s ×%d" % (u["name"], u["qty"])

    steps, loops = steps_from_blocks(blocks)
    phases = phases_from_blocks(blocks)

    if not units and not steps and not phases:
        unc.append("材料里没有可识别的部件、步骤或阶段，无法出图")

    # 管路指向了清单里没有的部件 → 只记录，不补画
    ids = {u["id"] for u in units}
    bad = [p for p in pipes if p["from"] not in ids or p["to"] not in ids]
    pipes = [p for p in pipes if p["from"] in ids and p["to"] in ids]
    if bad:
        unc.append("%d 条管路连接的部件不在清单里，已丢弃" % len(bad))

    model = {
        "figure_id": figure_id_of(case, task_text),
        "title": title_of(case, task_text),
        "units": units, "pipes": pipes,
        "steps": steps, "loops": loops, "phases": phases,
        "notes": [], "source_mode": "table" if from_table else "text",
    }
    return model, unc


def figure_id_of(case, task_text):
    for k in ("figure_id", "figureId", "figure"):
        if isinstance(case.get(k), str) and case[k].strip():
            return case[k].strip()
    m = re.search(r"(图|Figure|Fig\.?)\s*([0-9]{1,2})", task_text or "", re.I)
    if m:
        return ("Figure " if m.group(1).lower().startswith("fig") else "图") + m.group(2)
    return "图 1"


def title_of(case, task_text):
    t = _norm(case.get("title") or "")
    if t:
        return t
    head = (_norm(task_text) or "").split("\n")[0]
    head = re.sub(r"^#+\s*", "", head)
    if 2 < len(head) <= 40:
        return head
    return "实验装置与技术路线图"
