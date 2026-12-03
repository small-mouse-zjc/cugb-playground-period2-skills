#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检：从空目录重跑两轮编辑 + 一次回退，逐项核对交付契约。

用法：python selfcheck.py [--out <包根>]
默认对包根下的 preview / preview_revert 重跑，最后打印 通过 N/N。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PASS, FAIL = [], []


def ok(name: str, cond: bool, detail: str = ""):
    (PASS if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  <- " + detail) if detail and not cond else ""))


def run(args: list[str]):
    r = subprocess.run([sys.executable] + args, cwd=HERE, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-800:], r.stderr[-800:])
    return r


def clear_dir(path: str):
    """清空目录内容但保留目录本身：Windows 上目录句柄偶被占用，删不掉整棵树。"""
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)
        return
    for name in os.listdir(path):
        p = os.path.join(path, name)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        else:
            try:
                os.remove(p)
            except OSError:
                pass


def main() -> int:
    out = os.path.join(ROOT, "preview")
    clear_dir(out)
    rev = tempfile.mkdtemp(prefix="deck-revert-")   # 回退验证不落交付目录

    # 起始稿与四张图都在临时目录现场生成，包里不留任何二进制
    build = tempfile.mkdtemp(prefix="deck-build-")
    figdir = os.path.join(build, "figures")
    deck = os.path.join(build, "starting_deck.pptx")
    spec = os.path.join(ROOT, "examples", "deck_spec.json")

    b1 = run(["gen_example_figure.py", "--out", figdir])
    ok("现场生成四张示例图",
       b1.returncode == 0 and os.path.isdir(figdir) and len(os.listdir(figdir)) == 4,
       (b1.stdout + b1.stderr)[-300:])
    b2 = run(["make_example_deck.py", "--spec", spec, "--figdir", figdir, "--out", deck])
    ok("现场生成 14 页起始稿", b2.returncode == 0 and os.path.exists(deck),
       (b2.stdout + b2.stderr)[-300:])

    tpl = os.path.join(ROOT, "examples", "template.example.json")
    ops1 = os.path.join(ROOT, "examples", "ops.example.json")

    # 换图指令写的是相对路径，这里解析到本轮生成的图目录
    ops2_raw = json.load(open(os.path.join(ROOT, "examples", "ops.round2.json"),
                             encoding="utf-8"))
    for op in ops2_raw["ops"]:
        if op.get("op") == "set_figure":
            op["image"] = os.path.join(figdir, os.path.basename(op["image"]))
    ops2 = os.path.join(build, "ops.round2.json")
    json.dump(ops2_raw, open(ops2, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    print("[1] 包结构")
    for rel in ("SKILL.md", "README.md", "GITHUB_URL.txt", "environment/resources.yaml",
                "examples/deck_spec.json", "examples/ops.example.json",
                "examples/ops.round2.json", "examples/template.example.json",
                "scripts/render.py", "scripts/deckedit.py", "scripts/selfcheck.py",
                "scripts/gen_example_figure.py", "scripts/make_example_deck.py"):
        ok("存在 " + rel, os.path.exists(os.path.join(ROOT, rel)))

    gurl = open(os.path.join(ROOT, "GITHUB_URL.txt"), encoding="utf-8").read().splitlines()
    ok("GITHUB_URL 首行是 https 链接", bool(gurl) and gurl[0].startswith("https://"))
    ok("GITHUB_URL 次行为 SKILL.md", len(gurl) > 1 and gurl[1].strip() == "SKILL.md")

    print("[2] 重跑两轮编辑")
    r1 = run(["deckedit.py", "--deck", deck, "--ops", ops1, "--out", out, "--template", tpl])
    j1 = json.loads(r1.stdout.strip().splitlines()[-1]) if r1.stdout.strip() else {}
    ok("第一轮返回 ok", j1.get("status") == "ok", str(j1))
    ok("第一轮 6 条操作全部落地", j1.get("applied") == 6 and j1.get("skipped") == 0, str(j1))
    ok("第一轮 0 问题", j1.get("issues") == 0, str(j1))
    ok("第一轮导出 PDF", j1.get("pdf") is True)
    ok("第一轮导出 6 张抽样页图", j1.get("png") == 6, str(j1.get("png")))

    r2 = run(["deckedit.py", "--deck", deck, "--ops", ops2, "--out", out, "--template", tpl])
    j2 = json.loads(r2.stdout.strip().splitlines()[-1]) if r2.stdout.strip() else {}
    ok("第二轮返回 ok", j2.get("status") == "ok", str(j2))
    ok("第二轮 4 条操作全部落地", j2.get("applied") == 4 and j2.get("skipped") == 0, str(j2))
    ok("删一页插一页后仍是 14 页", j2.get("pages") == 14, str(j2.get("pages")))

    print("[3] 交付件")
    res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    for k in ("case_id", "status", "version", "pages", "ops", "diff", "issues",
              "outputs", "versions", "render", "uncertainty"):
        ok("result.json 有 " + k, k in res)
    ok("版本号递增到 2", res.get("version") == 2, str(res.get("version")))
    ok("父版本指向 1", res.get("parent_version") == 1, str(res.get("parent_version")))
    ok("渲染引擎是 powerpoint", res["render"]["engine"] == "powerpoint", str(res["render"]))
    ok("没有 error 级问题", not [i for i in res["issues"] if i["level"] == "error"],
       str(res["issues"])[:200])

    pdf = os.path.join(out, "deck.pdf")
    ok("deck.pdf 存在且 > 100KB", os.path.exists(pdf) and os.path.getsize(pdf) > 100_000,
       str(os.path.getsize(pdf) if os.path.exists(pdf) else 0))
    pngs = [p for p in os.listdir(out) if re.match(r"slide_\d\d\.png$", p)]
    ok("6 张抽样页图齐全", len(pngs) == 6, str(len(pngs)))
    ok("抽样含封面与插页", {"slide_01.png", "slide_12.png"} <= set(pngs), str(sorted(pngs)))
    ok("每张页图 > 25KB", all(os.path.getsize(os.path.join(out, p)) > 25_000 for p in pngs))

    print("[4] 差异与版本")
    diff = open(os.path.join(out, "diff.md"), encoding="utf-8").read()
    ok("diff 写明页数变化", "页数：14 → 14" in diff)
    ok("diff 记了新增页", "## 新增" in diff)
    ok("diff 记了删除页", "## 删除" in diff)
    ok("整段顺移合并成一行", "整体后移" in diff)
    ok("diff 记了本轮操作", "## 本轮操作" in diff)
    ok("diff 记了页码重排", "page_no" in diff)

    idx = json.load(open(os.path.join(out, "versions", "index.json"), encoding="utf-8"))
    vs = idx["versions"]
    ok("版本表有 2 条", len(vs) == 2, str(len(vs)))
    ok("版本链 0→1→2", vs[0]["parent"] == 0 and vs[1]["parent"] == 1)
    for v in ("v01", "v02"):
        d = os.path.join(out, "versions", v)
        ok(v + " 有 model 与 diff",
           all(os.path.exists(os.path.join(d, f)) for f in ("model.json", "diff.md")))
        ok(v + " 有 pptx 快照", os.path.exists(os.path.join(d, "deck.pptx")))

    model = json.load(open(os.path.join(out, "deck_model.json"), encoding="utf-8"))
    ok("模型 14 页", len(model["slides"]) == 14)
    ok("插入页有 kicker", model["slides"][11]["kicker"] == "下一步",
       str(model["slides"][11]["kicker"]))
    ok("第 4 页保持一张图", model["slides"][3]["pictures"] >= 1,
       str(model["slides"][3]["pictures"]))
    pns = [s for s in model["slides"] if any(re.match(r"^\d+ / 14$", f["text"]) for f in s["footer"])]
    ok("14 页页码连续重排", len(pns) == 14, str(len(pns)))
    ok("页码序与页序一致",
       all(any(f["text"].startswith("%d / " % s["no"]) for f in s["footer"])
           for s in model["slides"]))

    print("[5] 化学式与数值")
    sys.path.insert(0, HERE)
    import deckedit  # noqa: E402
    from pptx import Presentation  # noqa: E402
    prs = Presentation(os.path.join(out, "versions", "v02", "deck.pptx"))
    bare = []
    for slide in prs.slides:
        for sh in slide.shapes:
            if not sh.has_text_frame:
                continue
            for para in sh.text_frame.paragraphs:
                for r in para.runs:
                    if r._r.get_or_add_rPr().get("baseline"):
                        continue
                    if re.fullmatch(r"S\d+", (r.text or "").strip()):
                        continue
                    if any(sub for _, sub in deckedit._chem_segments(r.text or "")):
                        bare.append(r.text)
    ok("化学式数字全部降为下标（run 级）", not bare, str(bare[:6]))
    ev = json.load(open(ops2, encoding="utf-8"))
    ok("第二轮 ops 登记了新引入的读数",
       any(o.get("evidence") for o in ev["ops"]))

    print("[6] 回退")
    run(["deckedit.py", "--deck", deck, "--ops", ops1, "--out", rev, "--template", tpl])
    run(["deckedit.py", "--deck", deck, "--ops", ops2, "--out", rev, "--template", tpl])
    r3 = run(["deckedit.py", "--deck", deck, "--revert", "1", "--out", rev])
    j3 = json.loads(r3.stdout.strip().splitlines()[-1]) if r3.stdout.strip() else {}
    ok("回退成功", j3.get("kind") == "revert" and j3.get("version") == 3, str(j3))
    idx3 = json.load(open(os.path.join(rev, "versions", "index.json"), encoding="utf-8"))
    ok("回退版母版号指向 v1", idx3["versions"][-1]["parent"] == 1)
    ok("回退版也导出了 PDF", os.path.exists(os.path.join(rev, "deck.pdf")))
    res3 = json.load(open(os.path.join(rev, "result.json"), encoding="utf-8"))
    ok("回退版 result 标 kind=revert", res3.get("kind") == "revert")
    shutil.rmtree(rev, ignore_errors=True)

    print("[7] 包体")
    shutil.rmtree(build, ignore_errors=True)
    skip = {"preview", "dist", "__pycache__", ".git"}
    allow = {".md", ".py", ".json", ".yaml", ".yml", ".txt", ".csv"}
    files, total, biggest = 0, 0, ("", 0)
    non_text = []
    for base, dirs, fs in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in fs:
            p = os.path.join(base, f)
            sz = os.path.getsize(p)
            files += 1
            total += sz
            if sz > biggest[1]:
                biggest = (os.path.relpath(p, ROOT), sz)
            if os.path.splitext(f)[1].lower() not in allow:
                non_text.append(os.path.relpath(p, ROOT))
    ok("包内没有二进制资源", not non_text, str(non_text[:5]))
    ok("文件数 ≤ 50", files <= 50, str(files))
    ok("总体积 ≤ 2MB", total <= 2 * 1024 * 1024, "%.2f MB" % (total / 1048576))
    ok("单文件 ≤ 500KB", biggest[1] <= 500 * 1024, "%s %.0fKB" % (biggest[0], biggest[1] / 1024))
    ok("无软链", not any(os.path.islink(os.path.join(b, f))
                        for b, _, fs in os.walk(ROOT) for f in fs))

    print("\n通过 %d/%d" % (len(PASS), len(PASS) + len(FAIL)))
    if FAIL:
        print("未通过：" + "；".join(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
