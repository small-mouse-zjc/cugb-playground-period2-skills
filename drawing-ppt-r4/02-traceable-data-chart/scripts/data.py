#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据层：把表格读成「带来源定位的列」，再把列变成可画的系列。

本层的唯一原则：**每个数都带着它来自哪个单元格**。
表里第 3 行第 2 列的 42.5，在这里记成 `data.csv#T1R3/C2`；
图上那根柱子的高度、那个点的位置、那段误差线的长度，最终都挂在这个字符串上。
没有这个字符串的数，一律不许上图。
"""

import csv
import json
import os
import re

NUM_RE = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?(?:[eE][+-]?\d+)?$")
MISSING = {"", "-", "—", "na", "n/a", "nan", "null", "none", "nd", ".", "缺", "缺失", "无"}
# 表头里的单位：括号内、方括号内、或最后一个下划线/斜杠后的纯单位串
UNIT_PATTERNS = [
    re.compile(r"[（(\[]\s*([^）)\]]{1,12})\s*[）)\]]\s*$"),
    re.compile(r"[,，]\s*([a-zA-Z%‰°µμ/·\^0-9\-]{1,12})\s*$"),
    re.compile(r"_(%|[a-zA-Zµμ]{1,6})$"),
]
# 误差列识别
ERR_WORDS = ("sd", "std", "stdev", "se", "sem", "ci", "err", "error", "±", "标准差", "标准误", "误差")


def norm(s):
    return re.sub(r"[ \t\u3000]+", " ", (s or "")).strip()


def to_num(s):
    """尽量把单元格变成 float；变不了返回 None（不猜）。"""
    if s is None:
        return None
    t = norm(str(s)).replace("\u00a0", " ")
    if t.lower() in MISSING:
        return None
    t = t.replace(",", "").replace("，", "")
    # 剥离尾随单位（"42.5 %" 或 "42.5%"）
    m = re.match(r"^([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\d\s].*)?$", t)
    if not m:
        return None
    try:
        return float(m.group(1))
    except Exception:
        return None


_UNIT_SYMBOLS = set("%‰°′″μµ/·^²³⁴⁻¹⁰")
_UNIT_WORDS = {
    "mg", "kg", "ug", "ng", "g", "t", "ml", "ul", "l", "mm", "cm", "nm", "um", "km", "m",
    "s", "ms", "us", "ns", "min", "h", "d", "yr", "k", "c", "pa", "kpa", "mpa", "gpa",
    "mol", "mmol", "umol", "mM", "nM", "a", "v", "mv", "w", "kw", "j", "kj", "hz", "khz",
    "da", "kda", "rpm", "cfu", "mev", "ev", "kev", "ppm", "ppb", "wt", "vol", "at",
}


def _looks_like_unit(u):
    """括号里的东西到底是不是单位。

    `1D(2p-2)`、`1S(2s-2)` 这类是谱项/能级记号，不是单位；
    早前一律按"结尾括号=单位"拆，把 1D(2p-2) 拆成名字 1D + 单位 2p-2，
    两个 1S 通道直接撞名，图上合成一条线。
    """
    if not u:
        return False
    if any(ch in _UNIT_SYMBOLS for ch in u):
        return True
    if re.search(r"\d", u):          # 带数字的基本是能级/状态记号，不是单位
        return False
    if re.fullmatch(r"[A-Za-z]{1,6}", u):
        return u.lower() in _UNIT_WORDS or len(u) <= 3
    return False


def split_unit(header):
    """从表头里拆出（名字，单位）。拆不出单位就返回空串，不硬编。"""
    h = norm(header)
    for pat in UNIT_PATTERNS:
        m = pat.search(h)
        if m:
            unit = norm(m.group(1))
            name = norm(h[:m.start()]).strip(" ,，_")
            if name and _looks_like_unit(unit):
                return name, unit
    return h, ""


def is_err_name(name):
    low = name.lower()
    return any(w in low for w in ERR_WORDS)


# ---------------------------------------------------------------- 读表

def read_tables(docs):
    """从 core 抽出来的文档里，找所有能当数据表的材料。返回 [{file, header, rows}]。"""
    out = []
    for d in docs:
        kind = d.get("kind")
        if kind == "table":
            rows = []
            for b in d.get("blocks") or []:
                for r in b.get("rows") or []:
                    rows.append([norm(c) for c in r])
            if len(rows) >= 2:
                out.append({"file": d["rel"], "header": rows[0],
                            "rows": [(i, r) for i, r in enumerate(rows[1:], start=2)],
                            "sheet": "", "path": d.get("path")})
        elif kind == "xlsx":
            for b in d.get("blocks") or []:
                rows = [[norm(c) for c in r] for r in (b.get("rows") or [])]
                if len(rows) < 2:
                    continue
                out.append({"file": d["rel"], "header": rows[0],
                            "rows": [(i, r) for i, r in enumerate(rows[1:], start=2)],
                            "sheet": b.get("style", ""), "path": d.get("path")})
        elif kind == "json":
            out.extend(_tables_from_json(d))
    return out


def _tables_from_json(d):
    """JSON 里的 records / data / rows 数组，转成表。"""
    out = []
    try:
        with open(d["path"], "r", encoding="utf-8-sig") as f:
            obj = json.load(f)
    except Exception:
        return out
    cands = []
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        cands.append(("root", obj))
    elif isinstance(obj, dict):
        for k in ("records", "data", "rows", "values", "table"):
            if isinstance(obj.get(k), list) and obj[k] and isinstance(obj[k][0], dict):
                cands.append((k, obj[k]))
    for key, arr in cands:
        header = list(arr[0].keys())
        rows = []
        for i, item in enumerate(arr, start=1):
            rows.append((i + 1, [norm(str(item.get(h, ""))) for h in header]))
        out.append({"file": "%s#%s" % (d["rel"], key), "header": header, "rows": rows,
                    "sheet": key, "path": d["path"]})
    return out


# ---------------------------------------------------------------- 列画像

def profile(table):
    """给每列判类型（num/cat/time），并把每个单元格连同定位记下来。

    数值列要求 ≥80% 可解析——剩下 20% 是空值或注释，记进 missing，不当 0 处理。
    """
    header = table["header"]
    body = table["rows"]
    cols = []
    for ci, name in enumerate(header):
        base, unit = split_unit(name)
        vals, nums = [], []
        for ri, row in body:
            raw = row[ci] if ci < len(row) else ""
            v = to_num(raw)
            vals.append({"row": ri, "raw": raw, "value": v,
                         "loc": "%s#T1R%d/C%d" % (table["file"], ri, ci + 1)})
            if v is not None:
                nums.append(v)
        ratio = len(nums) / float(len(vals)) if vals else 0.0
        kind = "num" if (nums and ratio >= 0.8) else "cat"
        if is_err_name(name) and nums:
            # 误差列常常只在个别行有值（例如论文里只有实验点带误差），
            # 按 80% 阈值会被判成类别列，误差线就整条丢掉。
            kind = "num"
        if kind == "cat":
            low = [norm(v["raw"]).lower() for v in vals if norm(v["raw"])]
            if low and all(re.match(r"^[a-z]{3,9}$", x) for x in low) and \
                    len({x[:3] for x in low}) <= 3:
                kind = "time"      # Jan/Feb 这类
        # 缺失按列的性质算：数值列看"转不成数"，类别列看"格子本身是空的"。
        # 早前两类都按 value is None 记，结果每个类别列都被报成 100% 缺失。
        if kind in ("cat", "time"):
            n_missing = sum(1 for v in vals if not norm(v["raw"]))
        else:
            n_missing = sum(1 for v in vals if v["value"] is None)
        cols.append({"idx": ci, "name": base or name, "raw_name": name, "unit": unit,
                     "kind": kind, "num_ratio": round(ratio, 3),
                     "values": vals, "nums": nums,
                     "n_missing": n_missing,
                     "min": min(nums) if nums else None,
                     "max": max(nums) if nums else None,
                     "n_unique": len({v["raw"] for v in vals})})
    return cols
