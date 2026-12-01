#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通路模型层：把材料变成"实体 + 有类型的边 + 数据编码 + 图例"。

三条硬规则（对应题面"画得像却不对"的四种翻车）：
1. **边必须有类型**：激活 / 抑制 / 结合 / 磷酸化 / 泛素化 / 转运 / 转录表达 / 间接，
   每类都同时改**颜色 + 端点 + 线型**，不允许"所有边都是一根箭头"。
   判不出的记 `indirect` 并在报告里标"待确认"，不硬猜成激活。
2. **方向以材料写法为准**：主动句 A→B；被动句"B 被 A 磷酸化"要翻过来。
   翻不翻得对，直接决定通路上下游会不会颠倒。
3. **图例由模型反推**：只列图里真用到的类型、真用到的编码，多一项少一项都算不合格。
"""

import csv
import json
import os
import re

import naming

# 边的视觉语法：颜色 + 端点 + 线型 + 是否带小徽章（P / Ub）
REL_TYPES = {
    "activate":     {"zh": "激活", "en": "activation", "color": "#1b7f3b",
                     "dash": None, "head": "arrow", "badge": ""},
    "inhibit":      {"zh": "抑制", "en": "inhibition", "color": "#b3261e",
                     "dash": None, "head": "tee", "badge": ""},
    "phosphorylate": {"zh": "磷酸化", "en": "phosphorylation", "color": "#d97800",
                      "dash": None, "head": "arrow", "badge": "P"},
    "ubiquitinate": {"zh": "泛素化", "en": "ubiquitination", "color": "#7b3fa0",
                     "dash": None, "head": "arrow", "badge": "Ub"},
    "bind":         {"zh": "结合/成复合物", "en": "binding", "color": "#3d6b8e",
                     "dash": None, "head": "none", "badge": ""},
    "translocate":  {"zh": "转运/转位", "en": "translocation", "color": "#0f7b8a",
                     "dash": "5 3", "head": "double", "badge": ""},
    "express":      {"zh": "转录表达", "en": "transcriptional regulation", "color": "#2b4c9b",
                     "dash": None, "head": "arrow", "badge": "T"},
    "indirect":     {"zh": "间接（待确认）", "en": "indirect", "color": "#8a8f98",
                     "dash": "2 3", "head": "arrow", "badge": ""},
}

# 长词在前，避免"抑制"吃掉"抑制性磷酸化"这类更具体的词
REL_WORDS = [
    ("phosphorylate", ["磷酸化", "去磷酸化", "phosphorylat", "phospho-"]),
    ("ubiquitinate", ["泛素化", "去泛素化", "ubiquitinat", "ubiquitin-"]),
    ("translocate", ["转位", "转运", "入核", "出核", "转移到", "移位",
                     "translocat", "nuclear import", "nuclear export", "transports"]),
    ("inhibit", ["抑制", "阻断", "下调", "负调控", "拮抗", "inhibit", "suppress",
                 "repress", "block", "downregulat", "attenuat"]),
    ("activate", ["激活", "促进", "上调", "诱导", "增强", "正调控", "activate",
                  "promot", "induc", "stimulat", "upregulat", "enhanc"]),
    ("express", ["转录", "表达", "编码", "启动子", "transcrib", "express", "encod"]),
    ("bind", ["结合", "相互作用", "募集", "组成复合物", "形成复合物", "bind",
              "interact", "associat", "recruit", "complex with"]),
    ("indirect", ["间接", "可能", "推测", "或许", "may ", "might", "putative"]),
]

COMPARTMENT_WORDS = [
    ("extracellular", ["细胞外", "胞外", "细胞间隙", "分泌到胞外", "extracellular",
                       "outside", "secreted"]),
    ("membrane", ["细胞膜", "质膜", "膜上", "跨膜", "plasma membrane", "membrane",
                  "transmembrane"]),
    ("nucleus", ["细胞核", "核内", "入核", "核转位", "nucleus", "nuclear"]),
    ("cytosol", ["细胞质", "胞质", "胞浆", "cytoplasm", "cytosol"]),
]

EVIDENCE = {"strong": 2.6, "moderate": 1.45, "weak": 0.9, "": 1.45}
EVIDENCE_ZH = {"strong": "强", "moderate": "中", "weak": "弱", "": "未标注"}

DROPPED = []


def norm(s):
    return re.sub(r"[ \t\u3000]+", " ", (s or "")).strip()


# ---------------------------------------------------------------- 读表

def _header_index(header):
    def pick(names):
        low = [h.lower() for h in header]
        for n in names:
            for i, h in enumerate(low):
                if h == n:
                    return i
        for n in names:
            for i, h in enumerate(low):
                if n and n in h:
                    return i
        return None
    return {
        "name": pick(["name", "label", "名称", "实体", "symbol", "gene"]),
        "id": pick(["id", "acc", "uniprot", "hgnc", "编号"]),
        "kind": pick(["kind", "type", "类别", "类型"]),
        "comp": pick(["compartment", "location", "区室", "定位", "位置"]),
        "species": pick(["species", "物种", "organism"]),
        "syn": pick(["synonym", "alias", "别名", "同义名", "旧名"]),
        "expr": pick(["log2fc", "expr", "expression", "表达量", "差异倍数", "fold"]),
        "src_from": pick(["from", "source", "上游", "起点", "subject", "regulator"]),
        "src_to": pick(["to", "target", "下游", "终点", "object", "target_gene"]),
        "rel": pick(["relation", "interaction", "关系", "类型", "effect"]),
        "ev": pick(["evidence", "confidence", "证据", "强度", "置信度"]),
        "pmid": pick(["pmid", "reference", "文献", "ref"]),
    }


def read_tables(docs):
    out = []
    for d in docs:
        path, ext = d.get("path"), (d.get("ext") or "").lower()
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
            body = [("%s#T1R%d" % (d["rel"], i), [norm(c) for c in r])
                    for i, r in enumerate(rows[1:], 2)
                    if any((c or "").strip() for c in r)]
            out.append({"file": d["rel"], "header": header, "rows": body,
                        "idx": _header_index(header)})
        elif ext == ".json":
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    obj = json.load(f)
            except Exception:
                continue
            for key in ("entities", "nodes", "relations", "edges", "interactions"):
                if isinstance(obj, dict) and isinstance(obj.get(key), list) and obj[key]:
                    items = [x for x in obj[key] if isinstance(x, dict)]
                    if not items:
                        continue
                    header = list(items[0].keys())
                    body = [("%s#J%s[%d]" % (d["rel"], key, i),
                             [norm(str(x.get(h, ""))) for h in header])
                            for i, x in enumerate(items)]
                    out.append({"file": d["rel"], "header": header, "rows": body,
                                "idx": _header_index(header)})
    return out


def _cell(cells, i):
    return cells[i] if (i is not None and i < len(cells)) else ""


def entities_from_tables(tables):
    ents, edges = [], []
    for t in tables:
        ix = t["idx"]
        if ix["src_from"] is not None and ix["src_to"] is not None:
            for loc, cells in t["rows"]:
                s, e = _cell(cells, ix["src_from"]), _cell(cells, ix["src_to"])
                if not s or not e:
                    continue
                edges.append({
                    "from": s, "to": e, "label": _cell(cells, ix["rel"]),
                    "type": None, "evidence": _cell(cells, ix["ev"]).lower(),
                    "pmid": _cell(cells, ix["pmid"]), "source": loc, "file": t["file"],
                    "raw_type": _cell(cells, ix["rel"]),
                })
            continue
        if ix["name"] is None:
            continue
        for loc, cells in t["rows"]:
            lab = _cell(cells, ix["name"])
            if not lab:
                continue
            syn = [x.strip() for x in re.split(r"[;；,，/]", _cell(cells, ix["syn"])) if x.strip()]
            expr = None
            raw = _cell(cells, ix["expr"]).replace("−", "-")
            try:
                expr = float(re.sub(r"[^\d.\-+]", "", raw)) if raw else None
            except Exception:
                expr = None
            ents.append({
                "label": lab, "acc": _cell(cells, ix["id"]),
                "kind_hint": _cell(cells, ix["kind"]),
                "comp_hint": _cell(cells, ix["comp"]),
                "species_hint": _cell(cells, ix["species"]),
                "aliases": syn, "expr": expr, "expr_src": loc if expr is not None else "",
                "source": loc, "file": t["file"],
            })
    return ents, edges


# ---------------------------------------------------------------- 读文本

def sentences(text):
    parts = re.split(r"(?<=[。！？;；])|(?<=[.!?])\s+|\n+", text or "")
    return [s.strip() for s in parts if s and len(s.strip()) >= 6]


def passive(sent):
    return bool(re.search(r"(被|受到|受|由)[^，。；]{0,12}(磷酸化|泛素化|抑制|激活|调控)", sent)) \
        or bool(re.search(r"\b(by|mediated by)\b", sent, re.I))


def relations_from_text(blocks, known_labels):
    """从正文里抽 A 抑制 B 这类关系。抽不到就不猜。"""
    out = []
    for b in blocks:
        t = b.get("text") or ""
        if not t or len(t) > 4000:
            continue
        # 表格行也会被切成 block：`a | b | c` 这种不是句子，别拿去抽关系
        if " | " in t or re.search(r"#T1R\d+$", b.get("locator") or ""):
            continue
        for sent in sentences(t):
            hit_type, hit_m = None, None
            low = sent
            for rtype, words in REL_WORDS:
                for w in words:
                    m = re.search(w, low, re.I)
                    if m:
                        hit_type, hit_m = rtype, m
                        break
                if hit_type:
                    break
            if not hit_type:
                continue
            left = sent[:hit_m.start()].strip(" ，,、:：()（）")
            right = sent[hit_m.end():].strip(" ，,、:：。;；()（）")
            lw = re.split(r"[，,、；;：:（）()]", left)[-1].strip()
            rw = re.split(r"[，,、；;：:（）()]", right)[0].strip()
            lw = re.sub(r"^(?:其中|同时|此外|并且|而且|因此|这些|该)\s*", "", lw)
            rw = re.sub(r"^(?:了|的|其|该)\s*", "", rw)
            # "磷酸化的 SMAD2…" 这种是定语，不是"A 磷酸化 B"：判据是动词在句首/紧跟"的"
            if not lw.strip() or len(lw.strip()) < 2:
                continue
            if re.match(r"^\s*的", sent[hit_m.end():hit_m.end() + 2] or ""):
                continue
            af = match_entity(lw, known_labels)
            at = match_entity(rw, known_labels)

            # "A 与 B 结合"：两个实体都在动词左边，右边是"形成复合物"这种结果描述。
            # 不处理就永远抽不出来，而这是机制段落里最常见的一种写法。
            if hit_type == "bind" and not at:
                m2 = re.match(r"^(.{1,40}?)\s*(?:与|和|及|、)\s*(.{1,40})$", lw)
                if m2:
                    a1 = match_entity(m2.group(1), known_labels)
                    a2 = match_entity(m2.group(2), known_labels)
                    if a1 and a2 and a1 != a2:
                        out.append({"from": a1, "to": a2, "type": "bind",
                                    "label": hit_m.group(0), "source": b.get("locator"),
                                    "file": b.get("doc"), "evidence": ""})
                        continue

            # 被动句：X 被 Y 泛素化 → 施动者在"被"后面，主体在"被"前面。
            # 只看整段 left 会得到"SMAD2 被 SMURF2"这种既不是 A 也不是 B 的串。
            flipped = False
            if passive(sent):
                m3 = re.match(r"^(.{1,40}?)\s*(?:被|受到?|由)\s*(.{1,40})$", lw)
                if m3:
                    tgt = match_entity(m3.group(1), known_labels)
                    agt = match_entity(m3.group(2), known_labels)
                    if tgt and agt and tgt != agt:
                        out.append({"from": agt, "to": tgt, "type": hit_type,
                                    "label": hit_m.group(0), "source": b.get("locator"),
                                    "file": b.get("doc"), "evidence": ""})
                        flipped = True
            if flipped:
                continue

            if not af or not at or af == at:
                out.append({"dropped": "%s -[%s]-> %s" % (lw, hit_type, rw),
                            "source": b.get("locator"),
                            "partial": bool(af or at)})
                continue
            if passive(sent):
                af, at = at, af            # "B 被 A 磷酸化" → A→B
            out.append({"from": af, "to": at, "type": hit_type, "label": hit_m.group(0),
                        "source": b.get("locator"), "file": b.get("doc"), "evidence": ""})
    return out


def match_entity(phrase, known):
    """把文本里的名词短语对齐到已知实体；对不上返回 None（宁缺勿滥）。"""
    p = norm(phrase)
    p = re.sub(r"[（(][^）)]*[）)]", "", p).strip()
    if not p:
        return None
    if p in known:
        return p
    cands = [k for k in known if k and (k in p or p in k)]
    if cands:
        return max(cands, key=len)
    return None


# ---------------------------------------------------------------- 组装模型

def classify(label_raw, hint=""):
    rt = (label_raw or "").lower()
    for rtype, words in REL_WORDS:
        for w in words:
            if w.lower() in rt:
                return rtype
    if not rt:
        return "indirect"
    return "indirect"


def build(docs, blocks=None, task_text="", figure_id="Fig"):
    tables = read_tables(docs)
    ents, edges = entities_from_tables(tables)
    blocks = blocks or [b for d in docs for b in d.get("blocks") or []]
    if not blocks:
        blocks = [{"text": d.get("text") or "", "locator": d.get("rel"),
                   "doc": d.get("rel")} for d in docs]

    # 实体补全：文本里出现、表里没有的实体，只有在"材料确实提到"时才建点
    known = {e["label"] for e in ents}
    for e in ents:
        for a in e.get("aliases") or []:
            known.add(a)
    text_edges = relations_from_text(blocks, known)

    # 没有实体表时，从边端点建基础实体（来源用句子的 locator）
    if not ents:
        for e in text_edges:
            if "from" not in e:
                continue
            for side in ("from", "to"):
                lab = e[side]
                if lab not in known:
                    ents.append({"label": lab, "acc": "", "kind_hint": "", "comp_hint": "",
                                 "species_hint": "", "aliases": [], "expr": None,
                                 "expr_src": "", "source": e.get("source"),
                                 "file": e.get("file")})
                    known.add(lab)

    species = naming.detect_species(task_text + " " + " ".join(
        (d.get("text") or "")[:400] for d in docs)) or "human"

    # —— 实体定性
    out_ents = []
    for i, e in enumerate(ents, 1):
        lab = norm(e["label"])
        hint = e.get("kind_hint") or e.get("comp_hint") or ""
        kind = _kind_from_hint(hint) or naming.kind_of(lab, hint)
        disp, italic = naming.style_of(lab, kind, e.get("species_hint") or species)
        e.update({
            "id": "E%d" % i, "label": lab, "kind": kind, "display": disp,
            "italic": italic, "species": e.get("species_hint") or species,
            "compartment": _comp_of(e.get("comp_hint") or "", lab, kind),
        })
        out_ents.append(e)
    out_ents = naming.merge_synonyms(out_ents)

    # —— 边定性
    out_edges, dropped = [], [x for x in text_edges if "dropped" in x]
    for e in edges + [x for x in text_edges if "dropped" not in x]:
        rt = e.get("type") or classify(e.get("raw_type") or e.get("label") or "")
        ev = (e.get("evidence") or "").strip().lower()
        ev = {"强": "strong", "中": "moderate", "弱": "weak"}.get(ev, ev)
        if ev not in ("strong", "moderate", "weak"):
            ev = ""
        out_edges.append({"from": e["from"], "to": e["to"], "type": rt,
                          "label": (e.get("label") or "").strip(),
                          "evidence": ev, "pmid": e.get("pmid") or "",
                          "source": e.get("source"), "file": e.get("file")})
    out_edges = _dedup(out_edges)
    # 端点名 → 实体 id；同义名要折回主名（图上画的是主名，边必须指向同一个点）
    alias2id, alias2lab = {}, {}
    for e in out_ents:
        alias2id[e["label"]] = e["id"]
        alias2lab[e["label"]] = e["label"]
        for a in e.get("aliases") or []:
            alias2id.setdefault(a, e["id"])
            alias2lab.setdefault(a, e["label"])
    kept = []
    for e in out_edges:
        sid = alias2id.get(e["from"]) or alias2id.get(match_entity(e["from"], alias2id))
        did = alias2id.get(e["to"]) or alias2id.get(match_entity(e["to"], alias2id))
        if not sid or not did:
            dropped.append({"dropped": "%s -[%s]-> %s（端点不在实体表）"
                                       % (e["from"], e["type"], e["to"]),
                            "source": e.get("source")})
            continue
        e["src"], e["dst"] = sid, did
        kept.append(e)
    return out_ents, kept, dropped, species


def _kind_from_hint(hint):
    h = (hint or "").lower()
    for k, words in (("gene", ["gene", "基因"]), ("protein", ["protein", "蛋白"]),
                     ("complex", ["complex", "复合物"]),
                     ("receptor", ["receptor", "受体"]),
                     ("tf", ["tf", "转录因子", "transcription"]),
                     ("ligand", ["ligand", "配体"]),
                     ("phenotype", ["phenotype", "表型"]),
                     ("celltype", ["cell type", "细胞类型", "celltype"])):
        if any(w in h for w in words):
            return k
    return ""


def _comp_of(hint, label, kind):
    h = (hint or "").lower()
    for comp, words in COMPARTMENT_WORDS:
        for w in words:
            if w.lower() in h:
                return comp
    if kind == "receptor":
        return "membrane"
    if kind == "gene":
        return "nucleus"
    if kind == "celltype" or kind == "phenotype":
        return "extracellular"
    return "cytosol"


def _dedup(edges):
    out, seen = [], set()
    for e in edges:
        k = (e["from"], e["to"], e["type"])
        if k in seen:
            continue
        seen.add(k)
        out.append(e)
    return out


# ---------------------------------------------------------------- 图例与编码

def build_legend(entities, edges, encoding):
    order = ["activate", "inhibit", "phosphorylate", "ubiquitinate", "bind",
             "translocate", "express", "indirect"]
    used = {e["type"] for e in edges}
    rel = []
    for t in [x for x in order if x in used] + sorted(used - set(order)):
        spec = REL_TYPES[t]
        evs = [e["evidence"] for e in edges if e["type"] == t]
        rel.append({"key": t, "label": spec["zh"], "color": spec["color"],
                    "dash": spec["dash"] or "", "head": spec["head"],
                    "badge": spec["badge"],
                    "width": EVIDENCE[max(evs, key=lambda x: EVIDENCE.get(x, 1.6))]})
    fills = []
    if encoding.get("expr"):
        fills = [{"kind": "expr", "label": encoding["expr_label"] or "表达量 log2FC",
                  "stops": encoding["stops"], "note": encoding.get("expr_note") or ""}]
    widths = []
    evs_used = sorted({e["evidence"] or "" for e in edges})
    if len([x for x in evs_used if x]) >= 2 or (evs_used and evs_used != [""]):
        for ev in ("strong", "moderate", "weak"):
            if ev in evs_used:
                widths.append({"key": ev, "label": "证据 " + EVIDENCE_ZH[ev],
                               "width": EVIDENCE[ev]})
    kinds = []
    for k in ("gene", "protein", "complex", "receptor", "tf", "phenotype", "drug"):
        if any(e["kind"] == k for e in entities):
            kinds.append({"key": k, "label": naming.KINDS[k]["zh"],
                          "shape": naming.KINDS[k]["shape"],
                          "italic": naming.KINDS[k]["italic"]})
    return {"relations": rel, "fills": fills, "widths": widths, "kinds": kinds}


def encoding_of(entities):
    vals = [e["expr"] for e in entities if e.get("expr") is not None]
    if not vals:
        return {}
    lo, hi = min(vals + [0.0]), max(vals + [0.0])
    if hi - lo < 1e-9:
        hi = lo + 1.0
    return {"expr": True, "expr_min": lo, "expr_max": hi,
            "expr_label": "表达量 log2FC",
            "stops": ["#2166ac", "#f7f7f7", "#b2182b"],
            "expr_note": "蓝=下调，白=无变化，红=上调（发散色阶，以 0 为中点）"}


def audit(model):
    issues, warns = [], []
    ids = {e["id"] for e in model["entities"]}
    if not model["entities"]:
        issues.append("未从材料中识别出任何实体")
    for e in model["edges"]:
        if e["src"] not in ids or e["dst"] not in ids:
            issues.append("边端点不在实体表: %s→%s" % (e["from"], e["to"]))
        if e["src"] == e["dst"]:
            warns.append("自环已忽略: %s" % e["from"])
    used = {e["type"] for e in model["edges"]}
    leg = {x["key"] for x in model["legend"]["relations"]}
    if used - leg:
        issues.append("图例缺类型: %s" % ",".join(sorted(used - leg)))
    if leg - used:
        issues.append("图例多类型（图上没用到）: %s" % ",".join(sorted(leg - used)))
    return issues, warns


def traceability(model):
    items = [(e.get("sources") or ([e["source"]] if e.get("source") else []))
             for e in model["entities"]]
    items += [[x["source"]] if x.get("source") else [] for x in model["edges"]]
    if not items:
        return 0.0
    return sum(1 for s in items if s) / float(len(items))
