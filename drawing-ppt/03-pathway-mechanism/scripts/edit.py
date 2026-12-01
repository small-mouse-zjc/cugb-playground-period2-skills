#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""保留来源的编辑：在已生成的 SVG 上改标签、改配色、挪位置、加图注，再重新导出 PNG/PDF。

用法：
    python scripts/edit.py --svg /app/output/mechanism.svg --ops ops.json --out /app/output/edit1

ops.json 支持的操作（按顺序执行，逐条留痕到 patch.jsonl）：
    {"op": "rename",  "target": "HIF-1α", "value": "HIF-1α（低氧诱导因子）", "reason": "统一术语"}
    {"op": "recolor", "target_type": "protein", "fill": "#EAF2FF", "stroke": "#2F5DA8", "reason": "期刊配色"}
    {"op": "recolor", "target": "VEGF", "fill": "#FFF4E5", "reason": "高亮关键因子"}
    {"op": "move",    "target": "VEGF", "dx": 0, "dy": 24, "reason": "拉开与标签的距离"}
    {"op": "note",    "value": "图注：箭头含义见下方图例，来源见 entity_relation.csv。", "reason": "补图注"}
"""

import argparse
import json
import os
import shutil
import sys
import time
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def q(tag):
    return "{%s}%s" % (SVG_NS, tag)


def node_label(g):
    texts = []
    for t in g.iter(q("text")):
        texts.append("".join(tspan.text or "" for tspan in t.iter(q("tspan"))) if len(list(t.iter(q("tspan")))) else (t.text or ""))
    return (texts[0] if texts else "").strip()


def find_nodes(root):
    out = []
    for g in root.iter(q("g")):
        if g.get("class") == "node":
            out.append((node_label(g), g))
    return out


def relabel(g, value):
    """换标签：首行写新文本，删除多余行，保持居中锚点。"""
    for t in g.iter(q("text")):
        spans = list(t.iter(q("tspan")))
        if spans:
            spans[0].text = value
            for extra in spans[1:]:
                t.remove(extra)
        else:
            t.text = value
        return True
    return False


def recolor(g, fill, stroke):
    """改配色：外框改 fill/stroke，左侧类型色条跟随主色变化。"""
    changed = []
    bars = []
    for r in g.iter(q("rect")):
        if r.get("data-role") == "typebar":
            bars.append(r)
            continue
        if fill:
            r.set("fill", fill)
            changed.append("fill=%s" % fill)
        if stroke:
            r.set("stroke", stroke)
            r.set("stroke-width", r.get("stroke-width", "1"))
            changed.append("stroke=%s" % stroke)
    if fill:
        for b in bars:
            b.set("fill", fill)
    return changed


def shift(g, dx, dy):
    for r in g.iter(q("rect")):
        r.set("x", "%.1f" % (float(r.get("x", 0)) + dx))
        r.set("y", "%.1f" % (float(r.get("y", 0)) + dy))
    for t in g.iter(q("text")):
        t.set("x", "%.1f" % (float(t.get("x", 0)) + dx))
        ty = float(t.get("y", 0)) + dy
        t.set("y", "%.1f" % ty)
    return dx, dy


def add_note(root, value, width, height):
    layer = None
    for g in root.iter(q("g")):
        if g.get("id") == "layer-legend":
            layer = g
    if layer is None:
        layer = ET.SubElement(root, q("g"), {"id": "layer-legend"})
    t = ET.SubElement(layer, q("text"), {"x": "24", "y": "%.1f" % (height - 6),
                                         "font-size": "10", "fill": "#667085"})
    t.text = value
    return value


def parse_path(d):
    """只解析本 Skill 自己产出的 M/L 正交路径。"""
    pts, cur = [], None
    for token in d.replace(",", " ").split():
        if token in ("M", "L"):
            cur = token
            continue
        if cur is not None:
            pts.append(float(token))
    return [(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2)]


def render_from_svg(root, out_dir, width, height, dpi=300):
    """按 SVG 的实际几何重绘 PNG/PDF，保证编辑后的导出件与源文件一致。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    from matplotlib import font_manager

    cands = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Source Han Sans SC",
             "WenQuanYi Zen Hei", "PingFang SC", "Arial Unicode MS"]
    have = {f.name for f in font_manager.fontManager.ttflist}
    pick = [c for c in cands if c in have]
    plt.rcParams["font.sans-serif"] = (pick or []) + ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    fig = plt.figure(figsize=(width / 160.0, height / 160.0), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 0), width, height, color="white", zorder=0))

    for g in root.iter(q("g")):
        if g.get("id") != "layer-compartments":
            continue
        for rr in g.iter(q("rect")):
            ax.add_patch(FancyBboxPatch((float(rr.get("x", 0)), float(rr.get("y", 0))),
                                        float(rr.get("width", 0)), float(rr.get("height", 0)),
                                        boxstyle="round,pad=0,rounding_size=8", linewidth=0.8,
                                        edgecolor=rr.get("stroke", "#E4E7EC"),
                                        facecolor=rr.get("fill", "#FFFFFF"), zorder=0.5))
        for tt in g.iter(q("text")):
            ax.text(float(tt.get("x", 0)), float(tt.get("y", 0)), tt.text or "",
                    fontsize=7.4, color=tt.get("fill", "#98A2B3"), va="baseline", zorder=0.6)

    for g in root.iter(q("g")):
        if g.get("class") != "edge":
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
        ax.plot([x for x, _ in pts], [y for _, y in pts], color=color, lw=1.15,
                linestyle=ls, solid_capstyle="round", zorder=2)
        marker = p.get("marker-end", "") or ""
        if "tee-" in marker:
            style = "-["
        elif "arrow-" in marker:
            style = "-|>"
        else:
            style = None
        if style:
            ax.annotate("", xy=pts[-1], xytext=pts[-2],
                        arrowprops=dict(arrowstyle=style, color=color, lw=1.15, shrinkA=0, shrinkB=0,
                                        mutation_scale=11), zorder=2)
        t = g.find(q("text"))
        if t is not None and (t.text or "").strip():
            ax.text(float(t.get("x", 0)), float(t.get("y", 0)) - 3, t.text.strip(),
                    fontsize=7.4, color=color, ha="center", va="bottom", zorder=5,
                    bbox=dict(boxstyle="square,pad=0.12", fc="white", ec="none"))

    for label, g in find_nodes(root):
        rects = list(g.iter(q("rect")))
        if not rects:
            continue
        r = rects[0]
        x, y = float(r.get("x", 0)), float(r.get("y", 0))
        w, h = float(r.get("width", 10)), float(r.get("height", 10))
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=2",
                                    linewidth=0.9, edgecolor=r.get("stroke", "#D5DAE1"),
                                    facecolor=r.get("fill", "#FFFFFF"), zorder=3))
        for b in rects[1:]:
            ax.add_patch(plt.Rectangle((float(b.get("x", 0)), float(b.get("y", 0))),
                                       float(b.get("width", 3.4)), float(b.get("height", 1)),
                                       facecolor=b.get("fill", "#8A94A6"), edgecolor="none", zorder=3.5))
        for t in g.iter(q("text")):
            spans = [s.text or "" for s in t.iter(q("tspan"))] or [(t.text or "")]
            n = len(spans)
            for i, line in enumerate(spans):
                ax.text(x + w / 2.0 + 1.5, y + h / 2.0 + (i - (n - 1) / 2.0) * 17.7, line,
                        ha="center", va="center", fontsize=8.8, color="#1A1F26", zorder=4)

    for g in root.iter(q("g")):
        if g.get("id") != "layer-legend":
            continue
        for t in g.iter(q("text")):
            spans = [s.text or "" for s in t.iter(q("tspan"))] or [(t.text or "")]
            anchor = {"start": "left", "middle": "center", "end": "right"}.get(
                t.get("text-anchor", "start"), "left")
            fill = t.get("fill", "#475467")
            if fill.upper() == "#B4BBC6":
                continue  # 页脚编号不进入位图
            fs = 8.6 if fill == "#344054" else 7.0
            ax.text(float(t.get("x", 0)), float(t.get("y", 0)), "".join(spans),
                    fontsize=fs, color=fill, ha=anchor, va="baseline", zorder=4)
        for r in g.iter(q("rect")):
            ax.add_patch(plt.Rectangle((float(r.get("x", 0)), float(r.get("y", 0))),
                                       float(r.get("width", 10)), float(r.get("height", 10)),
                                       facecolor=r.get("fill", "#8A94A6"), edgecolor="none", zorder=3))
        for ln in g.iter(q("line")):
            dash = ln.get("stroke-dasharray")
            ls = (0, tuple(float(v) for v in dash.replace(",", " ").split())) if dash else "solid"
            ax.plot([float(ln.get("x1", 0)), float(ln.get("x2", 0))],
                    [float(ln.get("y1", 0)), float(ln.get("y2", 0))],
                    color=ln.get("stroke", "#E4E7EC"), lw=1.0, linestyle=ls, zorder=2)
        for pa in g.iter(q("path")):
            pts = parse_path(pa.get("d", ""))
            if len(pts) >= 2:
                ax.fill_between([], [], alpha=0)
                ax.add_patch(plt.Polygon(pts, closed=True, facecolor=pa.get("fill", "#1F6F43"),
                                         edgecolor="none", zorder=3))

    png = os.path.join(out_dir, "mechanism.png")
    pdf = os.path.join(out_dir, "mechanism.pdf")
    fig.savefig(png, dpi=dpi, facecolor="white")
    fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return os.path.exists(png) and os.path.getsize(png) > 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--svg", required=True)
    ap.add_argument("--ops", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    with open(args.ops, "r", encoding="utf-8") as fh:
        ops = json.load(fh)

    tree = ET.parse(args.svg)
    root = tree.getroot()
    width = float(root.get("width", "1000"))
    height = float(root.get("height", "600"))

    patches, failed = [], []
    for i, op in enumerate(ops, start=1):
        kind = op.get("op")
        target = op.get("target")
        applied = False
        detail = ""
        nodes = find_nodes(root)
        if kind == "rename":
            for label, g in nodes:
                if label == target:
                    detail = "%s → %s" % (label, op.get("value"))
                    applied = relabel(g, op.get("value", ""))
                    break
        elif kind == "recolor":
            ttype = op.get("target_type")
            for label, g in nodes:
                if (target and label == target) or (ttype and g.get("data-type") == ttype):
                    changed = recolor(g, op.get("fill"), op.get("stroke"))
                    if changed:
                        detail = "%s: %s" % (label, ", ".join(changed))
                        applied = True
                        if target:
                            break
        elif kind == "move":
            for label, g in nodes:
                if label == target:
                    dx, dy = shift(g, float(op.get("dx", 0)), float(op.get("dy", 0)))
                    detail = "%s: dx=%s, dy=%s" % (label, dx, dy)
                    applied = True
                    break
        elif kind == "note":
            add_note(root, op.get("value", ""), width, height)
            detail = op.get("value", "")
            applied = True
        else:
            detail = "未知操作：%s" % kind

        record = {"seq": i, "op": kind, "target": target or op.get("target_type"),
                  "detail": detail, "source": op.get("source", "manual-edit"),
                  "reason": op.get("reason", ""), "applied": applied,
                  "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
        patches.append(record)
        if not applied:
            failed.append(record)

    svg_out = os.path.join(args.out, "mechanism.svg")
    tree.write(svg_out, encoding="utf-8", xml_declaration=True)

    # 重新导出，保证编辑后 PNG/PDF 与源文件同步
    try:
        ok = render_from_svg(root, args.out, width, height, 300)
        backend, notes = "vector-redraw", ["按 SVG 实际几何重绘，编辑结果与源文件一致"]
    except Exception as exc:
        ok, backend, notes = False, "none", ["重绘失败：%s" % exc]

    with open(os.path.join(args.out, "patch.jsonl"), "w", encoding="utf-8") as fh:
        for r in patches:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    summary = {
        "svg": "mechanism.svg",
        "exports": {"png": "mechanism.png" if os.path.exists(os.path.join(args.out, "mechanism.png")) else None,
                    "pdf": "mechanism.pdf" if os.path.exists(os.path.join(args.out, "mechanism.pdf")) else None},
        "patch_log": "patch.jsonl",
        "ops_total": len(patches),
        "ops_applied": len(patches) - len(failed),
        "failed": failed,
        "export_backend": backend,
        "export_ok": ok,
        "notes": notes,
    }
    with open(os.path.join(args.out, "edit_result.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: summary[k] for k in ("ops_total", "ops_applied", "export_backend", "export_ok")}, ensure_ascii=False))
    if failed:
        sys.exit(2)


if __name__ == "__main__":
    main()

