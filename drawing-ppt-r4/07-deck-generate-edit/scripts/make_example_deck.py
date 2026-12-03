#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 deck_spec.json 现场生成 14 页示例起始稿，不依赖任何预置二进制素材。

版式固定 16:9：顶部色条 + 左侧竖条 + kicker / claim / 要点 / 来源 / 页码；
字体分工：西文与数字 Times New Roman，中文标题黑体、正文微软雅黑。

用法：
    python make_example_deck.py --spec ../examples/deck_spec.json \
        --figdir <图片目录> --out <起始稿.pptx>
"""
from __future__ import annotations

import argparse
import json
import os

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

INK = "1A1F26"
SUB = "5B6472"
ACC = "1D4E89"
RULE = "D5DAE1"
BG = "F7F9FB"
LATIN = "Times New Roman"
EA_TITLE = "SimHei"
EA_BODY = "Microsoft YaHei"

FIG_W = 5.96
FIG_H = 3.63


def _style_run(run, size, color, bold, ea):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.color.rgb = RGBColor.from_string(color)
    f.name = LATIN
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", ea)


def add_text(slide, x, y, w, h, text, size, color=INK, bold=False, ea=EA_BODY,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.28,
             space_after=0.0, no_bullet=True):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = spacing
    if space_after:
        p.space_after = Pt(space_after)
    run = p.add_run()
    run.text = text
    _style_run(run, size, color, bold, ea)
    if no_bullet:                      # 关掉版式继承来的默认项目符号
        pPr = p._p.get_or_add_pPr()
        if pPr.find(qn("a:buNone")) is None:
            etree.SubElement(pPr, qn("a:buNone"))
    return box


def add_rect(slide, x, y, w, h, color, line=None):
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                                Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor.from_string(color)
    if line:
        sh.line.color.rgb = RGBColor.from_string(line)
        sh.line.width = Pt(0.75)
    else:
        sh.line.fill.background()
    sh.shadow.inherit = False
    if sh.has_text_frame:
        sh.text_frame.text = ""
    return sh


def add_chrome(slide, total, page_no, footer_title):
    """页眉色条、左侧竖条、分隔线、来源区与页码。"""
    add_rect(slide, 0.0, 0.0, 13.333, 0.07, ACC)
    add_rect(slide, 0.0, 0.07, 0.09, 6.30, ACC)
    add_rect(slide, 0.72, 6.94, 11.89, 0.011, RULE)
    add_text(slide, 0.96, 7.06, 8.45, 0.23, footer_title, 9.5, SUB)
    add_text(slide, 11.41, 7.06, 1.32, 0.23, "%d / %d" % (page_no, total), 9.5,
             SUB, align=PP_ALIGN.RIGHT)


def slide_cover(prs, page, total, spec):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_rect(s, 0.0, 0.0, 13.333, 0.07, ACC)
    add_rect(s, 0.0, 0.07, 0.09, 6.30, ACC)
    add_text(s, 1.00, 2.20, 11.30, 1.50, page["title"], 30, INK, bold=True,
             ea=EA_TITLE, spacing=1.22)
    add_rect(s, 1.00, 3.62, 0.90, 0.035, ACC)
    add_text(s, 1.00, 3.88, 11.30, 0.42, page["sub"], 15, SUB)
    add_text(s, 1.00, 4.40, 11.30, 0.36, page["meta"], 13, SUB)
    add_rect(s, 0.72, 6.94, 11.89, 0.011, RULE)
    add_text(s, 0.96, 7.06, 8.45, 0.23, spec["footer_title"], 9.5, SUB)
    add_text(s, 11.41, 7.06, 1.32, 0.23, "1 / %d" % total, 9.5, SUB,
             align=PP_ALIGN.RIGHT)


def slide_content(prs, page, total, page_no, spec):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_chrome(s, total, page_no, spec["footer_title"])
    add_text(s, 1.00, 0.66, 2.20, 0.24, page.get("kicker", ""), 10.5, SUB)
    add_rect(s, 1.60, 0.775, 0.30, 0.026, ACC)
    add_text(s, 1.00, 0.99, 12.01, 0.66, page["claim"], 23, INK, spacing=1.22)

    bullets = page.get("bullets", [])
    step = 1.12 if len(bullets) <= 3 else 0.88
    y = 1.95
    for b in bullets:
        add_text(s, 1.00, y, 11.10, 0.80, b, 20, INK, spacing=1.42)
        y += step

    add_text(s, 1.00, 6.66, 12.01, 0.24, page.get("source", ""), 10.5, SUB)


def slide_figure(prs, page, total, page_no, spec, figdir):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_chrome(s, total, page_no, spec["footer_title"])
    add_text(s, 1.00, 0.66, 2.20, 0.24, page.get("kicker", ""), 10.5, SUB)
    add_rect(s, 1.60, 0.775, 0.30, 0.026, ACC)
    add_text(s, 1.00, 0.99, 12.01, 0.66, page["claim"], 23, INK, spacing=1.22)

    bullets = page.get("bullets", [])
    y = 2.25 + max(0.0, (FIG_H - len(bullets) * 0.88) / 2) + 0.05
    for b in bullets:
        add_text(s, 1.00, y, 5.05, 0.72, b, 16, INK, spacing=1.30)
        y += 0.88

    path = os.path.join(figdir, page["figure"])
    s.shapes.add_picture(path, Inches(6.67), Inches(2.25), Inches(FIG_W), Inches(FIG_H))
    add_text(s, 6.67, 6.02, FIG_W, 0.24, page.get("caption", ""), 10, SUB)
    add_text(s, 1.00, 6.66, 12.01, 0.24, page.get("source", ""), 10.5, SUB)


def build(spec_path, figdir, out_path):
    spec = json.load(open(spec_path, encoding="utf-8"))
    pages = spec["pages"]
    total = len(pages)

    prs = Presentation()
    prs.slide_width = Inches(spec["size"][0])
    prs.slide_height = Inches(spec["size"][1])

    for i, page in enumerate(pages, start=1):
        layout = page.get("layout", "content")
        if layout == "cover":
            slide_cover(prs, page, total, spec)
        elif layout == "figure":
            slide_figure(prs, page, total, i, spec, figdir)
        else:
            slide_content(prs, page, total, i, spec)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    prs.save(out_path)
    return out_path, total


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, help="deck_spec.json")
    ap.add_argument("--figdir", required=True, help="图片目录（先跑 gen_example_figure.py）")
    ap.add_argument("--out", required=True, help="输出 pptx")
    args = ap.parse_args(argv)
    path, n = build(os.path.abspath(args.spec), os.path.abspath(args.figdir),
                    os.path.abspath(args.out))
    print(path, n, os.path.getsize(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())




