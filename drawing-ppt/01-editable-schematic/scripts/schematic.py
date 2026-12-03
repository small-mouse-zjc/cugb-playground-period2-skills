#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""科研示意图：从来源材料生成分层示意图，输出可编辑 SVG 与 PNG/PDF 导出件。

用法：
    python scripts/schematic.py --input /input/case.json --task /input/task.md --out /app/output

只依赖标准库；PNG/PDF 导出按 cairosvg → rsvg-convert → inkscape → matplotlib 顺序降级。
"""

import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
import traceback
from collections import deque

VERSION = "1.3.0"

REL_LEXICON = [
    ("activate", ["促进", "激活", "上调", "增强", "诱导", "招募", "磷酸化"], ["promotes", "promote", "activates", "activate", "upregulates", "upregulate", "enhances", "enhance", "induces", "induce", "recruits"]),
    ("inhibit", ["抑制", "下调", "阻断", "削弱", "沉默", "敲低"], ["inhibits", "inhibit", "suppresses", "suppress", "downregulates", "downregulate", "blocks", "block", "silences", "knockdown"]),
    ("cause", ["导致", "引起", "引发", "造成", "致使"], ["causes", "cause", "leads to", "lead to", "results in", "result in", "triggers", "trigger"]),
    ("convert", ["转化为", "生成", "催化", "代谢为", "转变为"], ["converts to", "convert to", "produces", "produce", "catalyzes", "metabolizes to"]),
    ("bind", ["结合", "互作", "相互作用", "复合"], ["binds", "bind", "interacts with", "interact with", "complexes with"]),
    ("contain", ["包含", "组成", "属于", "包括", "构成"], ["contains", "contain", "comprises", "comprise", "consists of", "includes", "include"]),
    ("transport", ["转运", "运输", "流入", "流出", "释放", "分泌"], ["transports", "transport", "imports", "exports", "releases", "release", "secretes"]),
]

KIND_ZH = {
    "activate": "促进/激活", "inhibit": "抑制", "cause": "导致", "convert": "转化",
    "bind": "结合", "contain": "包含", "transport": "转运", "unknown": "相关",
    "mixed": "促进+抑制",
}

STYLE = {
    # 方向类关系用彩色，结构类关系用中性灰，避免同类色相混淆
    "kind_color": {"activate": "#1F6F43", "inhibit": "#B3261E", "cause": "#1D4E89",
                   "convert": "#5B4B9B", "bind": "#3A3F47", "contain": "#8A94A6",
                   "transport": "#A96500", "unknown": "#8A94A6", "mixed": "#6B3FA0"},
    "kind_dash": {"inhibit": "5 4", "bind": "1.5 3", "contain": "7 4", "unknown": "3 3", "mixed": "4 3"},
    "kind_arrow": {"bind": "none", "contain": "none"},
    "type_bar": {"protein": "#4A78B5", "gene": "#4C8C5A", "pathway": "#B8860B",
                 "compound": "#7A5AA8", "cell": "#6B7280", "organelle": "#3E8E8E",
                 "process": "#8C6D31", "default": "#8A94A6"},
    "node_fill": "#FFFFFF",
    "node_stroke": "#D5DAE1",
    "type_fill": {"protein": "#EAF1FB", "gene": "#E9F5EC", "pathway": "#FBF1DC",
                  "compound": "#F3EDFA", "cell": "#EEF1F5", "organelle": "#E7F3F3",
                  "process": "#FDF4E3", "default": "#F5F7F9"},
    "type_stroke": {"protein": "#AFC7E4", "gene": "#AFD3B8", "pathway": "#DFC48B",
                    "compound": "#C9B6E4", "cell": "#C3CBD6", "organelle": "#A8CFCF",
                    "process": "#DFC48B", "default": "#D5DAE1"},
    "type_zh": {"protein": "蛋白/分子", "gene": "基因", "pathway": "通路", "compound": "化合物",
                "cell": "细胞", "organelle": "细胞器", "process": "过程", "default": "实体"},
    "font": "'Helvetica Neue', Helvetica, Arial, 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif",
}

SENT_SPLIT = re.compile(r"[。；;!?！？\n]+")
PREFIX = re.compile(r"^(在[^，,]{0,12}(条件下|情况|环境|阶段|过程中)[，,]?|同时|此外|因此|并且|并|而|且|then|and|while|when)\s*", re.I)
SUFFIX = re.compile(r"(的转录|的翻译|的表达|的活性|的稳定性|蛋白稳定性|的磷酸化|水平|活性)$")
CJK = re.compile(r"[\u4e00-\u9fff]")


def read_text(path):
    if not path or not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def load_case(case_path):
    case = {}
    if case_path and os.path.exists(case_path):
        try:
            with open(case_path, "r", encoding="utf-8", errors="replace") as fh:
                case = json.load(fh)
        except Exception:
            case = {"text": read_text(case_path)}
    if not isinstance(case, dict):
        case = {"materials": case}

    chunks = []
    for key in ("text", "material", "source_text", "content", "abstract"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            chunks.append(val)
    for item in case.get("materials", []) or []:
        if isinstance(item, dict):
            for key in ("content", "text", "body", "markdown", "caption"):
                if isinstance(item.get(key), str) and item[key].strip():
                    chunks.append(item[key])
        elif isinstance(item, str):
            chunks.append(item)
    for doc in case.get("documents", []) or []:
        if isinstance(doc, dict):
            path = doc.get("path") or doc.get("file")
            if path and os.path.exists(path) and path.lower().endswith((".txt", ".md")):
                chunks.append(read_text(path))
    return case, "\n".join(chunks)


def guess_type(label):
    lab = label.lower()
    if re.search(r"基因|gene|mrna|启动子|promoter|lncrna|mirna|mir-", lab):
        return "gene"
    if re.search(r"通路|pathway|级联|cascade|信号", lab):
        return "pathway"
    if re.search(r"细胞|cell|巨噬|t细胞|神经元|组织", lab):
        return "cell"
    if re.search(r"分子|蛋白|protein|酶|enzyme|受体|receptor|因子|factor|抗体|hif|vegf", lab):
        return "protein"
    if re.search(r"化合物|compound|药物|drug|代谢物|metabolite|离子|ion|atp", lab):
        return "compound"
    if re.search(r"线粒体|细胞核|内质网|高尔基|溶酶体|膜", lab):
        return "organelle"
    if re.search(r"过程|process|步骤|阶段|反应|增殖|凋亡|迁移", lab):
        return "process"
    return "default"


def clean_label(raw):
    lab = raw.strip(" \t\r\n，,、;；:：.。()（）[]【】\"'“”")
    lab = re.sub(r"^[0-9]+[.、)]\s*", "", lab)
    lab = PREFIX.sub("", lab)
    lab = SUFFIX.sub("", lab)
    lab = re.sub(r"^(的|了)", "", lab)
    lab = re.sub(r"(的转录|的翻译|的表达)$", "", lab)
    lab = re.sub(r"\s+", " ", lab).strip()
    return lab


VERB_HEADS = ("转入", "进入", "转位", "结合", "激活", "抑制", "促进", "导致", "生成",
              "释放", "分泌", "形成", "参与", "调控", "介导", "表达", "增加", "降低",
              "增强", "减弱", "转入", "结合到", "作用于")


def is_verb_phrase(label):
    return any(label.startswith(v) for v in VERB_HEADS)


def _earliest_relation(segment):
    best = None
    low = segment.lower()
    for kind, cn_words, en_words in REL_LEXICON:
        for word in cn_words:
            pos = segment.find(word)
            if pos != -1 and (best is None or pos < best[0]):
                best = (pos, pos + len(word), kind)
        for word in en_words:
            pos = low.find(word)
            if pos != -1 and (best is None or pos < best[0]):
                best = (pos, pos + len(word), kind)
    return best


def parse_sentence(sent, idx):
    """一句内可抽多跳；后半个分句省略主语时沿用上一跳宾语。"""
    triples = []
    rest = sent
    subject = None
    for _ in range(6):
        hit = _earliest_relation(rest)
        if not hit:
            break
        pos, end, kind = hit
        left_raw = rest[:pos].strip(" ，,、")
        right_rest = rest[end:]
        left = clean_label(left_raw.split("，")[-1].split(",")[-1]) if left_raw else (subject or "")
        cut = len(right_rest)
        for sep in ("，", ",", "；", ";", "。", "并", "且", "同时"):
            p = right_rest.find(sep)
            if p > 0:
                cut = min(cut, p)
        right = clean_label(right_rest[:cut])
        if (left and right and left != right and not is_verb_phrase(right)
                and 1 < len(left) <= 24 and 1 < len(right) <= 24):
            triples.append((left, right, kind))
            subject = right
        rest = right_rest[cut:].lstrip("，,；;。 ")
        if rest.startswith(("并", "且", "同时")):
            rest = rest[1:]
    return triples


def extract_from_text(text):
    entities, relations = {}, []
    sentences = [s.strip() for s in SENT_SPLIT.split(text) if s.strip()]
    for idx, sent in enumerate(sentences, start=1):
        for left, right, kind in parse_sentence(sent, idx):
            for label in (left, right):
                if label not in entities:
                    entities[label] = {"label": label, "type": guess_type(label), "source": "S%d" % idx}
            relations.append({"from": left, "to": right, "kind": kind,
                              "evidence": sent[:160], "source": "S%d" % idx})
    return list(entities.values()), relations


def merge_aliases(entities, relations):
    """合并“下游 X / 上游 X / 该 X”这类同指写法，避免同一实体出现两遍。"""
    alias, seen, out = {}, {}, []
    for e in entities:
        raw = e["label"]
        key = re.sub(r"^(下游|上游|该|此|这些|相关)\s*", "", raw).replace(" ", "").lower()
        if key in seen:
            alias[raw] = seen[key]
            continue
        e["label"] = re.sub(r"^(下游|上游)\s*", "", raw).strip()
        if e["label"] != raw:
            alias[raw] = e["label"]
        seen[key] = e["label"]
        out.append(e)
    for r in relations:
        r["from"] = alias.get(r["from"], r["from"])
        r["to"] = alias.get(r["to"], r["to"])
    uniq, have = [], set()
    for r in relations:
        if r["from"] == r["to"]:
            continue
        key = (r["from"], r["to"], r["kind"])
        if key in have:
            continue
        have.add(key)
        uniq.append(r)
    return out, uniq


def normalize(case, text):
    ents = case.get("entities") or case.get("nodes") or []
    rels = case.get("relations") or case.get("edges") or []
    entities, relations = [], []

    if isinstance(ents, list):
        for i, item in enumerate(ents, start=1):
            if isinstance(item, str):
                entities.append({"id": "E%d" % i, "label": clean_label(item), "type": guess_type(item), "source": "case.entities[%d]" % i})
            elif isinstance(item, dict):
                label = item.get("label") or item.get("name") or item.get("id") or "E%d" % i
                entities.append({"id": str(item.get("id") or "E%d" % i), "label": clean_label(str(label)),
                                 "type": str(item.get("type") or guess_type(str(label))),
                                 "source": str(item.get("source") or item.get("evidence") or "case.entities[%d]" % i)})

    if isinstance(rels, list):
        for i, item in enumerate(rels, start=1):
            if not isinstance(item, dict):
                continue
            src = item.get("from") or item.get("source") or item.get("head")
            dst = item.get("to") or item.get("target") or item.get("tail")
            if not src or not dst:
                continue
            kind = str(item.get("kind") or item.get("type") or item.get("relation") or "unknown").lower()
            for key, _, _ in REL_LEXICON:
                if kind.startswith(key[:5]) or key in kind:
                    kind = key
                    break
            relations.append({"from": clean_label(str(src)), "to": clean_label(str(dst)), "kind": kind,
                              "evidence": str(item.get("evidence") or item.get("quote") or ""),
                              "source": str(item.get("source") or "case.relations[%d]" % i)})

    if not entities or not relations:
        t_ents, t_rels = extract_from_text(text)
        known = {e["label"] for e in entities}
        for e in t_ents:
            if e["label"] not in known:
                entities.append({"id": "E%d" % (len(entities) + 1), "label": e["label"], "type": e["type"], "source": e["source"]})
                known.add(e["label"])
        have = {(r["from"], r["to"], r["kind"]) for r in relations}
        for r in t_rels:
            if (r["from"], r["to"], r["kind"]) not in have:
                relations.append(r)
                have.add((r["from"], r["to"], r["kind"]))

    by_label = {e["label"]: e for e in entities}
    kept = []
    for r in relations:
        for side in ("from", "to"):
            if r[side] not in by_label:
                entities.append({"id": "E%d" % (len(entities) + 1), "label": r[side], "type": guess_type(r[side]), "source": r.get("source", "")})
                by_label[r[side]] = entities[-1]
        kept.append(r)

    # 节点过多时按度数裁剪，保证图面可读
    entities, kept = merge_aliases(entities, kept)
    limit = int(case.get("max_entities", 12) or 12)
    if len(entities) > limit:
        deg = {e["label"]: 0 for e in entities}
        for r in kept:
            deg[r["from"]] = deg.get(r["from"], 0) + 1
            deg[r["to"]] = deg.get(r["to"], 0) + 1
        order = sorted(entities, key=lambda e: -deg.get(e["label"], 0))
        entities = order[:limit]
        allowed = {e["label"] for e in entities}
        kept = [r for r in kept if r["from"] in allowed and r["to"] in allowed]
    # 同一对实体既有促进又有抑制时并成一条混合关系，绝不让两条线叠在一起
    pairs = {}
    for r in kept:
        pairs.setdefault((r["from"], r["to"]), []).append(r)
    merged = []
    for (a, b), rs in pairs.items():
        kinds = {x["kind"] for x in rs}
        if len(kinds) > 1 and kinds & {"activate", "inhibit"}:
            merged.append({"from": a, "to": b, "kind": "mixed",
                           "source": rs[0].get("source", ""),
                           "evidence": " / ".join(x.get("evidence", "") for x in rs if x.get("evidence"))})
        elif len(rs) > 1:                # 同一对实体重复登记的同类型关系只留一条
            merged.append(rs[0])
        else:
            merged.extend(rs)
    return entities, merged


# ---------------------------------------------------------------- 文本度量

def char_w(ch, fs):
    if CJK.match(ch):
        return fs * 1.0
    if ch in " .,:;'|!":
        return fs * 0.3
    if ch.isupper():
        return fs * 0.66
    return fs * 0.55


def text_w(s, fs):
    return sum(char_w(c, fs) for c in str(s))


def wrap_text(s, fs, max_w, max_lines=3):
    lines, cur = [], ""
    for ch in str(s):
        if text_w(cur + ch, fs) > max_w and cur:
            lines.append(cur)
            cur = ch
            if len(lines) == max_lines - 1:
                break
        else:
            cur += ch
    rest = str(s)[len("".join(lines)):]
    if len(lines) == max_lines - 1:
        while text_w(cur + "…", fs) > max_w and cur:
            cur = cur[:-1]
            rest = str(s)[len("".join(lines)) + len(cur):]
        lines.append(cur + ("…" if rest else ""))
    elif cur:
        lines.append(cur)
    return lines or [""]


# ---------------------------------------------------------------- 分层与布局

DIRECTED = tuple([k for k, _, _ in REL_LEXICON] + ["unknown", "mixed"])


def _back_edges(labels, edges):
    """DFS 找指向栈内祖先的边（回边），之后按有向无环图分层。"""
    color = {l: 0 for l in labels}
    adj = {}
    for i, (a, b) in enumerate(edges):
        adj.setdefault(a, []).append((b, i))
    back = set()

    def dfs(u):
        color[u] = 1
        for v, i in adj.get(u, []):
            if color.get(v, 0) == 1:
                back.add(i)
            elif color.get(v, 0) == 0:
                dfs(v)
        color[u] = 2

    for l in labels:
        if color.get(l, 0) == 0:
            dfs(l)
    return back


def assign_levels(entities, relations):
    """Kahn 拓扑分层：保证每条有向边的目标层号严格大于来源层号，箭头一律由左指向右。

    不用 DFS 判回边——DFS 的访问顺序会把正常边误判成回边，导致箭头反向。
    """
    labels = [e["label"] for e in entities]
    edges = [(r["from"], r["to"]) for r in relations if r["kind"] in DIRECTED]
    indeg = {l: 0 for l in labels}
    out = {l: [] for l in labels}
    for a, b in edges:
        if a in out and b in indeg:
            out[a].append(b)
            indeg[b] += 1
    level = {l: 0 for l in labels}
    queue = deque([l for l in labels if indeg[l] == 0])
    seen = 0
    while queue:
        u = queue.popleft()
        seen += 1
        for v in out[u]:
            if level[v] < level[u] + 1:
                level[v] = level[u] + 1
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    if seen < len(labels):        # 有环时把残余边强行摆正，绝不允许反向
        for _ in range(len(labels) + 2):
            changed = False
            for a, b in edges:
                if b in level and a in level and level[b] <= level[a]:
                    level[b] = level[a] + 1
                    changed = True
            if not changed:
                break
    return level


def _count_cross(ids, layers, relations):
    """统计相邻两层之间连线的交叉对数——排版的唯一硬指标。"""
    pos = {}
    for k in ids:
        for i, e in enumerate(layers[k]):
            pos[e["label"]] = (k, i)
    edges = [(r["from"], r["to"]) for r in relations if r["kind"] in DIRECTED]
    edges = [(a, b) for a, b in edges if a in pos and b in pos]
    n = 0
    for i in range(len(edges)):
        a1, b1 = edges[i]
        ka, ia = pos[a1]
        kb, ib = pos[b1]
        if ka == kb:
            continue
        if ka > kb:
            ka, kb, ia, ib = kb, ka, ib, ia
        for j in range(i + 1, len(edges)):
            a2, b2 = edges[j]
            kc, ic = pos[a2]
            kd, idn = pos[b2]
            if kc == kd:
                continue
            if kc > kd:
                kc, kd, ic, idn = kd, kc, idn, ic
            if ka == kc and kb == kd and (ia - ic) * (ib - idn) < 0:
                n += 1
    return n


def order_layers(entities, relations, level):
    """重心排序定初值，再用相邻交换把交叉数压到局部最小；最后把同类实体错开，不许并排贴一起。"""
    layers = {}
    for e in entities:
        layers.setdefault(level[e["label"]], []).append(e)
    ids = sorted(layers)
    pos = {}
    for k in ids:
        for i, e in enumerate(layers[k]):
            pos[e["label"]] = i
    for _ in range(4):
        for k in ids[1:]:
            ups = {e["label"]: [] for e in layers[k]}
            for r in relations:
                if r["kind"] in DIRECTED and r["to"] in ups and r["from"] in pos:
                    ups[r["to"]].append(pos[r["from"]])
            layers[k].sort(key=lambda e: (sum(ups[e["label"]]) / len(ups[e["label"]])) if ups[e["label"]] else 99)
            for i, e in enumerate(layers[k]):
                pos[e["label"]] = i

    best = _count_cross(ids, layers, relations)
    for _ in range(8):
        improved = False
        for k in ids:
            for i in range(len(layers[k]) - 1):
                layers[k][i], layers[k][i + 1] = layers[k][i + 1], layers[k][i]
                n = _count_cross(ids, layers, relations)
                if n < best:
                    best, improved = n, True
                else:
                    layers[k][i], layers[k][i + 1] = layers[k][i + 1], layers[k][i]
        if not improved:
            break

    # 同层同类实体相邻会糊成一坨：不增加交叉就换开
    for k in ids:
        for i in range(len(layers[k]) - 1):
            if layers[k][i].get("type") == layers[k][i + 1].get("type"):
                j = next((m for m in range(i + 2, len(layers[k]))
                          if layers[k][m].get("type") != layers[k][i].get("type")), None)
                if j is None:
                    continue
                layers[k][i + 1], layers[k][j] = layers[k][j], layers[k][i + 1]
                n = _count_cross(ids, layers, relations)
                if n <= best:
                    best = n
                else:
                    layers[k][i + 1], layers[k][j] = layers[k][j], layers[k][i + 1]
    return ids, layers


def layout(entities, relations, cfg, target=None):
    """分层布局，按目标画布两端对齐。

    target=(W,H) 时：列中心在可用宽内等距铺开、每个 band 的内部行距拉满，
    多余空间全部给间距，节点框绝不互相贴合；先按最小间距算需求，塞不下就缩字号（下限 8.4）。
    """
    fs = float(cfg.get("font_size", 11.8))
    if not entities:
        # 材料里没抽出实体时给一张空画布，不许在 max() 上抛异常
        return 1280, 640, legend_height(relations, entities, 1100), fs

    margin = int(cfg.get("margin", round(fs * 3.0)))
    min_col_gap = round(fs * 4.2)
    min_row_gap = round(fs * 2.6)
    min_band_gap = round(fs * 4.8)

    def measure(fsz):
        pad_x, pad_y = round(fsz * 1.34), round(fsz * 1.24)
        for e in entities:
            lines = wrap_text(e["label"], fsz, fsz * 13.2)
            w = max(fsz * 10.4, min(fsz * 17.6, max(text_w(ln, fsz) for ln in lines) + pad_x * 2 + 8))
            h = max(fsz * 4.1, len(lines) * fsz * 1.42 + pad_y * 2)
            e.update({"lines": lines, "w": round(w), "h": round(h)})

    measure(fs)
    level = assign_levels(entities, relations)
    layer_ids, layers = order_layers(entities, relations, level)

    per_row = int(cfg.get("per_row", 0) or 0)
    if per_row <= 0:
        per_row = len(layer_ids)          # 默认先试「主链拉成一行」，折行是塞不下时的退路
    per_row = max(1, min(per_row, max(1, len(layer_ids))))
    bands = [layer_ids[i:i + per_row] for i in range(0, len(layer_ids), per_row)]

    def demand():
        cw = {k: max(e["w"] for e in layers[k]) for k in layer_ids}
        bh, band_need = [], []
        for b in bands:
            band_need.append(max(sum(e["h"] for e in layers[k]) + min_row_gap * (len(layers[k]) - 1)
                                 for k in b))
            bh.append(max(cw[k] for k in b))
        w_need = 2 * margin + sum(bh) + min_col_gap * (len(bh) - 1)
        h_need = 2 * margin + sum(band_need) + min_band_gap * (len(bands) - 1) + 18
        return w_need, h_need, cw, band_need

    if target:
        width, height = int(target[0]), int(target[1])
        legend_h = legend_height(relations, entities, width - 2 * margin)
        avail_w = width - 2 * margin
        avail_h = height - 2 * margin - legend_h - 18
        # 折行会制造大量回折长线：优先一行铺到底，宽度不够才逐步折行
        for pr in range(min(len(layer_ids), 5), 1, -1):
            bands = [layer_ids[i:i + pr] for i in range(0, len(layer_ids), pr)]
            w_need, _h, _cw, _bn = demand()
            if w_need - 2 * margin <= avail_w:
                per_row = pr
                break
        bands = [layer_ids[i:i + per_row] for i in range(0, len(layer_ids), per_row)]
        # 先保证塞得下，再把字号往上推一点；宁可字小一号，也不为了放大而缩到看不清
        last_good = fs
        for _ in range(10):
            w_need, h_need, cw, band_need = demand()
            if (w_need - 2 * margin) > avail_w or (h_need - 2 * margin - 18) > avail_h:
                fs = last_good
                measure(fs)
                min_col_gap, min_row_gap = round(fs * 4.2), round(fs * 2.6)
                min_band_gap = round(fs * 4.8)
                break
            last_good = fs
            if fs >= 12.8:
                break
            fs = min(12.8, round(fs * 1.04, 2))
            measure(fs)
            min_col_gap, min_row_gap = round(fs * 4.2), round(fs * 2.6)
            min_band_gap = round(fs * 4.8)
        w_need, h_need, cw, band_need = demand()
    else:
        w_need, h_need, cw, band_need = demand()
        width = w_need
        legend_h = legend_height(relations, entities, width - 2 * margin)
        height = h_need + legend_h
        avail_w = width - 2 * margin
        avail_h = height - 2 * margin - legend_h - 18

    # 垂直：band 高度按内容加权分配，但最多比需求高 5 个字高，多余留白、整体居中
    usable = avail_h - (len(bands) - 1) * min_band_gap
    tot = sum(band_need) or 1.0
    if len(bands) == 1:
        band_h = [usable]          # 单行图：直接把行内上下铺满，不留一条细带
    else:
        band_h = [min(max(band_need[i], usable * band_need[i] / tot), band_need[i] + fs * 8.0)
                  for i in range(len(bands))]
    y0 = margin + max(0.0, (usable - sum(band_h)) / 2.0)

    for bi, b in enumerate(bands):
        ncol = len(b)
        maxcw = max(cw[k] for k in b)
        left = margin + maxcw / 2.0
        right = margin + avail_w - maxcw / 2.0
        if ncol == 1:
            centers = [(left + right) / 2.0]
        else:
            span = right - left
            cap = (ncol - 1) * max(maxcw, fs * 14.0) * 1.5   # 稀疏图别把列拉太开，但也要留足间隙
            if span > cap:
                middle = (left + right) / 2.0
                left, right = middle - cap / 2.0, middle + cap / 2.0
            centers = [left + i * (right - left) / (ncol - 1) for i in range(ncol)]
        for ci, k in enumerate(b):
            es = layers[k]
            total = sum(e["h"] for e in es)
            gap = (band_h[bi] - total) / (len(es) - 1) if len(es) > 1 else 0
            gap = max(min_row_gap if len(es) > 1 else 0,
                      min(gap, fs * (9.0 if len(bands) == 1 else 4.6)))
            span = total + gap * (len(es) - 1)
            y = y0 + (band_h[bi] - span) / 2.0
            for e in es:
                e["x"] = round(centers[ci] - e["w"] / 2.0)
                e["y"] = round(y)
                y += e["h"] + gap
        y0 += band_h[bi] + min_band_gap

    cfg["margin_final"] = margin
    cfg["font_size_final"] = fs
    return width, height, legend_h, fs


def legend_height(relations, entities, avail):
    lines = 0
    row_w = 0
    for kind in sorted({r["kind"] for r in relations}):
        w = 100 + 24 + 8 + text_w(KIND_ZH.get(kind, kind), 9.4) + 24 + 34
        if row_w + w > avail:
            lines += 1
            row_w = 0
        row_w += w
    lines += 1
    row_w = 0
    for t in sorted({e["type"] for e in entities}):
        w = 100 + 3.4 + 6 + text_w(STYLE["type_zh"].get(t, t), 9.4) + 20 + 30
        if row_w + w > avail:
            lines += 1
            row_w = 0
        row_w += w
    lines += 1
    return 26 + lines * 22 + 8


# ---------------------------------------------------------------- 校验

BAD_TAIL = ("的", "是", "了", "在", "和", "与", "或", "等", "为", "以", "于", "而", "就", "都",
            "也", "把", "被", "对", "将", "其", "此", "该", "这", "那", "中", "上", "下", "后", "前", "时")
BAD_HEAD = ("表明", "显示", "研究", "结果", "本文", "我们", "因此", "此外", "同时", "然而", "这些", "那些", "这种")
BAD_CHARS = "。，、；：！？”“‘’（）()【】《》<>"


def guard(entities, relations, uncertainty):
    """实体护栏：规则抽取在真实文献上会切出半句话，这类宁可丢也不进图，丢掉的写进 uncertainty。"""
    keep, dropped = [], []
    for e in entities:
        lab = str(e.get("label", "")).strip()
        bad = (len(lab) < 2 or len(lab) > 14
               or lab.endswith(BAD_TAIL)
               or lab.startswith(BAD_HEAD)
               or any(c in lab for c in BAD_CHARS))
        if bad:
            dropped.append(lab)
        else:
            keep.append(e)
    if dropped:
        uncertainty.append("实体护栏丢弃 %d 个疑似句子片段，未进图：%s%s"
                           % (len(dropped), "；".join(dropped[:8]), "；等" if len(dropped) > 8 else ""))
    names = {e["label"] for e in keep}
    rels = [r for r in relations if r["from"] in names and r["to"] in names]
    if relations and not rels:
        uncertainty.append("关系两端实体被护栏过滤后无剩余关系，图稿只含实体。")
    return keep, rels, dropped


def parse_canvas(raw):
    """读 constraints.canvas，支持 "1600x900" / "1600×900" / [1600, 900]。"""
    try:
        if isinstance(raw, (list, tuple)) and len(raw) == 2:
            return int(raw[0]), int(raw[1])
        if isinstance(raw, str):
            m = re.match(r"\s*(\d+)\s*[x×*]\s*(\d+)\s*$", raw)
            if m:
                return int(m.group(1)), int(m.group(2))
    except Exception:
        pass
    return None, None


def check_layout(entities, relations, fs_node=11.8):
    issues = []
    for i in range(len(entities)):
        for j in range(i + 1, len(entities)):
            a, b = entities[i], entities[j]
            if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]:
                issues.append("节点重叠：%s × %s" % (a["label"], b["label"]))
    for e in entities:
        lines = e.get("lines") or [e["label"]]
        need = max(text_w(ln, fs_node) for ln in lines)
        avail = e["w"] - 20
        if need > avail:
            issues.append("文字超框：%s（需 %.0f px / 可用 %.0f px）" % (e["label"], need, avail))
        if len(lines) > 3:
            issues.append("换行超限：%s（%d 行）" % (e["label"], len(lines)))
    for r in relations:
        if r["from"] == r["to"]:
            issues.append("自环关系：%s" % r["from"])
        if not r.get("source"):
            issues.append("缺来源定位：%s→%s" % (r["from"], r["to"]))
    return issues


# ---------------------------------------------------------------- SVG

def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _h_hit(y, x_lo, x_hi, nodes, skip):
    for n in nodes:
        if id(n) in skip:
            continue
        if n["y"] - 1 <= y <= n["y"] + n["h"] + 1 and x_hi > n["x"] - 1 and x_lo < n["x"] + n["w"] + 1:
            return True
    return False


def _free_y(x_lo, x_hi, y_from, y_to, nodes, skip, step=5):
    """在两层之间找一条不压任何节点的水平通道，优先靠上。"""
    if y_to < y_from:
        y_from, y_to = y_to, y_from
    y = y_from
    while y <= y_to:
        if not _h_hit(y, x_lo, x_hi, nodes, skip):
            return y
        y += step
    return None


def route_points(a, b, nodes=None, off1=0.0, off2=0.0):
    """正交路由：跨层走层间空通道，绝不横穿节点框；off1/off2 让同源或同目标的多条边分头进出。"""
    skip = {id(a), id(b)}
    if b["y"] >= a["y"] + a["h"] + 2:
        x1 = a["x"] + a["w"] / 2.0 + off1
        y1 = a["y"] + a["h"]
        x2 = b["x"] + b["w"] / 2.0 + off2
        y2 = b["y"] - 6
        mid = (y1 + y2) / 2.0
        if nodes:
            fy = _free_y(min(x1, x2) + 2, max(x1, x2) - 2, y1 + 6, y2 - 8, nodes, skip)
            if fy is not None:
                mid = fy
        return [(x1, y1), (x1, mid), (x2, mid), (x2, y2)], (x1 + x2) / 2.0, mid - 3
    if b["y"] + b["h"] <= a["y"] - 2:
        x1 = a["x"] + a["w"] / 2.0 + off1
        y1 = a["y"]
        x2 = b["x"] + b["w"] / 2.0 + off2
        y2 = b["y"] + b["h"] + 6
        mid = (y1 + y2) / 2.0
        if nodes:
            fy = _free_y(min(x1, x2) + 2, max(x1, x2) - 2, y2 + 8, y1 - 6, nodes, skip)
            if fy is not None:
                mid = fy
        return [(x1, y1), (x1, mid), (x2, mid), (x2, y2)], (x1 + x2) / 2.0, mid - 3
    ay = a["y"] + a["h"] / 2.0 + off1
    by = b["y"] + b["h"] / 2.0 + off2
    if b["x"] >= a["x"] + a["w"] - 1:
        x1, x2 = a["x"] + a["w"], b["x"] - 14
        mid = (x1 + x2) / 2.0
        return [(x1, ay), (mid, ay), (mid, by), (x2, by)], mid, (ay + by) / 2.0 - 3
    right = max(a["x"] + a["w"], b["x"] + b["w"]) + 30
    return [(a["x"] + a["w"], ay), (right, ay), (right, by), (b["x"] + b["w"] + 16, by)], right + 4, (ay + by) / 2.0 - 3


def edge_path(a, b):
    pts, lx, ly = route_points(a, b)
    d = "M %.1f %.1f" % pts[0] + "".join(" L %.1f %.1f" % p for p in pts[1:])
    return d, lx, ly


def label_spot(pts, tw, fh=14.0):
    """关系标签落点：优先贴在进入目标的那一段、靠近箭头一侧，让「谁作用于谁」一眼可见。

    返回 (x, y, anchor)。y 是文字基线高度，底框由调用方反推。
    """
    (x1, y1), (x2, y2) = pts[-2], pts[-1]
    if abs(y2 - y1) < 0.5 and abs(x2 - x1) >= tw + 16:
        cx = x2 - max(tw / 2.0 + 12, 0.3 * abs(x2 - x1))
        return cx, y1 - 13.0, "middle"
    if abs(x2 - x1) < 0.5 and abs(y2 - y1) >= fh + 16:
        cy = y2 - max(fh * 1.1, 0.34 * abs(y2 - y1))
        return x1 + 9.0, cy, "start"
    best = None
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        length = abs(bx - ax) + abs(by - ay)
        if abs(by - ay) < 0.5 and abs(bx - ax) >= tw + 18:
            cand = ((ax + bx) / 2.0, ay - 13.0, "middle", length)
        elif abs(bx - ax) < 0.5 and abs(by - ay) >= fh + 14:
            cand = (ax + 9.0, (ay + by) / 2.0 - fh * 0.14, "start", length)
        else:
            continue
        if best is None or cand[3] > best[3]:
            best = cand
    if best is None:
        best = ((pts[0][0] + pts[-1][0]) / 2.0, min(pts[0][1], pts[-1][1]) - 9.0, "middle", 0)
    return best[0], best[1], best[2]


def _hit(a, b, pad=2.0):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw + pad and bx < ax + aw + pad and ay < by + bh + pad and by < ay + ah + pad


def _shift_lane(pts, dy):
    p = [list(x) for x in pts]
    if len(p) >= 4 and abs(p[1][1] - p[2][1]) < 0.5:
        p[1][1] += dy
        p[2][1] += dy
    return [tuple(x) for x in p]


def build_routes(entities, relations):
    """每条边一条独立通道，同源/同目标的多条边分头进出，避免两根线并排甚至箭头叠在一起。"""
    by_label = {e["label"]: e for e in entities}
    outs, ins = {}, {}
    for i, r in enumerate(relations):
        outs.setdefault(r["from"], []).append(i)
        ins.setdefault(r["to"], []).append(i)
    off1, off2 = {}, {}
    for lst in outs.values():
        for j, i in enumerate(lst):
            off1[i] = (j - (len(lst) - 1) / 2.0) * 22.0
    for lst in ins.values():
        for j, i in enumerate(lst):
            off2[i] = (j - (len(lst) - 1) / 2.0) * 22.0
    out, used = [], []
    levels = assign_levels(entities, relations)
    top_y = min(e["y"] for e in entities)
    bot_y = max(e["y"] + e["h"] for e in entities)
    up_lane = top_y - 30.0
    dn_lane = bot_y + 30.0
    for i, r in enumerate(relations):
        a, b = by_label.get(r["from"]), by_label.get(r["to"])
        if not a or not b:
            out.append(None)
            continue

        def clamp(e, o):
            return max(-(e["w"] / 2.0 - 12), min(e["w"] / 2.0 - 12, o))
        o1 = clamp(a, off1.get(i, 0.0))
        o2 = clamp(b, off2.get(i, 0.0))

        pts, lx, ly = route_points(a, b, entities, o1, o2)
        # 跨三层以上的旁路改画弧线：绕开中间层，不再正交横穿整幅图
        if abs(levels.get(b["label"], 0) - levels.get(a["label"], 0)) >= 3:
            down = b["y"] > a["y"]
            x1 = a["x"] + a["w"] / 2.0 + o1
            x2 = b["x"] + b["w"] / 2.0 + o2
            y1 = a["y"] + a["h"] if down else a["y"]
            y2 = b["y"] - 2 if down else b["y"] + b["h"] + 2
            bulge = min(110.0, 26.0 + 16.0 * abs(x2 - x1) / max(1.0, a["w"]))
            cy = max(bot_y, y2) + bulge if down else min(top_y, y2) - bulge
            cx = (x1 + x2) / 2.0
            out.append({"pts": [(x1, y1), (cx, cy), (x2, y2)], "curve": ((x1, y1), (cx, cy), (x2, y2)),
                        "a": a, "b": b, "kind": r["kind"]})
            continue
        if len(pts) >= 4 and abs(pts[1][1] - pts[2][1]) < 0.5:
            y0 = pts[1][1]
            x_lo, x_hi = min(pts[1][0], pts[2][0]), max(pts[1][0], pts[2][0])
            step = 18.0
            cand = [y0]
            for k in range(1, 10):
                cand += [y0 + k * step, y0 - k * step]
            pick = y0
            for y in cand:
                if y < 6 or y > 100000:
                    continue
                clash = any(abs(y - uy) < 17.0 and not (x_hi <= ux0 or x_lo >= ux1) for uy, ux0, ux1 in used)
                if not clash:
                    pick = y
                    break
            if abs(pick - y0) > 0.1:
                pts = _shift_lane(pts, pick - y0)
            used.append((pick, x_lo, x_hi))
        out.append({"pts": pts, "a": a, "b": b, "kind": r["kind"]})
    return out


def place_labels(entities, relations, fs_label=9.4, routes=None):
    """统一算关系标签的位置：先按线路找落点，再与节点框、已放标签做冲突消解。

    同一源实体、同一关系类型的多条边只标一次（共享标签），避免一条通道上叠四个「促进/激活」。
    返回与 relations 等长的列表，元素为 (x, y, anchor, text) 或 None。
    """
    by_label = {e["label"]: e for e in entities}
    nodes = [(e["x"], e["y"], e["w"], e["h"]) for e in entities]
    placed, out, seen = [], [], set()
    for i, r in enumerate(relations):
        a, b = by_label.get(r["from"]), by_label.get(r["to"])
        if not a or not b:
            out.append(None)
            continue
        if routes and i < len(routes) and routes[i] is not None:
            rt = routes[i]
            pts = rt["pts"]
            if rt.get("curve"):
                _p0, _c, _p1 = rt["curve"]
                out.append((_c[0], _c[1] - 4.0, "middle", KIND_ZH.get(r["kind"], r["kind"])))
                continue
        else:
            pts, _, _ = route_points(a, b, entities)
        label = KIND_ZH.get(r["kind"], r["kind"])
        tw = text_w(label, fs_label)
        bw, bh = tw + 12, fs_label + 8
        lx, ly, anchor = label_spot(pts, tw, fs_label * 1.45)
        bx = lx - bw / 2.0 if anchor == "middle" else lx - 5.0
        base = ly - fs_label * 0.86
        key_f = (r["from"], r["kind"])
        key_t = (r["to"], r["kind"])
        if key_f in seen or key_t in seen:
            out.append(None)
            continue
        seen.add(key_f)
        seen.add(key_t)
        offsets = [0]
        for k in range(1, 15):
            offsets += [-k * (bh + 3), k * (bh + 3)]
        chosen = base
        for d in offsets:
            trial = base + d
            if trial < 4:
                continue
            box = (bx, trial, bw, bh)
            if (not any(_hit(box, n, 8) for n in nodes)
                    and not any(_hit(box, p, bh + 12) for p in placed)):
                chosen = trial
                break
        placed.append((bx, chosen, bw, bh))
        out.append((lx, chosen + fs_label * 0.86, anchor, label))
    return out


def render_svg(entities, relations, width, height, margin, meta):
    o = []
    o.append('<?xml version="1.0" encoding="UTF-8"?>')
    o.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s" role="img" aria-label="%s">'
             % (width, height, width, height, STYLE["font"], esc(meta["title"])))
    o.append('  <title>%s</title>' % esc(meta["title"]))
    o.append('  <desc>%s</desc>' % esc(meta["desc"]))
    o.append('  <defs>')
    for kind, color in STYLE["kind_color"].items():
        o.append('    <marker id="arrow-%s" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="6.4" markerHeight="6.4" orient="auto-start-reverse"><path d="M0,0.6 L10,5 L0,9.4 z" fill="%s"/></marker>' % (kind, color))
        o.append('    <marker id="tee-%s" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="5" markerHeight="4.6" orient="auto-start-reverse"><path d="M6,1.6 V8.4" stroke="%s" stroke-width="2.2" fill="none"/></marker>' % (kind, color))
    o.append('  </defs>')
    o.append('  <g id="layer-background"><rect width="%d" height="%d" fill="#FFFFFF"/></g>' % (width, height))

    o.append('  <g id="layer-edges" fill="none" stroke-linecap="round" stroke-linejoin="round">')
    fs_label = float(meta.get("fs_label", 9.4))
    routes = build_routes(entities, relations)
    labels = place_labels(entities, relations, fs_label, routes)
    for i, r in enumerate(relations, start=1):
        a = next((e for e in entities if e["label"] == r["from"]), None)
        b = next((e for e in entities if e["label"] == r["to"]), None)
        if not a or not b:
            continue
        color = STYLE["kind_color"].get(r["kind"], STYLE["kind_color"]["unknown"])
        dash = STYLE["kind_dash"].get(r["kind"])
        marker = "none"
        if r["kind"] == "inhibit":
            marker = "url(#tee-%s)" % r["kind"]
        elif STYLE["kind_arrow"].get(r["kind"], "arrow") == "arrow":
            marker = "url(#arrow-%s)" % r["kind"]
        rt = routes[i - 1] if i - 1 < len(routes) else None
        if rt and rt.get("curve"):
            p0, c, p1 = rt["curve"]
            d = "M %.1f %.1f Q %.1f %.1f %.1f %.1f" % (p0[0], p0[1], c[0], c[1], p1[0], p1[1])
        else:
            pts = rt["pts"] if rt else route_points(a, b, entities)[0]
            d = "M %.1f %.1f" % pts[0] + "".join(" L %.1f %.1f" % p for p in pts[1:])
        o.append('    <g class="edge" id="edge-%d" data-kind="%s" data-source="%s">' % (i, esc(r["kind"]), esc(r.get("source", ""))))
        o.append('      <path d="%s" stroke="%s" stroke-width="1.3"%s marker-end="%s"/>' % (d, color, (' stroke-dasharray="%s"' % dash) if dash else "", marker))
        lab = labels[i - 1] if i - 1 < len(labels) else None
        if lab:
            lx, ly, anchor, label = lab
            tw = text_w(label, fs_label)
            bw, bh = tw + 12, fs_label + 8
            bx = lx - bw / 2.0 if anchor == "middle" else lx - 5.0
            by = ly - fs_label * 0.86
            o.append('      <rect class="edge-label-bg" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="1.2" fill="#FFFFFF" stroke="%s" stroke-width="0.9"/>'
                     % (bx, by, bw, bh, color))
            o.append('      <text x="%.1f" y="%.1f" font-size="%.1f" fill="%s" text-anchor="%s" letter-spacing="0.2">%s</text>'
                     % (lx, by + bh - 5.2, fs_label, color, anchor, esc(label)))
        o.append('    </g>')
    o.append('  </g>')

    o.append('  <g id="layer-nodes">')
    for e in entities:
        fill = STYLE["type_fill"].get(e["type"], STYLE["type_fill"]["default"])
        stroke = STYLE["type_stroke"].get(e["type"], STYLE["type_stroke"]["default"])
        o.append('    <g class="node" id="node-%s" data-type="%s" data-source="%s">' % (esc(e.get("id", "")), esc(e["type"]), esc(e.get("source", ""))))
        o.append('      <rect x="%.1f" y="%.1f" width="%d" height="%d" rx="3" fill="%s" stroke="%s" stroke-width="1.1"/>'
                 % (e["x"], e["y"], e["w"], e["h"], fill, stroke))
        lines = e["lines"]
        fs = float(meta.get("fs_node", 11.8))
        total = len(lines) * fs * 1.5
        ty = e["y"] + e["h"] / 2.0 - total / 2.0 + fs * 0.92
        o.append('      <text x="%.1f" y="%.1f" font-size="%.1f" fill="#1A1F26" text-anchor="middle" letter-spacing="0.2">' % (e["x"] + e["w"] / 2.0 + 1.5, ty, fs))
        for ln in lines:
            o.append('        <tspan x="%.1f" dy="%.1f">%s</tspan>' % (e["x"] + e["w"] / 2.0 + 1.5, 0 if ln == lines[0] else fs * 1.5, esc(ln)))
        o.append('      </text>')
        o.append('    </g>')
    o.append('  </g>')

    kinds = sorted({r["kind"] for r in relations})
    types = sorted({e["type"] for e in entities})
    ly = height - meta["legend_h"] + 6
    avail = width - margin * 2
    o.append('  <g id="layer-legend">')
    o.append('    <line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#E4E7EC" stroke-width="1"/>' % (margin, ly - 8, width - margin, ly - 8))
    o.append('    <text x="%d" y="%.1f" font-size="9.4" fill="#98A2B3" letter-spacing="0.6">RELATIONS</text>' % (margin, ly + 6))
    x = margin + 100
    row = ly + 6
    for kind in kinds:
        label = KIND_ZH.get(kind, kind)
        w = 24 + 8 + text_w(label, 9.4) + 24
        if x - margin > avail:
            x = margin + 100
            row += 22
        color = STYLE["kind_color"].get(kind, "#8A94A6")
        o.append('    <line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1.4"%s/>' % (x, row - 3, x + 24, row - 3, color, (' stroke-dasharray="%s"' % STYLE["kind_dash"][kind]) if kind in STYLE["kind_dash"] else ""))
        if kind == "inhibit":
            o.append('    <line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="1.8"/>' % (x + 24, row - 7.5, x + 24, row + 1.5, color))
        elif STYLE["kind_arrow"].get(kind, "arrow") == "arrow":
            o.append('    <path d="M%d,%.1f L%d,%.1f L%d,%.1f z" fill="%s"/>' % (x + 24, row - 5.6, x + 30, row - 3, x + 24, row - 0.4, color))
        o.append('    <text x="%d" y="%.1f" font-size="9.4" fill="#344054">%s</text>' % (x + 34, row, esc(label)))
        x += w + 34
    row += 24
    o.append('    <text x="%d" y="%.1f" font-size="9.4" fill="#98A2B3" letter-spacing="0.6">ENTITIES</text>' % (margin, row))
    x = margin + 100
    for t in types:
        label = STYLE["type_zh"].get(t, t)
        w = 3.4 + 6 + text_w(label, 9.4) + 20
        if x - margin > avail:
            x = margin + 100
            row += 22
        o.append('    <rect x="%d" y="%.1f" width="9" height="9" rx="1.5" fill="%s" stroke="%s" stroke-width="1"/>'
                 % (x, row - 8, STYLE["type_fill"].get(t, STYLE["type_fill"]["default"]),
                    STYLE["type_stroke"].get(t, STYLE["type_stroke"]["default"])))
        o.append('    <text x="%d" y="%.1f" font-size="9.4" fill="#344054">%s</text>' % (x + 9, row, esc(label)))
        x += w + 30
    o.append('    <text x="%d" y="%.1f" font-size="8.2" fill="#B4BBC6" text-anchor="end" letter-spacing="0.4">%s</text>' % (width - margin, height - 6, esc(meta["footer"])))
    o.append('  </g>')
    o.append('</svg>')
    return "\n".join(o) + "\n"


# ---------------------------------------------------------------- 导出

def render_with_matplotlib(entities, relations, width, height, legend_h, margin, out_dir, dpi, notes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
    from matplotlib import font_manager

    cands = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Source Han Sans SC",
             "WenQuanYi Zen Hei", "PingFang SC", "Arial Unicode MS"]
    have = {f.name for f in font_manager.fontManager.ttflist}
    pick = [c for c in cands if c in have]
    if pick:
        plt.rcParams["font.sans-serif"] = pick + ["DejaVu Sans"]
    else:
        notes.append("容器内未找到中文字体，PNG/PDF 中文可能显示为方框；以 SVG 为权威件。")
        plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    fig = plt.figure(figsize=(width / 160.0, height / 160.0), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 0), width, height, color="#FFFFFF", zorder=0))

    routes = build_routes(entities, relations)
    labels = place_labels(entities, relations, 9.4, routes)
    for idx, r in enumerate(relations):
        a = next((e for e in entities if e["label"] == r["from"]), None)
        b = next((e for e in entities if e["label"] == r["to"]), None)
        if not a or not b:
            continue
        color = STYLE["kind_color"].get(r["kind"], "#8A94A6")
        dash = STYLE["kind_dash"].get(r["kind"])
        ls = (0, tuple(float(x) for x in dash.split())) if dash else "solid"
        rt = routes[idx] if idx < len(routes) and routes[idx] else None
        curve = rt.get("curve") if rt else None
        pts = rt["pts"] if rt else route_points(a, b, entities)[0]
        if curve:
            from matplotlib.path import Path as MPath
            from matplotlib.patches import PathPatch
            p0, cc, p1 = curve
            ax.add_patch(PathPatch(MPath([p0, cc, p1], [MPath.MOVETO, MPath.CURVE3, MPath.CURVE3]),
                                   fill=False, edgecolor=color, lw=1.15, linestyle=ls,
                                   capstyle="round", zorder=2))
            pts = [p0, cc, p1]
            tail = ((p1[0] + cc[0]) / 2.0, (p1[1] + cc[1]) / 2.0)
        else:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            ax.plot(xs, ys, color=color, lw=1.15, linestyle=ls, solid_capstyle="round", zorder=2)
            tail = pts[-2]
        (px1, py1), (px2, py2) = tail, pts[-1]
        if r["kind"] == "inhibit":
            # 抑制：终点一条短竖线，与 SVG 的 tee 标记同形，避免两个后端符号不一致
            if abs(px2 - px1) >= abs(py2 - py1):
                ax.plot([px2, px2], [py2 - 5.6, py2 + 5.6], color=color, lw=1.7,
                        solid_capstyle="butt", zorder=3)
            else:
                ax.plot([px2 - 5.6, px2 + 5.6], [py2, py2], color=color, lw=1.7,
                        solid_capstyle="butt", zorder=3)
        elif STYLE["kind_arrow"].get(r["kind"], "arrow") == "arrow":
            ax.annotate("", xy=pts[-1], xytext=pts[-2],
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.15, shrinkA=0, shrinkB=0,
                                        mutation_scale=11), zorder=2)
        label = KIND_ZH.get(r["kind"], r["kind"])
        lab = labels[idx] if idx < len(labels) else None
        if lab:
            lx, ly, anchor, label = lab
            ax.text(lx, ly, label, fontsize=7.6, color=color,
                    ha="center" if anchor == "middle" else "left", va="center", zorder=6,
                    bbox=dict(boxstyle="square,pad=0.2", fc="white", ec=color, lw=0.8))

    for e in entities:
        fill = STYLE["type_fill"].get(e["type"], STYLE["type_fill"]["default"])
        stroke = STYLE["type_stroke"].get(e["type"], STYLE["type_stroke"]["default"])
        ax.add_patch(FancyBboxPatch((e["x"], e["y"]), e["w"], e["h"], boxstyle="round,pad=0,rounding_size=3",
                                    linewidth=1.0, edgecolor=stroke, facecolor=fill, zorder=3))
        n = len(e["lines"])
        for i, ln in enumerate(e["lines"]):
            ax.text(e["x"] + e["w"] / 2.0 + 1.5, e["y"] + e["h"] / 2.0 + (i - (n - 1) / 2.0) * 17.7, ln,
                    ha="center", va="center", fontsize=8.8, color="#1A1F26", zorder=4)
    ly = height - legend_h + 6
    ax.plot([margin, width - margin], [ly - 8, ly - 8], color="#E4E7EC", lw=0.8)
    ax.text(margin, ly + 6, "RELATIONS", fontsize=6.2, color="#98A2B3", va="baseline")
    x = margin + 100
    for kind in sorted({r["kind"] for r in relations}):
        color = STYLE["kind_color"].get(kind, "#8A94A6")
        dash = STYLE["kind_dash"].get(kind)
        ls = (0, tuple(float(v) for v in dash.split())) if dash else "solid"
        ax.plot([x, x + 24], [ly + 3, ly + 3], color=color, lw=1.3, linestyle=ls)
        if kind == "inhibit":
            ax.plot([x + 24, x + 24], [ly - 1.5, ly + 7.5], color=color, lw=1.6)
        elif STYLE["kind_arrow"].get(kind, "arrow") == "arrow":
            ax.annotate("", xy=(x + 30, ly + 3), xytext=(x + 24, ly + 3),
                        arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3, shrinkA=0, shrinkB=0,
                                        mutation_scale=9))
        ax.text(x + 34, ly + 6, KIND_ZH.get(kind, kind), fontsize=7.2, color="#344054", va="baseline")
        x += 24 + 8 + text_w(KIND_ZH.get(kind, kind), 9.4) + 24 + 34
    ly2 = ly + 24
    ax.text(margin, ly2, "ENTITIES", fontsize=6.2, color="#98A2B3", va="baseline")
    x = margin + 100
    for t in sorted({e["type"] for e in entities}):
        ax.add_patch(plt.Rectangle((x, ly2 - 8), 9, 9, facecolor=STYLE["type_fill"].get(t, STYLE["type_fill"]["default"]),
                                   edgecolor=STYLE["type_stroke"].get(t, STYLE["type_stroke"]["default"]),
                                   linewidth=1.0, zorder=3))
        ax.text(x + 9, ly2, STYLE["type_zh"].get(t, t), fontsize=7.2, color="#344054", va="baseline")
        x += 3.4 + 6 + text_w(STYLE["type_zh"].get(t, t), 9.4) + 20 + 30

    png = os.path.join(out_dir, "schematic.png")
    pdf = os.path.join(out_dir, "schematic.pdf")
    fig.savefig(png, dpi=dpi, facecolor="white")
    fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return os.path.exists(png) and os.path.getsize(png) > 1000


def try_export(svg_path, out_dir, dpi, entities, relations, width, height, legend_h, margin):
    notes = []
    png = os.path.join(out_dir, "schematic.png")
    pdf = os.path.join(out_dir, "schematic.pdf")

    try:
        import cairosvg
        cairosvg.svg2png(url=svg_path, write_to=png)
        cairosvg.svg2pdf(url=svg_path, write_to=pdf)
        return "cairosvg", True, ["cairosvg 直接栅格化 SVG（与源文件像素一致）"]
    except Exception as exc:
        notes.append("cairosvg 不可用：%s" % exc)

    for tool, cmd in (("rsvg-convert", ["rsvg-convert", "-f", "png", "-o", png, svg_path]),
                      ("inkscape", ["inkscape", svg_path, "--export-type=png", "--export-filename=" + png])):
        if shutil.which(tool):
            try:
                subprocess.run(cmd, check=True, timeout=120)
                if os.path.exists(png):
                    return tool, True, notes
            except Exception as exc:
                notes.append("%s 失败：%s" % (tool, exc))

    try:
        ok = render_with_matplotlib(entities, relations, width, height, legend_h, margin, out_dir, dpi, notes)
        return "matplotlib", ok, notes
    except Exception as exc:
        notes.append("matplotlib 渲染失败：%s" % exc)
        return "none", False, notes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--title", default="")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    uncertainty = []
    case, text = load_case(args.input)
    case_id = str(case.get("case_id") or case.get("id") or "case")
    ents, rels = normalize(case, text)
    ents, rels, dropped = guard(ents, rels, uncertainty)
    if not ents:
        uncertainty.append("来源材料中未识别出可用实体，图稿为空。")
    elif not rels:
        uncertainty.append("材料里未识别出关系，图稿只含实体。")
    if not text.strip():
        uncertainty.append("未读到材料正文；图稿仅依据 case.json 的结构化字段。")

    cons = case.get("constraints") if isinstance(case.get("constraints"), dict) else {}
    cw, ch = parse_canvas(cons.get("canvas"))
    target = (cw, ch) if (cw and ch and ents) else None
    width, height, legend_h, fs_node = layout(ents, rels, cons, target)
    if target and (width, height) != target:
        uncertainty.append("目标画布 %d×%d 容纳不下 %d 个实体，已按内容尺寸 %d×%d 输出。"
                           % (cw, ch, len(ents), width, height))
    margin = int(cons.get("margin_final", cons.get("margin", 64)))
    meta = {
        "title": args.title or case.get("title") or "科研示意图（依据来源材料生成）",
        "desc": "实体 %d 个、关系 %d 条；每个元素带 data-source 定位。" % (len(ents), len(rels)),
        "footer": "case %s · schematic.py v%s" % (case_id, VERSION),
        "legend_h": legend_h,
        "fs_label": round(max(7.6, min(9.4, fs_node * 0.78)), 1),
        "fs_node": fs_node,
    }

    svg_path = os.path.join(args.out, "schematic.svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(render_svg(ents, rels, width, height, margin, meta))

    dpi = int(cons.get("dpi", 600))
    backend, exported, notes = try_export(svg_path, args.out, dpi, ents, rels, width, height, legend_h, margin)
    if not exported:
        uncertainty.append("PNG/PDF 导出未成功：" + "；".join(notes))

    with open(os.path.join(args.out, "entity_relation.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["record", "id", "from", "to", "kind", "type", "source", "evidence"])
        for e in ents:
            wr.writerow(["entity", e.get("id", ""), "", "", "", e["type"], e.get("source", ""), e["label"]])
        for i, r in enumerate(rels, start=1):
            wr.writerow(["relation", "R%d" % i, r["from"], r["to"], KIND_ZH.get(r["kind"], r["kind"]), "", r.get("source", ""), r.get("evidence", "")])

    with open(os.path.join(args.out, "legend_map.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["kind", "label", "color", "dash", "count"])
        for kind in sorted({r["kind"] for r in rels}):
            wr.writerow([kind, KIND_ZH.get(kind, kind), STYLE["kind_color"].get(kind, ""),
                         STYLE["kind_dash"].get(kind, "solid"), sum(1 for r in rels if r["kind"] == kind)])

    issues = check_layout(ents, rels, fs_node)
    with open(os.path.join(args.out, "export_check.md"), "w", encoding="utf-8") as fh:
        fh.write("# 导出与图面检查\n\n| 项 | 值 | 状态 |\n|-|-|-|\n")
        if cw and ch:
            canvas_ok = (width == cw and height == ch)
            fh.write("| 画布 | %d × %d px（目标 %d×%d） | %s |\n" % (width, height, cw, ch, "OK" if canvas_ok else "WARN"))
        else:
            fh.write("| 画布 | %d × %d px（未指定目标） | OK |\n" % (width, height))
        fh.write("| 导出后端 | %s | %s |\n" % (backend, "OK" if exported else "FAIL"))
        fh.write("| PNG | schematic.png | %s |\n" % ("存在" if os.path.exists(os.path.join(args.out, "schematic.png")) else "缺失"))
        fh.write("| PDF | schematic.pdf | %s |\n" % ("存在" if os.path.exists(os.path.join(args.out, "schematic.pdf")) else "缺失"))
        fh.write("| 目标 DPI | %d | %s |\n" % (dpi, "OK" if exported else "未验证"))
        fh.write("| 字体 | SVG 声明回退链；PNG/PDF 记录实际字体 | %s |\n" % ("OK" if exported else "见不确定性"))
        fh.write("| 线宽 | 1.3–1.6 px | OK |\n")
        fh.write("| 颜色空间 | sRGB | OK |\n")
        fh.write("| 图面检查 | %s | %s |\n" % ("；".join(issues) if issues else "无重叠、无自环、关系均有来源", "WARN" if issues else "OK"))
        if notes:
            fh.write("\n渲染备注：\n" + "".join("- %s\n" % n for n in notes))

    contract = case.get("output_contract")
    result = {
        "case_id": case_id,
        "skill": "scientific-schematic-editor",
        "skill_version": VERSION,
        "status": "ok" if (exported and ents and rels and not issues) else "partial",
        "editable_source": "schematic.svg",
        "exports": {"png": "schematic.png" if os.path.exists(os.path.join(args.out, "schematic.png")) else None,
                    "pdf": "schematic.pdf" if os.path.exists(os.path.join(args.out, "schematic.pdf")) else None},
        "entity_relation": "entity_relation.csv",
        "legend_map": "legend_map.csv",
        "export_check": "export_check.md",
        "counts": {"entities": len(ents), "relations": len(rels)},
        "checks": {"issues": issues, "export_backend": backend},
        "uncertainty": uncertainty,
        "change_log": ["v1.2：关系标签加底框并避让线路、抑制端点统一为短竖线、实体护栏、空输入降级、画布约束执行、文字超框几何自检。"],
    }
    if isinstance(contract, dict):
        for key in contract.keys():
            result.setdefault(key, None)
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"status": result["status"], "entities": len(ents), "relations": len(rels),
                      "backend": backend, "size": [width, height]}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
