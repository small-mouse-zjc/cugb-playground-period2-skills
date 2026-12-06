#!/usr/bin/env python3
"""Package-level verifier: manifest integrity, artefact presence, export sanity.

Run from the package root:  python src/verify_package.py
Exit code 0 = every gate passed.  This is the script behind the six-item
delivery checklist (top-level layout, manifest paths, artefacts, no caches or
symlinks, SVG text, PDF font embedding).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS: list[str] = []
WARNS: list[str] = []


def gate(ok: bool, msg: str):
    print(("PASS  " if ok else "FAIL  ") + msg)
    if not ok:
        FAILS.append(msg)


def warn(ok: bool, msg: str):
    if not ok:
        WARNS.append(msg)
        print("WARN  " + msg)


def main() -> int:
    man_path = os.path.join(ROOT, "arm_manifest.json")
    gate(os.path.exists(man_path), "arm_manifest.json 位于包顶层")
    if not os.path.exists(man_path):
        return 1
    man = json.load(open(man_path, encoding="utf-8"))

    for key in ("paper", "entrypoint", "environment", "execution", "expected_outputs", "trace", "handoff"):
        gate(key in man, f"manifest 含字段 {key}")
    gate(man.get("paper", {}).get("challenge_id") == "challenge-9034312d", "paper.challenge_id = challenge-9034312d")

    # every declared path exists
    paths = list(man["execution"]["artifacts"])
    paths += [o["path"] for o in man["expected_outputs"]]
    paths += [man["execution"]["log_path"], man["trace"]["path"], man["entrypoint"]["skill_entry_file"]]
    missing = [p for p in dict.fromkeys(paths) if not os.path.exists(os.path.join(ROOT, p))]
    gate(not missing, f"manifest 声明的 {len(set(paths))} 个路径全部存在" + (f"；缺：{missing}" if missing else ""))

    # wall time consistency
    log = open(os.path.join(ROOT, man["execution"]["log_path"]), encoding="utf-8").read()
    m = re.search(r"wall_time_s=([0-9.]+)", log)
    gate(bool(m) and abs(float(m.group(1)) - float(man["execution"]["wall_time_s"])) < 1e-6,
         f"wall_time_s 与 run.log 一致（manifest={man['execution']['wall_time_s']}，log={m.group(1) if m else 'n/a'}）")
    gate("status=ok" in log, "run.log 记录 status=ok")

    # trace
    tpath = os.path.join(ROOT, man["trace"]["path"])
    lines = [l for l in open(tpath, encoding="utf-8") if l.strip()]
    recs = []
    bad = 0
    for l in lines:
        try:
            recs.append(json.loads(l))
        except json.JSONDecodeError:
            bad += 1
    gate(bad == 0, f"trace.jsonl 每行可解析（{len(lines)} 行）")
    gate(len(recs) == man["trace"]["events"], f"trace 事件数与 manifest 一致（{len(recs)}）")
    gate(len({r["run_id"] for r in recs}) == man["trace"]["runs"], "trace 运行数与 manifest 一致")
    phases = {r["phase"] for r in recs}
    gate({"input", "extract", "layout", "render", "selfcheck", "result"} <= phases, "trace 覆盖读入→解析→布图→导出→自检→结果")
    gate(len(recs) > 40, "trace 事件数 > 40（非速写轨迹）")

    # export sanity
    svg = os.path.join(ROOT, "results/apparatus_route.svg")
    txt = open(svg, encoding="utf-8").read()
    n_text = len(re.findall(r"<text\b", txt))
    gate(n_text > 30, f"SVG 含 {n_text} 个 <text> 节点（中文为文本）")
    gate("viewBox" in txt and txt.count('<g id="layer-') >= 4, "SVG 有 viewBox 与 >=4 个可编辑图层组")
    pdf = os.path.join(ROOT, "results/apparatus_route.pdf")
    if subprocess.run(["which", "pdffonts"], capture_output=True).returncode == 0:
        out = subprocess.run(["pdffonts", pdf], capture_output=True, text=True).stdout
        rows = [l for l in out.splitlines()[2:] if l.strip()]
        emb = [re.split(r"\s{2,}", r.strip()) for r in rows]
        gate(bool(emb) and all(len(c) > 3 and c[3].lower().startswith("yes") for c in emb), "PDF 字体全部嵌入")
        gate(any("CID TrueType" in r for r in out.splitlines()), "PDF 使用 CID TrueType 子集")
        pt = subprocess.run(["pdftotext", pdf, "-"], capture_output=True, text=True).stdout
        gate("装置" in pt or "路线" in pt, "PDF 文本可提取（中文未转曲）")
    else:
        warn(False, "pdffonts 不可用，跳过字体嵌入检查")

    # hygiene
    junk = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        for d in list(dirnames):
            if d in ("__pycache__", ".git", ".ipynb_checkpoints"):
                junk.append(os.path.join(dirpath, d))
        for f in filenames:
            if f in (".DS_Store",) or f.endswith(".pyc"):
                junk.append(os.path.join(dirpath, f))
    gate(not junk, "无 __pycache__ / .DS_Store / .pyc" + (f"；发现：{junk[:5]}" if junk else ""))
    links = [os.path.join(dp, n) for dp, dn, fn in os.walk(ROOT) for n in fn + dn
             if os.path.islink(os.path.join(dp, n))]
    gate(not links, "无符号链接" + (f"；{links[:5]}" if links else ""))

    # result.json contract
    res = json.load(open(os.path.join(ROOT, "results/result.json"), encoding="utf-8"))
    for key in ("case_id", "status", "artifacts", "sources", "uncertainty", "changes"):
        gate(key in res, f"result.json 含 {key}")
    gate(res["status"] == "ok", "result.json status=ok")

    print()
    if FAILS:
        print(f"RESULT: {len(FAILS)} gate(s) failed, {len(WARNS)} warning(s)")
        return 1
    print(f"RESULT: all gates passed ({len(WARNS)} warning(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
