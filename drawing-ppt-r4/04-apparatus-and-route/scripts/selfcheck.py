#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""结构自测：拿 6 组形态完全不同的材料跑同一条管线，看它是不是只会画示例那一种。

为什么要有这个脚本：示例图好看，不等于能处理"只有三个部件的线性装置"或
"材料只给了一段叙述、没有清单表"。本文件把这些边界固定下来，跑完给一张表，
任何一格 FAIL 都能定位到具体是哪一类输入塌了。

调用：
    python scripts/selfcheck.py [--keep]
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = []

TASK = ("# 任务\n\n把材料画成装置/步骤/路线示意图，并给可编辑源文件与自检结果。\n")


def case(name, expect, files, units=None, steps=None, phases=None, loops=None):
    CASES.append({"name": name, "expect": expect, "files": files,
                  "units": units, "steps": steps, "phases": phases, "loops": loops})


# ---------------------------------------------------------------- 用例定义

case("linear-min", ("success",), {
    "case.json": {"case_id": "t-linear", "title": "线性装置", "output_contract": {}},
    "task.md": TASK,
    "materials/apparatus.csv":
        "部件号,名称,类型,数量,规格,分组,来源\n"
        "U1,气瓶,气瓶,1,99.9%,气路,2.1\nU2,泵,泵,1,0-40 MPa,注入,2.1\n"
        "U3,釜,反应釜,1,100 mL,温控,2.1\n",
    "materials/pipes.csv":
        "起点,终点,介质,备注\nU1,U2,气,2.1\nU2,U3,液,2.1\n",
}, units=3, steps=0, phases=0)

case("branch-fanout", ("success",), {
    "case.json": {"case_id": "t-branch", "title": "一进三出", "output_contract": {}},
    "task.md": TASK,
    "materials/apparatus.csv":
        "部件号,名称,类型,数量,规格,分组,来源\n"
        "A1,储罐,储罐,1,10 L,进料,3.1\nA2,支路一,阀,1,DN10,支路,3.2\n"
        "A3,支路二,阀,1,DN10,支路,3.2\nA4,支路三,阀,1,DN10,支路,3.2\n"
        "A5,汇管,汇管,1,DN25,汇合,3.3\n",
    "materials/pipes.csv":
        "起点,终点,介质,备注\nA1,A2,液,3.2\nA1,A3,液,3.2\nA1,A4,液,3.2\n"
        "A2,A5,液,3.3\nA3,A5,液,3.3\nA4,A5,液,3.3\n",
}, units=5, steps=0, phases=0)

case("loop-steps", ("success",), {
    "case.json": {"case_id": "t-loop", "title": "含循环的步骤", "output_contract": {}},
    "task.md": TASK,
    "materials/steps.md":
        "1. 抽真空：抽至 10 Pa 以下，保持 30 min。\n"
        "2. 升压：每级 0.5 MPa，稳压 10 min。\n"
        "3. 判读：观察视窗内是否出现混相。\n"
        "4. 若不满足判据：返回第 2 步继续升压，直至出现混相或达到 32 MPa。\n"
        "5. 结束：记录平衡压力与温度。\n",
}, units=0, steps=5, phases=0, loops=1)

case("route-skipdep", ("success",), {
    "case.json": {"case_id": "t-dep", "title": "跨阶段依赖", "output_contract": {}},
    "task.md": TASK,
    "materials/route.md":
        "阶段一 取样\n- 目标：拿到代表性样品\n- 输出：样品清单\n\n"
        "阶段二 测试\n- 目标：测出基础参数\n- 输入：阶段一清单\n- 输出：参数表\n\n"
        "阶段三 建模\n- 目标：拟合出参数\n- 输入：阶段一清单、阶段二参数表\n- 输出：拟合结果\n",
}, units=0, steps=0, phases=3)

case("prose-only", ("success", "partial"), {
    "case.json": {"case_id": "t-prose", "title": "只有叙述", "output_contract": {}},
    "task.md": TASK,
    "materials/notes.md":
        "实验在一套自建装置上完成。气瓶经增压泵送入高压釜，釜内温度由恒温箱控制，"
        "出口接回压阀与气液分离器，最后进入气相色谱分析组成。"
        "整个流程分三步：先抽真空，再升压至目标压力，最后稳压并记录。\n",
})

case("empty", ("cannot_determine",), {
    "case.json": {"case_id": "t-empty", "title": "空材料", "output_contract": {}},
    "task.md": TASK,
    "materials/notes.md": "（本文件故意留空，用来验证“什么都不给”时会不会硬画。）\n",
})


# ---------------------------------------------------------------- 执行

def write_case(root, c):
    for rel, body in c["files"].items():
        p = os.path.join(root, rel)
        d = os.path.dirname(p)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(p, "w", encoding="utf-8", newline="") as f:
            if isinstance(body, str):
                f.write(body)
            else:
                f.write(json.dumps(body, ensure_ascii=False, indent=2))


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run_case(c, keep):
    root = tempfile.mkdtemp(prefix="sc-%s-" % c["name"])
    inp, out = os.path.join(root, "input"), os.path.join(root, "output")
    os.makedirs(inp)
    write_case(inp, c)
    pr = subprocess.run([sys.executable, os.path.join(HERE, "run.py"),
                         "--input", inp, "--out", out],
                        capture_output=True, text=True)
    res = {"name": c["name"], "ok": False, "why": ""}
    if not os.path.exists(os.path.join(out, "result.json")):
        res["why"] = "没有 result.json；stderr=%s" % (pr.stderr or "")[-300:]
        if not keep:
            shutil.rmtree(root, ignore_errors=True)
        return res

    r = _load(os.path.join(out, "result.json"))
    problems = []
    if r.get("status") not in c["expect"]:
        problems.append("status=%s（期望 %s）" % (r.get("status"), "/".join(c["expect"])))

    if r.get("status") == "cannot_determine":
        # 认不出来就该老实停下：既不该有图，也不该有"看起来成功了"的自检
        if os.path.exists(os.path.join(out, "figure.svg")):
            problems.append("cannot_determine 却仍然出了图")
        if not r.get("uncertainties"):
            problems.append("没说明为什么画不出来")
    else:
        for fn in ("figure.svg", "figure.pdf", "figure.png", "model.json",
                   "checks.json", "units.csv", "pipes.csv", "steps.csv", "phases.csv"):
            if not os.path.exists(os.path.join(out, fn)):
                problems.append("缺 %s" % fn)
        ck = _load(os.path.join(out, "checks.json"))
        for k in ("text_frame_conflicts", "text_overlap", "pipes_through_units",
                  "pipe_labels_missing", "orphan_arrows", "direction_conflicts",
                  "step_number_conflicts", "legend_conflicts"):
            if ck.get(k):
                problems.append("%s=%s" % (k, ck[k]))
        if ck.get("traceability", 0) < 0.999:
            problems.append("可追溯率 %.2f" % ck["traceability"])
        want = {"units": c["units"], "steps": c["steps"], "phases": c["phases"],
                "loops": c["loops"]}
        for k, v in want.items():
            if v is None:
                continue
            got = ck.get("counts", {}).get(k)
            if got != v:
                problems.append("%s=%s（期望 %s）" % (k, got, v))

    res["ok"] = not problems
    res["why"] = "；".join(problems)
    res["status"] = r.get("status")
    if not keep:
        shutil.rmtree(root, ignore_errors=True)
    else:
        res["dir"] = root
    return res


def main():
    keep = "--keep" in sys.argv
    rows = [run_case(c, keep) for c in CASES]
    w = max(len(r["name"]) for r in rows) + 2
    print("%-*s %-6s %-18s %s" % (w, "用例", "结果", "status", "说明"))
    print("-" * (w + 62))
    bad = 0
    for r in rows:
        print("%-*s %-6s %-18s %s" % (w, r["name"], "PASS" if r["ok"] else "FAIL",
                                      r.get("status") or "-", r["why"] or "-"))
        if not r["ok"]:
            bad += 1
    print("-" * (w + 62))
    print("%d/%d 通过" % (len(rows) - bad, len(rows)))
    if keep:
        for r in rows:
            if r.get("dir"):
                print("  保留：%s" % r["dir"])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
