#!/usr/bin/env python3
"""交付前自查：包结构、manifest 路径、图—表 id 对齐、脏文件。

    python tools/selfcheck_package.py                 # 检查当前包目录
    python tools/selfcheck_package.py --zip ../03-pathway-mechanism.zip
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED = ["arm_manifest.json", "README.md", "Dockerfile", "requirements.txt",
            "SKILL.md", "GITHUB_URL.txt", "src/reproduce.py", "traces/trace.jsonl"]
DIRTY = re.compile(r"(__pycache__|\.DS_Store|\.pyc$|\.ipynb_checkpoints|\.idea|\.vscode)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--zip", default=None)
    a = ap.parse_args()
    root = a.root
    fails, warns = [], []

    def ok(msg):
        print(f"  OK   {msg}")

    def bad(msg):
        fails.append(msg)
        print(f"  FAIL {msg}")

    def warn(msg):
        warns.append(msg)
        print(f"  WARN {msg}")

    print(f"包目录：{root}")
    for f in REQUIRED:
        p = os.path.join(root, f)
        (ok if os.path.isfile(p) else bad)(f"{f} 存在")

    mpath = os.path.join(root, "arm_manifest.json")
    manifest = {}
    if os.path.isfile(mpath):
        manifest = json.load(open(mpath, encoding="utf-8"))
        for key in ("paper", "entrypoint", "environment", "execution", "expected_outputs", "trace", "handoff"):
            (ok if key in manifest else bad)(f"manifest 字段 {key}")
        if manifest.get("paper", {}).get("challenge_id") != "challenge-83d4f050":
            bad("manifest.paper.challenge_id 不是 challenge-83d4f050")

        paths = []
        ex = manifest.get("execution", {})
        for k in ("log_path",):
            if ex.get(k):
                paths.append(ex[k])
        for art in ex.get("artifacts", []):
            paths.append(art if isinstance(art, str) else art.get("path"))
        for eo in manifest.get("expected_outputs", []):
            paths.append(eo.get("path"))
        for k in ("entrypoint", "trace"):
            v = manifest.get(k)
            if isinstance(v, str):
                paths.append(v)
            elif isinstance(v, dict):
                if v.get("path"):
                    paths.append(v["path"])
        for h in manifest.get("handoff", {}).get("files", []):
            paths.append(h if isinstance(h, str) else h.get("path"))
        for p in [x for x in paths if x]:
            full = os.path.join(root, p)
            (ok if os.path.exists(full) else bad)(f"manifest 路径存在：{p}")

        # wall_time 与 run.log 一致
        logp = os.path.join(root, ex.get("log_path", ""))
        if os.path.isfile(logp):
            m = re.search(r"wall_time_s=([\d.]+)", open(logp, encoding="utf-8").read())
            if not m:
                bad("run.log 未记录 wall_time_s")
            elif abs(float(m.group(1)) - float(ex.get("wall_time_s", -1))) > 1e-9:
                bad(f"manifest wall_time_s={ex.get('wall_time_s')} 与 run.log={m.group(1)} 不一致")
            else:
                ok(f"wall_time_s 与 run.log 一致（{m.group(1)}s）")

    # 图表 id 对齐
    res = os.path.join(root, "results")
    ents = os.path.join(res, "entities.csv")
    edges = os.path.join(res, "edges.csv")
    svg = os.path.join(res, "figure.svg")
    if os.path.isfile(svg):
        s = open(svg, encoding="utf-8").read()
        ok(f"SVG 文本对象 {s.count('<text ')} 个")
        if "font-family" not in s:
            bad("SVG 未声明 font-family")
        for f, col in ((ents, "entity_id"), (edges, "edge_id")):
            if not os.path.isfile(f):
                bad(f"缺少 {os.path.basename(f)}")
                continue
            rows = list(csv.DictReader(open(f, encoding="utf-8-sig")))
            attr = "data-entity-id" if col == "entity_id" else "data-edge-id"
            miss = [r[col] for r in rows if f'{attr}="{r[col]}"' not in s]
            (ok if not miss else bad)(f"{col}: {len(rows) - len(miss)}/{len(rows)} 在 SVG 中可定位"
                                      + (f"，缺 {miss[:3]}" if miss else ""))
    for f in ("figure.pdf", "figure.png", "validation.json", "data_map.csv", "compartments.json"):
        (ok if os.path.exists(os.path.join(res, f)) else bad)(f"results/{f} 存在")

    # 脏文件 / 软链 / 绝对路径痕迹
    n_bad = 0
    for dirpath, dirnames, filenames in os.walk(root):
        for name in list(dirnames) + filenames:
            full = os.path.join(dirpath, name)
            if DIRTY.search(name):
                bad(f"脏文件：{os.path.relpath(full, root)}")
                n_bad += 1
            if os.path.islink(full):
                bad(f"软链：{os.path.relpath(full, root)} -> {os.readlink(full)}")
                n_bad += 1
    if n_bad == 0:
        ok("无 __pycache__/.DS_Store/软链")

    # 绝对路径泄漏（源码与文档里不应出现本机路径）
    leaks = []
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            if not name.endswith((".py", ".md", ".json", ".csv", ".txt", ".jsonl")):
                continue
            p = os.path.join(dirpath, name)
            try:
                t = open(p, encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            if os.path.basename(p) == "selfcheck_package.py":
                continue
            for pat in ("/bohr-work" + "space/", "/run/csi" + "/", "/Us" + "ers/"):
                if pat in t:
                    leaks.append(f"{os.path.relpath(p, root)}: {pat}")
    (ok if not leaks else warn)("无本机绝对路径" + ("" if not leaks else f"（{leaks[:3]}）"))

    # GITHUB_URL 首行
    gp = os.path.join(root, "GITHUB_URL.txt")
    if os.path.isfile(gp):
        first = open(gp, encoding="utf-8").read().splitlines()[0].strip()
        want = "https://github.com/small-mouse-zjc/cugb-playground-period2-skills/tree/main/drawing-ppt/03-pathway-mechanism-v2"
        (ok if first == want else bad)(f"GITHUB_URL.txt 首行：{first[:60]}")

    # zip 结构
    if a.zip and os.path.isfile(a.zip):
        with zipfile.ZipFile(a.zip) as z:
            names = z.namelist()
            tops = {n.split("/")[0] for n in names}
            if "arm_manifest.json" in names:
                ok("zip 顶层直接是 arm_manifest.json")
            else:
                bad(f"zip 顶层不是包内容，而是 {sorted(tops)[:3]}")
            # contents layout: names are already package-relative
            inner = set(names) if "arm_manifest.json" in names else {n.split("/", 1)[1] for n in names if "/" in n}
            if mpath and os.path.isfile(mpath):
                miss = [p for p in paths if p and p not in inner]
                (ok if not miss else bad)(f"zip 内 manifest 路径齐全" + (f"，缺 {miss[:3]}" if miss else ""))
            if any(DIRTY.search(n) for n in names):
                bad("zip 内含脏文件")

    print()
    print(f"结论：{'通过' if not fails else '不通过'}（fail {len(fails)} / warn {len(warns)}）")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
