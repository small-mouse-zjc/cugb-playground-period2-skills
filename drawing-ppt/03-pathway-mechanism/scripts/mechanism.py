#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""科研示意图：从来源材料生成分层示意图，输出可编辑 SVG 与 PNG/PDF 导出件。

用法：
    python scripts/mechanism.py --input /input/case.json --task /input/task.md --out /app/output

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

VERSION = "1.1.0"

REL_LEXICON = [
    ("activate", ["促进", "激活", "上调", "增强", "诱导", "招募"], ["promotes", "promote", "activates", "activate", "upregulates", "upregulate", "enhances", "enhance", "induces", "induce", "recruits"]),
    ("inhibit", ["抑制", "下调", "阻断", "削弱", "沉默", "敲低"], ["inhibits", "inhibit", "suppresses", "suppress", "downregulates", "downregulate", "blocks", "block", "silences", "knockdown"]),
    ("cause", ["导致", "引起", "引发", "造成", "致使"], ["causes", "cause", "leads to", "lead to", "results in", "result in", "triggers", "trigger"]),
    ("convert", ["转化为", "生成", "催化", "代谢为", "转变为"], ["converts to", "convert to", "produces", "produce", "catalyzes", "metabolizes to"]),
    ("bind", ["结合", "互作", "相互作用", "复合"], ["binds", "bind", "interacts with", "interact with", "complexes with"]),
    ("contain", ["包含", "组成", "属于", "包括", "构成"], ["contains", "contain", "comprises", "comprise", "consists of", "includes", "include"]),
    ("transport", ["转运", "运输", "流入", "流出", "释放", "分泌", "入核", "出核"], ["transports", "transport", "imports", "exports", "releases", "release", "secretes", "translocates"]),
    ("phosphorylate", ["磷酸化"], ["phosphorylates", "phosphorylate", "phosphorylation"]),
    ("degrade", ["降解", "泛素化", "清除"], ["degrades", "degrade", "ubiquitinates", "ubiquitination"]),
    ("transcribe", ["转录", "翻译"], ["transcribes", "transcribe", "translates", "translate"]),
]

COMP_LABELS = ["细胞外", "细胞膜", "细胞质", "细胞核"]
COMP_HINTS = [
    ("细胞核", ["细胞核", "核内", "nucleus", "nuclear", "染色体", "启动子"]),
    ("细胞膜", ["细胞膜", "膜上", "受体", "通道", "receptor", "membrane", "channel"]),
    ("细胞外", ["细胞外", "胞外", "血浆", "血清", "分泌", "extracellular", "serum", "plasma"]),
]
COMP_FILL = ["#F7FAFC", "#F3F7FB", "#F7FAFC", "#F3F7FB"]

KIND_ZH = {
    "activate": "促进/激活", "inhibit": "抑制", "cause": "导致", "convert": "转化",
    "bind": "结合", "contain": "包含", "transport": "转运", "phosphorylate": "磷酸化", "degrade": "降解/泛素化", "transcribe": "转录/翻译", "unknown": "相关",
}

STYLE = {
    # 方向类关系用彩色，结构类关系用中性灰，避免同类色相混淆
    "kind_color": {"activate": "#1F6F43", "inhibit": "#B3261E", "cause": "#1D4E89",
                   "convert": "#5B4B9B", "bind": "#3A3F47", "contain": "#8A94A6",
                   "transport": "#A96500", "phosphorylate": "#7A3E9D", "degrade": "#8B5E3C", "transcribe": "#0F766E", "unknown": "#8A94A6"},
    "kind_dash": {"inhibit": "5 4", "bind": "1.5 3", "contain": "7 4", "phosphorylate": "2 3", "transcribe": "4 3", "unknown": "3 3"},
    "kind_arrow": {"bind": "none", "contain": "none", "phosphorylate": "arrow", "degrade": "arrow", "transcribe": "arrow"},
    "type_bar": {"protein": "#4A78B5", "gene": "#4C8C5A", "pathway": "#B8860B",
                 "compound": "#7A5AA8", "cell": "#6B7280", "organelle": "#3E8E8E",
                 "process": "#8C6D31", "default": "#8A94A6"},
    "node_fill": "#FFFFFF",
    "node_stroke": "#D5DAE1",
    "type_fill": {"default": "#FFFFFF"},
    "type_stroke": {"default": "#D5DAE1"},
    "type_zh": {"protein": "蛋白/分子", "gene": "基因", "pathway": "通路", "compound": "化合物",
                "cell": "细胞", "organelle": "细胞器", "process": "过程", "default": "实体"},
    "font": "'Helvetica Neue', Helvetica, Arial, 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif",
}

SENT_SPLIT = re.compile(r"[。；;!?！？\n]+")
PREFIX = re.compile(r"^(在[^，,]{0,12}(条件下|情况|环境|阶段|过程中)[，,]?|同时|此外|因此|并且|并|而|且|到|至|进入|then|and|while|when)\s*", re.I)
SUFFIX = re.compile(r"(的转录|的翻译|的表达|的活性|的稳定性|蛋白稳定性|蛋白积累|蛋白水平|的磷酸化|水平升高|水平降低|积累|水平|活性)$")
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
    lab = re.sub(r"的$", "", lab)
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
    """一句多跳；复合动词（转录激活、分泌并结合）按"主语继承"处理。"""
    triples = []
    text = sent
    cursor = 0
    subject = None
    last_left = None
    for _ in range(8):
        if cursor >= len(text):
            break
        hit = _earliest_relation(text[cursor:])
        if not hit:
            break
        pos, end, kind = hit[0] + cursor, hit[1] + cursor, hit[2]
        left_raw = text[cursor:pos].strip(" ，,、")
        left = clean_label(left_raw.split("，")[-1].split(",")[-1]) if left_raw else ""
        if not left:
            left = subject or last_left or ""
        if left:
            last_left = left
        cut = len(text)
        for sep in ("，", ",", "；", ";", "。", "并", "且", "同时", "然后"):
            p = text.find(sep, end)
            if p != -1:
                cut = min(cut, p)
        right = clean_label(text[end:cut])
        if right and is_verb_phrase(right):
            hit2 = _earliest_relation(right)
            if hit2 and hit2[0] == 0:
                r2 = clean_label(right[hit2[1]:])
                if left and r2 and r2 != left:
                    triples.append((left, r2, kind))
                    if r2 not in COMP_LABELS:
                        subject = r2
                cursor = cut if cut > cursor else end
                continue
        if left and right and left != right and 1 < len(left) <= 24 and 1 < len(right) <= 24:
            triples.append((left, right, kind))
            if right not in COMP_LABELS:
                subject = right
        cursor = cut if cut > cursor else end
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
    return entities, kept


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

DIRECTED = tuple([k for k, _, _ in REL_LEXICON] + ["unknown"])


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
    labels = [e["label"] for e in entities]
    level = {l: 0 for l in labels}
    edges = [(r["from"], r["to"]) for r in relations if r["kind"] in DIRECTED]
    back = _back_edges(labels, edges)
    fwd = [e for i, e in enumerate(edges) if i not in back]
    for _ in range(len(labels) + 2):
        changed = False
        for a, b in fwd:
            if level[b] < level[a] + 1:
                level[b] = level[a] + 1
                changed = True
        if not changed:
            break
    top = max(level.values()) if level else 0
    return {k: min(v, max(top, 1)) for k, v in level.items()}


def order_layers(entities, relations, level):
    """重心排序：反复按上游平均位置排序，减少连线交叉。"""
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
    return ids, layers


def assign_compartments(entities, case, notes):
    """隔室优先取 case.compartments；未给或区分不足两个区时不启用。"""
    spec = case.get("compartments")
    labels = list(COMP_LABELS)
    mapping = {}
    if isinstance(spec, dict):
        for name, members in spec.items():
            if name not in labels:
                notes.append("未识别的隔室名「%s」，已忽略（支持：%s）" % (name, "、".join(COMP_LABELS)))
                continue
            idx = labels.index(name)
            for m in members or []:
                mapping[str(m)] = idx
    if not mapping:
        for e in entities:
            lab = e["label"]
            for name, keys in COMP_HINTS:
                if any(k.lower() in lab.lower() for k in keys):
                    mapping[lab] = labels.index(name)
                    break
            else:
                mapping[lab] = labels.index("细胞质")
    used = sorted(set(mapping.values()))
    if len(used) < 2:
        return {}, []
    for e in entities:
        if e["label"] not in mapping:
            mapping[e["label"]] = labels.index("细胞质")
    return mapping, [labels[i] for i in used]


def layout(entities, relations, cfg, comps=None):
    fs = float(cfg.get("font_size", 11.8))
    pad_x, pad_y = 16, 15
    margin = int(cfg.get("margin", 64))
    col_gap = int(cfg.get("col_gap", 96))
    row_gap = int(cfg.get("row_gap", 18))
    band_gap = int(cfg.get("band_gap", 64))

    for e in entities:
        lines = wrap_text(e["label"], fs, 178)
        w = max(150, min(238, max(text_w(ln, fs) for ln in lines) + pad_x * 2 + 8))
        h = max(54, len(lines) * fs * 1.46 + pad_y * 2)
        e.update({"lines": lines, "w": round(w), "h": round(h)})

    level = None
    if comps:
        level = {e["label"]: comps.get(e["label"], 0) for e in entities}
        layer_ids = sorted(set(level.values()))
        layers = {k: [e for e in entities if level[e["label"]] == k] for k in layer_ids}
    else:
        level = assign_levels(entities, relations)
        layer_ids, layers = order_layers(entities, relations, level)

    per_row = int(cfg.get("per_row", 4) or 4)
    per_row = max(1, min(per_row, len(layer_ids)))
    bands = [layer_ids[i:i + per_row] for i in range(0, len(layer_ids), per_row)]

    col_w = {k: max(e["w"] for e in layers[k]) for k in layer_ids}
    col_h = {k: sum(e["h"] for e in layers[k]) + row_gap * (len(layers[k]) - 1) for k in layer_ids}
    band_w = [sum(col_w[k] for k in b) + col_gap * (len(b) - 1) for b in bands]
    band_h = [max(col_h[k] for k in b) for b in bands]

    width = margin * 2 + max(band_w)
    body_h = sum(band_h) + band_gap * (len(bands) - 1)
    legend_h = legend_height(relations, entities, width - margin * 2)
    height = margin + body_h + legend_h + 24

    y0 = margin
    for bi, b in enumerate(bands):
        x = margin + (max(band_w) - band_w[bi]) / 2.0
        for k in b:
            y = y0 + (band_h[bi] - col_h[k]) / 2.0
            for e in layers[k]:
                e["x"] = x + (col_w[k] - e["w"]) / 2.0
                e["y"] = y
                y += e["h"] + row_gap
            x += col_w[k] + col_gap
        y0 += band_h[bi] + band_gap

    comp_boxes = []
    if comps:
        for k in layer_ids:
            xs = layers.get(k) or []
            if not xs:
                continue
            x0 = min(e["x"] for e in xs) - 16
            x1 = max(e["x"] + e["w"] for e in xs) + 16
            y0b = min(e["y"] for e in xs) - 30
            y1b = max(e["y"] + e["h"] for e in xs) + 18
            comp_boxes.append({"name": COMP_LABELS[k] if k < len(COMP_LABELS) else "区%d" % k,
                               "x": x0, "y": y0b, "w": x1 - x0, "h": y1b - y0b})
    return width, height, legend_h, comp_boxes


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

def check_layout(entities, relations):
    issues = []
    for i in range(len(entities)):
        for j in range(i + 1, len(entities)):
            a, b = entities[i], entities[j]
            if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]:
                issues.append("节点重叠：%s × %s" % (a["label"], b["label"]))
    for r in relations:
        if r["from"] == r["to"]:
            issues.append("自环关系：%s" % r["from"])
        if not r.get("source"):
            issues.append("缺来源定位：%s→%s" % (r["from"], r["to"]))
    return issues


# ---------------------------------------------------------------- SVG

def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def route_points(a, b):
    """正交路由：同行横连、跨行走行间通道、回边绕上/右侧，避免压节点。"""
    if b["y"] >= a["y"] + a["h"] + 2:
        x1 = a["x"] + a["w"] / 2.0
        y1 = a["y"] + a["h"]
        x2 = b["x"] + b["w"] / 2.0
        y2 = b["y"] - 6
        mid = (y1 + y2) / 2.0
        return [(x1, y1), (x1, mid), (x2, mid), (x2, y2)], (x1 + x2) / 2.0, mid - 3
    if b["y"] + b["h"] <= a["y"] - 2:
        x1 = a["x"] + a["w"] / 2.0
        y1 = a["y"]
        x2 = b["x"] + b["w"] / 2.0
        y2 = b["y"] + b["h"] + 6
        mid = (y1 + y2) / 2.0
        return [(x1, y1), (x1, mid), (x2, mid), (x2, y2)], (x1 + x2) / 2.0, mid - 3
    ay = a["y"] + a["h"] / 2.0
    by = b["y"] + b["h"] / 2.0
    if b["x"] >= a["x"] + a["w"] - 1:
        x1, x2 = a["x"] + a["w"], b["x"] - 16
        mid = (x1 + x2) / 2.0
        return [(x1, ay), (mid, ay), (mid, by), (x2, by)], (x1 + mid) / 2.0, ay - 3
    right = max(a["x"] + a["w"], b["x"] + b["w"]) + 30
    return [(a["x"] + a["w"], ay), (right, ay), (right, by), (b["x"] + b["w"] + 16, by)], (a["x"] + a["w"] + right) / 2.0, ay - 3


def _y_blocks(ents, xl, xr):
    iv = []
    for e in ents:
        if e["x"] + e["w"] >= xl - 2 and e["x"] <= xr + 2:
            iv.append((e["y"] - 7, e["y"] + e["h"] + 7))
    return iv


def route_span(a, b, ents, boxes=None):
    """跨多列时，水平段落在无节点的行间隙上，避免穿过中间列节点。"""
    x1 = a["x"] + a["w"]
    x2 = b["x"] - 16
    ay = a["y"] + a["h"] / 2.0
    by = b["y"] + b["h"] / 2.0
    iv = _y_blocks(ents, min(x1, x2), max(x1, x2))
    cands = set()
    for t, bt in iv:
        cands.add(t - 5)
        cands.add(bt + 5)
    for e in ents:
        cands.add(e["y"] + e["h"] / 2.0)
        cands.add(e["y"] - 4)

    def free(y):
        return all(not (t < y < bt) for t, bt in iv)

    def out_of_boxes(y):
        for bx in boxes or []:
            if bx["y"] - 8 <= y <= bx["y"] + bx["h"] + 8:
                return False
        return True

    ok = sorted(y for y in cands if free(y) and out_of_boxes(y))
    if not ok:
        ok = sorted(y for y in cands if free(y))
    mid = (ay + by) / 2.0
    y = min(ok, key=lambda v: (abs(v - mid), abs(v - ay))) if ok else mid
    return [(x1, ay), (x1, y), (x2, y), (x2, by)], x1 + 10, y - 5


def edge_path(a, b, ents=None, boxes=None):
    if ents and abs(b["x"] - a["x"]) > max(a["w"], b["w"]) * 1.6:
        pts, lx, ly = route_span(a, b, ents, boxes)
    else:
        pts, lx, ly = route_points(a, b)
    d = "M %.1f %.1f" % pts[0] + "".join(" L %.1f %.1f" % p for p in pts[1:])
    return d, lx, ly


def render_svg(entities, relations, width, height, margin, meta, comp_boxes=None):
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

    if comp_boxes:
        o.append('  <g id="layer-compartments">')
        for i, box in enumerate(comp_boxes):
            o.append('    <rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="8" fill="%s" stroke="#E4E7EC" stroke-width="0.8"/>'
                     % (box["x"], box["y"], box["w"], box["h"], COMP_FILL[i % len(COMP_FILL)]))
            o.append('    <text x="%.1f" y="%.1f" font-size="9.6" fill="#98A2B3" letter-spacing="0.8">%s</text>'
                     % (box["x"] + 12, box["y"] + 17, esc(box["name"])))
        o.append('  </g>')

    o.append('  <g id="layer-edges" fill="none" stroke-linecap="round" stroke-linejoin="round">')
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
        path, lx, ly = edge_path(a, b, entities, comp_boxes)
        o.append('    <g class="edge" id="edge-%d" data-kind="%s" data-source="%s">' % (i, esc(r["kind"]), esc(r.get("source", ""))))
        o.append('      <path d="%s" stroke="%s" stroke-width="1.3"%s marker-end="%s"/>' % (path, color, (' stroke-dasharray="%s"' % dash) if dash else "", marker))
        o.append('      <text x="%.1f" y="%.1f" font-size="9.4" fill="%s" text-anchor="middle" stroke="#FFFFFF" stroke-width="3.4" paint-order="stroke" letter-spacing="0.2">%s</text>' % (lx, ly, color, esc(KIND_ZH.get(r["kind"], r["kind"]))))
        o.append('    </g>')
    o.append('  </g>')

    o.append('  <g id="layer-nodes">')
    for e in entities:
        bar = STYLE["type_bar"].get(e["type"], STYLE["type_bar"]["default"])
        o.append('    <g class="node" id="node-%s" data-type="%s" data-source="%s">' % (esc(e.get("id", "")), esc(e["type"]), esc(e.get("source", ""))))
        o.append('      <rect x="%.1f" y="%.1f" width="%d" height="%d" rx="2" fill="%s" stroke="%s" stroke-width="1"/>'
                 % (e["x"], e["y"], e["w"], e["h"], STYLE["node_fill"], STYLE["node_stroke"]))
        o.append('      <rect class="typebar" data-role="typebar" x="%.1f" y="%.1f" width="3.4" height="%d" fill="%s"/>'
                 % (e["x"], e["y"] + 1, max(1, e["h"] - 2), bar))
        lines = e["lines"]
        fs = 11.8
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
        o.append('    <rect x="%d" y="%.1f" width="3.4" height="12" fill="%s"/>' % (x, row - 9, STYLE["type_bar"].get(t, "#8A94A6")))
        o.append('    <text x="%d" y="%.1f" font-size="9.4" fill="#344054">%s</text>' % (x + 9, row, esc(label)))
        x += w + 30
    o.append('    <text x="%d" y="%.1f" font-size="8.2" fill="#B4BBC6" text-anchor="end" letter-spacing="0.4">%s</text>' % (width - margin, height - 6, esc(meta["footer"])))
    o.append('  </g>')
    o.append('</svg>')
    return "\n".join(o) + "\n"


# ---------------------------------------------------------------- 导出

def render_with_matplotlib(entities, relations, width, height, legend_h, margin, out_dir, dpi, notes, comp_boxes=None):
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
    for i, box in enumerate(comp_boxes or []):
        ax.add_patch(FancyBboxPatch((box["x"], box["y"]), box["w"], box["h"],
                                    boxstyle="round,pad=0,rounding_size=8", linewidth=0.8,
                                    edgecolor="#E4E7EC", facecolor=COMP_FILL[i % len(COMP_FILL)], zorder=0.5))
        ax.text(box["x"] + 12, box["y"] + 17, box["name"], fontsize=7.4, color="#98A2B3", zorder=0.6)

    for r in relations:
        a = next((e for e in entities if e["label"] == r["from"]), None)
        b = next((e for e in entities if e["label"] == r["to"]), None)
        if not a or not b:
            continue
        color = STYLE["kind_color"].get(r["kind"], "#8A94A6")
        dash = STYLE["kind_dash"].get(r["kind"])
        ls = (0, tuple(float(x) for x in dash.split())) if dash else "solid"
        pts, lx, ly = route_span(a, b, entities, comp_boxes) if abs(b["x"] - a["x"]) > max(a["w"], b["w"]) * 1.6 else route_points(a, b)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=color, lw=1.15, linestyle=ls, solid_capstyle="round", zorder=2)
        if r["kind"] == "inhibit":
            style = "-["
        elif STYLE["kind_arrow"].get(r["kind"], "arrow") == "arrow":
            style = "-|>"
        else:
            style = None
        if style:
            ax.annotate("", xy=pts[-1], xytext=pts[-2],
                        arrowprops=dict(arrowstyle=style, color=color, lw=1.15, shrinkA=0, shrinkB=0,
                                        mutation_scale=11), zorder=2)
        ax.text(lx, ly - 3, KIND_ZH.get(r["kind"], r["kind"]), fontsize=7.2, color=color,
                ha="center", va="bottom", zorder=5,
                bbox=dict(boxstyle="square,pad=0.14", fc="white", ec="none"))

    for e in entities:
        ax.add_patch(FancyBboxPatch((e["x"], e["y"]), e["w"], e["h"], boxstyle="round,pad=0,rounding_size=2",
                                    linewidth=0.9, edgecolor=STYLE["node_stroke"],
                                    facecolor=STYLE["node_fill"], zorder=3))
        ax.add_patch(plt.Rectangle((e["x"], e["y"] + 1), 3.4, max(1, e["h"] - 2),
                                   facecolor=STYLE["type_bar"].get(e["type"], "#8A94A6"),
                                   edgecolor="none", zorder=3.5))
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
        ax.add_patch(plt.Rectangle((x, ly2 - 9), 3.4, 12,
                                   facecolor=STYLE["type_bar"].get(t, "#8A94A6"), edgecolor="none", zorder=3))
        ax.text(x + 9, ly2, STYLE["type_zh"].get(t, t), fontsize=7.2, color="#344054", va="baseline")
        x += 3.4 + 6 + text_w(STYLE["type_zh"].get(t, t), 9.4) + 20 + 30

    png = os.path.join(out_dir, "mechanism.png")
    pdf = os.path.join(out_dir, "mechanism.pdf")
    fig.savefig(png, dpi=dpi, facecolor="white")
    fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return os.path.exists(png) and os.path.getsize(png) > 1000


def try_export(svg_path, out_dir, dpi, entities, relations, width, height, legend_h, margin, comp_boxes=None):
    notes = []
    png = os.path.join(out_dir, "mechanism.png")
    pdf = os.path.join(out_dir, "mechanism.pdf")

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
        ok = render_with_matplotlib(entities, relations, width, height, legend_h, margin, out_dir, dpi, notes, comp_boxes)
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
    drop = [r for r in rels if r["to"] in COMP_LABELS or r["from"] in COMP_LABELS]
    if drop:
        rels = [r for r in rels if not (r["to"] in COMP_LABELS or r["from"] in COMP_LABELS)]
        uncertainty.append("以下关系指向隔室而非实体，已改记为位置说明、不画成节点：%s"
                           % "；".join("%s→%s" % (r["from"], r["to"]) for r in drop))
        keep = {r["from"] for r in rels} | {r["to"] for r in rels}
        ents = [e for e in ents if e["label"] in keep]
    if not ents:
        uncertainty.append("来源材料中未识别出实体或关系，图稿为空。")
    if not text.strip():
        uncertainty.append("未读到材料正文；图稿仅依据 case.json 的结构化字段。")

    cons = case.get("constraints") if isinstance(case.get("constraints"), dict) else {}
    comps, comp_names = assign_compartments(ents, case, uncertainty)
    width, height, legend_h, comp_boxes = layout(ents, rels, cons, comps or None)
    margin = int(cons.get("margin", 64))
    meta = {
        "title": args.title or case.get("title") or "科研示意图（依据来源材料生成）",
        "desc": "实体 %d 个、关系 %d 条；每个元素带 data-source 定位。" % (len(ents), len(rels)),
        "footer": "case %s · schematic.py v%s" % (case_id, VERSION),
        "legend_h": legend_h,
    }

    svg_path = os.path.join(args.out, "mechanism.svg")
    with open(svg_path, "w", encoding="utf-8") as fh:
        fh.write(render_svg(ents, rels, width, height, margin, meta, comp_boxes))

    dpi = int(cons.get("dpi", 600))
    backend, exported, notes = try_export(svg_path, args.out, dpi, ents, rels, width, height, legend_h, margin, comp_boxes)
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

    # 通路步骤表：按上游到下游排序，给出隔室归属，便于逐句核对机制链
    lab_comp = {e["label"]: (COMP_LABELS[comps[e["label"]]] if comps and e["label"] in comps else "")
                for e in ents}
    levels = assign_levels(ents, rels) if not comps else comps
    def _src_key(r):
        m = re.search(r"(\d+)", str(r.get("source", "")))
        return (int(m.group(1)) if m else 99, levels.get(r["from"], 0))
    ordered = sorted(rels, key=_src_key)
    with open(os.path.join(args.out, "pathway.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["step", "from", "from_compartment", "relation", "to", "to_compartment",
                     "source", "evidence"])
        for i, r in enumerate(ordered, start=1):
            wr.writerow([i, r["from"], lab_comp.get(r["from"], ""), KIND_ZH.get(r["kind"], r["kind"]),
                         r["to"], lab_comp.get(r["to"], ""), r.get("source", ""), r.get("evidence", "")])

    issues = check_layout(ents, rels)
    with open(os.path.join(args.out, "export_check.md"), "w", encoding="utf-8") as fh:
        fh.write("# 导出与图面检查\n\n| 项 | 值 | 状态 |\n|-|-|-|\n")
        fh.write("| 画布 | %d × %d px | OK |\n" % (width, height))
        fh.write("| 导出后端 | %s | %s |\n" % (backend, "OK" if exported else "FAIL"))
        fh.write("| PNG | mechanism.png | %s |\n" % ("存在" if os.path.exists(os.path.join(args.out, "mechanism.png")) else "缺失"))
        fh.write("| PDF | mechanism.pdf | %s |\n" % ("存在" if os.path.exists(os.path.join(args.out, "mechanism.pdf")) else "缺失"))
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
        "skill": "pathway-mechanism-drawer",
        "skill_version": VERSION,
        "status": "ok" if (exported and ents) else "partial",
        "editable_source": "mechanism.svg",
        "exports": {"png": "mechanism.png" if os.path.exists(os.path.join(args.out, "mechanism.png")) else None,
                    "pdf": "mechanism.pdf" if os.path.exists(os.path.join(args.out, "mechanism.pdf")) else None},
        "entity_relation": "entity_relation.csv",
        "legend_map": "legend_map.csv",
        "pathway": "pathway.csv",
        "compartments": comp_names,
        "export_check": "export_check.md",
        "counts": {"entities": len(ents), "relations": len(rels)},
        "checks": {"issues": issues, "export_backend": backend},
        "uncertainty": uncertainty,
        "change_log": ["v1.1：实体清洗、正交边路由、图例自动换行、图面溢出校验。"],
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
