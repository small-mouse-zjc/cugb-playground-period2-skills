#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三渲染：SVG（分层可编辑）/ 手写矢量 PDF / 300dpi PNG。

三个文件共用 `layout.layout()` 算死的一份几何，不允许各自估坐标——
这是"图例在 SVG 在底部、在 PDF 在顶部"那类硬伤的根治法。

PDF 仍是 Type0/STSong-Light 不嵌字体，但**不再用 Tz 横向压缩**：
每个字用自己的 Tm 定位、按字体本来宽度画；基因符号的斜体用剪切矩阵
`[1 0 0.21 1]` 模拟（STSong 没有斜体字重），所以基因斜体、蛋白正体在三个格式里一致。
"""

import math
import os

import layout as L
import textkit as T

INK = L.INK
MUTED = L.MUTED
FONT_STACK = "'Microsoft YaHei','Source Han Sans SC','Noto Sans CJK SC',sans-serif"

HEAD_LEN = 7.5
HEAD_W = 4.6


def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------- SVG

def _svg_text(x, y, s, size, color=INK, anchor="start", italic=False, weight=None):
    if not (s or "").strip():
        return ""
    segs = T.runs(s, size)
    total = T.text_w(s, size)
    sx = {"middle": x - total / 2.0, "end": x - total}.get(anchor, x)
    attrs = 'font-size="%.1f" fill="%s"' % (size, color)
    if italic:
        attrs += ' font-style="italic"'
    if weight:
        attrs += ' font-weight="%s"' % weight
    if len(segs) == 1 and abs(segs[0]["dy"]) < 1e-6:
        return '<text x="%.2f" y="%.2f" %s>%s</text>' % (sx, y, attrs, esc(segs[0]["text"]))
    cur, parts = sx, []
    for sg in segs:
        parts.append('<tspan x="%.2f" y="%.2f" font-size="%.1f">%s</tspan>'
                     % (cur, y + sg["dy"], sg["size"], esc(sg["text"])))
        cur += T.text_w(sg["text"], sg["size"])
    return '<text %s>%s</text>' % (attrs, "".join(parts))


def _shape_svg(g, fill, stroke, lw=1.2):
    x0, y0, x1, y1 = g["x0"], g["y0"], g["x1"], g["y1"]
    kind = g["kind"]
    if kind == "gene":
        return ('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="1.5" '
                'fill="%s" stroke="%s" stroke-width="%.2f"/>'
                % (x0, y0, x1 - x0, y1 - y0, fill, stroke, lw))
    if kind in ("celltype", "phenotype"):
        r = (y1 - y0) / 2.0
        return ('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%.2f" '
                'fill="%s" stroke="%s" stroke-width="%.2f"/>'
                % (x0, y0, x1 - x0, y1 - y0, r, fill, stroke, lw))
    if kind == "drug":
        cx, cy = g["cx"], g["cy"]
        dx, dy = (x1 - x0) / 2.0, (y1 - y0) / 2.0
        pts = [(cx - dx * 0.62, cy - dy), (cx + dx * 0.62, cy - dy), (cx + dx, cy),
               (cx + dx * 0.62, cy + dy), (cx - dx * 0.62, cy + dy), (cx - dx, cy)]
        return ('<polygon points="%s" fill="%s" stroke="%s" stroke-width="%.2f"/>'
                % (" ".join("%.2f,%.2f" % p for p in pts), fill, stroke, lw))
    if kind == "receptor":
        # 受体用**双线框**：和蛋白的圆角单框一眼能分开，图例里也这么画
        return ('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="7" fill="%s" '
                'stroke="%s" stroke-width="%.2f"/>'
                '<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="4.6" fill="none" '
                'stroke="%s" stroke-width="%.2f"/>'
                % (x0, y0, x1 - x0, y1 - y0, fill, stroke, lw,
                   x0 + 3.0, y0 + 3.0, x1 - x0 - 6.0, y1 - y0 - 6.0, stroke, lw * 0.8))
    return ('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="7" '
            'fill="%s" stroke="%s" stroke-width="%.2f"/>'
            % (x0, y0, x1 - x0, y1 - y0, fill, stroke, lw))


def svg(model, geo):
    W, H = geo["width"], geo["height"]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" '
           'viewBox="0 0 %.0f %.0f" font-family="%s">' % (W, H, W, H, FONT_STACK),
           '<defs>']
    for name, color in (("arrow", None), ("open", None)):
        pass
    heads = {}
    for e in geo["edges"]:
        heads.setdefault((e["head"], e["color"]), True)
    for i, (head, color) in enumerate(heads):
        if head != "arrow":
            continue
        out.append('<marker id="ah%d" viewBox="0 0 10 10" refX="9" refY="5" '
                   'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
                   '<path d="M 0 0 L 10 5 L 0 10 z" fill="%s"/></marker>' % (i, color))
    out.append('</defs>')

    # 区室带
    out.append('<g id="layer-compartments">')
    for b in geo["bands"]:
        out.append('<rect x="18" y="%.2f" width="%.2f" height="%.2f" rx="6" '
                   'fill="%s" stroke="%s" stroke-width="1" stroke-dasharray="0"/>'
                   % (b["y0"], W - 32.0, b["y1"] - b["y0"], L.BAND_FILL, L.BAND_EDGE))
        out.append(_svg_text(30.0, (b["y0"] + b["y1"]) / 2.0 + 3.6, b["label"], L.F_BAND,
                             MUTED, "start", weight="600"))
    out.append('</g>')

    # 连线
    out.append('<g id="layer-edges">')
    idx = {}
    for i, (head, color) in enumerate(heads):
        idx[(head, color)] = i
    for e in geo["edges"]:
        pts = " ".join("%.2f,%.2f" % (p[0], p[1]) for p in e["pts"])
        dash = ' stroke-dasharray="%s"' % e["dash"] if e["dash"] else ""
        marker = ''
        if e["head"] == "arrow":
            marker = ' marker-end="url(#ah%d)"' % idx.get(("arrow", e["color"]), 0)
        out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="%.2f"%s%s/>'
                   % (pts, e["color"], e["width"], dash, marker))
        last, prev = e["pts"][-1], e["pts"][-2]
        if e["head"] in ("tee", "double", "none"):
            ang = math.atan2(last[1] - prev[1], last[0] - prev[0])
            nx, ny = -math.sin(ang), math.cos(ang)
            if e["head"] == "tee":
                out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" '
                           'stroke-width="%.2f"/>'
                           % (last[0] + nx * 5, last[1] + ny * 5,
                              last[0] - nx * 5, last[1] - ny * 5, e["color"], e["width"] + 0.6))
            elif e["head"] == "double" and len(e["pts"]) >= 2:
                for p, q in ((e["pts"][0], e["pts"][1]), (last, prev)):
                    a2 = math.atan2(q[1] - p[1], q[0] - p[0])
                    b2 = math.atan2(p[1] - q[1], p[0] - q[0])
                    for aa in (a2, b2):
                        out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" '
                                   'stroke="%s" stroke-width="%.2f"/>'
                                   % (p[0], p[1],
                                      p[0] - math.cos(aa) * 6, p[1] - math.sin(aa) * 6,
                                      e["color"], e["width"]))
        if e["badge"]:
            pass          # 徽章统一到最后画，见下面"徽章层"
    out.append('</g>')

    # 徽章层：必须在所有线之后画。边是一条条画的（线 + 自己的徽章），
    # 后画的紫色泛素化线会把先画的橙色 P 徽章整块盖住，看着像字被线压了。
    out.append('<g id="layer-badges">')
    for e in geo["edges"]:
        if e["badge"]:
            out.append(_badge_svg(e, geo))
    out.append('</g>')

    # 节点
    out.append('<g id="layer-nodes">')
    for k, g in geo["nodes"].items():
        fill = g.get("fill") or "#ffffff"
        out.append(_shape_svg(g, fill, "#48596b", 1.2))
        n = len(g["lines"])
        start = g["cy"] - (n - 1) * L.F_NODE * 1.28 / 2.0 + L.F_NODE * 0.36
        for i, ln in enumerate(g["lines"]):
            out.append(_svg_text(g["cx"], start + i * L.F_NODE * 1.28, ln, L.F_NODE,
                                 INK, "middle", italic=g.get("italic")))
    out.append('</g>')

    # 标题
    out.append('<g id="layer-title">')
    if geo["title"]["text"]:
        out.append(_svg_text(geo["title"]["x"], geo["title"]["y"], geo["title"]["text"],
                             L.F_TITLE, INK, "start"))
    if geo.get("subtitle"):
        out.append(_svg_text(geo["title"]["x"], geo["sub_y"], geo["subtitle"], L.F_SUB,
                             MUTED, "start"))
    out.append('</g>')

    out.append(_legend_svg(geo))
    out.append('</svg>')
    return "\n".join(out)


def _badge_svg(e, geo):
    mx, my = e["mid"]
    r = 7.2
    return ('<g><circle cx="%.2f" cy="%.2f" r="%.2f" fill="#ffffff" stroke="%s" '
            'stroke-width="0.9"/>%s</g>'
            % (mx, my, r, e["color"],
               _svg_text(mx, my + 2.6, e["badge"], 7.6, e["color"], "middle", weight="600")))


def _legend_svg(geo):
    leg = geo["legend"]
    out = ['<g id="layer-legend">']
    r = leg.get("rule")
    if r:
        out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" '
                   'stroke-width="0.8" stroke-dasharray="3 3"/>'
                   % (r[0], r[1], r[2], r[3], L.BAND_EDGE))
    for it in leg["items"]:
        if it["kind"] == "rel":
            spec = it["spec"]
            y = it["y"]
            x0, _y0, x1, _y1 = it["swatch"]
            dash = ' stroke-dasharray="%s"' % spec["dash"] if spec.get("dash") else ""
            out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" '
                       'stroke-width="%.2f"%s/>'
                       % (x0, y, x1 - 6, y, spec["color"], spec["width"], dash))
            hd = spec["head"]
            if hd == "arrow":
                out.append('<path d="M %.2f %.2f L %.2f %.2f L %.2f %.2f z" fill="%s"/>'
                           % (x1 - 7, y - 3.4, x1, y, x1 - 7, y + 3.4, spec["color"]))
            elif hd == "tee":
                out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" '
                           'stroke-width="%.2f"/>'
                           % (x1, y - 5, x1, y + 5, spec["color"], spec["width"] + 0.6))
            elif hd == "double":
                out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" '
                           'stroke-width="1.2"/>' % (x1 + 4, y - 4, x1 - 2, y, spec["color"]))
            if spec.get("badge"):
                out.append('<circle cx="%.2f" cy="%.2f" r="6.4" fill="#fff" stroke="%s" '
                           'stroke-width="0.8"/>' % ((x0 + x1) / 2.0 - 2, y, spec["color"]))
                out.append(_svg_text((x0 + x1) / 2.0 - 2, y + 2.3, spec["badge"], 6.8,
                                     spec["color"], "middle", weight="600"))
            out.append(_svg_text(x1 + 8.0, y + 3.4, it["label"], leg["font"], INK, "start"))
        elif it["kind"] == "fill":
            x0, y0, x1, y1 = it["bar"]
            # 不用 <linearGradient>：有些 SVG 查看器（含 MuPDF）不认，色条会显示成黑块。
            # 切成 24 条实色，和 PDF 那份完全同色，三个格式才真的长得一样。
            steps = 24
            for i in range(steps):
                c = _lerp_color(it["stops"], i / float(steps - 1))
                out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="%s"/>'
                           % (x0 + (x1 - x0) * i / steps, y0,
                              (x1 - x0) / steps + 0.4, y1 - y0, c))
            out.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="none" '
                       'stroke="%s" stroke-width="0.8"/>'
                       % (x0, y0, x1 - x0, y1 - y0, L.BAND_EDGE))
            out.append(_svg_text(x1 + 8.0, it["y"] + 3.4, it["label"], leg["font"], INK))
        elif it["kind"] == "width":
            x0, y, x1, _ = it["line"]
            out.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" '
                       'stroke-width="%.2f"/>' % (x0, y, x1, y, INK, it["lw"]))
            out.append(_svg_text(x1 + 8.0, y + 3.4, it["label"], leg["font"], INK))
        elif it["kind"] == "shape":
            b = it["box"]
            g = {"x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3],
                 "cx": (b[0] + b[2]) / 2, "cy": (b[1] + b[3]) / 2,
                 "kind": {"rect": "gene", "round": "protein", "stadium": "celltype",
                          "membrane": "receptor"}.get(it["shape"], "protein")}
            out.append(_shape_svg(g, "#fff", "#48596b", 1.0))
            out.append(_svg_text(b[2] + 7.0, it["y"] + 3.4, it["label"], leg["font"], INK))
    out.append('</g>')
    return "\n".join(out)


# ---------------------------------------------------------------- PDF

PDF_SAFE = {"µ": "μ", "å": "a", "Å": "A"}


def _pdf_w_array():
    """按 CID 逐字给拉丁字母的真宽（CID = 码位 - 31）。

    全给 500 会让 'i' 白占半个字宽，渲染出来是 "sapi ens"；
    给了真值之后，PDF 的字距才和 SVG/PNG 看着是同一套排版。
    """
    ws = [T.PDF_LATIN_W.get(chr(0x20 + i), 500) for i in range(95)]
    return "[1 [" + " ".join(str(w) for w in ws) + "]]"


def _pdf_hex(s):
    for k, v in PDF_SAFE.items():
        s = s.replace(k, v)
    return s.encode("utf-16-be").hex().upper()


def _win_hex(s):
    """base-14 的 Type1 字体是单字节 + WinAnsi，和 CID 的 UTF-16BE 不是一套。"""
    return "".join("%02X" % b for b in s.encode("cp1252", "replace"))


def _rgb(h):
    h = (h or "#000000").lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def pdf(model, geo):
    W, H = geo["width"], geo["height"]
    ops = []

    def fill(c):
        r, g, b = _rgb(c)
        ops.append("%.4f %.4f %.4f rg" % (r, g, b))

    def stroke(c):
        r, g, b = _rgb(c)
        ops.append("%.4f %.4f %.4f RG" % (r, g, b))

    def rect(x, y, w_, h_, fc=None, sc=None, lw=1.0, r=0.0, dash=None):
        if fc:
            fill(fc)
        if sc:
            stroke(sc)
            ops.append("%.2f w" % lw)
        ops.append("[%s] 0 d" % (dash or ""))
        if r <= 0.5:
            ops.append("%.2f %.2f %.2f %.2f re" % (x, H - y - h_, w_, h_))
        else:
            k = 0.5523 * r
            yy = H - y
            ops.append("%.2f %.2f m" % (x + r, yy))
            ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                       % (x + w_ - r + k, yy, x + w_, yy - r + k, x + w_, yy - r))
            ops.append("%.2f %.2f l" % (x + w_, yy - h_ + r))
            ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                       % (x + w_, yy - h_ + r - k, x + w_ - r + k, yy - h_, x + w_ - r, yy - h_))
            ops.append("%.2f %.2f l" % (x + r, yy - h_))
            ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                       % (x + r - k, yy - h_, x, yy - h_ + r - k, x, yy - h_ + r))
            ops.append("%.2f %.2f l" % (x, yy - r))
            ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                       % (x, yy - r + k, x + r - k, yy, x + r, yy))
            ops.append("h")
        ops.append("B" if (fc and sc) else ("f" if fc else "S"))

    def line(x1, y1, x2, y2, color, lw=1.6, dash=None):
        stroke(color)
        ops.append("%.2f w" % lw)
        ops.append("[%s] 0 d" % (dash or ""))
        ops.append("%.2f %.2f m %.2f %.2f l S" % (x1, H - y1, x2, H - y2))

    def poly(pts, color, lw=1.6, dash=None):
        stroke(color)
        ops.append("%.2f w" % lw)
        ops.append("[%s] 0 d" % (dash or ""))
        ops.append("%.2f %.2f m" % (pts[0][0], H - pts[0][1]))
        for p in pts[1:]:
            ops.append("%.2f %.2f l" % (p[0], H - p[1]))
        ops.append("S")

    def tri(p, tip, color, size=HEAD_LEN):
        """实心三角：p 是来向点，tip 是端点。"""
        ang = math.atan2(tip[1] - p[1], tip[0] - p[0])
        bx, by = tip[0] - math.cos(ang) * size, tip[1] - math.sin(ang) * size
        nx, ny = -math.sin(ang) * HEAD_W, math.cos(ang) * HEAD_W
        fill(color)
        ops.append("%.2f %.2f m %.2f %.2f l %.2f %.2f l h f"
                   % (tip[0], H - tip[1], bx + nx, H - (by + ny), bx - nx, H - (by - ny)))

    def text(x, y, s, size, color=INK, anchor="start", italic=False):
        if not (s or "").strip():
            return
        segs = T.runs(s, size)
        total = T.text_w_pdf(s, size)      # PDF 用自己的字宽算居中，别借雅黑的数
        sx = {"middle": x - total / 2.0, "end": x - total}.get(anchor, x)
        fill(color)
        ops.append("BT")
        shear = 0.21 if italic else 0.0
        cur = 0.0
        for sg in segs:
            t = sg["text"]
            if not t:
                continue
            px, py = sx + cur, y + sg["dy"]
            if all(ord(c) < 0x80 for c in t):
                # 拉丁字母走 base-14 的 Times：每个查看器都自带**同一份**字宽，
                # 不会再出现替身字体把 '1' 摆歪、读出 "COL 1A 1" 这种事。
                ops.append("1 0 0 1 %.2f %.2f Tm" % (px, H - py))
                ops.append("/%s %.2f Tf" % ("F3" if italic else "F2", sg["size"]))
                ops.append("<%s> Tj" % _win_hex(t))
                cur += T.text_w_pdf(t, sg["size"])
                continue
            # 汉字/希腊字母只有 STSong 有，斜体只能靠剪切矩阵合成。
            # 这类字的 CID 宽（1000）和字形墨迹对不上，必须逐字定位，
            # 否则 β 后面会多出半个字宽的空洞（"TGF-β /SMAD"）。
            for ch in t:
                ops.append("1 0 %.3f 1 %.2f %.2f Tm" % (shear, sx + cur, H - (y + sg["dy"])))
                ops.append("/F1 %.2f Tf" % sg["size"])
                ops.append("<%s> Tj" % _pdf_hex(ch))
                cur += T.text_w_pdf(ch, sg["size"])
        ops.append("ET")

    # 区室带
    for b in geo["bands"]:
        rect(18.0, b["y0"], W - 32.0, b["y1"] - b["y0"], L.BAND_FILL, L.BAND_EDGE, 1.0, 6.0)
        text(30.0, (b["y0"] + b["y1"]) / 2.0 + 3.6, b["label"], L.F_BAND, MUTED, "start")

    # 连线
    for e in geo["edges"]:
        pts = e["pts"]
        poly(pts, e["color"], e["width"], e["dash"])
        last, prev = pts[-1], pts[-2]
        if e["head"] == "arrow":
            tri(prev, last, e["color"])
        elif e["head"] == "tee":
            ang = math.atan2(last[1] - prev[1], last[0] - prev[0])
            nx, ny = -math.sin(ang), math.cos(ang)
            line(last[0] + nx * 5, last[1] + ny * 5, last[0] - nx * 5,
                 last[1] - ny * 5, e["color"], e["width"] + 0.6)
        elif e["head"] == "double":
            for p, q in ((pts[0], pts[1]), (last, prev)):
                ang = math.atan2(q[1] - p[1], q[0] - p[0])
                line(p[0], p[1], p[0] - math.cos(ang) * 6, p[1] - math.sin(ang) * 6,
                     e["color"], e["width"])
        if e["badge"]:
            pass          # 同 SVG：徽章最后画，免得被后画的线盖住

    # 徽章层（在所有线之后）
    for e in geo["edges"]:
        if e["badge"]:
            mx, my = e["mid"]
            rect(mx - 7.2, my - 7.2, 14.4, 14.4, "#ffffff", e["color"], 0.9, 7.2)
            text(mx, my + 2.6, e["badge"], 7.6, e["color"], "middle")

    # 节点
    for k, g in geo["nodes"].items():
        fc = g.get("fill") or "#ffffff"
        kind = g["kind"]
        if kind == "drug":
            cx, cy = g["cx"], g["cy"]
            dx, dy = g["w"] / 2.0, g["h"] / 2.0
            pts = [(cx - dx * 0.62, cy - dy), (cx + dx * 0.62, cy - dy), (cx + dx, cy),
                   (cx + dx * 0.62, cy + dy), (cx - dx * 0.62, cy + dy), (cx - dx, cy)]
            fill(fc)
            stroke("#48596b")
            ops.append("1.2 w")
            ops.append("%.2f %.2f m" % (pts[0][0], H - pts[0][1]))
            for p in pts[1:]:
                ops.append("%.2f %.2f l" % (p[0], H - p[1]))
            ops.append("h B")
        elif kind in ("celltype", "phenotype"):
            rect(g["x0"], g["y0"], g["w"], g["h"], fc, "#48596b", 1.2, g["h"] / 2.0)
        elif kind == "gene":
            rect(g["x0"], g["y0"], g["w"], g["h"], fc, "#48596b", 1.2, 1.5)
        elif kind == "receptor":
            rect(g["x0"], g["y0"], g["w"], g["h"], fc, "#48596b", 1.2, 7.0)
            rect(g["x0"] + 3.0, g["y0"] + 3.0, g["w"] - 6.0, g["h"] - 6.0,
                 None, "#48596b", 0.96, 4.6)
        else:
            rect(g["x0"], g["y0"], g["w"], g["h"], fc, "#48596b", 1.2, 7.0)
        n = len(g["lines"])
        start = g["cy"] - (n - 1) * L.F_NODE * 1.28 / 2.0 + L.F_NODE * 0.36
        for i, ln in enumerate(g["lines"]):
            text(g["cx"], start + i * L.F_NODE * 1.28, ln, L.F_NODE, INK, "middle",
                 italic=g.get("italic"))

    # 标题
    if geo["title"]["text"]:
        text(geo["title"]["x"], geo["title"]["y"], geo["title"]["text"], L.F_TITLE, INK)
    if geo.get("subtitle"):
        text(geo["title"]["x"], geo["sub_y"], geo["subtitle"], L.F_SUB, MUTED)

    # 图例
    leg = geo["legend"]
    r = leg.get("rule")
    if r:
        line(r[0], r[1], r[2], r[3], L.BAND_EDGE, 0.8, "3 3")
    for it in leg["items"]:
        if it["kind"] == "rel":
            spec, y = it["spec"], it["y"]
            x0, x1 = it["swatch"][0], it["swatch"][2]
            line(x0, y, x1 - 6, y, spec["color"], spec["width"], spec.get("dash"))
            if spec["head"] == "arrow":
                tri((x1 - 7, y), (x1, y), spec["color"], 7.0)
            elif spec["head"] == "tee":
                line(x1, y - 5, x1, y + 5, spec["color"], spec["width"] + 0.6)
            elif spec["head"] == "double":
                line(x1 + 4, y - 4, x1 - 2, y, spec["color"], 1.2)
            if spec.get("badge"):
                cx = (x0 + x1) / 2.0 - 2
                rect(cx - 6.4, y - 6.4, 12.8, 12.8, "#ffffff", spec["color"], 0.8, 6.4)
                text(cx, y + 2.3, spec["badge"], 6.8, spec["color"], "middle")
            text(x1 + 8.0, y + 3.4, it["label"], leg["font"], INK)
        elif it["kind"] == "fill":
            x0, y0, x1, y1 = it["bar"]
            stops = it["stops"]
            steps = 24
            for i in range(steps):
                t = i / float(steps - 1)
                c = _lerp_color(stops, t)
                rect(x0 + (x1 - x0) * i / steps, y0, (x1 - x0) / steps + 0.4,
                     y1 - y0, c, None, 0)
            rect(x0, y0, x1 - x0, y1 - y0, None, L.BAND_EDGE, 0.8, 0)
            text(x1 + 8.0, it["y"] + 3.4, it["label"], leg["font"], INK)
        elif it["kind"] == "width":
            x0, y, x1, _ = it["line"]
            line(x0, y, x1, y, INK, it["lw"])
            text(x1 + 8.0, y + 3.4, it["label"], leg["font"], INK)
        elif it["kind"] == "shape":
            b = it["box"]
            kind = {"rect": "gene", "round": "protein", "stadium": "celltype",
                    "membrane": "receptor"}.get(it["shape"], "protein")
            g = {"x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3], "w": b[2] - b[0],
                 "h": b[3] - b[1]}
            if kind in ("celltype", "phenotype"):
                rect(g["x0"], g["y0"], g["w"], g["h"], "#ffffff", "#48596b", 1.0, g["h"] / 2)
            elif kind == "gene":
                rect(g["x0"], g["y0"], g["w"], g["h"], "#ffffff", "#48596b", 1.0, 1.5)
            elif kind == "receptor":
                rect(g["x0"], g["y0"], g["w"], g["h"], "#ffffff", "#48596b", 1.0, 6.0)
                rect(g["x0"] + 2.6, g["y0"] + 2.6, g["w"] - 5.2, g["h"] - 5.2,
                     None, "#48596b", 0.8, 3.6)
            else:
                rect(g["x0"], g["y0"], g["w"], g["h"], "#ffffff", "#48596b", 1.0, 6.0)
            text(b[2] + 7.0, it["y"] + 3.4, it["label"], leg["font"], INK)

    return _pdf_bytes(ops, W, H)


def _lerp_color(stops, t):
    def hx(h):
        h = h.lstrip("#")
        return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    a, b, c = [hx(x) for x in stops[:3]]
    if t < 0.5:
        k = t * 2
        v = [a[i] + (b[i] - a[i]) * k for i in range(3)]
    else:
        k = (t - 0.5) * 2
        v = [b[i] + (c[i] - b[i]) * k for i in range(3)]
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, x))) for x in v)


def _pdf_bytes(ops, W, H):
    content = ("\n".join(ops)).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << "
         "/Font << /F1 5 0 R /F2 8 0 R /F3 9 0 R >> >> /Contents 4 0 R >>" % (W, H)).encode(),
        ("<< /Length %d >>\nstream\n" % len(content)).encode() + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H "
        b"/DescendantFonts [6 0 R] >>",
        ("<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light "
         "/CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 4 >> "
         "/FontDescriptor 7 0 R /DW 1000 /W %s >>" % _pdf_w_array()).encode(),
        b"<< /Type /FontDescriptor /FontName /STSong-Light /Flags 4 "
        b"/FontBBox [-25 -254 1000 880] /ItalicAngle 0 /Ascent 880 /Descent -120 "
        b"/CapHeight 880 /StemV 93 >>",
        # F2/F3：base-14 的 Times 正体/斜体。不嵌字体，但每个 PDF 阅读器都内置同一份
        # 字宽表，所以拉丁字母的字距在哪台机器上都一样（见 README「踩过的坑」）。
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman "
        b"/Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Italic "
        b"/Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, body in enumerate(objs, 1):
        offs.append(len(out))
        out += ("%d 0 obj\n" % i).encode() + body + b"\nendobj\n"
    xref = len(out)
    n = len(objs) + 1
    out += ("xref\n0 %d\n" % n).encode() + b"0000000000 65535 f \n"
    for o in offs:
        out += ("%010d 00000 n \n" % o).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (n, xref)).encode()
    return bytes(out)


# ---------------------------------------------------------------- PNG

def _font_path(italic=False):
    cands = []
    if italic:
        cands += [r"C:\Windows\Fonts\msyhbd.ttc"]
    cands += [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
              "/System/Library/Fonts/PingFang.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]
    for p in cands:
        if os.path.isfile(p):
            return p
    return ""


def png_raster(model, geo, dpi=300):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None, "no-pillow"
    fp = _font_path()
    if not fp:
        return None, "no-cjk-font"
    sc = dpi / 72.0
    W, H = int(round(geo["width"] * sc)), int(round(geo["height"] * sc))
    img = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    cache = {}

    def F(px, italic=False):
        k = (max(6, int(round(px))), italic)
        if k not in cache:
            cache[k] = ImageFont.truetype(fp, k[0])
        return cache[k]

    def _oblique(txt, font, fill, X, Y, shear=0.21):
        """把一段字画到临时层上再按基线剪切——伪斜体。

        雅黑没有斜体字重，PIL 也不会替我们倾斜；但基因符号必须斜体，
        不然 PNG 正体、SVG/PDF 斜体，同一份产物三种样子。
        """
        w = int(math.ceil(font.getlength(txt))) + 4
        asc, desc = font.getmetrics()
        h = asc + desc + 4
        pad = int(math.ceil(shear * asc)) + 4
        layer = Image.new("RGBA", (w + pad, h), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((0, 2), txt, font=font, fill=fill, anchor="la")
        yb = 2 + asc                      # 层里基线的行号
        layer = layer.transform((w + pad, h), Image.AFFINE,
                                (1, shear, -shear * yb, 0, 1, 0),
                                resample=Image.BICUBIC)
        img.paste(layer, (int(round(X)), int(round(Y - yb))), layer)

    def text(x, y, s, size, color=INK, anchor="middle", italic=False):
        if not (s or "").strip():
            return
        segs = T.runs(s, size)
        # 用 PIL 自己的 advance 量总宽：字距由字体决定，不拿估算值硬排，
        # 否则 "SMAD" 这种宽字会被后面的字压住（雅黑 M=0.98em，估 0.5em 就差一倍）。
        ws = [f.getlength(sg["text"]) for f, sg in
              ((F(sg["size"] * sc), sg) for sg in segs)]
        total = sum(ws)
        cx = {"middle": x * sc - total / 2.0, "end": x * sc - total}.get(anchor, x * sc)
        for sg, w in zip(segs, ws):
            f = F(sg["size"] * sc)
            bx, by = cx, (y + sg["dy"]) * sc
            if italic:
                _oblique(sg["text"], f, color, bx, by)
            else:
                d.text((bx, by), sg["text"], font=f, fill=color, anchor="ls")
            cx += w

    def rrect(x0, y0, x1, y1, fc=None, sc_=None, lw=1.0, r=6.0, dash=None):
        box = [x0 * sc, y0 * sc, x1 * sc, y1 * sc]
        if fc:
            d.rounded_rectangle(box, radius=r * sc, fill=fc)
        if sc_:
            d.rounded_rectangle(box, radius=r * sc, outline=sc_,
                                width=max(1, int(round(lw * sc))))

    for b in geo["bands"]:
        rrect(18.0, b["y0"], geo["width"] - 14.0, b["y1"], L.BAND_FILL, L.BAND_EDGE, 1.0, 6.0)
        text(30.0, (b["y0"] + b["y1"]) / 2.0 + 3.6, b["label"], L.F_BAND, MUTED, "start")

    for e in geo["edges"]:
        pts = [(p[0] * sc, p[1] * sc) for p in e["pts"]]
        lw = max(1, int(round(e["width"] * sc)))
        if e["dash"]:
            _dashed(d, pts, e["color"], lw, [float(x) * sc for x in e["dash"].split()])
        else:
            d.line(pts, fill=e["color"], width=lw, joint="curve")
        last, prev = pts[-1], pts[-2]
        if e["head"] == "arrow":
            ang = math.atan2(last[1] - prev[1], last[0] - prev[0])
            tip = last
            bx, by = tip[0] - math.cos(ang) * HEAD_LEN * sc, tip[1] - math.sin(ang) * HEAD_LEN * sc
            nx, ny = -math.sin(ang) * HEAD_W * sc, math.cos(ang) * HEAD_W * sc
            d.polygon([tip, (bx + nx, by + ny), (bx - nx, by - ny)], fill=e["color"])
        elif e["head"] == "tee":
            ang = math.atan2(last[1] - prev[1], last[0] - prev[0])
            nx, ny = -math.sin(ang), math.cos(ang)
            d.line([(last[0] + nx * 5 * sc, last[1] + ny * 5 * sc),
                    (last[0] - nx * 5 * sc, last[1] - ny * 5 * sc)],
                   fill=e["color"], width=lw + 1)
        elif e["head"] == "double":
            for p, q in ((pts[0], pts[1]), (last, prev)):
                ang = math.atan2(q[1] - p[1], q[0] - p[0])
                d.line([p, (p[0] - math.cos(ang) * 6 * sc, p[1] - math.sin(ang) * 6 * sc)],
                       fill=e["color"], width=lw)
        if e["badge"]:
            pass          # 同 SVG：徽章最后画，免得被后画的线盖住

    # 徽章层（在所有线之后）
    for e in geo["edges"]:
        if e["badge"]:
            mx, my = e["mid"][0] * sc, e["mid"][1] * sc
            r = 7.2 * sc
            d.ellipse([mx - r, my - r, mx + r, my + r], fill="#ffffff",
                      outline=e["color"], width=max(1, int(round(0.9 * sc))))
            text(e["mid"][0], e["mid"][1] + 2.6, e["badge"], 7.6, e["color"], "middle")

    for k, g in geo["nodes"].items():
        fc = g.get("fill") or "#ffffff"
        kind = g["kind"]
        if kind == "drug":
            cx, cy, dx, dy = g["cx"] * sc, g["cy"] * sc, g["w"] / 2 * sc, g["h"] / 2 * sc
            pts = [(cx - dx * 0.62, cy - dy), (cx + dx * 0.62, cy - dy), (cx + dx, cy),
                   (cx + dx * 0.62, cy + dy), (cx - dx * 0.62, cy + dy), (cx - dx, cy)]
            d.polygon(pts, fill=fc, outline="#48596b")
        elif kind in ("celltype", "phenotype"):
            rrect(g["x0"], g["y0"], g["x1"], g["y1"], fc, "#48596b", 1.2, g["h"] / 2)
        elif kind == "gene":
            rrect(g["x0"], g["y0"], g["x1"], g["y1"], fc, "#48596b", 1.2, 1.5)
        elif kind == "receptor":
            rrect(g["x0"], g["y0"], g["x1"], g["y1"], fc, "#48596b", 1.2, 7.0)
            rrect(g["x0"] + 3.0, g["y0"] + 3.0, g["x1"] - 3.0, g["y1"] - 3.0,
                  None, "#48596b", 0.96, 4.6)
        else:
            rrect(g["x0"], g["y0"], g["x1"], g["y1"], fc, "#48596b", 1.2, 7.0)
        n = len(g["lines"])
        start = g["cy"] - (n - 1) * L.F_NODE * 1.28 / 2.0 + L.F_NODE * 0.36
        for i, ln in enumerate(g["lines"]):
            text(g["cx"], start + i * L.F_NODE * 1.28, ln, L.F_NODE, INK, "middle",
                 italic=g.get("italic"))

    if geo["title"]["text"]:
        text(geo["title"]["x"], geo["title"]["y"], geo["title"]["text"], L.F_TITLE, INK,
             "start")
    if geo.get("subtitle"):
        text(geo["title"]["x"], geo["sub_y"], geo["subtitle"], L.F_SUB, MUTED, "start")

    leg = geo["legend"]
    r = leg.get("rule")
    if r:
        _dashed(d, [(r[0] * sc, r[1] * sc), (r[2] * sc, r[3] * sc)], L.BAND_EDGE, 1,
                [3 * sc, 3 * sc])
    for it in leg["items"]:
        if it["kind"] == "rel":
            spec, y = it["spec"], it["y"]
            x0, x1 = it["swatch"][0], it["swatch"][2]
            seg = [(x0 * sc, y * sc), ((x1 - 6) * sc, y * sc)]
            lw = max(1, int(round(spec["width"] * sc)))
            if spec.get("dash"):
                _dashed(d, seg, spec["color"], lw, [float(x) * sc for x in spec["dash"].split()])
            else:
                d.line(seg, fill=spec["color"], width=lw)
            if spec["head"] == "arrow":
                d.polygon([(x1 * sc, y * sc), ((x1 - 7) * sc, (y - 3.4) * sc),
                           ((x1 - 7) * sc, (y + 3.4) * sc)], fill=spec["color"])
            elif spec["head"] == "tee":
                d.line([(x1 * sc, (y - 5) * sc), (x1 * sc, (y + 5) * sc)],
                       fill=spec["color"], width=lw + 1)
            elif spec["head"] == "double":
                d.line([((x1 + 4) * sc, (y - 4) * sc), ((x1 - 2) * sc, y * sc)],
                       fill=spec["color"], width=lw)
            if spec.get("badge"):
                cx = ((x0 + x1) / 2.0 - 2) * sc
                rr = 6.4 * sc
                d.ellipse([cx - rr, y * sc - rr, cx + rr, y * sc + rr], fill="#ffffff",
                          outline=spec["color"], width=max(1, int(round(0.8 * sc))))
                text((x0 + x1) / 2.0 - 2, y + 2.3, spec["badge"], 6.8, spec["color"])
            text(x1 + 8.0, y + 3.4, it["label"], leg["font"], INK, "start")
        elif it["kind"] == "fill":
            x0, y0, x1, y1 = it["bar"]
            n = 96
            for i in range(n):
                c = _lerp_color(it["stops"], i / float(n - 1))
                xx = x0 + (x1 - x0) * i / n
                d.rectangle([xx * sc, y0 * sc, (xx + (x1 - x0) / n + 0.5) * sc, y1 * sc], fill=c)
            d.rectangle([x0 * sc, y0 * sc, x1 * sc, y1 * sc], outline=L.BAND_EDGE)
            text(x1 + 8.0, it["y"] + 3.4, it["label"], leg["font"], INK, "start")
        elif it["kind"] == "width":
            x0, y, x1, _ = it["line"]
            d.line([(x0 * sc, y * sc), (x1 * sc, y * sc)], fill=INK,
                   width=max(1, int(round(it["lw"] * sc))))
            text(x1 + 8.0, y + 3.4, it["label"], leg["font"], INK, "start")
        elif it["kind"] == "shape":
            b = it["box"]
            kind = {"rect": "gene", "round": "protein", "stadium": "celltype",
                    "membrane": "receptor"}.get(it["shape"], "protein")
            if kind in ("celltype", "phenotype"):
                rrect(b[0], b[1], b[2], b[3], "#ffffff", "#48596b", 1.0, (b[3] - b[1]) / 2)
            elif kind == "gene":
                rrect(b[0], b[1], b[2], b[3], "#ffffff", "#48596b", 1.0, 1.5)
            elif kind == "receptor":
                rrect(b[0], b[1], b[2], b[3], "#ffffff", "#48596b", 1.0, 6.0)
                rrect(b[0] + 2.6, b[1] + 2.6, b[2] - 2.6, b[3] - 2.6,
                      None, "#48596b", 0.8, 3.6)
            else:
                rrect(b[0], b[1], b[2], b[3], "#ffffff", "#48596b", 1.0, 6.0)
            text(b[2] + 7.0, it["y"] + 3.4, it["label"], leg["font"], INK, "start")

    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(dpi, dpi))
    return buf.getvalue(), "pillow@%ddpi" % dpi


def _dashed(draw, pts, color, width, dash):
    """PIL 没有虚线：按 dash 图案把折线切段画。"""
    on, off = (dash + [3, 3])[:2]
    if on <= 0:
        return
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        length = math.hypot(x1 - x0, y1 - y0)
        if length <= 0:
            continue
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        t = 0.0
        while t < length:
            a = t
            b = min(t + on, length)
            draw.line([(x0 + ux * a, y0 + uy * a), (x0 + ux * b, y0 + uy * b)],
                      fill=color, width=width)
            t += on + off
