# -*- coding: utf-8 -*-
"""模板与格式适配主流程：源材料 + 模板 → 可编辑 pptx + 页级证据映射 + 一致性报告。

调用：
    python fit.py --case /input/case.json --out /app/output
    python fit.py --case examples/case.example.json --out /tmp/out --template examples/demo/template.pptx

流程固定为五步，任何一步失败都写进 result.json 的 status/limits，不静默：
  1 探模板：母版/版式/占位符 → 版式角色表
  2 读源材料：标题/章节/句子/图注 → 页级计划
  3 逐页装配：新页来自模板版式，文本落在占位符，字号取阶梯
  4 图表适配：等比 contain + 图号绑定 + 正文引用核对
  5 一致性 + 导出 + 证据落盘
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import geom
import paper
import probe
import theme
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

SKILL_NAME = "deck-template-fit"
VERSION = "1.0.0"

ANNOUNCE = re.compile(
    r"^(本文|本研究|我们|作者|该研究|结果表明|结果发现|研究发现|总体而言|综上|in this (?:study|work|paper)|we |here we )",
    re.I,
)
TAIL = "。；;，,：:"


# ---------------------------------------------------------------- 文本断言化

BAD_END = "的地得了与和及或在为把将对从到使让并且就都也还再才时数达至成获得受可"


def _fix_tail(s, floor=10):
    """去掉被截断的尾段：半句、以虚词/量词收尾、或停在数字上。"""
    segs = [x.strip() for x in re.split(r"[，,；;]", s) if x.strip()]
    if len(segs) <= 1:
        return s
    while segs:
        last = segs[-1]
        bad = len(last) < 5 or last[-1] in BAD_END or re.search(r"\d[\d\s.]*$", last)
        if not bad:
            break
        segs.pop()
        if len("，".join(segs)) < floor:
            break
    return "，".join(segs)


def assertion(sentence, max_chars=32):
    """把陈述句压成一句可在标题位放下的主张：去宣告前缀，按分句累积到容量，必要时补半句。"""
    s = ANNOUNCE.sub("", (sentence or "").strip()).strip(" ，,：:")
    s = s.rstrip(TAIL)
    if len(s) <= max_chars:
        return s
    parts, buf = [], ""
    for ch in s:
        buf += ch
        if ch in "，；,;":
            parts.append(buf.strip(" ，,；;"))
            buf = ""
    if buf.strip():
        parts.append(buf.strip(" ，,；;"))
    acc = ""
    for p in parts:
        trial = (acc + "，" + p) if acc else p
        if len(trial) <= max_chars:
            acc = trial
        else:
            break
    if len(acc) < 14:
        acc = s[:max_chars]
    return _fix_tail(acc.rstrip(TAIL))


def clip_bullet(sentence, max_chars=64):
    s = (sentence or "").strip()
    s = ANNOUNCE.sub("", s).strip(" ，,：:")
    s = s.rstrip("。；;")
    if len(s) <= max_chars:
        return s
    for mark in ("，", "；", ",", ";"):
        cut = s[:max_chars].rfind(mark)
        if cut >= max_chars * 0.5:
            return s[:cut]
    return s[:max_chars]


# ---------------------------------------------------------------- 页级计划

def build_plan(doc, cfg):
    pages = []
    title = doc["title"]
    subtitle_bits = [cfg.get("audience") or "", cfg.get("occasion") or "", cfg.get("author") or ""]
    subtitle = " · ".join([b for b in subtitle_bits if b]) or "学术汇报"
    pages.append({"role": "cover", "claim": title, "subtitle": subtitle, "locator": "L1"})

    heads = [s["heading"] for s in doc["sections"] if not re.search(r"reference|参考文献|acknowledg|致谢", s["heading"], re.I)]
    heads = [re.sub(r"^\d+(?:\.\d+)*[\.\s、]*", "", h).strip() for h in heads]
    heads = [h for h in heads if not re.match(r"^(正文|摘要|abstract)", h, re.I) and h]
    if len(heads) > 6:
        heads = heads[:5] + [heads[-1]]
    if len(heads) > 1:
        pages.append({"role": "agenda", "claim": "汇报提纲", "items": heads})

    figs = {f["id"]: f for f in doc["figures"]}
    used_figs = set()
    body_budget = max(3, int(cfg.get("max_slides", 14)) - 3)
    for sec in doc["sections"]:
        head = sec["heading"]
        if re.search(r"reference|参考文献|acknowledg|致谢", head, re.I):
            continue
        sents = paper.pick_sentences(sec, limit=4)
        if not sents:
            continue
        joined = " ".join(sents)
        if title[:12] in joined and len(joined) <= len(title) + 40:
            continue
        if len(pages) >= body_budget:
            break
        claim = assertion(sents[0], 32)
        bullets = [clip_bullet(s) for s in sents[1:4]]
        loc = paper.locate(sec, sents[0])
        fig = None
        for fid, f in figs.items():
            if fid in used_figs:
                continue
            if f["label"].replace(" ", "") in sec.get("text", "").replace(" ", ""):
                fig = fid
                break
        pages.append(
            {
                "role": "chart" if fig else "content",
                "claim": claim,
                "bullets": bullets,
                "locator": loc,
                "fig": fig,
            }
        )
        if fig:
            used_figs.add(fig)

    for fid, f in figs.items():
        if fid in used_figs or len(pages) >= body_budget:
            continue
        pages.append(
            {
                "role": "chart",
                "claim": assertion(f["caption"], 26),
                "bullets": [clip_bullet(f["caption"], 72)],
                "locator": f"图注 L{f['line']}",
                "fig": fid,
            }
        )
        used_figs.add(fid)

    if len(pages) >= 2:
        pages.append(
            {
                "role": "closing",
                "claim": "结论与边界",
                "bullets": [clip_bullet(s) for s in paper.pick_sentences(doc["sections"][-1], limit=3)] or ["结论待补充"],
                "locator": paper.locate(doc["sections"][-1], ""),
            }
        )
    return pages


# ---------------------------------------------------------------- 写入占位符

def set_bullet(p, char=None, mar_pt=14):
    """显式指定项目符号与符号字体；不需要符号时写 buNone，避免继承版式里的 Arial 圆点。"""
    pPr = p._p.get_or_add_pPr()
    for tag in ("a:buFont", "a:buChar", "a:buNone", "a:buAutoNum"):
        for old in pPr.findall(qn(tag)):
            pPr.remove(old)
    if char:
        pPr.set("marL", str(geom.pt_to_emu(mar_pt)))
        pPr.set("indent", str(-geom.pt_to_emu(mar_pt)))
        pPr.append(pPr.makeelement(qn("a:buFont"), {"typeface": "Times New Roman"}))
        pPr.append(pPr.makeelement(qn("a:buChar"), {"char": char}))
    else:
        pPr.set("marL", "0")
        pPr.set("indent", "0")
        pPr.append(pPr.makeelement(qn("a:buNone"), {}))


def write_paragraphs(tf, texts, role="minor", color="tx1", bold=False, align=None, bullet=False):
    tf.word_wrap = True
    tf.clear()
    first = True
    for t in texts:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.alignment = align or PP_ALIGN.LEFT
        run = p.add_run()
        run.text = t
        theme.style_run(run, role=role, color=color, bold=bold)
        set_bullet(p, "•" if bullet else None)
    return tf


def choose_body_size(texts, b, ladder=geom.LADDER_BODY, min_pt=geom.MIN_BODY_PT, gap_pt=6.0):
    """整页统一字号：取所有要点都能放下的最大字号，避免同页字号跳阶。"""
    ib = geom.inset(b)
    w_pt, h_pt = geom.emu_to_pt(ib[2]), geom.emu_to_pt(ib[3])
    for size in ladder:
        if size < min_pt:
            break
        total = 0.0
        for t in texts:
            total += geom.est_height(t, w_pt - 16, size)
        total += 12.0 * max(len(texts) - 1, 0)
        if total <= h_pt:
            return size, True
    return max(min(ladder), min_pt), False


def fill_title(slide, text, b, log, forced=None):
    ph = probe.find_placeholder(slide, types=("TITLE",))
    if ph is None:
        b = b or (geom.pt_to_emu(54), geom.pt_to_emu(38), geom.pt_to_emu(614), geom.pt_to_emu(70))
        ph = slide.shapes.add_textbox(Emu(b[0]), Emu(b[1]), Emu(b[2]), Emu(b[3]))
        log.append("版式无标题占位符，已按版心坐标补文本框（记录为 fallback）")
        fallback = True
    else:
        fallback = False
    box = geom.box(ph) or b or (geom.pt_to_emu(54), geom.pt_to_emu(38), geom.pt_to_emu(820), geom.pt_to_emu(78))
    size, ok, lines = geom.pick_size(text, box, geom.LADDER_TITLE, geom.MIN_TITLE_PT)
    if forced:
        size = min(forced, size) if ok else forced
        ib = geom.inset(box)
        ok = geom.fits(text, geom.emu_to_pt(ib[2]), geom.emu_to_pt(ib[3]), size)
        lines = geom.lines_needed(text, geom.emu_to_pt(ib[2]), size)
    if not ok:
        text, dropped = geom.trim_to_fit(text, box, size)
        log.append(f"标题超出版心，已按句子裁剪 {dropped} 字后落位")
    tf = ph.text_frame
    write_paragraphs(tf, [text], role="major", color="tx1", bold=True, align=PP_ALIGN.LEFT)
    tf.vertical_anchor = MSO_ANCHOR.BOTTOM
    for p in tf.paragraphs:
        for r in p.runs:
            r.font.size = Pt(size)
    return {"font_pt": size, "lines": lines, "fallback": fallback, "text": text}


def fill_body(slide, texts, b, log, bullets=True, color="tx1"):
    ph = probe.find_placeholder(slide, types=("BODY", "OBJECT"))
    used_fallback = False
    if ph is None or geom.box(ph) is None:
        b = b or (geom.pt_to_emu(54), geom.pt_to_emu(126), geom.pt_to_emu(614), geom.pt_to_emu(330))
        ph = slide.shapes.add_textbox(Emu(b[0]), Emu(b[1]), Emu(b[2]), Emu(b[3]))
        used_fallback = True
        log.append("版式无正文占位符，已按版心坐标补文本框（记录为 fallback）")
    box = geom.box(ph) or b or (geom.pt_to_emu(54), geom.pt_to_emu(126), geom.pt_to_emu(820), geom.pt_to_emu(400))
    size, ok = choose_body_size(texts, box)
    if not ok:
        trimmed = []
        for t in texts:
            t2, _ = geom.trim_to_fit(t, box, size)
            trimmed.append(t2)
        texts = trimmed
        log.append(f"正文在 {size}pt 下仍溢出，已按句子裁剪（保留首个完整断言）")
    tf = ph.text_frame
    write_paragraphs(tf, texts, role="minor", color=color, bullet=bullets)
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_right = Emu(geom.pt_to_emu(16))
    step = size * 0.92
    for p in tf.paragraphs:
        p.space_after = Pt(12)
        p.line_spacing = 1.3
        if bullets:
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(geom.pt_to_emu(step)))
            pPr.set("indent", str(-geom.pt_to_emu(step)))
        for r in p.runs:
            r.font.size = Pt(size)
    return {"font_pt": size, "fits": ok, "fallback": used_fallback, "bullets": texts}


def fill_subtitle(slide, text):
    ph = probe.find_placeholder(slide, types=("SUBTITLE",))
    if ph is None:
        return None
    tf = ph.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = text
    theme.style_run(r, role="minor", color="tx2")
    r.font.size = Pt(16)
    return {"text": text, "font_pt": 16}


def set_slide_number(slide, layout):
    """页码用真实域（a:fld type=slidenum），由放映器/导出器解析，不是写死的数字。"""
    ph = probe.find_placeholder(slide, types=("SLIDE_NUMBER",))
    if ph is None:
        return False
    tf = ph.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    fld = p._p.makeelement(qn("a:fld"), {"id": "{B4E5C0A1-1F2B-4A6E-9C3D-5E7F8A9B0C12}", "type": "slidenum"})
    rPr = fld.makeelement(qn("a:rPr"), {"lang": "en-US"})
    lat = rPr.makeelement(qn("a:latin"), {"typeface": "+mn-lt"})
    rPr.append(lat)
    fld.append(rPr)
    t = fld.makeelement(qn("a:t"), {})
    t.text = "1"
    fld.append(t)
    end = p._p.find(qn("a:endParaRPr"))
    if end is not None:
        p._p.insert(list(p._p).index(end), fld)
    else:
        p._p.append(fld)
    return True


def fill_footer(slide, text):
    if not text:
        return False
    ph = probe.find_placeholder(slide, types=("FOOTER",))
    if ph is None:
        return False
    tf = ph.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = text
    theme.style_run(r, role="minor", color="tx2")
    r.font.size = Pt(10)
    return True


def add_source_note(slide, locator, color="tx2"):
    """页面底部的证据定位行：把这一页的主张钉回论文的章节与行号。"""
    if not locator:
        return None
    y = geom.pt_to_emu(7.5 * 72 - 72)
    tb = slide.shapes.add_textbox(Emu(geom.pt_to_emu(48)), Emu(y), Emu(geom.pt_to_emu(864)), Emu(geom.pt_to_emu(20)))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Emu(0)
    tf.margin_right = Emu(0)
    tf.margin_top = Emu(0)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    r = p.add_run()
    r.text = f"源：{locator}"
    theme.style_run(r, role="minor", color=color)
    r.font.size = Pt(10)
    return tb


def place_figure(slide, path, box, log):
    """等比 contain 落图：只按单一比例缩放，绝不拉成容器比例。"""
    from PIL import Image

    with Image.open(path) as im:
        sw, sh = im.size
    emu_per_px = 9525  # 96 dpi
    w, h, scale, dx, dy, letter = geom.contain(sw * emu_per_px, sh * emu_per_px, box[2], box[3])
    pic = slide.shapes.add_picture(path, Emu(box[0] + dx), Emu(box[1] + dy), Emu(w), Emu(h))
    if letter:
        log.append(f"图与容器的长宽比差异较大，等比适配后留白（scale={scale:.3f}）")
    return {
        "shape": pic,
        "src_px": [sw, sh],
        "placed_emu": [w, h],
        "scale": round(scale, 4),
        "letterbox": letter,
    }


def add_caption(slide, text, box, color="tx2"):
    h = geom.pt_to_emu(20)
    tb = slide.shapes.add_textbox(Emu(box[0]), Emu(box[1]), Emu(box[2]), Emu(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Emu(0)
    tf.margin_right = Emu(0)
    tf.margin_top = Emu(0)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    theme.style_run(r, role="minor", color=color)
    r.font.size = Pt(12)
    return tb


# ---------------------------------------------------------------- 一致性

def check_consistency(prs, page_rows, cfg):
    issues = []
    title_tops, title_lefts = [], []
    font_sizes, layouts, pages_no_title = set(), [], []
    out_of_canvas = []
    W, H = prs.slide_width, prs.slide_height
    for i, slide in enumerate(prs.slides, 1):
        role = page_rows[i - 1]["role"] if i - 1 < len(page_rows) else ""
        layouts.append(slide.slide_layout.name)
        has_title = False
        for sh in slide.shapes:
            if sh.is_placeholder and "TITLE" in str(sh.placeholder_format.type) and "SUBTITLE" not in str(sh.placeholder_format.type):
                has_title = True
                b = geom.box(sh)
                if b and role in ("content", "chart"):
                    title_tops.append(b[1])
                    title_lefts.append(b[0])
            b = geom.box(sh)
            if b and (b[0] < -1000 or b[1] < -1000 or b[0] + b[2] > W + 1000 or b[1] + b[3] > H + 1000):
                out_of_canvas.append({"page": i, "shape": sh.name})
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.size:
                            font_sizes.add(round(r.font.size.pt, 1))
        if not has_title:
            pages_no_title.append(i)

    def spread(vals):
        if not vals:
            return 0.0
        return round((max(vals) - min(vals)) / 12700.0, 2)

    if pages_no_title:
        issues.append(f"有 {len(pages_no_title)} 页缺标题占位符：{pages_no_title}")
    if spread(title_tops) > 4:
        issues.append(f"标题纵向位置不一致，最大偏差 {spread(title_tops)}pt")
    if spread(title_lefts) > 4:
        issues.append(f"标题横向位置不一致，最大偏差 {spread(title_lefts)}pt")
    allowed = set(geom.LADDER_TITLE) | set(geom.LADDER_BODY) | set(geom.LADDER_FOOT)
    stray = sorted(s for s in font_sizes if s not in allowed)
    if stray:
        issues.append(f"字号跳出阶梯：{stray}")
    if out_of_canvas:
        issues.append(f"{len(out_of_canvas)} 个形状越出页面边界")
    if layouts and layouts[0] != layouts[-1] and len(set(layouts)) == 1:
        issues.append("整册使用同一版式，未区分封面/正文/结论")

    chart_rows = [r for r in page_rows if r.get("fig_ref")]
    bad_aspect = [
        r["page"] for r in chart_rows
        if r.get("fig_fit") and r["fig_fit"].get("src_px") and r["fig_fit"].get("placed_emu")
        and abs(
            (r["fig_fit"]["placed_emu"][0] / r["fig_fit"]["placed_emu"][1])
            / (r["fig_fit"]["src_px"][0] / r["fig_fit"]["src_px"][1]) - 1
        ) > 0.01
    ]
    if bad_aspect:
        issues.append(f"图片长宽比失真：第 {bad_aspect} 页")

    refs_in_text = set()
    for slide in prs.slides:
        for sh in slide.shapes:
            if sh.has_text_frame:
                refs_in_text |= set(int(n) for n in re.findall(r"图\s*(\d+)", sh.text_frame.text))
    bound = set(int(re.sub(r"\D", "", r["fig_ref"])) for r in chart_rows if r.get("fig_ref"))
    dangling = sorted(refs_in_text - bound)
    if dangling:
        issues.append(f"正文引用了未绑定的图号：{dangling}")

    return {
        "pages": len(prs.slides),
        "layouts": layouts,
        "distinct_layouts": len(set(layouts)),
        "title_top_spread_pt": spread(title_tops),
        "title_left_spread_pt": spread(title_lefts),
        "font_sizes_used": sorted(font_sizes, reverse=True),
        "font_ladder_ok": not stray,
        "out_of_canvas": out_of_canvas,
        "pages_without_title": pages_no_title,
        "figures_bound": sorted(bound),
        "figure_refs_in_text": sorted(refs_in_text),
        "dangling_refs": dangling,
        "issues": issues,
        "pass": not issues,
    }


# ---------------------------------------------------------------- 装配

def assemble(prs, pinfo, pages, doc, cfg, outdir, log):
    rows = []
    uniform = None
    ref_layout, _ = probe.pick_layout(prs, "content", pinfo)
    cbox = probe.layout_body_boxes(ref_layout, None).get("title")
    if cbox and pages:
        cand = [geom.pick_size(s.get("claim", ""), cbox, geom.LADDER_TITLE, geom.MIN_TITLE_PT)[0] for s in pages]
        uniform = min(cand)
    figs = {f["id"]: f for f in doc["figures"]}
    fig_dir = cfg.get("figures_dir") or os.path.dirname(os.path.abspath(cfg.get("source", ".")))
    if fig_dir and not os.path.isabs(fig_dir):
        cand = os.path.join(os.path.dirname(os.path.abspath(cfg.get("source", "."))), fig_dir)
        fig_dir = cand if os.path.isdir(cand) else fig_dir
    for n, spec in enumerate(pages, 1):
        layout, lmeta = probe.pick_layout(prs, spec["role"], pinfo)
        if lmeta.get("fallback"):
            log.append(f"第 {n} 页：{lmeta.get('reason')}")
        slide = prs.slides.add_slide(layout)
        chrome = probe.ensure_chrome(slide, layout, prs.slide_masters[0])
        boxes = probe.layout_body_boxes(layout, pinfo.get("roles"))
        title_b = boxes.get("title")
        body_b = boxes.get("body") or (geom.union(boxes.get("bodies")) if boxes.get("bodies") else None)

        tinfo = fill_title(slide, spec.get("claim", ""), title_b, log, forced=uniform)
        row = {
            "page": n,
            "role": spec["role"],
            "layout": layout.name,
            "layout_fallback": bool(lmeta.get("fallback")),
            "claim": tinfo["text"],
            "title_pt": tinfo["font_pt"],
            "locator": spec.get("locator", ""),
            "bullets": [],
            "fig_ref": None,
            "fig_fit": None,
            "notes": spec.get("notes", ""),
        }

        if spec["role"] == "cover":
            fill_subtitle(slide, spec.get("subtitle", ""))
        elif spec["role"] == "agenda":
            binfo = fill_body(slide, [f"{i}. {t}" for i, t in enumerate(spec.get("items", []), 1)], body_b, log, bullets=False)
            row["bullets"] = binfo["bullets"]
            row["body_pt"] = binfo["font_pt"]
        elif spec["role"] in ("content", "closing"):
            binfo = fill_body(slide, spec.get("bullets") or [], body_b, log)
            row["bullets"] = binfo["bullets"]
            row["body_pt"] = binfo["font_pt"]
        elif spec["role"] == "chart":
            fid = spec.get("fig")
            fmeta = figs.get(fid)
            img = None
            if fmeta:
                for name in (f"{fid}.png", f"{fid}.jpg", f"{fid}.jpeg", os.path.basename(fmeta.get("path") or "")):
                    p = os.path.join(fig_dir, name) if not os.path.isabs(name) else name
                    if name and os.path.exists(p):
                        img = p
                        break
                if not img and fmeta.get("path") and os.path.exists(fmeta["path"]):
                    img = fmeta["path"]
            if img and body_b:
                area = (body_b[0], body_b[1], body_b[2], body_b[3] - geom.pt_to_emu(26))
                fit = place_figure(slide, img, area, log)
                row["fig_fit"] = {k: fit[k] for k in ("src_px", "placed_emu", "scale", "letterbox")}
                row["fig_ref"] = fid
                num = re.sub(r"\D", "", fid) or str(n)
                add_caption(
                    slide,
                    f"图 {num}　{fmeta['caption'][:54]}（源：{fmeta['label']}）",
                    (body_b[0], body_b[1] + body_b[3] - geom.pt_to_emu(20), body_b[2], geom.pt_to_emu(20)),
                )
                if spec.get("bullets"):
                    row["notes"] = (row["notes"] + " " + "；".join(spec["bullets"])).strip()
            else:
                log.append(f"第 {n} 页图表缺失（{fid}），降级为文字页并记录")
                row["role"] = "content"
                binfo = fill_body(slide, spec.get("bullets") or ["图表源文件缺失，按文字要点呈现"], body_b, log)
                row["bullets"] = binfo["bullets"]
                row["body_pt"] = binfo["font_pt"]
                row["fig_ref"] = None

        if spec["role"] in ("content", "chart", "closing"):
            add_source_note(slide, spec.get("locator", ""))
        if spec["role"] != "cover":
            fill_footer(slide, cfg.get("footer") or "")
            if cfg.get("page_number", True):
                if not set_slide_number(slide, layout):
                    log.append(f"第 {n} 页：版式无页码占位符，页码未落位")
        row["binding"] = probe.binding_report(slide)
        rows.append(row)
    return rows


# ---------------------------------------------------------------- 主

def resolve(cfg, key, base):
    v = cfg.get(key)
    if not v:
        return None
    if os.path.isabs(v):
        return v if os.path.exists(v) else None
    for cand in (os.path.join(base, v), os.path.join("/input", v), v):
        if os.path.exists(cand):
            return cand
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="模板与格式适配：源材料 + 模板 → 可编辑演示 + 证据映射")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--template", default=None, help="覆盖 case.json 里的模板路径")
    ap.add_argument("--source", default=None, help="覆盖 case.json 里的源材料路径")
    ap.add_argument("--max-slides", type=int, default=0)
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    log, changes, uncertainty = [], [], []
    result = {
        "skill": SKILL_NAME,
        "version": VERSION,
        "case_id": None,
        "status": "failed",
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "inputs": {},
        "template": {},
        "theme": {},
        "pages": [],
        "consistency": {},
        "render": {},
        "changes": changes,
        "uncertainty": uncertainty,
        "limits": [],
        "log": log,
    }

    cfg = {}
    if args.case and os.path.exists(args.case):
        with open(args.case, "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
    else:
        uncertainty.append(f"未找到 case 文件 {args.case}，按命令行参数与默认值运行")
    base = os.path.dirname(os.path.abspath(args.case)) if os.path.exists(args.case) else os.getcwd()
    result["case_id"] = cfg.get("case_id") or "case-unknown"

    tpl = args.template or resolve(cfg, "template", base)
    src = args.source or resolve(cfg, "source", base)
    if args.max_slides:
        cfg["max_slides"] = args.max_slides
    cfg.setdefault("max_slides", 14)

    if not tpl:
        result["status"] = "failed"
        result["limits"].append("未提供可读的模板 pptx，无法套用母版/版式；不做替代渲染，避免产出假模板件。")
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "failed", "reason": "template missing"}, ensure_ascii=False))
        return 1
    if not src:
        result["status"] = "failed"
        result["limits"].append("未提供可读的源材料，无法生成页级主张；不生成空壳演示。")
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "failed", "reason": "source missing"}, ensure_ascii=False))
        return 1

    cfg["template"], cfg["source"] = tpl, src
    if not cfg.get("figures_dir") and str(src).lower().endswith(".pdf"):
        drew = paper.extract_figures(src, os.path.join(args.out, "figure_src"))
        if drew:
            cfg["figures_dir"] = os.path.join(args.out, "figure_src")
            result["figure_source"] = {
                "kind": "pdf-embedded",
                "count": len(drew),
                "files": [os.path.basename(d["path"]) for d in drew],
                "note": "按图在 PDF 中出现的顺序编号，与文献图号的对应关系见 fig_ref.csv",
            }
        else:
            uncertainty.append("源 PDF 未抽到可用嵌入位图，图页将降级为文字页")
    if cfg.get("figures_dir") and not os.path.isabs(cfg["figures_dir"]):
        for root in (base, os.path.dirname(os.path.abspath(src))):
            cand = os.path.join(root, cfg["figures_dir"])
            if os.path.isdir(cand):
                cfg["figures_dir"] = cand
                break
    result["inputs"] = {"template": tpl, "source": src, "figures_dir": cfg.get("figures_dir")}

    try:
        prs = Presentation(tpl)
        pinfo = probe.probe(prs)
        tinfo = theme.theme_info(prs)
        result["template"] = {
            "file": os.path.basename(tpl),
            "size_in": pinfo["slide_size_in"],
            "n_masters": pinfo["n_masters"],
            "n_layouts": len(pinfo["layouts"]),
            "roles": pinfo["roles"],
            "layouts": [{"index": r["index"], "name": r["name"], "role": r["role"], "n_placeholders": r["n_placeholders"]} for r in pinfo["layouts"]],
        }
        result["theme"] = tinfo
        with open(os.path.join(args.out, "template_probe.json"), "w", encoding="utf-8") as fh:
            json.dump(pinfo, fh, ensure_ascii=False, indent=2)

        doc = paper.parse(src)
        pages = build_plan(doc, cfg)
        if len(pages) > cfg["max_slides"]:
            pages = pages[: cfg["max_slides"] - 1] + [pages[-1]]
            changes.append(f"页数超出上限 {cfg['max_slides']}，已按优先级压缩")
        result["pages_planned"] = len(pages)

        rows = assemble(prs, pinfo, pages, doc, cfg, args.out, log)
        result["pages"] = rows
        result["consistency"] = check_consistency(prs, rows, cfg)
        result["theme_audit"] = theme.font_audit(prs)

        deck = os.path.join(args.out, "deck.pptx")
        prs.save(deck)
        changes.append(f"新建 {len(rows)} 页，全部来自模板版式：{sorted(set(r['layout'] for r in rows))}")

        with open(os.path.join(args.out, "page_map.csv"), "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["page", "role", "layout", "claim", "body_pt", "fig_ref", "locator"])
            for r in rows:
                w.writerow([r["page"], r["role"], r["layout"], r["claim"], r.get("body_pt", ""), r["fig_ref"] or "", r["locator"]])

        with open(os.path.join(args.out, "fig_ref.csv"), "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["figure", "page", "caption", "src_px", "placed_emu", "scale", "letterbox"])
            for r in rows:
                if r["fig_ref"]:
                    f = next((x for x in doc["figures"] if x["id"] == r["fig_ref"]), {})
                    ff = r["fig_fit"] or {}
                    w.writerow([r["fig_ref"], r["page"], f.get("caption", ""), ff.get("src_px"), ff.get("placed_emu"), ff.get("scale"), ff.get("letterbox")])

        with open(os.path.join(args.out, "changes.jsonl"), "w", encoding="utf-8") as fh:
            for c in changes:
                fh.write(json.dumps({"change": c}, ensure_ascii=False) + "\n")

        if not args.no_export:
            import export

            result["render"] = export.export_all(deck, args.out)

        if result["consistency"].get("issues"):
            for it in result["consistency"]["issues"]:
                uncertainty.append(it)
        result["status"] = "ok" if result["consistency"].get("pass") else "partial"
        if not result["render"].get("pdf"):
            result["status"] = "partial" if result["status"] == "ok" else result["status"]
            result["limits"].append("导出器不可用（无 soffice / 无 PowerPoint COM），仅交付 pptx；PDF/PNG 需在具备导出环境处补跑。")

    except Exception as exc:  # noqa: BLE001
        result["status"] = "failed"
        result["limits"].append(f"运行异常：{exc.__class__.__name__}: {exc}")
        result["trace"] = traceback.format_exc()[-1800:]

    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "status": result["status"],
                "pages": len(result["pages"]),
                "consistency_pass": result["consistency"].get("pass"),
                "pdf": bool(result["render"].get("pdf")),
                "out": args.out,
            },
            ensure_ascii=False,
        )
    )
    return 0 if result["status"] in ("ok", "partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
