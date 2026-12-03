# -*- coding: utf-8 -*-
"""源材料解析：只抽结构（标题、章节、句子、图注、数值），不改写事实。

输出只做两件事：给页级计划提供可引用的句子与图号，给证据映射提供段落定位。
任何页内主张都必须能指回这里的一个句子或一张图的图注。
"""
import os
import re

SENT_SPLIT = re.compile(r"(?<=[。！？；!?;])|(?<=\.)\s+")
HEAD_NUM = re.compile(r"^\s*(\d+(?:\.\d+){0,2})[\.\s、]+(\S.{1,60})$")
HEAD_CN = re.compile(r"^\s*([一二三四五六七八九十]{1,3})[、\.]\s*(\S.{1,60})$")
HEAD_KNOWN = (
    "abstract", "摘要", "introduction", "引言", "前言", "methods", "method", "方法",
    "experimental", "实验", "results", "结果", "discussion", "讨论", "conclusion",
    "结论", "conclusions", "reference", "参考文献", "acknowledg",
)
FIG_LINE = re.compile(r"^\s*(Fig(?:ure)?\.?\s*\d+[a-z]?|图\s*\d+[a-z]?)\s*[.．:：]?\s*(.+)$", re.I)
NUM_TOKEN = re.compile(r"\d+(?:\.\d+)?\s*(?:%|wt\.?%|nm|μm|um|m²/g|m2/g|h|min|℃|°C|K|MPa|h⁻¹)")


def _pdf_text(path):
    import fitz  # PyMuPDF

    doc = fitz.open(path)
    pages = [p.get_text("text") for p in doc]
    doc.close()
    return "\n".join(pages), len(pages)


def load_text(path):
    low = path.lower()
    if low.endswith(".pdf"):
        text, n = _pdf_text(path)
        return text, {"format": "pdf", "pages": n}
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read(), {"format": "txt", "pages": None}


def sentences(text):
    out = []
    for chunk in SENT_SPLIT.split(text):
        s = (chunk or "").strip()
        s = re.sub(r"\s+", " ", s)
        if len(s) >= 12 and not re.fullmatch(r"[\d\W]+", s):
            out.append(s)
    return out


def parse(path):
    text, meta = load_text(path)
    lines = [l.rstrip() for l in text.splitlines()]
    nonempty = [l.strip() for l in lines if l.strip()]

    title = nonempty[0] if nonempty else "未识别标题"
    if len(title) > 120:
        title = title[:118]

    sections = []
    cur = {"heading": "正文", "start_line": 1, "lines": []}
    fig_caption = []
    for i, raw in enumerate(nonempty, 1):
        low = raw.lower().strip("# ").strip()
        is_head = False
        m = HEAD_NUM.match(raw) or HEAD_CN.match(raw)
        if m:
            is_head = True
        elif low in HEAD_KNOWN or (len(raw) <= 24 and low.rstrip("：:") in HEAD_KNOWN):
            is_head = True
        if is_head and len(raw) <= 80:
            if cur["lines"]:
                sections.append(cur)
            cur = {"heading": raw.strip("# ").strip(), "start_line": i, "lines": []}
            continue
        cur["lines"].append((i, raw))
        fm = FIG_LINE.match(raw)
        if fm:
            fig_caption.append({"label": fm.group(1).strip(), "caption": fm.group(2).strip(), "line": i})
    if cur["lines"]:
        sections.append(cur)

    for sec in sections:
        body = " ".join(t for _, t in sec.pop("lines"))
        sec["text"] = body
        sec["sentences"] = sentences(body)[:14]
        sec["n_numbers"] = len(NUM_TOKEN.findall(body))

    figures = []
    for fc in fig_caption:
        num = re.sub(r"\D", "", fc["label"]) or str(len(figures) + 1)
        figures.append({"id": f"Fig{num}", "label": fc["label"], "caption": fc["caption"], "line": fc["line"]})

    abstract = ""
    for sec in sections:
        if re.search(r"abstract|摘要", sec["heading"], re.I):
            abstract = sec["text"]
            break
    if not abstract and sections:
        abstract = sections[0]["text"]

    return {
        "path": str(path),
        "meta": meta,
        "title": title,
        "abstract": abstract[:1200],
        "sections": [
            {
                "heading": s["heading"],
                "start_line": s["start_line"],
                "sentences": s["sentences"],
                "n_numbers": s["n_numbers"],
                "text": s["text"][:4000],
            }
            for s in sections
        ],
        "figures": figures,
        "numbers": sorted(set(NUM_TOKEN.findall(text)))[:80],
        "n_chars": len(text),
    }


def pick_sentences(section, limit=3, min_len=18, max_len=140):
    """从一节里挑信息量最高的句子：优先含数值、含比较词、长度适中，且不重复。"""
    scored = []
    for idx, s in enumerate(section.get("sentences", [])):
        if not (min_len <= len(s) <= max_len):
            continue
        score = 0
        score += 3 * len(NUM_TOKEN.findall(s))
        if re.search(r"提高|降低|相比|较|优于|达到|提升|减少|increase|decrease|improve|versus|compared", s, re.I):
            score += 2
        score += max(0, 3 - idx)
        scored.append((score, idx, s))
    scored.sort(key=lambda x: (-x[0], x[1]))
    out, seen = [], set()
    for _, _, s in scored:
        key = s[:24]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def extract_figures(pdf_path, outdir, min_px=40000):
    """从源 PDF 抽取嵌入位图，按出现顺序命名为 Fig1.png…，用于"引用文献原图"。

    只取每页面积最大且超过阈值的位图；抽不到就返回空，交给调用方如实报告缺图。
    """
    import fitz

    os.makedirs(outdir, exist_ok=True)
    doc = fitz.open(pdf_path)
    made = []
    for i, page in enumerate(doc, 1):
        best = None
        for img in page.get_images(full=True):
            try:
                pix = fitz.Pixmap(doc, img[0])
                if pix.width * pix.height < min_px:
                    continue
                if pix.n - pix.alpha >= 4:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                area = pix.width * pix.height
                if best is None or area > best[0]:
                    best = (area, pix)
            except Exception:
                continue
        if best:
            p = os.path.join(outdir, f"Fig{len(made) + 1}.png")
            best[1].save(p)
            made.append({"id": f"Fig{len(made) + 1}", "page": i, "path": p, "w": best[1].width, "h": best[1].height})
    doc.close()
    return made


def locate(section, sentence):
    """句子 → 可复核定位串（章节名 + 起始行）。"""
    return f"{section.get('heading', '正文')} / L{section.get('start_line', '?')}"
