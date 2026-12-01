#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""论文 → 学术 PPT：主线骨架、页级主张、证据映射、讲稿、可编辑 pptx、渲染复核。

CLI:
  python deck.py --case examples/case.example.json --out preview

设计原则
  * 一页一个主张（claim），主张必须挂 locator；页面上出现的数字必须能在 facts 池里找到。
  * 讲稿不复述页面文字，只写讲法、过渡、追问三件事。
  * 版面按模板令牌落位；装不下先降字号，仍装不下才截断并记 warning。
  * 化学式数字走真下标（run 级 baseline=-25000 + 72% 字号）。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

import paper as paper_mod

CJK = re.compile(r"[\u3400-\u9fff]")
CHEM_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9()]+)")
CHEM_OK = re.compile(r"(?:[A-Z][a-z]?[0-9]*|\([A-Za-z0-9]*\)[0-9]*)+")


# --------------------------------------------------------------- 化学式下标
def _is_formula(f: str) -> bool:
    return bool(re.search(r"[0-9]", f)) and bool(CHEM_OK.fullmatch(f))


def chem_runs(text: str) -> list[tuple[str, bool]]:
    """把文本切成 [(片段, 是否下标)]，化学式里的数字标为下标。"""
    out: list[tuple[str, bool]] = []
    pos = 0
    for m in CHEM_RE.finditer(text):
        f = m.group(1)
        if not _is_formula(f):
            continue
        if m.start() > pos:
            out.append((text[pos:m.start()], False))
        buf = ""
        for ch in f:
            if ch.isdigit():
                if buf:
                    out.append((buf, False))
                    buf = ""
                out.append((ch, True))
            else:
                buf += ch
        if buf:
            out.append((buf, False))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False))
    return out or [(text, False)]


# --------------------------------------------------------------- 文本度量
def _font_path():
    for c in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyh.ttf",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
              "/System/Library/Fonts/PingFang.ttc"):
        if os.path.exists(c):
            return c
    return None


class Measurer:
    def __init__(self):
        self.path = _font_path()
        self.cache = {}
        self.font = None
        if self.path:
            try:
                from PIL import ImageFont
                self.font = ImageFont.truetype(self.path, 32)
            except Exception:
                self.font = None

    def width(self, text: str, size: float) -> float:
        if self.font is not None:
            key = (text, int(size))
            if key in self.cache:
                return self.cache[key]
            try:
                w = self.font.getlength(text) * size / 32.0
                self.cache[key] = w
                return w
            except Exception:
                pass
        return sum(size * (1.0 if CJK.match(ch) else 0.56) for ch in text)


TAIL_PUNCT = "，。；：、）》」』】%"


def wrap(text: str, size: float, max_w_pt: float, meas: Measurer) -> list[str]:
    out, line = [], ""
    for tk in re.findall(r"[A-Za-z0-9%\.\,\-\+/()°]+|\s+|.", text):
        cand = line + tk
        if tk in TAIL_PUNCT and line:
            line = cand.rstrip()
            continue
        if meas.width(cand.rstrip(), size) <= max_w_pt or not line:
            line = cand
        else:
            out.append(line.rstrip())
            line = "" if tk.isspace() else tk
    if line.strip():
        out.append(line.rstrip())
    return out or [""]


# --------------------------------------------------------------- 主线抽取
def _clean_sent(s: str, limit: int = 58) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[\-\u2022\s]+", "", s)
    if len(s) <= limit:
        return s
    cut = s[:limit]
    m = max(cut.rfind(ch) for ch in "，、；。：; ")
    if m >= limit * 0.55:
        cut = cut[:m]
    return cut.rstrip("，,、；; ") + "…"


def _claim_of(sent: str, limit: int = 44) -> str:
    """压成一句可讲的页主张：逐分句追加到出现数字为止，避免把关键数值切掉。"""
    s = re.sub(r"^(此外|同时|另外|而且|并且|因此|所以)[，,]?", "", sent.strip())
    parts = [x for x in re.split(r"[，,；;]", s) if x]
    if not parts:
        return s[:limit]
    cand = parts[0]
    i = 1
    while i < len(parts) and not re.search(r"\d", cand) and len(cand) + len(parts[i]) < limit:
        cand += "，" + parts[i]
        i += 1
    if len(cand) < 12 and i < len(parts):
        cand += "，" + parts[i]
    return cand[:limit]


def _numbers(s: str) -> list[str]:
    return paper_mod.NUMERIC.findall(s)


def _collect(data: dict, keys, hint=None, need_len: int = 10) -> list[dict]:
    pool = []
    for sec in data["sections"]:
        if sec["key"] not in keys:
            continue
        for para in sec["paragraphs"]:
            for si, sent in enumerate(para["sentences"], start=1):
                if hint is not None and not hint.search(sent):
                    continue
                if len(sent) < need_len:
                    continue
                pool.append({"text": sent,
                             "locator": "§%s ¶%d S%d" % (sec["title"], para["no"], si),
                             "numbers": _numbers(sent)})
    return pool


def _result_groups(data: dict) -> list[dict]:
    """每个含判断句的段落一页；支撑句不足时从同章其他段落补，仍不足则如实留空。"""
    pool = []
    for sec in data["sections"]:
        if sec["key"] not in ("results", "discussion"):
            continue
        for para in sec["paragraphs"]:
            sents = []
            for si, sent in enumerate(para["sentences"], start=1):
                sents.append({"text": sent,
                              "locator": "§%s ¶%d S%d" % (sec["title"], para["no"], si),
                              "numbers": _numbers(sent)})
            if sents:
                pool.append({"sec": sec["title"], "sents": sents})

    flat = [x for g in pool for x in g["sents"]]
    groups = []
    for g in pool:
        sents = g["sents"]
        claim = None
        for x in sents:
            if paper_mod.CLAIM_HINT.search(x["text"]) or x["numbers"]:
                claim = x
                break
        if claim is None:
            continue
        def _dup(x):
            if claim["text"] in x["text"] or x["text"].startswith(claim["text"][:18]):
                return True
            a = set(re.sub(r"[^\w\u4e00-\u9fff]", "", x["text"]))
            b = set(re.sub(r"[^\w\u4e00-\u9fff]", "", claim["text"]))
            return bool(a and b) and len(a & b) / len(a | b) > 0.45
        bullets = [x for x in sents if x is not claim and len(x["text"]) >= 8 and not _dup(x)][:3]
        if len(bullets) < 2:
            for x in flat:
                if x in sents or x in bullets:
                    continue
                if x["numbers"] or paper_mod.FIG_REF.search(x["text"]):
                    bullets.append(x)
                if len(bullets) >= 3:
                    break
        groups.append({"claim": claim, "bullets": bullets[:3]})
    return groups


def _notes(page: dict, nxt) -> str:
    n = ["【讲法】" + page.get("say", "先给判断，再给证据。")]
    if page.get("source"):
        n.append("【追问】若被问到证据出处，回到 %s；只引用本页出现的数字，不补造未列数据。"
                 % page["source"][0]["locator"])
    if nxt:
        n.append("【过渡】下一页处理「%s」。" % _claim_of(nxt.get("claim") or "下一部分", 16))
    else:
        n.append("【过渡】收尾：留出提问时间，备份页留在文件末尾。")
    return "\n".join(n)


def _kw(x):
    return [w for w in re.findall(r"[\u4e00-\u9fff]{2,}", x) if len(w) >= 2]


def assign_figures(pages, figs):
    """图挂到最像的那页：按 hint 命中长度打分，取最高分且未被占用的页。"""
    taken = set()
    for f in figs:
        hints = f.get("slide_hint") or _kw(f.get("locator", "") + f.get("caption", ""))
        m = re.search(r"§\s*(\d)", f.get("locator", "") or "")
        chap = ("§" + m.group(1)) if m else None
        scored = []
        for p in pages:
            if p["no"] in taken or p["layout"] in ("title", "closing", "roadmap"):
                continue
            if chap and not any(chap in x["locator"] for x in p["source"]):
                continue
            blob = p["claim"] + "".join(b["text"] for b in p["bullets"])
            score = sum(len(h) for h in hints if h in blob)
            if score:
                scored.append((score, -p["no"], p))
        if not scored:
            for p in pages:
                if (p["layout"] == "claim_bullets" and p["no"] not in taken
                        and not p.get("_image_path")
                        and (not chap or any(chap in x["locator"] for x in p["source"]))):
                    scored = [(1, 0, p)]
                    break
        if scored:
            target = max(scored, key=lambda x: (x[0], x[1]))[2]
            target["_image_path"] = f["path"]
            target["_figure_note"] = f.get("caption", "")
            target["figure"] = f.get("id")
            target["layout"] = "claim_figure"
            taken.add(target["no"])
    return pages


def _pad_bullets(pages, data):
    """单页要点不足 3 条时，从同一大章节的事实池补齐，避免大段留白；补的句子带 locator。"""
    pool = data.get("facts") or []
    used = set()
    for p in pages:
        for b in p["bullets"]:
            used.add(re.sub(r"\W", "", b["text"])[:24])
    for p in pages:
        if p["layout"] in ("title", "closing", "roadmap") or p.get("_image_path"):
            continue
        if len(p["bullets"]) >= 3:
            continue
        chap = None
        for src in p["source"]:
            m = re.match(r"§\s*(\d)", src["locator"])
            if m:
                chap = "§" + m.group(1)
                break
        for f in pool:
            if len(p["bullets"]) >= 3:
                break
            if chap and not f["locator"].startswith(chap):
                continue
            key = re.sub(r"\W", "", f["text"])[:24]
            if key in used or len(f["text"]) < 16:
                continue
            c = p.get("claim", "")[:16]
            if c and (f["text"].startswith(c) or c in f["text"]):
                continue
            p["bullets"].append({"text": _clean_sent(f["text"], 76), "locator": f["locator"]})
            used.add(key)
    return pages


def _brief(sent: str, keys=(), limit: int = 38) -> str:
    """挑一个能独立成话的分句：优先命中语义关键词（缺口/工艺/效果），否则退回首分句。"""
    parts = [p.strip() for p in re.split(r"[，,；;]", sent.strip()) if p.strip()]
    if not parts:
        return sent.strip()[:limit]
    for p in parts:
        if keys and any(k in p for k in keys) and len(p) >= 8:
            return p[:limit].rstrip("，,、；; ")
    for p in parts:
        if len(p) >= 12:
            return p[:limit].rstrip("，,、；; ")
    return parts[0][:limit]


def build_spine(data: dict, case: dict) -> list[dict]:
    title = case.get("title") or os.path.splitext(os.path.basename(data["meta"]["path"]))[0]
    audience = case.get("audience", "课题组周会")
    minutes = int(case.get("minutes", 12))
    max_slides = int(case.get("max_slides", 14))
    fig_refs = [f["ref"] for f in data["figure_refs"]]
    short = title[:16]
    groups = _result_groups(data)
    gaps = _collect(data, ("abstract", "introduction", "front"), paper_mod.GAP_HINT, 12)
    methods = _collect(data, ("methods",), None, 14)
    concl = _collect(data, ("conclusion",), None, 10)
    limits = _collect(data, ("conclusion", "discussion", "results", "introduction"),
                      paper_mod.LIMIT_HINT, 10)
    pages = []

    abstract_first = data["abstract_sentences"][0]["text"] if data["abstract_sentences"] else ""
    pages.append({
        "layout": "title", "claim": title, "short": short,
        "kicker": "%s · %d 分钟 · 论文转汇报" % (audience, minutes),
        "takeaway": _clean_sent(abstract_first, 62) if abstract_first else "",
        "meta": "%s　|　%s" % (case.get("authors", "报告人：待填"), case.get("affiliation", "单位：待填")),
        "bullets": [],
        "source": [{"locator": "§题名与摘要区 ¶1", "type": "text", "quote": _clean_sent(abstract_first, 80)}],
        "say": "开场一句话说清这篇工作在解决什么、和今天听众有什么关系，不要念标题。",
    })

    # 路线页：把全篇压成四步，先给听众一张地图
    route = []
    if gaps:
        pick = gaps[0]
        for g in gaps:
            if re.search(r"(难以|尚未|缺乏|瓶颈|挑战|不清|不一致)", g["text"]):
                pick = g
                break
        route.append({"text": "问题 —— " + _brief(
            pick["text"], ("难以", "尚未", "缺乏", "瓶颈", "挑战", "不清")), "locator": pick["locator"]})
    if methods:
        cand = [m for m in methods if ("法制备" in m["text"] or "制备了" in m["text"]
                                       or "合成了" in m["text"])]
        if not cand:
            cand = [m for m in methods if "制备" in m["text"]] or methods
        pick = cand[0]
        route.append({"text": "做法 —— " + _brief(
            pick["text"], ("法制备", "浸渍", "沉积", "水热", "煅烧", "还原"), 42), "locator": pick["locator"]})
    if groups:
        cands = []
        for g in groups:
            cands.append((g["claim"]["text"], g["claim"]["locator"]))
            for b in g["bullets"]:
                cands.append((b["text"], b["locator"]))
        weight = lambda t: t.count("%") * 3 + t.count("wt") + t.count("nm")
        stext, sloc = max(cands, key=lambda x: (weight(x[0]), len(x[0])))
        stext = re.sub(r"^(结果表明|结果显示|数据表明)[，,]", "", stext)
        route.append({"text": "证据 —— " + _brief(stext, ("%", "wt", "nm"), 46), "locator": sloc})
    if concl:
        route.append({"text": "结论 —— " + _brief(
            concl[0]["text"], ("提高", "降低", "抑制", "优于", "使"), 40),
            "locator": concl[0]["locator"]})

    if route:
        pages.append({
            "layout": "roadmap", "short": short,
            "claim": "一页看清全篇：问题、做法、证据、结论",
            "bullets": route[:4],
            "source": [{"locator": "§全文（路线图，逐条回溯见后页）", "type": "text",
                        "quote": "、".join(_clean_sent(r["text"], 30) for r in route[:2])}],
            "say": "这一页只给地图，细节留给后面四段，别在这里展开任何一条。",
        })

    if gaps:
        pages.append({
            "layout": "claim_bullets", "short": short, "claim": _claim_of(gaps[0]["text"]),
            "bullets": [{"text": _clean_sent(g["text"], 76), "locator": g["locator"]} for g in gaps[:3]],
            "source": [{"locator": g["locator"], "type": "text", "quote": _clean_sent(g["text"], 90)}
                       for g in gaps[:2]],
            "say": "把空白点讲成一句可判断的缺口：现在做到哪、缺什么、为什么值得做。",
        })

    if methods:
        lead = methods[0]["text"]
        for m in methods[:6]:
            if re.search(r"(采用|通过|以.{0,12}法制备|制备了|本文.{0,6}(构建|提出))", m["text"]):
                lead = m["text"]
                break
        pages.append({
            "layout": "claim_bullets", "short": short, "claim": _claim_of(lead),
            "bullets": [{"text": _clean_sent(m["text"], 76), "locator": m["locator"]} for m in methods[1:4]],
            "source": [{"locator": m["locator"], "type": "text", "quote": _clean_sent(m["text"], 90)}
                       for m in methods[:2]],
            "say": "方法页只讲「怎么做的三件事」，参数细节留给追问。",
        })
        if len(methods) > 4:
            pages.append({
                "layout": "claim_bullets", "short": short,
                "claim": _claim_of(methods[4]["text"]),
                "bullets": [{"text": _clean_sent(m["text"], 76), "locator": m["locator"]}
                            for m in methods[4:8]],
                "source": [{"locator": methods[4]["locator"], "type": "text",
                            "quote": _clean_sent(methods[4]["text"], 90)}],
                "say": "评价条件与表征手段集中在这页，报数字前先交代口径。",
            })

    budget = max(1, max_slides - 5)
    for g in groups[:budget]:
        lead_text, lead_loc, rest = g["claim"]["text"], g["claim"]["locator"], list(g["bullets"])
        if (re.match(r"^\s*(表|图|Fig|Table)\s*\d+", lead_text)
                or re.search(r"(见|如)(图|表)\s*\d+", lead_text)) and rest:
            lead_text, lead_loc = rest[0]["text"], rest[0]["locator"]
            rest = rest[1:]
        pages.append({
            "layout": "claim_bullets", "short": short, "claim": _claim_of(lead_text),
            "bullets": [{"text": _clean_sent(b["text"], 76), "locator": b["locator"]} for b in rest],
            "numbers": g["claim"]["numbers"],
            "source": [{"locator": lead_loc, "type": "text",
                        "quote": _clean_sent(lead_text, 90)}] +
                      [{"locator": b["locator"], "type": "text", "quote": _clean_sent(b["text"], 80)}
                       for b in rest[:2]],
            "say": "这一页只保一个判断，数字就用页上这几个，别再加。",
        })

    if concl:
        pages.append({
            "layout": "claim_bullets", "short": short, "claim": _claim_of(concl[0]["text"]),
            "bullets": [{"text": _clean_sent(c["text"], 76), "locator": c["locator"]} for c in concl[1:4]],
            "source": [{"locator": c["locator"], "type": "text", "quote": _clean_sent(c["text"], 90)}
                       for c in concl[:2]],
            "say": "结论页只留听众能带走的两句，其余进备份。",
        })

    pages.append({
        "layout": "claim_bullets", "short": short,
        "claim": "边界与下一步" if limits else "尚未覆盖的部分",
        "bullets": [{"text": _clean_sent(l["text"], 76), "locator": l["locator"]} for l in limits[:3]]
        or [{"text": "原文未单列局限段，此页留空待作者补充，不代写结论。", "locator": "§全文（未检出局限表述）"}],
        "source": [{"locator": l["locator"], "type": "text", "quote": _clean_sent(l["text"], 90)}
                   for l in limits[:2]] or [{"locator": "§全文（未检出局限表述）", "type": "text",
                                             "quote": "未检出局限表述"}],
        "say": "主动交待边界，比被追问时补强更可信。",
    })

    pages.append({
        "layout": "closing", "short": short, "claim": "备份与致谢",
        "bullets": [{"text": "备份图：%s" % ("、".join(fig_refs[:3]) if fig_refs else "原始图表"),
                     "locator": "§图表清单"},
                    {"text": "数据、单位与图注以原文为准，本页不新增结论", "locator": "§全文"}],
        "source": [{"locator": "§图表清单", "type": "figure", "quote": ", ".join(fig_refs[:6]) or "无"}],
        "say": "备份页用于接追问，不主动展开。",
    })

    for p in pages:
        c = p.get("claim", "")[:16]
        p["bullets"] = [b for b in p.get("bullets", [])
                        if not (c and (b["text"].startswith(c) or c in b["text"]))]

    pages = pages[:max_slides]
    for i, p in enumerate(pages, start=1):
        p["no"] = i
        p.setdefault("bullets", [])
        p.setdefault("source", [])
        p.setdefault("figure", None)

    assign_figures(pages, data.get("_figures") or [])
    _pad_bullets(pages, data)

    for i, p in enumerate(pages):
        p["notes"] = _notes(p, pages[i + 1] if i + 1 < len(pages) else None)
    return pages


# --------------------------------------------------------------- 版面
def layout_page(page: dict, tpl: dict, meas: Measurer, total: int, next_claim: str = "") -> dict:
    W, H = tpl["size"]
    m = tpl["margin"]
    ts = tpl["type_scale"]
    C = tpl["colors"]
    body_w = W - m["left"] - m["right"]
    boxes, shapes = [], []

    def rect(x, y, w, h, fill):
        shapes.append({"x": x, "y": y, "w": w, "h": h, "fill": fill})

    def txt_top(x, top, w, text, size, color, weight="normal", align="left"):
        """top 指文字的视觉上边缘；补偿 PPT 文本框默认的上移量，避免文字压住底框。"""
        txt(x, top + size * 0.92 / 72.0, w, text, size, color, weight, align)

    def txt(x, y, w, text, size, color, weight="normal", align="left"):
        boxes.append({"x": x, "y": y, "w": w, "align": align,
                      "lines": [{"text": text, "size": size, "color": color, "y": y, "weight": weight}]})

    rect(0, 0, W, 0.075, C["accent"])
    layout = page["layout"]
    if layout != "title":
        rect(0, 0.075, 0.085, H - 1.2, C["accent2"])

    def footer():
        y = H - m["bottom"] + 0.30
        rect(m["left"], H - m["bottom"] + 0.06, body_w, 0.008, C["rule"])
        txt(m["left"] + 0.24, y, body_w * 0.7, page.get("short", ""), ts["page_no"], C["sub"])
        txt(W - m["right"] - 1.2, y, 1.2, "%d / %d" % (page["no"], total),
            ts["page_no"], C["sub"], align="right")

    y = m["top"] + 0.34

    if layout == "title":
        rect(0, 0.075, 4.35, H - 0.075, C["bg"])
        rect(4.35, 0.075, 0.06, H - 0.075, C["accent"])
        x = 4.94
        w = W - x - m["right"]
        if page.get("kicker"):
            txt(x, y + 0.42, w, page["kicker"], ts["subtitle"], C["accent2"])
            y += 1.05
        size = ts["title"]
        lines = wrap(page["claim"], size, w * 72, meas)
        while len(lines) > 3 and size > ts["title"] - 10:
            size -= 3
            lines = wrap(page["claim"], size, w * 72, meas)
        for ln in lines:
            txt(x, y, w, ln, size, C["ink"], "bold")
            y += size * 1.42 / 72.0
        y += 0.22
        rect(x, y, 1.1, 0.045, C["accent"])
        y += 0.44
        if page.get("meta"):
            txt(x, y, w, page["meta"], ts["bullet"], C["sub"])
            y += 0.44
        if page.get("takeaway"):
            tk = wrap("一句话：" + page["takeaway"], ts["bullet"], w * 72, meas)
            for ln in tk[:3]:
                txt(x, y, w, ln, ts["bullet"], C["ink"])
                y += ts["bullet"] * 1.62 / 72.0
        footer()
        return {"no": page["no"], "layout": layout, "boxes": boxes, "shapes": shapes}

    kicker_map = {"claim_bullets": "论断", "claim_figure": "证据", "roadmap": "路线", "closing": "备份"}
    label = kicker_map.get(layout, "内容")
    kx = m["left"] + 0.28
    txt(kx, y, 1.6, label, ts["note"], C["accent2"])
    tx = kx + meas.width(label, ts["note"]) / 72.0 + 0.14
    rect(tx, y - 0.055, 0.34, 0.02, C["accent2"])
    y += 0.40

    size = ts["claim"]
    lines = wrap(page["claim"], size, (body_w - 0.28) * 72, meas)
    while len(lines) > 2 and size > ts["claim"] - 6:
        size -= 2
        lines = wrap(page["claim"], size, (body_w - 0.28) * 72, meas)
    for ln in lines:
        txt(kx, y, body_w, ln, size, C["ink"], "bold")
        y += size * 1.36 / 72.0
    y += 0.24
    rect(kx, y, 0.9, 0.035, C["rule"])
    y += 0.42

    fig_box = None
    if page.get("_image_path"):
        from PIL import Image as _Img
        px_w, px_h = _Img.open(page["_image_path"]).size
        in_w, in_h = px_w / 210.0, px_h / 210.0
        max_w = body_w * 0.56
        fig_y = y - 0.10
        max_h = H - m["bottom"] - 1.00 - fig_y
        scale = min(max_w / in_w, max_h / in_h)
        w_in, h_in = in_w * scale, in_h * scale
        fig_box = {"x": W - m["right"] - w_in + 0.02, "y": fig_y + (max_h - h_in) / 2.0,
                   "w": w_in, "h": h_in}
        rect(fig_box["x"] - 0.10, fig_box["y"] - 0.10, w_in + 0.20, h_in + 0.06, C["bg"])
        bx, bw = kx, body_w - w_in - 0.62
    else:
        bx, bw = kx, body_w - 0.34

    n = max(1, len(page["bullets"]))
    avail_bottom = H - m["bottom"] - (1.78 if (page.get("numbers") or next_claim) else 0.56)
    avail = avail_bottom - y

    def plan(size):
        rows = []
        for b in page["bullets"]:
            line = wrap(b["text"], size, (bw - 0.30) * 72, meas)
            while len(line) > 3 and size > ts["bullet"] - 3:
                size -= 1.0
                line = wrap(b["text"], size, (bw - 0.30) * 72, meas)
            rows.append(line)
        height = sum(len(r) * size * 1.62 / 72.0 for r in rows)
        gapn = max(1, len(rows) - 1)
        return rows, height, (avail - height) / gapn

    bsize = ts["bullet"] + (0.5 if fig_box else 2.0)
    rows, used_h, gap = plan(bsize)
    while used_h > avail and bsize > ts["bullet"] - 3.0:
        bsize -= 1.0
        rows, used_h, gap = plan(bsize)
    while gap > 1.70 and bsize < ts["bullet"] + 7.0:
        bsize += 0.5
        rows, used_h, gap = plan(bsize)
    gap = max(0.22, min(gap, 1.70))
    if used_h > avail:
        page.setdefault("warnings", []).append("要点区偏高 %.2f in，已按最小间距压缩" % (used_h - avail))
    for b, bl in zip(page["bullets"], rows):
        rect(bx, y - bsize * 0.26 / 72.0, 0.075, 0.075, C["accent2"])
        ty = y
        for ln in bl:
            txt(bx + 0.30, ty, bw - 0.30, ln, bsize, C["ink"])
            ty += bsize * 1.62 / 72.0
        y = ty + gap

    # 底部信息带：有可核验数值就做数字卡，否则放一条到下一页的过渡带
    nums = [x for x in (page.get("numbers") or []) if x.strip()][:3]
    band_y = H - m["bottom"] - 1.44
    band_w = bw if fig_box else body_w - 0.34
    if layout != "closing" and band_y > y - 0.10:
        if nums:
            cw = (band_w - 0.26 * (len(nums) - 1)) / len(nums)
            for i, nv in enumerate(nums):
                cx = kx + i * (cw + 0.26)
                rect(cx, band_y, cw, 0.86, C["bg"])
                rect(cx, band_y, 0.045, 0.86, C["accent"])
                vsize = 26.0
                while meas.width(nv, vsize) / 72.0 > cw - 0.52 and vsize > 15:
                    vsize -= 1.5
                txt_top(cx + 0.24, band_y + 0.10, cw - 0.3, nv, vsize, C["accent"], "bold")
                txt_top(cx + 0.24, band_y + 0.60, cw - 0.3, "原文数值 · 见页脚来源",
                        ts["note"], C["sub"])
        elif next_claim and not fig_box:
            rect(kx, band_y, body_w - 0.34, 0.72, C["bg"])
            rect(kx, band_y, 0.045, 0.72, C["accent2"])
            txt_top(kx + 0.24, band_y + 0.20, body_w - 0.6,
                    "下一页：" + next_claim + ("…" if len(next_claim) >= 34 else ""),
                    ts["note"] + 1.5, C["sub"])

    if fig_box and page.get("_figure_note"):
        txt_top(fig_box["x"], fig_box["y"] + fig_box["h"] + 0.22, fig_box["w"],
                page["_figure_note"], ts["note"] - 0.5, C["sub"])

    if page["source"]:
        sy = H - m["bottom"] - 0.10
        txt(m["left"] + 0.28, sy, body_w,
            "来源：" + page["source"][0]["locator"], ts["note"], C["sub"])
    footer()
    out = {"no": page["no"], "layout": layout, "boxes": boxes, "shapes": shapes}
    if fig_box:
        page["_figure_box"] = fig_box
    return out


def write_pptx(pages, tpl, out_path):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.enum.shapes import MSO_SHAPE
    from lxml import etree

    prs = Presentation()
    prs.slide_width = Inches(tpl["size"][0])
    prs.slide_height = Inches(tpl["size"][1])
    blank = prs.slide_layouts[6]
    C = tpl["colors"]
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"

    def rgb(h):
        return RGBColor.from_string(h)

    for page in pages:
        slide = prs.slides.add_slide(blank)
        for s in page.get("shapes", []):
            sp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(s["x"]), Inches(s["y"]),
                                        Inches(s["w"]), Inches(max(s["h"], 0.006)))
            sp.line.fill.background()
            sp.fill.solid()
            sp.fill.fore_color.rgb = rgb(s["fill"])
            sp.shadow.inherit = False
        for box in page.get("boxes", []):
            line = box["lines"][0]
            size = line["size"]
            tb = slide.shapes.add_textbox(Inches(box["x"]), Inches(line["y"] - size * 0.92 / 72.0),
                                          Inches(box["w"] + 0.12), Inches(size * 1.75 / 72.0))
            tf = tb.text_frame
            tf.word_wrap = False
            tf.margin_left = 0
            tf.margin_right = 0
            tf.margin_top = 0
            tf.margin_bottom = 0
            tf.vertical_anchor = MSO_ANCHOR.TOP
            para = tf.paragraphs[0]
            para.alignment = PP_ALIGN.RIGHT if box.get("align") == "right" else PP_ALIGN.LEFT
            for seg, is_sub in chem_runs(line["text"]):
                if not seg:
                    continue
                r = para.add_run()
                r.text = seg
                r.font.size = Pt(round(size * 0.72, 1) if is_sub else size)
                r.font.name = tpl["fonts"]["latin"]
                r.font.color.rgb = rgb(line["color"])
                r.font.bold = line.get("weight") == "bold"
                rPr = r._r.get_or_add_rPr()
                if is_sub:
                    rPr.set("baseline", "-25000")
                ea = rPr.find(ns + "ea")
                if ea is None:
                    ea = etree.SubElement(rPr, ns + "ea")
                ea.set("typeface", tpl["fonts"]["cjk"])
        fb = page.get("_figure_box")
        if fb and page.get("_image_path"):
            try:
                from PIL import Image
                iw, ih = Image.open(page["_image_path"]).size
                scale = min(fb["w"] / float(iw), fb["h"] / float(ih))
                w_in, h_in = iw * scale, ih * scale
                slide.shapes.add_picture(page["_image_path"],
                                         Inches(fb["x"] + (fb["w"] - w_in) / 2.0),
                                         Inches(fb["y"] + (fb["h"] - h_in) / 2.0),
                                         width=Inches(w_in), height=Inches(h_in))
            except Exception:
                page.setdefault("warnings", []).append("配图插入失败：%s" % page["_image_path"])
        notes = slide.notes_slide.notes_text_frame
        notes.text = page["notes"]
    prs.save(out_path)
    return {"slides": len(pages), "path": out_path}


# --------------------------------------------------------------- 输出
def write_slide_map(pages, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["slide_no", "layout", "claim", "source_locator", "source_type", "figure_ref",
                    "numbers_on_slide", "evidence_status", "notes_chars", "warnings"])
        for p in pages:
            src = p["source"][0] if p["source"] else {}
            w.writerow([p["no"], p["layout"], p["claim"], src.get("locator", ""), src.get("type", ""),
                        p.get("figure") or "", " ".join(p.get("numbers") or []),
                        "mapped" if p["source"] else "unmapped", len(p["notes"]),
                        "; ".join(p.get("warnings", []))])


def write_notes(pages, path):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# 逐页讲稿（与页面文字分离）\n\n")
        for p in pages:
            fh.write("## 第 %d 页　%s\n\n%s\n\n" % (p["no"], p["claim"], p["notes"]))


def jaccard(a, b):
    sa = set(re.sub(r"[^\w\u4e00-\u9fff]", "", a))
    sb = set(re.sub(r"[^\w\u4e00-\u9fff]", "", b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv[1:])

    case_path = os.path.abspath(args.case)
    case = json.load(open(case_path, encoding="utf-8"))
    base = os.path.dirname(case_path)
    paper_path = case["paper"]["path"]
    if not os.path.isabs(paper_path):
        paper_path = os.path.join(base, paper_path)
    tpl_path = case.get("template") or "template.example.json"
    if not os.path.isabs(tpl_path):
        tpl_path = os.path.join(base, tpl_path)
    tpl = json.load(open(tpl_path, encoding="utf-8"))

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    data = paper_mod.parse(paper_path, out)
    import figures
    made, fig_skipped = figures.build(case.get("figures"), os.path.join(out, "assets"))
    data["_figures"] = [dict(sp, path=made[sp["id"]]) for sp in (case.get("figures") or [])
                        if sp.get("id") in made]
    pages = build_spine(data, case)

    meas = Measurer()
    total = len(pages)

    imgs = data.get("images") or []
    ev = 0
    for p in pages:
        if ev < len(imgs) and p["layout"] == "claim_bullets":
            p["_image_path"] = os.path.join(out, "assets", imgs[ev]["file"])
            p["_figure_note"] = "原文位图：%s" % imgs[ev]["file"]
            p["figure"] = imgs[ev]["file"]
            p["layout"] = "claim_figure"
            ev += 1

    model = []
    for idx, p in enumerate(pages):
        nxt = pages[idx + 1]["claim"] if idx + 1 < len(pages) else ""
        m = layout_page(p, tpl, meas, total, _claim_of(nxt, 34))
        p["boxes"], p["shapes"] = m["boxes"], m["shapes"]
        model.append(m)

    pptx_path = os.path.join(out, "deck.pptx")
    info = write_pptx(pages, tpl, pptx_path)

    import render
    r = render.export(pptx_path, model, tpl, out)

    write_slide_map(pages, os.path.join(out, "slide_map.csv"))
    write_notes(pages, os.path.join(out, "notes.md"))

    checks = [{"slide": p["no"], "notes_body_overlap": round(jaccard(p["claim"], p["notes"]), 3),
               "notes_ok": jaccard(p["claim"], p["notes"]) < 0.55} for p in pages]
    facts_text = " ".join(f["text"] for f in data["facts"])
    unsupported = [{"slide": p["no"], "number": n}
                   for p in pages for n in (p.get("numbers") or []) if n not in facts_text]
    ok_render = r["status"] == "rendered"
    status = "ok" if ok_render and not unsupported else ("partial" if r["status"] != "failed" else "failed")

    result = {
        "case_id": case.get("case_id", os.path.basename(base)),
        "status": status,
        "outputs": {
            "pptx": "deck.pptx",
            "pdf": os.path.basename(r["pdf"]) if r["pdf"] else None,
            "png": [os.path.basename(x) for x in r["pngs"]],
            "review_only_png": [os.path.basename(x) for x in r["review_only"]],
            "slide_map": "slide_map.csv", "notes": "notes.md", "export_check": "export_check.md",
        },
        "template": {"name": tpl.get("name"), "size": tpl["size"], "version": tpl.get("version")},
        "slides": [{"no": p["no"], "layout": p["layout"], "claim": p["claim"],
                    "source": p["source"][:2], "figure_ref": p.get("figure"),
                    "numbers": p.get("numbers") or [], "warnings": p.get("warnings", [])} for p in pages],
        "figures": {"drawn": [os.path.basename(v) for v in made.values()], "skipped": fig_skipped,
                    "pdf_images_used": ev},
        "sources": {"paper": os.path.basename(paper_path), "kind": data["meta"]["kind"],
                    "pages": data["meta"]["pages"], "sections": [s["title"] for s in data["sections"]]},
        "checks": checks,
        "unsupported_numbers": unsupported,
        "uncertainty": ([
            "渲染引擎：%s；状态 %s" % ((r["engine_log"][-1].get("engine") if r["engine_log"] else "none"),
                                  r["status"]),
            "若原文未检出局限表述，局限页只标注未检出，不代写结论。",
        ] + (["部分数字未能与原文 facts 对齐：%s" % unsupported] if unsupported else [])),
        "changes": [{"step": "spine", "note": "按 问题→做法→证据→结论→边界 重排，不按段落顺序搬运"},
                    {"step": "notes", "note": "讲稿只写讲法/过渡/追问，不复述页面文字"},
                    {"step": "chem", "note": "化学式数字为真下标（run baseline=-25000）"}],
    }
    json.dump(result, open(os.path.join(out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    with open(os.path.join(out, "export_check.md"), "w", encoding="utf-8") as fh:
        fh.write("# 导出与渲染检查\n\n")
        fh.write("- 页面尺寸：%.2f × %.2f 英寸（16:9）\n" % tuple(tpl["size"]))
        fh.write("- 幻灯片数：%d（上限 %s）\n" % (info["slides"], case.get("max_slides", 9)))
        fh.write("- 渲染状态：**%s**\n" % r["status"])
        for e in r["engine_log"]:
            fh.write("  - %s → %s %s\n" % (e.get("engine"), "ok" if e.get("ok") else "failed",
                                           (e.get("reason") or "")[:120]))
        fh.write("- PDF：%s\n" % (os.path.basename(r["pdf"]) if r["pdf"] else "无"))
        fh.write("- PNG：%d 张%s\n" % (len(r["pngs"]) + len(r["review_only"]),
                                       "（复核图，非 Office 渲染）" if r["review_only"] else "（真渲染）"))
        fh.write("- 字体：正文 %s / 西文 %s；缺失时回退 Noto Sans CJK 并按降级字号重排\n"
                 % (tpl["fonts"]["cjk"], tpl["fonts"]["latin"]))
        bad = [c for c in checks if not c["notes_ok"]]
        fh.write("- 讲稿与页面文字重合度：%s\n" % ("全部通过（<0.55）" if not bad else "超标页 %s" % bad))
        if unsupported:
            fh.write("- 未对齐数字：%s\n" % unsupported)
        warn = [(p["no"], p["warnings"]) for p in pages if p.get("warnings")]
        fh.write("- 版面告警：%s\n" % ("无" if not warn else warn))

    print(json.dumps({"status": status, "slides": info["slides"], "render": r["status"],
                      "pdf": bool(r["pdf"]), "png": len(r["pngs"]),
                      "unsupported": len(unsupported)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    raise SystemExit(main(sys.argv))
