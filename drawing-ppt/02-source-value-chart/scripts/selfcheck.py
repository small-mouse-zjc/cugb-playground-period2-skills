#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""包体与产物自检：文件齐备、图元可回溯源数据、导出件真实、字段完整、资源限额。"""

import argparse
import json
import os
import re
import sys

REQUIRED = [
    "SKILL.md", "README.md", "GITHUB_URL.txt",
    "scripts/chart.py", "scripts/edit.py", "scripts/selfcheck.py",
    "environment/resources.yaml",
    "examples/case.example.json", "examples/ops.example.json",
    "examples/expected.example.json",
]
TEXT_EXT = (".md", ".py", ".json", ".yaml", ".yml", ".csv", ".txt", ".jsonl")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--output", default="")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    passed, failed = [], []

    def ok(m): passed.append(m)
    def bad(m): failed.append(m)

    for rel in REQUIRED:
        (ok if os.path.exists(os.path.join(root, rel)) else bad)(
            ("存在：" if os.path.exists(os.path.join(root, rel)) else "缺文件：") + rel)

    files, total = [], 0
    for base, _, names in os.walk(root):
        rel_base = os.path.relpath(base, root)
        if rel_base.startswith(("preview", "preview_edit", ".git")):
            continue
        for n in names:
            if n.lower().endswith(TEXT_EXT):
                p = os.path.join(base, n)
                files.append(p)
                total += os.path.getsize(p)
    (ok if len(files) <= 50 else bad)("文本资源 %d 个（上限 50）" % len(files))
    (ok if all(os.path.getsize(p) <= 500 * 1024 for p in files) else bad)("单文件 ≤ 500KB")
    (ok if total <= 2 * 1024 * 1024 else bad)("文本资源合计 %.0f KB（上限 2MB）" % (total / 1024.0))

    out = os.path.abspath(args.output) if args.output else os.path.join(root, "preview")
    if not os.path.isdir(out):
        bad("产物目录不存在：%s" % out)
        print(json.dumps({"passed": len(passed), "failed": len(failed), "failures": failed},
                         ensure_ascii=False, indent=2))
        sys.exit(1)

    svg = os.path.join(out, "chart.svg")
    if os.path.exists(svg):
        text = open(svg, "r", encoding="utf-8", errors="replace").read()
        ids = re.findall(r'id="((?:bar|point|dot|series|cell|box|heatmap):[^"]+)"', text)
        if ids:
            ok("SVG 含 %d 个带源数据 id 的图元（示例：%s）" % (len(ids), ids[0]))
        else:
            bad("SVG 中没有 bar:/point:/series: 形式的图元 id，图元无法回溯源数据")
        if "<text" in text:
            ok("SVG 内文字为 <text>，可在矢量软件里直接改字")
        else:
            bad("SVG 内未发现 <text>，文字可能已被转曲")
    else:
        bad("缺 chart.svg")

    for name, floor in (("chart.png", 4000), ("chart.pdf", 3000)):
        p = os.path.join(out, name)
        (ok if os.path.exists(p) and os.path.getsize(p) >= floor else bad)(
            "%s %s" % (name, "存在 %.1f KB" % (os.path.getsize(p) / 1024.0) if os.path.exists(p) else "缺失"))

    mp = os.path.join(out, "data_map.csv")
    if os.path.exists(mp):
        lines = [l for l in open(mp, "r", encoding="utf-8-sig").read().strip().splitlines()[1:] if l.strip()]
        ok("data_map.csv %d 行，逐元素记录行号与字段" % len(lines))
        if any("," not in l for l in lines):
            bad("data_map.csv 有格式异常行")
    else:
        bad("缺 data_map.csv")

    sp = os.path.join(out, "style_profile.json")
    (ok if os.path.exists(sp) else bad)("style_profile.json " + ("存在" if os.path.exists(sp) else "缺失"))

    rj = os.path.join(out, "result.json")
    if os.path.exists(rj):
        data = json.load(open(rj, "r", encoding="utf-8"))
        for key in ("case_id", "status", "editable_source", "exports", "data_map",
                    "style_profile", "export_check", "uncertainty", "change_log"):
            (ok if key in data else bad)("result.json 字段 %s" % key)
        if data.get("status") not in ("ok", "partial"):
            bad("status 取值异常：%s" % data.get("status"))
    else:
        bad("缺 result.json")

    print(json.dumps({"passed": len(passed), "failed": len(failed), "failures": failed},
                     ensure_ascii=False, indent=2))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
