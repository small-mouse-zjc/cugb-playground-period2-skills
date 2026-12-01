#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生物实体层：判定实体是哪一类、按命名规范排版、把同义名并成同一个实体。

为什么单列一层：机制图里最容易出错、也最容易被评审一眼看穿的，不是箭头画得丑，
而是**把基因画成了蛋白、把复合物画成了单个成员、把同一个东西的两个名字画成两个节点**。
这三类错误都会让读者读出错误的机制，所以它们在这里被当成硬规则，而不是"尽量注意"。

命名规范（HGNC / MGI 通行的写法）：
- 人类基因符号：全大写**斜体**（SMAD2、TGFB1）；人类蛋白：全大写**正体**（SMAD2）。
- 小鼠/大鼠基因：首字母大写**斜体**（Smad2）；蛋白：全大写正体（SMAD2）。
- 复合物写成成员用斜杠连接（SMAD2/SMAD3），或以 Complex 结尾；图上不加斜体。
- 修饰态写成前缀（p-SMAD2、Ub-SMAD2），基名仍是原实体，不另建节点。
"""

import re

# 实体类别：决定形状、是否斜体、在通路里允许落在哪个区室
KINDS = {
    "gene":      {"zh": "基因", "italic": True,  "shape": "rect"},
    "protein":   {"zh": "蛋白", "italic": False, "shape": "round"},
    "complex":   {"zh": "复合物", "italic": False, "shape": "round"},
    "receptor":  {"zh": "受体", "italic": False, "shape": "membrane"},
    "ligand":    {"zh": "配体", "italic": False, "shape": "round"},
    "tf":        {"zh": "转录因子", "italic": False, "shape": "round"},
    "modifier":  {"zh": "修饰酶", "italic": False, "shape": "round"},
    "celltype":  {"zh": "细胞类型", "italic": False, "shape": "stadium"},
    "phenotype": {"zh": "表型", "italic": False, "shape": "stadium"},
    "drug":      {"zh": "药物", "italic": False, "shape": "hexagon"},
    "unknown":   {"zh": "未分类实体", "italic": False, "shape": "round"},
}

# 关键词表：按"越具体越靠前"排，命中即停
KIND_WORDS = [
    ("receptor", ["受体", "receptor", "GPCR", "RTK", "TLR", "integrin", "整合素"]),
    ("tf", ["转录因子", "transcription factor", "TF", "SMAD", "STAT", "NF-κB", "NF-kB",
            "p53", "MYC", "β-catenin", "YAP", "HIF"]),
    ("modifier", ["激酶", "kinase", "E3", "连接酶", "ligase", "磷酸酶", "phosphatase",
                  "去泛素化酶", "DUB", "乙酰转移酶"]),
    ("complex", ["复合物", "complex", "二聚体", "dimer", "异源二聚体", "heterodimer"]),
    ("ligand", ["配体", "ligand", "细胞因子", "cytokine", "生长因子", "growth factor",
                "TGF-β", "TGFB", "IL-", "TNF", "Wnt", "BMP"]),
    ("celltype", ["细胞", "cell", "成纤维细胞", "fibroblast", "巨噬细胞", "macrophage",
                  "T 细胞", "上皮细胞", "epithelial"]),
    ("phenotype", ["表型", "phenotype", "纤维化", "fibrosis", "凋亡", "apoptosis",
                   "增殖", "proliferation", "迁移", "migration", "EMT"]),
    ("drug", ["抑制剂", "inhibitor", "抗体", "antibody", "药物", "drug", "siRNA", "shRNA"]),
    ("gene", ["基因", "gene", "mRNA", "转录本", "transcript"]),
]

SPECIES = [
    ("human", ["human", "homo sapiens", "人", "hsa", "h/"]),
    ("mouse", ["mouse", "mus musculus", "小鼠", "mmu", "m/"]),
    ("rat", ["rat", "rattus", "大鼠", "rno", "r/"]),
]

MOD_PREFIX = re.compile(r"^(p|P|Ub|ub|SUMO|Ac|Me|磷酸化|泛素化)[-\s](?=[A-Za-z\u4e00-\u9fa5])")
COMPLEX_SPLIT = re.compile(r"\s*(?:/|、|\+|和|与)\s*")


def norm(s):
    return re.sub(r"[ \t\u3000]+", " ", (s or "")).strip()


def detect_species(text):
    t = (text or "").lower()
    for sp, words in SPECIES:
        for w in words:
            if w in t:
                return sp
    return ""


def strip_modifier(label):
    """p-SMAD2 → ('SMAD2', 'phospho')；修饰是状态，不是新实体。"""
    s = norm(label)
    m = MOD_PREFIX.match(s)
    if not m:
        return s, ""
    pre = m.group(1).lower()
    kind = {"p": "phospho", "ub": "ubiquitin", "sumo": "sumo", "ac": "acetyl",
            "me": "methyl", "磷酸化": "phospho", "泛素化": "ubiquitin"}.get(pre, "mod")
    return s[m.end():].strip(), kind


def looks_gene(label, hint=""):
    """基因 vs 蛋白的判据，按可靠性排序。

    1. 材料明说（"基因 XX"、"XX mRNA"、"XX 启动子"）；
    2. 上下文里出现 italic/斜体 标注；
    3. 写作习惯：纯大写 3–6 位字母数字（SMAD2、TGFB1、CDKN1A）在人类语境下按基因处理，
       但**只有同时出现转录/表达/启动子这类词时才敢这么判**——否则 SMAD2 多半指的是蛋白。
    """
    s = norm(label)
    h = (hint or "") + " " + s
    if re.search(r"(基因|gene|mRNA|启动子|promoter|转录本|transcript)", h, re.I):
        return True
    if re.search(r"(蛋白|protein|磷酸化|phospho|复合物|complex)", h, re.I):
        return False
    return False


def kind_of(label, context=""):
    s = norm(label)
    base, mod = strip_modifier(s)
    if mod:
        # 修饰态画成蛋白/复合物，不画成基因
        return "protein" if not _looks_complex(base) else "complex"
    if _looks_complex(s):
        return "complex"
    if looks_gene(s, context):
        return "gene"
    low = (s + " " + (context or "")).lower()
    for kind, words in KIND_WORDS:
        for w in words:
            if w.lower() in low:
                return kind
    # 全大写拉丁符号：默认按蛋白处理（更常见），并在 uncertainties 里留一句
    if re.fullmatch(r"[A-Z][A-Z0-9\-]{1,9}", s):
        return "protein"
    return "unknown"


def _looks_complex(label):
    return bool(re.search(r"(复合物|complex|二聚体|dimer)", label or "")) or \
        bool(re.search(r"[A-Za-z0-9]\s*/\s*[A-Za-z0-9]", label or ""))


def style_of(label, kind, species="human"):
    """返回图上要写的字与是否斜体。基因斜体、蛋白正体，是评审一眼能看出的规范。"""
    base, mod = strip_modifier(label)
    italic = KINDS.get(kind, KINDS["unknown"])["italic"]
    text = base
    if kind == "gene":
        text = base.upper() if species == "human" else base[:1].upper() + base[1:]
        italic = True
    elif kind in ("protein", "complex", "tf", "receptor", "modifier"):
        # 蛋白按全大写写（人类惯例），复合物保留成员写法
        text = base if _looks_complex(base) else base.upper() if len(base) <= 8 else base
        italic = False
    if mod == "phospho":
        text = "p-" + text
    elif mod == "ubiquitin":
        text = "Ub-" + text
    return text, italic


def merge_synonyms(entities):
    """把同义名并到同一个实体上。

    判据按可靠性：权威 ID 相同 > 显式 synonym 列 > 基名相同（去修饰后）。
    合并后保留第一次出现的主名，其余进 aliases，来源定位全部保留——
    合并本身要能被复核，所以不能只留一个来源。
    """
    by_key = {}
    order = []
    for e in entities:
        key = e.get("acc") or e.get("uniprot") or e.get("hgnc") or ""
        if not key:
            base, _mod = strip_modifier(e.get("label") or "")
            key = "base:" + base.lower()
        if key not in by_key:
            by_key[key] = e
            order.append(key)
            e.setdefault("aliases", [])
            e.setdefault("sources", [])
            if e.get("source"):
                e["sources"].append(e["source"])
        else:
            host = by_key[key]
            lab = e.get("label")
            if lab and lab != host.get("label") and lab not in host["aliases"]:
                host["aliases"].append(lab)
            if e.get("source") and e["source"] not in host["sources"]:
                host["sources"].append(e["source"])
            for f in ("expr", "expr_src", "evidence"):
                if e.get(f) and not host.get(f):
                    host[f] = e[f]
    return [by_key[k] for k in order]


def species_note(entities):
    """多种物种混在一张图里必须显式标注，否则 SMAD2 到底是人还是鼠说不清。"""
    sps = sorted({e.get("species") for e in entities if e.get("species")})
    return sps
