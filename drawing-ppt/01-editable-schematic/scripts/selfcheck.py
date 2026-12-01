#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""包体与产物自检：文件齐备性、SVG 可编辑结构、导出件、来源可追溯、资源限额。

用法：
    python scripts/selfcheck.py --root .            # 只检查包体
    python scripts/selfcheck.py --root . --output preview   # 连产物一起检查
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
REQUIRED = [
    "SKILL.md", "README.md", "GITHUB_URL.txt",
    "scripts/schematic.py", "scripts/edit.py", "scripts/selfcheck.py",
    "environment/resources.yaml",
    "examples/case.example.json", "examples/task.example.md",
    "examples/expected.example.json", "examples/ops.example.json",
]
TEXT_EXT = (".md", ".py", ".json", ".yaml", ".yml", ".csv", ".txt", ".jsonl")


def q(tag):
    return "{%s}%s" % (SVG_NS, tag)


def check_svg(path):
    issues = []
    tree = ET.parse(path)
    root = tree.getroot()
    ids = {g.get("id") for g in root.iter(q("g"))}
    for need in ("layer-nodes", "layer-edges", "layer-legend"):
        if need not in ids:
            issues.append("缺少图层 %s（不可分层编辑）" % need)
    nodes = [g for g in root.iter(q("g")) if g.get("class") == "node"]
    edges = [g for g in root.iter(q("g")) if g.get("class") == "edge"]
    if not nodes:
        issues.append("SVG 无实体节点")
    if not edges:
        issues.append("SVG 无关系边")
    for g in nodes:
        if not g.get("data-source"):
            issues.append("节点缺 data-source：%s" % (g.get("id") or "?"))
        if g.find(q("rect")) is None:
            issues.append("节点缺可编辑矩形：%s" % (g.get("id") or "?"))
        if not any(True for _ in g.iter(q("tspan"))) and g.find(q("text")) is None:
            issues.append("节点缺可选文字：%s" % (g.get("id") or "?"))
    for g in edges:
        if g.find(q("path")) is None:
            issues.append("关系边缺路径：%s" % (g.get("id") or "?"))
        if not g.get("data-kind"):
            issues.append("关系边缺 data-kind：%s" % (g.get("id") or "?"))
    return {"nodes": len(nodes), "edges": len(edges), "issues": issues}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--output", default="")
    args = ap.parse_args()

    root_dir = os.path.abspath(args.root)
    passed, failed = [], []

    def ok(c): passed.append(c)
    def bad(c): failed.append(c)

    for rel in REQUIRED:
        if os.path.exists(os.path.join(root_dir, rel)):
            ok("文件存在：%s" % rel)
        else:
            bad("缺文件：%s" % rel)

    # 资源限额（限定包体内的文本文件）
    text_files, total = [], 0
    for base, _, files in os.walk(root_dir):
        if os.path.relpath(base, root_dir).startswith(("preview", "preview_edit", ".git")):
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
        svg = os.path.join(out, "schematic.svg")
        if os.path.exists(svg):
            info = check_svg(svg)
            if info["issues"]:
                for i in info["issues"]:
                    bad("SVG 结构：%s" % i)
            else:
                ok("SVG 结构：%d 节点 / %d 关系，分三层且元素带来源" % (info["nodes"], info["edges"]))
            if info["nodes"] and info["edges"]:
                none_label = [g for g in ET.parse(svg).getroot().iter(q("g"))
                              if g.get("class") == "node" and not (g.find(q("text")) is not None)]
                if none_label:
                    bad("有节点缺少文字")
        else:
            bad("缺 schematic.svg")

        for name, floor in (("schematic.png", 5000), ("schematic.pdf", 3000)):
            p = os.path.join(out, name)
            if os.path.exists(p) and os.path.getsize(p) >= floor:
                ok("%s 存在，%.1f KB" % (name, os.path.getsize(p) / 1024.0))
            else:
                bad("%s 缺失或过小（需真实渲染）" % name)

        rj = os.path.join(out, "result.json")
        if os.path.exists(rj):
            with open(rj, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            for key in ("case_id", "status", "editable_source", "exports", "entity_relation",
                        "legend_map", "export_check", "uncertainty", "change_log"):
                if key in data:
                    ok("result.json 字段：%s" % key)
                else:
                    bad("result.json 缺字段：%s" % key)
            if data.get("status") not in ("ok", "partial"):
                bad("result.json status 取值异常：%s" % data.get("status"))
        else:
            bad("缺 result.json")

        csv_path = os.path.join(out, "entity_relation.csv")
        if os.path.exists(csv_path):
            with open(csv_path, "r", encoding="utf-8-sig") as fh:
                rows = [r for r in fh.read().strip().splitlines()[1:] if r.strip()]
            miss = [r for r in rows if r.startswith("relation,,")] or []
            if any(r.split(",")[-2].strip() == "" for r in rows if r.startswith("relation,")):
                bad("entity_relation.csv 有缺来源的关系行")
            else:
                ok("entity_relation.csv：%d 行，关系均带来源" % len(rows))
        else:
            bad("缺 entity_relation.csv")
    else:
        bad("产物目录不存在：%s" % out)

    print(json.dumps({"passed": len(passed), "failed": len(failed), "failures": failed},
                     ensure_ascii=False, indent=2))
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
