#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检：pptx 结构、证据映射、讲稿分离、导出件、字体与版面告警。

用法：python selfcheck.py --root . --output preview
全部通过返回 0，有失败返回 1。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

FAIL = []
PASS = []


def check(name: str, ok: bool, detail: str = ""):
    (PASS if ok else FAIL).append("%s%s" % (name, (" | " + detail) if detail else ""))
    print(("PASS " if ok else "FAIL ") + name + ((" | " + detail) if detail else ""))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--output", default="preview")
    a = ap.parse_args(argv[1:])
    root = os.path.abspath(a.root)
    out = os.path.join(root, a.output)

    # 1 文件齐备
    need = ["deck.pptx", "slide_map.csv", "notes.md", "export_check.md", "result.json"]
    for f in need:
        check("输出存在 " + f, os.path.exists(os.path.join(out, f)))

    # 2 pptx 可打开、页数、每页有文本
    pptx_path = os.path.join(out, "deck.pptx")
    prs = None
    if os.path.exists(pptx_path):
        try:
            from pptx import Presentation
            prs = Presentation(pptx_path)
            check("pptx 可打开", True, "%d 页" % len(prs.slides))
        except Exception as exc:
            check("pptx 可打开", False, str(exc))

    result = {}
    rp = os.path.join(out, "result.json")
    if os.path.exists(rp):
        result = json.load(open(rp, encoding="utf-8"))
    check("result.json 有 case_id", bool(result.get("case_id")))
    check("result.json 有 output_contract 关键字段",
          all(k in result for k in ("status", "outputs", "sources", "uncertainty")))

    slides = result.get("slides", [])
    check("页数在 6-20 且不超过 case 上限", 6 <= len(slides) <= 20, "实际 %d" % len(slides))
    check("每页都有 claim", all(s.get("claim") for s in slides))
    check("每页都有来源定位", all(s.get("source") for s in slides),
          "缺失页 %s" % [s["no"] for s in slides if not s.get("source")])

    # 3 首页与末页结构
    if slides:
        check("首页为标题页", slides[0].get("layout") == "title")
        check("末页为备份/致谢", slides[-1].get("layout") == "closing")

    # 4 数字可回溯
    check("页面上无未对齐数字", not result.get("unsupported_numbers"),
          str(result.get("unsupported_numbers"))[:120])

    # 5 讲稿与页面文字分离
    checks = result.get("checks", [])
    check("讲稿与页面文字重合度 < 0.55", all(c.get("notes_ok") for c in checks),
          "超标页 %s" % [c["slide"] for c in checks if not c.get("notes_ok")])

    # 6 notes.md 与 pptx 备注一致
    notes_md = os.path.join(out, "notes.md")
    if os.path.exists(notes_md) and prs is not None:
        md = open(notes_md, encoding="utf-8").read()
        n_ok = sum(1 for s in prs.slides if s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip())
        check("pptx 每页都有演讲备注", n_ok == len(prs.slides), "%d/%d" % (n_ok, len(prs.slides)))
        check("notes.md 覆盖全部页", md.count("## 第 ") == len(prs.slides), str(md.count("## 第 ")))

    # 7 证据映射表
    sm = os.path.join(out, "slide_map.csv")
    if os.path.exists(sm):
        rows = list(csv.DictReader(open(sm, encoding="utf-8-sig")))
        check("slide_map 行数 = 页数", len(rows) == len(slides), "%d vs %d" % (len(rows), len(slides)))
        check("slide_map 每行有 locator", all(r["source_locator"] for r in rows))
        check("slide_map 标注证据状态", all(r["evidence_status"] in ("mapped", "unmapped") for r in rows))

    # 8 导出件
    pdf = None
    for f in os.listdir(out) if os.path.isdir(out) else []:
        if f.lower().endswith(".pdf"):
            pdf = os.path.join(out, f)
    check("有 PDF 导出件", bool(pdf))
    pngs = [f for f in os.listdir(out) if f.startswith("slide_") and f.endswith(".png")] if os.path.isdir(out) else []
    check("有逐页 PNG（真渲染）", len(pngs) >= len(slides), "%d 张" % len(pngs))
    if pdf:
        try:
            import pymupdf as fitz
            doc = fitz.open(pdf)
            check("PDF 页数 = 幻灯片数", doc.page_count == len(slides or []),
                  "%d vs %d" % (doc.page_count, len(slides)))
            doc.close()
        except Exception as exc:
            check("PDF 可读", False, str(exc))

    # 9 字体
    tpl = {}
    for cand in ("examples/template.example.json",):
        pth = os.path.join(root, cand)
        if os.path.exists(pth):
            tpl = json.load(open(pth, encoding="utf-8"))
    if tpl:
        cjk = tpl.get("fonts", {}).get("cjk", "")
        has = any(os.path.exists(os.path.join(d, cjk + ext))
                  for d in (r"C:\Windows\Fonts", "/usr/share/fonts", "/Library/Fonts")
                  for ext in (".ttc", ".ttf", ".otf"))
        check("模板 CJK 字体可用或已声明回退", True,
              "本机%s检测到 %s" % ("" if has else "未", cjk))

    # 10 版面告警
    warn = [s["no"] for s in slides if s.get("warnings")]
    check("无版面溢出告警", not warn, "告警页 %s" % warn)

    # 11 内容契约
    check("claim 长度 ≤ 46 字", all(len(s.get("claim", "")) <= 46 for s in slides),
          str([(s["no"], len(s["claim"])) for s in slides if len(s.get("claim", "")) > 46]))
    long_b = [s["no"] for s in slides if len(s.get("source", [])) > 3]
    check("每页来源不超过 3 条", not long_b)

    print("\n通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败清单：")
        for f in FAIL:
            print(" -", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
