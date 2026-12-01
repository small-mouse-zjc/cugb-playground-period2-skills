#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""保留来源的编辑：在已生成的 SVG 上改名、改色、挪位、加图注，再重新导出 PNG/PDF。

只改图面表达，不改来源属性（data-source 一律保留）。每条改动都记进 patch.jsonl。

用法：
    python scripts/edit.py --svg preview/apparatus.svg --ops ops.json --out preview_edit
"""

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

NS = "http://www.w3.org/2000/svg"
ART = "apparatus"
GROUP_CLASSES = ("component", "step")


def q(tag):
    return "{%s}%s" % (NS, tag)


def group_text(g):
    parts = []
    for t in g.iter(q("text")):
        txt = "".join((t.text or "") + "".join(ts.text or "" for ts in t.iter(q("tspan"))))
        parts.append(txt.strip())
    return " ".join(p for p in parts if p)


def find_groups(root):
    out = []
    for g in root.iter(q("g")):
        if g.get("class") in GROUP_CLASSES:
            out.append((group_text(g), g))
    return out


def locate(root, target):
    if not target:
        return None
    t = re.sub(r"\s+", "", str(target))
    for label, g in find_groups(root):
        if re.sub(r"\s+", "", label) == t or t in re.sub(r"\s+", "", label):
            return g
    return None


def set_text(g, value):
    """把组内第一段文字整体替换为新值，其余文字段清空。"""
    texts = list(g.iter(q("text")))
    if not texts:
        return False
    first = texts[0]
    x = first.get("x")
    y = first.get("y")
    fs = first.get("font-size") or "10.6"
    fill = first.get("fill") or "#1A1F26"
    anchor = first.get("text-anchor")
    for t in texts[1:]:
        for child in list(t):
            t.remove(child)
        t.text = ""
    for child in list(first):
        first.remove(child)
    first.text = None
    ts = ET.SubElement(first, q("tspan"), {"x": x or "0", "dy": "0"})
    ts.text = value
    first.set("font-size", fs)
    first.set("fill", fill)
    if anchor:
        first.set("text-anchor", anchor)
    return True


def shift(g, dx, dy):
    moved = 0
    for el in g.iter():
        tag = el.tag.split("}")[-1]
        if tag == "rect" or tag == "image" or tag == "use":
            for k, d in (("x", dx), ("y", dy)):
                if el.get(k) is not None:
                    el.set(k, "%.2f" % (float(el.get(k)) + d))
            moved += 1
        elif tag == "text":
            for k, d in (("x", dx), ("y", dy)):
                if el.get(k) is not None:
                    el.set(k, "%.2f" % (float(el.get(k)) + d))
            moved += 1
        elif tag == "line":
            for k, d in (("x1", dx), ("y1", dy), ("x2", dx), ("y2", dy)):
                if el.get(k) is not None:
                    el.set(k, "%.2f" % (float(el.get(k)) + d))
            moved += 1
        elif tag == "circle":
            for k, d in (("cx", dx), ("cy", dy)):
                if el.get(k) is not None:
                    el.set(k, "%.2f" % (float(el.get(k)) + d))
            moved += 1
        elif tag == "tspan":
            for k, d in (("x", dx), ("y", dy)):
                if el.get(k) is not None:
                    el.set(k, "%.2f" % (float(el.get(k)) + d))
    return moved


def recolor(g, fill, stroke):
    done = 0
    for r in g.iter(q("rect")):
        if r.get("data-role") == "kindbar" or r.get("data-role") == "nobar":
            continue
        if fill:
            r.set("fill", fill)
            done += 1
        if stroke:
            r.set("stroke", stroke)
            done += 1
    return done


def add_note(root, text, width, height):
    """在画布底部加一行图注，并把画布加高。"""
    svg = root
    h = float(svg.get("height", height))
    vb = svg.get("viewBox", "0 0 %d %d" % (width, h)).split()
    new_h = h + 30
    svg.set("height", "%.0f" % new_h)
    vb[3] = "%.0f" % new_h
    svg.set("viewBox", " ".join(vb))
    g = ET.SubElement(svg, q("g"), {"id": "layer-notes"})
    t = ET.SubElement(g, q("text"), {"x": "56", "y": "%.0f" % (h + 18), "font-size": "9",
                                     "fill": "#475467"})
    t.text = text
    return True


def parse_path(d):
    pts = []
    for num, cmd in re.findall(r"([ML])\s*([-\d.,\s]+)", d.replace("\n", " ")):
        xy = [float(v) for v in re.split(r"[,\s]+", cmd.strip()) if v]
        if len(xy) >= 2:
            pts.append((xy[0], xy[1]))
    return pts


def render_from_svg(root, out_dir, width, height, dpi=200):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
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
    ax.add_patch(plt.Rectangle((0, 0), width, height, color="#FFFFFF", zorder=0))

    # 管线
    for g in root.iter(q("g")):
        if g.get("class") != "pipe":
            continue
        p = g.find(q("path"))
        if p is None:
            continue
        pts = parse_path(p.get("d", ""))
        if len(pts) < 2:
            continue
        color = p.get("stroke") or "#8A94A6"
        dash = p.get("stroke-dasharray")
        ls = (0, tuple(float(v) for v in dash.replace(",", " ").split())) if dash else "solid"
        ax.plot([x for x, _ in pts], [y for _, y in pts], color=color, lw=1.3,
                linestyle=ls, solid_capstyle="round", zorder=2.4)
        ax.annotate("", xy=pts[-1], xytext=pts[-2],
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=1.3,
                                    shrinkA=0, shrinkB=0, mutation_scale=10), zorder=2.4)

    # 矩形 / 圆 / 线 / 符号路径 / 文字
    pipe_paths = set()
    for g in root.iter(q("g")):
        if g.get("class") == "pipe":
            for p in g.iter(q("path")):
                pipe_paths.add(id(p))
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
            if w <= 0 or h <= 0:
                continue
            if w >= width * 0.99 and h >= height * 0.99:
                continue
            ax.add_patch(FancyBboxPatch((float(el.get("x", 0)), float(el.get("y", 0))), w, h,
                                        boxstyle="round,pad=0,rounding_size=%s" % (el.get("rx", "0")),
                                        linewidth=0.9, edgecolor=el.get("stroke", "none"),
                                        facecolor=el.get("fill", "none"), zorder=2))
        elif tag == "line":
            ax.plot([float(el.get("x1", 0)), float(el.get("x2", 0))],
                    [float(el.get("y1", 0)), float(el.get("y2", 0))],
                    color=el.get("stroke", "#8A94A6"), lw=1.0, zorder=2.5)
        elif tag == "circle":
            ax.add_patch(plt.Circle((float(el.get("cx", 0)), float(el.get("cy", 0))),
                                    float(el.get("r", 0)), fill=el.get("fill") not in (None, "none"),
                                    facecolor=el.get("fill", "none"),
                                    edgecolor=el.get("stroke", "#8A94A6"),
                                    lw=0.9 if el.get("stroke") not in (None, "none") else 0, zorder=2))
        elif tag == "path" and id(el) not in pipe_paths:
            pts = parse_path(el.get("d", ""))
            if len(pts) >= 2:
                solid = el.get("fill") not in (None, "none") and el.get("stroke") in (None, "none")
                if solid:
                    ax.fill([p[0] for p in pts], [p[1] for p in pts],
                            color=el.get("fill"), zorder=2.1)
                else:
                    ax.plot([p[0] for p in pts], [p[1] for p in pts],
                            color=el.get("stroke") or "#8A94A6", lw=0.9, zorder=2.1)
        elif tag == "text":
            txt = "".join((el.text or "") + "".join(ts.text or "" for ts in el.iter(q("tspan"))))
            if not txt.strip():
                continue
            ax.text(float(el.get("x", 0)), float(el.get("y", 0)), txt.strip(),
                    fontsize=float(el.get("font-size", 9)) * 1.0,
                    color=el.get("fill", "#1A1F26"),
                    ha={"middle": "center", "end": "right"}.get(el.get("text-anchor", "start"), "left"),
                    va="baseline", zorder=3)

    png = os.path.join(out_dir, ART + ".png")
    pdf = os.path.join(out_dir, ART + ".pdf")
    fig.savefig(png, dpi=min(int(dpi), 220), facecolor="white")
    fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return os.path.exists(png) and os.path.getsize(png) > 3000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--ops", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    tree = ET.parse(args.svg)
    root = tree.getroot()
    width = float(root.get("width"))
    height = float(root.get("height"))

    with open(args.ops, "r", encoding="utf-8") as fh:
        ops = json.load(fh)

    records = []
    for i, op in enumerate(ops, start=1):
        kind = op.get("op")
        target = op.get("target")
        applied = False
        detail = ""
        if kind == "rename":
            g = locate(root, target)
            if g is not None:
                applied = set_text(g, op.get("value", ""))
                g.set("data-label", op.get("value", ""))
                detail = "%s → %s" % (target, op.get("value"))
        elif kind == "recolor":
            g = locate(root, target)
            if g is not None:
                applied = recolor(g, op.get("fill"), op.get("stroke")) > 0
                detail = "%s: fill=%s, stroke=%s" % (target, op.get("fill"), op.get("stroke"))
        elif kind == "move":
            g = locate(root, target)
            if g is not None:
                applied = shift(g, float(op.get("dx", 0)), float(op.get("dy", 0))) > 0
                detail = "%s: dx=%s, dy=%s" % (target, op.get("dx", 0), op.get("dy", 0))
        elif kind == "note":
            applied = add_note(root, op.get("value", ""), width, height)
            height = float(root.get("height"))
            detail = op.get("value", "")
        else:
            detail = "未知指令，已跳过"
        records.append({"seq": i, "op": kind, "target": target or None, "detail": detail,
                        "source": op.get("source", "manual-edit"), "reason": op.get("reason", ""),
                        "applied": bool(applied)})

    svg_out = os.path.join(args.out, ART + ".svg")
    tree.write(svg_out, encoding="utf-8", xml_declaration=True)
    exported = render_from_svg(root, args.out, width, height, 200)

    with open(os.path.join(args.out, "patch.jsonl"), "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    result = {
        "source_svg": os.path.basename(args.svg),
        "editable_source": ART + ".svg",
        "exports": {"png": ART + ".png" if os.path.exists(os.path.join(args.out, ART + ".png")) else None,
                    "pdf": ART + ".pdf" if os.path.exists(os.path.join(args.out, ART + ".pdf")) else None},
        "ops_total": len(records),
        "ops_applied": sum(1 for r in records if r["applied"]),
        "export_backend": "vector-redraw",
        "export_ok": bool(exported),
        "patch_log": "patch.jsonl",
    }
    with open(os.path.join(args.out, "edit_result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    print(json.dumps({"ops_total": len(records), "ops_applied": result["ops_applied"],
                      "export_backend": "vector-redraw", "export_ok": bool(exported)},
                     ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)


