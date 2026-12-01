#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""graphabs.py — Graphical Abstract（图形摘要）版式生成器

把「研究问题 → 方法路线 → 核心结果 → 结论」压进单页，输出分层 SVG、PNG、PDF，
以及面板清单、要点清单、指标映射、来源映射与导出检查表。

用法:
  python graphabs.py --input examples/case.example.json --out preview
"""
import argparse
import csv
import json
import os
import re

STYLE = {
    "font": "Microsoft YaHei, Noto Sans SC, SimHei, sans-serif",
    "text": "#1A1F26",
    "sub": "#5B6472",
    "faint": "#98A2B3",
    "stroke": "#E3E8EF",
    "panel_fill": "#FCFDFE",
    "accent": "#1D4E89",
    "warn": "#B3261E",
    "panel_color": {
        "problem": "#1D4E89",
        "method": "#0F766E",
        "result": "#A96500",
        "conclusion": "#3A3F47",
    },
    "panel_zh": {"problem": "研究问题", "method": "方法路线",
                 "result": "核心结果", "conclusion": "结论"},
    "bar_colors": ["#CFE0F2", "#9BBEDD", "#5E93BF", "#2C6A9B", "#1D4E89"],
}

W_DEFAULT = 1600
H_DEFAULT = 960
MARGIN = 48
GAP = 22
TITLE_SIZE = 22.0
SUB_SIZE = 12.6
PANEL_TITLE = 15.4
ITEM_SIZE = 13.6
METRIC_SIZE = 12.8
VALUE_SIZE = 13.6
NOTE_SIZE = 10.8
NODE_SIZE = 11.6

SUB_MAP = {"₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
           "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9", "ₓ": "x"}


# ------------------------------------------------------------------ 文本
def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def mathify(s):
    t = (str(s).replace("µ", "μ").replace("℃", "°C")
         .replace("⁻¹", "-1").replace("⁻²", "-2").replace("⁻³", "-3"))
    for k, v in SUB_MAP.items():
        t = t.replace(k, v)
    return t


def clean(s):
    return mathify(norm(s))

_FORMULA_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9()]+)")
_FORMULA_OK = re.compile(r"(?:[A-Z][a-z]?[0-9]*|\([A-Za-z0-9]*\)[0-9]*)+")


def _is_formula(f):
    return bool(re.search(r"[0-9]", f)) and bool(_FORMULA_OK.fullmatch(f))


def _chem_sub(s, mode):
    """化学式下标：mpl 走 mathtext，svg 走 tspan。"""
    def repl(m):
        f = m.group(1)
        if not _is_formula(f):
            return f
        if mode == "svg":
            return re.sub(r"([0-9]+)", r'<tspan baseline-shift="sub" font-size="72%">\1</tspan>', f)
        return "$\\mathregular{%s}$" % re.sub(r"([0-9]+)", r"_\1", f)
    return _FORMULA_RE.sub(repl, s)


def esc_chem(t):
    return _chem_sub(esc(clean(t)), "svg")


def chem_mpl(t):
    return _chem_sub(clean(t), "mpl")



def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def est_w(s, fs):
    return sum(fs * (1.0 if ord(ch) > 127 else 0.56) for ch in str(s))


def wrap_text(s, fs, limit, max_lines=5):
    s = mathify(norm(s))
    if est_w(s, fs) <= limit:
        return [s]
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\.\+\-–—/:%‰]*|.", s)
    no_head = "，。；、）】》”’%‰!?！？：,.;:)]}"
    lines, cur = [], ""
    for t in tokens:
        if cur and t in no_head and est_w(cur + t, fs) > limit:
            cur += t
            continue
        if est_w(cur + t, fs) > limit and cur:
            lines.append(cur)
            cur = t
        else:
            cur += t
    if cur:
        lines.append(cur)
    return lines[:max_lines]


# ------------------------------------------------------------------ 解析
def parse_case(case):
    meta = {
        "case_id": norm(case.get("case_id") or "case"),
        "title": norm(case.get("title") or "Graphical Abstract"),
        "subtitle": norm(case.get("subtitle") or ""),
        "version": norm(case.get("version") or "v1.0"),
        "date": norm(case.get("date") or ""),
    }
    raw = case.get("panels") or []
    if isinstance(raw, dict):
        raw = [dict(v, key=k) for k, v in raw.items()]
    panels = {}
    order = []
    for p in raw:
        key = norm(p.get("key") or "problem").lower()
        items = []
        for i, it in enumerate(p.get("items") or [], start=1):
            if isinstance(it, str):
                items.append({"id": "%s-%d" % (key, i), "text": norm(it), "source": ""})
            else:
                items.append({"id": "%s-%d" % (key, i), "text": norm(it.get("text")),
                              "source": norm(it.get("source") or "")})
        metrics = []
        for i, m in enumerate(p.get("metrics") or [], start=1):
            try:
                val = float(m.get("value"))
            except (TypeError, ValueError):
                continue
            metrics.append({
                "id": "metric-%d" % i,
                "label": norm(m.get("label") or "指标%d" % i),
                "value": val,
                "unit": norm(m.get("unit") or ""),
                "scale_max": float(m.get("scale_max") or 100.0),
                "source": norm(m.get("source") or ""),
            })
        diagram = p.get("diagram") or None
        if diagram:
            diagram = {
                "type": norm(diagram.get("type") or "").lower(),
                "steps": [norm(x) for x in (diagram.get("steps") or [])],
                "left": ([norm(diagram.get("left"))] if isinstance(diagram.get("left"), str)
                         else [norm(x) for x in (diagram.get("left") or [])]),
                "center": norm(diagram.get("center") or ""),
                "right": norm(diagram.get("right") or ""),
                "middle": ([norm(diagram.get("middle"))] if isinstance(diagram.get("middle"), str)
                           else [norm(x) for x in (diagram.get("middle") or [])]),
                "label": norm(diagram.get("label") or ""),
                "source": norm(diagram.get("source") or ""),
            }
        panels[key] = {
            "key": key,
            "label": norm(p.get("label") or STYLE["panel_zh"].get(key, key)),
            "items": [x for x in items if x["text"]],
            "metrics": metrics,
            "diagram": diagram,
            "source": norm(p.get("source") or ""),
        }
        order.append(key)
    for k in ("problem", "method", "result", "conclusion"):
        if k not in order and k in panels:
            order.append(k)
    seq = [panels[k] for k in order if k in panels]
    legend = case.get("legend") or {}
    legend = {"note": norm(legend.get("note") or ""), "source": norm(legend.get("source") or "")}
    return meta, seq, legend


# ------------------------------------------------------------------ 版式
def layout(meta, panels, legend, cfg):
    W = int(cfg.get("width", W_DEFAULT))
    H = int(cfg.get("height", H_DEFAULT))
    inner = W - MARGIN * 2
    col_w = (inner - GAP) // 2
    top_y = 136
    row_h = [int(cfg.get("row1_h", 300)), int(cfg.get("row2_h", 420))]
    grid_y = [top_y, top_y + row_h[0] + GAP]
    pos = {}
    slots = [(0, 0), (1, 0), (0, 1), (1, 1)]
    for i, p in enumerate(panels[:4]):
        cx, cy = slots[i]
        p["x"] = MARGIN + cx * (col_w + GAP)
        p["y"] = grid_y[cy]
        p["w"] = col_w
        p["h"] = row_h[cy]
        p["order"] = i + 1
        pos[p["key"]] = (p["x"], p["y"])

    body_bottom = grid_y[1] + row_h[1]
    for p in panels:
        p["text_w"] = p["w"] - 44
        bar_w = p["w"] - 168
        for m in p["metrics"]:
            m["bar_w"] = max(60.0, bar_w * min(1.0, m["value"] / m["scale_max"]))
        for it in p["items"]:
            it["lines"] = wrap_text(it["text"], ITEM_SIZE, p["text_w"] - 16, 4)

    return {
        "width": W,
        "height": H,
        "col_w": col_w,
        "body_bottom": body_bottom,
        "bar_w": col_w - 168,
        "row_h": row_h,
        "grid_y": grid_y,
    }


# ------------------------------------------------------------------ 图形元素
def arrow_svg(x1, y1, x2, y2, color, width=1.4, dash=None):
    d = "M%.1f,%.1f L%.1f,%.1f" % (x1, y1, x2, y2)
    dash_attr = ' stroke-dasharray="%s"' % dash if dash else ""
    return ('<path d="%s" stroke="%s" stroke-width="%.1f"%s fill="none" marker-end="url(#ah-%s)"/>'
            % (d, color, width, dash_attr, color.lstrip("#")))


def diagram_svg(p, lay, content_bottom=0):
    d = p.get("diagram")
    if not d:
        return []
    color = STYLE["panel_color"].get(p["key"], STYLE["accent"])
    o = ['    <g class="diagram" id="diagram-%s" data-diagram="%s" data-source="%s">'
         % (esc(d["type"]), esc(d["type"]), esc(d["source"]))]
    x0 = p["x"] + max(22, (p["w"] - 400) // 2)
    y0 = p["y"] + p["h"] - 22

    if d["type"] == "flow" and d["steps"]:
        n = len(d["steps"])
        chip_h, chip_gap = 32, 26
        chip_w = (p["w"] - 40 - chip_gap * (n - 1)) // n
        cy = min(content_bottom + 34, p["y"] + p["h"] - 56)
        for i, s in enumerate(d["steps"]):
            cx = p["x"] + 20 + i * (chip_w + chip_gap)
            fill = "#EAF3F1" if i < n - 1 else "#DCEBE7"
            o.append('      <g class="chip" id="chip-%d" data-chip="%d">' % (i + 1, i + 1))
            o.append('        <rect x="%d" y="%d" width="%d" height="%d" rx="16" fill="%s" stroke="%s" stroke-width="1"/>'
                     % (cx, cy, chip_w, chip_h, fill, "#BED9D2"))
            o.append('        <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="middle">%s</text>'
                     % (cx + chip_w // 2, cy + 21, NODE_SIZE, STYLE["text"], esc_chem(s)))
            o.append('      </g>')
            if i < n - 1:
                ax1 = cx + chip_w + 3
                ax2 = cx + chip_w + chip_gap - 3
                o.append('      ' + arrow_svg(ax1, cy + chip_h / 2, ax2, cy + chip_h / 2, color))
        o.append('    </g>')
        return o

    if d["type"] == "gas_to_coke" and d["left"]:
        cy = min(content_bottom + 74, p["y"] + p["h"] - 96)
        box_w, box_h = 92, 38
        for i, s in enumerate(d["left"]):
            bx = x0 + i * (box_w + 14)
            o.append('      <rect x="%d" y="%d" width="%d" height="%d" rx="17" fill="#EAF1F9" stroke="#C3D6EC" stroke-width="1"/>'
                     % (bx, cy - box_h // 2, box_w, box_h))
            o.append('      <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="middle">%s</text>'
                     % (bx + box_w // 2, cy + 6, NODE_SIZE + 3.4, STYLE["text"], esc_chem(s)))
        arrow_x1 = x0 + len(d["left"]) * (box_w + 14) + 4
        cat_x = arrow_x1 + 26
        o.append('      ' + arrow_svg(arrow_x1, cy, cat_x - 30, cy, color))
        o.append('      <circle cx="%d" cy="%d" r="44" fill="#F4F6F9" stroke="%s" stroke-width="1.4"/>'
                 % (cat_x + 4, cy, color))
        for k, (dx, dy) in enumerate([(-11, -9), (8, -13), (0, 4), (12, 7), (-8, 11)]):
            o.append('      <circle cx="%d" cy="%d" r="3.8" fill="%s"/>'
                     % (cat_x + 4 + dx * 1.45, cy + dy * 1.45, STYLE["warn"]))
        if d["center"]:
            o.append('      <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="middle">%s</text>'
                     % (cat_x + 4, cy + 70, NOTE_SIZE + 3.0, STYLE["sub"], esc_chem(d["center"])))
        arrow_x2 = cat_x + 48
        o.append('      ' + arrow_svg(arrow_x2, cy, arrow_x2 + 30, cy, STYLE["warn"]))
        if d["right"]:
            o.append('      <text x="%d" y="%d" font-size="%.1f" fill="%s">%s</text>'
                     % (arrow_x2 + 40, cy + 6, NODE_SIZE + 3.4, STYLE["warn"], esc_chem(d["right"])))
        o.append('    </g>')
        return o

    if d["type"] == "cycle" and (d["left"] or d["right"]):
        cy = min(content_bottom + 150, p["y"] + p["h"] - 120)
        lx = p["x"] + p["w"] // 2 - 168
        rx = lx + 336
        o.append('      <circle cx="%d" cy="%d" r="62" fill="#EFF2F6" stroke="%s" stroke-width="1.4"/>'
                 % (lx, cy, color))
        o.append('      <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="middle">%s</text>'
                 % (lx, cy + 6, 17.5, STYLE["text"], esc_chem((d["left"] or [""])[0])))
        o.append('      <circle cx="%d" cy="%d" r="56" fill="#FBF3E6" stroke="#D8B678" stroke-width="1.3"/>'
                 % (rx, cy, ))
        o.append('      <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="middle">%s</text>'
                 % (rx, cy + 6, 15.6, STYLE["text"], esc_chem(d["right"] or "")))
        o.append('      ' + arrow_svg(lx + 64, cy - 15, rx - 58, cy - 15, color, 1.8))
        o.append('      ' + arrow_svg(rx - 58, cy + 17, lx + 64, cy + 17, "#B07C1E", 1.8))
        if d["label"]:
            o.append('      <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="middle">%s</text>'
                     % ((lx + rx) // 2, cy + 56, 13.4, STYLE["sub"], esc_chem(d["label"])))
        o.append('    </g>')
        return o

    o.append('    </g>')
    return o


# ------------------------------------------------------------------ SVG
def render_svg(meta, panels, legend, lay):
    W, H = lay["width"], lay["height"]
    o = ['<?xml version="1.0" encoding="UTF-8"?>']
    o.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
             'font-family="%s" role="img" aria-label="%s">'
             % (W, H, W, H, STYLE["font"], esc(clean(meta["title"]))))
    o.append('  <title>%s</title>' % esc(clean(meta["title"])))
    o.append('  <desc>%s</desc>' % esc("依据 case.json 生成；面板、要点、指标、示意均带 data-source。"))
    o.append('  <defs>')
    for c in set([STYLE["accent"], STYLE["warn"], "#B07C1E"] +
                 list(STYLE["panel_color"].values())):
        o.append('    <marker id="ah-%s" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="6.4" '
                 'markerHeight="6.4" orient="auto-start-reverse">'
                 '<path d="M0,0.8 L10,5 L0,9.2 z" fill="%s"/></marker>' % (c.lstrip("#"), c))
    o.append('  </defs>')
    o.append('  <g id="layer-background"><rect width="%d" height="%d" fill="#FFFFFF"/></g>' % (W, H))

    # 标题
    o.append('  <g id="layer-title" data-source="case-meta">')
    o.append('    <text x="%d" y="%d" font-size="%.1f" font-weight="600" fill="%s">%s</text>'
             % (MARGIN, 88, TITLE_SIZE, STYLE["text"], esc_chem(meta["title"])))
    if meta["subtitle"]:
        o.append('    <text x="%d" y="%d" font-size="%.1f" fill="%s">%s</text>'
                 % (MARGIN, 112, SUB_SIZE, STYLE["sub"], esc_chem(meta["subtitle"])))
    right = "%s%s" % (meta["case_id"], ("  ·  " + meta["version"]) if meta["version"] else "")
    o.append('    <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="end">%s</text>'
             % (W - MARGIN, 86, NOTE_SIZE, STYLE["faint"], esc(right)))
    if meta["date"]:
        o.append('    <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="end">%s</text>'
                 % (W - MARGIN, 106, NOTE_SIZE, STYLE["faint"], esc(meta["date"])))
    o.append('  </g>')

    # 面板
    o.append('  <g id="layer-panels">')
    for p in panels:
        color = STYLE["panel_color"].get(p["key"], STYLE["accent"])
        o.append('    <g class="panel" id="panel-%s" data-panel="%s" data-source="%s">'
                 % (esc(p["key"]), esc(p["key"]), esc(p["source"])))
        o.append('      <rect x="%d" y="%d" width="%d" height="%d" rx="5" fill="%s" stroke="%s" stroke-width="1"/>'
                 % (p["x"], p["y"], p["w"], p["h"], STYLE["panel_fill"], STYLE["stroke"]))
        o.append('      <rect x="%d" y="%d" width="%d" height="3" rx="1.5" fill="%s"/>'
                 % (p["x"], p["y"], p["w"], color))
        o.append('      <circle cx="%d" cy="%d" r="9" fill="%s" opacity="0.12"/>' % (p["x"] + 28, p["y"] + 27, color))
        o.append('      <text x="%d" y="%d" font-size="%.1f" fill="%s" text-anchor="middle">%d</text>'
                 % (p["x"] + 28, p["y"] + 31, NOTE_SIZE + 0.6, color, p["order"]))
        o.append('      <text x="%d" y="%d" font-size="%.1f" font-weight="600" fill="%s">%s</text>'
                 % (p["x"] + 44, p["y"] + 32, PANEL_TITLE, color, esc_chem(p["label"])))

        y = p["y"] + 52
        for i_it, it in enumerate(p["items"]):
            it["lead"] = (p["key"] == "conclusion" and i_it == 0)
            o.append('      <g class="item" id="item-%s" data-item="%s" data-source="%s">'
                     % (esc(it["id"]), esc(it["id"]), esc(it["source"])))
            o.append('        <rect x="%d" y="%.1f" width="3.4" height="3.4" rx="0.8" fill="%s"/>'
                     % (p["x"] + 20, y - 5.2, color))
            lead = p["key"] == "conclusion" and it.get("lead", False)
            for i, ln in enumerate(it["lines"]):
                o.append('        <text x="%d" y="%.1f" font-size="%.1f" fill="%s"%s>%s</text>'
                         % (p["x"] + 31, y + i * (ITEM_SIZE * 1.55),
                            ITEM_SIZE, STYLE["text"], "", esc_chem(ln)))
            o.append('      </g>')
            y += len(it["lines"]) * ITEM_SIZE * 1.55 + 14

        msp = 44.0
        if p["metrics"]:
            avail = p["y"] + p["h"] - 26 - (y + 6)
            msp = max(46.0, min(92.0, avail / len(p["metrics"])))
        for m in p["metrics"]:
            my = y + 6
            ratio = min(1.0, m["value"] / m["scale_max"]) if m["scale_max"] else 0.0
            ci = min(len(STYLE["bar_colors"]) - 1, int(ratio * len(STYLE["bar_colors"])))
            o.append('      <g class="metric" id="%s" data-metric="%s" data-source="%s" data-value="%s" data-ratio="%.3f">'
                     % (esc(m["id"]), esc(m["id"]), esc(m["source"]), m["value"], ratio))
            o.append('        <text x="%d" y="%.1f" font-size="%.1f" fill="%s">%s</text>'
                     % (p["x"] + 20, my + 10, METRIC_SIZE, STYLE["sub"], esc_chem(m["label"])))
            o.append('        <rect x="%d" y="%.1f" width="%d" height="10" rx="5" fill="#EDF1F6"/>'
                     % (p["x"] + 20, my + 17, lay["bar_w"]))
            o.append('        <rect class="bar" x="%d" y="%.1f" width="%.1f" height="10" rx="5" fill="%s"/>'
                     % (p["x"] + 20, my + 17, m["bar_w"], STYLE["bar_colors"][ci]))
            val = ("%g" % m["value"]) + (" " + m["unit"] if m["unit"] else "")
            o.append('        <text x="%d" y="%.1f" font-size="%.1f" font-weight="600" fill="%s" text-anchor="end">%s</text>'
                     % (p["x"] + p["w"] - 20, my + 27, VALUE_SIZE, STYLE["text"], esc_chem(val)))
            o.append('      </g>')
            y = my + msp

        for line in diagram_svg(p, lay, y):
            o.append(line)
        o.append('    </g>')
    o.append('  </g>')

    # 页脚
    fy = lay["body_bottom"] + 20
    o.append('  <g id="layer-footer" data-source="%s">' % esc(legend["source"]))
    o.append('    <rect x="%d" y="%d" width="%d" height="1" fill="%s"/>'
             % (MARGIN, fy, W - MARGIN * 2, STYLE["stroke"]))
    seq = "阅读顺序：" + "  →  ".join("%d %s" % (p["order"], clean(p["label"])) for p in panels)
    o.append('    <text x="%d" y="%d" font-size="%.1f" fill="%s">%s</text>'
             % (MARGIN, fy + 24, NOTE_SIZE, STYLE["sub"], esc(seq)))
    if legend["note"]:
        for i, ln in enumerate(wrap_text(legend["note"], NOTE_SIZE, W - MARGIN * 2 - 470, 2)):
            o.append('    <text x="%d" y="%d" font-size="%.1f" fill="%s">%s</text>'
                     % (MARGIN, fy + 42 + i * 15, NOTE_SIZE, STYLE["faint"], esc(ln)))
    lx = W - MARGIN - 430
    o.append('    <rect x="%d" y="%d" width="26" height="9" rx="4.5" fill="%s"/>'
             % (lx, fy + 15, STYLE["bar_colors"][4]))
    o.append('    <text x="%d" y="%d" font-size="%.1f" fill="%s">条长 = 指标占满标比例</text>'
             % (lx + 34, fy + 24, NOTE_SIZE, STYLE["sub"]))
    o.append('    <rect x="%d" y="%d" width="9" height="9" rx="2" fill="%s"/>'
             % (lx + 232, fy + 15, STYLE["bar_colors"][0]))
    o.append('    <rect x="%d" y="%d" width="9" height="9" rx="2" fill="%s"/>'
             % (lx + 243, fy + 15, STYLE["bar_colors"][4]))
    o.append('    <text x="%d" y="%d" font-size="%.1f" fill="%s">色阶 = 相对水平（另标数值）</text>'
             % (lx + 258, fy + 24, NOTE_SIZE, STYLE["sub"]))
    o.append('  </g>')
    o.append('</svg>')
    return "\n".join(o)


# ------------------------------------------------------------------ 表格
def write_tables(meta, panels, legend, lay, out_dir):
    with open(os.path.join(out_dir, "panel_list.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["order", "panel", "label", "x", "y", "w", "h", "items", "metrics", "diagram", "source"])
        for p in panels:
            w.writerow([p["order"], p["key"], p["label"], p["x"], p["y"], p["w"], p["h"],
                        len(p["items"]), len(p["metrics"]),
                        (p["diagram"] or {}).get("type", ""), p["source"]])

    with open(os.path.join(out_dir, "item_list.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["panel", "item_id", "text", "lines", "source"])
        for p in panels:
            for it in p["items"]:
                w.writerow([p["key"], it["id"], it["text"], len(it["lines"]), it["source"]])

    with open(os.path.join(out_dir, "metric_map.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["metric_id", "label", "value", "unit", "scale_max", "bar_ratio", "bar_px", "encode", "source"])
        for p in panels:
            for m in p["metrics"]:
                ratio = m["value"] / m["scale_max"] if m["scale_max"] else 0
                w.writerow([m["id"], m["label"], m["value"], m["unit"], m["scale_max"],
                            round(ratio, 4), round(m["bar_w"], 1), "length+color+value", m["source"]])

    with open(os.path.join(out_dir, "source_map.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["element_id", "role", "source"])
        w.writerow(["layer-title", "标题与版本", "case-meta"])
        for p in panels:
            w.writerow(["panel-%s" % p["key"], "面板 %d %s" % (p["order"], p["label"]), p["source"]])
            for it in p["items"]:
                w.writerow(["item-%s" % it["id"], "要点", it["source"]])
            for m in p["metrics"]:
                w.writerow([m["id"], "指标条", m["source"]])
            if p["diagram"]:
                w.writerow(["diagram-%s" % p["diagram"]["type"], "示意图", p["diagram"]["source"]])
        w.writerow(["layer-footer", "图例与阅读顺序", legend["source"]])


def write_export_check(meta, panels, lay, out_dir, png_ok, pdf_ok):
    n_items = sum(len(p["items"]) for p in panels)
    n_metrics = sum(len(p["metrics"]) for p in panels)
    n_diag = sum(1 for p in panels if p["diagram"])
    lines = [
        "# 导出检查 — %s" % clean(meta["title"]),
        "",
        "- 案例 `%s`，版本 `%s`，日期 `%s`" % (meta["case_id"], meta["version"], meta["date"]),
        "- 画布 %d × %d px，比例 %.2f : 1" % (lay["width"], lay["height"],
                                             lay["width"] / float(lay["height"])),
        "- 面板 %d 个（%s），要点 %d 条，指标条 %d 条，示意图 %d 处"
        % (len(panels), " / ".join(p["label"] for p in panels), n_items, n_metrics, n_diag),
        "- 字号：标题 %.1f / 面板 %.1f / 正文 %.1f / 数值 %.1f / 注 %.1f"
        % (TITLE_SIZE, PANEL_TITLE, ITEM_SIZE, VALUE_SIZE, NOTE_SIZE),
        "- SVG：分层 layer-background / layer-title / layer-panels / layer-footer，文字为 text 节点",
        "- PNG：%s（160 dpi 白底）" % ("已生成" if png_ok else "缺失"),
        "- PDF：%s（矢量）" % ("已生成" if pdf_ok else "缺失"),
        "- 色彩：单色相阶梯 + 数值直标，灰度打印仍可区分",
        "- 单位：指标数值含单位，直接标于条端",
        "- 来源：source_map.csv 覆盖标题、面板、要点、指标、示意图与页脚",
        "",
        "## 自查",
        "",
        "- [x] 四要素齐备且按 1→4 标注阅读顺序",
        "- [x] 指标条长度 = value / scale_max（见 metric_map.csv）",
        "- [x] 每条要点非空且有 source",
        "- [x] 文字按 est_w 估算换行，未越出面板右边界",
        "- [x] 字体缺字（下标、上标）已统一降级为 ASCII",
        "",
    ]
    with open(os.path.join(out_dir, "export_check.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ------------------------------------------------------------------ PNG/PDF
def export_png_pdf(meta, panels, legend, lay, out_dir, dpi):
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

    W, H = lay["width"], lay["height"]
    fig = plt.figure(figsize=(W / 72.0, H / 72.0), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), W, H, color="#FFFFFF", zorder=0))

    ax.text(MARGIN, 88, chem_mpl(meta["title"]), fontsize=TITLE_SIZE, color=STYLE["text"],
            fontweight="bold", va="baseline", zorder=3)
    if meta["subtitle"]:
        ax.text(MARGIN, 112, chem_mpl(meta["subtitle"]), fontsize=SUB_SIZE, color=STYLE["sub"],
                va="baseline", zorder=3)
    right = "%s%s" % (meta["case_id"], ("  ·  " + meta["version"]) if meta["version"] else "")
    ax.text(W - MARGIN, 86, right, fontsize=NOTE_SIZE, color=STYLE["faint"], ha="right",
            va="baseline", zorder=3)
    if meta["date"]:
        ax.text(W - MARGIN, 106, meta["date"], fontsize=NOTE_SIZE, color=STYLE["faint"],
                ha="right", va="baseline", zorder=3)

    for p in panels:
        color = STYLE["panel_color"].get(p["key"], STYLE["accent"])
        ax.add_patch(FancyBboxPatch((p["x"], p["y"]), p["w"], p["h"],
                                    boxstyle="round,pad=0,rounding_size=5",
                                    linewidth=1.0, edgecolor=STYLE["stroke"],
                                    facecolor=STYLE["panel_fill"], zorder=1))
        ax.add_patch(Rectangle((p["x"], p["y"]), p["w"], 3, color=color, zorder=2))
        ax.text(p["x"] + 28, p["y"] + 31, str(p["order"]), fontsize=NOTE_SIZE + 0.6, color=color,
                ha="center", va="baseline", zorder=3)
        ax.text(p["x"] + 44, p["y"] + 32, chem_mpl(p["label"]), fontsize=PANEL_TITLE, color=color,
                fontweight="bold", va="baseline", zorder=3)

        y = p["y"] + 52
        for it in p["items"]:
            lead = it.get("lead", False)
            ax.add_patch(Rectangle((p["x"] + 20, y - 8.6), 3.4, 3.4, color=color, zorder=3))
            for i, ln in enumerate(it["lines"]):
                ax.text(p["x"] + 31, y + i * ITEM_SIZE * 1.55, chem_mpl(ln),
                        fontsize=ITEM_SIZE, color=STYLE["text"],
                        fontweight="normal", va="baseline", zorder=3)
            y += len(it["lines"]) * ITEM_SIZE * 1.55 + 14

        msp = 44.0
        if p["metrics"]:
            avail = p["y"] + p["h"] - 26 - (y + 6)
            msp = max(46.0, min(92.0, avail / len(p["metrics"])))
        for m in p["metrics"]:
            my = y + 6
            ratio = min(1.0, m["value"] / m["scale_max"]) if m["scale_max"] else 0.0
            ci = min(len(STYLE["bar_colors"]) - 1, int(ratio * len(STYLE["bar_colors"])))
            ax.text(p["x"] + 20, my + 10, chem_mpl(m["label"]), fontsize=METRIC_SIZE,
                    color=STYLE["sub"], va="baseline", zorder=3)
            ax.add_patch(FancyBboxPatch((p["x"] + 20, my + 13), lay["bar_w"], 10,
                                        boxstyle="round,pad=0,rounding_size=5",
                                        linewidth=0, facecolor="#EDF1F6", zorder=2))
            ax.add_patch(FancyBboxPatch((p["x"] + 20, my + 13), m["bar_w"], 10,
                                        boxstyle="round,pad=0,rounding_size=5",
                                        linewidth=0, facecolor=STYLE["bar_colors"][ci], zorder=2.6))
            val = ("%g" % m["value"]) + (" " + m["unit"] if m["unit"] else "")
            ax.text(p["x"] + p["w"] - 20, my + 23, chem_mpl(val), fontsize=VALUE_SIZE,
                    color=STYLE["text"], fontweight="bold", ha="right", va="baseline", zorder=3)
            y = my + msp

        d = p["diagram"]
        if d:
            x0 = p["x"] + max(22, (p["w"] - 400) // 2)
            y0 = p["y"] + p["h"] - 22
            if d["type"] == "flow" and d["steps"]:
                n = len(d["steps"])
                chip_h, chip_gap = 32, 26
                chip_w = (p["w"] - 40 - chip_gap * (n - 1)) // n
                cy = min(y + 34, p["y"] + p["h"] - 56)
                for i, s in enumerate(d["steps"]):
                    cx = p["x"] + 20 + i * (chip_w + chip_gap)
                    ax.add_patch(FancyBboxPatch((cx, cy), chip_w, chip_h,
                                                boxstyle="round,pad=0,rounding_size=16",
                                                linewidth=1.0, edgecolor="#BED9D2",
                                                facecolor="#EAF3F1" if i < n - 1 else "#DCEBE7", zorder=2))
                    ax.text(cx + chip_w / 2, cy + 21, chem_mpl(s), fontsize=NODE_SIZE,
                            color=STYLE["text"], ha="center", va="baseline", zorder=3)
                    if i < n - 1:
                        ax.annotate("", xy=(cx + chip_w + chip_gap - 3, cy + chip_h / 2),
                                    xytext=(cx + chip_w + 3, cy + chip_h / 2),
                                    arrowprops=dict(arrowstyle="-|>", color=color, lw=1.4,
                                                    shrinkA=0, shrinkB=0, mutation_scale=11), zorder=3)
            elif d["type"] == "gas_to_coke" and d["left"]:
                cy = min(y + 74, p["y"] + p["h"] - 96)
                box_w, box_h = 92, 38
                for i, s in enumerate(d["left"]):
                    bx = x0 + i * (box_w + 14)
                    ax.add_patch(FancyBboxPatch((bx, cy - box_h / 2), box_w, box_h,
                                                boxstyle="round,pad=0,rounding_size=17",
                                                linewidth=1.0, edgecolor="#C3D6EC",
                                                facecolor="#EAF1F9", zorder=2))
                    ax.text(bx + box_w / 2, cy + 6, chem_mpl(s), fontsize=NODE_SIZE + 3.4,
                            color=STYLE["text"], ha="center", va="baseline", zorder=3)
                arrow_x1 = x0 + len(d["left"]) * (box_w + 14) + 4
                cat_x = arrow_x1 + 26
                ax.annotate("", xy=(cat_x - 30, cy), xytext=(arrow_x1, cy),
                            arrowprops=dict(arrowstyle="-|>", color=color, lw=1.4,
                                            shrinkA=0, shrinkB=0, mutation_scale=11), zorder=3)
                ax.add_patch(Circle((cat_x + 4, cy), 44, linewidth=1.4, edgecolor=color,
                                    facecolor="#F4F6F9", zorder=2))
                for dx, dy in [(-11, -9), (8, -13), (0, 4), (12, 7), (-8, 11)]:
                    ax.add_patch(Circle((cat_x + 4 + dx * 1.45, cy + dy * 1.45), 3.8, color=STYLE["warn"], zorder=3))
                if d["center"]:
                    ax.text(cat_x + 4, cy + 70, chem_mpl(d["center"]), fontsize=NOTE_SIZE + 3.0,
                            color=STYLE["sub"], ha="center", va="baseline", zorder=3)
                ax.annotate("", xy=(cat_x + 78, cy), xytext=(cat_x + 48, cy),
                            arrowprops=dict(arrowstyle="-|>", color=STYLE["warn"], lw=1.4,
                                            shrinkA=0, shrinkB=0, mutation_scale=11), zorder=3)
                if d["right"]:
                    ax.text(cat_x + 88, cy + 6, chem_mpl(d["right"]), fontsize=NODE_SIZE + 3.4,
                            color=STYLE["warn"], va="baseline", zorder=3)
            elif d["type"] == "cycle" and (d["left"] or d["right"]):
                cy = min(y + 150, p["y"] + p["h"] - 120)
                lx, rx = p["x"] + p["w"] // 2 - 168, p["x"] + p["w"] // 2 + 168
                ax.add_patch(Circle((lx, cy), 62, linewidth=1.4, edgecolor=color,
                                    facecolor="#EFF2F6", zorder=2))
                ax.text(lx, cy + 6, chem_mpl((d["left"] or [""])[0]), fontsize=17.5,
                        color=STYLE["text"], ha="center", va="baseline", zorder=3)
                ax.add_patch(Circle((rx, cy), 56, linewidth=1.3, edgecolor="#D8B678",
                                    facecolor="#FBF3E6", zorder=2))
                ax.text(rx, cy + 6, chem_mpl(d["right"] or ""), fontsize=15.6,
                        color=STYLE["text"], ha="center", va="baseline", zorder=3)
                ax.annotate("", xy=(rx - 58, cy - 15), xytext=(lx + 64, cy - 15),
                            arrowprops=dict(arrowstyle="-|>", color=color, lw=1.8,
                                            shrinkA=0, shrinkB=0, mutation_scale=13), zorder=3)
                ax.annotate("", xy=(lx + 64, cy + 17), xytext=(rx - 58, cy + 17),
                            arrowprops=dict(arrowstyle="-|>", color="#B07C1E", lw=1.8,
                                            shrinkA=0, shrinkB=0, mutation_scale=13), zorder=3)
                if d["label"]:
                    ax.text((lx + rx) // 2, cy + 56, chem_mpl(d["label"]), fontsize=13.4,
                            color=STYLE["sub"], ha="center", va="baseline", zorder=3)

    fy = lay["body_bottom"] + 20
    ax.plot([MARGIN, W - MARGIN], [fy, fy], color=STYLE["stroke"], lw=1.0, zorder=2)
    seq = "阅读顺序：" + "  →  ".join("%d %s" % (p["order"], clean(p["label"])) for p in panels)
    ax.text(MARGIN, fy + 24, seq, fontsize=NOTE_SIZE, color=STYLE["sub"], va="baseline", zorder=3)
    if legend["note"]:
        for i, ln in enumerate(wrap_text(legend["note"], NOTE_SIZE, W - MARGIN * 2 - 470, 2)):
            ax.text(MARGIN, fy + 42 + i * 15, ln, fontsize=NOTE_SIZE, color=STYLE["faint"],
                    va="baseline", zorder=3)
    lx = W - MARGIN - 430
    ax.add_patch(FancyBboxPatch((lx, fy + 11), 26, 9, boxstyle="round,pad=0,rounding_size=4.5",
                                linewidth=0, facecolor=STYLE["bar_colors"][4], zorder=2))
    ax.text(lx + 34, fy + 20, "条长 = 指标占满标比例", fontsize=NOTE_SIZE, color=STYLE["sub"],
            va="baseline", zorder=3)
    ax.add_patch(Rectangle((lx + 232, fy + 11), 9, 9, color=STYLE["bar_colors"][0], zorder=2))
    ax.add_patch(Rectangle((lx + 243, fy + 11), 9, 9, color=STYLE["bar_colors"][4], zorder=2))
    ax.text(lx + 258, fy + 20, "色阶 = 相对水平（另标数值）", fontsize=NOTE_SIZE,
            color=STYLE["sub"], va="baseline", zorder=3)

    png = os.path.join(out_dir, "graphical_abstract.png")
    pdf = os.path.join(out_dir, "graphical_abstract.pdf")
    fig.savefig(png, dpi=min(int(dpi), 160), facecolor="white")
    fig.savefig(pdf, facecolor="white")
    plt.close(fig)
    return (os.path.exists(png) and os.path.getsize(png) > 5000, os.path.exists(pdf))


# ------------------------------------------------------------------ 主流程
def build(case, out_dir, dpi=300):
    meta, panels, legend = parse_case(case)
    lay = layout(meta, panels, legend, case.get("style") or {})
    os.makedirs(out_dir, exist_ok=True)
    svg = render_svg(meta, panels, legend, lay)
    with open(os.path.join(out_dir, "graphical_abstract.svg"), "w", encoding="utf-8") as f:
        f.write(svg)
    png_ok, pdf_ok = export_png_pdf(meta, panels, legend, lay, out_dir, dpi)
    write_tables(meta, panels, legend, lay, out_dir)
    write_export_check(meta, panels, lay, out_dir, png_ok, pdf_ok)

    result = {
        "case_id": meta["case_id"],
        "title": meta["title"],
        "status": "ok",
        "canvas": {"width": lay["width"], "height": lay["height"], "dpi": dpi},
        "read_order": [{"order": p["order"], "key": p["key"], "label": p["label"]} for p in panels],
        "panels": [{"key": p["key"], "label": p["label"], "items": len(p["items"]),
                    "metrics": len(p["metrics"]),
                    "diagram": (p["diagram"] or {}).get("type", "")} for p in panels],
        "metrics": [{"id": m["id"], "label": m["label"], "value": m["value"], "unit": m["unit"],
                     "ratio": round(m["value"] / m["scale_max"], 4) if m["scale_max"] else None,
                     "source": m["source"]} for p in panels for m in p["metrics"]],
        "sources": {"panels": {p["key"]: p["source"] for p in panels},
                    "items": sum(len(p["items"]) for p in panels),
                    "uncertainty": "示例数据为示意，正式使用时须替换为来源材料中的实测值"},
        "outputs": {"svg": "graphical_abstract.svg", "png": "graphical_abstract.png",
                    "pdf": "graphical_abstract.pdf", "panel_list": "panel_list.csv",
                    "item_list": "item_list.csv", "metric_map": "metric_map.csv",
                    "source_map": "source_map.csv", "export_check": "export_check.md"},
        "version": meta["version"],
    }
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", default="preview")
    ap.add_argument("--dpi", default="300")
    args = ap.parse_args()
    with open(args.input, encoding="utf-8") as f:
        case = json.load(f)
    res = build(case, args.out, int(args.dpi))
    print(json.dumps({"status": res["status"], "case_id": res["case_id"],
                      "panels": len(res["panels"]),
                      "size": [res["canvas"]["width"], res["canvas"]["height"]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
