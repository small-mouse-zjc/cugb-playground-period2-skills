#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图稿模型层：从材料里抽出实体、关系、分组、图例，并做可核对的自洽检查。

设计原则（对应题面三条硬指标）：
1. **每个实体与关系都必须带 source**（`文件#T1R3` 这类 locator）。抽不到来源的，
   进 `uncertainties`，不许凭空出现在图上。
2. **关系是有方向的**：促进/抑制/包含/流转/时序/关联，六类。搞错方向比画得丑严重得多，
   所以类型判定宁可保守——判不出就记 `associate` 并在报告里标"待人工确认"。
3. **图例只认模型里真出现的类型**：图例项由模型反推生成，不预先写死，
   这样"图例与数据不一致"这类硬伤在结构上就不可能出现。
"""

import csv
import json
import os
import re

REL_TYPES = {
    # 配色遵循作者定的通行读法：绿=促进（放行），红=阻断（禁止）。
    # 但红绿是最容易在色盲/灰度下失效的一对，所以每条边同时改**颜色 + 头型**：
    # 促进=实心箭头，抑制=平头阻断 ⊣，即使全灰也能靠头型区分。
    "activate": {"zh": "促进/激活", "short": "促进", "color": "#2e7d32", "dash": None, "head": "arrow"},
    "inhibit": {"zh": "抑制/阻断", "short": "抑制", "color": "#c0392b", "dash": None, "head": "tee"},
    "contain": {"zh": "包含/组成", "short": "包含", "color": "#7f8c8d", "dash": "4 3", "head": "diamond"},
    "flow": {"zh": "流转/指向", "short": "流转", "color": "#2c7fb8", "dash": None, "head": "open"},
    "temporal": {"zh": "时序先行", "short": "随后", "color": "#8e44ad", "dash": "6 4", "head": "arrow"},
    "associate": {"zh": "关联（待确认）", "short": "关联?", "color": "#95a5a6", "dash": "2 3", "head": "none"},
}

# 中文/英文关系词 → 类型。顺序即优先级，长词在前，避免"抑制"被"抑"截断。
# 核心词表：只在「句子里出现」就足以判定关系，误判率低。
# 有实体表时只用这一组——表已经给出权威关系，文本侧多抽一条就多一分假边风险。
REL_WORDS_CORE = [
    ("inhibit", ["抑制", "阻断", "下调", "削弱", "拮抗", "负调控", "inhibit", "suppress",
                 "block", "downregulate", "repress", "attenuate"]),
    ("activate", ["促进", "激活", "上调", "增强", "诱导", "正调控", "催化", "activate",
                  "promote", "induce", "enhance", "upregulate", "stimulate"]),
    ("contain", ["包含", "包括", "组成", "分为", "由.*构成", "consist of", "comprise",
                 "include", "composed of"]),
    ("temporal", ["随后", "之后", "先于", "继而", "finally", "followed by", "then"]),
    ("flow", ["进入", "流向", "输送", "传递", "输入", "输出", "flows into", "leads to",
              "converts to", "进入"]),
]

# 扩展词表：覆盖社科「决定/影响」、工程「回流/排入」、化学「生成/转化」等表述。
# 只在**无实体表**（纯正文）时启用。原因很实在：这批词太常用，
# 「高岭石生成」这种实体名本身含"生成"，有表时会把实体名误当中缀，凭空造出假边。
REL_WORDS_EXT = [
    ("inhibit", ["降低", "减少", "制约", "阻碍", "限制", "恶化", "负向影响",
                 "reduce", "decrease", "hinder", "limit", "restrict", "impair",
                 "prevent", "lower", "influence negatively"]),
    ("activate", ["提高", "提升", "改善", "驱动", "决定", "导致", "使得", "正向影响",
                  "improve", "increase", "facilitate", "enable", "shape", "drive",
                  "determine", "lead to", "result in", "contribute to"]),
    ("flow", ["转化", "生成", "产生", "形成", "流经", "返回", "回流", "回用", "排入",
              "converts to", "converted to", "generates", "produces", "forms",
              "passes into", "enters", "returns", "recycled", "discharged", "flows to"]),
    ("temporal", ["首先", "然后", "最后", "在此之前", "before", "after", "prior to",
                  "subsequently", "once"]),
]

REL_WORDS = REL_WORDS_CORE


def rel_words(extended=False):
    """按需拼出关系词表。抑制类永远排在前面，"负向影响"不能被"影响"抢走。"""
    order = ["inhibit", "activate", "contain", "temporal", "flow"]
    pool = {}
    srcs = [REL_WORDS_CORE] + ([REL_WORDS_EXT] if extended else [])
    for src in srcs:
        for rtype, ws in src:
            pool.setdefault(rtype, [])
            for w in ws:
                if w not in pool[rtype]:
                    pool[rtype].append(w)
    return [(t, pool[t]) for t in order if t in pool]

LAST_DROPPED = []

UNIT_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|mg/L|mmol/L|mol/L|μm|um|nm|mm|cm|m|h|min|s|°C|K|MPa|kPa|Pa|mL|L|g|kg|Da|kDa)")


def norm(s):
    return re.sub(r"[ \t\u3000]+", " ", (s or "")).strip()


# ---------------------------------------------------------------- 读取结构化材料

def read_tables(docs):
    """返回 [{file, header, rows:[(locator, cells)], kind}]，用于实体/关系表。"""
    out = []
    for d in docs:
        ext = (d.get("ext") or "").lower()
        path = d.get("path")
        if not path or not os.path.isfile(path):
            continue
        if ext == ".csv":
            try:
                with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
                    rows = list(csv.reader(f))
            except Exception:
                continue
            if len(rows) < 2:
                continue
            header = [norm(c) for c in rows[0]]
            body = []
            for i, r in enumerate(rows[1:], start=2):
                if not any((c or "").strip() for c in r):
                    continue
                body.append(("%s#T1R%d" % (d["rel"], i), [norm(c) for c in r]))
            out.append({"file": d["rel"], "header": header, "rows": body, "kind": "csv"})
        elif ext == ".json":
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    obj = json.load(f)
            except Exception:
                continue
            for key in ("entities", "nodes", "relations", "edges", "links", "legend", "groups"):
                if isinstance(obj, dict) and isinstance(obj.get(key), list):
                    for i, item in enumerate(obj[key]):
                        if isinstance(item, dict):
                            out.append({"file": d["rel"], "header": list(item.keys()),
                                        "rows": [("%s#J%s[%d]" % (d["rel"], key, i),
                                                  [norm(str(v)) for v in item.values()])],
                                        "kind": "json", "array": key})
    return out


def _pick(header, names):
    low = [h.lower() for h in header]
    for n in names:
        for i, h in enumerate(low):
            if h == n:
                return i
    for n in names:
        for i, h in enumerate(low):
            if n in h:
                return i
    return None


def from_tables(tables):
    """把实体表/关系表读成节点与边。识别失败就返回空，交给文本规则兜底。"""
    nodes, edges, groups = [], [], []
    seen = set()
    for t in tables:
        h = t["header"]
        i_src = _pick(h, ["source", "from", "src", "上游", "起点", "主体"])
        i_dst = _pick(h, ["target", "to", "dst", "下游", "终点", "客体"])
        i_rel = _pick(h, ["relation", "type", "关系", "类型", "interaction"])
        i_lab = _pick(h, ["label", "name", "名称", "标签"])
        i_nid = _pick(h, ["id", "编号", "节点"])
        i_grp = _pick(h, ["group", "分组", "类别", "category"])
        if i_src is not None and i_dst is not None:
            for loc, cells in t["rows"]:
                if max(i_src, i_dst) >= len(cells):
                    continue
                s, e = cells[i_src], cells[i_dst]
                if not s or not e:
                    continue
                rt = cells[i_rel] if (i_rel is not None and i_rel < len(cells)) else ""
                edges.append({"from": s, "to": e, "label": rt, "type": None,
                              "source": loc, "file": t["file"]})
        elif i_nid is not None or i_lab is not None:
            for loc, cells in t["rows"]:
                nid = cells[i_nid] if (i_nid is not None and i_nid < len(cells)) else ""
                lab = cells[i_lab] if (i_lab is not None and i_lab < len(cells)) else nid
                if not lab:
                    continue
                key = (lab, loc)
                if key in seen:
                    continue
                seen.add(key)
                grp = cells[i_grp] if (i_grp is not None and i_grp < len(cells)) else ""
                nodes.append({"id": nid or lab, "label": lab, "type": "entity",
                              "group": grp, "source": loc, "file": t["file"]})
                if grp and grp not in [g["label"] for g in groups]:
                    groups.append({"id": "G%d" % (len(groups) + 1), "label": grp,
                                   "source": loc, "file": t["file"]})
    return nodes, edges, groups


# ---------------------------------------------------------------- 文本规则

def split_sentence(text):
    return [s for s in re.split(r"(?<=[。！？;；])|(?<=[.!?])\s+", text or "") if s and s.strip()]


def from_text(blocks, extended=False):
    """从文本块里抽 `A 抑制 B` 这类关系。没抽到不猜，留空。

    `extended=True` 才启用扩展词表（决定/影响/回流/生成…）。只有材料里
    **没有实体表**时才该打开：有表时以表为准，扩展词容易把实体名里的字
    当成关系词，凭空造出假边（例：「高岭石生成」里的"生成"）。
    """
    edges = []
    words_all = rel_words(extended)
    for b in blocks:
        t = b.get("text") or ""
        if len(t) < 6 or len(t) > 300:
            continue
        for sent in split_sentence(t):
            for rtype, words in words_all:
                hit = None
                for w in words:
                    m = re.search(w, sent, re.I)
                    if m:
                        hit = m
                        break
                if not hit:
                    continue
                left = sent[:hit.start()].strip(" ，,、:：()（）")
                right = sent[hit.end():].strip(" ，,、:：。;；()（）")
                # 左右各取最近的一个名词短语（到标点/连词为止）。
                # 英文句子里没有中文标点，必须把 . ; 也算切分点，否则整句被当成实体名。
                lw = re.split(r"[，,、；;：:（）().]", left)[-1].strip()
                rw = re.split(r"[，,、；;：:（）().]", right)[0].strip()
                lw = re.sub(r"^(?:其中|同时|此外|并且|而且|因为|所以|因此)\s*", "", lw)
                rw = re.sub(r"^(?:了|的)\s*", "", rw)
                # 英文冠词/指示代词不是实体的一部分
                art = r"^(?:the|a|an|this|that|these|those|its|their|it|and|then)\s+"
                lw = re.sub(art, "", lw, flags=re.I)
                rw = re.sub(art, "", rw, flags=re.I)
                lw = cut_predicate(lw)   # 主语侧去掉挂在后面的谓语
                rw = cut_predicate(rw) if len(rw) > 12 else rw
                if not lw or not rw or len(lw) > 30 or len(rw) > 30:
                    continue
                edges.append({"from": lw, "to": rw, "label": hit.group(0), "type": rtype,
                              "source": b.get("locator"), "file": b.get("doc")})
                break
    return edges


def merge(nodes, edges, groups):
    """把实体表与文本关系合并。

    分两种模式，判据是**材料里有没有实体表**：
    - 有表（strict）：文本侧抽到的名词短语必须 `align` 到表里的已知实体，
      对不上就**丢掉这条关系**并登记，绝不新建一个"看起来像实体"的垃圾节点——
      图上多一个假实体，比少一条边严重得多；
    - 无表（free）：材料只有正文，节点只能从文本建。此时允许建新点，
      但标签仍要过 `refine_label`，并把来源定位一起带上，否则画出无法核对的图。
    """
    by_label = {}
    for n in nodes:
        by_label.setdefault(n["label"], n)
    known = list(by_label.keys())
    strict = bool(nodes)
    dropped, kept = [], []
    for e in edges:
        raw_f, raw_t = e["from"], e["to"]
        # 表内关系本来就指向同表实体，原文精确匹配优先；refine 只是回退手段。
        # 反过来先 refine 会把 `Ar-Pd(II)-X` 变成 `Ar-Pd-X`，对不上原节点而被误丢。
        f = raw_f if raw_f in by_label else refine_label(raw_f)
        t = raw_t if raw_t in by_label else refine_label(raw_t)
        if strict:
            af = (f if f in by_label else
                  align(f, known) or align(raw_f, known))
            at = (t if t in by_label else
                  align(t, known) or align(raw_t, known))
            if af and at and af != at:
                e["from"], e["to"] = af, at
                kept.append(e)
            else:
                dropped.append("%s→%s" % (e["from"], e["to"]))
        else:
            af = f if f in by_label else (align(f, known) or
                                          _ensure(f, nodes, by_label, known, e))
            at = t if t in by_label else (align(t, known) or
                                          _ensure(t, nodes, by_label, known, e))
            if af and at and af != at:
                e["from"], e["to"] = af, at
                kept.append(e)
            else:
                dropped.append("%s→%s" % (e["from"], e["to"]))
    edges = kept
    for e in edges:
        if not e.get("type"):
            e["type"] = classify_label(e.get("label") or "")
        # 标签若只是把类型键（activate/inhibit…）抄了一遍，换成中文短名，
        # 否则图上会出现 "activate" 这种既非材料原文、又不是人话的边标签。
        lab = (e.get("label") or "").strip()
        if not lab or lab.lower() in REL_TYPES:
            spec = REL_TYPES.get(e["type"], REL_TYPES["associate"])
            e["label"] = spec.get("short") or spec["zh"]
            e["label_derived"] = True
    # 去重（同一 from/to/type 只留一条，保留第一条的来源）
    uniq, seen = [], set()
    for e in edges:
        k = (e["from"], e["to"], e["type"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(e)
    LAST_DROPPED.clear()
    LAST_DROPPED.extend(dropped)
    return nodes, uniq, groups


def _ensure(label, nodes, by_label, known, edge):
    """无实体表时按文本建点；不合格的短语返回 None（宁缺勿滥）。"""
    lab = refine_label(label)
    if not (2 <= len(lab) <= 40) or lab in by_label:
        return None
    if re.fullmatch(r"[\d\s.,%±\-–—/()（）]+", lab):
        return None
    node = {"id": "N%d" % (len(nodes) + 1), "label": lab, "type": "entity",
            "group": "", "source": edge.get("source"), "file": edge.get("file")}
    nodes.append(node)
    by_label[lab] = node
    known.append(lab)
    return lab


def _type_aliases():
    """把图例里的中文名反向映射回类型键。

    `流转` 这类词是六类双编码里的一等公民，但它不在抽取词表中（词表是给
    自由文本用的）。若不反查别名，材料里写 `流转` 会被判成 associate，
    图上就画成灰色"关联（待确认）"——等于把已确定的关系说成不确定。
    """
    out = {}
    for key, spec in REL_TYPES.items():
        for name in (spec.get("zh") or "", spec.get("short") or ""):
            for part in re.split(r"[/（(、]", name):
                p = part.strip(" ）)")
                if p:
                    out.setdefault(p, key)
    return out


TYPE_ALIASES = _type_aliases()


def classify_label(label):
    lab = (label or "").strip()
    if not lab:
        return "associate"
    if lab in TYPE_ALIASES:
        return TYPE_ALIASES[lab]
    for rtype, words in REL_WORDS:
        for w in words:
            if re.search(w, lab, re.I):
                return rtype
    return "associate"


def build_model(nodes, edges, groups, figure_id="fig01", title=""):
    ids = {}
    for i, n in enumerate(nodes, 1):
        n.setdefault("id", "N%d" % i)
        ids[n["label"]] = n["id"]
    for e in edges:
        e["src"] = ids.get(e["from"], e["from"])
        e["dst"] = ids.get(e["to"], e["to"])
    legend = []
    used_set = {e["type"] for e in edges}
    # 图例顺序固定按语义强弱排（促进→抑制→包含→流转→时序→待确认），
    # 不按字典序——字典序会把"抑制"排到"流转"后面，读起来没有逻辑。
    order = ["activate", "inhibit", "contain", "flow", "temporal", "associate"]
    used = [t for t in order if t in used_set] + sorted(used_set - set(order))
    for t in used:
        spec = REL_TYPES.get(t, REL_TYPES["associate"])
        legend.append({"key": t, "label": spec["zh"], "color": spec["color"],
                       "dash": spec["dash"] or "", "head": spec["head"]})
    return {"figure_id": figure_id, "title": title,
            "nodes": nodes, "edges": edges, "groups": groups, "legend": legend}


# ---------------------------------------------------------------- 自检

def audit(model):
    """返回 (issues, warnings)。issues 会阻断 success，warnings 只登记。"""
    issues, warns = [], []
    ids = {n["id"] for n in model["nodes"]}
    for e in model["edges"]:
        if e["src"] not in ids or e["dst"] not in ids:
            issues.append("关系端点未在节点表中: %s→%s" % (e["src"], e["dst"]))
        if e["src"] == e["dst"]:
            warns.append("自环关系已忽略: %s" % e["src"])
    if not model["nodes"]:
        issues.append("未从材料中识别出任何实体")
    for n in model["nodes"]:
        if not n.get("source"):
            warns.append("实体缺少来源定位: %s" % n["label"])
    for e in model["edges"]:
        if not e.get("source"):
            warns.append("关系缺少来源定位: %s→%s" % (e["from"], e["to"]))
    used = {e["type"] for e in model["edges"]}
    miss = used - {l["key"] for l in model["legend"]}
    if miss:
        issues.append("图例缺少关系类型: %s" % ",".join(sorted(miss)))
    extra = {l["key"] for l in model["legend"]} - used
    if extra:
        issues.append("图例含未使用类型: %s" % ",".join(sorted(extra)))
    return issues, warns


def traceability(model):
    items = [("node", n.get("source")) for n in model["nodes"]] + \
            [("edge", e.get("source")) for e in model["edges"]]
    if not items:
        return 0.0
    ok = sum(1 for _k, s in items if s)
    return ok / float(len(items))

# ---------------------------------------------------------------- 标签清理与对齐

TRIM_HEAD = re.compile(r"^(?:其中|同时|此外|并且|而且|因为|所以|因此|从而|进而|因而|这|该|其|若|当|但|而)\s*")
TRIM_TAIL = re.compile(
    r"(?:同样|也|仍|均|都|可|会|能|进一步|明显|显著|大幅|持续|开始|逐渐|已经|一般|通常|"
    r"在[^，。；]{0,12}?条件下?|在[^，。；]{0,12}?下|的)$")

# 只收"强谓语"动词：它们在实体名里几乎不出现，可以作为名词短语的右边界。
# 刻意不收 沉淀/溶解/溶蚀/上升/下降 —— 这些大量出现在实体名本身（长石溶蚀、次生石英沉淀），
# 一收就会把实体名砍成半个词。
PRED_CUT = re.compile(
    r"(?:堵塞|阻塞|占据|充填|封堵|导致|引起|使得|造成|抑制|促进|降低|提高|增加|减少|削弱|增强)")


def cut_predicate(s):
    """把「高岭石沉淀堵塞孔隙喉道」切成「高岭石沉淀」。

    只在前面至少留 2 个字时才切（避免把「导致」这类句首词前面的空串当实体）。
    """
    m = PRED_CUT.search(s or "")
    if m and m.start() >= 2:
        return s[:m.start()].strip(" 的，,、:：")
    return s


def refine_label(s):
    """去掉前后副词/状语残渣，保留名词性短语。

    括号不能一律删：化学式与价态就写在括号里——`Pd(0)` 与 `Pd(II)` 是两个
    不同物种，`-B(OH)3` 删成 `-B3` 更是把分子结构改错了。所以只有"看起来
    像注释"的括号（内含空格或中文）才删，`(0)` `(II)` `(OH)` `(III)` 一律保留。
    """
    t = norm(s)
    t = re.sub(r"[（(][^）)]*[\s\u4e00-\u9fff][^）)]*[）)]", "", t).strip()
    for _ in range(3):
        t2 = TRIM_HEAD.sub("", t)
        t2 = TRIM_TAIL.sub("", t2).strip(" ，,、:：")
        if t2 == t:
            break
        t = t2
    return t


def align(label, known, cutoff=0.88):
    """把自由文本里的名词短语对齐到已知实体；对不上返回 None。

    cutoff 卡得紧（0.88）是有意的：0.6 会把「孔隙度上升」和「渗透率上升」判成同一个
    （相似度正好 0.6），那是最坏的一种错——两个不同实体被合并成一个。
    模糊匹配只是兜底，主路径靠"包含关系"。
    """
    import difflib
    if label in known:
        return label
    # 包含关系：取最长的被包含者
    cands = [k for k in known if (k in label or label in k) and len(k) >= 2]
    if cands:
        return max(cands, key=len)
    best, score = None, 0.0
    for k in known:
        r = difflib.SequenceMatcher(None, label, k).ratio()
        if r > score:
            best, score = k, r
    return best if score >= cutoff else None
