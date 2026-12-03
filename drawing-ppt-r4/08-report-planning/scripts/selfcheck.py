#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检：从空目录重跑一次完整规划，逐项核对内容组织契约。"""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PASS, FAIL = [], []


def ok(name: str, cond: bool, detail: str = ""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name +
          (("  <- " + str(detail)) if detail and not cond else ""))


def main() -> int:
    out = os.path.join(ROOT, "preview")
    if os.path.isdir(out):          # 目录被 Office 临时占用时逐文件清，不中断自检
        for base, _dirs, files in os.walk(out, topdown=False):
            for f in files:
                try:
                    os.remove(os.path.join(base, f))
                except OSError:
                    pass
            try:
                os.rmdir(base)
            except OSError:
                pass

    print("[1] 包结构")
    for rel in ("SKILL.md", "README.md", "GITHUB_URL.txt", "environment/resources.yaml",
                "scripts/plan.py", "scripts/paper.py", "scripts/render.py",
                "scripts/selfcheck.py", "examples/paper.example.txt",
                "examples/case.example.json"):
        ok("存在 " + rel, os.path.exists(os.path.join(ROOT, rel)))
    g = open(os.path.join(ROOT, "GITHUB_URL.txt"), encoding="utf-8").read().splitlines()
    ok("GITHUB_URL 首行是 https", bool(g) and g[0].startswith("https://"))
    ok("GITHUB_URL 次行为 SKILL.md", len(g) > 1 and g[1].strip() == "SKILL.md")

    print("[2] 跑一次完整规划")
    r = subprocess.run([sys.executable, "plan.py",
                        "--paper", os.path.join(ROOT, "examples", "paper.example.txt"),
                        "--case", os.path.join(ROOT, "examples", "case.example.json"),
                        "--out", out,
                        "--plan", os.path.join(ROOT, "examples", "plan.example.json")], cwd=HERE, capture_output=True, text=True)
    ok("plan.py 正常退出", r.returncode == 0, r.stderr[-400:])
    res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    ok("结果状态 ok", res["status"] == "ok", res.get("issues"))

    print("[3] 时间预算")
    cfg = json.load(open(os.path.join(ROOT, "examples", "case.example.json"), encoding="utf-8"))
    want = cfg["minutes"] * 60
    ok("总时长等于设定", abs(res["total_seconds"] - want) < 1e-6,
       res.get("total_seconds"))
    ok("偏差在 5% 内", abs(res["budget_deviation"]) <= 0.05, res.get("budget_deviation"))
    tb = list(csv.DictReader(open(os.path.join(out, "time_budget.csv"), encoding="utf-8-sig")))
    ok("时间表覆盖全部页", len(tb) == res["pages"], (len(tb), res["pages"]))
    ok("累计占比末端为 100%", tb[-1]["占比"].startswith("100"), tb[-1]["占比"])
    secs = [int(p["秒"]) for p in tb]
    ok("每页 20–150 秒", all(20 <= s <= 150 for s in secs), secs)

    print("[4] 页级结构")
    pages = res["page_map"]
    kinds = [p["kind"] for p in pages]
    ok("封面在首页", kinds[0] == "cover", kinds[0])
    ok("第二页是一页看清", kinds[1] == "roadmap", kinds[1])
    ok("结论在末页", kinds[-1] == "conclusion", kinds[-1])
    ok("含问题/方法/结果三段", all(k in kinds for k in ("bg", "method", "result")), kinds)
    ok("顺序为 问题→方法→结果",
       kinds.index("bg") < kinds.index("method") < kinds.index("result"), kinds)
    ok("每页有 § 定位", all("§" in p["locator"] for p in pages))
    ok("每页主张 ≤46 字", all(len(p["claim"]) <= 46 for p in pages),
       max(len(p["claim"]) for p in pages))
    ok("主张不重复",
       len({p["claim"] for p in pages}) == len(pages))
    ok("证据强度取值合法",
       all(p["strength"] in ("-", "weak", "medium", "strong") for p in pages))

    print("[5] 证据溯源")
    import paper  # noqa: E402
    data = paper.parse(os.path.join(ROOT, "examples", "paper.example.txt"),
                       os.path.join(out, "_chk"))
    pool = {re.sub(r"[^\d.]", "", n.split()[0]) for f in data["facts"] for n in f["numbers"]}
    bad = []
    for p in pages:
        for n in paper.NUMERIC.findall(p["claim"]):
            key = re.sub(r"[^\d.]", "", n.split()[0])
            if key not in pool:
                bad.append((p["no"], n))
    ok("页面读数全部来自源材料", not bad, bad[:4])
    err = [i for i in res["issues"] if i["level"] == "error"]
    ok("没有 error 级问题", not err, err[:3])

    print("[6] 问答准备")
    qa = res["qa"]
    ok("问答至少 3 条", len(qa) >= 3, len(qa))
    ok("每条问答都有绑定页", all(isinstance(q["page"], int) and q["page"] >= 1 for q in qa))
    ok("每条问答都有 § 定位", all("§" in q["locator"] for q in qa))
    ok("问答类别不重复", len({q["cat"] for q in qa}) == len(qa), [q["cat"] for q in qa])
    ok("问答回答不是空的", all(len(q["a"]) > 10 for q in qa))

    print("[7] 交付件")
    for f in ("deck.pptx", "deck.pdf", "outline.json", "outline.md",
              "page_evidence.csv", "time_budget.csv"):
        ok("存在 " + f, os.path.exists(os.path.join(out, f)))
    ok("PDF 大于 100KB", os.path.getsize(os.path.join(out, "deck.pdf")) > 100_000)
    pngs = [p for p in os.listdir(out) if re.match(r"slide_\d\d\.png$", p)]
    ok("抽样页图 8 张", len(pngs) == 8, len(pngs))
    from pptx import Presentation  # noqa: E402
    prs = Presentation(os.path.join(out, "deck.pptx"))
    ok("pptx 页数与结构一致", len(prs.slides) == res["pages"], len(prs.slides))
    notes = [s.notes_slide.notes_text_frame.text.strip() for s in prs.slides]
    ok("每页都有讲稿备注", all(len(n) > 4 for n in notes))
    ok("备注不复述主张",
       all(notes[i][:8] not in pages[i]["claim"] for i in range(len(pages))))
    md = open(os.path.join(out, "outline.md"), encoding="utf-8").read()
    ok("提纲含问答段", "## 问答准备" in md)
    ok("提纲含每页讲法", md.count("- 讲法：") == res["pages"], md.count("- 讲法："))

    print("[8] 包体")
    files, total, big = 0, 0, ("", 0)
    for base, _, fs in os.walk(ROOT):
        for f in fs:
            p = os.path.join(base, f)
            sz = os.path.getsize(p)
            files += 1
            total += sz
            if sz > big[1]:
                big = (os.path.relpath(p, ROOT), sz)
    ok("文件数 ≤ 50", files <= 50, files)
    ok("总体积 ≤ 2MB", total <= 2 * 1024 * 1024, "%.2f MB" % (total / 1048576))
    ok("单文件 ≤ 500KB", big[1] <= 500 * 1024, "%s %.0fKB" % (big[0], big[1] / 1024))

    print("\n通过 %d/%d" % (len(PASS), len(PASS) + len(FAIL)))
    if FAIL:
        print("未通过：" + "；".join(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())

