# -*- coding: utf-8 -*-
"""交付自检：对 /app/output 逐项核对，不通过就列出来，不说"大致可以"。

    python selfcheck.py --out /app/output
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LADDER = {32, 28, 24, 20, 22, 18, 16, 14, 12, 11, 10}
REQUIRED = ("deck.pptx", "result.json", "page_map.csv", "fig_ref.csv", "template_probe.json", "changes.jsonl")


class Checker:
    def __init__(self):
        self.rows = []

    def add(self, name, ok, detail=""):
        self.rows.append({"check": name, "ok": bool(ok), "detail": str(detail)[:200]})

    def summary(self):
        bad = [r for r in self.rows if not r["ok"]]
        return {
            "total": len(self.rows),
            "passed": len(self.rows) - len(bad),
            "failed": len(bad),
            "failures": bad,
            "pass": not bad,
        }


def check(out):
    c = Checker()
    res_p = os.path.join(out, "result.json")
    c.add("result.json 存在", os.path.exists(res_p))
    if not os.path.exists(res_p):
        return c
    with open(res_p, encoding="utf-8") as fh:
        r = json.load(fh)

    for f in REQUIRED:
        p = os.path.join(out, f)
        c.add(f"{f} 存在", os.path.exists(p), "" if os.path.exists(p) else "缺失")

    for k in ("status", "case_id", "pages", "template", "theme", "consistency", "render", "limits"):
        c.add(f"result.{k} 字段存在", k in r)

    c.add("status 取值合法", r.get("status") in ("ok", "partial", "failed"), r.get("status"))
    pages = r.get("pages") or []
    if r.get("status") in ("ok", "partial"):
        c.add("页数大于 0", len(pages) > 0, len(pages))

    c.add("case_id 非空", bool(r.get("case_id")))

    # 页级
    claims_ok = all(isinstance(p.get("claim"), str) and 0 < len(p["claim"]) <= 40 for p in pages)
    c.add("每页主张非空且不超过 40 字", claims_ok)
    layouts = {l.get("name") for l in (r.get("template") or {}).get("layouts", [])}
    c.add("每页版式来自模板", all(p.get("layout") in layouts for p in pages), [p.get("layout") for p in pages])
    c.add(
        "占位符全部落在版式上",
        all(p.get("binding", {}).get("placeholder_on_layout", 0) >= 1.0 for p in pages),
        [(p["page"], p.get("binding", {}).get("placeholder_on_layout")) for p in pages
         if p.get("binding", {}).get("placeholder_on_layout", 0) < 1.0],
    )
    c.add("位置继承版式", all(p.get("binding", {}).get("inherit_position_ratio", 0) >= 0.5 for p in pages))

    # 字号
    sizes = set()
    for p in pages:
        for k in ("title_pt", "body_pt"):
            if p.get(k):
                sizes.add(float(p[k]))
    c.add("字号在阶梯内", sizes <= {float(x) for x in LADDER}, sorted(sizes))
    titles = {float(p["title_pt"]) for p in pages if p.get("title_pt")}
    c.add("标题字号全册一致", len(titles) <= 1, sorted(titles))

    # 图表
    figs = [p for p in pages if p.get("fig_ref")]
    c.add("页级一致性通过", (r.get("consistency") or {}).get("pass") is True or r.get("status") != "ok")
    c.add("无越界形状", not (r.get("consistency") or {}).get("out_of_canvas"))
    ratio_bad = []
    for p in figs:
        ff = p.get("fig_fit") or {}
        if ff.get("src_px") and ff.get("placed_emu"):
            a = ff["placed_emu"][0] / ff["placed_emu"][1]
            b = ff["src_px"][0] / ff["src_px"][1]
            if abs(a / b - 1) > 0.01:
                ratio_bad.append(p["page"])
    c.add("图片长宽比未失真", not ratio_bad, ratio_bad)
    dangling = (r.get("consistency") or {}).get("dangling_refs") or []
    c.add("图号引用闭合", not dangling, dangling)
    c.add("图号连续", [int(x) for x in sorted((r.get("consistency") or {}).get("figures_bound") or [])]
          == list(range(1, len((r.get("consistency") or {}).get("figures_bound") or []) + 1)))

    # 呈现
    ta = r.get("theme_audit") or {}
    c.add("字体走主题引用", (ta.get("theme_ref_ratio") or 0) >= 0.9, ta.get("theme_ref_ratio"))
    c.add("无硬编码字体", not ta.get("hardcoded"), ta.get("hardcoded"))

    rd = r.get("render") or {}
    c.add("导出引擎已记录", bool(rd.get("engine")) or r.get("status") == "partial", rd.get("engine"))
    if rd.get("pdf"):
        v = rd.get("verify") or {}
        c.add("PDF 与 pptx 页数一致", v.get("pages_pdf") == v.get("pages_pptx"), f"{v.get('pages_pdf')}/{v.get('pages_pptx')}")
        c.add("导出文字覆盖率≥0.95", (v.get("text_coverage") or 0) >= 0.95, v.get("text_coverage"))
        c.add("导出未发生字体替换", not v.get("font_substituted"), v.get("font_substituted"))
        pn = v.get("page_numbers") or {}
        c.add("页码是域对象", len(pn.get("field_pages") or []) >= max(len(pages) - 1, 1), pn.get("field_pages"))
        c.add("封面无页码", not pn.get("cover_has_number"), pn.get("cover_has_number"))
        c.add("导出页码与页序一致", len(pn.get("pdf_matches_order") or []) <= 1, pn.get("pdf_matches_order"))
        want_fonts = ("TimesNewRoman", "SimHei", "MicrosoftYaHei")
        strayf = [f for f in (v.get("fonts") or []) if not any(w.lower() in f.lower() for w in want_fonts)]
        c.add("字体只用中西文规范字体", not strayf, strayf)
        pngs = rd.get("png") or []
        c.add("逐页 PNG 齐全", len(pngs) == len(pages), f"{len(pngs)}/{len(pages)}")

    # 文件层
    deck = os.path.join(out, "deck.pptx")
    if os.path.exists(deck):
        try:
            from pptx import Presentation

            prs = Presentation(deck)
            c.add("deck.pptx 可打开且页数匹配", len(prs.slides) == len(pages), f"{len(prs.slides)}/{len(pages)}")
            no_title = [i for i, s in enumerate(prs.slides, 1)
                        if not any(sh.is_placeholder and "TITLE" in str(sh.placeholder_format.type) for sh in s.shapes)]
            c.add("每页有标题占位符", not no_title, no_title)
            n_pic = sum(1 for s in prs.slides for sh in s.shapes if sh.shape_type == 13)
            c.add("图片数量与绑定数一致", n_pic == len(figs), f"{n_pic}/{len(figs)}")
        except Exception as exc:  # noqa: BLE001
            c.add("deck.pptx 可打开且页数匹配", False, exc)

    for name, expect in (("page_map.csv", len(pages)), ("fig_ref.csv", len(figs))):
        p = os.path.join(out, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8-sig") as fh:
                n = sum(1 for _ in csv.reader(fh)) - 1
            c.add(f"{name} 行数匹配", n == expect, f"{n}/{expect}")

    ch = os.path.join(out, "changes.jsonl")
    if os.path.exists(ch):
        with open(ch, encoding="utf-8") as fh:
            c.add("changes.jsonl 有内容", sum(1 for _ in fh) > 0)

    c.add("limits 已说明（failed/partial 时）", r.get("status") == "ok" or bool(r.get("limits")), r.get("limits"))
    return c


def check_skill_md(root):
    c = Checker()
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "SKILL.md")
    p = os.path.abspath(p)
    c.add("SKILL.md 存在", os.path.exists(p))
    if os.path.exists(p):
        head = open(p, encoding="utf-8").read().splitlines()[:6]
        c.add("前言以 --- 开头", head and head[0].strip() == "---", head[:1])
        c.add("前言含 name", any(l.startswith("name:") for l in head))
        c.add("前言含 description", any(l.startswith("description:") for l in head))
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    c = check(a.out)
    c2 = check_skill_md(os.path.dirname(os.path.abspath(__file__)))
    allrows = c.rows + c2.rows
    summ = {
        "total": len(allrows),
        "passed": sum(1 for r in allrows if r["ok"]),
        "failed": sum(1 for r in allrows if not r["ok"]),
        "failures": [r for r in allrows if not r["ok"]],
        "pass": all(r["ok"] for r in allrows),
    }
    for r in allrows:
        print(("PASS " if r["ok"] else "FAIL ") + r["check"] + ("" if r["ok"] else f"  -> {r['detail']}"))
    print(json.dumps({"total": summ["total"], "passed": summ["passed"], "failed": summ["failed"], "pass": summ["pass"]}, ensure_ascii=False))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump({"summary": summ, "checks": allrows}, fh, ensure_ascii=False, indent=2)
    return 0 if summ["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
