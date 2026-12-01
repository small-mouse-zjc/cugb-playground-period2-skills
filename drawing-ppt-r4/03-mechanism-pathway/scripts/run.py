#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生物机制图与通路图：材料 → 实体/边模型 → 区室布局 → 三渲染 → 逐条自检。

产物（写 /app/output）：
  pathway.svg / .pdf / .png   可编辑源件、矢量导出、300dpi 预览
  pathway_model.json          实体/边/编码/图例（每条带来源定位）
  entities.csv / edges.csv    实体清单、边清单（可直接进补充材料）
  encoding.csv                颜色/线宽编码到数据值的映射
  checks.json / checks.csv    文字净空、区室、方向、图例、命名、可追溯率
  export_report.md            导出合规与读图说明
  revision_log.md             做了什么决定、哪些要人工确认
  result.json                 契约键 + 状态 + 不确定性
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
import emit
import naming
import pathway as P
import textkit as T


def figure_id_of(case, task_text):
    for k in ("figure_id", "case_id", "id"):
        v = case.get(k) if isinstance(case, dict) else None
        if v:
            return str(v)
    return "pathway"


def title_of(case, task_text, model):
    for k in ("title", "figure_title"):
        if isinstance(case, dict) and case.get(k):
            return T.chem(str(case[k]))
    import re
    m = re.search(r"(?:^|\n)\s*#?\s*(?:图\s*)?(Figure\s*\d+[^\n]{0,40})", task_text or "")
    if m:
        return T.chem(m.group(1).strip())
    ents = [e["display"] for e in model["entities"]][:3]
    return T.chem("机制图：" + "、".join(ents)) if ents else "机制图"


def subtitle_of(ents):
    sps = naming.species_note(ents)
    if len(sps) > 1:
        return "物种标注：" + "、".join(sps) + "（基因斜体、蛋白正体，未标注处按原文处理）"
    if sps:
        return {"human": "物种：人类 Homo sapiens", "mouse": "物种：小鼠 Mus musculus",
                "rat": "物种：大鼠 Rattus norvegicus"}.get(sps[0], "")
    return ""


def main():
    args = core.main_args()
    ctx = core.bootstrap(args, "生物机制图")
    out, unc = ctx["out"], ctx["unc"]
    docs = ctx["docs"]

    fid = figure_id_of(ctx["case"], ctx["task_text"])
    ents, edges, dropped, species = P.build(docs, ctx["blocks"], ctx["task_text"], fid)

    model = {"figure_id": fid, "entities": ents, "edges": edges,
             "encoding": {}, "title": "", "subtitle": "", "notes": []}
    model["title"] = title_of(ctx["case"], ctx["task_text"], model)
    model["subtitle"] = subtitle_of(ents)
    emit.prepare(model)

    issues, warns = P.audit(model)
    unc.extend(issues)
    model["notes"].extend(warns)

    geo, how, ck = emit.render_all(model, out)
    ck = dict(ck)
    ck.update({"figure_id": fid, "chart_type": "biological_pathway",
               "species": species, "dropped_text_relations": dropped[:10]})

    if not ck["clearance_conflicts"]:
        pass
    else:
        unc.append("文字压框/贴框 %d 处（硬伤）" % ck["clearance_conflicts"])
    if ck["edges_through_nodes"]:
        unc.append("连线穿节点 %d 处" % ck["edges_through_nodes"])
    unc.extend(ck["compartment_issues"])
    if ck["direction"]["back"]:
        model["notes"].append("回边 %d 条（反馈环，走带间通道，不与正向通路混线）：%s"
                              % (ck["direction"]["back"],
                                 "、".join(ck["direction"]["back_edges"][:3])))
    unc.extend(ck["legend_issues"])
    unc.extend(ck["naming_issues"])

    # 丢弃分两种：一边是真实体（可能是条真关系，只是句子没读全）→ 说出来；
    # 两边都不是实体（"……的启动子结合并…转录"这种句子片段）→ 只登记，不算问题。
    hard_drop = [x for x in dropped if x.get("partial")]
    soft_drop = [x for x in dropped if not x.get("partial")]
    if hard_drop:
        unc.append("文本里的关系有一端对不上实体、已丢弃 %d 条（不用假实体凑数）"
                   % len(hard_drop))
    if soft_drop:
        model["notes"].append("另有 %d 处句子片段没解析出实体对（不影响图面，已登记）"
                              % len(soft_drop))

    emit.save_model(model, out)
    emit.save_tables(model, out, ck)
    core.write_text(os.path.join(out, "export_report.md"),
                    _report(model, geo, ck, how))
    core.write_text(os.path.join(out, "revision_log.md"), _revlog(model, ck, unc))

    status = "success" if not unc else "partial"
    if not ents:
        status = "cannot_determine"
        core.write_json(os.path.join(out, "checks.json"),
                        {"fatal": "no_entities", "reasons": unc or ["材料里没有可识别的实体"]})
    core.finalize(ctx, mapping=CONTRACT, status=status,
                  extra={"checks": ck, "notes": model.get("notes"),
                         "encoding": model["encoding"]})


CONTRACT = {"pathway.svg": "pathway.svg", "schematic.svg": "pathway.svg",
            "mechanism.svg": "pathway.svg", "figure.svg": "pathway.svg",
            "pathway.pdf": "pathway.pdf", "figure.pdf": "pathway.pdf",
            "pathway.png": "pathway.png", "figure.png": "pathway.png",
            "preview.png": "pathway.png", "pathway_model.json": "pathway_model.json",
            "checks.json": "checks.json", "checks.csv": "checks.csv",
            "entities.csv": "entities.csv", "edges.csv": "edges.csv",
            "encoding.csv": "encoding.csv", "export_report.md": "export_report.md",
            "revision_log.md": "revision_log.md"}


def _report(model, geo, ck, how):
    L_ = []
    a = L_.append
    a("# 导出与读图说明\n")
    a("## 1. 图面参数\n")
    a("| 项 | 值 |\n|---|---|")
    a("| 画布 | %.0f × %.0f pt |" % (geo["width"], geo["height"]))
    a("| 区室带 | %s |" % " → ".join(ck["bands"]))
    a("| 实体 / 边 | %d / %d |" % (ck["entities"], ck["edges"]))
    a("| PNG | 300dpi（%s），长边约 %d px" % (how, int(max(geo["width"], geo["height"]) * 300 / 72)))
    a("| PDF | 矢量，Type0/STSong-Light 不嵌字体，中文可选中 |")
    a("| SVG | 分层（compartments / edges / nodes / title / legend），文字是真 `<text>` |")
    a("\n## 2. 编码与图例\n")
    if model["encoding"].get("expr"):
        a("- 节点填充 = 表达量 log2FC（%.2f ~ %.2f），发散色阶以 0 为中点"
          % (model["encoding"]["expr_min"], model["encoding"]["expr_max"]))
    else:
        a("- 节点填充为白色：材料里没有可用的表达量数据，**没有**用颜色编码任何数值。")
    if model["legend"]["widths"]:
        a("- 线宽 = 证据强度（强/中/弱），逐条对应 `edges.csv` 的 evidence 列")
    else:
        a("- 线宽固定：材料里没有分级的证据强度")
    a("- 端点、颜色、线型、徽章 = 关系类型，图例只列图上真用到的 %d 类"
      % len(model["legend"]["relations"]))
    a("- 形状 = 实体类别：基因方角、蛋白圆角、受体双线框、表型胶囊")
    a("\n## 3. 自检结果\n")
    a("| 检查 | 结果 |\n|---|---|")
    a("| 文字压框（净空 ≥5pt） | **%d** |" % ck["clearance_conflicts"])
    a("| 连线穿节点 | **%d** |" % ck["edges_through_nodes"])
    a("| 区室错误 | %d |" % len(ck["compartment_issues"]))
    a("| 图例一致 | %s |" % ("OK" if not ck["legend_issues"] else "不一致"))
    a("| 命名规范（基因斜体/蛋白正体） | %s |"
      % ("OK" if not ck["naming_issues"] else "有问题"))
    a("| 可追溯率 | %.0f%% |" % (ck["traceability"] * 100))
    a("\n## 4. 读图前提（写正文时要交代）\n")
    if ck["direction"]["back"]:
        a("- 图中有 %d 条回边（反馈环），走带间通道，不与正向通路混在一起。"
          % ck["direction"]["back"])
    a("- 边只表达材料里写明的调控关系；材料没写的方向不画，缺的记在 revision_log 里。")
    a("- 基因符号按 HGNC 惯例斜体、蛋白正体；物种见副标题。")
    a("- 区室带自上而下 = 细胞外 → 细胞膜 → 细胞质 → 细胞核 → 表型；"
      "表型单独成带，因为它不是「位置」而是「结果」。")
    return "\n".join(L_) + "\n"


def _revlog(model, ck, unc):
    L_ = ["# 修改记录与待确认项\n", "## 做了哪些决定\n"]
    a = L_.append
    for n in model.get("notes") or []:
        a("- " + str(n))
    if model["encoding"].get("expr"):
        a("- 节点填充按表达量上色（发散色阶，0 为中点），避免「红蓝各代表什么」靠猜")
    else:
        a("- 材料无表达量数据，节点保持白底：不编数据")
    a("- 表型/细胞类型单独成带：把「肌成纤维细胞活化」画在核内，读者会以为它是核内分子")
    a("\n## 待人工确认\n")
    for d in ck.get("dropped_text_relations") or []:
        a("- 文本关系未对上实体，已丢弃：%s" % (d.get("dropped") if isinstance(d, dict) else d))
    if not unc:
        a("- 无")
    for u in unc:
        a("- " + str(u))
    return "\n".join(L_) + "\n"


if __name__ == "__main__":
    main()
