"""Scene graph construction: layout + semantics -> backend-independent primitives.

Both the SVG and the PDF writer consume exactly this primitive list, so the two
exports cannot diverge in geometry.  Arrow heads, tails and line samples are
emitted as explicit geometry rather than as SVG ``<marker>`` references, which
is why the PDF contains the same arrow glyphs as the editable SVG.
"""

from __future__ import annotations

import math

from . import textutil as tu
from .semantics import (COMPARTMENT_KINDS, EVIDENCE_TYPE, MOLECULE_STYLE,
                        RELATIONS, ROLES, SIZE_ENCODING, STRENGTHS, MIN_FONT_SIZE)

LAYERS = [
    "bands", "band-labels", "edges", "edge-labels", "nodes", "node-text",
    "title", "legend", "footnote",
]

HEAD_LEN = {"arrow_open": 11.0, "arrow_filled": 10.0, "tbar": 3.0,
            "square_filled": 0.0, "square_hollow": 0.0}
TAIL_LEN = {"circle_P": 6.5, "circle_P_slash": 6.5, "circle_Ub": 7.5,
            "diamond": 6.5, "square_filled": 5.0, "square_hollow": 5.5, "none": 0.0}


def mix(hex_color, white=0.82):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r = int(r * (1 - white) + 255 * white)
    g = int(g * (1 - white) + 255 * white)
    b = int(b * (1 - white) + 255 * white)
    return f"#{r:02X}{g:02X}{b:02X}"


def _add(P, kind, **kw):
    kw["kind"] = kind
    P.append(kw)
    return kw


def _unit(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    if n < 1e-9:
        return (1.0, 0.0)
    return (dx / n, dy / n)


def build(L):
    P = []
    o = L["opts"]
    model = L["model"]
    fsz = o["sym_size"]
    used_rel, used_roles, used_strength, used_etype = set(), set(), set(), set()

    W = L["width"]

    # ---------------- bands ----------------
    for b in L["bands"]:
        _add(P, "rect", x=b["x"], y=b["y"], w=b["w"], h=b["h"], rx=2,
             fill=b["fill"], stroke="#D5D9DE", sw=1.0, layer="bands",
             tag={"compartment": b["id"]})
        if b["kind"] == "membrane":
            _add(P, "line", pts=[[b["x"], b["y"] + 0.8], [b["x"] + b["w"], b["y"] + 0.8]],
                 stroke="#9AA3AD", sw=1.6, fill="none", layer="bands")
            _add(P, "line", pts=[[b["x"], b["y"] + b["h"] - 0.8], [b["x"] + b["w"], b["y"] + b["h"] - 0.8]],
                 stroke="#9AA3AD", sw=1.6, fill="none", layer="bands")
        if b["kind"] == "nucleus":
            _add(P, "line", pts=[[b["x"], b["y"] + 0.8], [b["x"] + b["w"], b["y"] + 0.8]],
                 stroke="#9C8FAA", sw=1.4, fill="none", layer="bands", dash=[7, 4])
        # rotated compartment label in the left gutter
        _add(P, "text", x=b["x"] + 20, y=b["y"] + b["h"] / 2.0, s=b["label"],
             size=o["band_label_size"], anchor="middle", weight="bold",
             fill="#5B6570", rotate=-90, layer="band-labels",
             tag={"compartment": b["id"]})
        _add(P, "line", pts=[[b["x"] + 32, b["y"] + 10], [b["x"] + 32, b["y"] + b["h"] - 10]],
             stroke="#C3CAD1", sw=1.0, fill="none", layer="band-labels")

    # ---------------- edges ----------------
    for r in L["routes"]:
        ed = r["edge"]
        used_rel.add(ed["relation"])
        used_strength.add(ed.get("strength", "moderate"))
        used_etype.add(ed.get("evidence_type", "direct"))
        pts = [list(p) for p in r["pts"]]
        # trim against end markers
        hl = HEAD_LEN.get(r["head"], 0.0)
        if hl > 0 and len(pts) >= 2:
            d = _unit(pts[-2], pts[-1])
            pts[-1] = [pts[-1][0] - d[0] * hl, pts[-1][1] - d[1] * hl]
        tl = TAIL_LEN.get(r["tail"], 0.0)
        if tl > 0 and len(pts) >= 2:
            d = _unit(pts[1], pts[0])
            pts[0] = [pts[0][0] - d[0] * tl, pts[0][1] - d[1] * tl]
        color = _edge_color(r)
        _add(P, "poly", pts=pts, r=7, fill="none", stroke=color, sw=r["sw"], dash=r["dash"],
             layer="edges", tag={"edge": r["id"]})
        # head at the last point, oriented along the incoming segment
        hd = (r["pts"][-2], r["pts"][-1]) if len(r["pts"]) >= 2 else None
        if hd:
            _draw_head(P, r["head"], hd[1], _unit(hd[0], hd[1]), color, r["sw"], r["id"])
        td = (r["pts"][1], r["pts"][0]) if len(r["pts"]) >= 2 else None
        if td and r["tail"] != "none":
            _draw_tail(P, r["tail"], td[1], _unit(td[0], td[1]), color, r["sw"], r["id"])

    # ---------------- nodes ----------------
    for n in L["nodes"].values():
        role = ROLES.get(n["role"], ROLES["other"])
        used_roles.add(n["role"])
        fill = mix(role["color"], 0.86)
        stroke = role["color"]
        dash = [4, 3] if n["no_data"] else None
        shape = MOLECULE_STYLE.get(n["molecule"], MOLECULE_STYLE["protein"])["shape"]
        tag = {"entity": n["id"]}
        if shape == "cut_rect":
            cx, cy, w, h = n["cx"], n["cy"], n["w"], n["h"]
            c = 9
            pts = [[cx - w / 2, cy - h / 2], [cx + w / 2 - c, cy - h / 2],
                   [cx + w / 2, cy - h / 2 + c], [cx + w / 2, cy + h / 2],
                   [cx - w / 2, cy + h / 2]]
            _add(P, "poly", pts=pts, r=0, closed=True, fill=fill, stroke=stroke,
                 sw=2.0, dash=dash, layer="nodes", tag=tag)
        elif shape == "hexagon":
            cx, cy, w, h = n["cx"], n["cy"], n["w"], n["h"]
            pts = [[cx - w / 2, cy], [cx - w / 4, cy - h / 2], [cx + w / 4, cy - h / 2],
                   [cx + w / 2, cy], [cx + w / 4, cy + h / 2], [cx - w / 4, cy + h / 2]]
            _add(P, "poly", pts=pts, r=0, closed=True, fill=fill, stroke=stroke,
                 sw=2.0, dash=dash, layer="nodes", tag=tag)
        elif shape == "ellipse":
            _add(P, "ellipse", cx=n["cx"], cy=n["cy"], rx=n["w"] / 2, ry=n["h"] / 2,
                 fill=fill, stroke=stroke, sw=2.0, dash=dash, layer="nodes", tag=tag)
        else:
            _add(P, "rect", x=n["x"], y=n["y"], w=n["w"], h=n["h"], rx=9,
                 fill=fill, stroke=stroke, sw=2.0, dash=dash, layer="nodes", tag=tag)
            if shape == "round_rect_double":
                _add(P, "rect", x=n["x"] + 4, y=n["y"] + 4, w=n["w"] - 8, h=n["h"] - 8, rx=7,
                     fill="none", stroke=stroke, sw=1.0, dash=None, layer="nodes", tag=tag)

        # transmembrane: mark the two leaflet crossings
        if n["topology"] in ("single_pass", "multi_pass"):
            _add(P, "line", pts=[[n["x"] + 1, n["cy"] - 12], [n["x"] + n["w"] - 1, n["cy"] - 12]],
                 stroke=stroke, sw=3.0, fill="none", layer="nodes", tag=tag)

        # text
        symbol = n["label"]
        size = fsz
        maxw = n["w"] - 16
        while tu.measure(symbol, size) > maxw and size > MIN_FONT_SIZE:
            size -= 0.5
        sub = n.get("sublabel") or ""
        if sub:
            _add(P, "text", x=n["cx"], y=n["cy"] - 3, s=symbol, size=size, anchor="middle",
                 weight="bold", fill="#1B2430", layer="node-text", tag=tag)
            ssz = min(o["sub_size"], size - 2)
            while ssz > MIN_FONT_SIZE and tu.measure(sub, ssz) > maxw:
                ssz -= 0.4
            _add(P, "text", x=n["cx"], y=n["cy"] + 11, s=sub, size=max(ssz, MIN_FONT_SIZE - 0.5),
                 anchor="middle", fill="#4A5563", layer="node-text", tag=tag)
        else:
            _add(P, "text", x=n["cx"], y=n["cy"] + size * 0.35, s=symbol, size=size,
                 anchor="middle", weight="bold", fill="#1B2430", layer="node-text", tag=tag)

        # quantitative badge (must exist in data_map.csv)
        if n["lfc"] is not None:
            val = n["data"].get("log2fc")
            badge = f"log2FC {_fmt(val)}"
            # right-aligned under the node corner: a bottom-centre badge would
            # sit exactly where an edge leaves the node, and a centred one
            # collides with the "P" tail markers of entering edges
            _add(P, "text", x=n["x"] + n["w"] - 3, y=n["y"] + n["h"] + 12, s=badge,
                 size=o["val_size"], anchor="end", fill="#5B6570", layer="node-text",
                 tag={"entity": n["id"], "datum": f"DAT_{n['id']}"})
        elif n["no_data"]:
            _add(P, "text", x=n["x"] + n["w"] - 3, y=n["y"] + n["h"] + 12, s="n.d.",
                 size=o["val_size"], anchor="end", fill="#8A939E", layer="node-text",
                 tag={"entity": n["id"]})

    # ---------------- edge labels ----------------
    for r in L["routes"]:
        x, y = r["label_pos"]
        _add(P, "text", x=x, y=y + r["label_size"] * 0.35, s=r["label"], size=r["label_size"],
             anchor="middle", fill="#2B3542", halo=True, layer="edge-labels",
             tag={"edge": r["id"]}, rotate=None)

    # ---------------- title ----------------
    _add(P, "text", x=o["margin"], y=40, s=model.get("title", "机制图"), size=21.5,
         anchor="start", weight="bold", fill="#121A24", layer="title")
    if model.get("subtitle"):
        _add(P, "text", x=o["margin"], y=64, s=model["subtitle"], size=10.6,
             anchor="start", fill="#5B6570", layer="title")
    _add(P, "line", pts=[[o["margin"], o["title_h"] - 14], [W - o["margin"], o["title_h"] - 14]],
         stroke="#C9D0D7", sw=1.0, fill="none", layer="title")

    # ---------------- legend + footnote (sized here, drawn here) ----------
    legend_h = _draw_legend(P, L, used_rel, used_roles, used_strength, used_etype)
    L["height"] = L["plot_bottom"] + legend_h + o["foot_h"]

    foot = model.get("footnote") or ""
    srcs = "；".join(s.get("doc", "") for s in (model.get("sources") or []) if s.get("doc"))
    left = "来源：" + (srcs or "见 model.json sources")
    left += "   |   实体—边—证据逐条对应见 entities.csv / edges.csv"
    _add(P, "text", x=o["margin"], y=L["height"] - 24, s=left, size=8.6,
         anchor="start", fill="#6B7683", layer="footnote")
    if foot:
        _add(P, "text", x=o["margin"], y=L["height"] - 10, s=foot, size=8.6,
             anchor="start", fill="#6B7683", layer="footnote")

    L["legend"] = {"used_relations": sorted(used_rel), "used_roles": sorted(used_roles),
                   "used_strength": sorted(used_strength), "used_evidence": sorted(used_etype)}
    L["primitives"] = P
    L["width"] = W
    return P


def _fmt(v):
    if isinstance(v, float):
        s = f"{v:.2f}".rstrip("0").rstrip(".")
        return s
    return str(v)


def _edge_color(r):
    if r["relation"] == "inhibits":
        return "#B2182B"
    if r["relation"] in ("phosphorylates", "dephosphorylates", "ubiquitinates"):
        return "#4A3F8F"
    if r["relation"] == "binds":
        return "#6B7683"
    if r["relation"] == "transports":
        return "#1F6F5C"
    return "#2F4858"


def _draw_head(P, kind, tip, d, color, sw, eid):
    tag = {"edge": eid}
    if kind == "arrow_open":
        L, w = 11.0, 5.2
        n = (-d[1], d[0])
        p1 = [tip[0] - d[0] * L + n[0] * w, tip[1] - d[1] * L + n[1] * w]
        p2 = [tip[0] - d[0] * L - n[0] * w, tip[1] - d[1] * L - n[1] * w]
        _add(P, "poly", pts=[p1, tip, p2], r=0, fill="none", stroke=color, sw=sw + 0.4,
             layer="edges", tag=tag)
    elif kind == "arrow_filled":
        L, w = 10.0, 4.6
        n = (-d[1], d[0])
        p1 = [tip[0] - d[0] * L + n[0] * w, tip[1] - d[1] * L + n[1] * w]
        p2 = [tip[0] - d[0] * L - n[0] * w, tip[1] - d[1] * L - n[1] * w]
        _add(P, "polygon", pts=[tip, p1, p2], fill=color, stroke=color, sw=0.6,
             layer="edges", tag=tag)
    elif kind == "tbar":
        w = 7.0
        n = (-d[1], d[0])
        p1 = [tip[0] + n[0] * w, tip[1] + n[1] * w]
        p2 = [tip[0] - n[0] * w, tip[1] - n[1] * w]
        _add(P, "line", pts=[p1, p2], stroke=color, sw=sw + 1.4, fill="none",
             layer="edges", tag=tag)
    elif kind == "square_filled":
        _add(P, "rect", x=tip[0] - 3.5, y=tip[1] - 3.5, w=7, h=7, rx=0,
             fill=color, stroke=color, sw=1, layer="edges", tag=tag)


def _draw_tail(P, kind, tip, d, color, sw, eid):
    tag = {"edge": eid}
    if kind.startswith("circle"):
        r = 7.6 if kind == "circle_Ub" else 6.6
        _add(P, "circle", cx=tip[0], cy=tip[1], r=r, fill="#FFFFFF", stroke=color, sw=1.5,
             layer="edges", tag=tag)
        if kind == "circle_P":
            _add(P, "text", x=tip[0], y=tip[1] + 2.9, s="P", size=7.6, anchor="middle",
                 weight="bold", fill=color, layer="edges", tag=tag)
        elif kind == "circle_P_slash":
            _add(P, "text", x=tip[0], y=tip[1] + 2.9, s="P", size=7.6, anchor="middle",
                 weight="bold", fill=color, layer="edges", tag=tag)
            _add(P, "line", pts=[[tip[0] - 5.4, tip[1] + 5.0], [tip[0] + 5.4, tip[1] - 5.0]],
                 stroke=color, sw=1.4, fill="none", layer="edges", tag=tag)
        elif kind == "circle_Ub":
            _add(P, "text", x=tip[0], y=tip[1] + 2.4, s="Ub", size=6.4, anchor="middle",
                 weight="bold", fill=color, layer="edges", tag=tag)
    elif kind == "diamond":
        r = 6.4
        _add(P, "polygon", pts=[[tip[0], tip[1] - r], [tip[0] + r, tip[1]],
                                [tip[0], tip[1] + r], [tip[0] - r, tip[1]]],
             fill=color, stroke=color, sw=1.0, layer="edges", tag=tag)
    elif kind == "square_hollow":
        _add(P, "rect", x=tip[0] - 4.2, y=tip[1] - 4.2, w=8.4, h=8.4, rx=0,
             fill="#FFFFFF", stroke=color, sw=1.4, layer="edges", tag=tag)
    elif kind == "square_filled":
        _add(P, "rect", x=tip[0] - 3.5, y=tip[1] - 3.5, w=7, h=7, rx=0,
             fill=color, stroke=color, sw=1.0, layer="edges", tag=tag)


# --------------------------------------------------------------------------
def _legend_glyph(P, x, y, relation, w=58):
    """One sample edge inside the legend, drawn by the same code path."""
    rel = RELATIONS[relation]
    _add(P, "line", pts=[[x, y], [x + w, y]], stroke=_edge_color({"relation": relation}),
         sw=1.9, fill="none", layer="legend")
    color = _edge_color({"relation": relation})
    if rel["head"] != "none":
        _draw_head(P, rel["head"], [x + w, y], (1.0, 0.0), color, 1.9, "LEGEND")
    if rel["tail"] != "none":
        _draw_tail(P, rel["tail"], [x, y], (1.0, 0.0), color, 1.9, "LEGEND")


def _draw_legend(P, L, used_rel, used_roles, used_strength, used_etype):
    o = L["opts"]
    model = L["model"]
    W = L["width"]
    margin = o["margin"]
    top = L["plot_bottom"] + 6

    col_w = (W - 2 * margin - 2 * 22) / 3.0
    cols = [margin, margin + col_w + 22, margin + 2 * (col_w + 22)]

    rows_1 = [(("区室", "compartment"), None)]
    ymax = top

    def header(x, y, zh, en=""):
        s = zh if not en else f"{zh}  {en}"
        _add(P, "text", x=x, y=y, s=s, size=10.2, anchor="start", weight="bold",
             fill="#2B3542", layer="legend")

    # ---- column 1: compartments + roles
    y = top + 22
    header(cols[0], y, "区室", "compartments")
    y += 8
    for b in L["bands"]:
        y += 20
        _add(P, "rect", x=cols[0], y=y - 11, w=26, h=14, rx=2, fill=b["fill"],
             stroke="#B9C1C9", sw=0.9, layer="legend")
        _add(P, "text", x=cols[0] + 34, y=y, s=b["label"], size=9.6, anchor="start",
             fill="#3A4552", layer="legend")
    y += 30
    header(cols[0], y, "分子角色", "molecule role (fill + outline colour)")
    y += 6
    for role in sorted(used_roles, key=lambda r: list(ROLES).index(r) if r in ROLES else 99):
        y += 20
        info = ROLES.get(role, ROLES["other"])
        _add(P, "rect", x=cols[0], y=y - 11, w=26, h=14, rx=3, fill=mix(info["color"]),
             stroke=info["color"], sw=1.6, layer="legend")
        _add(P, "text", x=cols[0] + 34, y=y, s=f"{info['zh']}  {role}", size=9.6,
             anchor="start", fill="#3A4552", layer="legend")
    col1_bottom = y

    # ---- column 2: relations
    y = top + 22
    header(cols[1], y, "关系与箭头语义", "relation -> head / tail")
    y += 8
    for rel_key in sorted(used_rel, key=lambda r: list(RELATIONS).index(r)):
        y += 26
        _legend_glyph(P, cols[1], y - 4, rel_key, w=52)
        rel = RELATIONS[rel_key]
        _add(P, "text", x=cols[1] + 62, y=y, s=f"{rel['zh']}", size=9.8, anchor="start",
             fill="#2B3542", layer="legend")
        _add(P, "text", x=cols[1] + 62, y=y + 10.5, s=rel["en"], size=7.9, anchor="start",
             fill="#7A8593", layer="legend")
    y += 26
    _add(P, "text", x=cols[1], y=y, s="箭头指向被作用方；尾端符号表示作用方式（酶促/募集/转运/结合）。",
         size=8.4, anchor="start", fill="#6B7683", layer="legend")
    col2_bottom = y

    # ---- column 3: encodings
    y = top + 22
    header(cols[2], y, "数据编码", "encodings")
    y += 8
    for st in ["established", "moderate", "weak"]:
        if st not in used_strength:
            continue
        y += 22
        _add(P, "line", pts=[[cols[2], y - 4], [cols[2] + 52, y - 4]], stroke="#2F4858",
             sw=STRENGTHS[st]["width"], fill="none", layer="legend")
        _add(P, "text", x=cols[2] + 62, y=y, s=f"{STRENGTHS[st]['zh']}（线宽 {STRENGTHS[st]['width']}）",
             size=9.2, anchor="start", fill="#3A4552", layer="legend")
    y += 22
    _add(P, "line", pts=[[cols[2], y - 4], [cols[2] + 52, y - 4]], stroke="#2F4858",
         sw=1.9, fill="none", dash=[6, 4], layer="legend")
    _add(P, "text", x=cols[2] + 62, y=y, s="间接/推断证据（虚线）", size=9.2, anchor="start",
         fill="#3A4552", layer="legend")
    y += 30
    _add(P, "text", x=cols[2], y=y, s="节点大小 = |log2FC|", size=9.4, anchor="start",
         weight="bold", fill="#2B3542", layer="legend")
    y += 8
    xs = cols[2]
    for lfc, lab in ((0.0, "0"), (1.0, "1.0"), (2.5, "≥2.5")):
        w = 104 + 12 * lfc
        h = 48 + 5 * lfc
        s = 0.30
        _add(P, "rect", x=xs, y=y + 14 - h * s / 2, w=w * s, h=h * s, rx=3,
             fill="#FFFFFF", stroke="#8C8C8C", sw=1.2, layer="legend")
        _add(P, "text", x=xs + w * s + 5, y=y + 14 + 3, s=lab, size=7.8, anchor="start",
             fill="#6B7683", layer="legend")
        xs += w * s + 30
    y += 34
    for line in _split_formula(SIZE_ENCODING["formula_zh"], col_w - 4):
        _add(P, "text", x=cols[2], y=y, s=line, size=7.8, anchor="start", fill="#6B7683",
             layer="legend")
        y += 11
    y += 6
    _add(P, "rect", x=cols[2], y=y - 9, w=22, h=13, rx=3, fill="#FFFFFF",
         stroke="#8C8C8C", sw=1.2, dash=[4, 3], layer="legend")
    _add(P, "text", x=cols[2] + 28, y=y, s="n.d. 无定量数据（虚线边框、基线尺寸）", size=8.2,
         anchor="start", fill="#6B7683", layer="legend")
    col3_bottom = y

    bottom = max(col1_bottom, col2_bottom, col3_bottom) + 12
    return bottom - L["plot_bottom"]


def _split_formula(text, maxw):
    lines, cur = [], ""
    for ch in text:
        if tu.measure(cur + ch, 7.8) > maxw:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines
