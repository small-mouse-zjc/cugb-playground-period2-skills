#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""包体与产物自检：文件齐备性、SVG 分层与来源属性、导出件、表格、资源限额。

用法：
    python scripts/selfcheck.py --root .                      # 只查包体
    python scripts/selfcheck.py --root . --output preview      # 连产物一起查
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
REQUIRED = [
    "SKILL.md", "README.md", "GITHUB_URL.txt",
    "scripts/apparatus.py", "scripts/edit.py", "scripts/selfcheck.py",
    "environment/resources.yaml",
    "examples/case.apparatus.json", "examples/case.route.json",
    "examples/task.example.md", "examples/expected.example.json", "examples/ops.example.json",
]
TEXT_EXT = (".md", ".py", ".json", ".yaml", ".yml", ".csv", ".txt", ".jsonl")
RESULT_KEYS = ("case_id", "status", "layout", "editable_source", "exports",
               "export_check", "counts", "uncertainty", "change_log")


def q(tag):
    return "{%s}%s" % (SVG_NS, tag)


def check_svg(path):
    root = ET.parse(path).getroot()
    ids = {g.get("id") for g in root.iter(q("g"))}
    groups = list(root.iter(q("g")))
    issues, mode = [], ""
    comps, pipes = [], []
    if "layer-components" in ids:
        mode = "apparatus"
        for need in ("layer-pipes", "layer-components", "layer-legend"):
            if need not in ids:
                issues.append("缺少图层 %s" % need)
        comps = [g for g in groups if g.get("class") == "component"]
        pipes = [g for g in groups if g.get("class") == "pipe"]
        if not comps:
            issues.append("SVG 无元件组")
        for g in comps:
            if not g.get("data-source"):
                issues.append("元件缺 data-source：%s" % (g.get("id") or "?"))
            if g.find(q("rect")) is None:
                issues.append("元件缺矩形：%s" % (g.get("id") or "?"))
            if g.find(q("text")) is None:
                issues.append("元件缺文字：%s" % (g.get("id") or "?"))
        for g in pipes:
            if g.find(q("path")) is None:
                issues.append("管线缺路径：%s" % (g.get("id") or "?"))
            if not g.get("data-medium"):
                issues.append("管线缺介质类型：%s" % (g.get("id") or "?"))
    elif "layer-steps" in ids:
        mode = "route"
        for need in ("layer-stages", "layer-flow", "layer-steps", "layer-legend"):
            if need not in ids:
                issues.append("缺少图层 %s" % need)
        steps = [g for g in groups if g.get("class") == "step"]
        if not steps:
            issues.append("SVG 无步骤卡")
        for g in steps:
            if not g.get("data-source"):
                issues.append("步骤卡缺 data-source：%s" % (g.get("id") or "?"))
            if g.find(q("rect")) is None or g.find(q("text")) is None:
                issues.append("步骤卡缺矩形或文字：%s" % (g.get("id") or "?"))
    else:
        mode = "unknown"
        issues.append("SVG 既无 layer-components 也无 layer-steps，版式无法判定")
    return {"mode": mode, "components": len(comps), "pipes": len(pipes), "issues": issues}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--output", default="")
    args = ap.parse_args()
    root_dir = os.path.abspath(args.root)
    passed, failed = [], []

    def ok(c):
        passed.append(c)

    def bad(c):
        failed.append(c)

    for rel in REQUIRED:
        if os.path.exists(os.path.join(root_dir, rel)):
            ok("文件存在：%s" % rel)
        else:
            bad("缺文件：%s" % rel)

    text_files, total = [], 0
    for base, _, files in os.walk(root_dir):
        relb = os.path.relpath(base, root_dir)
        if relb.startswith(("preview", "preview_route", "preview_edit", ".git")):
            continue
        for f in files:
            if f.lower().endswith(TEXT_EXT):
                p = os.path.join(base, f)
                size = os.path.getsize(p)
                text_files.append((p, size))
                total += size
    if len(text_files) <= 50:
        ok("资源文件数 %d ≤ 50" % len(text_files))
    else:
        bad("资源文件数 %d 超限" % len(text_files))
    big = [p for p, s in text_files if s > 500 * 1024]
    if big:
        bad("单文件超 500KB：%s" % ", ".join(os.path.basename(p) for p in big))
    else:
        ok("单文件 ≤ 500KB")
    if total <= 2 * 1024 * 1024:
        ok("文本资源总量 %.1f KB ≤ 2MB" % (total / 1024.0))
    else:
        bad("文本资源总量 %.1f KB 超限" % (total / 1024.0))

    out = os.path.abspath(args.output) if args.output else os.path.join(root_dir, "preview")
    if os.path.isdir(out):
        svg = os.path.join(out, "apparatus.svg")
        if os.path.exists(svg):
            info = check_svg(svg)
            if info["issues"]:
                for i in info["issues"]:
                    bad("SVG 结构：%s" % i)
            else:
                ok("SVG 结构：%s，%d 元件 / %d 管线，分层且带来源" %
                   (info["mode"], info["components"], info["pipes"]))
        else:
            bad("缺 apparatus.svg")

        for name, floor in (("apparatus.png", 5000), ("apparatus.pdf", 3000)):
            p = os.path.join(out, name)
            if os.path.exists(p) and os.path.getsize(p) >= floor:
                ok("%s 存在，%.1f KB" % (name, os.path.getsize(p) / 1024.0))
            else:
                bad("%s 缺失或过小（需真实渲染）" % name)

        rj = os.path.join(out, "result.json")
        if os.path.exists(rj):
            with open(rj, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            for key in RESULT_KEYS:
                if key in data:
                    ok("result.json 字段：%s" % key)
                else:
                    bad("result.json 缺字段：%s" % key)
            if data.get("status") not in ("ok", "partial"):
                bad("result.json status 取值异常：%s" % data.get("status"))
        else:
            bad("缺 result.json")

        csvs = [n for n in ("component_list.csv", "link_list.csv", "route_steps.csv")
                if os.path.exists(os.path.join(out, n))]
        if csvs:
            for n in csvs:
                with open(os.path.join(out, n), "r", encoding="utf-8-sig") as fh:
                    rows = [r for r in fh.read().strip().splitlines() if r.strip()]
                if rows:
                    ok("%s：%d 行（含表头）" % (n, len(rows)))
                else:
                    bad("%s 为空" % n)
        else:
            bad("缺清单表（component_list / link_list / route_steps）")
    else:
        bad("产物目录不存在：%s" % out)

    print(json.dumps({"passed": len(passed), "failed": len(failed), "failures": failed},
                     ensure_ascii=False, indent=2))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
