#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次绘制，三种输出：把"几何"和"怎么画"彻底分开。

为什么要有这一层
----------------
上一个作品（生物机制图）里 SVG / PDF / PNG 各写了一遍绘制代码，结果同一个
图例形状在三处不一致（受体在 SVG 里是单框、在 PNG 里是双框），文字压框的
判定也就跟着各不相同。这里把**所有绘制意图**录成一串图元（rect / poly /
arrow / text …），再由三个后端各自翻译一次。几何只算一遍，三种格式自然一致。

坐标约定：左上角原点，y 向下（和 SVG 一致）。PDF 后端在写流时翻转成左下原点。
"""

import math
import re

import textkit as T

# ----------------------------------------------------------------- 颜色与字体

INK = "#1f2933"
MUTED = "#5b6b7c"
PAPER = "#ffffff"


def rgb(h):
    h = (h or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def mix(a, b, t):
    """两色线性插值，t=0 取 a。"""
    ca, cb = rgb(a), rgb(b)
    return "#%02x%02x%02x" % tuple(
        int(max(0, min(255, round((ca[i] + (cb[i] - ca[i]) * t) * 255)))) for i in range(3))


class Canvas(object):
    """图元记录器。layer() 只影响 SVG 的分组（=可编辑源文件的图层），其余后端忽略。"""

    def __init__(self, width, height, background=PAPER):
        self.w = float(width)
        self.h = float(height)
        self.background = background
        self.ops = []
        self._group = []

    # --- 分组（SVG 图层）
    def layer(self, name):
        self._group.append(name)
        return self

    def end(self):
        if self._group:
            self._group.pop()
        return self

    def _push(self, kind, **kw):
        kw["op"] = kind
        kw["group"] = self._group[-1] if self._group else ""
        self.ops.append(kw)

    # --- 基本图元
    def rect(self, x0, y0, x1, y1, fill=None, stroke=None, lw=1.0, r=0.0, dash=None):
        self._push("rect", x0=min(x0, x1), y0=min(y0, y1), x1=max(x0, x1), y1=max(y0, y1),
                   fill=fill, stroke=stroke, lw=lw, r=r, dash=dash)

    def circle(self, cx, cy, r, fill=None, stroke=None, lw=1.0, dash=None):
        self._push("circle", cx=cx, cy=cy, r=r, fill=fill, stroke=stroke, lw=lw, dash=dash)

    def poly(self, pts, fill=None, stroke=None, lw=1.0, dash=None, closed=True):
        self._push("poly", pts=[(float(p[0]), float(p[1])) for p in pts],
                   fill=fill, stroke=stroke, lw=lw, dash=dash, closed=closed)

    def polyline(self, pts, color=INK, lw=1.4, dash=None):
        self.poly(pts, fill=None, stroke=color, lw=lw, dash=dash, closed=False)

    def arrow(self, pts, color=INK, lw=1.4, dash=None, head="arrow",
              head_len=7.0, head_w=3.6, tail="none"):
        """折线 + 末端头型。head/tail: arrow（实心三角）/ tee（平头，抑制）/ none。"""
        pts = [(float(p[0]), float(p[1])) for p in pts]
        self._push("arrow", pts=pts, color=color, lw=lw, dash=dash, head=head,
                   head_len=head_len, head_w=head_w, tail=tail)

    def text(self, x, y, s, size, color=INK, anchor="start", italic=False, weight=None):
        if s is None or not str(s).strip():
            return
        self._push("text", x=float(x), y=float(y), s=str(s), size=float(size),
                   color=color, anchor=anchor, italic=bool(italic), weight=weight)

    def textbox(self, x0, y0, x1, y1, s, size, color=INK, italic=False,
                weight=None, pad=4.0, max_lines=None):
        """把一段字排进一个盒子：能一行就一行，必要时折行，绝不压边框。

        返回实际占用的行数与是否被截断——布局层要靠这个决定盒子够不够高。
        """
        lines = wrap(s, size, max(8.0, (x1 - x0) - pad * 2), max_lines)
        lh = size * 1.28
        total = lh * len(lines)
        cy = (y0 + y1) / 2.0 - total / 2.0 + size * 0.9
        for i, ln in enumerate(lines):
            self.text((x0 + x1) / 2.0, cy + i * lh, ln, size, color, "middle",
                      italic=italic, weight=weight)
        return len(lines), T.text_w(s, size) > (x1 - x0) - pad * 2


CJK_PUNCT = "，、；：（）【】《》“”‘’！？"

# 行首禁则：这些字符永远不能出现在行首（国标 GB/T 15834 的老规矩）。
# 断行时撞上它们，就把上一行最后一个字一起带下来。
NO_LINE_START = set("，。、；：？！）〕〉》」』】”’·—…～%‰℃,.;:!?)]}")

PNG_MAX_BYTES = 460 * 1024   # 留出余量，别贴着 500KB 的上限走


# 单位样子的短词：紧跟在数字后面就不许断行
UNITISH = re.compile(r"^[A-Za-zµμ%/°℃⁰¹²³.\-]{1,8}$")


def _latin_tokens(run):
    """西文按词切，词尾带空格；"数字 + 单位"粘成一块。

    整段西文当一个块（旧做法）会让 _hard_break 按字硬断，
    图上就出现 "mis cibility" "re servoir" 这种断在半个词上的行——
    英文材料一眼就废了。按词切之后，只有单个超长词才走硬断。
    """
    # 中文与西文之间的那个空格：split(" ") 会把它变成一个空段，
    # 空段被跳过，"超临界 CO₂" 就粘成 "超临界CO₂"。这里把前导空格捡回来。
    lead = ""
    if run[:1].isspace():
        lead, run = " ", run.lstrip()
    parts = run.split(" ")
    toks, i, n = [], 0, len(parts)
    while i < n:
        p = parts[i]
        if not p:
            i += 1
            continue
        nxt = parts[i + 1] if i + 1 < n else ""
        glue = bool(nxt) and bool(re.search(r"\d$", p)) and bool(UNITISH.match(nxt))
        if glue:
            tok, i = p + " " + nxt, i + 2
        else:
            tok, i = p, i + 1
        if i < n:
            tok += " "          # 词尾留空格：断点在这里
        if not toks:
            tok = lead + tok
        toks.append(tok)
    return toks


def _tokens(s):
    """切成"不可再断的小块"：汉字/中文标点各成一块，西文按词切。

    西文整块一个 token 时，只要比一行宽就得按字硬断，
    "0.01–20 mL/min" 会断成 "0.01–2" + "0 mL/min"、单词会断在半个词上。
    按词切 + 数字单位粘连，两个毛病一起解决。
    """
    toks, cur = [], ""
    for ch in s:
        if ord(ch) > 0x2E80 or ch in CJK_PUNCT:
            if cur:
                toks.extend(_latin_tokens(cur))
                cur = ""
            toks.append(ch)
        else:
            cur += ch
    if cur:
        toks.extend(_latin_tokens(cur))
    return toks


def _hard_break(tok, size, max_w):
    """单个西文块本身就比一行宽（长公式/长路径）时，只能按字硬断。"""
    out, cur = [], ""
    for ch in tok:
        if cur and T.text_w(cur + ch, size) > max_w:
            out.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def wrap(s, size, max_w, max_lines=None):
    """按实测字宽断行：中文逐字可断，西文整词不断；超出行数就末行加省略号。"""
    s = (s or "").strip()
    if not s:
        return [""]
    if T.text_w(s, size) <= max_w:
        return [s]
    lines, cur = [], ""
    for tok in _tokens(s):
        for piece in (_hard_break(tok, size, max_w)
                      if T.text_w(tok, size) > max_w else [tok]):
            if cur and T.text_w(cur + piece, size) > max_w:
                carry = ""
                if piece[:1] in NO_LINE_START and len(cur.rstrip()) >= 2:
                    # 行首禁则：逗号、句号、右括号这类不能起行。把上一行最后
                    # 一个字一起带下来，新行以"字 + 标点"开头，宽度只会更小。
                    carry = cur.rstrip()[-1]
                    cur = cur.rstrip()[:-1]
                lines.append(cur.rstrip())
                if max_lines and len(lines) >= max_lines:
                    cur = ""
                    break
                cur = carry + (piece.lstrip() if piece.startswith(" ") else piece)
            else:
                cur += piece
        if max_lines and len(lines) >= max_lines:
            break
    if cur and (not max_lines or len(lines) < max_lines):
        lines.append(cur.rstrip())
    if max_lines and lines and T.text_w(lines[-1], size) > max_w - size:
        lines[-1] = T.ellipsis(lines[-1], size, max_w)
    return lines or [""]


def dash_of(v):
    return v if v else None


# ----------------------------------------------------------------- SVG 后端

def render_svg(cv, meta=None):
    meta = meta or {}
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" '
           'viewBox="0 0 %.0f %.0f" font-family="%s">'
           % (cv.w, cv.h, cv.w, cv.h,
              "Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif")]
    out.append("<title>%s</title>" % _xml(meta.get("title", "figure")))
    if meta.get("desc"):
        out.append("<desc>%s</desc>" % _xml(meta["desc"]))
    out.append('<rect x="0" y="0" width="%.1f" height="%.1f" fill="%s"/>'
               % (cv.w, cv.h, cv.background))
    cur = None
    for o in cv.ops:
        if o["group"] != cur:
            if cur is not None:
                out.append("</g>")
            cur = o["group"]
            out.append('<g id="%s">' % _xml(cur or "misc"))
        out.append(_svg_op(o))
    if cur is not None:
        out.append("</g>")
    out.append("</svg>")
    return "\n".join(x for x in out if x)


def _svg_op(o):
    k = o["op"]
    if k == "rect":
        r = o["r"]
        return ('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" rx="%.2f" %s/>'
                % (o["x0"], o["y0"], o["x1"] - o["x0"], o["y1"] - o["y0"], r,
                   _paint(o["fill"], o["stroke"], o["lw"], o["dash"])))
    if k == "circle":
        return ('<circle cx="%.2f" cy="%.2f" r="%.2f" %s/>'
                % (o["cx"], o["cy"], o["r"], _paint(o["fill"], o["stroke"], o["lw"], o["dash"])))
    if k == "poly":
        pts = " ".join("%.2f,%.2f" % p for p in o["pts"])
        tag = "polygon" if o["closed"] else "polyline"
        extra = "" if o["closed"] else ' fill="none"'
        return '<%s points="%s"%s %s/>' % (tag, pts, extra,
                                           _paint(o["fill"] if o["closed"] else None,
                                                  o["stroke"], o["lw"], o["dash"]))
    if k == "arrow":
        return _svg_arrow(o)
    if k == "text":
        return _svg_text(o)
    return ""


def _paint(fill, stroke, lw, dash):
    a = 'fill="%s"' % (fill or "none")
    if stroke:
        a += ' stroke="%s" stroke-width="%.2f" stroke-linejoin="round"' % (stroke, lw)
        if dash:
            a += ' stroke-dasharray="%s"' % dash
        a += ' stroke-linecap="round"'
    return a


def _svg_arrow(o):
    out = ['<polyline points="%s" fill="none" stroke="%s" stroke-width="%.2f" '
           'stroke-linejoin="round" stroke-linecap="round"%s/>'
           % (" ".join("%.2f,%.2f" % p for p in o["pts"]), o["color"], o["lw"],
              (' stroke-dasharray="%s"' % o["dash"]) if o["dash"] else "")]
    for which in ("tail", "head"):
        kind = o[which]
        if kind in (None, "none") or len(o["pts"]) < 2:
            continue
        if which == "tail":
            tip, prev = o["pts"][0], o["pts"][1]
        else:
            tip, prev = o["pts"][-1], o["pts"][-2]
        ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
        out.append(_svg_head(kind, tip, ang, o["color"], o["head_len"], o["head_w"]))
    return "".join(out)


def _svg_head(kind, tip, ang, color, hl, hw):
    tx, ty = tip
    if kind == "arrow":
        bx, by = tx - math.cos(ang) * hl, ty - math.sin(ang) * hl
        nx, ny = -math.sin(ang) * hw, math.cos(ang) * hw
        return ('<polygon points="%.2f,%.2f %.2f,%.2f %.2f,%.2f" fill="%s"/>'
                % (tx, ty, bx + nx, by + ny, bx - nx, by - ny, color))
    if kind == "tee":
        nx, ny = -math.sin(ang) * hw * 1.7, math.cos(ang) * hw * 1.7
        return ('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" '
                'stroke-width="%.2f" stroke-linecap="round"/>'
                % (tx + nx, ty + ny, tx - nx, ty - ny, color, 2.0))
    return ""


def _svg_text(o):
    a = 'x="%.2f" y="%.2f" font-size="%.2f" fill="%s"' % (o["x"], o["y"], o["size"], o["color"])
    a += ' text-anchor="%s"' % {"middle": "middle", "end": "end"}.get(o["anchor"], "start")
    if o["italic"]:
        a += ' font-style="italic"'
    if o["weight"]:
        a += ' font-weight="%s"' % o["weight"]
    return '<text %s>%s</text>' % (a, _xml(o["s"]))


def _xml(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


# ----------------------------------------------------------------- PDF 后端

PDF_SAFE = {"µ": "μ", "å": "a", "Å": "A"}
# STSong-Light 的 CIDS 顺序：CID = 码位 - 31，逐 CID 给拉丁真宽，
# 否则 'i' 白占半个字宽，读出来是 "sapi ens"。
_LAT = "[1 [%s]]" % " ".join(str(T.PDF_LATIN_W.get(chr(0x20 + i), 500)) for i in range(95))


def _hex_cid(s):
    for k, v in PDF_SAFE.items():
        s = s.replace(k, v)
    return s.encode("utf-16-be").hex().upper()


def _hex_win(s):
    return "".join("%02X" % b for b in s.encode("cp1252", "replace"))


def render_pdf(cv):
    H = cv.h
    ops = []

    def fill(c):
        r, g, b = rgb(c)
        ops.append("%.4f %.4f %.4f rg" % (r, g, b))

    def stroke(c):
        r, g, b = rgb(c)
        ops.append("%.4f %.4f %.4f RG" % (r, g, b))

    def path(pts, closed=True):
        ops.append("%.2f %.2f m" % (pts[0][0], H - pts[0][1]))
        for p in pts[1:]:
            ops.append("%.2f %.2f l" % (p[0], H - p[1]))
        if closed:
            ops.append("h")

    def paint(o):
        f, s = o.get("fill"), o.get("stroke")
        if s:
            stroke(s)
            ops.append("%.2f w" % o["lw"])
            ops.append("[%s] 0 d" % (o["dash"] or ""))
            ops.append("1 J 1 j")
        if f:
            fill(f)
        ops.append("B" if (f and s) else ("f" if f else "S"))

    for o in cv.ops:
        k = o["op"]
        if k == "rect":
            x, y = o["x0"], o["y0"]
            w_, h_ = o["x1"] - x, o["y1"] - y
            r = min(o["r"], w_ / 2.0, h_ / 2.0)
            if r <= 0.4:
                ops.append("%.2f %.2f %.2f %.2f re" % (x, H - y - h_, w_, h_))
            else:
                # 圆角矩形整条路径都在 SVG 坐标里算，再逐点翻 y。
                # （别只翻起点交给 path()——弧线是原样写进流里的，会一半翻一半不翻。）
                kk = 0.5523 * r
                fy = lambda v: H - v
                ops.append("%.2f %.2f m" % (x + r, fy(y)))
                ops.append("%.2f %.2f l" % (x + w_ - r, fy(y)))
                ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                           % (x + w_ - r + kk, fy(y), x + w_, fy(y + r - kk), x + w_, fy(y + r)))
                ops.append("%.2f %.2f l" % (x + w_, fy(y + h_ - r)))
                ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                           % (x + w_, fy(y + h_ - r + kk), x + w_ - r + kk, fy(y + h_),
                              x + w_ - r, fy(y + h_)))
                ops.append("%.2f %.2f l" % (x + r, fy(y + h_)))
                ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                           % (x + r - kk, fy(y + h_), x, fy(y + h_ - r + kk), x, fy(y + h_ - r)))
                ops.append("%.2f %.2f l" % (x, fy(y + r)))
                ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
                           % (x, fy(y + r - kk), x + r - kk, fy(y), x + r, fy(y)))
                ops.append("h")
            paint(o)
        elif k == "circle":
            _pdf_circle(ops, o, H, paint)
        elif k == "poly":
            path(o["pts"], o["closed"])
            if not o["closed"]:
                stroke(o["stroke"] or INK)
                ops.append("%.2f w" % o["lw"])
                ops.append("[%s] 0 d" % (o["dash"] or ""))
                ops.append("S")
            else:
                paint(o)
        elif k == "arrow":
            stroke(o["color"])
            ops.append("%.2f w" % o["lw"])
            ops.append("[%s] 0 d" % (o["dash"] or ""))
            ops.append("1 J 1 j")
            path(o["pts"], closed=False)
            ops.append("S")
            for which in ("tail", "head"):
                kind = o[which]
                if kind in (None, "none"):
                    continue
                tip, prev = (o["pts"][0], o["pts"][1]) if which == "tail" else \
                            (o["pts"][-1], o["pts"][-2])
                ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
                _pdf_head(ops, kind, tip, ang, o["color"], o["head_len"], o["head_w"], H, fill)
        elif k == "text":
            _pdf_text(ops, o, H, fill)
    return _pdf_bytes(ops, cv.w, cv.h)


def _pdf_circle(ops, o, H, paint):
    cx, cy, r = o["cx"], H - o["cy"], o["r"]
    kk = 0.5523 * r
    ops.append("%.2f %.2f m" % (cx + r, cy))
    ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
               % (cx + r, cy + kk, cx + kk, cy + r, cx, cy + r))
    ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
               % (cx - kk, cy + r, cx - r, cy + kk, cx - r, cy))
    ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
               % (cx - r, cy - kk, cx - kk, cy - r, cx, cy - r))
    ops.append("%.2f %.2f %.2f %.2f %.2f %.2f c"
               % (cx + kk, cy - r, cx + r, cy - kk, cx + r, cy))
    ops.append("h")
    paint(o)


def _pdf_head(ops, kind, tip, ang, color, hl, hw, H, fill):
    tx, ty = tip[0], H - tip[1]
    if kind == "arrow":
        bx, by = tx - math.cos(ang) * hl, ty + math.sin(ang) * hl
        nx, ny = -math.sin(ang) * hw, -math.cos(ang) * hw
        fill(color)
        ops.append("%.2f %.2f m %.2f %.2f l %.2f %.2f l h f"
                   % (tx, ty, bx + nx, by + ny, bx - nx, by - ny))
    elif kind == "tee":
        nx, ny = -math.sin(ang) * hw * 1.7, -math.cos(ang) * hw * 1.7
        ops.append("%.4f %.4f %.4f RG" % rgb(color))
        ops.append("2.0 w 1 J")
        ops.append("%.2f %.2f m %.2f %.2f l S" % (tx + nx, ty + ny, tx - nx, ty - ny))


def _pdf_text(ops, o, H, fill):
    segs = T.runs(o["s"], o["size"])
    total = T.text_w_pdf(o["s"], o["size"])
    x0 = {"middle": o["x"] - total / 2.0, "end": o["x"] - total}.get(o["anchor"], o["x"])
    fill(o["color"])
    ops.append("BT")
    cur = 0.0
    for sg in segs:
        t = sg["text"]
        if not t:
            continue
        px, py = x0 + cur, H - (o["y"] + sg["dy"])
        if all(ord(c) < 0x80 or T.is_win_punct(c) for c in t):
            # 拉丁字母走 base-14 的 Times：每个阅读器内置同一份字宽表，换机器不变。
            ops.append("1 0 0 1 %.2f %.2f Tm" % (px, py))
            ops.append("/%s %.2f Tf" % ("F3" if o["italic"] else "F2", sg["size"]))
            ops.append("<%s> Tj" % _hex_win(t))
            cur += T.text_w_pdf(t, sg["size"])
            continue
        # 汉字/希腊字母只有 STSong 有；CID 宽与墨迹对不上，必须逐字定位。
        shear = 0.21 if o["italic"] else 0.0
        for ch in t:
            ops.append("1 0 %.3f 1 %.2f %.2f Tm" % (shear, x0 + cur, py))
            ops.append("/F1 %.2f Tf" % sg["size"])
            ops.append("<%s> Tj" % _hex_cid(ch))
            cur += T.text_w_pdf(ch, sg["size"])
    ops.append("ET")


def _pdf_bytes(ops, W, H):
    content = ("\n".join(ops)).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << "
         "/Font << /F1 5 0 R /F2 8 0 R /F3 9 0 R >> >> /Contents 4 0 R >>"
         % (W, H)).encode(),
        ("<< /Length %d >>\nstream\n" % len(content)).encode() + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H "
        b"/DescendantFonts [6 0 R] >>",
        ("<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light "
         "/CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 4 >> "
         "/FontDescriptor 7 0 R /DW 1000 /W %s >>" % _LAT).encode(),
        b"<< /Type /FontDescriptor /FontName /STSong-Light /Flags 4 "
        b"/FontBBox [-25 -254 1000 880] /ItalicAngle 0 /Ascent 880 /Descent -120 "
        b"/CapHeight 880 /StemV 93 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Italic /Encoding /WinAnsiEncoding >>",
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


# ----------------------------------------------------------------- PNG 后端

def _font_path(italic=False):
    cands = []
    if italic:
        cands += [r"C:\Windows\Fonts\msyhbd.ttc"]
    cands += [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
              "/System/Library/Fonts/PingFang.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]
    for p in cands:
        import os
        if os.path.isfile(p):
            return p
    return ""


def render_png(cv, dpi=300):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None, "no-pillow"
    fp = _font_path()
    if not fp:
        return None, "no-cjk-font"
    sc = dpi / 72.0
    W, H = int(round(cv.w * sc)), int(round(cv.h * sc))
    img = Image.new("RGB", (W, H), cv.background)
    d = ImageDraw.Draw(img)
    cache = {}

    def F(px):
        k = max(6, int(round(px)))
        if k not in cache:
            cache[k] = ImageFont.truetype(fp, k)
        return cache[k]

    def pts_of(p):
        return [(p[0] * sc, p[1] * sc) for p in p]

    for o in cv.ops:
        k = o["op"]
        if k == "rect":
            box = [o["x0"] * sc, o["y0"] * sc, o["x1"] * sc, o["y1"] * sc]
            wd = max(1, int(round(o["lw"] * sc))) if o["stroke"] else 0
            if o["r"] > 0.5:
                d.rounded_rectangle(box, radius=o["r"] * sc, fill=o["fill"],
                                    outline=o["stroke"], width=wd)
            else:
                d.rectangle(box, fill=o["fill"], outline=o["stroke"], width=wd)
        elif k == "circle":
            box = [(o["cx"] - o["r"]) * sc, (o["cy"] - o["r"]) * sc,
                   (o["cx"] + o["r"]) * sc, (o["cy"] + o["r"]) * sc]
            wd = max(1, int(round(o["lw"] * sc))) if o["stroke"] else 0
            d.ellipse(box, fill=o["fill"], outline=o["stroke"], width=wd)
        elif k == "poly":
            p = pts_of(o["pts"])
            wd = max(1, int(round(o["lw"] * sc)))
            if o["fill"]:
                d.polygon(p, fill=o["fill"])
            if o["stroke"]:
                d.line(p + ([p[0]] if o["closed"] else []), fill=o["stroke"], width=wd,
                       joint="curve")
        elif k == "arrow":
            p = pts_of(o["pts"])
            lw = max(1, int(round(o["lw"] * sc)))
            if o["dash"]:
                _dashed(d, p, o["color"], lw, [float(x) * sc for x in o["dash"].split()])
            else:
                d.line(p, fill=o["color"], width=lw, joint="curve")
            for which in ("tail", "head"):
                kind = o[which]
                if kind in (None, "none"):
                    continue
                tip, prev = (p[0], p[1]) if which == "tail" else (p[-1], p[-2])
                ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
                hl, hw = o["head_len"] * sc, o["head_w"] * sc
                if kind == "arrow":
                    bx, by = tip[0] - math.cos(ang) * hl, tip[1] - math.sin(ang) * hl
                    nx, ny = -math.sin(ang) * hw, math.cos(ang) * hw
                    d.polygon([tip, (bx + nx, by + ny), (bx - nx, by - ny)], fill=o["color"])
                elif kind == "tee":
                    nx, ny = -math.sin(ang) * hw * 1.7, math.cos(ang) * hw * 1.7
                    d.line([(tip[0] + nx, tip[1] + ny), (tip[0] - nx, tip[1] - ny)],
                           fill=o["color"], width=max(2, int(round(2.0 * sc))))
        elif k == "text":
            _png_text(d, img, o, sc, F, Image, ImageDraw)

    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG", dpi=(dpi, dpi), optimize=True)
    data = buf.getvalue()
    # 交付包对单文件有体积上限，300dpi 的全彩 PNG 会顶到 800KB+。
    # 线稿只有几种主色，量化到 256 色肉眼看不出差别，体积却能砍到三分之一。
    if len(data) > PNG_MAX_BYTES:
        for n in (256, 192, 128, 96, 64):
            q = img.quantize(colors=n, method=Image.MEDIANCUT, dither=Image.NONE)
            b2 = io.BytesIO()
            q.save(b2, format="PNG", dpi=(dpi, dpi), optimize=True)
            if len(b2.getvalue()) <= PNG_MAX_BYTES:
                return b2.getvalue(), "pil-q%d" % n
        return b2.getvalue(), "pil-q%d" % n
    return data, "pil"


def _png_text(d, img, o, sc, F, Image, ImageDraw):
    segs = T.runs(o["s"], o["size"])
    ws = [F(sg["size"] * sc).getlength(sg["text"]) for sg in segs]
    total = sum(ws)
    # 用 PIL 自己的 advance 量宽：估算值会让 "SMAD" 这类宽字压住后一个字。
    cx = {"middle": o["x"] * sc - total / 2.0,
          "end": o["x"] * sc - total}.get(o["anchor"], o["x"] * sc)
    for sg, w in zip(segs, ws):
        f = F(sg["size"] * sc)
        bx, by = cx, (o["y"] + sg["dy"]) * sc
        if o["italic"]:
            _oblique(img, f, o["color"], sg["text"], bx, by, Image, ImageDraw)
        else:
            d.text((bx, by), sg["text"], font=f, fill=o["color"], anchor="ls")
        cx += w


def _oblique(img, font, color, txt, X, Y, Image, ImageDraw, shear=0.21):
    """雅黑没有斜体字重，PIL 也不会替我们倾斜；画到临时层按基线剪切。"""
    w = int(math.ceil(font.getlength(txt))) + 4
    asc, desc = font.getmetrics()
    h = asc + desc + 4
    pad = int(math.ceil(shear * asc)) + 4
    layer = Image.new("RGBA", (w + pad, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((0, 2), txt, font=font, fill=color, anchor="la")
    yb = 2 + asc
    layer = layer.transform((w + pad, h), Image.AFFINE,
                            (1, shear, -shear * yb, 0, 1, 0), resample=Image.BICUBIC)
    img.paste(layer, (int(round(X)), int(round(Y - yb))), layer)


def _dashed(d, pts, color, lw, pattern):
    on, off = pattern[0], pattern[-1]
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg <= 0.01:
            continue
        ux, uy = (x1 - x0) / seg, (y1 - y0) / seg
        t = 0.0
        draw = True
        while t < seg:
            ln = min(on if draw else off, seg - t)
            if draw:
                d.line([(x0 + ux * t, y0 + uy * t), (x0 + ux * (t + ln), y0 + uy * (t + ln))],
                       fill=color, width=lw)
            t += ln
            draw = not draw
