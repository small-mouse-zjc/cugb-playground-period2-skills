#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""论文解析：文本/PDF → 章节、句子、图表引用、可提取图像。

只做"读原文并定位"，不做科学判断；任何抽取结果都带 locator（章节+段号或页码），
供上层页级证据映射回溯。抽取失败返回空结构并写 uncertainty，不补造内容。
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

SEC_PATTERNS = [
    ("abstract", r"^\s*(abstract|摘\s*要|内容提要)\s*[:：]?\s*$"),
    ("introduction", r"^\s*(?:\d+[\.\s、]*)?(introduction|引\s*言|前\s*言|绪\s*论)\s*[:：]?\s*$"),
    ("methods", r"^\s*(?:\d+[\.\s、]*)?(materials?\s+and\s+methods?|methods?|experimental(\s+section)?|"
                r"实验(部分|方法)?|材料与方法|研究方法|方\s*法|实验与表征)\s*[:：]?\s*$"),
    ("results", r"^\s*(?:\d+[\.\s、]*)?(results?(\s+and\s+discussion)?|结果(与讨论)?|结果与分析)\s*[:：]?\s*$"),
    ("discussion", r"^\s*(?:\d+[\.\s、]*)?(discussion|讨\s*论)\s*[:：]?\s*$"),
    ("conclusion", r"^\s*(?:\d+[\.\s、]*)?(conclusions?|summary|结\s*论|总\s*结)\s*[:：]?\s*$"),
    ("references", r"^\s*(?:\d+[\.\s、]*)?(references?|bibliography|参考文献)\s*[:：]?\s*$"),
]
SEC_COMPILED = [(k, re.compile(p, re.I)) for k, p in SEC_PATTERNS]

FIG_REF = re.compile(r"(fig(?:ure)?\.?\s*\d+[a-z]?|table\s*\d+|表\s*\d+|图\s*\d+)", re.I)
NUMERIC = re.compile(r"\d+(?:\.\d+)?\s*(?:wt%|m2/g|g-1|h-1|mL/min|mL|rpm|%|°C|℃|nm|min|h|K)")
SUBSEC = re.compile(r"^\d+(?:\.\d+)+[\s\u3000]*[\u4e00-\u9fffA-Za-z0-9\-]{0,24}$")
SENT_SPLIT = re.compile(r"(?<=[。！？；;])\s*|(?<=[.!?])[ \t]+(?=[A-Z\u4e00-\u9fff])")

# 结论性/证据性句式：用于把"主张候选句"和"支撑句"分开
CLAIM_HINT = re.compile(
    r"(表明|说明|证实|意味着|因此|因而|由此可见|结果显示|结果表明|we\s+show|we\s+find|"
    r"reveal|demonstrat|indicat|suggest|conclude|confirm)", re.I)
LIMIT_HINT = re.compile(r"(局限|不足|未能|尚需|有待|future\s+work|limitation|further\s+study|不确定)", re.I)
GAP_HINT = re.compile(r"(然而|但是|但|尚不清楚|缺乏|瓶颈|挑战|难题|however|remains?\s+unclear|"
                      r"challeng|bottleneck|lack)", re.I)


def _norm_line(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ")).strip()


def read_text(path: str) -> tuple[str, dict]:
    """读取 txt/md；PDF 走 PyMuPDF，逐页保留页码。"""
    meta: dict[str, Any] = {"path": os.path.basename(path), "kind": "txt", "pages": 0}
    low = path.lower()
    if low.endswith(".pdf"):
        meta["kind"] = "pdf"
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            try:
                import fitz  # type: ignore
            except Exception as exc:  # pragma: no cover
                raise RuntimeError("需要 PyMuPDF 或 pypdf 才能读 PDF: %s" % exc)
        doc = fitz.open(path)
        meta["pages"] = doc.page_count
        chunks = []
        for i, page in enumerate(doc, start=1):
            chunks.append("\n[[p%d]]\n%s" % (i, page.get_text("text")))
        text = "".join(chunks)
        doc.close()
        return text, meta
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read(), meta


def split_sections(text: str) -> list[dict]:
    """按章节标题切段，保留每段在原文中的出现顺序。"""
    lines = text.splitlines()
    sections: list[dict] = []
    cur = {"key": "front", "title": "题名与摘要区", "lines": []}
    for raw in lines:
        line = _norm_line(raw)
        if not line:
            continue
        if line.startswith("[[p") and line.endswith("]]"):
            cur["lines"].append(line)  # 页码标记原样保留，供 locator 使用
            continue
        matched = None
        for key, pat in SEC_COMPILED:
            if len(line) <= 40 and pat.match(line):
                matched = (key, line)
                break
        if matched:
            sections.append(cur)
            cur = {"key": matched[0], "title": matched[1], "lines": []}
            continue
        cur["lines"].append(line)
    sections.append(cur)

    # 章节内切段 + 句子：优先按原始换行分段，过短的行并入上一段（标题残行/续行）
    for sec in sections:
        paras = []
        for line in sec["lines"]:
            if line.startswith("[[p"):
                continue
            if len(line) <= 30 and SUBSEC.match(line):
                continue  # 小标题行，不作为段落并入正文
            if paras and (len(line) < 30 or len(paras[-1]) < 30):
                paras[-1] = _norm_line(paras[-1] + " " + line)
            else:
                paras.append(line)
        sec["paragraphs"] = []
        for pi, p in enumerate(paras, start=1):
            sents = [s.strip() for s in SENT_SPLIT.split(p) if len(s.strip()) > 8]
            sec["paragraphs"].append({"no": pi, "text": p, "sentences": sents})
        sec.pop("lines", None)
    return [s for s in sections if s["paragraphs"]]


def find_figures(text: str) -> list[dict]:
    """收集正文里对图/表的引用，去重并按出现顺序给出 locator。"""
    out, seen = [], set()
    for m in FIG_REF.finditer(text):
        raw = _norm_line(m.group(1))
        key = re.sub(r"[\s\.]", "", raw).lower()
        if key in seen:
            continue
        seen.add(key)
        start = max(0, m.start() - 60)
        out.append({"ref": raw, "context": _norm_line(text[start:m.end() + 60])})
    return out


def extract_pdf_images(path: str, out_dir: str, min_px: int = 240) -> list[dict]:
    """从 PDF 抽内嵌位图，按面积过滤掉图标/装饰线。"""
    if not path.lower().endswith(".pdf"):
        return []
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:
        try:
            import fitz  # type: ignore
        except Exception:
            return []
    os.makedirs(out_dir, exist_ok=True)
    saved = []
    doc = fitz.open(path)
    for pno in range(doc.page_count):
        for img in doc.get_page_images(pno, full=True):
            xref = img[0]
            try:
                pix = fitz.Pixmap(doc, xref)
                if pix.width < min_px or pix.height < min_px:
                    continue
                if pix.n - pix.alpha >= 4:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                name = "p%d_x%d.png" % (pno + 1, xref)
                dst = os.path.join(out_dir, name)
                pix.save(dst)
                saved.append({"file": name, "page": pno + 1, "w": pix.width, "h": pix.height})
                pix = None
            except Exception:
                continue
    doc.close()
    return saved


def pick(sections: list[dict], key: str) -> list[dict]:
    return [s for s in sections if s["key"] == key]


def first_sentences(sec: dict, limit: int = 6) -> list[dict]:
    out = []
    for para in sec["paragraphs"]:
        for si, sent in enumerate(para["sentences"], start=1):
            out.append({"text": sent, "locator": "§%s ¶%d S%d" % (sec["title"], para["no"], si),
                        "numbers": NUMERIC.findall(sent)})
            if len(out) >= limit:
                return out
    return out


def surface_facts(sections: list[dict]) -> dict:
    """把有数值的句子收集成事实池，页面上只能用这里出现过的数字。"""
    facts = []
    for sec in sections:
        for para in sec["paragraphs"]:
            for si, sent in enumerate(para["sentences"], start=1):
                nums = NUMERIC.findall(sent)
                if nums:
                    facts.append({"text": sent, "numbers": nums,
                                  "locator": "§%s ¶%d S%d" % (sec["title"], para["no"], si)})
    return {"facts": facts}


def parse(path: str, work_dir: str) -> dict:
    text, meta = read_text(path)
    sections = split_sections(text)
    figs = find_figures(text)
    images = extract_pdf_images(path, os.path.join(work_dir, "assets"))
    return {
        "meta": meta,
        "sections": [{"key": s["key"], "title": s["title"],
                      "paragraphs": s["paragraphs"]} for s in sections],
        "figure_refs": figs,
        "images": images,
        "facts": surface_facts(sections)["facts"],
        "abstract_sentences": first_sentences(pick(sections, "abstract")[0], 8) if pick(sections, "abstract") else [],
    }


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("usage: paper.py <paper.txt|paper.pdf> <work_dir>", file=sys.stderr)
        return 2
    data = parse(argv[1], argv[2])
    print(json.dumps({
        "sections": [{"key": s["key"], "title": s["title"], "paras": len(s["paragraphs"])}
                     for s in data["sections"]],
        "figure_refs": len(data["figure_refs"]),
        "images": len(data["images"]),
        "facts": len(data["facts"]),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
