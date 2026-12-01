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
    return s[:limit].rstrip("，,、；; ")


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


def build_spine(data: dict, case: dict) -> list[dict]:
    title = case.get("title") or os.path.splitext(os.path.basename(data["meta"]["path"]))[0]
    audience = case.get("audience", "课题组周会")
    minutes = int(case.get("minutes", 12))
    max_slides = int(case.get("max_slides", 9))
    fig_refs = [f["ref"] for f in data["figure_refs"]]
    short = title[:16]

    def fig_for(i):
        return fig_refs[i] if i < len(fig_refs) else None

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

    gaps = _collect(data, ("abstract", "introduction", "front"), paper_mod.GAP_HINT, 12)
    if gaps:
        pages.append({
            "layout": "claim_bullets", "short": short, "claim": _claim_of(gaps[0]["text"]),
            "bullets": [{"text": _clean_sent(g["text"], 62), "locator": g["locator"]} for g in gaps[:3]],
            "source": [{"locator": g["locator"], "type": "text", "quote": _clean_sent(g["text"], 90)}
                       for g in gaps[:2]],
            "say": "把空白点讲成一句可判断的缺口：现在做到哪、缺什么、为什么值得做。",
        })

    methods = _collect(data, ("methods",), None, 14)
    if methods:
        pages.append({
            "layout": "claim_bullets", "short": short, "claim": _claim_of(methods[0]["text"]),
            "bullets": [{"text": _clean_sent(m["text"], 62), "locator": m["locator"]} for m in methods[1:4]],
            "source": [{"locator": m["locator"], "type": "text", "quote": _clean_sent(m["text"], 90)}
                       for m in methods[:2]],
            "say": "方法页只讲「怎么做的三件事」，参数细节留给追问。",
        })

    groups = _result_groups(data)
    budget = max(1, max_slides - len(pages) - 3)
    for gi, g in enumerate(groups[:budget]):
        pages.append({
            "layout": "claim_figure" if (fig_for(gi) and data["images"]) else "claim_bullets",
            "short": short, "claim": _claim_of(g["claim"]["text"]),
            "bullets": [{"text": _clean_sent(b["text"], 62), "locator": b["locator"]} for b in g["bullets"]],
            "figure": fig_for(gi), "numbers": g["claim"]["numbers"],
            "source": [{"locator": g["claim"]["locator"], "type": "text",
                        "quote": _clean_sent(g["claim"]["text"], 90)}] +
                      [{"locator": b["locator"], "type": "text", "quote": _clean_sent(b["text"], 80)}
                       for b in g["bullets"][:2]],
            "say": "这一页只保一个判断，数字就用页上这几个，别再加。",
        })

    concl = _collect(data, ("conclusion",), None, 10)
    if concl:
        pages.append({
            "layout": "claim_bullets", "short": short, "claim": _claim_of(concl[0]["text"]),
            "bullets": [{"text": _clean_sent(c["text"], 62), "locator": c["locator"]} for c in concl[1:4]],
            "source": [{"locator": c["locator"], "type": "text", "quote": _clean_sent(c["text"], 90)}
                       for c in concl[:2]],
            "say": "结论页只留听众能带走的两句，其余进备份。",
        })

    limits = _collect(data, ("conclusion", "discussion", "results", "introduction"),
                      paper_mod.LIMIT_HINT, 10)
    pages.append({
        "layout": "claim_bullets", "short": short,
        "claim": "边界与下一步" if limits else "尚未覆盖的部分",
        "bullets": [{"text": _clean_sent(l["text"], 62), "locator": l["locator"]} for l in limits[:3]]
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

    for i, p in enumerate(pages, start=1):
        p["no"] = i
        p.setdefault("bullets", [])
        p.setdefault("source", [])
        p.setdefault("figure", None)
        p["notes"] = _notes(p, pages[i] if i < len(pages) else None)
    return pages[:max_slides]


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

    kicker_map = {"claim_bullets": "论断", "claim_figure": "证据", "closing": "备份"}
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
    if layout == "claim_figure" and page.get("_image_path"):
        img_w = body_w * 0.55
        fig_box = {"x": m["left"] + 0.28, "y": y, "w": img_w, "h": H - m["bottom"] - y - 0.70}
        rect(fig_box["x"] - 0.08, fig_box["y"] - 0.08, img_w + 0.16, fig_box["h"] + 0.16, C["bg"])
        bx, bw = m["left"] + 0.28 + img_w + 0.50, body_w - img_w - 0.78
    else:
        bx, bw = kx, body_w - 0.34

    n = max(1, len(page["bullets"]))
    bsize = ts["bullet"] + (3.0 if n <= 3 else 1.0)
    gap = 0.95 if n <= 2 else (0.44 if n <= 3 else 0.26)
    for b in page["bullets"]:
        bl = wrap(b["text"], bsize, (bw - 0.30) * 72, meas)
        while len(bl) > 2 and bsize > ts["bullet"] - 3:
            bsize -= 1.5
            bl = wrap(b["text"], bsize, (bw - 0.30) * 72, meas)
        if y + len(bl) * bsize * 1.6 / 72.0 > H - m["bottom"] - 0.50:
            page.setdefault("warnings", []).append("要点溢出被截断：%s" % b["text"][:18])
            break
        rect(bx, y - bsize * 0.26 / 72.0, 0.075, 0.075, C["accent2"])
        ty = y
        for ln in bl:
            txt(bx + 0.30, ty, bw - 0.30, ln, bsize, C["ink"])
            ty += bsize * 1.62 / 72.0
        y = ty + gap

    # 底部信息带：有可核验数值就做数字卡，否则放一条到下一页的过渡带
    nums = [x for x in (page.get("numbers") or []) if x.strip()][:3]
    band_y = H - m["bottom"] - 1.44
    if layout != "closing" and band_y > y + 0.18:
        if nums:
            cw = (body_w - 0.34 - 0.26 * (len(nums) - 1)) / len(nums)
            for i, nv in enumerate(nums):
                cx = kx + i * (cw + 0.26)
                rect(cx, band_y, cw, 0.92, C["bg"])
                rect(cx, band_y, 0.045, 0.92, C["accent"])
                txt(cx + 0.24, band_y + 0.10, cw - 0.3, nv, 31.0, C["accent"], "bold")
                txt(cx + 0.24, band_y + 0.66, cw - 0.3, "原文数值 · 见页脚来源", ts["note"], C["sub"])
        elif next_claim:
            rect(kx, band_y, body_w - 0.34, 0.72, C["bg"])
            rect(kx, band_y, 0.045, 0.72, C["accent2"])
            txt(kx + 0.24, band_y + 0.12, body_w - 0.6,
                "下一页：" + next_claim + ("…" if len(next_claim) >= 34 else ""), ts["note"] + 1.5, C["sub"])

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
                h_in = fb["w"] * ih / float(iw)
                h_in = min(h_in, fb["h"])
                w_in = h_in * iw / float(ih) if h_in < fb["w"] * ih / float(iw) else fb["w"]
                slide.shapes.add_picture(page["_image_path"], Inches(fb["x"]), Inches(fb["y"]),
                                         width=Inches(w_in))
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
    pages = build_spine(data, case)

    meas = Measurer()
    total = len(pages)

    imgs = data.get("images") or []
    ev = 0
    for p in pages:
        if p["layout"] == "claim_figure" and ev < len(imgs):
            p["_image_path"] = os.path.join(out, "assets", imgs[ev]["file"])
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
