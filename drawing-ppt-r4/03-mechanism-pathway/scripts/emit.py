#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型 → 产物：一次"算死几何 + 三渲染 + 验收 + 写盘"。

`run.py`（首次生成）和 `edit.py`（改完重出）都走这一个出口。
分成两层的原因很实际：编辑如果自己去拼 SVG，改一个节点名就会和
区室带高度、走线通道、图例宽度三处脱钩；只有**整份重算**才保证
"改完的图和刚生成的图一样干净"。
"""

import json
import os

import checks
import core
import layout as L
import pathway as P
import render


def prepare(model):
    """把"边长什么样、图例有几行、编码是什么"重新推一遍（编辑后必须重推）。"""
    model["encoding"] = P.encoding_of(model["entities"])
    for e in model["edges"]:
        spec = dict(P.REL_TYPES.get(e["type"], P.REL_TYPES["indirect"]))
        spec["width"] = P.EVIDENCE.get(e["evidence"], 1.6)
        e["spec"] = spec
    model["legend"] = P.build_legend(model["entities"], model["edges"], model["encoding"])
    return model


def expr_fill(model):
    """把表达量映射成颜色：发散色阶以 0 为中点，蓝下调、红上调。"""
    enc = model.get("encoding") or {}
    if not enc.get("expr"):
        return {}
    lo, hi = enc["expr_min"], enc["expr_max"]
    stops = enc["stops"]
    out = {}
    for e in model["entities"]:
        if e.get("expr") is None:
            continue
        span = max(abs(lo), abs(hi)) or 1.0
        t = max(0.0, min(1.0, 0.5 + 0.5 * (e["expr"] / span)))
        out[e["id"]] = render._lerp_color(stops, t)
    return out


def render_all(model, out):
    """三渲染 + 全部校验；返回 (checks 字典, 失败原因列表, PNG 生成方式)。"""
    geo = L.layout(model)
    for k, c in expr_fill(model).items():
        if k in geo["nodes"]:
            geo["nodes"][k]["fill"] = c

    svg_txt = render.svg(model, geo)
    with open(os.path.join(out, "pathway.svg"), "w", encoding="utf-8") as f:
        f.write(svg_txt)
    with open(os.path.join(out, "pathway.pdf"), "wb") as f:
        f.write(render.pdf(model, geo))
    png, how = render.png_raster(model, geo, dpi=300)
    if png:
        with open(os.path.join(out, "pathway.png"), "wb") as f:
            f.write(png)

    return geo, how, audit(model, geo)


def audit(model, geo):
    """七类判据跑一遍，返回 checks 字典（不含 canvas/bands 之外的统计）。"""
    conf = checks.clearance(geo)
    through = checks.edges_through_nodes(geo)
    comp_bad = checks.compartment_issues(model, geo)
    direction = checks.direction_issues(model, geo)
    leg_bad = checks.legend_issues(model)
    name_bad = checks.naming_issues(model)
    trace = checks.traceability(model)
    enc = model.get("encoding") or {}
    ck = {
        "entities": len(model["entities"]), "edges": len(model["edges"]),
        "clearance_conflicts": len(conf), "clearance_items": conf[:12],
        "edges_through_nodes": len(through), "edge_items": through[:10],
        "compartment_issues": comp_bad, "direction": direction,
        "legend_issues": leg_bad, "naming_issues": name_bad,
        "traceability": round(trace, 4),
        "encoding": {"expr": bool(enc.get("expr")),
                     "expr_range": [enc.get("expr_min"), enc.get("expr_max")],
                     "width_by": "evidence" if model["legend"]["widths"] else "fixed"},
        "canvas": [round(geo["width"], 1), round(geo["height"], 1)],
        "bands": [b["label"] for b in geo["bands"]],
    }
    return ck


def dumpable(model):
    out = dict(model)
    out["edges"] = [{k: v for k, v in e.items() if k != "spec"} for e in model["edges"]]
    out["edge_style"] = {e["type"]: e["spec"] for e in model["edges"]}
    return out


def save_model(model, out):
    with open(os.path.join(out, "pathway_model.json"), "w", encoding="utf-8") as f:
        json.dump(dumpable(model), f, ensure_ascii=False, indent=2)


def save_tables(model, out, ck):
    core.write_text(os.path.join(out, "entities.csv"), ents_csv(model["entities"]))
    core.write_text(os.path.join(out, "edges.csv"), edges_csv(model["edges"]))
    core.write_text(os.path.join(out, "encoding.csv"),
                    enc_csv(model["entities"], model["encoding"], model))
    core.write_json(os.path.join(out, "checks.json"), ck)
    core.write_text(os.path.join(out, "checks.csv"), checks_csv(ck))


def ents_csv(ents):
    rows = ["id,label,display,kind,compartment,species,italic,expr,expr_src,aliases,source"]
    for e in ents:
        rows.append(",".join('"%s"' % str(x).replace('"', "'") for x in [
            e["id"], e["label"], e["display"], e["kind"], e["compartment"], e["species"],
            "yes" if e["italic"] else "no",
            "" if e.get("expr") is None else e["expr"], e.get("expr_src") or "",
            ";".join(e.get("aliases") or []), ";".join(e.get("sources") or [])]))
    return "\n".join(rows) + "\n"


def edges_csv(edges):
    rows = ["type,zh,from,to,evidence,pmid,source"]
    for e in edges:
        rows.append(",".join('"%s"' % str(x).replace('"', "'") for x in [
            e["type"], P.REL_TYPES[e["type"]]["zh"], e["from"], e["to"],
            P.EVIDENCE_ZH.get(e["evidence"], ""), e.get("pmid") or "", e.get("source") or ""]))
    return "\n".join(rows) + "\n"


def enc_csv(ents, encoding, model):
    rows = ["编码维度,取值,图上表现,依据"]
    if encoding.get("expr"):
        rows.append('"节点填充","log2FC %.2f~%.2f","蓝→白→红发散色阶","表达量列"'
                    % (encoding["expr_min"], encoding["expr_max"]))
    for w in model["legend"]["widths"]:
        rows.append('"线宽","%s","%.2fpt"' % (w["label"], w["width"]))
    for r in model["legend"]["relations"]:
        rows.append('"端点/线型","%s","%s%s%s"' % (r["label"], r["head"],
                                                "/虚线" if r["dash"] else "",
                                                "/徽章%s" % r["badge"] if r["badge"] else ""))
    return "\n".join(rows) + "\n"


def checks_csv(ck):
    rows = [("检查项", "结果", "说明")]
    rows.append(("实体数", ck["entities"], ""))
    rows.append(("边数", ck["edges"], ""))
    rows.append(("文字压框", ck["clearance_conflicts"], "必须为 0"))
    rows.append(("连线穿节点", ck["edges_through_nodes"], "必须为 0"))
    rows.append(("区室错误", len(ck["compartment_issues"]), "受体须在膜上、基因须在核内"))
    rows.append(("正向边/回边", "%d/%d" % (ck["direction"]["down"], ck["direction"]["back"]),
                 "回边是反馈环，允许"))
    rows.append(("图例一致", "OK" if not ck["legend_issues"] else "不一致",
                 "; ".join(ck["legend_issues"])))
    rows.append(("命名规范", "OK" if not ck["naming_issues"] else "有问题",
                 "; ".join(ck["naming_issues"])))
    rows.append(("可追溯率", ck["traceability"], "目标 ≥0.95"))
    return "\n".join(",".join('"%s"' % str(c).replace('"', "'") for c in r) for r in rows) + "\n"
