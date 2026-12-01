#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""edit.py — 对 graphabs.py 产出的 SVG 做结构化编辑并重新导出位图/矢量。

支持操作（JSONL，每行一个）：
  {"op":"rename","target":"metric-1","value":"CO2 转化率（800 °C）","index":0}
  {"op":"recolor","target":"panel-result","value":"#7A3E9D"}
  {"op":"move","target":"panel-conclusion","dx":0,"dy":-12}
  {"op":"note","value":"图注：数据取 800 °C 稳态 2 h 平均"}

用法:
  python edit.py --svg preview/graphical_abstract.svg --ops examples/ops.example.json --out preview_edit
"""
import argparse
import json
import os
import re
import xml.etree.ElementTree as ET

NS = "http://www.w3.org/2000/svg"


def q(tag):
    return "{%s}%s" % (NS, tag)


def find_group(root, gid):
    for g in root.iter(q("g")):
        if g.get("id") == gid:
            return g
    return None


def find_texts(g):
    return [t for t in g.iter(q("text"))]


def set_text(t, value):
    spans = list(t.iter(q("tspan")))
    for s in spans:
        t.remove(s)
    t.text = value


def shift_g(g, dx, dy):
    for el in g.iter():
        tag = el.tag.split("}")[-1]
        if tag == "rect":
            el.set("x", "%.1f" % (float(el.get("x", 0)) + dx))
            el.set("y", "%.1f" % (float(el.get("y", 0)) + dy))
        elif tag == "circle":
            el.set("cx", "%.1f" % (float(el.get("cx", 0)) + dx))
            el.set("cy", "%.1f" % (float(el.get("cy", 0)) + dy))
        elif tag == "text":
            el.set("x", "%.1f" % (float(el.get("x", 0)) + dx))
            el.set("y", "%.1f" % (float(el.get("y", 0)) + dy))
        elif tag == "path":
            d = el.get("d", "")

            def mv(m):
                return "%s%.1f %.1f" % (m.group(1), float(m.group(2)) + dx, float(m.group(3)) + dy)

            el.set("d", re.sub(r"([ML])\s*(-?[\d.]+)[,\s]+(-?[\d.]+)", mv, d))


def add_note(root, text, width, height):
    new_h = height + 28
    root.set("height", "%d" % new_h)
    root.set("viewBox", "0 0 %d %d" % (int(width), new_h))
    for r in root.iter(q("rect")):
        if float(r.get("width", 0)) >= width * 0.99:
            r.set("height", "%d" % new_h)
    g = ET.SubElement(root, q("g"), {"id": "layer-notes"})
    t = ET.SubElement(g, q("text"), {
        "x": "48", "y": "%.1f" % (new_h - 12),
        "font-size": "10.8", "fill": "#98A2B3", "id": "note-1",
    })
    t.text = text
    return new_h


def apply_ops(root, ops, width, height):
    applied, log = 0, []
    for op in ops:
        kind = op.get("op")
        if kind == "note":
            height = add_note(root, op.get("value", ""), width, height)
            applied += 1
            log.append({"op": "note", "ok": True})
            continue
        g = find_group(root, op.get("target", ""))
        if g is None:
            log.append({"op": kind, "target": op.get("target"), "ok": False, "reason": "target not found"})
            continue
        if kind == "rename":
            texts = find_texts(g)
            idx = int(op.get("index", 0))
            if idx < len(texts):
                set_text(texts[idx], op.get("value", ""))
                applied += 1
                log.append({"op": "rename", "target": op["target"], "ok": True})
            else:
                log.append({"op": "rename", "target": op["target"], "ok": False, "reason": "no text"})
        elif kind == "recolor":
            old = op.get("old")
            new = op.get("value", "#1D4E89")
            for el in g.iter():
                fill = el.get("fill")
                if fill and fill.upper() != "#FFFFFF" and (old is None or fill.upper() == old.upper()):
                    el.set("fill", new)
                if el.get("stroke") and (old is None or (el.get("stroke") or "").upper() == old.upper()):
                    el.set("stroke", new)
            applied += 1
            log.append({"op": "recolor", "target": op["target"], "ok": True})
        elif kind == "move":
            shift_g(g, float(op.get("dx", 0)), float(op.get("dy", 0)))
            applied += 1
            log.append({"op": "move", "target": op["target"], "ok": True})
        else:
            log.append({"op": kind, "ok": False, "reason": "unsupported"})
    return applied, log


# ------------------------------------------------------------------ 渲染
def render_from_svg(root, out_dir, width, height, dpi=200):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, Rectangle, Circle
    from matplotlib import font_manager

    cands = ["Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "SimHei", "DejaVu Sans"]
    have = {f.name for f in font_manager.fontManager.ttflist}
    pick = [c for c in cands if c in have]
    plt.rcParams["font.sans-serif"] = pick or ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    fig = plt.figure(figsize=(width / 72.0, height / 72.0), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), width, height, color="#FFFFFF", zorder=0))

    defs_ids = set()
    for d in root.iter(q("defs")):
        for el in d.iter():
            defs_ids.add(id(el))

    for el in root.iter():
        if id(el) in defs_ids:
            continue
        tag = el.tag.split("}")[-1]
        if tag == "rect":
            w = float(el.get("width", 0))
            h = float(el.get("height", 0))
            if w <= 0 or h <= 0 or (w >= width * 0.99 and h >= height * 0.99):
                continue
            ax.add_patch(FancyBboxPatch((float(el.get("x", 0)), float(el.get("y", 0))), w, h,
                                        boxstyle="round,pad=0,rounding_size=%s" % el.get("rx", "0"),
                                        linewidth=0.8, edgecolor=el.get("stroke", "none"),
                                        facecolor=el.get("fill", "none"), zorder=2))
        elif tag == "circle":
            ax.add_patch(Circle((float(el.get("cx", 0)), float(el.get("cy", 0))),
                                float(el.get("r", 0)),
                                facecolor=el.get("fill", "none"),
                                edgecolor=el.get("stroke", "none"),
                                linewidth=0.9 if el.get("stroke") not in (None, "none") else 0,
                                alpha=float(el.get("opacity", 1)), zorder=2))
        elif tag == "path":
            d = el.get("d", "")
            pts = [(float(a), float(b)) for a, b in
                   re.findall(r"(-?[\d.]+)[,\s]+(-?[\d.]+)", d)]
            if len(pts) >= 2:
                ax.plot([p[0] for p in pts], [p[1] for p in pts],
                        color=el.get("stroke") or el.get("fill") or "#8A94A6", lw=1.2, zorder=2.4)
                ax.annotate("", xy=pts[-1], xytext=pts[-2],
                            arrowprops=dict(arrowstyle="-|>", color=el.get("stroke") or "#8A94A6",
                                            lw=1.2, shrinkA=0, shrinkB=0, mutation_scale=10), zorder=2.5)
        elif tag == "text":
            txt = "".join((el.text or "") + "".join(ts.text or "" for ts in el.iter(q("tspan"))))
            if not txt.strip():
                continue
            ax.text(float(el.get("x", 0)), float(el.get("y", 0)), txt.strip(),
                    fontsize=float(el.get("font-size", 12)),
                    color=el.get("fill", "#1A1F26"),
                    fontweight="bold" if el.get("font-weight") in ("600", "bold") else "normal",
                    ha={"middle": "center", "end": "right"}.get(el.get("text-anchor", "start"), "left"),
                    va="baseline", zorder=3)

    png = os.path.join(out_dir, "graphical_abstract.png")
    pdf = os.path.join(out_dir, "graphical_abstract.pdf")
    fig.savefig(png, dpi=min(int(dpi), 160), facecolor="white")
    fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return os.path.exists(png) and os.path.getsize(png) > 5000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--ops", required=True)
    ap.add_argument("--out", default="preview_edit")
    ap.add_argument("--dpi", default="200")
    args = ap.parse_args()

    ET.register_namespace("", NS)
    tree = ET.parse(args.svg)
    root = tree.getroot()
    width = float(root.get("width"))
    height = float(root.get("height"))

    ops = []
    with open(args.ops, encoding="utf-8") as f:
        raw = f.read().strip()
    if raw.startswith("["):
        ops = json.loads(raw)
    else:
        ops = [json.loads(x) for x in raw.splitlines() if x.strip()]

    applied, log = apply_ops(root, ops, width, height)
    width = float(root.get("width"))
    height = float(root.get("height"))
    os.makedirs(args.out, exist_ok=True)
    svg_out = os.path.join(args.out, "graphical_abstract.svg")
    tree.write(svg_out, encoding="utf-8", xml_declaration=True)
    ok = render_from_svg(root, args.out, width, height, int(args.dpi))
    with open(os.path.join(args.out, "edit_result.json"), "w", encoding="utf-8") as f:
        json.dump({"ops_total": len(ops), "ops_applied": applied, "export_ok": ok,
                   "log": log}, f, ensure_ascii=False, indent=2)
    print(json.dumps({"ops_total": len(ops), "ops_applied": applied, "export_ok": ok}))


if __name__ == "__main__":
    main()
