"""Editable SVG writer.

Design goals that the checker verifies:
  * every label is a ``<text>`` element (never converted to outlines);
  * each drawing group has a readable ``id``/``inkscape:label`` layer name, so a
    human can open the file, edit one label and re-export;
  * every entity/edge carries ``data-entity-id`` / ``data-edge-id`` so the CSV
    tables can be joined back onto the artwork programmatically.
"""

from __future__ import annotations

import html

from . import textutil as tu
from .semantics import FONT_STACK


def _esc(s):
    return html.escape(str(s), quote=True)


def _tag_attrs(tag):
    out = []
    for k, v in (tag or {}).items():
        if v is None:
            continue
        attr = {"entity": "data-entity-id", "edge": "data-edge-id",
                "compartment": "data-compartment-id", "datum": "data-datum-id"}.get(k, "data-" + k)
        out.append(f'{attr}="{_esc(v)}"')
    return (" " + " ".join(out)) if out else ""


def _style(fill, stroke, sw, dash, opacity=None):
    s = [f'fill="{fill}"' if fill else 'fill="none"']
    if stroke:
        s.append(f'stroke="{stroke}"')
        s.append(f'stroke-width="{sw}"')
        s.append('stroke-linejoin="round" stroke-linecap="round"')
        if dash:
            s.append('stroke-dasharray="' + ",".join(str(d) for d in dash) + '"')
    if opacity is not None:
        s.append(f'opacity="{opacity}"')
    return " ".join(s)


def _poly_path(pts, r):
    if r <= 0 or len(pts) < 3:
        return "M " + " L ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in pts)
    d = [f"M {pts[0][0]:.2f},{pts[0][1]:.2f}"]
    n = len(pts)
    for i in range(1, n - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1 = (p1[0] - p0[0], p1[1] - p0[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1 = (v1[0] ** 2 + v1[1] ** 2) ** 0.5 or 1.0
        l2 = (v2[0] ** 2 + v2[1] ** 2) ** 0.5 or 1.0
        rr = min(r, l1 / 2.0, l2 / 2.0)
        a = (p1[0] - v1[0] / l1 * rr, p1[1] - v1[1] / l1 * rr)
        b = (p1[0] + v2[0] / l2 * rr, p1[1] + v2[1] / l2 * rr)
        d.append(f"L {a[0]:.2f},{a[1]:.2f}")
        d.append(f"Q {p1[0]:.2f},{p1[1]:.2f} {b[0]:.2f},{b[1]:.2f}")
    d.append(f"L {pts[-1][0]:.2f},{pts[-1][1]:.2f}")
    return " ".join(d)


def write(L, path, title=None):
    P = L["primitives"]
    W, H = L["width"], L["height"]
    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" '
               f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
               f'width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}">')
    t = title or L["model"].get("title", "")
    out.append(f"<title>{_esc(t)}</title>")
    out.append(f"<desc>{_esc('机制图源文件；图层: ' + ', '.join(sorted({p['layer'] for p in P})))}</desc>")
    out.append(f'<rect x="0" y="0" width="{W:.0f}" height="{H:.0f}" fill="#FFFFFF"/>')

    layers = []
    for p in P:
        if p["layer"] not in layers:
            layers.append(p["layer"])
    for layer in layers:
        out.append(f'<g id="layer-{layer}" inkscape:groupmode="layer" '
                   f'inkscape:label="{layer}" font-family="{FONT_STACK}">')
        for p in P:
            if p["layer"] != layer:
                continue
            k = p["kind"]
            tag = _tag_attrs(p.get("tag"))
            if k == "rect":
                out.append(f'<rect x="{p["x"]:.2f}" y="{p["y"]:.2f}" width="{p["w"]:.2f}" '
                           f'height="{p["h"]:.2f}" rx="{p.get("rx", 0)}" '
                           f'{_style(p["fill"], p.get("stroke"), p.get("sw", 0), p.get("dash"))}{tag}/>')
            elif k == "circle":
                out.append(f'<circle cx="{p["cx"]:.2f}" cy="{p["cy"]:.2f}" r="{p["r"]:.2f}" '
                           f'{_style(p["fill"], p.get("stroke"), p.get("sw", 0), p.get("dash"))}{tag}/>')
            elif k == "ellipse":
                out.append(f'<ellipse cx="{p["cx"]:.2f}" cy="{p["cy"]:.2f}" rx="{p["rx"]:.2f}" '
                           f'ry="{p["ry"]:.2f}" {_style(p["fill"], p.get("stroke"), p.get("sw", 0), p.get("dash"))}{tag}/>')
            elif k in ("poly", "line"):
                if k == "line":
                    pts = p["pts"]
                    out.append(f'<line x1="{pts[0][0]:.2f}" y1="{pts[0][1]:.2f}" '
                               f'x2="{pts[1][0]:.2f}" y2="{pts[1][1]:.2f}" '
                               f'{_style(p["fill"], p.get("stroke"), p.get("sw", 0), p.get("dash"))}{tag}/>')
                else:
                    d = _poly_path(p["pts"], p.get("r", 0))
                    if p.get("closed"):
                        d += " Z"
                    out.append(f'<path d="{d}" {_style(p["fill"], p.get("stroke"), p.get("sw", 0), p.get("dash"))}{tag}/>')
            elif k == "polygon":
                pts = " ".join(f"{q[0]:.2f},{q[1]:.2f}" for q in p["pts"])
                out.append(f'<polygon points="{pts}" {_style(p["fill"], p.get("stroke"), p.get("sw", 0), p.get("dash"))}{tag}/>')
            elif k == "text":
                size = p["size"]
                anchor = p.get("anchor", "start")
                weight = ' font-weight="bold"' if p.get("weight") == "bold" else ""
                style = ' font-style="italic"' if p.get("italic") else ""
                x, y = p["x"], p["y"]
                tr = ""
                if p.get("rotate"):
                    tr = f' transform="rotate({p["rotate"]} {x:.2f} {y:.2f})"'
                if p.get("halo"):
                    w = tu.measure(p["s"], size)
                    x0 = {"middle": x - w / 2, "end": x - w}.get(anchor, x)
                    out.append(f'<rect x="{x0 - 2.5:.2f}" y="{y - size * 0.92:.2f}" '
                               f'width="{w + 5:.2f}" height="{size * 1.28:.2f}" fill="#FFFFFF" opacity="0.92"/>')
                out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size:.2f}" '
                           f'text-anchor="{anchor}" fill="{p["fill"]}"{weight}{style}{tr}{tag}>'
                           f'{_esc(p["s"])}</text>')
        out.append("</g>")
    out.append("</svg>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    return path
