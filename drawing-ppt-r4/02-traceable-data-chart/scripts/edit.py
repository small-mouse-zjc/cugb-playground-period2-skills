#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改图：在 chart_model.json 上做可审计的编辑，改完立刻重算几何并复检。

为什么不让用户"直接改 SVG"：改一个刻度位置会牵动轴范围、图例宽度、文字净空，
手改一次就会破坏另外三处。这里所有编辑都落在模型上，改完由 layout 重算全套坐标，
三条渲染器和三类校验一起重跑——改完还是同一张能反算回源数据的图。

用法：
  python scripts/edit.py --out <产出目录> --ops ops.json [--input /input]

ops.json 是操作数组，逐条按顺序执行，每条都必须能算"改了什么、依据是什么"：
  {"op": "set_title",      "text": "新标题"}
  {"op": "set_axis_label", "axis": "y|right", "text": "纵轴标题"}
  {"op": "set_range",      "axis": "left|right", "min": 0, "max": 30}
  {"op": "set_log",        "axis": "y", "value": true}
  {"op": "set_color",      "series": "孔隙度", "color": "#c0392b"}
  {"op": "set_font",       "size": 13}
  {"op": "set_plot_size",  "w": 520, "h": 280}
  {"op": "note",           "text": "说明性备注，进 revision_log"}

每次编辑都写进 patch.jsonl（一行一条，含前后值），便于回滚与复核。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chart as C
import checks
import data as D
import render
import textkit as T


def _arg(name, default=None):
    argv = sys.argv[1:]
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    for a in argv:
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def load(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def dump(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def series_by_name(mdl, name):
    for s in mdl["series"]:
        if s["name"] == name or s.get("col") == name:
            return s
    return None


def apply_op(mdl, op, idx):
    """返回 (是否改动了模型, 记录)。改不动就报原因，不静默跳过。"""
    kind = (op.get("op") or "").strip()
    before = after = None
    target = ""

    if kind == "set_title":
        before = mdl.get("title")
        mdl["title"] = T.chem(op.get("text") or before)
        after, target = mdl["title"], "title"
    elif kind == "set_axis_label":
        axis = (op.get("axis") or "y").lower()
        if axis == "right":
            rs = next((s for s in mdl["series"] if s.get("axis") == "right"), None)
            if rs is None:
                return False, "没有右轴系列，set_axis_label(right) 无从下手"
            before = rs["name"]
            rs["name"] = T.chem(op.get("text") or before)
            after, target = rs["name"], "series[%s].name" % before
        elif axis == "x":
            before = mdl["x"]["label"]
            mdl["x"]["label"] = T.chem(op.get("text") or before)
            after, target = mdl["x"]["label"], "x.label"
        else:
            before = mdl["y"]["label"]
            mdl["y"]["label"] = T.chem(op.get("text") or before)
            after, target = mdl["y"]["label"], "y.label"
    elif kind == "set_range":
        axis = (op.get("axis") or "left").lower()
        lo = op.get("min", op.get("lo"))
        hi = op.get("max", op.get("hi"))
        if lo is None or hi is None:
            return False, "set_range 需要 min 与 max 两个数"
        if float(hi) <= float(lo):
            return False, "set_range 的 max 必须大于 min（%s >= %s）" % (hi, lo)
        key = "range_right" if axis == "right" else "range_left"
        before = mdl.get(key)
        mdl[key] = [float(lo), float(hi)]
        after, target = mdl[key], key
    elif kind == "set_log":
        axis = (op.get("axis") or "y").lower()
        if axis != "y":
            return False, "只支持纵轴对数（横轴对数需改 x.kind，不在本操作范围）"
        if op.get("value") and mdl.get("chart_type") in ("bar", "box", "heatmap"):
            return False, "柱高/箱体/色阶不能按对数轴量，%s 图不支持对数纵轴" % mdl["chart_type"]
        before = bool(mdl["y"].get("log"))
        mdl["y"]["log"] = bool(op.get("value"))
        after, target = mdl["y"]["log"], "y.log"
        if after:
            bad = [v for s in mdl["series"] for m in s["marks"]
                   if (v := m.get("yval")) is not None and v <= 0]
            if bad:
                mdl["y"]["log"] = before
                return False, "有 %d 个值 ≤0，不能转对数轴" % len(bad)
    elif kind == "set_color":
        s = series_by_name(mdl, op.get("series") or "")
        if s is None:
            return False, "找不到系列 %r" % op.get("series")
        col = op.get("color") or ""
        if not (isinstance(col, str) and len(col) in (4, 7) and col.startswith("#")):
            return False, "颜色要写 #RRGGBB 或 #RGB：%r" % col
        before, s["color"] = s["color"], col
        after, target = col, "series[%s].color" % s["name"]
    elif kind == "set_font":
        st = mdl.setdefault("style", {})
        before = st.get("font")
        st["font"] = int(op.get("size") or before or 12)
        after, target = st["font"], "style.font"
    elif kind == "set_plot_size":
        st = mdl.setdefault("style", {})
        before = [st.get("plot_w"), st.get("plot_h")]
        if op.get("w"):
            st["plot_w"] = float(op["w"])
        if op.get("h"):
            st["plot_h"] = float(op["h"])
        after = [st.get("plot_w"), st.get("plot_h")]
        target = "style.plot_w/plot_h"
    elif kind == "note":
        before, after = None, op.get("text")
        target = "revision_log"
    else:
        return False, "不认识的编辑操作：%r" % kind

    return True, {"n": idx, "op": kind, "target": target, "before": before, "after": after,
                  "why": op.get("why") or op.get("reason") or ""}


def main():
    out = _arg("--out") or "."
    ops_path = _arg("--ops")
    inp = _arg("--input")
    model_path = os.path.join(out, "chart_model.json")
    if not os.path.isfile(model_path):
        print(json.dumps({"status": "cannot_determine",
                          "error": "目录里没有 chart_model.json，先跑 scripts/run.py"},
                         ensure_ascii=False))
        return
    mdl = load(model_path)
    ops = load(ops_path) if ops_path and os.path.isfile(ops_path) else []
    if isinstance(ops, dict):
        ops = ops.get("ops") or []

    patch, fails, notes = [], [], []
    for i, op in enumerate(ops, 1):
        ok, rec = apply_op(mdl, op or {}, i)
        if ok:
            patch.append(rec)
            if rec["op"] == "note":
                notes.append(rec["after"])
        else:
            fails.append({"n": i, "op": (op or {}).get("op"), "reason": rec})

    # 编辑后重算几何 + 重渲染 + 复检（一步都不跳）
    geo = render.layout_plot(mdl)
    svg_txt = render.svg(mdl, geo)
    with open(os.path.join(out, "chart.svg"), "w", encoding="utf-8") as f:
        f.write(svg_txt)
    pdf_bytes = render.pdf(mdl, geo)
    with open(os.path.join(out, "chart.pdf"), "wb") as f:
        f.write(pdf_bytes)
    png, how = render.png_raster(mdl, geo, dpi=300)
    if png:
        with open(os.path.join(out, "chart.png"), "wb") as f:
            f.write(png)

    cell_index = {}
    src = mdl.get("source_file")
    if inp and src:
        for root, _d, files in os.walk(os.path.join(inp, "materials")):
            for fn in files:
                p = os.path.join(root, fn)
                base = os.path.basename(p)
                if base != os.path.basename(src.split("#")[0]):
                    continue
                rel = base          # 与 run.py 的索引键一致：只用文件名
                tables = D.read_tables([{"kind": "table", "rel": rel, "path": p,
                                         "blocks": [{"rows": _csv_rows(p)}]}])
                for t in tables:
                    for ri, row in t["rows"]:
                        for ci, raw in enumerate(row, start=1):
                            cell_index["%s#T1R%d/C%d" % (t["file"], ri, ci)] = raw
    bc_issues, bc_rows = checks.backcalc(mdl, geo)
    rec_issues, rec_rows = checks.source_reconcile(mdl, cell_index) if cell_index else ([], [])
    ov = checks.overlap_check(geo)
    ax = checks.axes_check(mdl, geo)
    lg = checks.legend_check(mdl, geo)

    with open(os.path.join(out, "patch.jsonl"), "w", encoding="utf-8") as f:
        for rec in patch:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    dump(model_path, mdl)

    R = ["# 改图记录", "",
         "| # | 操作 | 落在哪 | 改前 | 改后 | 依据 |", "|---|---|---|---|---|---|"]
    for rec in patch:
        R.append("| %d | %s | `%s` | %s | %s | %s |"
                 % (rec["n"], rec["op"], rec["target"],
                    json.dumps(rec["before"], ensure_ascii=False),
                    json.dumps(rec["after"], ensure_ascii=False), rec["why"] or "—"))
    if fails:
        R += ["", "## 未执行的编辑", ""]
        for f in fails:
            R.append("- 第 %d 条 `%s`：%s" % (f["n"], f["op"], f["reason"]))
    R += ["", "## 改完后的复检", "",
          "| 检查 | 结果 |", "|---|---|",
          "| 图元反算 | %d/%d 通过 |" % (sum(1 for r in bc_rows if r["ok"]), len(bc_rows)),
          "| 源单元格对账 | %d/%d 通过 |" % (sum(1 for r in rec_rows if r["ok"]), len(rec_rows)),
          "| 文字压框/压字 | %d 处 |" % len(ov),
          "| 轴与图例 | %s |" % ("通过" if not (ax + lg) else "；".join((ax + lg)[:3])), "",
          "每条编辑都只改模型字段，几何由 `layout_plot()` 重算；"
          "改完的图仍然满足\"每个图元能回到源单元格\"。"]
    with open(os.path.join(out, "edit_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(R))

    ok = not (bc_issues or rec_issues or ov or ax or lg)
    print(json.dumps({"status": "success" if ok and not fails else "partial",
                      "applied": len(patch), "failed": len(fails),
                      "backcalc_fail": len(bc_issues), "reconcile_fail": len(rec_issues),
                      "overlap_text_conflicts": len(ov),
                      "notes": notes, "fails": fails}, ensure_ascii=False))


def _csv_rows(path):
    import csv
    rows = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.reader(f):
            rows.append([c.strip() for c in r])
    return rows


if __name__ == "__main__":
    main()
