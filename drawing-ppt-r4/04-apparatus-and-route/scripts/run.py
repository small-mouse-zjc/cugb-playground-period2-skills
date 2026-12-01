#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主流程：材料 → 中间表示 → 布图 → 三格式导出 → 自检 → result.json。

调用：
    python scripts/run.py --input /input --out /app/output [--work /app/work]
"""

import json
import os

import canvas
import checks
import core
import parser
import figure as F


def main():
    args = core.main_args()
    ctx = core.bootstrap(args, "实验装置与技术路线图")
    out, unc = ctx["out"], ctx["unc"]

    model, u2 = parser.build(args.input, ctx["docs"], ctx["blocks"], ctx["case"],
                             ctx["task_text"])
    unc.extend(u2)

    if not model["units"] and not model["steps"] and not model["phases"]:
        # 什么都认不出来：如实说，不硬画一张空图
        core.write_json(os.path.join(out, "model.json"), model)
        core.write_text(os.path.join(out, "export_report.md"),
                        "# 无法出图\n\n材料里没有可识别的部件清单、步骤编号或阶段划分，"
                        "因此没有生成图稿。\n\n请检查材料是否包含装置清单/管路表/步骤描述/阶段划分。\n")
        ctx["unc"].append("材料不足以出图：未识别到部件、步骤或阶段")
        core.finalize(ctx, status="cannot_determine", extra={"figures": 0})
        return

    geo = F.layout(model)
    cv = F.draw(model, geo)
    svg = canvas.render_svg(cv, {"title": model["title"],
                                 "desc": "装置/步骤/技术路线，坐标 1:1 于画布 %.0fx%.0f"
                                         % (geo["width"], geo["height"])})
    core.write_text(os.path.join(out, "figure.svg"), svg)
    with open(os.path.join(out, "figure.pdf"), "wb") as f:
        f.write(canvas.render_pdf(cv))
    png, how = canvas.render_png(cv, dpi=300)
    if png:
        with open(os.path.join(out, "figure.png"), "wb") as f:
            f.write(png)
    else:
        unc.append("PNG 栅格化失败（%s），已保留 SVG/PDF" % how)

    ck = checks.audit(model, geo, cv)
    for k in ("text_frame_conflicts", "text_overlap", "pipes_through_units",
              "pipe_labels_missing", "orphan_arrows", "direction_conflicts",
              "step_number_conflicts", "legend_conflicts"):
        n = ck.get(k)
        if isinstance(n, int) and n:
            unc.append(_ck_text(k, n))

    _tables(model, out)
    core.write_json(os.path.join(out, "model.json"), _clean(model))
    core.write_json(os.path.join(out, "checks.json"), ck)
    core.write_text(os.path.join(out, "export_report.md"), _report(model, geo, ck, how))
    core.write_text(os.path.join(out, "revision_log.md"), _revision(model, ck))

    status = "success" if not unc else "partial"
    core.finalize(ctx, status=status,
                  mapping={"figure.svg": "figure.svg", "figure.pdf": "figure.pdf",
                           "figure.png": "figure.png", "model.json": "model.json"},
                  extra={"figures": 1, "canvas": [geo["width"], geo["height"]],
                         "units": len(model["units"]), "pipes": len(model["pipes"]),
                         "steps": len(model["steps"]), "phases": len(model["phases"])})


def _ck_text(k, n):
    return {"text_frame_conflicts": "文字压框/贴框 %d 处（净空 <5pt）" % n,
            "text_overlap": "文字相互重叠 %d 处（净空 <3.5pt）" % n,
            "pipes_through_units": "管路穿部件 %d 处" % n,
            "pipe_labels_missing": "介质标签放不下、未画出 %d 处" % n,
            "orphan_arrows": "断头箭头 %d 处（端点不落在部件或步骤上）" % n,
            "direction_conflicts": "流向与材料不一致 %d 处" % n,
            "step_number_conflicts": "步骤编号与正文对不上 %d 处" % n,
            "legend_conflicts": "图例与图面不一致 %d 处" % n}.get(k, k)


def _clean(model):
    out = dict(model)
    out["units"] = [{k: v for k, v in u.items() if not k.startswith("_")}
                    for u in model["units"]]
    return out


def _tables(model, out):
    core.write_csv(os.path.join(out, "units.csv"),
                   ["id", "name", "kind", "qty", "group", "spec", "source"],
                   [[u["id"], u["name"], u["kind"], u["qty"], u["group"], u["spec"], u["src"]]
                    for u in model["units"]])
    core.write_csv(os.path.join(out, "pipes.csv"),
                   ["from", "to", "medium", "line", "direction", "label", "source"],
                   [[p["from"], p["to"], p["medium"], p["dash"] or "solid",
                     "反向" if p["reversed"] else "正向", p["label"], p["src"]]
                    for p in model["pipes"]])
    core.write_csv(os.path.join(out, "steps.csv"),
                   ["no", "branch", "kind", "title", "detail", "source"],
                   [["S%s" % s["n"], s["branch"], s["kind"], s["title"], s["detail"], s["src"]]
                    for s in model["steps"]])
    core.write_csv(os.path.join(out, "phases.csv"),
                   ["no", "name", "goal", "methods", "inputs", "outputs", "milestone", "source"],
                   [[p["n"], p["name"], p["goal"], " / ".join(p["methods"]),
                     " / ".join(p["inputs"]), " / ".join(p["outputs"]), p["milestone"], p["src"]]
                    for p in model["phases"]])


def _report(model, geo, ck, how):
    L = ["# 导出与读图说明", "",
         "本图由 `scripts/run.py` 从材料一次生成，SVG / PDF / PNG 共用同一份几何"
         "（`canvas.py` 一次绘制、三后端输出），不存在某个格式里多一条线或少一个字的情况。", "",
         "## 画布与导出", "",
         "| 项 | 值 |", "|---|---|",
         "| 画布 | %.0f × %.0f pt（1 pt = 1/72 in） |" % (geo["width"], geo["height"]),
         "| PDF | 矢量，单页；拉丁走 base-14 Times、汉字走 STSong-Light（Adobe-GB1），"
         "不嵌字体以控体积，主流阅读器自带这两套字形 |",
         "| PNG | 300 dpi，%s |" % _png_note(how),
         "| SVG | 分层（`title` / `panel-a-apparatus` / `panel-b-steps` / "
         "`panel-c-route` / `legend`），可直接改字改色 |", "",
         "## 面板", ""]
    if model["units"]:
        L.append("- **A 装置结构**：%d 个部件、%d 条管路。部件框左侧色条 = 材料给出的分组；"
                 "管路线型按介质区分（实线液路、虚线气路、点线信号），箭头方向照材料原文。"
                 % (len(model["units"]), len(model["pipes"])))
    if model["steps"]:
        L.append("- **B 步骤顺序**：%d 个步骤，编号 S1–S%d 与材料正文逐条对应（见 `steps.csv`）。"
                 % (len(model["steps"]), max(s["n"] for s in model["steps"])))
    if model["phases"]:
        L.append("- **C 技术路线**：%d 个阶段，每阶段给目标/方法/输入/输出与里程碑；"
                 "阶段间实线箭头是推进顺序，虚线箭头是跨阶段依赖（材料里写明引用关系才画）。"
                 % len(model["phases"]))
    L += ["", "## 自检", "", "| 判据 | 结果 |", "|---|---|"]
    for k, label in (("text_frame_conflicts", "文字压框/贴框（净空 <5pt）"),
                     ("text_overlap", "文字相互重叠（净空 <3.5pt）"),
                     ("pipes_through_units", "管路穿部件"),
                     ("pipe_labels_missing", "介质标签未画出"),
                     ("orphan_arrows", "断头箭头"),
                     ("direction_conflicts", "流向与材料不一致"),
                     ("step_number_conflicts", "步骤编号与正文不一致"),
                     ("legend_conflicts", "图例与图面不一致"),
                     ("traceability", "可追溯率")):
        v = ck.get(k)
        if k == "traceability":
            L.append("| %s | %.0f%% |" % (label, (v or 0) * 100))
        else:
            L.append("| %s | **%s** |" % (label, v))
    L += ["", "## 读图注意", "",
          "- 材料未给的连接一律不画：宁可少一条线，也不补一条“看着合理”的线。",
          "- 部件框内只有材料给的名称与规格，未做任何规范化改写。",
          "- 数量 >1 的部件按“1 个代表件 + ×N”画，不重复画 N 个相同图元。"]
    return "\n".join(L) + "\n"


def _png_note(how):
    if how == "pil":
        return "PIL 栅格化，全彩"
    if isinstance(how, str) and how.startswith("pil-q"):
        return "PIL 栅格化，量化到 %s 色以压到单文件体积上限内（线稿无可察差异）" % how[5:]
    return str(how)


def _revision(model, ck):
    L = ["# 修改记录", "",
         "| 项 | 说明 |", "|---|---|",
         "| 数据来源 | 全部来自本次输入材料；无外部补充 |",
         "| 部件解析方式 | %s |" % ("装置清单表（结构化）" if model["source_mode"] == "table"
                              else "叙述文本识别（材料未给清单表）"),
         "| 自动编号 | %d 个步骤按材料编号；无编号者按行序补并登记 |"
         % len([s for s in model["steps"] if not s["note"]])]
    for s in model["steps"]:
        if s["note"]:
            L.append("| S%s | %s |" % (s["n"], s["note"]))
    L += ["", "## 人工确认点", "",
          "- 部件名称与数量：与清单表逐行核对（`units.csv`）。",
          "- 管路方向：与 `pipes.csv` 的“方向”列核对，反向连接已在表中标注。",
          "- 步骤编号：与材料正文编号逐条核对（`steps.csv`）。"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
