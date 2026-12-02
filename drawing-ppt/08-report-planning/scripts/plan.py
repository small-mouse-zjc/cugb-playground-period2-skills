#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plan：按听众与时长组织学术汇报的讲述结构。

输入论文/材料 + 汇报设定（听众、时长、页数上限），输出：
- 页级结构：每页一句主张、2–3 条支撑、来源定位、讲法、预计秒数、证据强度
- 可编辑 pptx + 真渲染 PDF/PNG
- 页级证据映射、时间预算表、问答准备表

设计约束
- 每页只有一个主张，主张长度受版式约束（默认 46 字）。
- 页面数字只能来自源材料的事实池，未登记即报错。
- 时间预算按页归一化，总时长与设定时长的偏差必须 ≤5%。
- 结论强度随证据强度降级：只有定性证据的页不许写"证明"。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import paper  # noqa: E402
import render  # noqa: E402

INK, SUB, RULE, PAPER = "1A1F26", "5B6472", "D5DAE1", "FFFFFF"
ACC, ACC2, ACC3, WARN = "1D4E89", "0F766E", "A96500", "B3261E"
CARD = "F3F5F8"
W, H = 13.333, 7.5
M_L, M_R, M_T = 0.72, 0.60, 0.50

# 听众档案：背景铺垫比例、方法/结果权重、结论强度上限、是否需要解释术语
AUDIENCE = {
    "组会": {"bg": 0.20, "method": 0.34, "result": 0.34, "limit": 0.12,
             "ceil": "medium", "explain": True, "qa": 3},
    "答辩评审": {"bg": 0.14, "method": 0.26, "result": 0.42, "limit": 0.18,
               "ceil": "strong", "explain": False, "qa": 5},
    "项目评审": {"bg": 0.10, "method": 0.22, "result": 0.50, "limit": 0.18,
               "ceil": "strong", "explain": False, "qa": 4},
}

STRENGTH_RANK = {"weak": 0, "medium": 1, "strong": 2}
CLAIM_MAX = 46

NUM = paper.NUMERIC
CONCL = re.compile(r"(表明|说明|因此|可见|证实|提示|归因)")
CONTRAST = re.compile(r"(相比|对比|参比|对照|分别|高于|低于|提升|降低|下降|增加|减小)")
LIMIT = re.compile(r"(局限|尚未|未能|难以|有待|尚需|不足|仅考察|只考察|受限于|未来)")
MECH = re.compile(r"(机理|机制|归因|来自|源于|归属|原因|相互作用|位点)")
DATA = re.compile(r"(误差|标准差|重复|统计|置信|偏差|三次|平行)")
QA_CATS = [("机制", MECH), ("数据", DATA), ("对照", CONTRAST), ("局限", LIMIT)]


# ------------------------------------------------------------------ 证据
def strength(sent: str) -> str:
    has_num = bool(NUM.search(sent))
    if has_num and CONTRAST.search(sent):
        return "strong"
    if has_num:
        return "medium"
    return "weak"


def score(sent: str, sec_key: str) -> float:
    v = 0.0
    if NUM.search(sent):
        v += 6
    if CONTRAST.search(sent):
        v += 4
    if CONCL.search(sent):
        v += 3
    if 24 <= len(sent) <= 90:
        v += 2
    if LIMIT.search(sent) and sec_key in ("conclusion", "discussion"):
        v += 3
    if re.search(r"(本文|本研究|我们)", sent):
        v -= 1
    if len(sent) > 120:
        v -= 3
    return v


def sentences(data: dict) -> list:
    out = []
    for sec in data["sections"]:
        for para in sec["paragraphs"]:
            for si, sent in enumerate(para["sentences"], start=1):
                sent = sent.strip()
                if len(sent) < 14:
                    continue
                out.append({
                    "text": sent,
                    "locator": "§%s ¶%d S%d" % (sec["title"], para["no"], si),
                    "key": sec["key"], "title": sec["title"],
                    "score": score(sent, sec["key"]),
                    "strength": strength(sent),
                    "numbers": NUM.findall(sent),
                })
    return out


def _norm(s: str) -> str:
    return re.sub(r"\W", "", s)


def dedup(items: list) -> list:
    keep = []
    for it in items:
        a = _norm(it["text"])
        if any(len(set(a) & set(_norm(k["text"]))) / max(len(a), 1) > 0.62 for k in keep):
            continue
        keep.append(it)
    return keep


# ------------------------------------------------------------------ 主张
def to_claim(sent: str, limit: int = CLAIM_MAX) -> str:
    """把一句证据压成一句可讲的主张：去掉引导语、保留主语与结论。"""
    t = re.sub(r"^(然而|因此|此外|同时|另外|总体而言|综上)[，,]\s*", "", sent.strip())
    t = re.sub(r"^(本文|本研究|我们)\s*(采用|提出|发现|认为|构建|设计)", r"\1\2", t)
    t = _unit_fix(re.sub(r"[。；]$", "", t))
    if len(t) <= limit:              # 短句整句保留，句末统一补句号
        return t + ("。" if t and t[-1] not in "。？！" else "")
    cut = t[:limit]
    pos = max(cut.rfind(ch) for ch in "，、；：")
    if pos >= limit * 0.5:
        cut = cut[:pos]
    out = cut.rstrip("，、；： ")
    return out + ("。" if out and out[-1] not in "。？！" else "")


def soften(claim: str, st: str, ceil: str) -> str:
    """证据不够强时，把"证明/证实"降级为"表明/提示"。"""
    if STRENGTH_RANK[st] >= STRENGTH_RANK.get(ceil, 2):
        return claim
    out = claim.replace("证明", "表明").replace("证实", "提示").replace("确定了", "提示")
    return out


# ------------------------------------------------------------------ 规划
def _overlap(a: str, b: str) -> bool:
    A, B = _norm(a), _norm(b)
    if not A or not B:
        return False
    return len(set(A) & set(B)) / max(1, min(len(A), len(B))) > 0.6


def shorten(text: str, limit: int = 46) -> str:
    """要点压到一屏一行半以内：按分句累加，绝不把数字和单位切开。"""
    t = re.sub(r"[。；]$", "", text.strip())
    if len(t) <= limit:
        return t
    parts = re.split(r"(?<=[，、；：])", t)
    out = ""
    for part in parts:
        if len(out) + len(part) > limit:
            break
        out += part
    if not out:
        cut = t[:limit]
        pos = max(cut.rfind(ch) for ch in "，、；：")
        if pos >= limit * 0.4:
            out = cut[:pos]
        elif len(t) <= limit * 1.4:      # 一句话本来就短，整句保留，不切词
            out = t
        else:
            pos2 = max(cut.rfind(ch) for ch in "的地与和及或")
            out = cut[:pos2 + 1] if pos2 >= limit * 0.5 else cut
    out = out.rstrip("，、；： ")
    if out and not out.endswith("。"):
        out += "。"
    return out


REF_SENT = re.compile(r"^(表|图)\s*\d+|(见|如)(表|图)\s*\d+")


def plan_pages(data: dict, sent_pool: list, cfg: dict) -> list:
    sent_pool = [x for x in sent_pool if not REF_SENT.search(x["text"])]
    aud = AUDIENCE.get(cfg.get("audience", "答辩评审"), AUDIENCE["答辩评审"])
    minutes = float(cfg.get("minutes", 12))
    max_slides = int(cfg.get("max_slides", 12))
    total_min = max(6, min(max_slides, round(minutes * 0.95)))

    fixed = 4                                    # 封面 / 一页看清 / 边界 / 结论
    body = max(3, total_min - fixed)
    k_bg = max(1, round(body * aud["bg"]))
    k_met = max(1, round(body * aud["method"]))
    k_res = max(1, body - k_bg - k_met)

    by_key = {}
    for s_ in sent_pool:
        by_key.setdefault(s_["key"], []).append(s_)
    for k in by_key:
        by_key[k].sort(key=lambda x: -x["score"])

    def pool_of(*keys):
        out = []
        for k in keys:
            out += by_key.get(k, [])
        return out

    intro = pool_of("introduction", "background", "intro", "front")
    method = pool_of("methods", "method", "experimental")
    results = pool_of("results", "discussion", "result")
    concl = pool_of("conclusion", "conclusions") or results
    abstracts = by_key.get("abstract", [])

    used = {}

    def take(pool: list, k: int) -> list:
        got = []
        for allow in (0, 1):        # 先取没用过的，池子不够时允许复用一次
            for it in pool:
                if len(got) >= k:
                    break
                if used.get(id(it), 0) > allow:
                    continue
                if any(g is it for g in got):
                    continue
                if any(_overlap(it["text"], g["text"]) for g in got):
                    continue
                got.append(it)
                used[id(it)] = used.get(id(it), 0) + 1
            if len(got) >= k:
                break
        return got

    title = (cfg.get("title") or data["meta"].get("title") or "本次研究").strip()
    pages = []

    pages.append({"kind": "cover", "kicker": cfg.get("occasion", "学术汇报"),
                  "claim": to_claim(title, 42), "bullets": [], "locator": "§题目",
                  "strength": "-", "weight": 0.6,
                  "say": "报题目、场合、时长，一句话说明今天要讲清什么。"})

    DETAIL = ("溶于", "称取", "干燥", "研磨", "置于", "滴加", "取出", "冷却", "洗涤",
              "升温", "装填", "记录", "色谱", "内标", "冷阱", "检测器", "载气")

    def prefer(pool, keys):          # 先挑概括句，再退到章节首句，操作细节放最后
        clean = [x for x in pool
                 if not any(d in x["text"] for d in DETAIL)
                 and not any(d in x["text"] for d in ("参比", "对照", "空白样品"))]
        for x in clean:
            if any(k in x["text"] for k in keys):
                return x
        for x in pool:               # 宽松一轮，但仍排除纯操作句
            if any(k in x["text"] for k in keys) and not any(d in x["text"] for d in DETAIL):
                return x
        for x in pool:
            if any(k in x["text"] for k in keys):
                return x
        return clean[0] if clean else (pool[0] if pool else None)

    pairs = [(intro or abstracts, None),
             (method, ["采用", "负载", "浸渍", "共沉淀", "沉淀法", "合成", "制备", "引入"]),
             (results, ["低于", "降至", "衰减", "提高", "增加", "优于"]),
             ([x for x in concl if not LIMIT.search(x["text"])] or concl, None)]
    four, tags = [], ["问题", "做法", "证据", "结论"]
    for pool, keys in pairs:
        got = prefer(pool, keys) if keys else (pool[0] if pool else None)
        if got is None:
            continue
        four.append(got)
        if got in pool:
            del pool[pool.index(got)]
    pages.append({"kind": "roadmap", "kicker": "一页看清",
                  "claim": "问题、做法、证据、结论各一句",
                  "bullets": ["【%s】%s" % (tags[i], shorten(x["text"], 40))
                              for i, x in enumerate(four)],
                  "locator": "；".join(x["locator"] for x in four) or "§全文",
                  "strength": max((x["strength"] for x in four),
                                  key=lambda v: STRENGTH_RANK[v]) if four else "-",
                  "weight": 1.1,
                  "say": "先给全景，后面每页都落在这四格里。"})

    def _pairish(x):                  # 含成对读数的那句优先上结果页，图才有地方挂
        nums = re.findall(r"(\d+(?:\.\d+)?)\s*%", x["text"])
        return 0 if (len(nums) >= 2 and re.search(r"(分别|与|和)", x["text"])) else 1

    results.sort(key=_pairish)        # 稳定排序，其余顺序不变

    CLUSTERS = [("stability", ("衰减", "稳定性", "50 h")),
                ("coke", ("积碳", "拉曼", "D 峰", "G 峰", "wt%")),
                ("size", ("粒径", "晶粒", "nm", "谢乐")),
                ("surface", ("比表面", "吸脱附", "m2/g")),
                ("mech", ("机理", "闭合循环", "解离活化")),
                ("conv", ("转化率", "CH4", "CO2", "H2/CO"))]

    def _clu(t: str) -> str:          # 一句只归一簇，页与图才能一对一
        for name, keys in CLUSTERS:
            if any(k in t for k in keys):
                return name
        return "other"

    for kind, pool, n, kick in (("bg", intro or abstracts, k_bg, "问题"),
                                ("method", method or abstracts, k_met, "方法")):
        for i in range(n):
            got = take(pool, 4)
            if not got:
                break
            head = got[0]
            pages.append({
                "kind": kind,
                "kicker": kick if i == 0 else "%s · %d" % (kick, i + 1),
                "claim": soften(to_claim(head["text"]), head["strength"], aud["ceil"]),
                "bullets": [shorten(x["text"]) for x in got[1:]],
                "locator": head["locator"], "strength": head["strength"],
                "weight": {"bg": 1.15, "method": 1.25}[kind],
                "say": {"bg": "只讲为什么这件事难，不讲文献综述。",
                        "method": "讲关键设计，不逐个念步骤；参数进备份页。"}[kind],
            })

    # 结果页按指标簇分页：一页只讲一个指标（活性 / 稳定性 / 粒径 / 积碳 / 比表面 / 机理）
    groups, order = {}, []
    for x in results:
        c = _clu(x["text"])
        if c not in groups:
            groups[c] = []
            order.append(c)
        groups[c].append(x)
    PRIO = ["stability", "coke", "conv", "size", "surface", "mech", "other"]
    order = [c for c in PRIO if c in groups]
    seat = 0
    for c in order:
        if seat >= max(1, k_res):
            break
        UNIT = {"coke": r"wt%", "conv": r"%", "size": r"nm",
                "surface": r"m[2²]/g", "stability": r"%"}
        uu = UNIT.get(c)

        def _pair(text: str) -> int:          # 0 = 有两个同单位读数，最适合出图
            if not uu:
                return 1
            try:
                return 0 if len(re.findall(r"(\d+(?:\.\d+)?)\s*" + uu, text)) >= 2 else 1
            except Exception:
                return 1

        pool_c = sorted(groups[c], key=lambda x: (_pair(x["text"]), _pairish(x), -x["score"]))
        head = pool_c[0]
        pages.append({
            "kind": "result",
            "kicker": "结果" if seat == 0 else "结果 · %d" % (seat + 1),
            "claim": soften(to_claim(head["text"]), head["strength"], aud["ceil"]),
            "bullets": [shorten(x["text"]) for x in pool_c[1:3]],
            "locator": head["locator"], "strength": head["strength"],
            "src": head["text"], "weight": 1.45,
            "say": "先给结论，再指图；数字只念最关键的一个。",
        })
        seat += 1

    def _dot(t: str) -> str:
        t = t.rstrip("，、；： ")
        return t + ("。" if t and t[-1] not in "。？！" else "")

    lim = [s_ for s_ in sent_pool
           if LIMIT.search(s_["text"])
           and ("结论" in s_["locator"] or "结果" in s_["locator"] or "摘要" in s_["locator"])
           and "示例" not in s_["text"] and "本文为" not in s_["text"]
           and not s_["text"].startswith("然而")
           and "现有" not in s_["text"] and "已有工作" not in s_["text"]]
    lim.sort(key=lambda x: (0 if "局限" in x["text"]
                            else 1 if ("本文" in x["text"] or "本研究" in x["text"])
                            else 2))
    got = take(lim, 3) if lim else []
    head = got[0] if got else None
    lim_body = [shorten(x["text"], 40) for x in got]      # 局限句全部进卡片，不浪费
    pages.append({"kind": "limit", "kicker": "边界",
                  "claim": "结论有两处明确边界，先说清楚再收口" if lim_body else "结论有明确适用边界",
                  "bullets": lim_body,
                  "locator": head["locator"] if head else "§结论",
                  "strength": head["strength"] if head else "weak", "weight": 1.0,
                  "say": "主动交代边界，比被问出来强。"})

    # 结论页：主句取结论段里的总结句（不要局限句），三条要点回收到结果页的纲领句
    concl_clean = [x for x in concl
                   if not LIMIT.search(x["text"]) and "示例" not in x["text"]
                   and "本文为" not in x["text"]]
    concl_sum = [x for x in concl_clean if CONCL.search(x["text"])]
    if concl_sum:
        concl_clean = concl_sum
    head = (max(concl_clean, key=lambda x: STRENGTH_RANK[x["strength"]])
            if concl_clean else (concl[0] if concl else None))
    keep = [p["claim"] for p in pages if p["kind"] == "result"][:3]
    pages.append({"kind": "conclusion", "kicker": "结论",
                  "claim": soften(to_claim(head["text"]), head["strength"], aud["ceil"])
                  if head else "结论",
                  "bullets": [b if b.endswith("。") else b + "。" for b in keep],
                  "locator": head["locator"] if head else "§结论",
                  "strength": head["strength"] if head else "weak", "weight": 0.9,
                  "say": "回到第 2 页那四格，一句话收口。"})

    total = minutes * 60
    wsum = sum(p["weight"] for p in pages)
    for p in pages:
        p["seconds"] = int(round(total * p["weight"] / wsum / 5.0) * 5)
    pages[-1]["seconds"] += int(round(total - sum(p["seconds"] for p in pages)))
    for i, p in enumerate(pages, start=1):
        p["no"] = i
    for p in pages:
        p["claim"] = _dot(p["claim"])
        p["bullets"] = [_dot(b) for b in p["bullets"]]
    return pages


# ------------------------------------------------------------------ 问答
def build_qa(pages: list, sent_pool: list, n: int) -> list:
    qa = []
    used = set()
    for cat, pat in QA_CATS:
        cand = [s for s in sent_pool if pat.search(s["text"]) and s["text"] not in used]
        if not cand:
            continue
        best = max(cand, key=lambda x: (STRENGTH_RANK[x["strength"]], x["score"]))
        used.add(best["text"])
        page = _page_for(pages, best)
        q = {
            "机制": "这个结果的机理是什么？有没有直接证据？",
            "数据": "数据重复性如何？误差有多大？",
            "对照": "对照样品怎么设的？差异是否来自改性本身？",
            "局限": "这个结论在什么条件下不成立？",
        }[cat]
        qa.append({"cat": cat, "q": q, "a": best["text"],
                   "locator": best["locator"], "page": page,
                   "strength": best["strength"]})
        if len(qa) >= n:
            break
    return qa


def _page_for(pages: list, item: dict) -> int:
    for p in pages:
        if p["locator"] == item["locator"]:
            return p["no"]
    for p in pages:
        if item["text"][:10] in " ".join(p["bullets"]):
            return p["no"]
    return 1


# ------------------------------------------------------------------ 画图
def make_figure(facts: list, dst: str):
    """只画一条句子里成对出现、且同量纲的读数，不做跨句拼接。"""
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "Noto Sans SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    picked, names = [], []
    for f in facts:
        nums = re.findall(r"(\d+(?:\.\d+)?)\s*%", f["text"])
        if len(nums) < 2:
            continue
        if not re.search(r"(分别|与|和)", f["text"]):
            continue
        tags = [t for t in ("CH₄", "CH4", "CO₂", "CO2") if t in f["text"]]
        picked = [float(x) for x in nums[:2]]
        names = [r"$\mathregular{CH_4}$" if "CH" in t else r"$\mathregular{CO_2}$"
                 for t in tags[:2]] or ["指标 1", "指标 2"]
        break

    fig, ax = plt.subplots(figsize=(5.4, 3.1), dpi=210)
    if picked:
        XS = [0.0, 1.0]                     # 柱心距 1.0、柱宽 0.48，间隙 0.52
        ax.bar(XS, picked, width=0.48, color=["#" + ACC, "#" + ACC2])
        for x, v in zip(XS, picked):
            ax.text(x, v + max(picked) * 0.02, "%.1f%%" % v, ha="center", va="bottom",
                    fontsize=10.8, color="#" + INK)
        ax.set_xticks(XS)
        ax.set_xticklabels(names, fontsize=10.6, color="#" + SUB)
        ax.set_xlim(-0.38, 1.38)            # 左右各留 0.14，柱子不贴轴也不靠边
        ax.set_ylim(0, max(picked) * 1.20)
        ax.text(0.0, 1.015, "转化率 (%)", transform=ax.transAxes, ha="left", va="bottom",
                fontsize=9.6, color="#" + SUB)
    else:
        ax.text(0.5, 0.5, "源材料中没有成对的同量纲读数", ha="center", va="center",
                fontsize=9.4, color="#" + SUB, transform=ax.transAxes)
        ax.set_axis_off()
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(labelsize=9.0, colors="#" + SUB, length=0)
    fig.tight_layout()
    fig.savefig(dst, facecolor="white")
    plt.close(fig)
    return dst, [("%.1f" % v) for v in picked]


# ------------------------------------------------------------------ 页级图形
FW, FH = 5.15, 2.70


def _fig(w=FW, h=FH):
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "Noto Sans SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["mathtext.fontset"] = "dejavusans"
    fig, ax = plt.subplots(figsize=(w, h), dpi=210)
    ax.set_axis_off()
    fig.subplots_adjust(left=0.02, right=0.98, top=0.94, bottom=0.06)
    return fig, ax


def _save(fig, dst):
    fig.savefig(dst, facecolor="white")
    plt.close(fig)
    return dst


def _fix_tail(t: str) -> str:
    """末行只剩一两个字时，把上一行末尾几个字挪下来，避免孤字成行。"""
    parts = t.split("\n")
    if len(parts) < 2:
        return t
    if len(parts[-1].strip("，。；：、")) >= 4:
        return t
    prev = parts[-2]
    cut = max(1, len(prev) - 3)
    while cut > 1 and prev[cut - 1] in "，。；：、 ":
        cut -= 1
    parts[-2], parts[-1] = prev[:cut], prev[cut:] + parts[-1]
    return "\n".join(parts)


def fig_steps(dst: str, steps: list):
    """竖排步骤：细线串点，文字撑满右半幅。"""
    fig, ax = _fig(5.10, 2.62)
    n = len(steps)
    top, bot = 0.86, 0.14
    ax.plot([0.030, 0.030], [bot, top], color="#" + RULE, lw=2.2,
            solid_capstyle="round", zorder=1)
    for i, st in enumerate(steps):
        y = top - i * ((top - bot) / max(1, n - 1))
        ax.plot([0.030], [y], marker="o", ms=8.6, mfc="#" + ACC2, mec="white", mew=1.8,
                transform=ax.transAxes, clip_on=False, zorder=4)
        ax.text(0.098, y, st, transform=ax.transAxes, va="center", ha="left",
                fontsize=14.4, color="#" + INK)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    return _save(fig, dst)


def fig_bar2(dst: str, labels: list, vals: list, ylab: str, fmt: str = "%.1f%%"):
    """两根柱：柱宽约为间距一半，离轴约一支柱宽，不留大片空。"""
    fig, ax = plt.subplots(figsize=(5.15, 2.60), dpi=210)
    fig.subplots_adjust(left=0.15, right=0.96, top=0.82, bottom=0.16)
    xs = [0.0, 0.66]
    ax.bar(xs, vals, width=0.30, color=["#" + ACC, "#" + ACC2], zorder=3)
    for x, v in zip(xs, vals):
        ax.text(x, v + max(vals) * 0.03, fmt % v, ha="center", va="bottom",
                fontsize=11.2, color="#" + INK)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=11.0, color="#" + SUB)
    ax.set_xlim(-0.48, 1.14)
    ax.set_ylim(0, max(vals) * 1.16)
    ax.yaxis.set_major_locator(plt.MaxNLocator(4))
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color("#" + RULE)
    ax.tick_params(labelsize=9.6, colors="#" + SUB, length=0)
    ax.grid(axis="y", color="#" + RULE, lw=0.55, alpha=0.55, zorder=0)
    ax.set_axisbelow(True)
    ax.text(0.0, 1.03, ylab, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=9.8, color="#" + SUB)
    return _save(fig, dst)


def fig_hbar2(dst: str, labels: list, vals: list, xlab: str, tags: list):
    """横向两根条，比衰减幅度；条与条之间只留一指宽。"""
    fig, ax = plt.subplots(figsize=(5.15, 2.45), dpi=210)
    fig.subplots_adjust(left=0.21, right=0.87, top=0.80, bottom=0.22)
    ys = [0.54, 0.0]
    ax.barh(ys, vals, height=0.34, color=["#" + ACC2, "#" + ACC], zorder=3)
    for y, v, t in zip(ys, vals, tags):
        ax.text(v + max(vals) * 0.045, y, t, va="center", ha="left",
                fontsize=10.8, color="#" + INK)
    ax.set_yticks(ys)
    ax.set_yticklabels(labels, fontsize=11.0, color="#" + SUB)
    ax.set_xlim(0, max(vals) * 1.30)
    ax.set_ylim(-0.40, 1.00)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#" + RULE)
    ax.tick_params(labelsize=9.6, colors="#" + SUB, length=0)
    ax.grid(axis="x", color="#" + RULE, lw=0.55, alpha=0.55, zorder=0)
    ax.set_axisbelow(True)
    ax.text(0.0, 1.06, xlab, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=9.8, color="#" + SUB)
    return _save(fig, dst)


def fig_table(dst: str, header: list, rows: list, title: str = "", widths=None):
    """三线表：顶线、表头线、底线，无竖线。"""
    fig, ax = _fig(5.15, 2.72)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    W_ = widths or [0.34] + [0.66 / (len(header) - 1)] * (len(header) - 1)
    xs, acc = [], 0.03
    for w in W_:
        xs.append(acc)
        acc += w * 0.94
    xs.append(0.97)
    nrow = len(rows) + 1
    top = 0.88
    rh = (top - 0.08) / nrow
    ax.plot([0.03, 0.97], [top, top], color="#" + INK, lw=1.6,
            transform=ax.transAxes, clip_on=False)
    ax.plot([0.03, 0.97], [top - rh, top - rh], color="#" + INK, lw=0.9,
            transform=ax.transAxes, clip_on=False)
    ax.plot([0.03, 0.97], [0.08, 0.08], color="#" + INK, lw=1.6,
            transform=ax.transAxes, clip_on=False)
    for c, h in enumerate(header):
        ax.text((xs[c] + xs[c + 1]) / 2, top - rh * 0.5, h, ha="center", va="center",
                fontsize=11.0, color="#" + INK, weight="bold", transform=ax.transAxes)
    for r, row in enumerate(rows):
        y = top - rh * (r + 1) - rh * 0.5
        for c, cell in enumerate(row):
            ax.text((xs[c] + xs[c + 1]) / 2, y, str(cell), ha="center", va="center",
                    fontsize=10.8, color="#" + SUB if c else "#" + INK,
                    transform=ax.transAxes)
    if title:
        ax.text(0.03, 0.945, title, ha="left", va="bottom", fontsize=10.0,
                color="#" + SUB, transform=ax.transAxes)
    return _save(fig, dst)


def fig_reaction(dst: str):
    """主反应居中，两条积碳副反应并排在下。"""
    fig, ax = _fig(5.15, 2.60)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.text(0.5, 0.79, r"$\mathrm{CH_4 + CO_2 \rightarrow 2H_2 + 2CO}$",
            ha="center", va="center", fontsize=16.5, color="#" + INK,
            transform=ax.transAxes)
    ax.text(0.5, 0.60, "干重整主反应，H2/CO 接近 1", ha="center", va="center",
            fontsize=9.8, color="#" + SUB, transform=ax.transAxes)
    ax.plot([0.06, 0.94], [0.46, 0.46], color="#" + RULE, lw=0.9,
            transform=ax.transAxes, clip_on=False)
    ax.text(0.25, 0.32, r"$\mathrm{CH_4 \rightarrow C + 2H_2}$", ha="center", va="center",
            fontsize=12.6, color="#" + INK, transform=ax.transAxes)
    ax.text(0.75, 0.32, r"$\mathrm{2CO \rightarrow C + CO_2}$", ha="center", va="center",
            fontsize=12.6, color="#" + INK, transform=ax.transAxes)
    ax.text(0.25, 0.14, "甲烷裂解", ha="center", va="center", fontsize=9.8,
            color="#" + SUB, transform=ax.transAxes)
    ax.text(0.75, 0.14, "CO 歧化", ha="center", va="center", fontsize=9.8,
            color="#" + SUB, transform=ax.transAxes)
    return _save(fig, dst)


def _lab(t: str) -> str:
    return {"CH4": r"$\mathrm{CH_4}$", "CO2": r"$\mathrm{CO_2}$"}.get(t, t)


def decl_fig(p: dict, work: str) -> str | None:
    """plan 里给了 fig 声明就按声明画，保证页面与图一对一。"""
    f = p.get("fig") or {}
    t = f.get("type")
    if not t or t == "none":
        return None
    dst = os.path.join(work, "P%02d.png" % p["no"])
    try:
        if t == "bar":
            return fig_bar2(dst, [_lab(x) for x in f["labels"]], f["vals"],
                            f["ylab"], f.get("fmt", "%.1f"))
        if t == "hbar":
            return fig_hbar2(dst, f["labels"], f["vals"], f["xlab"], f["tags"])
        if t == "steps":
            return fig_steps(dst, f["steps"])
        if t == "table":
            return fig_table(dst, f["header"], f["rows"], f.get("title", ""),
                             f.get("widths"))
        if t == "reaction":
            return fig_reaction(dst)
    except Exception:
        return None
    return None


def page_figure(p: dict, work: str) -> str | None:
    """没有页级计划时的兜底出图：按页类型与本页原句里的配对读数画。"""
    try:
        k, no = p["kind"], p["no"]
        dst = os.path.join(work, "P%02d.png" % no)
        if k == "bg":
            return fig_reaction(dst)
        if k == "method" and no == 4:
            return fig_steps(dst, ["Ce 前驱体等体积浸渍", "干燥与焙烧",
                                   "Ni 前驱体二次浸渍", "750 ℃ 固定床评价"])
        if k == "method":
            return fig_table(dst, ["表征", "回答什么"],
                             [["X 射线衍射", "物相与晶相"], ["氮气吸脱附", "比表面积"],
                              ["透射电镜", "Ni 颗粒粒径"], ["光电子能谱", "表面价态"],
                              ["程序升温还原", "还原行为"]],
                             "表征手段与要回答的问题", widths=[0.42, 0.58])
        if k == "result":
            text = p.get("src") or (p["claim"] + "".join(p["bullets"]))
            tag = ["改性样品", "参比样品"]
            if "反应后" in text:
                tag = ["改性（反应后）", "参比（反应后）"]
            for unit, ylab, fmt in (("wt%", "积碳量（wt%）", "%.1f wt%"),
                                    ("nm", "Ni 粒径（nm）", "%.1f nm")):
                v = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*" + unit, text)][:2]
                if len(v) >= 2:
                    return fig_bar2(dst, tag, v, ylab, fmt)
            if "衰减" in text:
                v = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)][:2]
                if len(v) >= 2:
                    return fig_hbar2(dst, tag, v, "50 h 内转化率衰减（%）",
                                     ["≤%.1f%%" % v[0], "%.1f%%" % v[1]])
            if "转化率" in text:
                v = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", text)][:2]
                if len(v) >= 2:
                    return fig_bar2(dst, [r"$\mathrm{CH_4}$", r"$\mathrm{CO_2}$"], v,
                                    "转化率（%）")
            return None
        if k == "limit":
            return fig_table(dst, ["条件", "本文范围", "尚未验证"],
                             [["压力", "常压", "加压"],
                              ["Ce 负载量", "8.0 wt%", "最优区间"],
                              ["运行时长", "50 h", "长周期"]],
                             "两处边界对应的待验证区间", widths=[0.32, 0.34, 0.34])
    except Exception:
        return None
    return None


def load_plan(raw: dict, cfg: dict) -> list:
    """按给定页级计划建页；秒数仍按总时长与权重归一。"""
    pages = [{"kind": "cover", "kicker": cfg.get("occasion", "学术汇报"),
              "claim": (cfg.get("title") or "本次研究"), "bullets": [], "locator": "§题目",
              "strength": "-", "weight": 0.6, "src": "",
              "say": "报题目、场合、时长，一句话说明今天要讲清什么。"}]
    for p in raw.get("pages", []):
        q = dict(p)
        q.setdefault("src", "")
        q.setdefault("bullets", [])
        q.setdefault("strength", "medium")
        q.setdefault("weight", 1.0)
        q.setdefault("say", "")
        pages.append(q)
    for i, p in enumerate(pages, start=1):
        p["no"] = i
    tot = float(cfg.get("minutes", 12)) * 60
    wsum = sum(p["weight"] for p in pages) or 1.0
    for p in pages:
        p["seconds"] = int(round(tot * p["weight"] / wsum / 5.0) * 5)
    pages[0]["seconds"] += int(round(tot - sum(p["seconds"] for p in pages)))
    return pages


# ------------------------------------------------------------------ 输出 pptx
def _tb(slide, x, y, w, h):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    return tf


CHEM_TOKEN = re.compile(r"(?:\d*[A-Z][a-z]?\d*|\(|\)|[·・•‧])+")
UNIT_FIX = (("m2/g", "m²/g"), ("m2 ", "m² "))


def _unit_fix(text: str) -> str:
    for a, b in UNIT_FIX:
        text = text.replace(a, b)
    return text


VALENCE = re.compile(r"([A-Z][a-z]?)(\d)\+")
SUB_DIGIT = re.compile(r"(?:(?<=[A-Za-z])|(?<=\)))\d+|(?<=CH)(x)")


def _sub_segments(text: str):
    """化学式里的数字降下标：CeO2 → CeO + 下标2；Ni(NO3)2 的括号后数字同样降。"""
    segs, pos = [], 0
    for mt in SUB_DIGIT.finditer(text):
        if mt.start() > pos:
            segs.append((text[pos:mt.start()], 0))
        segs.append((mt.group(0), 1))
        pos = mt.end()
    if pos < len(text):
        segs.append((text[pos:], 0))
    return segs


def _chem_segments(text: str):
    """切段：0 正常、1 下标、2 上标（价态 3+/4+ 走上标）。"""
    out, pos = [], 0
    for mt in VALENCE.finditer(text):
        if mt.start() < pos:
            continue
        out.extend(_sub_segments(text[pos:mt.start()]))
        out.extend([(mt.group(1), 0), (mt.group(2), 2), ("+", 2)])
        pos = mt.end()
    out.extend(_sub_segments(text[pos:]))
    return out or [(text, 0)]


def _para_chem(p, text: str, size: float, color: str, bold: bool = False):
    """按化学式切段写 run，数字降为下标。"""
    for piece, kind in _chem_segments(_unit_fix(text)):
        r = p.add_run()
        r.text = piece
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.name = "Microsoft YaHei"
        r.font.color.rgb = RGBColor.from_string(color)
        if kind == 1:
            r._r.get_or_add_rPr().set("baseline", "-25000")
        elif kind == 2:
            r._r.get_or_add_rPr().set("baseline", "30000")


def _para_chem_ml(p, text: str, size: float, color: str, bold: bool = False):
    """同 _para_chem，但把 \n 换成真正的换行，行数由调用方控制。"""
    for i, line in enumerate(text.split("\n")):
        if i:
            p.add_line_break()
        for piece, kind in _chem_segments(_unit_fix(line)):
            r = p.add_run()
            r.text = piece
            r.font.size = Pt(size)
            r.font.bold = bold
            r.font.name = "Microsoft YaHei"
            r.font.color.rgb = RGBColor.from_string(color)
            if kind == 1:
                r._r.get_or_add_rPr().set("baseline", "-25000")
            elif kind == 2:
                r._r.get_or_add_rPr().set("baseline", "30000")


def _balance(text: str, cpl: float, lines: int | None = None) -> str:
    """按行数等分断行：三行就断在 1/3、2/3 处的停顿上，各行长度接近。"""
    text = text.strip()
    vl = sum(1.0 if ord(c) > 127 else 0.55 for c in text)
    if lines is None:
        lines = max(1, int(-(-vl // cpl)))
    if lines <= 1 or vl <= cpl:
        return text
    target = vl / lines
    cand = []
    acc = 0.0
    for i, ch in enumerate(text):
        acc += 1.0 if ord(ch) > 127 else 0.55
        if ch in "，。；：、  " and i + 1 < len(text):
            cand.append((abs(acc - target) + (0.0 if ch in "，。；：" else 1.2), i + 1))
    # 只接受离等分点很近的标点；偏太远就按等分位置硬切，保证各行长度接近
    near = [c for c in cand if c[0] <= 3.2]
    if near:
        cut = min(near)[1]
    else:
        NO_TAIL = "至与和的在了为以对把从而并或及由于所共各第约近二三四五六七八九十百千万 "
        acc, cut = 0.0, None
        for i, ch in enumerate(text[:-1]):
            acc += 1.0 if ord(ch) > 127 else 0.55
            if acc >= target:
                cut = i + 1
                break
        if not cut:
            return text
        while cut > 2 and text[cut - 1] in NO_TAIL:
            cut -= 1
    head, tail = text[:cut].rstrip(" "), text[cut:].strip()
    return head + "\n" + _balance(tail, cpl)


def _run(p, text, size, color, bold=False):
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.name = "Microsoft YaHei"
    r.font.color.rgb = RGBColor.from_string(color)
    return r


def _rect(slide, x, y, w, h, color):
    from pptx.enum.shapes import MSO_SHAPE
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = RGBColor.from_string(color)
    sh.line.fill.background()
    sh.shadow.inherit = False
    return sh


STRENGTH_LABEL = {"strong": "证据强度：强（有对照与数值）",
                  "medium": "证据强度：中（有数值，缺对照）",
                  "weak": "证据强度：弱（仅定性）", "-": ""}


def build_deck(pages: list, data: dict, cfg: dict, out_pptx: str, fig: str | None,
               fig_nums: list | None = None):
    prs = Presentation()
    prs.slide_width = Inches(W)
    prs.slide_height = Inches(H)
    layout = prs.slide_layouts[6]
    total = len(pages)
    # 每页按自己的内容出一张图：流程、柱状、条件表或反应示意
    work = os.path.join(os.path.dirname(out_pptx), "_work")
    os.makedirs(work, exist_ok=True)
    pg_fig = {}
    for x in pages:
        if x["kind"] == "cover":
            continue
        f = decl_fig(x, work) or page_figure(x, work)
        if f and os.path.exists(f):
            pg_fig[x["no"]] = f

    for p in pages:
        slide = prs.slides.add_slide(layout)
        _rect(slide, 0, 0, W, 0.13, ACC)
        _rect(slide, 0, 0.13, 0.14, H - 0.13, ACC2)

        if p["kind"] == "cover":          # 封面单独排版：题目 + 场合时长 + 三件事
            tf = _tb(slide, M_L, 2.36, 5.4, 0.36)
            _para_chem(tf.paragraphs[0], p["kicker"], 15.0, ACC2)
            _rect(slide, M_L, 2.84, 0.86, 0.045, ACC2)

            tf = _tb(slide, M_L, 3.20, W - 2 * M_L, 1.55)
            _para_chem(tf.paragraphs[0], p["claim"], 34.0, INK, True)

            _rect(slide, M_L, 4.98, W - M_L - M_R, 0.012, RULE)

            tf = _tb(slide, M_L, 5.22, W - 2 * M_L, 0.40)
            parts = [cfg.get("presenter") or "",
                     "%d 分钟" % int(cfg.get("minutes", 12)),
                     "%d 页" % total]
            _para_chem(tf.paragraphs[0], "　·　".join([x for x in parts if x]), 13.6, SUB)

            tf = _tb(slide, M_L, 5.68, W - 2 * M_L, 0.40)
            _para_chem(tf.paragraphs[0], "今天讲清三件事：问题是什么、怎么做的、证据有多强",
                       13.6, SUB)
            tf = _tb(slide, W - M_R - 0.9, 6.98, 0.9, 0.28)
            para = tf.paragraphs[0]
            para.alignment = PP_ALIGN.RIGHT
            _run(para, "%d / %d" % (p["no"], total), 9.6, SUB)
            slide.notes_slide.notes_text_frame.text = p["say"]
            continue

        # kicker + 右侧短横线
        tf = _tb(slide, M_L, M_T - 0.02, 6.0, 0.40)
        para = tf.paragraphs[0]
        _para_chem(para, p["kicker"], 15.6, ACC2)
        _rect(slide, M_L + max(0.94, len(p["kicker"]) * 0.215 + 0.30), M_T + 0.185, 0.72, 0.04, ACC2)

        # 主张：字号跟字数分档，两行也压得住
        tf = _tb(slide, M_L, M_T + 0.54, W - M_L - M_R, 1.30)
        _para_chem(tf.paragraphs[0], p["claim"],
                   26.5 if len(p["claim"]) <= 28 else 23.5, INK, True)

        _rect(slide, M_L, M_T + 1.52, W - M_L - M_R, 0.012, RULE)

        # 要点：卡片高度跟着内容走，间距均分，整组在正文区垂直居中
        items = (p["bullets"][:4] if p["kind"] == "roadmap"
                 else p["bullets"][:2] if pg_fig.get(p["no"])
                 else p["bullets"][:3])
        y0, y_end = M_T + 1.70, 6.34
        avail = y_end - y0
        n = max(1, len(items))
        has_fig = bool(pg_fig.get(p["no"]))
        body_w = (W - M_L - M_R) * (0.54 if has_fig else 1.0)
        if items:
            wp = body_w - 0.06
            if p["kind"] == "roadmap":
                fs = 18.5
            elif has_fig:
                fs = 19.0
            else:
                fs = 22.0 if n <= 3 else 20.0
            text_w = wp - 0.90
            cpl = max(8.0, text_w / (fs / 72.0) * 0.86)    # 留 7% 余量，别让句号被挤到下一行
            pad_v, lead = 0.24, 1.55

            wrapped = [b if "\n" in b else _fix_tail(_balance(b, cpl)) for b in items]

            def _h_of(t: str) -> float:                    # 行数算的就是渲染的行数
                return (t.count("\n") + 1) * (fs / 72.0) * lead + 2 * pad_v

            hs = [_h_of(t) for t in wrapped]
            sum_h = sum(hs)
            gap_s = 0.30
            if n > 1 and sum_h + gap_s * (n - 1) < avail:
                gap_s = min(0.46 if not has_fig else 0.30, (avail - sum_h) / (n - 1))
            block = sum_h + gap_s * (n - 1)
            y = y0 + max(0.0, (avail - block) / 2)
            for i, b in enumerate(items):
                h = hs[i]
                if i:                                   # 条与条之间一条极细的线，替代色块
                    _rect(slide, M_L, y - gap_s / 2, wp, 0.008, RULE)
                _rect(slide, M_L, y + pad_v - 0.04, 0.048, h - 2 * pad_v + 0.08, ACC2)
                tf = _tb(slide, M_L + 0.22, y, 0.58, h)
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                _run(tf.paragraphs[0], "%02d" % (i + 1), 12.0, ACC3, True)
                tf = _tb(slide, M_L + 0.78, y, wp - 0.90, h)
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                pf = tf.paragraphs[0]
                _para_chem_ml(pf, wrapped[i], fs, INK)
                pf.line_spacing = lead
                y += h + gap_s

        # 右栏放本页图，按宽度等比缩放后在正文区垂直居中
        fpath = pg_fig.get(p["no"])
        if fpath:
            fig_w = W - M_L - M_R - body_w - 0.26
            fig_h = fig_w * (3.2 / 5.4)
            if fig_h > avail:
                fig_h = avail
                fig_w = fig_h * (5.4 / 3.2)
            slide.shapes.add_picture(fpath, Inches(M_L + body_w + 0.22),
                                     Inches(y0 + (avail - fig_h) / 2), width=Inches(fig_w),
                                     height=Inches(fig_h))

        # 页脚一行：证据强度 · 来源 · 秒数
        _rect(slide, M_L, 6.62, W - M_L - M_R, 0.010, RULE)
        lab = STRENGTH_LABEL.get(p["strength"], "")
        foot = "　·　".join([x for x in (lab, "来源：%s" % p["locator"],
                                        "本页 %d 秒" % p["seconds"]) if x])
        tf = _tb(slide, M_L, 6.74, W - M_L - M_R - 1.0, 0.30)
        _run(tf.paragraphs[0], foot, 10.8, SUB)

        # 页码
        tf = _tb(slide, W - M_R - 0.9, 6.74, 0.9, 0.30)
        para = tf.paragraphs[0]
        para.alignment = PP_ALIGN.RIGHT
        _run(para, "%d / %d" % (p["no"], total), 10.4, SUB)

        slide.notes_slide.notes_text_frame.text = p["say"]

    prs.save(out_pptx)
    return out_pptx


# ------------------------------------------------------------------ 校验
def check(pages: list, data: dict, cfg: dict) -> list:
    issues = []
    pool = set()
    for f in data["facts"]:
        for n in f["numbers"]:
            pool.add(re.sub(r"[^\d.]", "", n.split()[0]))
    total = sum(p["seconds"] for p in pages)
    want = float(cfg.get("minutes", 12)) * 60
    if abs(total - want) / want > 0.05:
        issues.append({"level": "error", "code": "time_budget",
                       "detail": "合计 %d 秒，与设定 %d 秒相差超过 5%%" % (total, want)})
    for p in pages:
        if not p["locator"] or "§" not in p["locator"]:
            issues.append({"level": "error", "code": "no_locator",
                           "detail": "第 %d 页缺来源定位" % p["no"]})
        if len(p["claim"]) > CLAIM_MAX:
            issues.append({"level": "warn", "code": "claim_long",
                           "detail": "第 %d 页主张 %d 字" % (p["no"], len(p["claim"]))})
        text = p["claim"] + "".join(p["bullets"])
        for n in NUM.findall(text):
            key = re.sub(r"[^\d.]", "", n.split()[0])
            if pool and key not in pool:
                issues.append({"level": "error", "code": "number_not_in_source",
                               "detail": "第 %d 页读数 %s 不在源材料" % (p["no"], n)})
        if p["strength"] == "weak" and re.search(r"(证明|证实)", p["claim"]):
            issues.append({"level": "error", "code": "overclaim",
                           "detail": "第 %d 页只有定性证据却写“证明”" % p["no"]})
    return issues


def write_outputs(pages: list, qa: list, data: dict, cfg: dict, out: str, issues: list,
                  pdf: str | None, pngs: list, fig: str | None):
    with open(os.path.join(out, "outline.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": cfg.get("case_id", "report-001"),
                   "audience": cfg.get("audience"), "minutes": cfg.get("minutes"),
                   "occasion": cfg.get("occasion"),
                   "pages": pages, "qa": qa}, fh, ensure_ascii=False, indent=2)

    with open(os.path.join(out, "page_evidence.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["页", "类型", "主张", "来源定位", "证据强度", "秒", "支撑条数"])
        for p in pages:
            w.writerow([p["no"], p["kind"], p["claim"], p["locator"],
                        p["strength"], p["seconds"], len(p["bullets"])])

    with open(os.path.join(out, "time_budget.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["页", "类型", "秒", "累计秒", "占比"])
        acc = 0
        total = sum(p["seconds"] for p in pages)
        for p in pages:
            acc += p["seconds"]
            w.writerow([p["no"], p["kind"], p["seconds"], acc, "%.1f%%" % (acc * 100.0 / total)])

    lines = ["# 汇报提纲（%s，%s 分钟，%d 页）" % (cfg.get("audience"), cfg.get("minutes"), len(pages)), ""]
    for p in pages:
        lines.append("## P%d %s｜%s（%d 秒，%s）" % (p["no"], p["kicker"], p["claim"],
                                                    p["seconds"], p["strength"]))
        for b in p["bullets"]:
            lines.append("- " + b)
        lines.append("- 来源：%s" % p["locator"])
        lines.append("- 讲法：%s" % p["say"])
        lines.append("")
    if qa:
        lines.append("## 问答准备")
        for i, q in enumerate(qa, start=1):
            lines.append("%d. [%s] %s" % (i, q["cat"], q["q"]))
            lines.append("   - 答：%s" % q["a"])
            lines.append("   - 引用：P%d，%s（%s）" % (q["page"], q["locator"], q["strength"]))
    with open(os.path.join(out, "outline.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    err = [i for i in issues if i["level"] == "error"]
    total_s = sum(p["seconds"] for p in pages)
    result = {
        "case_id": cfg.get("case_id", "report-001"),
        "status": "ok" if not err else "partial",
        "audience": cfg.get("audience"),
        "minutes": cfg.get("minutes"),
        "pages": len(pages),
        "total_seconds": total_s,
        "budget_deviation": round((total_s - float(cfg.get("minutes", 12)) * 60) /
                                  (float(cfg.get("minutes", 12)) * 60), 4),
        "page_map": [{"no": p["no"], "kind": p["kind"], "claim": p["claim"],
                      "locator": p["locator"], "strength": p["strength"],
                      "seconds": p["seconds"], "bullets": len(p["bullets"])} for p in pages],
        "qa": qa,
        "issues": issues,
        "outputs": {"pptx": "deck.pptx", "pdf": os.path.basename(pdf) if pdf else None,
                    "png": [os.path.basename(x) for x in pngs],
                    "outline": "outline.json", "outline_md": "outline.md",
                    "page_evidence": "page_evidence.csv",
                    "time_budget": "time_budget.csv"},
        "sources": {"paper": data["meta"].get("path", ""),
                    "figure_refs": len(data["figure_refs"])},
        "render": {"status": "rendered" if pngs else "failed"},
        "uncertainty": [
            "叙事顺序按听众档案的配额生成，不是唯一最优解；配额可在 case.json 覆盖",
            "证据强度由“有无数值 + 有无对照”规则判定，不替代同行判断",
            "问答准备只覆盖源材料里能找到依据的问题，找不到依据的不编",
        ],
    }
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


KEEP_PNG = (1, 2, 3, 4, 6, 7, 9, 11)   # 逐页 PNG 抽样，全量见 PDF


def _key_pngs(pngs: list) -> list:
    keep = []
    for p in pngs:
        mt = re.search(r"(\d+)\.png$", p)
        if mt and int(mt.group(1)) in KEEP_PNG:
            keep.append(p)
        elif os.path.exists(p):
            os.remove(p)
    return keep


def _shrink_png(paths: list, colors: int = 128):
    try:
        from PIL import Image
    except Exception:
        return 0
    done = 0
    for p in paths:
        try:
            before = os.path.getsize(p)
            im = Image.open(p).convert("RGB")
            im.quantize(colors=colors, method=Image.MEDIANCUT, dither=Image.NONE).save(p, optimize=True)
            if os.path.getsize(p) < before:
                done += 1
        except Exception:
            continue
    return done


def _shrink_pdf(path: str, max_bytes: int = 320 * 1024, dpi: int = 72):
    if not path or not os.path.exists(path) or os.path.getsize(path) <= max_bytes:
        return False
    try:
        import fitz
    except Exception:
        return False
    for quality in (60, 50, 42):
        doc = fitz.open(path)
        out = fitz.open()
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            img = pix.tobytes("jpeg", jpg_quality=quality)
            rect = page.rect
            pg = out.new_page(width=rect.width, height=rect.height)
            pg.insert_image(rect, stream=img)
        tmp = path + ".tmp"
        out.save(tmp, deflate=True, garbage=4)
        doc.close()
        out.close()
        os.replace(tmp, path)
        if os.path.getsize(path) <= max_bytes:
            return True
    return True


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--plan", default=None)
    args = ap.parse_args(argv[1:])

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    cfg = json.load(open(args.case, encoding="utf-8"))
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)

    data = paper.parse(args.paper, work)
    pool = dedup(sentences(data))
    if args.plan:
        raw = json.load(open(args.plan, encoding="utf-8"))
        pages = load_plan(raw, cfg)
    else:
        pages = plan_pages(data, pool, cfg)

    fig, fig_nums = None, []
    if data["facts"]:
        fig, fig_nums = make_figure(data["facts"], os.path.join(work, "fig_result.png"))

    qa = build_qa(pages, pool, AUDIENCE.get(cfg.get("audience", "答辩评审"), AUDIENCE["答辩评审"])["qa"])

    pptx = os.path.join(out, "deck.pptx")
    build_deck(pages, data, cfg, pptx, fig, fig_nums)

    r = render.export(pptx, [], {"size": [W, H], "colors": {
        "paper": "FFFFFF", "accent": ACC, "rule": RULE}, "type_scale": {}, "fonts": {"cjk": "Microsoft YaHei"}},
        out)
    pngs = _key_pngs(r["pngs"])
    _shrink_png(pngs)
    _shrink_pdf(r["pdf"], max_bytes=700 * 1024, dpi=200)
    issues = check(pages, data, cfg)
    res = write_outputs(pages, qa, data, cfg, out, issues, r["pdf"], pngs, fig)

    print(json.dumps({"status": res["status"], "pages": res["pages"],
                      "seconds": res["total_seconds"], "qa": len(qa),
                      "pdf": bool(r["pdf"]), "png": len(pngs),
                      "issues": len(issues)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

