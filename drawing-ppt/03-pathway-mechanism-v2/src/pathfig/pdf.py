"""Vector PDF writer (reportlab), consuming the same scene primitives as SVG.

Why not convert the SVG with a renderer: the PDF must (a) embed every font so it
opens identically on a machine without CJK fonts, (b) keep text as text, and
(c) carry the same arrow geometry.  Drawing the primitive list twice guarantees
all three and keeps the two exports in lockstep.
"""

from __future__ import annotations

import os

from reportlab.lib.colors import HexColor, Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

from . import textutil as tu

PAGE_SCALE_DEFAULT = 0.56  # 1500 px design -> 842 pt (A4 landscape width)


def _register(fonts, state):
    if state.get("done"):
        return
    for role in ("latin", "latin_bold", "cjk", "cjk_bold"):
        path = fonts.get(role)
        if not path:
            continue
        name = "pf_" + role
        if name in pdfmetrics.getRegisteredFontNames():
            state[role] = name
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, path, subfontIndex=0))
            state[role] = name
        except Exception as exc:  # pragma: no cover
            state.setdefault("errors", []).append(f"{role}: {exc}")
    state["done"] = True


def write(L, path, fonts, scale=PAGE_SCALE_DEFAULT, title=None):
    P = L["primitives"]
    W, H = L["width"], L["height"]
    state = {}
    _register(fonts, state)
    lat = state.get("latin")
    lat_b = state.get("latin_bold", lat)
    cjk = state.get("cjk")
    cjk_b = state.get("cjk_bold", cjk)

    pw, ph = W * scale, H * scale
    kw = dict(pagesize=(pw, ph), pageCompression=1)
    if lat:
        # avoid reportlab's default base-14 Helvetica resource: it would be the
        # only non-embedded font in the file and confuse font audits
        kw.update(initialFontName=lat, initialFontSize=10)
    try:
        c = rl_canvas.Canvas(path, **kw)
    except TypeError:
        c = rl_canvas.Canvas(path, pagesize=(pw, ph), pageCompression=1)
    c.setTitle(title or L["model"].get("title", ""))
    c.setSubject("mechanism / pathway figure; entities, edges and evidence in the companion CSV tables")
    c.setCreator("pathfig 1.1")
    c.setKeywords("mechanism diagram, pathway, systems biology, vector, editable")
    c.scale(scale, scale)
    c.setLineJoin(1)
    c.setLineCap(1)

    def Y(y):
        return H - y

    def col(spec):
        if not spec or spec == "none":
            return None
        return HexColor(spec)

    def set_font(role, size, bold=False):
        if role == "cjk" and cjk:
            c.setFont(cjk_b if bold else cjk, size)
            return "cjk", bold and not cjk_b
        c.setFont(lat_b if bold else lat, size)
        return "latin", False

    def draw_text(p):
        size = p["size"]
        s = p["s"]
        anchor = p.get("anchor", "start")
        total = tu.measure(s, size)
        x = p["x"]
        if anchor == "middle":
            x -= total / 2.0
        elif anchor == "end":
            x -= total
        y = Y(p["y"])
        c.saveState()
        if p.get("rotate"):
            c.translate(p["x"], Y(p["y"]))
            c.rotate(-p["rotate"])
            x, y = 0, 0
        if p.get("halo"):
            c.setFillColor(HexColor("#FFFFFF"))
            c.setFillAlpha(0.92)
            c.rect(x - 2.5, y - size * 0.92, total + 5, size * 1.28, stroke=0, fill=1)
            c.setFillAlpha(1)
        c.setFillColor(col(p["fill"]) or HexColor("#000000"))
        cur = x
        for seg, role in tu.split_runs(s):
            if not seg:
                continue
            used_role, need_fake_bold = set_font(role, size, p.get("weight") == "bold")
            if p.get("italic"):
                # shear the text matrix so gene symbols keep their italic
                c.saveState()
                c.transform(1, 0, -0.20, 1, 0.20 * Y(p["y"]), 0)
                if need_fake_bold:
                    c.setTextRenderMode(2)
                    c.setLineWidth(size * 0.03)
                    c.setStrokeColor(col(p["fill"]) or HexColor("#000000"))
                c.drawString(cur, y, seg)
                c.restoreState()
            else:
                if need_fake_bold:
                    c.setTextRenderMode(2)
                    c.setLineWidth(size * 0.03)
                    c.setStrokeColor(col(p["fill"]) or HexColor("#000000"))
                c.drawString(cur, y, seg)
                if need_fake_bold:
                    c.setTextRenderMode(0)
            cur += pdfmetrics.stringWidth(seg, state.get(used_role, lat), size)
        c.restoreState()

    def stroke_opts(p):
        if p.get("dash"):
            c.setDash(list(p["dash"]), 0)
        else:
            c.setDash([], 0)
        c.setLineWidth(p.get("sw", 0) or 0)
        if p.get("stroke"):
            c.setStrokeColor(col(p["stroke"]))

    for p in P:
        k = p["kind"]
        if k == "rect":
            c.saveState()
            stroke_opts(p)
            c.setFillColor(col(p["fill"]) or HexColor("#FFFFFF"))
            r = p.get("rx", 0)
            if r:
                c.roundRect(p["x"], Y(p["y"] + p["h"]), p["w"], p["h"], r,
                            stroke=1 if p.get("stroke") else 0, fill=1)
            else:
                c.rect(p["x"], Y(p["y"] + p["h"]), p["w"], p["h"],
                       stroke=1 if p.get("stroke") else 0, fill=1)
            c.restoreState()
        elif k == "circle":
            c.saveState()
            stroke_opts(p)
            c.setFillColor(col(p["fill"]) or HexColor("#FFFFFF"))
            c.circle(p["cx"], Y(p["cy"]), p["r"], stroke=1 if p.get("stroke") else 0, fill=1)
            c.restoreState()
        elif k == "ellipse":
            c.saveState()
            stroke_opts(p)
            c.setFillColor(col(p["fill"]) or HexColor("#FFFFFF"))
            c.ellipse(p["cx"] - p["rx"], Y(p["cy"] + p["ry"]), p["cx"] + p["rx"], Y(p["cy"] - p["ry"]),
                      stroke=1 if p.get("stroke") else 0, fill=1)
            c.restoreState()
        elif k == "line":
            c.saveState()
            stroke_opts(p)
            c.line(p["pts"][0][0], Y(p["pts"][0][1]), p["pts"][1][0], Y(p["pts"][1][1]))
            c.restoreState()
        elif k in ("poly", "polygon"):
            c.saveState()
            stroke_opts(p)
            c.setFillColor(col(p["fill"]) or HexColor("#FFFFFF"))
            path = c.beginPath()
            pts = p["pts"]
            r = p.get("r", 0)
            path.moveTo(pts[0][0], Y(pts[0][1]))
            if r and len(pts) > 2:
                for i in range(1, len(pts) - 1):
                    p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
                    v1 = (p1[0] - p0[0], p1[1] - p0[1])
                    v2 = (p2[0] - p1[0], p2[1] - p1[1])
                    l1 = (v1[0] ** 2 + v1[1] ** 2) ** 0.5 or 1
                    l2 = (v2[0] ** 2 + v2[1] ** 2) ** 0.5 or 1
                    rr = min(r, l1 / 2, l2 / 2)
                    a = (p1[0] - v1[0] / l1 * rr, p1[1] - v1[1] / l1 * rr)
                    b = (p1[0] + v2[0] / l2 * rr, p1[1] + v2[1] / l2 * rr)
                    path.lineTo(a[0], Y(a[1]))
                    c1 = (a[0] + (p1[0] - a[0]) * 2 / 3.0, a[1] + (p1[1] - a[1]) * 2 / 3.0)
                    c2 = (b[0] + (p1[0] - b[0]) * 2 / 3.0, b[1] + (p1[1] - b[1]) * 2 / 3.0)
                    path.curveTo(c1[0], Y(c1[1]), c2[0], Y(c2[1]), b[0], Y(b[1]))
                path.lineTo(pts[-1][0], Y(pts[-1][1]))
            else:
                for q in pts[1:]:
                    path.lineTo(q[0], Y(q[1]))
            if p.get("closed"):
                path.close()
            do_fill = 1 if (p.get("fill") and p["fill"] != "none") else 0
            do_stroke = 1 if p.get("stroke") else 0
            c.drawPath(path, stroke=do_stroke, fill=do_fill)
            c.restoreState()
        elif k == "text":
            draw_text(p)

    c.showPage()
    c.save()
    used = [v for k, v in state.items() if k in ("latin", "latin_bold", "cjk", "cjk_bold")]
    return path, sorted(set(used))
