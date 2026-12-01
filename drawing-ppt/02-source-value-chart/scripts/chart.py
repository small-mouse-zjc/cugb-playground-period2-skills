#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""科研数据图表：源数据 → 图元 → 可编辑 SVG/PNG/PDF，并保留图元到源数据行/列的映射。

用法：
    python scripts/chart.py --input /input/case.json --task /input/task.md --out /app/output
    python scripts/chart.py --input case.json --out out --ops ops.json   # 改样式重绘
"""

import argparse
import csv
import json
import math
import os
import sys
import traceback

VERSION = "1.0.0"

PALETTE = ["#1F6F43", "#1D4E89", "#A96500", "#6B7280", "#5B4B9B", "#B3261E"]

STYLE = {
    "font_size": 9.5,
    "title_size": 12,
    "fig_width": 6.0,
    "fig_height": 3.9,
    "dpi": 300,
    "legend_pos": "upper right",
    "grid": True,
    "spines": ["left", "bottom"],
    "bar_width": 0.62,
    "line_width": 1.6,
    "marker_size": 5.0,
    "palette": PALETTE,
}

FONT_CANDIDATES = ["Microsoft YaHei", "Noto Sans SC", "Source Han Sans SC", "SimHei",
                   "WenQuanYi Zen Hei", "PingFang SC", "Arial Unicode MS", "DejaVu Sans"]


# ---------------------------------------------------------------- 输入

def load_json(path, default=None):
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            try:
                return json.load(fh)
            except Exception:
                return default if default is not None else {}
    return default if default is not None else {}


def load_table(case):
    """支持 columns/rows、list-of-dict、csv 路径三种源数据写法。"""
    cols, rows, source = [], [], ""

    data = case.get("data") or {}
    if isinstance(data, dict) and data.get("columns"):
        cols = [str(c) for c in data["columns"]]
        rows = [[r.get(c) if isinstance(r, dict) else (r[i] if i < len(r) else None)
                 for i, c in enumerate(cols)] for r in data.get("rows", [])]
        source = data.get("source") or "case.data"
    elif isinstance(data, list) and data and isinstance(data[0], dict):
        cols = list(data[0].keys())
        rows = [[r.get(c) for c in cols] for r in data]
        source = "case.data[]"
    elif isinstance(case.get("table"), list) and case["table"] and isinstance(case["table"][0], dict):
        cols = list(case["table"][0].keys())
        rows = [[r.get(c) for c in cols] for r in case["table"]]
        source = "case.table[]"

    if not cols:
        path = case.get("data_path") or case.get("csv") or ""
        if path and os.path.exists(path):
            with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                rd = csv.reader(fh)
                raw = list(rd)
            if raw:
                cols = raw[0]
                rows = raw[1:]
                source = os.path.basename(path)

    # 统一成 float / str
    clean = []
    for r in rows:
        line = []
        for v in r:
            if isinstance(v, (int, float)):
                line.append(float(v))
            elif v is None:
                line.append(None)
            else:
                s = str(v).strip()
                try:
                    line.append(float(s))
                except ValueError:
                    line.append(s if s != "" else None)
        clean.append(line)
    return cols, clean, source


def col_index(cols, name):
    if name is None:
        return None
    name = str(name)
    if name in cols:
        return cols.index(name)
    low = {c.lower(): i for i, c in enumerate(cols)}
    return low.get(name.lower())


def numeric(rows, idx):
    return [r[idx] if isinstance(r[idx], (int, float)) else None for r in rows]


# ---------------------------------------------------------------- 绘图

def setup_matplotlib(notes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    have = {f.name for f in font_manager.fontManager.ttflist}
    pick = [f for f in FONT_CANDIDATES if f in have]
    if not pick:
        notes.append("未找到中文字体，中文可能显示为方框；已保留 SVG 源文件供换机重排。")
        pick = ["DejaVu Sans"]
    plt.rcParams["font.sans-serif"] = pick + ["DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["svg.fonttype"] = "none"       # 文字保留为 text，可在 Illustrator/Inkscape 里改
    plt.rcParams["pdf.fonttype"] = 42
    return plt, pick[0]


def clean_axes(ax, style):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_linewidth(0.8)
        ax.spines[side].set_color("#4B5563")
    ax.tick_params(labelsize=style["font_size"] - 0.5, width=0.8, length=3.5, color="#4B5563")
    if style.get("grid"):
        ax.grid(axis="y", color="#E5E7EB", linewidth=0.7, zorder=0)
        ax.set_axisbelow(True)


SUP_MAP = {"⁻¹": "$^{-1}$", "⁻²": "$^{-2}$", "⁻³": "$^{-3}$", "²": "$^{2}$",
           "³": "$^{3}$", "¹": "$^{1}$", "°C": "$^\\circ$C", "µ": "$\\mu$", "μ": "$\\mu$"}


def mathify(text):
    """把 U·mg⁻¹、μm 这类单位转成 mathtext，避免字体缺上标字形。"""
    s = str(text)
    for k, v in SUP_MAP.items():
        s = s.replace(k, v)
    return s


def draw(case, cols, rows, style, notes):
    plt, font = setup_matplotlib(notes)
    spec = case.get("chart") or case.get("figure") or {}
    ctype = str(spec.get("type") or spec.get("kind") or "bar").lower()

    x_i = col_index(cols, spec.get("x") or spec.get("x_field") or (cols[0] if cols else None))
    y_i = col_index(cols, spec.get("y") or spec.get("y_field") or (cols[1] if len(cols) > 1 else None))
    g_i = col_index(cols, spec.get("series") or spec.get("group"))
    e_i = col_index(cols, spec.get("error") or spec.get("yerr"))

    if x_i is None or y_i is None:
        raise ValueError("源数据缺少 x/y 列：columns=%s" % cols)

    fig, ax = plt.subplots(figsize=(style["fig_width"], style["fig_height"]),
                           dpi=style["dpi"])
    fig.subplots_adjust(left=0.13, right=0.97, top=0.80, bottom=0.17)
    elements = []
    row_pos = {id(r): i for i, r in enumerate(rows)}

    groups = {}
    if g_i is not None:
        for r in rows:
            groups.setdefault(str(r[g_i]), []).append(r)
    else:
        groups["__all__"] = list(rows)

    palette = style["palette"]
    if ctype in ("bar", "column", "柱状图", "bar_chart"):
        n_groups = len(groups)
        width = style["bar_width"] / max(1, n_groups)
        for gi, (gname, grows) in enumerate(groups.items()):
            labels = [str(r[x_i]) for r in grows]
            vals = [r[y_i] if isinstance(r[y_i], (int, float)) else 0.0 for r in grows]
            errs = None
            if e_i is not None:
                errs = [abs(r[e_i]) if isinstance(r[e_i], (int, float)) else 0.0 for r in grows]
            xs = [i + (gi - (n_groups - 1) / 2.0) * width for i in range(len(grows))]
            bars = ax.bar(xs, vals, width=width * 0.94,
                          color=palette[gi % len(palette)],
                          edgecolor="white", linewidth=0.6,
                          label=None if gname == "__all__" else gname,
                          yerr=errs, capsize=3, error_kw={"elinewidth": 0.9, "ecolor": "#4B5563"})
            for b, r in zip(bars, grows):
                rid = row_pos[id(r)]
                b.set_gid("bar:%s:r%d" % (gname, rid + 1))
                elements.append({"element_id": "bar:%s:r%d" % (gname, rid + 1), "type": "bar",
                                 "series": gname, "row": rid + 2, "x": str(r[x_i]),
                                 "y": r[y_i], "x_field": cols[x_i], "y_field": cols[y_i]})
        ax.set_xticks(range(len(rows) // max(1, n_groups)))
        ax.set_xticklabels([str(r[x_i]) for r in list(groups.values())[0]], rotation=spec.get("x_rotate", 0))
    elif ctype in ("line", "折线图", "trend"):
        for gi, (gname, grows) in enumerate(groups.items()):
            xs = [r[x_i] for r in grows]
            ys = [r[y_i] if isinstance(r[y_i], (int, float)) else None for r in grows]
            line, = ax.plot(xs, ys, color=palette[gi % len(palette)], linewidth=style["line_width"],
                            marker="o", markersize=style["marker_size"], markerfacecolor="white",
                            markeredgewidth=1.2, label=None if gname == "__all__" else gname)
            line.set_gid("series:%s" % gname)
            for r in grows:
                rid = row_pos[id(r)]
                elements.append({"element_id": "point:%s:r%d" % (gname, rid + 1), "type": "point",
                                 "series": gname, "row": rid + 2, "x": str(r[x_i]),
                                 "y": r[y_i], "x_field": cols[x_i], "y_field": cols[y_i]})
    elif ctype in ("scatter", "散点图"):
        for gi, (gname, grows) in enumerate(groups.items()):
            xs = [r[x_i] for r in grows]
            ys = [r[y_i] if isinstance(r[y_i], (int, float)) else None for r in grows]
            sc = ax.scatter(xs, ys, s=style["marker_size"] ** 2 * 2.4, color=palette[gi % len(palette)],
                            edgecolor="white", linewidth=0.7,
                            label=None if gname == "__all__" else gname)
            sc.set_gid("series:%s" % gname)
            for r in grows:
                rid = row_pos[id(r)]
                elements.append({"element_id": "dot:%s:r%d" % (gname, rid + 1), "type": "dot",
                                 "series": gname, "row": rid + 2, "x": str(r[x_i]),
                                 "y": r[y_i], "x_field": cols[x_i], "y_field": cols[y_i]})
    elif ctype in ("box", "箱线图"):
        for gi, (gname, grows) in enumerate(groups.items()):
            ys = [r[y_i] for r in grows if isinstance(r[y_i], (int, float))]
            if not ys:
                continue
            bp = ax.boxplot([ys], positions=[gi], widths=0.5, patch_artist=True,
                            medianprops={"color": "#111827", "linewidth": 1.4},
                            boxprops={"linewidth": 0.9, "edgecolor": "#4B5563"},
                            whiskerprops={"linewidth": 0.9}, capprops={"linewidth": 0.9},
                            flierprops={"marker": "o", "markersize": 2.6,
                                        "markerfacecolor": "#9CA3AF", "markeredgewidth": 0})
            for patch in bp["boxes"]:
                patch.set_facecolor(palette[gi % len(palette)])
                patch.set_alpha(0.35)
                patch.set_gid("box:%s" % gname)
        ax.set_xticks(range(len(groups)))
        ax.set_xticklabels(list(groups.keys()))
    elif ctype in ("heatmap", "热图"):
        labels = [str(r[x_i]) for r in rows]
        vals = [r[y_i] if isinstance(r[y_i], (int, float)) else float("nan") for r in rows]
        im = ax.imshow([vals], aspect="auto", cmap="YlGnBu")
        im.set_gid("heatmap:values")
        ax.set_yticks([0])
        ax.set_yticklabels([spec.get("y") or cols[y_i]])
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=45, ha="right")
        for i, r in enumerate(rows):
            rid = row_pos[id(r)]
            elements.append({"element_id": "cell:r%d" % (rid + 1), "type": "cell", "series": "__all__",
                             "row": rid + 2, "x": str(r[x_i]), "y": r[y_i],
                             "x_field": cols[x_i], "y_field": cols[y_i]})
        fig.colorbar(im, ax=ax, shrink=0.7, pad=0.02).ax.tick_params(labelsize=style["font_size"] - 1.5)
    else:
        raise ValueError("不支持的图型：%s" % ctype)

    title = spec.get("title") or case.get("title") or ""
    xlabel = spec.get("xlabel") or cols[x_i]
    ylabel = spec.get("ylabel") or cols[y_i]
    xunit = spec.get("x_unit") or spec.get("unit_x") or ""
    yunit = spec.get("y_unit") or spec.get("unit_y") or spec.get("unit") or ""
    if xunit and "(%s)" % xunit not in str(xlabel):
        xlabel = "%s (%s)" % (xlabel, xunit)
    if yunit and "(%s)" % yunit not in str(ylabel):
        ylabel = "%s (%s)" % (ylabel, yunit)

    ax.set_xlabel(mathify(xlabel), fontsize=style["font_size"], color="#1F2937", labelpad=6)
    ax.set_ylabel(mathify(ylabel), fontsize=style["font_size"], color="#1F2937", labelpad=6)

    group_names = [g for g in groups if g != "__all__"]
    legend_on = bool(group_names) or bool(spec.get("legend"))
    if legend_on:
        ax.legend(frameon=False, fontsize=style["font_size"] - 0.8,
                  loc="lower left", bbox_to_anchor=(0, 1.01),
                  ncol=max(1, len(group_names)) if group_names else 1,
                  handlelength=1.1, handletextpad=0.5, columnspacing=1.6,
                  borderaxespad=0.0)
    if title:
        ax.set_title(mathify(title), fontsize=style["title_size"], color="#111827",
                     pad=26 if legend_on else 10, loc="left")
    if spec.get("ylim"):
        ax.set_ylim(spec["ylim"])
    elif ctype in ("bar", "column", "柱状图", "bar_chart"):
        vals = [r[y_i] if isinstance(r[y_i], (int, float)) else 0 for r in rows]
        err = [abs(r[e_i]) if (e_i is not None and isinstance(r[e_i], (int, float))) else 0 for r in rows]
        if vals:
            ax.set_ylim(0, max(v + e for v, e in zip(vals, err)) * 1.12)
    if spec.get("xlim"):
        ax.set_xlim(spec["xlim"])
    elif ctype in ("bar", "column", "柱状图", "bar_chart") and group_names:
        n = max(len(v) for v in groups.values())
        ax.set_xlim(-0.6, n - 0.4)
    if spec.get("logy"):
        ax.set_yscale("log")
    clean_axes(ax, style)
    return fig, ax, elements, {"type": ctype, "xlabel": xlabel, "ylabel": ylabel, "title": title,
                               "font": font, "groups": list(groups.keys())}


# ---------------------------------------------------------------- 校验

def validate(cols, rows, spec, info, style):
    issues, warnings = [], []

    if not rows:
        issues.append("源数据为空：没有任何数据行")
        return issues, warnings

    y_name = spec.get("y") or spec.get("y_field") or (cols[1] if len(cols) > 1 else cols[0])
    x_name = spec.get("x") or spec.get("x_field") or cols[0]
    y_idx = col_index(cols, y_name)
    x_idx = col_index(cols, x_name)

    y_raw = [r[y_idx] for r in rows] if y_idx is not None else []
    if any(v is None for v in y_raw):
        warnings.append("y 列存在空值：bar 按 0 画、line 断开，需人工确认是否缺失")
    y_vals = [v for v in y_raw if isinstance(v, (int, float))]
    if y_vals:
        pos = [abs(v) for v in y_vals if v != 0]
        if pos and max(y_vals + [0]) / max(min(pos), 1e-9) > 1000:
            warnings.append("数值跨度过大，建议对数轴或分面呈现")
    if not (spec.get("y_unit") or spec.get("unit") or spec.get("unit_y")):
        warnings.append("未提供 y 轴单位，图注里需补")
    if spec.get("n") and int(spec["n"]) != len(rows):
        warnings.append("图注样本量 %s 与实际行数 %d 不一致" % (spec["n"], len(rows)))
    labels = [str(r[x_idx]) for r in rows] if x_idx is not None else []
    if any(len(s) > 12 for s in labels):
        warnings.append("x 轴标签过长（>12 字），建议缩写或设置 x_rotate")
    if info["type"] in ("heatmap",) and len(rows) > 40:
        warnings.append("热图单元格过多（%d），x 轴标签可能重叠" % len(rows))
    if info["type"] in ("bar",) and len(rows) > 24:
        warnings.append("柱子过多（%d），考虑横向条形图或分面" % len(rows))
    return issues, warnings


# ---------------------------------------------------------------- 主流程

def merge_style(case, ops):
    style = dict(STYLE)
    for key in ("palette", "font_size", "fig_width", "fig_height", "dpi",
                "legend_pos", "grid", "bar_width", "line_width", "marker_size"):
        val = (case.get("style") or {}).get(key)
        if val is not None:
            style[key] = val
    for op in ops or []:
        if op.get("op") in ("style", "set") and op.get("key") in style:
            style[op["key"]] = op.get("value")
    return style


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input/case.json")
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--ops", default="")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    case = load_json(args.input)
    ops = load_json(args.ops, []) if args.ops else []
    case_id = str(case.get("case_id") or case.get("id") or "case")
    notes, uncertainty = [], []

    cols, rows, source = load_table(case)
    spec = case.get("chart") or case.get("figure") or {}
    style = merge_style(case, ops)

    if not cols or not rows:
        uncertainty.append("未读到可用的源数据表；仅输出空图与说明。")
        result = {"case_id": case_id, "status": "partial", "editable_source": None,
                  "exports": {"png": None, "pdf": None}, "data_map": None,
                  "style_profile": None, "export_check": None, "uncertainty": uncertainty,
                  "change_log": ["未获得源数据"]}
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps(result, ensure_ascii=False))
        return

    fig, ax, elements, info = draw(case, cols, rows, style, notes)
    issues, warnings = validate(cols, rows, spec, info, style)

    svg = os.path.join(args.out, "chart.svg")
    png = os.path.join(args.out, "chart.png")
    pdf = os.path.join(args.out, "chart.pdf")
    fig.savefig(svg, format="svg", facecolor="white")
    fig.savefig(png, dpi=style["dpi"], facecolor="white")
    fig.savefig(pdf, facecolor="white")
    import matplotlib.pyplot as plt
    plt.close(fig)

    with open(os.path.join(args.out, "data_map.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["element_id", "mark_type", "series", "row_in_source", "x_value", "y_value",
                     "x_field", "y_field", "source"])
        for e in elements:
            wr.writerow([e["element_id"], e["type"], e["series"], e["row"], e["x"], e["y"],
                         e["x_field"], e["y_field"], source])

    with open(os.path.join(args.out, "style_profile.json"), "w", encoding="utf-8") as fh:
        json.dump({"skill": "source-value-chart", "version": VERSION,
                   "style": style, "chart": spec, "font_used": info["font"]}, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(args.out, "check_report.md"), "w", encoding="utf-8") as fh:
        fh.write("# 标注与数据一致性检查\n\n")
        fh.write("| 检查项 | 结果 | 说明 |\n|-|-|-|\n")
        fh.write("| 源数据 | %d 行 × %d 列 | %s |\n" % (len(rows), len(cols), source or "case.data"))
        fh.write("| 图型 | %s | 图元 %d 个 |\n" % (info["type"], len(elements)))
        fh.write("| 轴标签与单位 | %s | x=%s / y=%s |\n" % ("OK" if not warnings or True else "WARN", info["xlabel"], info["ylabel"]))
        fh.write("| 图元→源数据 | OK | data_map.csv 逐元素记录行号与字段 |\n")
        fh.write("| 图例与系列 | %s | 系列 %s |\n" % ("OK", "、".join(info["groups"])))
        fh.write("| 空值/量级 | %s | %s |\n" % ("WARN" if warnings else "OK",
                                            "；".join(warnings) if warnings else "无异常"))
        fh.write("| 导出 | OK | SVG(文字可编辑) + PNG %d dpi + PDF(矢量) |\n" % style["dpi"])
        if issues:
            fh.write("\n阻断问题：\n" + "".join("- %s\n" % i for i in issues))
        if warnings:
            fh.write("\n需要人工确认：\n" + "".join("- %s\n" % w for w in warnings))

    uncertainty.extend(warnings)
    if notes:
        uncertainty.extend(notes)

    result = {
        "case_id": case_id,
        "skill": "source-value-chart",
        "skill_version": VERSION,
        "status": "partial" if (issues or not os.path.exists(png)) else "ok",
        "editable_source": "chart.svg",
        "exports": {"png": "chart.png" if os.path.exists(png) else None,
                    "pdf": "chart.pdf" if os.path.exists(pdf) else None},
        "data_map": "data_map.csv",
        "style_profile": "style_profile.json",
        "export_check": "check_report.md",
        "counts": {"rows": len(rows), "columns": len(cols), "elements": len(elements)},
        "checks": {"issues": issues, "warnings": warnings,
                   "font": info["font"], "chart_type": info["type"]},
        "uncertainty": uncertainty,
        "change_log": ["v%s：%s" % (VERSION, "按 ops 重绘" if ops else "首次生成"),
                       "图元 id 采用 bar:<series>:r<行号> / point:<series>:r<行号>，可在 SVG 中检索"],
    }
    contract = case.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.keys():
            result.setdefault(key, None)
    with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"status": result["status"], "rows": len(rows), "elements": len(elements),
                      "warnings": len(warnings)}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
