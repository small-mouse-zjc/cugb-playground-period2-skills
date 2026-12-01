#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""保源编辑：在已生成的图稿模型上改标签、改关系类型、挪位置、加图注，再整张重渲染。

为什么改**模型**而不是改 SVG 文本：
SVG 是渲染产物，直接改字符串会让图与 `figure_model.json` / `entities.csv` 脱钩，
下一次重跑又被覆盖——那正是"改一个标签就要整张重画"的另一种形态。
改模型则相反：改完能重渲染、能追溯改了什么、原稿还能逐条回放。

用法：
    python scripts/edit.py --model /app/output/figure_model.json \
                           --ops ops.json --out /app/output/edit1

ops.json（数组，按顺序执行，逐条写入 patch.jsonl）：
    {"op":"rename_node","target":"CO₂ 注入","value":"CO₂ 注入（80 ℃）","reason":"补温度条件"}
    {"op":"rename_edge","from":"高岭石生成","to":"孔隙度上升","value":"抑制（强）","reason":"补强度"}
    {"op":"set_type","from":"碳酸","to":"长石溶蚀","value":"inhibit","reason":"原文为抑制"}
    {"op":"move","target":"碳酸盐沉淀","dx":0,"dy":-20,"reason":"拉开与标签距离"}
    {"op":"caption","value":"图 3  CO₂-水-岩相互作用对储层孔隙结构的调控。","reason":"补图注"}

`target` 也可以用节点 id（N1/N2…）。每条操作都留 before/after，写进 patch.jsonl 与 edit_result.json。
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layout as lay
import model as M
import render

OPS = ("rename_node", "rename_edge", "set_type", "move", "caption")


def load_json(p, default=None):
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def dump_json(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def find_node(mdl, key):
    for n in mdl["nodes"]:
        if n["id"] == key or n["label"] == key:
            return n
    # 宽松匹配：包含关系取最长
    cands = [n for n in mdl["nodes"] if key and (key in n["label"] or n["label"] in key)]
    return max(cands, key=lambda n: len(n["label"])) if cands else None


def find_edge(mdl, a, b):
    for e in mdl["edges"]:
        if (e.get("from") == a and e.get("to") == b) or \
           (e.get("src") == a and e.get("dst") == b):
            return e
    return None


def apply_ops(mdl, ops):
    """逐条执行，返回 (patch 记录, 未执行原因)。任何一条失败都不影响其他条。"""
    patch, skipped = [], []
    mdl.setdefault("overrides", {})
    for i, op in enumerate(ops, 1):
        kind = (op.get("op") or "").strip()
        rec = {"seq": i, "op": kind, "reason": op.get("reason", ""),
               "source": op.get("source", "manual-edit"), "applied": False,
               "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if kind not in OPS:
            rec["error"] = "未知操作 %r（支持：%s）" % (kind, ", ".join(OPS))
            skipped.append(rec)
            patch.append(rec)
            continue

        if kind == "rename_node":
            node = find_node(mdl, op.get("target"))
            if not node:
                rec["error"] = "找不到实体 %r" % op.get("target")
            else:
                rec["target"], rec["before"] = node["label"], node["label"]
                node["label"] = op.get("value") or node["label"]
                # 关系里的 from/to 也要跟着改，否则边会断
                for e in mdl["edges"]:
                    if e.get("from") == rec["before"]:
                        e["from"] = node["label"]
                    if e.get("to") == rec["before"]:
                        e["to"] = node["label"]
                rec["after"] = node["label"]
                rec["applied"] = True

        elif kind == "rename_edge":
            e = find_edge(mdl, op.get("from"), op.get("to"))
            if not e:
                rec["error"] = "找不到关系 %s→%s" % (op.get("from"), op.get("to"))
            else:
                rec["target"] = "%s→%s" % (e["from"], e["to"])
                rec["before"] = e.get("label", "")
                e["label"] = op.get("value") or e.get("label", "")
                rec["after"] = e["label"]
                rec["applied"] = True

        elif kind == "set_type":
            e = find_edge(mdl, op.get("from"), op.get("to"))
            val = (op.get("value") or "").strip()
            if not e:
                rec["error"] = "找不到关系 %s→%s" % (op.get("from"), op.get("to"))
            elif val not in M.REL_TYPES:
                rec["error"] = "未知关系类型 %r（可选：%s）" % (val, ", ".join(M.REL_TYPES))
            else:
                rec["target"] = "%s→%s" % (e["from"], e["to"])
                rec["before"] = e.get("type")
                e["type"] = val
                e["label"] = M.REL_TYPES[val].get("short") or M.REL_TYPES[val]["zh"]
                rec["after"] = val
                rec["applied"] = True
                # 类型变了，图例必须跟着变——图例是从模型反推的，这里重算
                mdl["legend"] = rebuild_legend(mdl)

        elif kind == "move":
            node = find_node(mdl, op.get("target"))
            if not node:
                rec["error"] = "找不到实体 %r" % op.get("target")
            else:
                dx, dy = float(op.get("dx") or 0), float(op.get("dy") or 0)
                cur = mdl["overrides"].get(node["id"]) or {"dx": 0.0, "dy": 0.0}
                mdl["overrides"][node["id"]] = {"dx": cur["dx"] + dx, "dy": cur["dy"] + dy}
                rec["target"] = node["label"]
                rec["before"] = [round(cur["dx"], 1), round(cur["dy"], 1)]
                rec["after"] = [round(cur["dx"] + dx, 1), round(cur["dy"] + dy, 1)]
                rec["applied"] = True

        elif kind == "caption":
            rec["before"] = mdl.get("caption", "")
            mdl["caption"] = op.get("value") or ""
            rec["after"] = mdl["caption"]
            rec["applied"] = True

        (patch if rec["applied"] else skipped).append(rec)
    return patch, skipped


def rebuild_legend(mdl):
    order = ["activate", "inhibit", "contain", "flow", "temporal", "associate"]
    used = {e["type"] for e in mdl["edges"]}
    out = []
    for t in [x for x in order if x in used] + sorted(used - set(order)):
        spec = M.REL_TYPES.get(t, M.REL_TYPES["associate"])
        out.append({"key": t, "label": spec["zh"], "color": spec["color"],
                    "dash": spec["dash"] or "", "head": spec["head"]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="figure_model.json")
    ap.add_argument("--ops", required=True, help="ops.json（操作数组）")
    ap.add_argument("--out", required=True, help="编辑后产物的输出目录")
    ap.add_argument("--font", type=int, default=13)
    a = ap.parse_args()

    mdl = load_json(a.model)
    if not isinstance(mdl, dict) or "nodes" not in mdl:
        print(json.dumps({"status": "cannot_determine",
                          "error": "模型文件不可读或缺 nodes: %s" % a.model},
                         ensure_ascii=False))
        return 2
    ops = load_json(a.ops, default=[])
    if not isinstance(ops, list):
        print(json.dumps({"status": "cannot_determine", "error": "ops 必须是数组"},
                         ensure_ascii=False))
        return 2

    issues, _warn = M.audit(mdl)
    patch, skipped = apply_ops(mdl, ops)

    out = a.out
    os.makedirs(out, exist_ok=True)
    # 改完先复核：改坏了要当场发现，而不是等出图
    issues2, _w = M.audit(mdl)
    geo = lay.layout(mdl, font=a.font)
    bad = (lay.overlaps(geo) + lay.text_fits(geo) + lay.text_overlap(geo)
           + lay.chrome_overlap(geo) + lay.text_frame(geo))

    svg_txt = render.svg(mdl, geo)
    with open(os.path.join(out, "schematic.svg"), "w", encoding="utf-8", newline="\n") as f:
        f.write(svg_txt if svg_txt.endswith("\n") else svg_txt + "\n")
    pdf_bytes = render.pdf(mdl, geo)
    with open(os.path.join(out, "schematic.pdf"), "wb") as f:
        f.write(pdf_bytes)
    png_bytes, how = render.png_raster(mdl, geo, dpi=300)
    if not png_bytes:
        png_bytes, how = render.png_from_pdf(pdf_bytes, dpi=300)
    if png_bytes:
        with open(os.path.join(out, "schematic.png"), "wb") as f:
            f.write(png_bytes)

    dump_json(os.path.join(out, "figure_model.json"), mdl)
    with open(os.path.join(out, "patch.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in patch:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    status = "success"
    unc = []
    if skipped:
        status = "partial"
        unc.append("%d 条操作未执行，原因见 patch.jsonl" % len(skipped))
    if bad:
        status = "partial"
        unc.append("编辑后出现 %d 处几何硬伤：%s" % (len(bad), "; ".join(map(str, bad[:6]))))
    if issues2:
        status = "partial"
        unc.append("编辑后模型审计未过：%s" % "; ".join(issues2[:4]))

    res = {"tool": "edit.py", "base_model": os.path.basename(a.model),
           "status": status, "ops_total": len(ops),
           "ops_applied": len([p for p in patch if p.get("applied")]),
           "ops_skipped": len(skipped),
           "checks": {"node_overlaps": len(lay.overlaps(geo)),
                      "text_overflow": len(lay.text_fits(geo)),
                      "label_overlaps": len(lay.text_overlap(geo)),
                      "chrome_overlaps": len(lay.chrome_overlap(geo)),
                      "text_frame_conflicts": len(lay.text_frame(geo)),
                      "legend_items": len(mdl.get("legend") or []),
                      "canvas": [geo["width"], geo["height"]],
                      "png_source": how},
           "artifacts": ["schematic.svg", "schematic.pdf", "schematic.png",
                         "figure_model.json", "patch.jsonl"],
           "uncertainties": unc}
    dump_json(os.path.join(out, "edit_result.json"), res)
    print(json.dumps({"status": status, "applied": res["ops_applied"],
                      "skipped": len(skipped), "canvas": res["checks"]["canvas"],
                      "uncertainties": len(unc)}, ensure_ascii=False))
    return 0 if status == "success" else 0


if __name__ == "__main__":
    sys.exit(main())
