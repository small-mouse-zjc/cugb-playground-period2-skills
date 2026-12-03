#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""渲染层：一张模型 → 分层 SVG（可编辑源件）→ 矢量 PDF → 300dpi PNG 预览。

三条硬约束：
1. **文字必须是文字**：SVG 用 `<text>`，PDF 用真实字形（Type0 + UniGB-UCS2-H，中文可选中可搜索），
   绝不把字画成路径或位图——这是"可编辑"的底线；
2. **图层必须能拆**：SVG 按 title/groups/edges/nodes/labels/legend 分组，`<g id="...">` 带语义，
   改一个标签不用整张重画；
3. **PDF 不依赖第三方**：每个文本段按自己的字宽比走 `Tz` 横向缩放补偿，
   所以不嵌字体也不会串版，任何阅读器打开都和 SVG 一致。

几何一律取自 layout 层（标题、图例的坐标都是那边算死的），
渲染层不自己"估"位置——旧版就是各自估，结果 SVG 图例在底、PDF 图例在顶。
"""

import math
import zlib

import layout as lay

FONT_STACK = "'Noto Sans SC','Source Han Sans SC','Microsoft YaHei','PingFang SC',sans-serif"

NODE_FILL = "#f4f8fc"
NODE_STROKE = "#33566e"
GROUP_FILL = "#fbfcfe"
GROUP_STROKE = "#b8c7d4"
TEXT_COLOR = "#12232e"
LABEL_COLOR = "#394b59"
MUTED = "#6a7d8c"


def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _spec(t):
    from model import REL_TYPES
    return REL_TYPES.get(t, REL_TYPES["associate"])


def _anchor_x(x, total, anchor):
    if anchor == "middle":
        return x - total / 2.0
    if anchor == "end":
        return x - total
    return x


# ---------------------------------------------------------------- SVG

def _svg_text(x, y, s, size, color=TEXT_COLOR, anchor="middle", weight=None, opacity=None):
    """一段可编辑文字。含上下标时用绝对定位的 tspan，保证各渲染器一致。"""
    if not (s or "").strip():
        return ""
    segs = lay.runs(s, size)
    start = _anchor_x(x, lay.text_w(s, size), anchor)
    attrs = 'font-size="%.1f" fill="%s"' % (size, color)
    if weight:
        attrs += ' font-weight="%s"' % weight
    if opacity:
        attrs += ' fill-opacity="%s"' % opacity
    if len(segs) == 1 and abs(segs[0]["dy"]) < 1e-6:
        return ('<text x="%.1f" y="%.1f" %s text-anchor="start">%s</text>'
                % (start, y, attrs, esc(segs[0]["text"])))
    cur = start
    parts = []
    for sg in segs:
        parts.append('<tspan x="%.1f" y="%.1f" font-size="%.1f">%s</tspan>'
                     % (cur, y + sg["dy"], sg["size"], esc(sg["text"])))
        cur += lay.text_w(sg["text"], sg["size"])
    return '<text %s text-anchor="start">%s</text>' % (attrs, "".join(parts))


def _marker_id(head, color):
    return "head-%s-%s" % (head, (color or "#000").strip("#"))


def svg(model, geo, font_family=FONT_STACK):
    W, H = geo["width"], geo["height"]
    font = geo["font"]
    out = []
    a = out.append
    a('<?xml version="1.0" encoding="UTF-8"?>')
    a('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
      'font-family="%s">' % (W, H, W, H, font_family))
    a('<title>%s</title>' % esc(model.get("title") or model.get("figure_id") or "schematic"))
    a('<desc>Editable scientific schematic. Layers: title/groups/edges/nodes/labels/legend. '
      'Every node and edge carries a source locator in figure_model.json; '
      'geometry is reproducible by rerunning scripts/run.py.</desc>')

    # ---- defs：每种（颜色, 箭头形态）一套 marker
    a('<defs>')
    seen = set()
    for e in model["edges"]:
        sp = _spec(e["type"])
        key = (sp["color"], sp["head"])
        if sp["head"] == "none" or key in seen:
            continue
        seen.add(key)
        mid = _marker_id(sp["head"], sp["color"])
        c = sp["color"]
        if sp["head"] == "arrow":
            a('<marker id="%s" viewBox="0 0 10 8" refX="9" refY="4" markerWidth="9" '
              'markerHeight="7" orient="auto-start-reverse">'
              '<path d="M0,0 L10,4 L0,8 z" fill="%s"/></marker>' % (mid, c))
        elif sp["head"] == "open":
            a('<marker id="%s" viewBox="0 0 10 8" refX="9" refY="4" markerWidth="10" '
              'markerHeight="8" orient="auto-start-reverse">'
              '<path d="M0,0 L10,4 L0,8" fill="none" stroke="%s" stroke-width="1.6"/></marker>'
              % (mid, c))
        elif sp["head"] == "tee":
            a('<marker id="%s" viewBox="0 0 8 10" refX="6" refY="5" markerWidth="8" '
              'markerHeight="10" orient="auto-start-reverse">'
              '<path d="M7,1 L7,9" stroke="%s" stroke-width="2.6"/></marker>' % (mid, c))
        elif sp["head"] == "diamond":
            a('<marker id="%s" viewBox="0 0 12 8" refX="11" refY="4" markerWidth="12" '
              'markerHeight="8" orient="auto-start-reverse">'
              '<path d="M0,4 L5,0.8 L11,4 L5,7.2 z" fill="#ffffff" stroke="%s" '
              'stroke-width="1.2"/></marker>' % (mid, c))
    a('</defs>')

    # ---- layer: title
    t = geo["title"]
    a('<g id="layer-title">')
    a(_svg_text(t["x"], t["y"], t["text"], t["font"], TEXT_COLOR, "start", weight="600"))
    if t["fig"]:
        a(_svg_text(W - t["x"], t["y"], t["fig"], font - 1, MUTED, "end"))
    a('</g>')

    # ---- layer: groups
    a('<g id="layer-groups">')
    for g in geo["groups"]:
        a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="10" fill="%s" stroke="%s" '
          'stroke-dasharray="5 4" stroke-width="1"/>'
          % (g["x0"], g["y0"], g["x1"] - g["x0"], g["y1"] - g["y0"], GROUP_FILL, GROUP_STROKE))
        a(_svg_text(g.get("label_x", g["x0"] + 10), g.get("label_y", g["y0"] + 19), g["label"], font - 2, "#4b6173", "start"))
    a('</g>')

    # ---- layer: edges
    a('<g id="layer-edges" fill="none">')
    for p in geo["paths"]:
        e = p["edge"]
        sp = _spec(e["type"])
        d = "M " + " L ".join("%.1f,%.1f" % (x, y) for x, y in p["points"])
        dash = ' stroke-dasharray="%s"' % sp["dash"] if sp["dash"] else ""
        marker = (' marker-end="url(#%s)"' % _marker_id(sp["head"], sp["color"])
                  if sp["head"] != "none" else "")
        a('<path id="edge-%s-%s" d="%s" stroke="%s" stroke-width="1.7"%s%s/>'
          % (e["src"], e["dst"], d, sp["color"], dash, marker))
    a('</g>')

    # ---- layer: nodes
    a('<g id="layer-nodes">')
    for n in model["nodes"]:
        p = geo["pos"].get(n["id"])
        if not p:
            continue
        a('<g id="node-%s">' % n["id"])
        if p.get("shape") == "diamond":
            # 判断节点画菱形：方框会被读成"处理步骤"，流程图的判断必须是对顶角
            dx, dy = p["w"] / 2.0, p["h"] / 2.0
            a('<polygon points="%.1f,%.1f %.1f,%.1f %.1f,%.1f %.1f,%.1f" fill="%s" '
              'stroke="%s" stroke-width="1.5"/>'
              % (p["x"] + dx, p["y"], p["x"] + p["w"], p["y"] + dy,
                 p["x"] + dx, p["y"] + p["h"], p["x"], p["y"] + dy,
                 NODE_FILL, NODE_STROKE))
        else:
            a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="7" fill="%s" stroke="%s" '
              'stroke-width="1.5"/>' % (p["x"], p["y"], p["w"], p["h"], NODE_FILL, NODE_STROKE))
        base = p["y"] + (p["h"] - len(p["lines"]) * font * lay.LINE_H) / 2.0 + font
        for i, line in enumerate(p["lines"]):
            a(_svg_text(p["x"] + p["w"] / 2.0, base + i * font * lay.LINE_H, line, font,
                        TEXT_COLOR, "middle"))
        a('</g>')
    a('</g>')

    # ---- layer: edge labels
    a('<g id="layer-labels">')
    for p in geo["paths"]:
        e = p["edge"]
        if not (e.get("label") or "").strip():
            continue
        b = p["label_box"]
        a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="3" fill="#ffffff" '
          'fill-opacity="0.95"/>' % (b["x0"], b["y0"], b["x1"] - b["x0"], b["y1"] - b["y0"]))
        a(_svg_text((b["x0"] + b["x1"]) / 2.0, b["y1"] - 4, e["label"], font - 3,
                    LABEL_COLOR, "middle"))
    a('</g>')

    # ---- layer: legend（坐标来自 layout.legend_geom，不是这里估的）
    a('<g id="layer-legend">')
    for it in geo["legend"]["items"]:
        dash = ' stroke-dasharray="%s"' % it["dash"] if it.get("dash") else ""
        marker = (' marker-end="url(#%s)"' % _marker_id(it["head"], it["color"])
                  if it["head"] != "none" else "")
        a('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.7"%s%s/>'
          % (it["x0"], it["y"], it["x1"], it["y"], it["color"], dash, marker))
        a(_svg_text(it["tx"], it["ty"], it["label"], font - 2, LABEL_COLOR, "start"))
    a('</g>')
    if model.get("caption"):
        a('<g id="layer-caption">')
        a(_svg_text(geo["title"]["x"], H - 10, model["caption"], font - 2, MUTED, "start"))
        a('</g>')
    a('</svg>')
    return "\n".join(out)


# ---------------------------------------------------------------- PDF（手写矢量）

def _hex2rgb(h):
    h = (h or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)
    except Exception:
        return (0.0, 0.0, 0.0)


def _pdf_hex(s):
    return s.encode("utf-16-be").hex().upper()


def pdf(model, geo):
    """最小矢量 PDF：Type0/STSong-Light，中文可选中；各段按字宽比 Tz 补偿，不嵌字体不串版。"""
    W, H = geo["width"], geo["height"]
    font = geo["font"]
    ops = []

    def _fill(c):
        r, g, b = _hex2rgb(c)
        ops.append("%.3f %.3f %.3f rg" % (r, g, b))

    def _stroke(c):
        r, g, b = _hex2rgb(c)
        ops.append("%.3f %.3f %.3f RG" % (r, g, b))

    def rect(x, y, w, h, fill=None, stroke=None, lw=1.0, dash=None):
        Y = H - y - h            # PDF 原点在左下
        if fill:
            _fill(fill)
        if stroke:
            _stroke(stroke)
        ops.append("%.2f w" % lw)
        ops.append("[%s] 0 d" % dash if dash else "[] 0 d")
        ops.append("%.2f %.2f %.2f %.2f re" % (x, Y, w, h))
        ops.append("B" if (fill and stroke) else ("f" if fill else "S"))

    def poly(pts, fill=None, stroke=None, lw=1.0, dash=None):
        """多边形路径（判断节点的菱形用），pts 为左上原点的绝对坐标。"""
        if fill:
            _fill(fill)
        if stroke:
            _stroke(stroke)
        ops.append("%.2f w" % lw)
        ops.append("[%s] 0 d" % dash if dash else "[] 0 d")
        for i, (x, y) in enumerate(pts):
            ops.append("%.2f %.2f %s" % (x, H - y, "m" if i == 0 else "l"))
        ops.append("h")
        ops.append("B" if (fill and stroke) else ("f" if fill else "S"))

    def line(x1, y1, x2, y2, color, lw=1.7, dash=None):
        _stroke(color)
        ops.append("%.2f w" % lw)
        ops.append("[%s] 0 d" % dash if dash else "[] 0 d")
        ops.append("%.2f %.2f m %.2f %.2f l S" % (x1, H - y1, x2, H - y2))

    def polyline(points, color, lw=1.7, dash=None):
        _stroke(color)
        ops.append("%.2f w" % lw)
        ops.append("[%s] 0 d" % dash if dash else "[] 0 d")
        x0, y0 = points[0]
        ops.append("%.2f %.2f m" % (x0, H - y0))
        for x, y in points[1:]:
            ops.append("%.2f %.2f l" % (x, H - y))
        ops.append("S")

    def head(kind, x, y, dx, dy, color, size=8.0):
        """箭头形态：实心三角 / 开口箭头 / 平头阻断 / 菱形。方向 (dx,dy) 已归一。"""
        _stroke(color)
        tx, ty = x, H - y
        if kind == "arrow":
            _fill(color)
            bx, by = tx - dx * size, ty + dy * size
            px, py = -dy * size * 0.42, dx * size * 0.42
            ops.append("%.2f %.2f m %.2f %.2f l %.2f %.2f l f"
                       % (tx, ty, bx + px, by + py, bx - px, by - py))
        elif kind == "tee":
            ops.append("2.4 w")
            px, py = -dy * size * 0.6, dx * size * 0.6
            ops.append("%.2f %.2f m %.2f %.2f l S" % (tx + px, ty + py, tx - px, ty - py))
        elif kind == "open":
            ops.append("1.6 w")
            bx, by = tx - dx * size, ty + dy * size
            ops.append("%.2f %.2f m %.2f %.2f l %.2f %.2f l S"
                       % (bx + (-dy) * 4, by + dx * 4, tx, ty, bx + dy * 4, by + (-dx) * 4))
        elif kind == "diamond":
            _fill("#ffffff")
            ops.append("%.2f %.2f m %.2f %.2f l %.2f %.2f l %.2f %.2f l f"
                       % (tx, ty, tx - dx * 5 - dy * 3.4, ty + dy * 5 - dx * 3.4,
                          tx - dx * 10, ty + dy * 10,
                          tx - dx * 5 + dy * 3.4, ty + dy * 5 + dx * 3.4))

    def text(x, y, s, size, color=TEXT_COLOR, anchor="start"):
        if not (s or "").strip():
            return
        start = _anchor_x(x, lay.text_w(s, size), anchor)
        _fill(color)
        ops.append("BT")
        cur = start
        for sg in lay.runs(s, size):
            w = lay.text_w(sg["text"], sg["size"])
            n = max(1, len(sg["text"]))
            glyph = 1.0 if sg["kind"] == "cjk" else 0.5   # STSong 半角西文字宽
            tz = 100.0 * (w / n) / (sg["size"] * glyph)    # 每字期望宽 ÷ 字形宽
            ops.append("/F1 %.2f Tf" % sg["size"])
            ops.append("%.2f Tz" % tz)
            ops.append("1 0 0 1 %.2f %.2f Tm" % (cur, H - (y + sg["dy"])))
            ops.append("<%s> Tj" % _pdf_hex(sg["text"]))
            cur += w
        ops.append("ET")

    # 标题
    t = geo["title"]
    text(t["x"], t["y"], t["text"], t["font"])
    if t["fig"]:
        text(W - t["x"], t["y"], t["fig"], font - 1, MUTED, "end")
    # 分组
    for g in geo["groups"]:
        rect(g["x0"], g["y0"], g["x1"] - g["x0"], g["y1"] - g["y0"],
             fill=GROUP_FILL, stroke=GROUP_STROKE, dash="5 4", lw=1.0)
        text(g.get("label_x", g["x0"] + 10), g.get("label_y", g["y0"] + 19), g["label"], font - 2, "#4b6173")
    # 边
    for p in geo["paths"]:
        e = p["edge"]
        sp = _spec(e["type"])
        polyline(p["points"], sp["color"], 1.7, sp["dash"] or None)
        pts = p["points"]
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        head(sp["head"], x2, y2, (x2 - x1) / L, (y2 - y1) / L, sp["color"])
    # 节点
    for n in model["nodes"]:
        p = geo["pos"].get(n["id"])
        if not p:
            continue
        if p.get("shape") == "diamond":
            dx, dy = p["w"] / 2.0, p["h"] / 2.0
            quad = [(p["x"] + dx, p["y"]), (p["x"] + p["w"], p["y"] + dy),
                    (p["x"] + dx, p["y"] + p["h"]), (p["x"], p["y"] + dy)]
            poly(quad, fill=NODE_FILL, stroke=NODE_STROKE, lw=1.5)
        else:
            rect(p["x"], p["y"], p["w"], p["h"], fill=NODE_FILL, stroke=NODE_STROKE, lw=1.5)
        base = p["y"] + (p["h"] - len(p["lines"]) * font * lay.LINE_H) / 2.0 + font
        for i, ln in enumerate(p["lines"]):
            text(p["x"] + p["w"] / 2.0, base + i * font * lay.LINE_H, ln, font,
                 TEXT_COLOR, "middle")
    # 边标签
    for p in geo["paths"]:
        e = p["edge"]
        if not (e.get("label") or "").strip():
            continue
        b = p["label_box"]
        rect(b["x0"], b["y0"], b["x1"] - b["x0"], b["y1"] - b["y0"], fill="#ffffff")
        text((b["x0"] + b["x1"]) / 2.0, b["y1"] - 4, e["label"], font - 3,
             LABEL_COLOR, "middle")
    # 图例
    for it in geo["legend"]["items"]:
        line(it["x0"], it["y"], it["x1"], it["y"], it["color"], 1.7, it["dash"] or None)
        if it["head"] != "none":
            head(it["head"], it["x1"], it["y"], 1.0, 0.0, it["color"], 7.0)
        text(it["tx"], it["ty"], it["label"], font - 2, LABEL_COLOR)
    if model.get("caption"):
        text(geo["title"]["x"], H - 10, model["caption"], font - 2, MUTED)

    stream = "\n".join(ops).encode("latin-1", "replace")
    comp = zlib.compress(stream)

    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
         "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>" % (W, H)).encode(),
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(comp) + comp + b"\nendstream",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H "
        b"/DescendantFonts [6 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 4 >> "
        b"/FontDescriptor 7 0 R /DW 1000 /W [1 95 500] >>",
        b"<< /Type /FontDescriptor /FontName /STSong-Light /Flags 4 "
        b"/FontBBox [-25 -254 1000 880] /ItalicAngle 0 /Ascent 880 /Descent -120 "
        b"/CapHeight 880 /StemV 93 >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % i).encode() + body + b"\nendobj\n"
    xref = len(out)
    n = len(objs) + 1
    out += ("xref\n0 %d\n" % n).encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (n, xref)).encode()
    return bytes(out)


# ---------------------------------------------------------------- PNG

def png_raster(model, geo, dpi=300):
    """按同一份几何用系统字体直接栅格化（首选）。

    为什么不直接把 PDF 栅格化当预览：PDF 里用的是不嵌字体的 STSong-Light，
    阅读器（含 pymupdf）会做字形替换，西文数字的观感会变——预览件不该受这个影响。
    这里用真实字体量宽、按同一坐标画，预览与矢量源件同源同位置。
    """
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None, ""
    font_path = _find_font_path()
    if not font_path:
        return None, "no-cjk-font"
    sc = dpi / 72.0
    W, H = int(round(geo["width"] * sc)), int(round(geo["height"] * sc))
    img = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    cache = {}

    def F(px):
        key = max(6, int(round(px)))
        if key not in cache:
            cache[key] = ImageFont.truetype(font_path, key)
        return cache[key]

    base = geo["font"]

    def runs_of(s, size):
        out = []
        for sg in lay.runs(s, size):
            f = F(sg["size"] * sc)
            out.append((sg, f, d.textlength(sg["text"], font=f)))
        return out

    def text(x, y, s, size, color=TEXT_COLOR, anchor="middle"):
        if not (s or "").strip():
            return
        parts = runs_of(s, size)
        total = sum(p[2] for p in parts)          # 单位：像素
        cx = x * sc
        if anchor == "middle":
            cx -= total / 2.0
        elif anchor == "end":
            cx -= total
        for sg, f, w in parts:
            d.text((cx, (y + sg["dy"]) * sc), sg["text"], font=f, fill=color, anchor="ls")
            cx += w                                # 全程像素推进，不混单位

    def dashline(p0, p1, color, lw, dash):
        (x0, y0), (x1, y1) = p0, p1
        if not dash:
            d.line([x0 * sc, y0 * sc, x1 * sc, y1 * sc], fill=color, width=max(1, int(lw * sc)))
            return
        on, off = [float(v) for v in dash.replace(" ", ",").split(",") if v]
        L = math.hypot(x1 - x0, y1 - y0)
        if L <= 0:
            return
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        t, phase = 0.0, 0
        while t < L:
            seg = (on, off)[phase % 2]
            e = min(L, t + seg)
            if phase % 2 == 0:
                d.line([(x0 + ux * t) * sc, (y0 + uy * t) * sc,
                        (x0 + ux * e) * sc, (y0 + uy * e) * sc],
                       fill=color, width=max(1, int(lw * sc)))
            t = e
            phase += 1

    def arrowhead(kind, p_prev, p_end, color, size=8.0):
        (x1, y1), (x2, y2) = p_prev, p_end
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        dx, dy = (x2 - x1) / L, (y2 - y1) / L
        px, py = -dy, dx
        w = max(1, int(1.7 * sc))
        if kind == "arrow":
            bx, by = x2 - dx * size, y2 - dy * size
            d.polygon([(x2 * sc, y2 * sc),
                       ((bx + px * size * 0.42) * sc, (by + py * size * 0.42) * sc),
                       ((bx - px * size * 0.42) * sc, (by - py * size * 0.42) * sc)],
                      fill=color)
        elif kind == "tee":
            d.line([((x2 + px * size * 0.6) * sc), ((y2 + py * size * 0.6) * sc),
                    ((x2 - px * size * 0.6) * sc), ((y2 - py * size * 0.6) * sc)],
                   fill=color, width=max(2, int(2.4 * sc)))
        elif kind == "open":
            bx, by = x2 - dx * size, y2 - dy * size
            d.line([((bx + px * 4) * sc), ((by + py * 4) * sc), x2 * sc, y2 * sc,
                    ((bx - px * 4) * sc), ((by - py * 4) * sc)], fill=color, width=w)
        elif kind == "diamond":
            d.polygon([(x2 * sc, y2 * sc),
                       ((x2 - dx * 5 - px * 3.4) * sc, (y2 - dy * 5 - py * 3.4) * sc),
                       ((x2 - dx * 10) * sc, (y2 - dy * 10) * sc),
                       ((x2 - dx * 5 + px * 3.4) * sc, (y2 - dy * 5 + py * 3.4) * sc)],
                      fill="#ffffff", outline=color)

    # 分组
    for g in geo["groups"]:
        d.rounded_rectangle([g["x0"] * sc, g["y0"] * sc, g["x1"] * sc, g["y1"] * sc],
                            radius=10 * sc, fill=GROUP_FILL, outline=GROUP_STROKE,
                            width=max(1, int(sc)))
        text(g.get("label_x", g["x0"] + 10), g.get("label_y", g["y0"] + 19), g["label"], base - 2, "#4b6173", "start")
    # 边
    for p in geo["paths"]:
        sp = _spec(p["edge"]["type"])
        pts = p["points"]
        for a, b in zip(pts, pts[1:]):
            dashline(a, b, sp["color"], 1.7, sp["dash"])
        if sp["head"] != "none" and len(pts) >= 2:
            arrowhead(sp["head"], pts[-2], pts[-1], sp["color"])
    # 节点
    for n in model["nodes"]:
        p = geo["pos"].get(n["id"])
        if not p:
            continue
        if p.get("shape") == "diamond":
            dx, dy = p["w"] / 2.0, p["h"] / 2.0
            quad = [((p["x"] + dx) * sc, p["y"] * sc),
                    ((p["x"] + p["w"]) * sc, (p["y"] + dy) * sc),
                    ((p["x"] + dx) * sc, (p["y"] + p["h"]) * sc),
                    (p["x"] * sc, (p["y"] + dy) * sc)]
            d.polygon(quad, fill=NODE_FILL)
            d.line(quad + [quad[0]], fill=NODE_STROKE,
                   width=max(1, int(round(1.5 * sc))), joint="curve")
        else:
            d.rounded_rectangle([p["x"] * sc, p["y"] * sc, (p["x"] + p["w"]) * sc,
                                 (p["y"] + p["h"]) * sc], radius=7 * sc,
                                fill=NODE_FILL, outline=NODE_STROKE,
                                width=max(1, int(1.5 * sc)))
        y0 = p["y"] + (p["h"] - len(p["lines"]) * base * lay.LINE_H) / 2.0 + base
        for i, ln in enumerate(p["lines"]):
            text(p["x"] + p["w"] / 2.0, y0 + i * base * lay.LINE_H, ln, base)
    # 边标签
    for p in geo["paths"]:
        e = p["edge"]
        if not (e.get("label") or "").strip():
            continue
        b = p["label_box"]
        d.rectangle([b["x0"] * sc, b["y0"] * sc, b["x1"] * sc, b["y1"] * sc], fill="#ffffff")
        text((b["x0"] + b["x1"]) / 2.0, b["y1"] - 4, e["label"], base - 3, LABEL_COLOR)
    # 标题与图例
    t = geo["title"]
    text(t["x"], t["y"], t["text"], t["font"], TEXT_COLOR, "start")
    if t["fig"]:
        text(geo["width"] - t["x"], t["y"], t["fig"], base - 1, MUTED, "end")
    for it in geo["legend"]["items"]:
        dashline((it["x0"], it["y"]), (it["x1"], it["y"]), it["color"], 1.7, it["dash"])
        if it["head"] != "none":
            arrowhead(it["head"], (it["x0"], it["y"]), (it["x1"], it["y"]), it["color"], 7.0)
        text(it["tx"], it["ty"], it["label"], base - 2, LABEL_COLOR, "start")
    if model.get("caption"):
        text(geo["title"]["x"], H / sc - 10, model["caption"], base - 2, MUTED, "start")

    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(dpi, dpi))
    return buf.getvalue(), "pillow-svg-geometry@%ddpi" % dpi


def png_from_pdf(pdf_bytes, dpi=300):
    """用 pymupdf 把矢量 PDF 栅格化。仅在无可用系统字体时兜底。"""
    try:
        try:
            import pymupdf as fitz
        except Exception:
            import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        pix = doc[0].get_pixmap(dpi=dpi)
        data = pix.tobytes("png")
        doc.close()
        return data, "pymupdf@%ddpi" % dpi
    except Exception:
        return None, ""


def _find_font_path():
    import os
    cands = [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhl.ttc",
             r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc",
             "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
             "/System/Library/Fonts/PingFang.ttc"]
    for c in cands:
        if os.path.isfile(c):
            return c
    return None
