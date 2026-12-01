#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改图：只改 `pathway_model.json`，改完整份重算几何并重跑全部检查。

为什么不手改 SVG：挪一个节点会牵动区室带高度、走线通道、图例行数、文字净空四件事，
手改必然顾此失彼；重算一遍才保证"改完的图和刚生成的图一样干净"。

用法：
    python scripts/edit.py --out <产出目录> --ops ops.json [--input /input]

支持的操作（写进 patch.jsonl，含改前/改后/依据）：

| op | 参数 | 说明 |
|---|---|---|
| set_title | text | 图标题 |
| set_subtitle | text | 副标题（物种/区室说明）；空串 = 去掉 |
| rename | id 或 label, display | 改显示名（基因自动斜体、蛋白正体按 kind 重判） |
| set_kind | id 或 label, kind | 改实体类别（gene/protein/receptor/phenotype…），形状与斜体跟着变 |
| set_compartment | id 或 label, compartment | 改区室（extracellular/membrane/cytosol/nucleus/phenotype） |
| set_expr | id 或 label, value | 改表达量 log2FC；null = 去掉这个实体的填色 |
| add_edge | from, to, relation, evidence | 加一条边（端点必须已存在，不自动造实体） |
| remove_edge | from, to, relation | 删一条边（可只给 from/to） |
| set_evidence | from, to, evidence | 改证据强度（线宽随之变） |
| note | text | 只进 revision_log，不改图 |

改不动的操作**报原因并跳过**，不静默吞掉。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core
import emit
import layout as L
import naming
import pathway as P


def _find(model, key):
    """按 id / label / display 找实体，大小写不敏感；找不到返回 None。"""
    k = (key or "").strip()
    if not k:
        return None
    for e in model["entities"]:
        if k in (e["id"], e["label"], e["display"]):
            return e
    low = k.lower()
    for e in model["entities"]:
        if low in (e["id"].lower(), e["label"].lower(), e["display"].lower()):
            return e
    return None


def _edge_of(model, a, b, rtype=None):
    for e in model["edges"]:
        if e["src"] == a["id"] and e["dst"] == b["id"]:
            if rtype is None or e["type"] == rtype:
                return e
    return None


def _restyle(model, ent, keep_display=False):
    """改过类别/物种后按命名规范重判一次：基因斜体、蛋白正体。

    `keep_display=True` 用于 rename：显示名是用户明确给的，不许被规范化改写，
    只重判斜体（把基因改成蛋白时，斜体必须去掉）。
    """
    text, italic = naming.style_of(ent["label"], ent["kind"], ent.get("species") or "human")
    if not keep_display:
        ent["display"] = text
    ent["italic"] = italic
    return ent


def apply_op(model, op, log):
    """返回 (是否生效, 说明)。"""
    kind = (op.get("op") or op.get("type") or "").strip()

    if kind == "note":
        log.append({"op": kind, "text": op.get("text") or ""})
        model.setdefault("notes", []).append(op.get("text") or "")
        return True, "已记入 revision_log"

    if kind == "set_title":
        before = model.get("title")
        model["title"] = (op.get("text") or "").strip()
        log.append({"op": kind, "before": before, "after": model["title"]})
        return True, "标题已改"

    if kind == "set_subtitle":
        before = model.get("subtitle")
        model["subtitle"] = (op.get("text") or "").strip()
        log.append({"op": kind, "before": before, "after": model["subtitle"]})
        return True, "副标题已改"

    if kind in ("rename", "set_kind", "set_compartment", "set_expr"):
        ent = _find(model, op.get("id") or op.get("label") or op.get("name"))
        if not ent:
            return False, "找不到实体 %r" % (op.get("id") or op.get("label"))
        before = {k: ent.get(k) for k in ("display", "kind", "compartment", "expr", "italic")}
        keep = False
        if kind == "rename":
            d = (op.get("display") or op.get("text") or "").strip()
            if not d:
                return False, "新显示名为空"
            ent["display"] = d
            keep = True
        elif kind == "set_kind":
            k = (op.get("kind") or op.get("value") or "").strip()
            if k not in naming.KINDS:
                return False, "未知类别 %r（可用：%s）" % (k, "/".join(sorted(naming.KINDS)))
            ent["kind"] = k
        elif kind == "set_compartment":
            c = (op.get("compartment") or op.get("value") or "").strip()
            if c not in L.BAND_ORDER:
                return False, "未知区室 %r（可用：%s）" % (c, "/".join(L.BAND_ORDER))
            ent["compartment"] = c
        else:
            v = op.get("value", op.get("expr"))
            if v in ("", None):
                ent["expr"] = None
            else:
                try:
                    ent["expr"] = float(v)
                except Exception:
                    return False, "表达量不是数字：%r" % (v,)
        _restyle(model, ent, keep_display=keep)
        after = {k: ent.get(k) for k in ("display", "kind", "compartment", "expr", "italic")}
        log.append({"op": kind, "id": ent["id"], "before": before, "after": after})
        return True, "已改 %s" % ent["id"]

    if kind in ("add_edge", "remove_edge", "set_evidence"):
        a = _find(model, op.get("from") or op.get("src"))
        b = _find(model, op.get("to") or op.get("dst"))
        if not a or not b:
            return False, "端点不存在（from=%r, to=%r）；不自动造实体" % (
                op.get("from"), op.get("to"))
        if a["id"] == b["id"]:
            return False, "自环不画（%s → %s）" % (a["display"], b["display"])
        rtype = (op.get("relation") or op.get("type_name") or "").strip()
        if kind == "add_edge":
            if rtype not in P.REL_TYPES:
                return False, "未知关系 %r（可用：%s）" % (rtype, "/".join(P.REL_TYPES))
            if _edge_of(model, a, b):
                return False, "%s → %s 已存在，未重复添加" % (a["display"], b["display"])
            ev = (op.get("evidence") or "").strip()
            if ev and ev not in P.EVIDENCE:
                return False, "未知证据等级 %r（强=strong/中=moderate/弱=weak）" % ev
            src = op.get("source") or "人工修订（edit.py）"
            model["edges"].append({
                "from": a["label"], "to": b["label"], "src": a["id"], "dst": b["id"],
                "type": rtype, "evidence": ev, "pmid": op.get("pmid") or "",
                "source": src, "label": op.get("label") or ""})
            log.append({"op": kind, "edge": "%s -[%s]-> %s" % (a["display"], rtype, b["display"]),
                        "source": src})
            return True, "已加 %s -[%s]-> %s" % (a["display"], rtype, b["display"])

        e = _edge_of(model, a, b, rtype or None)
        if not e:
            return False, "找不到边 %s → %s%s" % (a["display"], b["display"],
                                              "（%s）" % rtype if rtype else "")
        if kind == "remove_edge":
            model["edges"].remove(e)
            log.append({"op": kind, "edge": "%s -[%s]-> %s" % (a["display"], e["type"],
                                                              b["display"])})
            return True, "已删 %s -[%s]-> %s" % (a["display"], e["type"], b["display"])
        ev = (op.get("evidence") or "").strip()
        if ev not in P.EVIDENCE:
            return False, "未知证据等级 %r" % ev
        before = e.get("evidence")
        e["evidence"] = ev
        log.append({"op": kind, "edge": "%s → %s" % (a["display"], b["display"]),
                    "before": before, "after": ev})
        return True, "证据强度 %s → %s" % (before or "未标注", ev)

    return False, "未知操作 %r" % kind


def main():
    argv = sys.argv[1:]
    out = "."
    ops_path = None
    for i, a in enumerate(argv):
        if a == "--out":
            out = argv[i + 1]
        elif a == "--ops":
            ops_path = argv[i + 1]
    if not ops_path:
        print(json.dumps({"status": "error", "reason": "缺 --ops ops.json"},
                         ensure_ascii=False))
        return 2

    mp = os.path.join(out, "pathway_model.json")
    if not os.path.isfile(mp):
        print(json.dumps({"status": "error", "reason": "没有 pathway_model.json，先跑 run.py"},
                         ensure_ascii=False))
        return 2
    model = json.load(open(mp, encoding="utf-8"))
    for e in model["entities"]:
        e.setdefault("kind", "protein")
        e.setdefault("species", "human")
    model["edges"] = [e for e in model["edges"]]

    ops = json.load(open(ops_path, encoding="utf-8"))
    if isinstance(ops, dict):
        ops = ops.get("ops") or []
    log, skipped = [], []
    for op in ops:
        ok, msg = apply_op(model, op, log)
        if not ok:
            skipped.append({"op": op.get("op") or op.get("type"), "reason": msg})

    emit.prepare(model)
    issues, warns = P.audit(model)
    model.setdefault("notes", []).extend(warns)

    geo, how, ck = emit.render_all(model, out)
    ck = dict(ck)
    ck.update({"figure_id": model.get("figure_id") or "pathway",
               "chart_type": "biological_pathway", "edited": True,
               "ops_applied": len(log), "ops_skipped": len(skipped)})
    unc = list(issues)
    if ck["clearance_conflicts"]:
        unc.append("改完之后文字压框 %d 处" % ck["clearance_conflicts"])
    if ck["edges_through_nodes"]:
        unc.append("改完之后连线穿节点 %d 处" % ck["edges_through_nodes"])
    unc.extend(ck["compartment_issues"])
    unc.extend(ck["legend_issues"])
    unc.extend(ck["naming_issues"])

    emit.save_model(model, out)
    emit.save_tables(model, out, ck)
    core.write_text(os.path.join(out, "export_report.md"),
                    "# 导出与读图说明（编辑后重出）\n\n"
                    "本目录是在原图模型上应用 `ops.json` 之后**整份重算**的产物，"
                    "不是手改 SVG。\n\n"
                    "| 检查 | 结果 |\n|---|---|\n"
                    "| 应用操作 | %d 条 |\n| 跳过操作 | %d 条 |\n"
                    "| 文字压框（净空 ≥5pt） | **%d** |\n| 连线穿节点 | **%d** |\n"
                    "| 可追溯率 | %.0f%% |\n"
                    % (len(log), len(skipped), ck["clearance_conflicts"],
                       ck["edges_through_nodes"], ck["traceability"] * 100))
    core.write_text(os.path.join(out, "edit_report.md"), _report(log, skipped, ck))
    with open(os.path.join(out, "patch.jsonl"), "w", encoding="utf-8") as f:
        for r in log:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        for r in skipped:
            f.write(json.dumps({"op": r["op"], "skipped": r["reason"]}, ensure_ascii=False) + "\n")

    done = {
        "status": "success" if not unc else "partial",
        "applied": len(log), "skipped": skipped,
        "checks": {k: ck[k] for k in ("clearance_conflicts", "edges_through_nodes",
                                      "traceability")},
        "artifacts": ["pathway.svg", "pathway.pdf", "pathway.png", "pathway_model.json",
                      "patch.jsonl", "edit_report.md", "checks.json"],
        "uncertainties": unc,
    }
    print(json.dumps(done, ensure_ascii=False))
    return 0


def _report(log, skipped, ck):
    L_ = ["# 编辑报告\n", "## 生效的操作\n"]
    if not log:
        L_.append("- 无")
    for r in log:
        if r["op"] == "note":
            L_.append("- note：%s" % r.get("text"))
        elif "edge" in r:
            L_.append("- %s：%s%s" % (r["op"], r["edge"],
                                    "（%s → %s）" % (r.get("before") or "未标注", r["after"])
                                    if r.get("after") else ""))
        else:
            L_.append("- %s：%s（%s → %s）" % (r["op"], r.get("id"),
                                             json.dumps(r.get("before"), ensure_ascii=False),
                                             json.dumps(r.get("after"), ensure_ascii=False)))
    L_.append("\n## 跳过的操作（没做就是没做，不静默吞）\n")
    if not skipped:
        L_.append("- 无")
    for r in skipped:
        L_.append("- %s：%s" % (r.get("op"), r.get("reason")))
    L_.append("\n## 重算后的检查\n")
    L_.append("| 检查 | 结果 |\n|---|---|")
    L_.append("| 文字压框 | %d |" % ck["clearance_conflicts"])
    L_.append("| 连线穿节点 | %d |" % ck["edges_through_nodes"])
    L_.append("| 区室错误 | %d |" % len(ck["compartment_issues"]))
    L_.append("| 图例一致 | %s |" % ("OK" if not ck["legend_issues"] else "不一致"))
    L_.append("| 可追溯率 | %.0f%% |" % (ck["traceability"] * 100))
    L_.append("\n几何是按改后的模型**整份重算**的：节点宽高随新文字重算，"
              "区室带高度、走线通道、图例行数跟着联动，所以不会出现"
              "「文字撑出框」「图例少一行」这类手改才会有的问题。")
    return "\n".join(L_) + "\n"


if __name__ == "__main__":
    sys.exit(main())
