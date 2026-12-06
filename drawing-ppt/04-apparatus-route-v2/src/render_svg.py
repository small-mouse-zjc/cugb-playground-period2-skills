"""SVG export: real <text> elements, layer groups, no outlined glyphs."""
from __future__ import annotations

from xml.sax.saxutils import escape

from scene import Ellipse, Path, Poly, Rect, Scene, Text, arrow_head
from fonts import FAMILY_STACK


def _style_attrs(st, extra=""):
    a = [f'stroke="{st.stroke}"' if st.stroke else 'stroke="none"',
         f'stroke-width="{st.lw:.2f}"',
         f'fill="{st.fill}"' if st.fill else 'fill="none"']
    if st.dash:
        a.append('stroke-dasharray="' + ",".join(f"{d:.2f}" for d in st.dash) + '"')
    a.append('stroke-linejoin="round" stroke-linecap="round"')
    if st.opacity < 1:
        a.append(f'opacity="{st.opacity}"')
    return " ".join(a) + extra


def _path_d(pts):
    d = f"M{pts[0][0]:.2f},{pts[0][1]:.2f}"
    for x, y in pts[1:]:
        d += f" L{x:.2f},{y:.2f}"
    return d


def write_svg(scene: Scene, path: str, title: str = ""):
    fam = ", ".join(f"'{f}'" if " " in f else f for f in FAMILY_STACK)
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" width="{scene.width:.1f}pt" height="{scene.height:.1f}pt" '
        f'viewBox="0 0 {scene.width:.2f} {scene.height:.2f}" version="1.1">',
        f'<title>{escape(title or scene.title)}</title>',
        f'<desc>Editable vector source. Text is real text (font-family: {escape(fam)}); '
        f'every label maps to results/ir_*.json via E##/S## identifiers.</desc>',
        '<rect x="0" y="0" width="100%" height="100%" fill="#ffffff"/>',
    ]
    def emit(it):
        if isinstance(it, Rect):
            if it.w >= scene.width - 0.5 and it.y == 0 and it.style.fill == "#ffffff":
                return []
            return [f'<rect x="{it.x:.2f}" y="{it.y:.2f}" width="{it.w:.2f}" height="{it.h:.2f}" '
                    f'rx="{it.rx:.2f}" {_style_attrs(it.style)}/>']
        if isinstance(it, Ellipse):
            return [f'<ellipse cx="{it.cx:.2f}" cy="{it.cy:.2f}" rx="{it.rx:.2f}" ry="{it.ry:.2f}" {_style_attrs(it.style)}/>']
        if isinstance(it, Poly):
            pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in it.pts)
            tag = "polygon" if it.closed else "polyline"
            return [f'<{tag} points="{pts}" {_style_attrs(it.style)}/>']
        if isinstance(it, Path):
            out = [f'<path d="{_path_d(it.pts)}" {_style_attrs(it.style)} fill="none"/>']
            if it.arrow_end and len(it.pts) >= 2:
                tri = arrow_head(it.pts[-1], it.pts[-2])
                pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in tri)
                out.append(f'<polygon points="{pts}" fill="{it.style.stroke}" stroke="none"/>')
            if it.arrow_start and len(it.pts) >= 2:
                tri = arrow_head(it.pts[0], it.pts[1])
                pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in tri)
                out.append(f'<polygon points="{pts}" fill="{it.style.stroke}" stroke="none"/>')
            return out
        if isinstance(it, Text):
            anchor = {"start": "start", "middle": "middle", "end": "end"}[it.anchor]
            weight = ' font-weight="bold"' if it.weight == "bold" else ""
            return [f'<text x="{it.x:.2f}" y="{it.y:.2f}" font-family="{escape(fam)}" '
                    f'font-size="{it.size:.2f}" fill="{it.color}" text-anchor="{anchor}"{weight} '
                    f'xml:space="preserve">{escape(it.s)}</text>']
        return []

    for layer, items in scene.grouped():
        out.append(f'<g id="layer-{layer}" inkscape:groupmode="layer" inkscape:label="{layer}">')
        for it in items:
            out.extend(emit(it))
        out.append("</g>")
    out.append("</svg>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
