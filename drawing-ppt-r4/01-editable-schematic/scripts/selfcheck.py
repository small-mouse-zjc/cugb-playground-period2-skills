#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验收：几何硬伤、可编辑性、可追溯性、契约、产物一致性。退出码 0 全过，2 有缺项。"""

import argparse
import csv
import json
import os
import re
import sys

REQUIRED = ["schematic.svg", "schematic.pdf", "figure_model.json", "entities.csv",
            "relations.csv", "legend.csv", "checks.json", "export_report.md",
            "revision_log.md", "result.json"]

PLACEHOLDERS = ["TODO", "待补", "xxx", "XXX", "（待译）", "占位", "lorem", "FIXME",
                "example.com", "<INSERT", "placeholder text"]
STATUS = ("success", "partial", "cannot_determine", "rejected")


def read_text(p):
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    a = ap.parse_args()
    out = a.out
    issues, warns = [], []

    if not os.path.isdir(out):
        print("FAIL 输出目录不存在: %s" % out)
        return 2

    files = {}
    for root, _d, fs in os.walk(out):
        for fn in fs:
            full = os.path.join(root, fn)
            files[os.path.relpath(full, out).replace("\\", "/")] = full

    # 1. result.json
    res = None
    rj = os.path.join(out, "result.json")
    if not os.path.isfile(rj):
        issues.append("缺 result.json")
    else:
        try:
            res = json.loads(read_text(rj))
        except Exception as e:
            issues.append("result.json 无法解析: %s" % e)
    if isinstance(res, dict):
        if not res.get("case_id"):
            issues.append("result.json 缺 case_id")
        if res.get("status") not in STATUS:
            issues.append("status 非法: %r" % res.get("status"))
        if not isinstance(res.get("artifacts"), list):
            issues.append("artifacts 不是数组")
        if not isinstance(res.get("uncertainties"), list):
            issues.append("uncertainties 不是数组")
        contract = None
        for cand in ("/input/case.json", os.path.join(os.path.dirname(out), "input", "case.json")):
            if os.path.isfile(cand):
                try:
                    contract = json.loads(read_text(cand)).get("output_contract")
                    break
                except Exception:
                    pass
        if isinstance(contract, dict):
            keys = list(contract.keys())
        elif isinstance(res.get("output_contract_keys"), list) and res["output_contract_keys"]:
            keys = res["output_contract_keys"]
        else:
            keys = REQUIRED
        for k in keys:
            if k not in res:
                issues.append("result.json 缺契约键: %s" % k)
            elif res[k] in (None, "", [], {}):
                issues.append("契约键为空: %s" % k)
        listed = {}
        for it in res.get("artifacts") or []:
            if isinstance(it, dict):
                listed[it.get("path")] = it
            elif isinstance(it, str):
                listed[it] = {}
        disk = set(files) - {"result.json"}
        for p in sorted(disk - set(listed)):
            issues.append("磁盘有但 artifacts 未登记: %s" % p)
        for p in sorted(set(listed) - disk):
            issues.append("artifacts 登记了不存在的文件: %s" % p)

    # 2. 必备产物
    for r in REQUIRED:
        if r not in files:
            issues.append("缺必备产物: %s" % r)
        elif os.path.getsize(files[r]) == 0:
            issues.append("必备产物为空: %s" % r)

    # 3. 可编辑性：SVG 必须是文字 + 分层
    svg = files.get("schematic.svg")
    if svg and os.path.getsize(svg) > 0:
        s = read_text(svg)
        if "<svg" not in s:
            issues.append("schematic.svg 不是合法 SVG")
        n_text = len(re.findall(r"<text\b", s))
        if n_text < 1:
            issues.append("schematic.svg 没有任何 <text>：文字被转成了路径或位图，不可编辑")
        layers = re.findall(r'id="(layer-[a-z]+)"', s)
        for need in ("layer-nodes", "layer-edges", "layer-legend"):
            if need not in layers:
                issues.append("schematic.svg 缺图层: %s" % need)

    # 4. 导出件可用性
    pdf = files.get("schematic.pdf")
    if pdf and os.path.getsize(pdf) > 0:
        head = open(pdf, "rb").read(8)
        if not head.startswith(b"%PDF"):
            issues.append("schematic.pdf 头部不是 %PDF")
        body = open(pdf, "rb").read()
        if b"/STSong" not in body and b"/Type0" not in body:
            warns.append("schematic.pdf 未使用 Type0 字体，中文可能不可选")
    if "schematic.png" in files:
        if os.path.getsize(files["schematic.png"]) < 5000:
            warns.append("schematic.png 过小（可能空白）")

    # 5. 几何硬伤与自洽
    ck = files.get("checks.json")
    if ck:
        try:
            c = json.loads(read_text(ck))
            if c.get("node_overlaps", 0) != 0:
                issues.append("节点重叠 %s 对（必须为 0）" % c.get("node_overlaps"))
            if c.get("text_overflow_nodes", 0) != 0:
                issues.append("文字溢出 %s 个节点（必须为 0）" % c.get("text_overflow_nodes"))
            if (c.get("traceability") or 0) < 0.95:
                issues.append("可追溯率 %.2f 低于 0.95" % (c.get("traceability") or 0))
            if c.get("text_frame_conflicts", 0) != 0:
                issues.append("文字压/贴框线 %s 处（必须为 0）" % c.get("text_frame_conflicts"))
            if c.get("legend_matches_used_types") is False:
                issues.append("图例与图中实际使用的关系类型不一致")
        except Exception as e:
            issues.append("checks.json 读取失败: %s" % e)

    # 6. 清单完整性
    for name, need in (("entities.csv", ["id", "label", "source"]),
                       ("relations.csv", ["from", "to", "type", "source"]),
                       ("legend.csv", ["key", "label", "color"])):
        p = files.get(name)
        if not p:
            continue
        try:
            with open(p, "r", encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))
            if not rows:
                issues.append("%s 为空" % name)
                continue
            head = [h.strip() for h in rows[0]]
            for k in need:
                if k not in head:
                    issues.append("%s 缺列: %s" % (name, k))
            if len(rows) < 2:
                warns.append("%s 只有表头，无数据行" % name)
        except Exception as e:
            issues.append("%s 读取失败: %s" % (name, e))

    # 7. 占位符与本机路径
    for rel, full in files.items():
        if rel.lower().endswith((".png", ".jpg", ".pdf", ".zip")):
            continue
        try:
            txt = read_text(full)
        except Exception:
            continue
        for ph in PLACEHOLDERS:
            if ph in txt:
                issues.append("%s 含占位符: %s" % (rel, ph))
        if re.search(r"[A-Za-z]:\\\\Users\\\\|/Users/[a-z]", txt):
            warns.append("%s 含本机绝对路径" % rel)

    print("检查目录: %s" % out)
    print("文件数: %d" % len(files))
    if warns:
        print("\n提示（不阻断）:")
        for w in warns:
            print("  - " + w)
    if issues:
        print("\n未通过 %d 项:" % len(issues))
        for i in issues:
            print("  x " + i)
        return 2
    print("\n全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
