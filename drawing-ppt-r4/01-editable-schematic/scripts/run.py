#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""科研示意图生成与编辑：材料 → 实体关系模型 → 分层布局 → 可编辑源件 + 合规导出。

产物：
  schematic.svg     可编辑分层源件（文字是真 text，图层按语义分组）
  schematic.pdf     矢量导出（中文可选中、可搜索，不依赖第三方库）
  schematic.png     300dpi 预览（可打印检查）
  figure_model.json 图稿模型（节点/边/分组/图例 + 每条来源定位）
  entities.csv      实体清单（含来源 locator）
  relations.csv     关系清单（含类型、方向、来源 locator）
  legend.csv        图例（由模型中真实出现的类型反推）
  checks.json       自检结果（重叠/溢出/追溯率/图例一致性/导出参数）
  export_report.md  导出合规报告
  revision_log.md   修改记录与待确认项
  result.json       契约键 + 状态 + 产物 + 不确定性
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
import layout as lay
import model as M
import render


def figure_id_of(case, task_text, docs):
    for k in ("figure_id", "case_id", "id"):
        v = case.get(k) if isinstance(case, dict) else None
        if v:
            return str(v)
    m = re.search(r"(fig(?:ure)?\s*\d+|[A-Za-z]+\d+-fig\d+)", task_text or "", re.I)
    return m.group(1) if m else (docs[0]["name"] if docs else "figure")


def title_of(case, task_text):
    if isinstance(case, dict):
        for k in ("title", "figure_title", "name"):
            if case.get(k):
                return str(case[k])
    for line in (task_text or "").split("\n"):
        line = line.strip("# ").strip()
        if 6 <= len(line) <= 60:
            return line
    return "科研示意图"


def main():
    args = core.main_args()
    ctx = core.bootstrap(args, "科研示意图")
    out, unc = ctx["out"], ctx["unc"]
    docs, blocks = ctx["docs"], ctx["blocks"]

    fig_id = figure_id_of(ctx["case"], ctx["task_text"], docs)
    title = title_of(ctx["case"], ctx["task_text"])

    # ---------- 1. 结构化材料 → 实体/关系
    tables = M.read_tables(docs)
    nodes, edges, groups = M.from_tables(tables)
    # ---------- 2. 文本块 → 关系（补充结构化表里没有的）
    # 文本侧只在"没有实体表"时才放宽词表：有表以表为准，放宽容易造出假边
    t_edges = M.from_text(blocks, extended=not nodes)
    if t_edges:
        edges.extend(t_edges)
    if not nodes and not edges:
        unc.append("材料中既未识别出实体表，也未从文本中抽到实体—关系；图稿仅含标题与图例空表")
    nodes, edges, groups = M.merge(nodes, edges, groups)
    if M.LAST_DROPPED:
        unc.append("以下文本关系未匹配到材料中的已知实体，已丢弃不画：%s"
                   % "；".join(M.LAST_DROPPED[:8]))

    mdl = M.build_model(nodes, edges, groups, figure_id=fig_id, title=title)
    issues, warns = M.audit(mdl)
    unc.extend(warns)

    # ---------- 3. 布局
    geo = lay.layout(mdl, font=13)
    bad_overlap = lay.overlaps(geo)
    bad_fit = lay.text_fits(geo)
    bad_label = lay.text_overlap(geo)
    bad_chrome = lay.chrome_overlap(geo)
    bad_text = lay.text_frame(geo)          # 文字压框（含贴边）——硬伤，必须为 0
    bad_canvas = lay.canvas_overflow(geo)   # 被画布边界裁掉的文字——硬伤，必须为 0

    # ---------- 4. 渲染
    svg_txt = render.svg(mdl, geo)
    core.note_write(ctx, "schematic.svg", svg_txt)
    pdf_bytes = render.pdf(mdl, geo)
    with open(os.path.join(out, "schematic.pdf"), "wb") as f:
        f.write(pdf_bytes)
    png_bytes, png_how = render.png_raster(mdl, geo, dpi=300)
    if not png_bytes:
        png_bytes, png_how = render.png_from_pdf(pdf_bytes, dpi=300)
    if png_bytes:
        with open(os.path.join(out, "schematic.png"), "wb") as f:
            f.write(png_bytes)
    else:
        unc.append("PNG 预览未能生成（无可用 CJK 字体且无 pymupdf）；SVG/PDF 仍可编辑可用")

    # ---------- 5. 清单与自检
    core.write_json(os.path.join(out, "figure_model.json"), mdl)
    core.write_csv(os.path.join(out, "entities.csv"),
                   ["id", "label", "type", "group", "source", "file"],
                   [[n["id"], n["label"], n.get("type", ""), n.get("group", ""),
                     n.get("source", ""), n.get("file", "")] for n in mdl["nodes"]])
    core.write_csv(os.path.join(out, "relations.csv"),
                   ["from", "to", "type", "label", "source", "file"],
                   [[e["from"], e["to"], e["type"], e.get("label", ""),
                     e.get("source", ""), e.get("file", "")] for e in mdl["edges"]])
    core.write_csv(os.path.join(out, "legend.csv"),
                   ["key", "label", "color", "dash", "head"],
                   [[l["key"], l["label"], l["color"], l.get("dash", ""), l["head"]]
                    for l in mdl["legend"]])

    trace = M.traceability(mdl)
    svg_text_nodes = len(re.findall(r"<text\b", svg_txt))
    checks = {
        "nodes": len(mdl["nodes"]), "edges": len(mdl["edges"]),
        "groups": len(mdl["groups"]), "legend_items": len(mdl["legend"]),
        "back_edges": geo["back_edges"],
        "node_overlaps": len(bad_overlap), "overlap_pairs": bad_overlap[:10],
        "text_overflow_nodes": len(bad_fit), "overflow_ids": bad_fit[:10],
        "label_overlaps": len(bad_label), "label_overlap_items": bad_label[:10],
        "chrome_overlaps": len(bad_chrome), "chrome_overlap_items": bad_chrome[:10],
        "text_frame_conflicts": len(bad_text), "text_frame_items": bad_text[:10],
        "canvas_overflow": len(bad_canvas), "canvas_overflow_items": bad_canvas[:10],
        "traceability": round(trace, 4),
        "legend_matches_used_types": not issues or all("图例" not in i for i in issues),
        "legend_style_unique": len({(l["color"], l.get("dash", ""), l["head"])
                                    for l in mdl["legend"]}) == len(mdl["legend"]),
        "svg_text_elements": svg_text_nodes,
        "svg_selectable_text": svg_text_nodes > 0,
        "pdf_bytes": len(pdf_bytes), "png_source": png_how,
        "canvas": [geo["width"], geo["height"]],
    }
    core.write_json(os.path.join(out, "checks.json"), checks)

    # ---------- 6. 导出合规报告
    R = ["# 导出合规报告", "",
         "## 一、导出件", "",
         "| 文件 | 类型 | 说明 |", "|---|---|---|",
         "| schematic.svg | 可编辑源件 | 矢量、文字为 `<text>`（可选中可改字）、按语义分层："
         "`layer-title/groups/edges/nodes/labels/legend` |",
         "| schematic.pdf | 矢量导出 | Type0/STSong-Light，中文可选中可搜索；未嵌字体，"
         "以横向缩放补偿宽度，换机不串版 |",
         "| schematic.png | 位图预览 | %s，用于印刷尺寸与肉眼检查 |" % (png_how or "未生成"), "",
         "## 二、检查项", "",
         "| 检查 | 结果 | 判据 |", "|---|---|---|",
         "| 节点重叠 | %d 对 | 必须为 0（重叠=图面硬伤） |" % len(bad_overlap),
         "| 文字溢出 | %d 个 | 必须为 0（折行后每行宽度 ≤ 盒宽） |" % len(bad_fit),
         "| 边标签压节点 | %d 处 | 必须为 0 |" % len(bad_label),
         "| 标题/图例压图形 | %d 处 | 必须为 0（先留标题带、图例带，再摆节点） |" % len(bad_chrome),
         "| 文字压/贴框线 | %d 处 | 必须为 0（净空 ≥%.0fpt，文字绝不压框） |"
         % (len(bad_text), lay.TEXT_CLEAR),
         "| 图例样式唯一 | %s | 每类关系在(颜色,线型,头型)上互不相同 |"
         % ("通过" if checks["legend_style_unique"] else "不通过"),
         "| 元素可追溯 | %.0f%% | 每个实体/关系都带 `文件#定位` |" % (trace * 100),
         "| 图例一致 | %s | 图例项 === 图中实际使用的关系类型 |" % ("通过" if checks["legend_matches_used_types"] else "不通过"),
         "| 文字可选 | SVG %d 个 `<text>` | 不是路径、不是位图 |" % svg_text_nodes, "",
         "## 三、尺寸与色彩", "",
         "- 画布：%d × %d px（72dpi 基准），PNG 按 300dpi 输出；" % (geo["width"], geo["height"]),
         "- 色彩：纯 RGB，无 CMYK 依赖；线宽 1.5–1.7pt，缩到单栏宽（85mm）仍可辨；",
         "- 字体：SVG 声明 `Noto Sans SC / Source Han Sans SC / 微软雅黑` 回退链，"
         "PDF 用 STSong-Light，均不绑死单一字体。", "",
         "## 四、已知限制", "",
         "- PDF 未嵌入字体（体积考虑），若目标期刊强制嵌字，请用 SVG 在 Illustrator/Inkscape 另存为嵌入版；",
         "- 圆角矩形在 PDF 中退化为直角（PDF 需 arc 指令，当前未实现，视觉差异 <1px）；",
         "- 同一对实体的多条关系只保留第一条，避免重叠线；如需多条请拆分中间节点。"]
    core.note_write(ctx, "export_report.md", "\n".join(R))

    # ---------- 7. 修改记录
    rl = ["# 修改记录", "",
          "| 项 | 位置 | 动作 | 来源/依据 | 待人工确认 |", "|---|---|---|---|---|",
          "| 实体抽取 | entities.csv | %d 个实体 | 材料结构化表 + 文本规则 | 合并同义实体需人工确认 |" % len(mdl["nodes"]),
          "| 关系抽取 | relations.csv | %d 条关系（%d 类） | 同上 | `associate` 类为未判明，需确认 |"
          % (len(mdl["edges"]), len(mdl["legend"])),
          "| 方向判定 | figure_model.json | 箭头方向 = 材料中的主语→宾语 | 文本规则按关系词前后取名词短语 | 被动句需复核 |",
          "| 布局 | schematic.svg | 分层布局，回边 %d 条绕行 | 最长路径分层 | 密集图需调整层距 |" % geo["back_edges"],
          "| 导出 | schematic.pdf | 矢量、文字未转曲 | 保证可编辑 | 期刊要求嵌字时需另存 |"]
    core.note_write(ctx, "revision_log.md", "\n".join(rl))

    # ---------- 8. 收口
    if bad_overlap:
        issues.append("存在 %d 对节点重叠，已记录在 checks.json" % len(bad_overlap))
    if bad_fit:
        issues.append("存在 %d 个节点文字溢出" % len(bad_fit))
    if bad_label:
        issues.append("存在 %d 处边标签压节点" % len(bad_label))
    if bad_chrome:
        issues.append("存在 %d 处标题/图例与图形重叠" % len(bad_chrome))
    if bad_text:
        issues.append("存在 %d 处文字贴/压框线（净空 <%.0fpt）" % (len(bad_text), lay.TEXT_CLEAR))
    if bad_canvas:
        issues.append("存在 %d 处文字/元素被画布边界裁切" % len(bad_canvas))
    if trace < 0.95:
        issues.append("元素可追溯率 %.0f%% 低于 95%%" % (trace * 100))
    if issues:
        unc.extend(issues)

    mapping = {
        "schematic.svg": "schematic.svg", "figure.svg": "schematic.svg",
        "diagram.svg": "schematic.svg", "figure_model.json": "figure_model.json",
        "entities.csv": "entities.csv", "relations.csv": "relations.csv",
        "legend.csv": "legend.csv", "checks.json": "checks.json",
        "export_report.md": "export_report.md", "schematic.pdf": "schematic.pdf",
        "schematic.png": "schematic.png", "preview.png": "schematic.png",
    }
    status = "partial" if unc else "success"
    if not mdl["nodes"]:
        status = "cannot_determine"
    core.finalize(ctx, mapping=mapping, status=status, extra={"checks": checks})


if __name__ == "__main__":
    main()
