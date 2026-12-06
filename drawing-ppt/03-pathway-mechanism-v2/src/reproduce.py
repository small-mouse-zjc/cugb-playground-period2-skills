#!/usr/bin/env python3
"""reproduce.py — mechanism figure pipeline: material -> model -> figure + evidence.

Usage (from the package root):

    python src/reproduce.py --case examples/demo_case --out results
    python src/reproduce.py --case /input/case.json --model /app/work/model.json \
        --out /app/output --trace traces/trace.jsonl

Exit codes
    0  figure exported and all self-checks passed
    2  figure exported but at least one self-check failed (report says which)
    3  input/model missing: nothing was drawn; a draft model was written instead
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from pathfig import extract, layout, pdf as pdfmod, provenance, scene, schema  # noqa: E402
from pathfig import svg as svgmod, tables, textutil, validate  # noqa: E402
from pathfig.semantics import RELATIONS  # noqa: E402
from pathfig.trace import Tracer  # noqa: E402

VERSION = "1.1.0"


# --------------------------------------------------------------------------
def _contract_fields(case, outdir, artifacts):
    oc = case.get("output_contract") or case.get("outputs") or case.get("deliverables")
    names = []
    if isinstance(oc, dict):
        names = list(oc.keys())
    elif isinstance(oc, list):
        names = [x if isinstance(x, str) else (x.get("name") or x.get("id")) for x in oc]
    keys = {
        "svg": "figure.svg", "pdf": "figure.pdf", "png": "figure.png",
        "entity": "entities.csv", "entities": "entities.csv",
        "edge": "edges.csv", "edges": "edges.csv",
        "compartment": "compartments.json", "data_map": "data_map.csv",
        "datamap": "data_map.csv", "legend": "legend.csv",
        "valid": "validation.json", "result": "result.json",
    }
    filled, unmapped = {}, []
    for n in names:
        if n is None:
            continue
        low = str(n).lower()
        hit = None
        for k, f in keys.items():
            if k in low:
                hit = f
                break
        if hit and hit in artifacts:
            filled[n] = {"path": artifacts[hit], "present": True}
        else:
            filled[n] = {"path": None, "present": False}
            unmapped.append(n)
    return filled, unmapped


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _png(pdf_path, png_path, dpi=300):
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-singlefile", pdf_path,
                        png_path[:-4]], check=True, capture_output=True, timeout=300)
        made = png_path
    elif shutil.which("gs"):
        subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=png16m",
                        f"-r{dpi}", f"-sOutputFile={png_path}", pdf_path],
                       check=True, capture_output=True, timeout=300)
        made = png_path
    else:
        raise RuntimeError("既没有 pdftoppm 也没有 gs，无法生成 PNG")
    try:
        from PIL import Image
        im = Image.open(made)
        im.save(made, dpi=(dpi, dpi))
    except Exception:
        pass
    return made


# --------------------------------------------------------------------------
def render(model, outdir, opts, fonts, tag="", tracer=None, make_png=True):
    L = layout.build(model, opts, font_family=None)
    scene.build(L)
    paths = {
        "svg": os.path.join(outdir, "figure.svg"),
        "pdf": os.path.join(outdir, "figure.pdf"),
        "png": os.path.join(outdir, "figure.png"),
    }
    svgmod.write(L, paths["svg"], title=model.get("title"))
    pdfmod.write(L, paths["pdf"], fonts, scale=opts.get("pdf_scale", 0.56))
    if tracer:
        tracer.step("export", f"写 SVG{tag}", "ok", f"{L['width']:.0f}x{L['height']:.0f}px",
                    artifacts=[os.path.basename(paths["svg"])])
        tracer.step("export", f"写 PDF{tag}", "ok", "字体已嵌入，1px=1pt×0.56",
                    artifacts=[os.path.basename(paths["pdf"])])
    if not make_png:
        paths["png"] = ""
        return L, paths
    try:
        _png(paths["pdf"], paths["png"], opts.get("dpi", 300))
        if tracer:
            tracer.step("export", f"写 PNG{tag}", "ok", f"{opts.get('dpi', 300)}dpi",
                        artifacts=[os.path.basename(paths["png"])])
    except Exception as exc:
        paths["png"] = ""
        if tracer:
            tracer.step("export", f"写 PNG{tag}", "warn", error=exc)
    return L, paths


def main(argv=None):
    ap = argparse.ArgumentParser(description="material -> mechanism figure + evidence tables")
    ap.add_argument("--case", default=os.environ.get("CASE", os.path.join(ROOT, "examples", "demo_case")))
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", default=os.environ.get("OUT", os.path.join(ROOT, "results")))
    ap.add_argument("--trace", default=os.path.join(ROOT, "traces", "trace.jsonl"))
    ap.add_argument("--pdf-scale", type=float, default=0.56)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--max-iter", type=int, default=3)
    ap.add_argument("--verify-determinism", action="store_true")
    ap.add_argument("--no-edit-probe", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    global FONTS
    FONTS, font_notes = textutil.resolve_fonts()
    textutil.setup(FONTS)
    if not args.quiet:
        for n in font_notes:
            print("  · " + n)

    case_path = args.case
    case_dir = case_path if os.path.isdir(case_path) else os.path.dirname(os.path.abspath(case_path))
    case = {}
    if os.path.isfile(case_path) and case_path.endswith(".json"):
        case = json.load(open(case_path, encoding="utf-8"))
    else:
        cj = os.path.join(case_dir, "case.json")
        if os.path.isfile(cj):
            case = json.load(open(cj, encoding="utf-8"))

    outdir = args.out
    os.makedirs(outdir, exist_ok=True)
    os.makedirs(os.path.join(outdir, "tmp"), exist_ok=True)
    log_path = os.path.join(outdir, "run.log")
    if os.path.exists(log_path):
        os.remove(log_path)

    T = Tracer(args.trace, log_path, echo=not args.quiet)
    T.step("run", "start", "ok", f"case={case_dir} out={outdir} py={sys.version.split()[0]}")

    result = {
        "skill": "pathway-mechanism-drawing",
        "version": VERSION,
        "case_id": case.get("case_id") or os.path.basename(os.path.abspath(case_dir)),
        "started_utc": T.records[0]["ts"],
        "status": "failed",
        "artifacts": {},
        "counts": {},
        "uncertainty": [],
        "limits": [],
        "changes": [],
    }

    try:
        # ---- 1. inputs ---------------------------------------------------
        docs = provenance.discover_inputs(case_dir, case)
        index = provenance.MaterialIndex()
        for name, path in docs.items():
            index.add(name, path)
        T.step("input", "扫描输入材料", "ok",
               f"{len(docs)} 个文件：" + ", ".join(f"{k}({index.n_lines(k)}行)" for k in docs),
               artifacts=list(docs))
        if not docs:
            T.step("input", "扫描输入材料", "warn", "未发现材料文件，仅按 model.json 出图")

        # ---- 2. model ----------------------------------------------------
        model_path = args.model or os.path.join(case_dir, "model.json")
        if not os.path.exists(model_path):
            T.step("model", "加载 model.json", "warn", f"未找到 {model_path}，转入 draft 抽取")
            draft, report = extract.build(index, list(docs), result["case_id"])
            dpath = os.path.join(outdir, "draft_model.json")
            json.dump(draft, open(dpath, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            rpath = extract.render_report(report, os.path.join(outdir, "extraction_report.md"))
            T.step("model", "生成 draft 模型", "warn",
                   f"{len(draft['entities'])} 实体 / {len(draft['edges'])} 边 / "
                   f"{len(report['unresolved'])} 条未解析关系句",
                   artifacts=[os.path.basename(dpath), os.path.basename(rpath)])
            result.update(status="failed", artifacts={"draft_model.json": dpath,
                                                      "extraction_report.md": rpath})
            result["limits"].append("未提供人工确认的 model.json；draft 仅供 Agent 修改起点，未出正式图")
            json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
                      ensure_ascii=False, indent=2)
            T.close("failed", "缺 model.json")
            return 3

        model = schema.load(model_path)
        T.step("model", "加载 model.json", "ok",
               f"{len(model.get('entities', []))} 实体 / {len(model.get('edges', []))} 边",
               artifacts=[os.path.basename(model_path)])
        model, issues = schema.resolve(model)
        for i in issues:
            T.step("model", i["code"], i["level"] if i["level"] == "warning" else "fail", i["message"][:300])

        # ---- 3. evidence --------------------------------------------------
        ev = {}
        bad = 0
        for e in model["entities"]:
            must = [e["label"], e.get("canonical", "")] + list(e.get("aliases") or [])
            r = index.check(e.get("evidence"), must_include_any=must)
            ev[("ent", e["id"])] = r
            if not r.get("ok"):
                bad += 1
                T.step("evidence", f"实体 {e['id']}", "fail", r.get("reason", ""))
        for ed in model["edges"]:
            rel = RELATIONS.get(ed["relation"], {})
            labs = [next((x["label"] for x in model["entities"] if x["id"] == ed["source"]), ""),
                    next((x["label"] for x in model["entities"] if x["id"] == ed["target"]), "")]
            r = index.check(ed.get("evidence"), must_include_any=labs, cue_words=rel.get("cues"))
            ev[("edge", ed["id"])] = r
            if not r.get("ok"):
                bad += 1
                T.step("evidence", f"边 {ed['id']}", "fail", r.get("reason", ""))
        n_ok = sum(1 for v in ev.values() if v.get("ok"))
        T.step("evidence", "回溯校验", "ok" if bad == 0 else "fail",
               f"{n_ok}/{len(ev)} 条主张可在材料行定位")
        result["counts"]["claims_traceable"] = n_ok
        result["counts"]["claims_total"] = len(ev)

        # ---- 4. coverage of relation sentences ---------------------------
        if docs:
            # coverage is judged against the *material* only: task.md is the
            # instruction sheet, and its own wording would otherwise look like
            # un-drawn claims
            cov_docs = [src.get("doc") for src in (model.get("sources") or [])
                        if src.get("doc") in docs] or [d for d in docs if d != "task.md"]
            _, rep = extract.build(index, cov_docs, result["case_id"])
            covered = {((ed.get("evidence") or {}).get("doc"), (ed.get("evidence") or {}).get("line"))
                       for ed in model["edges"]}
            waivers = {(w.get("doc"), w.get("line")) for w in (model.get("waivers") or [])}
            for w in (model.get("waivers") or []):
                if not (w.get("reason") or "").strip():
                    T.step("coverage", "豁免缺少理由", "fail", f"{w.get('doc')}:{w.get('line')}")
            uncovered = [u for u in rep["unresolved"]
                         if (u["doc"], u.get("line")) not in waivers and (u["doc"], u.get("line")) not in covered]
            T.step("coverage", "关系句覆盖检查", "ok" if not uncovered else "warn",
                   f"未解析关系句 {len(uncovered)} 条，豁免 {len(waivers)} 条")
            result["counts"]["unresolved_relation_sentences"] = len(uncovered)
            if uncovered:
                result["uncertainty"].append({
                    "item": "表达关系但未被画成边的句子",
                    "detail": [f"{u['doc']}:{u.get('line')} {u['sentence'][:80]}" for u in uncovered[:8]],
                })

        # ---- 5. layout + render (with a real fix loop) --------------------
        opts = {"pdf_scale": args.pdf_scale, "dpi": args.dpi}
        attempt, fixed = 0, []
        while True:
            attempt += 1
            T.step("layout", f"布局第 {attempt} 次", "ok", f"gap_col={opts.get('gap_col', layout.DEFAULTS['gap_col'])}")
            L, paths = render(model, outdir, opts, FONTS, tag=f"（第{attempt}次）" if attempt > 1 else "", tracer=T)
            ov = layout.node_overlaps(L)
            if not ov or attempt >= args.max_iter:
                if ov:
                    T.step("layout", "重叠未消除", "warn", f"{len(ov)} 对节点仍重叠，按最小可读性保留并记录")
                    result["limits"].append(f"布局仍有 {len(ov)} 对节点间距 <3px")
                break
            T.step("layout", "检出重叠", "warn", f"{len(ov)} 对节点重叠：" + ", ".join(f"{a}/{b}" for a, b in ov[:4]))
            opts["gap_col"] = min(opts.get("gap_col", layout.DEFAULTS["gap_col"]) + 14, 72)
            fixed.append(f"gap_col -> {opts['gap_col']}")
        if fixed:
            result["changes"] += fixed

        # ---- 6. tables ---------------------------------------------------
        T_ = tables.write_all(L, outdir, ev)
        T.step("tables", "写出实体/边/区室/数据映射/图例表", "ok",
               f"entities={len(T_['entities'])} edges={len(T_['edges'])} "
               f"data_map={len(T_['data_map'])} legend={len(T_['legend'])}",
               artifacts=["entities.csv", "edges.csv", "compartments.json",
                          "data_map.csv", "legend.csv"])
        result["counts"].update(entities=len(T_["entities"]), edges=len(T_["edges"]),
                                compartments=len(T_["compartments"]["compartments"]),
                                data_rows=len(T_["data_map"]), legend_rows=len(T_["legend"]))

        # ---- 7. edit probe ----------------------------------------------
        probe = None
        if not args.no_edit_probe:
            probe = _edit_probe(model, opts, FONTS, outdir, T)
            result["changes"].append(probe)

        # ---- 8. validation ----------------------------------------------
        checks = validate.run_all(model, L, index, ev, T_["data_map"], paths, issues, probe)
        json.dump(checks, open(os.path.join(outdir, "validation.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        with open(os.path.join(outdir, "validation.md"), "w", encoding="utf-8") as fh:
            fh.write(_validation_md(checks, paths))
        for c in checks["checks"]:
            T.step("validate", f"{c['id']} {c['name']}", c["status"],
                   f"{c['failure_count']} 项不通过" + (("：" + c["failures"][0][:160]) if c["failures"] else ""))
        s = checks["summary"]
        T.step("validate", "汇总", "ok" if s["fail"] == 0 else "fail",
               f"pass={s['pass']} warn={s['warn']} fail={s['fail']}")

        # ---- 9. determinism ---------------------------------------------
        if args.verify_determinism:
            tmp = os.path.join(outdir, "tmp", "det")
            os.makedirs(tmp, exist_ok=True)
            _L2, p2 = render(model, tmp, opts, FONTS, tag="（复现）", tracer=T, make_png=False)
            same = _sha(paths["svg"]) == _sha(p2["svg"])
            T.step("verify", "确定性复跑", "ok" if same else "fail",
                   f"SVG sha256 一致={same}（{_sha(paths['svg'])} vs {_sha(p2['svg'])}）")
            result["determinism"] = {"svg_sha256_1": _sha(paths["svg"]),
                                     "svg_sha256_2": _sha(p2["svg"]), "identical": same}

        # ---- 10. result.json --------------------------------------------
        arts = {k: os.path.join(outdir, k) for k in
                ("figure.svg", "figure.pdf", "figure.png", "entities.csv", "edges.csv",
                 "compartments.json", "data_map.csv", "legend.csv", "validation.json",
                 "validation.md", "run.log")}
        arts = {k: v for k, v in arts.items() if os.path.exists(v)}
        filled, unmapped = _contract_fields(case, outdir, arts)
        s = checks["summary"]
        result.update(
            status="ok" if s["fail"] == 0 else "partial",
            artifacts={k: os.path.basename(v) for k, v in arts.items()},
            validation={"summary": s, "checks": [
                {"id": c["id"], "name": c["name"], "status": c["status"],
                 "failure_count": c["failure_count"]} for c in checks["checks"]]},
            evidence={"entities": sum(1 for k in ev if k[0] == "ent" and ev[k].get("ok")),
                      "edges": sum(1 for k in ev if k[0] == "edge" and ev[k].get("ok")),
                      "unresolved_relation_sentences": result["counts"].get("unresolved_relation_sentences", 0)},
            encoding={"color": "分子角色（fill+outline）", "size": "|log2FC|",
                      "edge_width": "证据强度", "edge_dash": "直接/间接证据",
                      "arrow_head": "关系语义（激活/抑制/修饰/转运/结合）",
                      "position": "区室（纵向）+ 上下游深度（横向）"},
            figure={"width_px": round(L["width"]), "height_px": round(L["height"]),
                    "pdf_scale": args.pdf_scale},
            fonts={k: os.path.basename(v) for k, v in FONTS.items()},
            degraded_text="cjk" not in FONTS,
            output_contract=filled,
            output_contract_unmapped=unmapped,
            material=list(docs.keys()),
        )
        if s["fail"]:
            result["uncertainty"].append({"item": "自检未全通过",
                                          "detail": [f"{c['id']} {c['name']}: {c['failures'][:2]}"
                                                     for c in checks["checks"] if c["status"] == "fail"]})
        result["limits"] += [
            "布局是确定性的深度—区室布局，不针对交叉边做全局优化；极稠密（>25 实体）时建议拆图",
            "证据强度（established/moderate/weak）由材料表述强度决定，未做数据库交叉验证",
        ]
        wall = T.close(result["status"], f"{s['pass']} pass / {s['warn']} warn / {s['fail']} fail")
        result["wall_time_s"] = wall
        json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"\n完成：{paths['svg']}  ({wall}s)  status={result['status']}")
        return 0 if s["fail"] == 0 else 2

    except Exception as exc:
        T.error("run", "未捕获异常", exc)
        traceback.print_exc()
        result.update(status="failed", error=repr(exc))
        result["wall_time_s"] = T.close("failed", "exception")
        json.dump(result, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        return 1


def _edit_probe(model, opts, fonts, outdir, T):
    """Change one label, re-export, and prove the change reached SVG and PDF."""
    tmp = os.path.join(outdir, "tmp", "edit")
    os.makedirs(tmp, exist_ok=True)
    m2 = json.loads(json.dumps(model))
    if not m2["entities"]:
        return "SKIP 无实体"
    target = m2["entities"][0]
    old = target["label"]
    new = old + "-EDIT"
    target["label"] = new
    try:
        _L, p = render(m2, tmp, opts, fonts, tag="（改标签）", make_png=False)
        svg_txt = open(p["svg"], encoding="utf-8").read()
        ok_svg = f">{new}<" in svg_txt
        try:
            from pypdf import PdfReader
            pdf_txt = (PdfReader(p["pdf"]).pages[0].extract_text() or "").replace("\n", "")
            ok_pdf = ("EDIT" in pdf_txt) and (old in pdf_txt)
        except Exception:
            ok_pdf = False
        T.step("verify", "改标签重导出", "ok" if (ok_svg and ok_pdf) else "fail",
               f"把「{old}」改为「{new}」后：SVG={ok_svg} PDF文本={ok_pdf}")
        return f"edit-probe: {old} -> {new}; svg={ok_svg} pdf={ok_pdf}"
    except Exception as exc:
        T.step("verify", "改标签重导出", "fail", error=exc)
        return f"FAIL edit-probe: {exc!r}"


def _validation_md(checks, paths):
    s = checks["summary"]
    L = ["# 自检报告", "",
         f"- 通过 {s['pass']} / 警告 {s['warn']} / 失败 {s['fail']}（共 {s['total']} 项）", ""]
    for c in checks["checks"]:
        mark = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}[c["status"]]
        L.append(f"## {c['id']} {c['name']} — **{mark}**")
        if c["note"]:
            L.append(f"- 说明：{c['note']}")
        if c["failures"]:
            for f in c["failures"][:12]:
                L.append(f"- {f}")
            if c["failure_count"] > 12:
                L.append(f"- …其余 {c['failure_count'] - 12} 条见 validation.json")
        L.append("")
    return "\n".join(L)


if __name__ == "__main__":
    sys.exit(main())
