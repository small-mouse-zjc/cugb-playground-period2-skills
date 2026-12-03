#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""科研数据图表生成与编辑：源数据 → 图型模型 → 可编辑源件 + 合规导出 → 反算对账。

产物：
  chart.svg        可编辑分层源件（文字是真 text，图层按语义分组）
  chart.pdf        矢量导出（中文可选中可搜索）
  chart.png        300dpi 预览
  chart_model.json 图型模型（系列/图元/轴/样式，每个图元带来源单元格）
  data_map.csv     图元 ↔ 源数据双向映射（含反算值与是否对得上）
  source_index.csv 用到的每个源单元格重读结果
  series.csv       系列清单
  checks.json      反算/轴/图例/标注/遮挡/可追溯率
  export_report.md 导出合规报告
  revision_log.md  修改记录与待确认项
  result.json      契约键 + 状态 + 产物 + 不确定性
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import axes
import chart as C
import checks
import core
import data as D
import render
import style_ref
import textkit as T


def figure_id_of(case, task_text, docs):
    for k in ("figure_id", "case_id", "id"):
        v = case.get(k) if isinstance(case, dict) else None
        if v:
            return str(v)
    m = re.search(r"(fig(?:ure)?\s*\d+|[A-Za-z]+\d+-fig\d+)", task_text or "", re.I)
    return m.group(1) if m else (docs[0]["name"] if docs else "Figure")


def title_of(case, task_text, mdl):
    if isinstance(case, dict):
        for k in ("title", "figure_title", "name"):
            if case.get(k):
                return str(case[k])
    for line in (task_text or "").split("\n"):
        line = line.strip("# ").strip()
        if 6 <= len(line) <= 60:
            return line
    return (mdl or {}).get("figure_id") or "数据图"


def main():
    args = core.main_args()
    ctx = core.bootstrap(args, "科研数据图表")
    out, unc = ctx["out"], ctx["unc"]
    docs = ctx["docs"]

    tables = D.read_tables(docs)
    profs = [D.profile(t) for t in tables]
    if not tables:
        unc.append("材料里没有可当数据表的文件（CSV/TSV/XLSX/JSON records）")

    fig_id = figure_id_of(ctx["case"], ctx["task_text"], docs)
    mdl, notes = C.build(tables, profs, ctx["task_text"], figure_id=fig_id,
                         title="")
    if isinstance(mdl, dict):
        mdl["title"] = title_of(ctx["case"], ctx["task_text"], mdl)
        # 化学式统一写规范：CO2 → CO₂（图上、图例、轴标题一致）
        mdl["title"] = T.chem(mdl["title"])
        for k in ("x", "y", "color"):
            if isinstance(mdl.get(k), dict) and mdl[k].get("label"):
                mdl[k]["label"] = T.chem(mdl[k]["label"])
        for sr in mdl.get("series") or []:
            sr["name"] = T.chem(sr["name"])
            if sr.get("col"):
                sr["col"] = T.chem(sr["col"])
    # notes 是"我做了什么决定"，不是"我没搞清什么"：
    # 走双轴、改对数色阶、任务没点名某列——这些写进 result.notes 和 revision_log，
    # 不塞进 uncertainties，否则每张合格的图都会被标成 partial。
    notes = list(notes)
    # 退化（任务要的图型画不出来、只好换一种）是"没完全照办"，必须进 uncertainties；
    # 其余（走双轴、转对数色阶、没画某个未点名的列）是决定，进 notes 就够。
    unc.extend([n for n in notes if n.startswith("退化")])
    if mdl is None:
        # 成不了图就得说清成不了的原因，不能只留一个状态码
        unc.extend(notes or ["材料里没有可解析的数值列，无法成图"])
        core.write_json(os.path.join(out, "checks.json"),
                        {"fatal": "no_numeric_data", "reasons": unc})
        core.finalize(ctx, status="cannot_determine")
        return

    # ---- 参考图样式：材料里放了原图就学它的配色/版心/字号比例（不学数据）
    style = {}
    ref = style_ref.pick_reference(ctx.get("docs") or [])
    ref_info = style_ref.extract(ref) if ref else {}
    sc = (ctx.get("case") or {}).get("series_colors")
    if ref_info and isinstance(sc, dict) and sc:
        ref_info["series_colors"] = sc
    if ref_info:
        ref_info["applied"] = style_ref.apply_style(mdl, style, ref_info)
        notes.extend(ref_info["applied"])
    mdl["style_ref"] = {k: v for k, v in ref_info.items() if k != "applied"} or None

    geo = render.layout_plot(mdl, style=style)

    # ---- 渲染三件套
    svg_txt = render.svg(mdl, geo)
    core.note_write(ctx, "chart.svg", svg_txt)
    pdf_bytes = render.pdf(mdl, geo)
    with open(os.path.join(out, "chart.pdf"), "wb") as f:
        f.write(pdf_bytes)
    png_bytes, png_how = render.png_raster(mdl, geo, dpi=300)
    if not png_bytes:
        png_bytes, png_how = render.png_from_pdf(pdf_bytes, dpi=300)
    if png_bytes:
        with open(os.path.join(out, "chart.png"), "wb") as f:
            f.write(png_bytes)
    else:
        unc.append("PNG 预览未生成（无可用 CJK 字体且无 pymupdf）；SVG/PDF 仍可编辑可用")

    # ---- 源单元格索引（用于对账）
    cell_index = {}
    for t in tables:
        for ri, row in t["rows"]:
            for ci, raw in enumerate(row, start=1):
                cell_index["%s#T1R%d/C%d" % (t["file"], ri, ci)] = raw

    # ---- 三种校验
    bc_issues, bc_rows = checks.backcalc(mdl, geo)
    rec_issues, rec_rows = checks.source_reconcile(mdl, cell_index)
    ax_issues = checks.axes_check(mdl, geo)
    lg_issues = checks.legend_check(mdl, geo)
    an_issues = checks.annotation_check(mdl, geo)
    ov_issues = checks.overlap_check(geo)

    n_marks = C.n_marks(mdl)
    brk_issues = []
    if geo.get("break"):
        b = geo["break"]
        for s in mdl["series"]:
            for m in s["marks"]:
                if m.get("yval") is not None and b["lo"] < m["yval"] < b["hi"]:
                    brk_issues.append("%s 的图元 %s=%.4g 落在断口里，会被压到边上"
                                      % (s["name"], m["id"], m["yval"]))
        if len(geo.get("bands") or []) != 2:
            brk_issues.append("断轴应有上下两块绘图区，实际 %d 块"
                              % len(geo.get("bands") or []))
    traced = sum(1 for s in mdl["series"] for m in s["marks"]
                 if (m.get("src_y") in cell_index) or (m.get("src_x") in cell_index))
    trace = (traced / float(n_marks)) if n_marks else 0.0
    bc_ok = sum(1 for r in bc_rows if r["ok"])
    rec_ok = sum(1 for r in rec_rows if r["ok"])

    ck = {
        "chart_type": mdl["chart_type"],
        "series": len(mdl["series"]),
        "marks": n_marks,
        "source_file": mdl.get("source_file"),
        "n_rows": mdl.get("n"),
        "canvas": [geo["width"], geo["height"]],
        "axis": {"y_range": [round(geo["yscale"].lo, 6), round(geo["yscale"].hi, 6)],
                 "y_log": geo["yscale"].log,
                 "y_ticks": len(geo["ticks_y"]), "x_kind": mdl["x"].get("kind"),
                 "y_label": geo["y_label"]["text"], "x_label": geo["x_label"]["text"],
                 "dual_axis": bool(geo.get("dual")),
                 "y_range_right": ([round(geo["yscale_r"].lo, 6), round(geo["yscale_r"].hi, 6)]
                                   if geo.get("dual") else None),
                 "y_label_right": geo["right"]["text"] if geo.get("dual") else "",
                 "ramp_log": bool((geo.get("ramp") or {}).get("log"))},
        "break_axis": (None if not geo.get("break") else
                       {"cut": [round(geo["break"]["lo"], 6), round(geo["break"]["hi"], 6)],
                        "gap": [geo["break"]["gap_lo"], geo["break"]["gap_hi"]],
                        "bands": len(geo.get("bands") or [])}),
        "break_issues": brk_issues,
        "backcalc_total": len(bc_rows), "backcalc_ok": bc_ok,
        "backcalc_fail": len(bc_issues), "backcalc_issues": bc_issues[:8],
        "reconcile_total": len(rec_rows), "reconcile_ok": rec_ok,
        "reconcile_fail": len(rec_issues), "reconcile_issues": rec_issues[:8],
        "traceability": round(trace, 4),
        "legend_items": len(mdl["series"]),
        "legend_issues": lg_issues,
        "axes_issues": ax_issues,
        "annotation_issues": an_issues,
        "overlap_text_conflicts": len(ov_issues), "overlap_items": ov_issues[:8],
        "missing": checks.missing_report(mdl, profs),
        "editable": {"svg_text_elements": len(re.findall(r"<text\b", svg_txt)),
                     "layers": sorted(set(re.findall(r'id="(layer-[a-z]+)"', svg_txt))),
                     "pdf_bytes": len(pdf_bytes)},
        "png_source": png_how,
    }
    core.write_json(os.path.join(out, "checks.json"), ck)

    # ---- 映射表
    core.write_csv(os.path.join(out, "data_map.csv"),
                   ["mark_id", "kind", "series", "category", "value", "source_cell",
                    "drawn_px", "back_calc", "delta", "match"],
                   [[r["id"], r["kind"], "", "", r["value"], r["src"], r["drawn_px"],
                     r["back_calc"], r["delta"], "OK" if r["ok"] else "FAIL"]
                    for r in bc_rows])
    core.write_csv(os.path.join(out, "source_index.csv"),
                   ["mark_id", "cell", "raw_cell", "value_in_model", "match"],
                   [[r["id"], r["loc"], r.get("raw"), r.get("value"),
                     "OK" if r["ok"] else "FAIL"] for r in rec_rows])
    check_rows = []
    for r in bc_rows:
        check_rows.append(["反算", r["id"], r["kind"], r.get("axis", ""), r["value"],
                           r["back_calc"], r["delta"], "PASS" if r["ok"] else "FAIL"])
    for r in rec_rows:
        check_rows.append(["对账", r["id"], "cell", "", r.get("value"), r.get("raw"),
                           0, "PASS" if r["ok"] else "FAIL"])
    for nm, lst in (("轴", ax_issues), ("图例", lg_issues), ("标注", an_issues),
                    ("遮挡", ov_issues), ("断轴", brk_issues)):
        if not lst:
            check_rows.append([nm, "", "", "", "", "", "", "PASS"])
        for it in lst:
            check_rows.append([nm, "", "", "", "", "", "", "FAIL:" + str(it)[:120]])
    core.write_csv(os.path.join(out, "checks.csv"),
                   ["check", "mark_id", "kind", "axis", "value", "back_calc_or_raw",
                    "delta", "result"], check_rows)

    core.write_csv(os.path.join(out, "series.csv"),
                   ["series", "color", "marks", "y_column", "unit", "axis"],
                   [[s["name"], s["color"], len(s["marks"]),
                     s.get("col") or mdl["y"]["label"], s.get("unit") or "",
                     s.get("axis") or "left"] for s in mdl["series"]])
    core.write_json(os.path.join(out, "chart_model.json"), mdl)

    # ---- 报告
    R = ["# 导出与校验报告", "",
         "## 一、图与数据", "",
         "| 项 | 值 |", "|---|---|",
         "| 图型 | %s |" % mdl["chart_type"],
         "| 源文件 | %s |" % mdl.get("source_file"),
         "| 数据行数 | %s |" % mdl.get("n"),
         "| 系列 | %d |" % len(mdl["series"]),
         "| 图元 | %d |" % n_marks,
         "| 纵轴 | %s（range %g–%g，%d 刻度）|"
         % (geo["y_label"]["text"], geo["yscale"].lo, geo["yscale"].hi, len(geo["ticks_y"])),
         "| 横轴 | %s |" % geo["x_label"]["text"]]
    if geo.get("dual"):
        R.append("| 右纵轴 | %s（range %.6g–%.6g）|"
                 % (geo["right"]["text"], geo["yscale_r"].lo, geo["yscale_r"].hi))
    if mdl["chart_type"] == "heatmap":
        rp = geo.get("ramp") or {}
        R.append("| 色阶 | %s，%.4g–%.4g，%s |"
                 % ((geo["legend"].get("ramp") or {}).get("label", ""), rp.get("lo") or 0,
                    rp.get("hi") or 0, "对数色阶（跨量级）" if rp.get("log") else "线性色阶"))
    R += ["", "## 二、反算对账（从图回数据）", "",
         "| 检查 | 结果 | 判据 |", "|---|---|---|",
         "| 图元反算 | %d/%d 通过 | 像素→数值，容差 0.4%% 轴量程 |" % (bc_ok, len(bc_rows)),
         "| 源单元格对账 | %d/%d 通过 | 按 `文件#T1R3/C2` 回表重读 |" % (rec_ok, len(rec_rows)),
         "| 可追溯率 | %.0f%% | 每个图元都要能指到源单元格 |" % (trace * 100), "",
         "## 三、标注与图例", "",
         "| 检查 | 结果 |", "|---|---|",
         "| 轴标签与单位 | %s |" % ("通过" if not ax_issues else "；".join(ax_issues[:3])),
         "| 图例与系列 | %s |" % ("通过" if not lg_issues else "；".join(lg_issues[:3])),
         "| 标注完整 | %s |" % ("通过" if not an_issues else "；".join(an_issues[:3])),
         "| 文字压框 | %d 处 |" % len(ov_issues),
         "| 断轴 | %s |" % ("未启用" if not geo.get("break") else
                            "已启用：挖掉 %.3g–%.3g，上下两段独立刻度；%s"
                            % (geo["break"]["gap_lo"], geo["break"]["gap_hi"],
                               "图元未落入断口" if not brk_issues else
                               "；".join(brk_issues[:3]))), "",
         "## 四、读图前提", "",
         "- 轴角色按任务说明定：横轴 `%s`、纵轴 `%s`%s；"
         % (mdl["x"]["label"], mdl["y"]["label"],
            "、右轴 `%s`" % geo["right"]["text"] if geo.get("dual") else ""),
         "- 逐条数值与来源单元格见 `data_map.csv` / `source_index.csv`，"
         "键格式 `文件#T1R3/C2`（表 1 第 3 行第 2 列）；",
         "- 反算容差取轴量程的 0.4%%，比人眼从图上读数的误差小一个量级。", "",
         "## 四、导出件", "",
         "| 文件 | 类型 | 说明 |", "|---|---|---|",
         "| chart.svg | 可编辑源件 | 分层（title/legend/axis/ticks/axislabel/marks/lines/error），"
         "文字为 `<text>` |",
         "| chart.pdf | 矢量导出 | Type0/STSong-Light，中文可选中；不嵌字体，各段 Tz 补偿 |",
         "| chart.png | 位图预览 | %s，用系统 CJK 字体按同一份几何栅格化 |" % (png_how or "未生成"),
         "",
         "- 画布 %d × %d px（72dpi 基准），PNG 300dpi；线宽 0.8–1.6pt，缩到单栏 85mm 仍可辨；"
         % (geo["width"], geo["height"]),
         "- 纯 RGB，无 CMYK 依赖；配色为蓝/红/绿三主色 + 灰阶，灰度下靠明度差仍可区分。", "",
         "## 五、已知限制", "",
         "- 双轴图的两条曲线各读各的轴，不能直接比较斜率；正文必须写明对应关系；",
         "- PDF 未嵌字体（体积考虑）；期刊强制嵌字时用 SVG 另存嵌入版；",
         "- 图元位置按 0.1px 量化后参与反算，容差取轴量程的 0.4%（远小于任何真实读数误差）；",
         "- 统计检验（显著性）不在本 Skill 范围，只画数据本身与误差线。"]
    core.note_write(ctx, "export_report.md", "\n".join(R))

    rl = ["# 修改记录", "",
          "| 项 | 位置 | 动作 | 依据 | 待人工确认 |", "|---|---|---|---|---|",
          "| 图型选择 | chart_model.json | %s | 任务说明关键词 + 数据形状 | 换图型需人工定 |"
          % mdl["chart_type"],
          "| 轴范围 | chart.svg | %g–%g | 覆盖全部图元（含误差线）| 是否要固定到某一区间 |"
          % (geo["yscale"].lo, geo["yscale"].hi),
          "| 配色 | chart.svg | %d 系列 | 内置色板，按系列序取色 | 目标期刊有配色规范时需替换 |"
          % len(mdl["series"]),
          "| 图元来源 | data_map.csv | %d 条 | 逐条 `文件#T1R3/C2` | 空值行已剔除，见 checks.missing |"
          % len(bc_rows)]
    if notes:
        rl += ["", "## 生成时的说明", ""] + ["- " + n for n in notes]
    core.note_write(ctx, "revision_log.md", "\n".join(rl))

    # ---- 收口
    issues = bc_issues + rec_issues + ax_issues + lg_issues + an_issues
    if ov_issues:
        issues.append("存在 %d 处文字贴/压绘图区边框" % len(ov_issues))
    if trace < 0.95:
        issues.append("可追溯率 %.0f%% 低于 95%%" % (trace * 100))
    unc.extend(issues)

    mapping = {"chart.svg": "chart.svg", "figure.svg": "chart.svg", "plot.svg": "chart.svg",
               "chart.pdf": "chart.pdf", "figure.pdf": "chart.pdf",
               "chart.png": "chart.png", "figure.png": "chart.png", "preview.png": "chart.png",
               "chart_model.json": "chart_model.json", "data_map.csv": "data_map.csv",
               "checks.json": "checks.json", "checks.csv": "checks.csv",
               "export_report.md": "export_report.md",
               "revision_log.md": "revision_log.md"}
    status = "success" if not unc else "partial"
    if n_marks == 0:
        status = "cannot_determine"
    core.finalize(ctx, mapping=mapping, status=status,
                  extra={"checks": ck, "chart_type": mdl["chart_type"],
                         "notes": notes, "series": [
                             {"name": x["name"], "axis": x.get("axis") or "left",
                              "marks": len(x["marks"])} for x in mdl["series"]]})


if __name__ == "__main__":
    main()
