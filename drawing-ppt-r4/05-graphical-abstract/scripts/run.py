#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""主流程：材料 → 四要素中间表示 → 布图 → 三格式导出 → 自检 → result.json。

调用：
    python scripts/run.py --input /input --out /app/output [--work /app/work]
"""

import json
import os

import canvas
import checks
import core
import figure as F
import parser


def locate(sent, index):
    """句子 → 材料定位。取包含它的第一条材料记录的 locator。"""
    s = (sent or "")[:24]
    if not s:
        return ""
    for loc, txt in index:
        if s in (txt or ""):
            return loc
    return index[0][0] if index else ""


def _ck_text(k, n):
    return {"text_frame_conflicts": "文字与框线净空不足 %d 处" % n,
            "text_overlap": "文字互相重叠 %d 处" % n,
            "canvas_overflow": "图元超出画布 %d 处" % n,
            "orphan_arrows": "箭头端点悬空 %d 处" % n,
            "encoding_legend_missing": "视觉编码没进图例 %d 处" % n,
            "number_not_in_source": "图上的数在材料里找不到 %d 处" % n,
            "entity_not_in_source": "图上的实体在材料里找不到 %d 处" % n,
            "min_font_violation": "字号低于下限 %d 处" % n}.get(k, k)


def main():
    args = core.main_args()
    ctx = core.bootstrap(args, "Graphical Abstract")
    out, unc, index = ctx["out"], ctx["unc"], ctx["index"]

    model, u2 = parser.build(args.input, ctx["docs"], ctx["blocks"], ctx["case"],
                             ctx["task_text"])
    unc.extend(u2)
    text_all = ctx.get("text_all") or ""

    if not (model["entities"] or model["steps"] or model["metrics"] or
            model["conclusion"]["text"]):
        core.write_json(os.path.join(out, "ga_model.json"), model)
        core.write_text(os.path.join(out, "export_report.md"),
                        "# 无法出图\n\n"
                        "材料里没有识别到实体、方法步骤、结果数值或结论句中的任何一类，"
                        "图形摘要没有可承载的内容，因此没有生成图稿。\n\n"
                        "请检查 materials 是否包含研究描述/实验记录/结果表。\n")
        ctx["unc"].append("材料不足以出图：四要素全空")
        core.finalize(ctx, status="cannot_determine", extra={"figures": 0})
        return

    core.write_json(os.path.join(out, "ga_model.json"), model)
    geo = F.layout(model)
    cv = F.draw(model, geo)

    core.write_text(os.path.join(out, "graphical_abstract.svg"),
                    canvas.render_svg(cv, {
                        "title": model["title"],
                        "desc": "单页图形摘要，坐标 1:1 于画布 %.0fx%.0f" % (F.W, F.H)}))
    with open(os.path.join(out, "graphical_abstract.pdf"), "wb") as f:
        f.write(canvas.render_pdf(cv))
    png, how = canvas.render_png(cv, dpi=300)
    if png:
        with open(os.path.join(out, "graphical_abstract.png"), "wb") as f:
            f.write(png)
    else:
        unc.append("PNG 栅格化失败（%s），已保留 SVG/PDF" % how)

    ck = checks.audit(model, geo, cv, text_all)
    core.write_json(os.path.join(out, "checks.json"), ck)
    for k in ("text_frame_conflicts", "text_overlap", "canvas_overflow",
              "orphan_arrows", "encoding_legend_missing", "number_not_in_source",
              "entity_not_in_source", "min_font_violation"):
        n = ck.get(k)
        if isinstance(n, int) and n:
            unc.append(_ck_text(k, n))

    # ---- 面板—要点映射
    rows = []
    for e in model["elements"]:
        rows.append([e["key"], e["cn"], e["count"],
                     " / ".join(core.clip(s, 46) for s in e["sentences"][:2]),
                     locate(e["sentences"][0], index) if e["sentences"] else ""])
    core.write_csv(os.path.join(out, "panels.csv"),
                   ["element", "panel_name", "sentence_count", "points", "source"], rows)

    # ---- 图元 → 来源
    rows = []
    for e in model["entities"]:
        rows.append(["entity", e["name"], e["type"], "", locate(e["src"], index),
                     core.clip_sentence(e["src"], 60)])
    for s in model["steps"]:
        rows.append(["step", s["text"], "method", str(s["n"]), locate(s["src"], index),
                     core.clip_sentence(s["src"], 60)])
    for m in model["metrics"]:
        rows.append(["metric", m["name"], "number", m["raw"],
                     locate(m["src"], index), core.clip_sentence(m["src"], 60)])
    if model["conclusion"].get("text"):
        rows.append(["conclusion", model["conclusion"]["text"],
                     model["conclusion"]["kind"], "",
                     locate(model["conclusion"]["src"], index),
                     core.clip_sentence(model["conclusion"]["src"], 60)])
    core.write_csv(os.path.join(out, "elements.csv"),
                   ["element_type", "element", "kind", "value", "source_locator",
                    "source_sentence"], rows)

    # ---- 视觉通道 → 数据
    rows = []
    for m in model["metrics"]:
        amp = m.get("delta_pct")
        has_pair = m.get("from") is not None
        rows.append(["柱高（前/后对照）" if has_pair else "单值（不画柱）",
                     "实测原值（各自标尺）" if has_pair else "材料给定值",
                     m["name"], m["raw"],
                     "%.1f%%" % abs(amp) if amp is not None else "-",
                     "%s / %s" % (F.BEFORE, F.ACCENT) if has_pair else "-",
                     "↑↓" if has_pair else "-",
                     ("from=%s→to=%s｜块右上角=材料原述变化幅度 delta_pct=%s（%s）｜"
                      "rel_pct=%s（自算 |Δ|/原值，仅供核对）｜柱高各指标各自标尺"
                      % (m["from"], m["to"], amp, m.get("delta_how"), m.get("rel_pct")))
                     if has_pair else
                     "单值指标不做柱：没有第二个态可对照，画柱会被读成「做过比较」"])
    if not rows:
        rows.append(["无", "无", "无", "", "", "", "", "材料未给出「数值+单位」，不做编码"])
    core.write_csv(os.path.join(out, "encoding.csv"),
                   ["channel", "meaning", "item", "value", "raw_number", "color",
                    "mark", "note"], rows)

    # ---- 导出报告
    core.write_text(os.path.join(out, "export_report.md"), _report(model, ck, cv))
    core.write_text(os.path.join(out, "revision_log.md"), _revision(model, ck))

    status = "success" if not unc else "partial"
    core.finalize(ctx, status=status, extra={
        "figures": 1,
        "panel_coverage": ck["panel_coverage"],
        "traceability": ck["traceability"],
        "encoding_channels": 2 if model["metrics"] else 0,
    })


def _report(model, ck, cv):
    lines = ["# 导出与格式检查",
             "",
             "| 项 | 值 | 判定 |", "|---|---|---|",
             "| 画布 | %.0f × %.0f pt | 单页横向，按 1:1 出 PDF |" % (cv.w, cv.h),
             "| SVG | 分层源件，文字为 `<text>` | 可继续编辑 |",
             "| PDF | 拉丁 Times / 汉字 STSong-Light，逐字给真宽 | 字体不依赖读者机器 |",
             "| PNG | 300 dpi | 预览与投稿附图 |",
             "| 最小字号 | %.1f pt | %s |" % (_min_font(cv),
                                              "合格" if not ck["min_font_violation"]
                                              else "不合格"),
             "| 四要素覆盖 | %d / 4 | %s |" % (ck["panel_coverage"],
                                               "齐" if ck["panel_coverage"] == 4
                                               else "缺面板，已记入 uncertainty"),
             "| 可追溯率 | %.3f | %s |" % (ck["traceability"],
                                            "全部图元可回溯" if ck["traceability"] >= 0.999
                                            else "有图元缺来源"),
             "",
             "## 判据",
             "",
             "| 判据 | 计数 |", "|---|---|"]
    for k in ("text_frame_conflicts", "text_overlap", "canvas_overflow",
              "orphan_arrows", "encoding_legend_missing", "number_not_in_source",
              "entity_not_in_source", "min_font_violation"):
        lines.append("| `%s` | %d |" % (k, ck[k]))
    lines += ["", "## 数值编码的口径", "",
              "- 结果面板画的是**前/后对照柱**：左浅灰=处理前（或对照）、右蓝=处理后，"
              "柱高对应材料给出的实测原值；",
              "- 每个指标**各自标尺**（`vmax = max(前, 后)`），因为 MPa / % / PV "
              "三个量纲不能共轴，强行共轴等于在图上做了一次没说明的归一化；",
              "- 柱顶数字 = 材料原值（`number_not_in_source` 逐个数核对过）；"
              "指标行末的 ↑↓ 数字 = 材料原述的变化幅度（`delta_pct`）；",
              "- 材料自己常混用两种幅度口径：`18.6→15.2 MPa，降幅 18.3%` 是相对变化，"
              "`34.5%→46.9%，提高 12.4%` 是百分点差。图上一律照抄原文，"
              "自算的相对变化率（`rel_pct`）另存于 encoding.csv，不覆盖原文口径；",
              "- 只有单值的指标（岩心长度、温度这类）**不画柱**：没有第二个态可对照，"
              "给一个数加上视觉重量会被读成「做过比较」，改在面板里列成 名称—值。",
              "", "## 色彩与可读性", "",
              "- 颜色只编码时态：浅灰 `%s` = 前，蓝 `%s` = 后，不随指标换色；" % (F.BEFORE, F.ACCENT),
              "- 柱下另有「前 / 后」两字，灰度打印与色觉差异下仍可读，"
              "不依赖颜色单独承载信息；",
              "- 图例给的是「色 → 时态」+「柱高 → 原值」+「指标行末 ↑↓ → 变化幅度」三条，"
              "与图上实际用法一一对应。", ""]
    return "\n".join(lines)


def _revision(model, ck):
    rows = ["# 生成与修改记录", "",
            "本文件由 `scripts/run.py` 自动生成，记录这次出图做了什么、"
            "哪些地方按材料降级。", "",
            "| 步骤 | 内容 | 结果 |", "|---|---|---|"]
    rows.append("| 1 | 材料抽取 | %d 条材料记录，正文 %d 字 |"
                % (len(model["sources"]), len(model["title"])))
    rows.append("| 2 | 四要素分桶 | 问题 %d 句 / 方法 %d 句 / 结果 %d 句 / 结论 %d 句 |"
                % tuple(e["count"] for e in model["elements"]))
    rows.append("| 3 | 实体识别 | %d 个 |" % len(model["entities"]))
    rows.append("| 4 | 方法节点 | %d 个 |" % len(model["steps"]))
    rows.append("| 5 | 数值编码 | %d 条 |" % len(model["metrics"]))
    rows.append("| 6 | 结论句 | %s |" % {"stated": "材料原句",
                                         "derived_from_result": "材料无结论句，搬用最强结果句",
                                         "missing": "缺，面板留空"}[
        model["conclusion"]["kind"]])
    rows.append("| 7 | 自检 | 八项判据合计 %d 处问题 |"
                % sum(ck[k] for k in ("text_frame_conflicts", "text_overlap",
                                      "canvas_overflow", "orphan_arrows",
                                      "encoding_legend_missing",
                                      "number_not_in_source",
                                      "entity_not_in_source", "min_font_violation")))
    rows += ["", "未对材料做任何改写：图中的句子都是原句截取，"
                 "`elements.csv` 里逐条给出定位。缺什么就在对应面板留空，不代拟。", ""]
    return "\n".join(rows)


def _min_font(cv):
    sizes = [o["size"] for o in cv.ops if o["op"] == "text"]
    return min(sizes) if sizes else 0.0


if __name__ == "__main__":
    main()
