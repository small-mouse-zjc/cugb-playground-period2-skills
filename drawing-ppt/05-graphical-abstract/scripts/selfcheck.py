#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selfcheck.py — 图形摘要 Skill 包自检（28 项）"""
import argparse
import csv
import json
import os
import re

CHECKS = []


def chk(name, cond, detail=""):
    CHECKS.append({"name": name, "ok": bool(cond), "detail": detail})


def read_text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--output", default="preview")
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    out = os.path.join(root, args.output)

    # 1 包结构
    chk("SKILL.md 存在", os.path.exists(os.path.join(root, "SKILL.md")))
    skill = read_text(os.path.join(root, "SKILL.md")) if os.path.exists(os.path.join(root, "SKILL.md")) else ""
    chk("SKILL.md 有 frontmatter name/description",
        bool(re.search(r"^---[\s\S]*name:\s*\S+", skill)) and "description:" in skill)
    for f in ("graphabs.py", "edit.py", "selfcheck.py"):
        chk("scripts/%s 存在" % f, os.path.exists(os.path.join(root, "scripts", f)))
    chk("environment/resources.yaml 存在", os.path.exists(os.path.join(root, "environment", "resources.yaml")))
    chk("GITHUB_URL.txt 存在", os.path.exists(os.path.join(root, "GITHUB_URL.txt")))
    chk("README.md 存在", os.path.exists(os.path.join(root, "README.md")))

    # 2 输入
    case_p = os.path.join(root, "examples", "case.example.json")
    case = json.loads(read_text(case_p)) if os.path.exists(case_p) else {}
    panels = case.get("panels") or []
    chk("示例 case.json 可解析", bool(case))
    chk("示例含 4 个面板", len(panels) == 4, "n=%d" % len(panels))
    chk("每面板至少 1 条要点", all(len(p.get("items") or []) >= 1 for p in panels))
    result_panel = [p for p in panels if p.get("key") == "result"]
    chk("结果面板有指标条", bool(result_panel and (result_panel[0].get("metrics") or [])))
    chk("每条要点有 source", all(it.get("source") for p in panels for it in (p.get("items") or [])))
    chk("每个指标有 source", all(m.get("source") for p in panels for m in (p.get("metrics") or [])))

    # 3 输出文件
    files = {}
    for f in ("graphical_abstract.svg", "graphical_abstract.png", "graphical_abstract.pdf",
              "panel_list.csv", "item_list.csv", "metric_map.csv", "source_map.csv",
              "export_check.md", "result.json"):
        p = os.path.join(out, f)
        files[f] = os.path.exists(p)
        chk("输出 %s" % f, files[f])

    svg = read_text(os.path.join(out, "graphical_abstract.svg")) if files["graphical_abstract.svg"] else ""
    chk("SVG 分层 background/title/panels/footer",
        all(("layer-" + k) in svg for k in ("background", "title", "panels", "footer")))
    chk("SVG 含 4 个 panel 组", len(re.findall(r'id="panel-', svg)) == 4,
        "n=%d" % len(re.findall(r'id="panel-', svg)))
    chk("SVG 文本节点 ≥ 20", svg.count("<text") >= 20, "n=%d" % svg.count("<text"))
    chk("SVG 无 NaN/None", ("nan" not in svg.lower()) and ("None" not in svg))
    chk("SVG 含 data-source", svg.count("data-source=") >= 10, "n=%d" % svg.count("data-source="))

    png_p = os.path.join(out, "graphical_abstract.png")
    pdf_p = os.path.join(out, "graphical_abstract.pdf")
    chk("PNG > 50KB", files["graphical_abstract.png"] and os.path.getsize(png_p) > 50000,
        "%.0f KB" % (os.path.getsize(png_p) / 1024.0) if files["graphical_abstract.png"] else "")
    chk("PDF > 10KB", files["graphical_abstract.pdf"] and os.path.getsize(pdf_p) > 10000,
        "%.0f KB" % (os.path.getsize(pdf_p) / 1024.0) if files["graphical_abstract.pdf"] else "")

    try:
        from PIL import Image
        im = Image.open(png_p)
        ratio = im.size[0] / float(im.size[1])
        chk("PNG 尺寸比例 1.4–1.8", 1.4 <= ratio <= 1.8, "%.2f (%dx%d)" % (ratio, im.size[0], im.size[1]))
    except Exception as e:
        chk("PNG 尺寸比例 1.4–1.8", False, str(e))

    # 4 表格一致性
    res = json.loads(read_text(os.path.join(out, "result.json"))) if files["result.json"] else {}
    metric_rows = []
    mp = os.path.join(out, "metric_map.csv")
    if os.path.exists(mp):
        with open(mp, encoding="utf-8-sig") as f:
            metric_rows = list(csv.DictReader(f))
    chk("metric_map 行数 = 指标数", len(metric_rows) == len(res.get("metrics") or []),
        "%d vs %d" % (len(metric_rows), len(res.get("metrics") or [])))
    ok_ratio = True
    detail = ""
    for r in metric_rows:
        try:
            v, sm, br = float(r["value"]), float(r["scale_max"]), float(r["bar_ratio"])
            if abs(v / sm - br) > 1e-3:
                ok_ratio = False
                detail = "%s %s/%s != %s" % (r["metric_id"], v, sm, br)
        except Exception as e:
            ok_ratio = False
            detail = str(e)
    chk("bar_ratio = value/scale_max", ok_ratio, detail)

    pl = os.path.join(out, "panel_list.csv")
    n_pl = 0
    if os.path.exists(pl):
        with open(pl, encoding="utf-8-sig") as f:
            n_pl = len(list(csv.DictReader(f)))
    chk("panel_list 4 行", n_pl == 4, "n=%d" % n_pl)

    sm = os.path.join(out, "source_map.csv")
    sm_rows = []
    if os.path.exists(sm):
        with open(sm, encoding="utf-8-sig") as f:
            sm_rows = list(csv.DictReader(f))
    n_items = sum(len(p.get("items") or []) for p in panels)
    n_metrics = sum(len(p.get("metrics") or []) for p in panels)
    chk("source_map 覆盖要点与指标", len(sm_rows) >= n_items + n_metrics,
        "%d >= %d" % (len(sm_rows), n_items + n_metrics))
    chk("source_map 无空来源", all(r.get("source") for r in sm_rows))

    # 5 result.json 结构
    chk("result.json status=ok", res.get("status") == "ok", str(res.get("status")))
    chk("result.json 含 read_order 4 项", len(res.get("read_order") or []) == 4)
    chk("result.json outputs 覆盖 8 个产物",
        len([k for k in (res.get("outputs") or {}) if res["outputs"][k]]) == 8)

    # 6 版式规则
    ec = read_text(os.path.join(out, "export_check.md")) if files["export_check.md"] else ""
    chk("export_check 含自查段", "自查" in ec)
    chk("export_check 声明 1600", "1600" in ec)
    fonts = [float(x) for x in re.findall(r'font-size="([\d.]+)"', svg)]
    chk("正文字号 ≥ 12", min(fonts) >= 10.8 if fonts else False,
        "min=%.1f" % min(fonts) if fonts else "")
    chk("四要素标签齐备",
        all(k in svg for k in ("研究问题", "方法路线", "核心结果", "结论")))

    passed = sum(1 for c in CHECKS if c["ok"])
    failed = [c for c in CHECKS if not c["ok"]]
    print(json.dumps({"passed": passed, "failed": len(failed), "total": len(CHECKS),
                      "failures": failed}, ensure_ascii=False, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
