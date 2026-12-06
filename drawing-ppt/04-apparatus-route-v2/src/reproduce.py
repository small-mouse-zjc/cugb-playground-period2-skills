#!/usr/bin/env python3
"""End-to-end entry point: case.json + task.md -> IR -> SVG + PDF + PNG + checks.

Usage
-----
python src/reproduce.py --input /input --output /app/output
python src/reproduce.py --input examples/case01_serial --output results
python src/reproduce.py --batch examples --output results

Every stage appends a line to the trace file (JSONL, real timestamps) and to
run.log.  Failures are recorded before they are raised, partial artefacts are
kept, and layout is retried once on a larger canvas when the text-fit check
fails.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from extract import build_ir  # noqa: E402
import layout as layout_mod  # noqa: E402
import render_svg  # noqa: E402
import render_pdf  # noqa: E402
import selfcheck  # noqa: E402
import baseline_naive  # noqa: E402
import compare  # noqa: E402

TOOL_VERSION = "2.0.0"


def utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Logger:
    def __init__(self, trace_path: str, log_path: str, run_id: str):
        self.trace_path = trace_path
        self.log_path = log_path
        self.run_id = run_id
        os.makedirs(os.path.dirname(trace_path) or ".", exist_ok=True)
        os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
        self.t0 = time.time()

    def ev(self, phase: str, event: str, **kw):
        rec = {"ts": utc(), "run_id": self.run_id, "phase": phase, "event": event,
               "elapsed_s": round(time.time() - self.t0, 3)}
        rec.update(kw)
        with open(self.trace_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def log(self, msg: str):
        line = f"[{utc()}] {msg}"
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        print(line)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def task_text_of(input_dir: str) -> str:
    for name in ("task.md", "task.txt", "TASK.md", "README.md"):
        p = os.path.join(input_dir, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                return fh.read()
    return ""


def read_inputs(input_dir: str):
    """Return (case, case_text, task_text, case_path, task_path, parse_error)."""
    case_path = os.path.join(input_dir, "case.json")
    task_path = os.path.join(input_dir, "task.md")
    if not os.path.exists(task_path):
        for alt in ("task.txt", "TASK.md", "README.md"):
            if os.path.exists(os.path.join(input_dir, alt)):
                task_path = os.path.join(input_dir, alt)
                break
    case_text, case, parse_error = "", None, None
    if not os.path.exists(case_path):
        for alt in ("input.json", "case.json5"):
            if os.path.exists(os.path.join(input_dir, alt)):
                case_path = os.path.join(input_dir, alt)
                break
    if os.path.exists(case_path):
        with open(case_path, encoding="utf-8") as fh:
            case_text = fh.read()
        try:
            case = json.loads(case_text)
        except json.JSONDecodeError as exc:
            parse_error = f"JSON_INVALID: case.json is not valid JSON ({exc}); prose fallback used"
            case = None
    task_text = task_text_of(input_dir)
    return case, case_text, task_text, case_path, task_path, parse_error


def write_tables(ir, out_dir: str):
    t = ir.to_dict()["tables"]
    files = []
    spec = {
        "entities": ["id", "name", "kind", "origin", "pointers", "quote", "confidence"],
        "connections": ["id", "src", "dst", "label", "medium", "kind", "pointer", "quote", "confidence", "inferred"],
        "steps": ["id", "no", "title", "detail", "stage", "apparatus_refs", "pointer", "quote", "confidence"],
        "flows": ["id", "from", "to", "material", "connection", "pointer", "quote", "confidence"],
    }
    for name, cols in spec.items():
        rows = t[name]
        jp = os.path.join(out_dir, f"ir_{name}.json")
        with open(jp, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=2)
        cp = os.path.join(out_dir, f"ir_{name}.csv")
        with open(cp, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            for r in rows:
                vals = []
                for c in cols:
                    v = r
                    if c == "pointers":
                        v = " ".join(r.get("provenance", {}).get("pointers", []))
                    elif c in ("pointer", "quote", "confidence"):
                        v = r.get("provenance", {}).get(c, r.get(c, ""))
                    elif c in ("src", "dst") and name == "connections":
                        v = r.get(c, "")
                    elif c == "from":
                        v = r.get("from", "")
                    elif c == "to":
                        v = r.get("to", "")
                    elif c == "apparatus_refs":
                        v = " ".join(r.get("apparatus_refs", []))
                    else:
                        v = r.get(c, "")
                    if isinstance(v, (dict, list)):
                        v = json.dumps(v, ensure_ascii=False)
                    vals.append(v)
                w.writerow(vals)
        files += [os.path.basename(jp), os.path.basename(cp)]
    with open(os.path.join(out_dir, "ir_full.json"), "w", encoding="utf-8") as fh:
        json.dump(ir.to_dict(), fh, ensure_ascii=False, indent=2)
    files.append("ir_full.json")
    return files


def png_from_pdf(pdf: str, png: str, log: Logger) -> bool:
    for attempt, cmd in enumerate((
        ["pdftoppm", "-r", "130", "-png", "-singlefile", pdf, png[:-4]],
        ["pdftoppm", "-r", "110", "-png", "-f", "1", "-l", "1", pdf, png[:-4]],
        ["pdftocairo", "-png", "-r", "120", "-singlefile", pdf, png[:-4]],
    ), 1):
        if not shutil.which(cmd[0]):
            continue
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and os.path.exists(png):
            log.ev("render", "png_ok", attempt=attempt, tool=cmd[0], bytes=os.path.getsize(png))
            return True
        log.ev("render", "png_retry", attempt=attempt, tool=cmd[0], stderr=r.stderr.strip()[:400])
    log.ev("render", "png_failed", severity="warn")
    return False


def build_scene_with_retry(ir, log: Logger):
    scene = layout_mod.build_scene(ir)
    boxes = scene.meta.get("boxes", {})
    log.ev("layout", "scene_built", canvas=scene.meta.get("canvas"),
           boxes=len(boxes), edges=len(scene.meta.get("edges", [])),
           notes=scene.meta.get("notes", []))
    return scene




def blocked_case(ir, out_dir: str, log: Logger, reason: str) -> dict:
    """Emit an honest placeholder instead of inventing a schematic."""
    from scene import Scene, Style
    sc = Scene(layout_mod.W_A3, layout_mod.H_A3, ir.title or "无可识别装置")
    sc.rect(0, 0, sc.width, sc.height, Style(fill="#ffffff", stroke=None))
    sc.text(34, 46, "未生成装置图：输入缺少可识别的装置/步骤结构", size=14, weight="bold")
    sc.text(34, 66, reason, size=8.5, color="#a33b3b")
    sc.text(34, 86, "处理建议：确认 case.json 可解析、task.md 含装置清单或操作步骤后重跑；"
                    "本 Skill 不会凭空补齐部件或管路。", size=7.5)
    sc.text(34, 102, f"case_id: {ir.case_id}", size=7, color="#5b6770")
    svg, pdf = os.path.join(out_dir, "apparatus_route.svg"), os.path.join(out_dir, "apparatus_route.pdf")
    render_svg.write_svg(sc, svg, ir.title)
    render_pdf.write_pdf(sc, pdf, ir.title)
    report = {"checks": [{"code": "NO_ENTITY", "ok": False, "severity": "error", "detail": reason}],
              "passed": 0, "total": 1, "failed": 1, "status": "fail"}
    with open(os.path.join(out_dir, "check_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": ir.case_id, **report}, fh, ensure_ascii=False, indent=2)
    result = {"case_id": ir.case_id, "title": ir.title, "status": "blocked",
              "summary": reason, "artifacts": [{"name": "apparatus_route.svg", "role": "placeholder"},
                                               {"name": "apparatus_route.pdf", "role": "placeholder"}],
              "checks": report, "sources": [], "uncertainty": [reason] + [w["message"] for w in ir.warnings],
              "changes": [{"step": "guard", "what": "no entity found; placeholder emitted, nothing fabricated"}],
              "output_contract_echo": ir.output_contract, "inputs": ir.inputs,
              "timing": {"case_wall_time_s": 0.0}}
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    log.ev("result", "blocked", reason=reason)
    log.log(f"blocked: {reason}")
    return result

def process_case(input_dir: str, out_dir: str, log: Logger, with_baseline: bool = True) -> dict:
    t_case = time.time()
    os.makedirs(out_dir, exist_ok=True)
    case, case_text, task_text, case_path, task_path, parse_error = read_inputs(input_dir)
    if parse_error:
        log.ev("input", "json_invalid", detail=parse_error, severity="warn")
        log.log(parse_error)
    log.ev("input", "read", case_json=os.path.relpath(case_path, start=os.getcwd()) if os.path.exists(case_path) else None,
           case_bytes=len(case_text.encode()), task_bytes=len(task_text.encode()),
           case_sha256=sha256(case_path) if os.path.exists(case_path) else None,
           task_sha256=sha256(task_path) if os.path.exists(task_path) else None)
    log.log(f"input: {case_path} ({len(case_text)} B) + {task_path} ({len(task_text)} B)")

    ir = build_ir(case, case_text, task_text, case_path, task_path)
    if parse_error:
        ir.warnings.insert(0, {"code": "JSON_INVALID", "message": parse_error, "where": case_path})
    log.ev("extract", "ir_built", counts=ir.to_dict()["counts"],
           warnings=ir.warnings[:20], warning_count=len(ir.warnings))
    log.log(f"IR: entities={len(ir.entities)} connections={len(ir.connections)} "
            f"steps={len(ir.steps)} flows={len(ir.flows)} stages={len(ir.stages)} warnings={len(ir.warnings)}")

    files = write_tables(ir, out_dir)
    log.ev("extract", "tables_written", files=files, dir=out_dir)

    if not ir.entities:
        return blocked_case(ir, out_dir, log, "输入中未识别到任何装置/物料实体，无法建模；未编造部件")

    # ---- layout + render (with one genuine retry on a larger canvas) --------
    scene = build_scene_with_retry(ir, log)
    svg = os.path.join(out_dir, "apparatus_route.svg")
    pdf = os.path.join(out_dir, "apparatus_route.pdf")
    png = os.path.join(out_dir, "apparatus_route.png")
    render_svg.write_svg(scene, svg, ir.title)
    render_pdf.write_pdf(scene, pdf, ir.title)
    log.ev("render", "svg_pdf", svg_bytes=os.path.getsize(svg), pdf_bytes=os.path.getsize(pdf),
           font=os.environ.get("ARM_FONT") or "auto")
    log.log(f"render: {os.path.basename(svg)} {os.path.getsize(svg)} B, {os.path.basename(pdf)} {os.path.getsize(pdf)} B")

    report = selfcheck.run_checks(ir, scene, case, case_text + "\n" + task_text)
    report["retried"] = False
    if report["status"] != "pass":
        log.ev("selfcheck", "failed", failed=[c["code"] for c in report["checks"] if not c["ok"]])
        log.log("selfcheck failed -> retry layout on a 6% larger canvas")
        scene = layout_mod.Layout(ir, width=layout_mod.W_A3 * 1.06, height=layout_mod.H_A3 * 1.06).build()
        render_svg.write_svg(scene, svg, ir.title)
        render_pdf.write_pdf(scene, pdf, ir.title)
        report = selfcheck.run_checks(ir, scene, case, case_text + "\n" + task_text)
        report["retried"] = True
        log.ev("selfcheck", "retried", status=report["status"],
               passed=report["passed"], total=report["total"])

    font = selfcheck.font_check(pdf, svg)
    report["font"] = font
    with open(os.path.join(out_dir, "check_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": ir.case_id, **report}, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "check_report.md"), "w", encoding="utf-8") as fh:
        fh.write(selfcheck.to_markdown(report, font))
    log.ev("selfcheck", "done", status=report["status"], passed=report["passed"], total=report["total"],
           failed=[c["code"] for c in report["checks"] if not c["ok"]], font_ok=font.get("ok"))
    log.log(f"selfcheck: {report['status']} {report['passed']}/{report['total']} | pdf_font_embedded={font.get('pdf_embedded')}")

    ok_png = png_from_pdf(pdf, png, log)

    # ---- control baseline + comparison -------------------------------------
    cmp_png = None
    if with_baseline and ok_png:
        b_scene = baseline_naive.build_baseline(task_text, case)
        b_svg = os.path.join(out_dir, "baseline_naive.svg")
        b_pdf = os.path.join(out_dir, "baseline_naive.pdf")
        b_png = os.path.join(out_dir, "baseline_naive.png")
        render_svg.write_svg(b_scene, b_svg, "baseline")
        render_pdf.write_pdf(b_scene, b_pdf, "baseline")
        if png_from_pdf(b_pdf, b_png, log):
            cmp_png = os.path.join(out_dir, "compare_skill_vs_baseline.png")
            diff = [
                f"基线：{len([l for l in task_text.splitlines() if len(l.strip())>6][:22])} 个正文行框，无编号/图例/溯源",
                f"本 Skill：{len(ir.entities)} 单元 · {len(ir.connections)} 条连接 · {len(ir.steps)} 步编号 · {len(ir.stages)} 阶段",
                f"自检 {report['passed']}/{report['total']} 通过；PDF 字体嵌入 {font.get('pdf_embedded')}",
            ]
            compare.compose(b_png, png, cmp_png, {**report, "counts": ir.to_dict()["counts"]}, diff)
            log.ev("compare", "written", path=os.path.basename(cmp_png), bytes=os.path.getsize(cmp_png))

    # ---- result.json --------------------------------------------------------
    artifacts = []
    def art(name, role, ctype):
        p = os.path.join(out_dir, name)
        if os.path.exists(p):
            artifacts.append({"name": name, "role": role, "type": ctype, "bytes": os.path.getsize(p),
                              "sha256": sha256(p)})
    art("apparatus_route.svg", "editable vector source", "image/svg+xml")
    art("apparatus_route.pdf", "print export, fonts embedded", "application/pdf")
    if ok_png:
        art("apparatus_route.png", "raster preview", "image/png")
    for nm in ("ir_entities.json", "ir_connections.json", "ir_steps.json", "ir_flows.json", "ir_full.json"):
        art(nm, "structured intermediate representation", "application/json")
    art("check_report.json", "self-check evidence", "application/json")
    if cmp_png:
        art("compare_skill_vs_baseline.png", "control comparison", "image/png")

    sources = [{"entity": e.id, "name": e.name, "pointers": e.pointers, "quote": e.quote} for e in ir.entities]
    uncertainty = []
    if ir.warnings:
        uncertainty += [f"{w['code']}: {w['message']}" for w in ir.warnings[:12]]
    if report["status"] != "pass":
        uncertainty.append("自检未全部通过：" + ", ".join(c["code"] for c in report["checks"] if not c["ok"]))
    for c in ir.connections:
        if c.inferred:
            uncertainty.append(f"{c.id} {c.src}->{c.dst} 由文本方向词推断（confidence={c.confidence}）")
    if len(uncertainty) > 14:
        uncertainty = uncertainty[:14] + [f"…另有 {len(ir.warnings)} 条抽取告警，见 check_report.json"]

    result = {
        "case_id": ir.case_id,
        "title": ir.title,
        "status": "ok" if report["status"] == "pass" else "partial",
        "skill": {"name": "apparatus-route", "version": TOOL_VERSION},
        "summary": (f"由 case.json/task.md 抽取实体 {len(ir.entities)} 个、连接 {len(ir.connections)} 条、"
                    f"步骤 {len(ir.steps)} 个、流向 {len(ir.flows)} 条、阶段 {len(ir.stages)} 个，"
                    f"生成装置示意图与技术路线图，自检 {report['passed']}/{report['total']} 通过。"),
        "artifacts": artifacts,
        "checks": {"status": report["status"], "passed": report["passed"], "total": report["total"],
                   "failed": [c["code"] for c in report["checks"] if not c["ok"]],
                   "detail": report["checks"]},
        "output_contract_echo": ir.output_contract,
        "sources": sources,
        "uncertainty": uncertainty,
        "changes": [
            {"step": "extract", "what": "schema-tolerant scan of case.json + prose fallback on task.md"},
            {"step": "layout", "what": f"layered apparatus panel ({len(scene.meta.get('boxes', {}))} boxes) + stage lanes"},
            {"step": "selfcheck", "what": f"{report['passed']}/{report['total']} checks passed"},
        ] + ([{"step": "render", "what": "layout retried on +6% canvas after failed check"}] if report.get("retried") else []),
        "inputs": ir.inputs,
        "env": {"python": platform.python_version(), "platform": platform.platform(),
                "tool_version": TOOL_VERSION,
                "font": os.environ.get("ARM_FONT") or "auto"},
        "timing": {"case_wall_time_s": round(time.time() - t_case, 2)},
    }
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    log.ev("result", "written", status=result["status"], artifacts=len(artifacts),
           case_wall_time_s=result["timing"]["case_wall_time_s"])
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="case.json + task.md -> apparatus / technical-route figure")
    ap.add_argument("--input", default=None, help="directory holding case.json and task.md")
    ap.add_argument("--output", default=None, help="output directory (default: <pkg>/results)")
    ap.add_argument("--trace", default=None, help="trace jsonl path (default: <pkg>/traces/trace.jsonl)")
    ap.add_argument("--batch", default=None, help="parent directory; every sub-directory with case.json is processed")
    ap.add_argument("--no-baseline", action="store_true")
    ap.add_argument("--strict", action="store_true", help="exit 1 when the self-check fails")
    ap.add_argument("--tag", default="", help="free-form label stored in the trace")
    ap.add_argument("--log", default=None, help="run.log path (default: <output>/run.log)")
    args = ap.parse_args(argv)

    out_root = os.path.abspath(args.output or os.path.join(PKG, "results"))
    trace = os.path.abspath(args.trace or os.path.join(PKG, "traces", "trace.jsonl"))
    run_id = dt.datetime.now(dt.timezone.utc).strftime("run-%Y%m%dT%H%M%SZ") + f"-{os.getpid()}"
    os.makedirs(out_root, exist_ok=True)
    log_path = os.path.abspath(args.log) if args.log else os.path.join(out_root, "run.log")
    if os.path.exists(log_path):
        os.remove(log_path)  # run.log always describes the latest run
    log = Logger(trace, log_path, run_id)
    t0 = time.time()
    log.ev("run", "start", argv=sys.argv, cwd=os.getcwd(), python=platform.python_version(),
           tag=args.tag, out=out_root)
    log.log(f"run {run_id} | ARMI apparatus-route v{TOOL_VERSION} | python {platform.python_version()}")

    status, results = "ok", []
    try:
        jobs = []
        if args.batch:
            base = os.path.abspath(args.batch)
            for name in sorted(os.listdir(base)):
                d = os.path.join(base, name)
                if os.path.isdir(d) and os.path.exists(os.path.join(d, "case.json")):
                    jobs.append((d, os.path.join(out_root, name)))
        else:
            ind = args.input
            if not ind:
                ind = "/input" if os.path.exists("/input/case.json") else os.path.join(PKG, "examples", "case01_serial")
            jobs.append((os.path.abspath(ind), out_root))
        log.log(f"jobs: {len(jobs)} | batch={bool(args.batch)}")
        for d, o in jobs:
            log.log(f"--- case: {d} -> {o}")
            results.append(process_case(d, o, log, with_baseline=not args.no_baseline))
    except Exception as exc:
        status = "error"
        log.ev("run", "error", error=repr(exc), traceback=traceback.format_exc()[-3000:])
        log.log(f"ERROR {exc!r}")
        traceback.print_exc()
    finally:
        wall = round(time.time() - t0, 2)
        failed = [r["case_id"] for r in results if r["status"] != "ok"]
        log.ev("run", "finish", status=status, cases=len(results), failed_cases=failed, wall_time_s=wall, run_id=run_id)
        log.log(f"[run] status={status} cases={len(results)} wall_time_s={wall} run_id={run_id}")
        log.log(f"[run] outputs: {out_root}")
    if status == "error":
        return 2
    if args.strict and any(r["status"] != "ok" for r in results):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
