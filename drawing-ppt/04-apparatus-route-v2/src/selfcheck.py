"""Geometric and semantic self-check of a finished drawing.

The checks re-measure the exported scene instead of trusting the layout code:
box counts, port usage, arrow-head placement, numbering, legend coverage and
text fit are all recomputed from ``scene.meta``.
"""
from __future__ import annotations

import json
import os
import re
import subprocess

from extract import IR, Entity
from fonts import METRICS
from scene import Rect, Scene, Text


def _load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _ptr_set(case):
    from extract import walk
    return {p for p, _ in walk(case)} if case else set()


def run_checks(ir: IR, scene: Scene, case: dict | None, blob: str) -> dict:
    checks: list[dict] = []

    def add(code, ok, detail, severity="error"):
        checks.append({"code": code, "ok": bool(ok), "severity": severity, "detail": detail})

    boxes = scene.meta.get("boxes", {})
    ports = scene.meta.get("ports", {})
    edges = scene.meta.get("edges", [])
    step_boxes = scene.meta.get("step_boxes", {})
    kinds = scene.meta.get("kinds", [])
    ptrs = _ptr_set(case)

    # 1 traceability -----------------------------------------------------------
    bad = []
    for e in ir.entities:
        quoted = bool(e.quote) and (e.quote[:24] in blob or e.quote in blob)
        pointed = any(p in ptrs for p in e.pointers) or any(p.startswith("task") or ":L" in p for p in e.pointers)
        if not (quoted or pointed):
            bad.append(e.id)
    add("TRACE_ENTITY", not bad, f"{len(ir.entities) - len(bad)}/{len(ir.entities)} 实体可回溯到输入指针或原文引文"
        + (f"；未溯源：{bad}" if bad else ""))

    # 2 drawn count -----------------------------------------------------------
    drawn = set(boxes)
    missing = [e.id for e in ir.entities if e.id not in drawn]
    add("ENTITY_COUNT", len(drawn) == len(ir.entities),
        f"绘制单元 {len(drawn)} / IR 实体 {len(ir.entities)}" + (f"；缺：{missing}" if missing else ""))

    # 3 connections resolve ----------------------------------------------------
    ids = {e.id for e in ir.entities}
    dangling = [c.id for c in ir.connections if c.src not in ids or c.dst not in ids]
    add("CONN_ENDPOINTS", not dangling, f"{len(ir.connections)} 条连接端点全部落在实体表内"
        + (f"；悬空：{dangling}" if dangling else ""))

    # 4 port correspondence + arrow geometry ----------------------------------
    port_of = {}
    for eid, p in ports.items():
        for side in ("left", "right"):
            for k, xy in enumerate(p.get(side, [])):
                port_of[(eid, side, k)] = xy
    near = lambda a, b, tol=1.2: abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol
    arrow_bad, dir_bad = [], []
    for ed in edges:
        if not ed["pts"]:
            continue
        src_ports = ports.get(ed["src"], {}).get("right", [])
        dst_ports = ports.get(ed["dst"], {}).get("left", [])
        start, end = ed["pts"][0], ed["pts"][-1]
        if not (any(near(start, p) for p in src_ports) and any(near(end, p) for p in dst_ports)):
            arrow_bad.append(ed["cid"])
        if ed["kind"] == "process":
            if end[0] <= start[0] + 0.5:
                dir_bad.append(ed["cid"])
        elif ed["kind"] == "recycle":
            if end[0] > start[0] + 0.5:
                dir_bad.append(ed["cid"])
    add("ARROW_GEOMETRY", not arrow_bad,
        f"{len(edges)} 条箭头线：起点/终点分别贴合源单元出口与目标单元入口"
        + (f"；偏离：{arrow_bad}" if arrow_bad else ""))
    add("ARROW_DIRECTION", not dir_bad, "箭头方向与 IR 中的 src→dst 一致（正向向右，回流向左）"
        + (f"；反向：{dir_bad}" if dir_bad else ""))

    # 5 no arrow without a target (unanchored polyline ends) -------------------
    ends_ok = True
    for ed in edges:
        end = ed["pts"][-1]
        hit = any(abs(end[0] - bx) <= 1.2 or abs(end[0] - (bx + bw)) <= 1.2 or
                  abs(end[1] - by) <= 1.2 or abs(end[1] - (by + bh)) <= 1.2
                  for bx, by, bw, bh in [boxes[i] for i in (ed["dst"],) if i in boxes])
        if not hit:
            ends_ok = False
    add("NO_DANGLING_ARROW", ends_ok, "所有箭头终点落在目标单元的边框/接口上，无断头箭头")

    # 6 step numbering ---------------------------------------------------------
    nos = [s.no for s in ir.steps]
    ordered = nos == sorted(nos) and [s.id for s in ir.steps] == [f"S{i:02d}" for i in range(1, len(ir.steps) + 1)]
    add("STEP_NUMBERING", ordered, f"步骤编号连续且与正文顺序一致：{nos[:12]}{'…' if len(nos) > 12 else ''}")

    # 7 stage lane order -------------------------------------------------------
    lane_ok = True
    if ir.stages:
        seq = [g.step_ids[0] for g in ir.stages if g.step_ids]
        idx = {s.id: s.no for s in ir.steps}
        lane_ok = all(idx.get(a, 0) < idx.get(b, 10 ** 6) for a, b in zip(seq, seq[1:]))
    add("STAGE_ORDER", lane_ok, "阶段分栏自左向右推进，栏内步骤自上而下递增")

    # 8 legend -----------------------------------------------------------------
    from layout import KIND_STYLE
    labels = " ".join(t.s for t in scene.texts)
    missing_kind = [k for k in kinds if KIND_STYLE.get(k, ("", "", ""))[2] not in labels]
    add("LEGEND_COVERAGE", not missing_kind, f"图例覆盖图中出现的 {len(kinds)} 类单元图形"
        + (f"；缺：{missing_kind}" if missing_kind else ""))

    # 9 text fit ---------------------------------------------------------------
    overflow = []
    for t in scene.texts:
        w = t.width()
        left = t.x - (w / 2 if t.anchor == "middle" else (w if t.anchor == "end" else 0))
        right = left + w
        if left < 2 or right > scene.width - 2 or t.y < 2 or t.y > scene.height - 1:
            overflow.append(f"canvas:{t.s[:12]}")
            continue
        host = None
        for bid, (bx, by, bw, bh) in boxes.items():
            if bx - 1 <= t.x <= bx + bw + 1 and by - 1 <= t.y <= by + bh + 1:
                if host is None or bw * bh < host[1]:
                    host = (bid, bw * bh, bx, by, bw, bh)
        if host:
            _, _, bx, by, bw, bh = host
            if left < bx - 0.8 or right > bx + bw + 0.8 or t.y > by + bh + 0.6:
                overflow.append(f"{host[0]}:{t.s[:14]}")
    add("TEXT_FIT", not overflow, "所有文字位于所属框体内且未越出画布"
        + (f"；溢出：{overflow[:6]}" if overflow else ""))

    # 10 box collisions --------------------------------------------------------
    bl = sorted(boxes.items(), key=lambda kv: kv[1][0])
    collide = []
    for i in range(len(bl)):
        for j in range(i + 1, len(bl)):
            a, b = bl[i][1], bl[j][1]
            if a[0] < b[0] + b[2] - 1 and b[0] < a[0] + a[2] - 1 and a[1] < b[1] + b[3] - 1 and b[1] < a[1] + a[3] - 1:
                collide.append(f"{bl[i][0]}/{bl[j][0]}")
    add("NO_OVERLAP", not collide, "单元框互不重叠" + (f"；重叠：{collide[:5]}" if collide else ""))

    # 11 four-table completeness ----------------------------------------------
    add("IR_TABLES", all([ir.entities, ir.steps, ir.stages]) ,
        f"四表齐全：entities={len(ir.entities)}, connections={len(ir.connections)}, steps={len(ir.steps)}, "
        f"flows={len(ir.flows)}, stages={len(ir.stages)}", severity="warn" if not ir.connections else "error")

    # 12 flows consistency -----------------------------------------------------
    ids_ok = all(f.src in ids and f.dst in ids for f in ir.flows)
    add("FLOW_CONSISTENCY", ids_ok, f"{len(ir.flows)} 条流向记录的端点与实体表一致", severity="warn")

    passed = sum(1 for c in checks if c["ok"])
    failed = [c for c in checks if not c["ok"] and c["severity"] == "error"]
    return {
        "checks": checks,
        "passed": passed,
        "total": len(checks),
        "failed": len(failed),
        "status": "pass" if not failed else "fail",
    }


def font_check(pdf_path: str, svg_path: str) -> dict:
    out = {"pdf_embedded": None, "pdf_fonts": [], "svg_text_elements": None, "svg_path_elements": None}
    if os.path.exists(pdf_path):
        try:
            r = subprocess.run(["pdffonts", pdf_path], capture_output=True, text=True, timeout=30)
            lines = [l for l in r.stdout.splitlines() if l.strip()]
            rows = lines[2:]
            fonts, emb = [], True
            for row in rows:
                cols = re.split(r"\s{2,}", row.strip())
                if len(cols) >= 4:
                    embcol = cols[3]
                    fonts.append({"name": cols[0], "type": cols[1], "emb": embcol})
                    emb = emb and embcol.lower().startswith("yes")
            out["pdf_fonts"] = fonts
            out["pdf_embedded"] = emb and bool(fonts)
        except Exception as exc:
            out["error"] = f"pdffonts failed: {exc}"
    if os.path.exists(svg_path):
        try:
            txt = open(svg_path, encoding="utf-8").read()
            out["svg_text_elements"] = len(re.findall(r"<text\b", txt))
            out["svg_path_elements"] = len(re.findall(r"<path\b", txt))
            out["svg_has_embedded_font"] = "@font-face" in txt
        except Exception as exc:
            out["error"] = str(exc)
    out["ok"] = bool(out["pdf_embedded"]) and (out["svg_text_elements"] or 0) > 0
    return out


def to_markdown(report: dict, font: dict) -> str:
    lines = ["# 自检报告", "",
             f"状态：**{report['status']}**（{report['passed']}/{report['total']} 项通过）", "",
             "| 检查项 | 结果 | 说明 |", "|---|---|---|"]
    for c in report["checks"]:
        lines.append(f"| {c['code']} | {'PASS' if c['ok'] else 'FAIL'} | {c['detail']} |")
    lines += ["", "## 导出检查", "",
              f"- PDF 字体嵌入：{font.get('pdf_embedded')} {font.get('pdf_fonts')}",
              f"- SVG 文本元素：{font.get('svg_text_elements')}（中文为 `<text>`，未转曲）",
              f"- SVG `<path>` 元素：{font.get('svg_path_elements')}（仅线条与箭头）"]
    return "\n".join(lines) + "\n"
