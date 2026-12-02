#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""共享底座：材料发现、多格式抽取、事实抽取、任务解析、result.json 契约写入。

只用标准库。外部工具（pdftotext / tesseract / 渲染器）只在探测到存在时调用，
调用失败一律降级并记入 warnings，绝不抛出到顶层。
"""

import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

TEXT_EXT = {".md", ".markdown", ".txt", ".tex", ".bib", ".rst", ".yaml", ".yml",
            ".json", ".jsonl", ".csv", ".tsv", ".html", ".htm", ".xml", ".srt", ".log"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".svg"}

UNITS = ("wt%", "vol%", "at%", "mol%", "g/mol", "kcal/mol", "kJ/mol", "kg/m3", "g/cm3",
         "ppm", "ppb", "ppt", "MPa", "kPa", "GPa", "Pa", "mbar", "bar", "atm", "Torr",
         "mL", "ml", "µL", "μL", "uL", "nL", "L", "dL", "nm", "µm", "μm", "um", "mm", "cm",
         "km", "kg", "mg", "µg", "μg", "ug", "ng", "pg", "mol", "mmol", "µmol", "μmol",
         "nmol", "M", "mM", "µM", "μM", "nM", "pM", "min", "hr", "h", "ms", "ns", "µs",
         "μs", "yr", "Ma", "Ga", "ka", "eV", "meV", "keV", "MeV", "GeV", "Hz", "kHz",
         "MHz", "GHz", "THz", "mV", "µV", "μV", "kV", "V", "mA", "µA", "μA", "A", "Ω",
         "ohm", "kΩ", "mW", "kW", "W", "kJ", "MJ", "J", "cal", "kcal", "dB", "rpm",
         "kDa", "Da", "bp", "kb", "nt", "°C", "℃", "K", "s", "g", "m", "%", "‰", "×", "AU")

NUMBER_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?:\s*[±]\s*\d+(?:\.\d+)?)?")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
CITE_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]")
CITE_AUTHOR_RE = re.compile(r"([A-Z][A-Za-z\-']+(?:\s+et\s+al\.?)?(?:\s*(?:&|and)\s*[A-Z][A-Za-z\-']+)?)[,\s]*\(?((?:19|20)\d{2})[a-z]?\)?")
CITE_CN_RE = re.compile(r"([\u4e00-\u9fa5]{2,4})(?:等)?[，,]\s*((?:19|20)\d{2})")
FIG_RE = re.compile(r"(?:图|Figure|Fig\.?)\s*([0-9]{1,2}(?:\.[0-9]{1,2})?[a-zA-Z]?)")
TAB_RE = re.compile(r"(?:表|Table|Tab\.?)\s*([0-9]{1,2}(?:\.[0-9]{1,2})?[a-zA-Z]?)")
EQ_RE = re.compile(r"(?:式|Eq\.?|Equation)\s*\(?([0-9]{1,2})\)?")
P_RE = re.compile(r"\bp\s*([<>=≤≥])\s*(0?\.\d+|\d)", re.I)
N_RE = re.compile(r"\bn\s*=\s*(\d+)", re.I)

STOP = set("""的 了 和 与 及 或 在 是 为 对 从 到 由 以 于 中 上 下 内 外 时 后 前 有 无 不 也
这 那 其 该 各 每 一个 一种 进行 具有 通过 基于 以及 可以 能够 表明 显示 结果 研究 方法 分析
the a an of and or to in on for with by is are was were be been this that these those we our
from as at it its can could may might show shown results study method data figure table""".split())


# ---------------------------------------------------------------- 基础 IO

def ensure_dir(p):
    if p and not os.path.isdir(p):
        os.makedirs(p, exist_ok=True)
    return p


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return json.loads(f.read())
        except Exception:
            return default


def write_text(path, text):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    return path


def write_json(path, obj, indent=2):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)
        f.write("\n")
    return path


def write_csv(path, header, rows):
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(["" if c is None else c for c in r])
    return path


def norm_ws(s):
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def clip_sentence(s, n):
    """按句界截断：宁可少写一句，也不把数字截成半截。

    但学术结论常常"一句到底"——"因此，……，……，为……提供了依据。"
    按句界一个都装不下时，旧版退到"第一个逗号前"，于是整句被截成"因此"两个字。
    现在退两档：先按句累加，装不下再按逗号累加，都不行才硬截并加省略号。
    """
    s = norm_ws(s or "")
    # 西文字符只占半个字宽，同样的"字数预算"套在西文上会砍掉一半内容
    # （"…at a lower injection…" 明明一整行放得下）。按语言折算预算。
    if _latin_heavy(s):
        n = int(n * 1.9)
    if len(s) <= n:
        return s
    out = ""
    for part in sentence_split(s):
        if len(out) + len(part) + 1 > n:
            break
        out += ("" if not out else " ") + part
    if len(out) < max(8, n // 3):
        out = ""
        for part in re.split(r"[，,；;]", s):
            if out and len(out) + len(part) + 1 > n:
                break
            out = (out + "，" + part) if out else part
            if len(out) >= n - 4:
                break
    if out:
        if len(out) >= len(s):
            return out
        return _hard_cut(out.rstrip("，,；;、 "), n)
    return _hard_cut(s, n)


def _latin_heavy(s):
    body = [c for c in s if not c.isspace()]
    if not body:
        return False
    lat = sum(1 for c in body if c.isascii() and c.isalpha())
    return lat > 0.5 * len(body)


def _hard_cut(s, n):
    """硬截兜底：中文按字切，西文退到词尾。

    按字符直接切会切出 "injection pressu…"，读者第一眼就判"排版没做"。
    """
    head = s[: max(1, n - 1)]
    if head[-1:].isascii() and head[-1:].isalnum():
        j = head.rfind(" ")
        if j >= max(3, len(head) - 15):
            head = head[:j]
    return head.rstrip(" ,;:，、。.") + "…"


def clip(s, n):
    s = norm_ws(s or "")
    return s if len(s) <= n else _hard_cut(s, n)


def run_cmd(cmd, timeout=60, stdin_bytes=None):
    """返回 (rc, stdout_text)。命令不存在/超时返回 (None, '')。"""
    if not cmd:
        return None, ""
    exe = shutil.which(cmd[0])
    if not exe:
        return None, ""
    try:
        p = subprocess.run(cmd, input=stdin_bytes, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except Exception:
        return None, ""


# ---------------------------------------------------------------- 材料发现

def discover(input_dir, work_dir=None):
    """返回 {case, task_text, materials:[{path,rel,...}], notes:[]}"""
    notes = []
    case = None
    for cand in ("case.json", "input.json", "meta.json"):
        p = os.path.join(input_dir, cand)
        if os.path.isfile(p):
            case = read_json(p)
            if case is not None:
                notes.append(f"case 元数据取自 {cand}")
                break
    if case is None:
        for root, _d, files in os.walk(input_dir):
            for fn in files:
                if fn.endswith(".json") and "output" not in root.replace("\\", "/"):
                    c = read_json(os.path.join(root, fn))
                    if isinstance(c, dict) and ("output_contract" in c or "case_id" in c):
                        case = c
                        notes.append(f"case 元数据回退到 {fn}")
                        break
            if case:
                break
    if not isinstance(case, dict):
        case = {}
        notes.append("未找到 case.json，按目录内材料继续，case_id 记 unknown")

    task_text = ""
    for cand in ("task.md", "TASK.md", "task.txt", "instructions.md"):
        p = os.path.join(input_dir, cand)
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                task_text = f.read()
            notes.append(f"任务说明取自 {cand}")
            break
    if not task_text:
        for k in ("task", "instruction", "prompt", "question"):
            if isinstance(case.get(k), str) and len(case[k]) > 20:
                task_text = case[k]
                notes.append(f"任务说明回退到 case.json 的 {k} 字段")
                break

    skip = {"case.json", "input.json", "meta.json", "task.md", "TASK.md",
            "task.txt", "instructions.md"}
    mats = []
    for root, dirs, files in os.walk(input_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "output")]
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, input_dir).replace("\\", "/")
            if rel in skip or fn.startswith("."):
                continue
            if work_dir and os.path.abspath(full).startswith(os.path.abspath(work_dir)):
                continue
            mats.append(full)
    return {"case": case, "task_text": task_text, "materials": mats, "notes": notes}


# ---------------------------------------------------------------- 抽取

def _pdf_text_stdlib(path):
    """纯标准库 PDF 文本提取：解 FlateDecode 内容流，抓 Tj/TJ 字符串。"""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except Exception:
        return ""
    import zlib
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        chunk = m.group(1)
        try:
            data = zlib.decompress(chunk)
        except Exception:
            data = chunk
        if b"Tj" not in data and b"TJ" not in data:
            continue
        for tm in re.finditer(rb"\((?:\\.|[^\\()])*\)", data):
            s = tm.group(0)[1:-1]
            s = re.sub(rb"\\([()\\])", rb"\1", s)
            s = s.replace(b"\\n", b" ").replace(b"\\r", b" ")
            try:
                out.append(s.decode("utf-8", "replace"))
            except Exception:
                pass
        # 十六进制串（CID 字体）
        for tm in re.finditer(rb"<([0-9A-Fa-f\s]{4,})>", data):
            hexs = re.sub(rb"\s", b"", tm.group(1))
            if len(hexs) % 4 == 0:
                try:
                    bs = bytes.fromhex(hexs.decode())
                    out.append(bs.decode("utf-16-be", "replace"))
                except Exception:
                    pass
    txt = " ".join(out)
    txt = re.sub(r"[ \t]{2,}", " ", txt)
    return txt.strip()


def extract_pdf(path):
    warn = []
    rc, txt = run_cmd(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"], timeout=90)
    if rc == 0 and txt and len(txt.strip()) > 40:
        return txt, "pdftotext", warn
    try:
        import pypdf
        r = pypdf.PdfReader(path)
        txt = "\n\f\n".join((pg.extract_text() or "") for pg in r.pages)
        if len(txt.strip()) > 40:
            return txt, "pypdf", warn
    except Exception as e:
        warn.append(f"pypdf 不可用或失败: {type(e).__name__}")
    try:
        import fitz
        doc = fitz.open(path)
        txt = "\n\f\n".join(pg.get_text("text") for pg in doc)
        if len(txt.strip()) > 40:
            return txt, "pymupdf", warn
    except Exception as e:
        warn.append(f"pymupdf 不可用或失败: {type(e).__name__}")
    txt = _pdf_text_stdlib(path)
    if len(txt.strip()) > 40:
        warn.append("使用标准库兜底解析（字形可能不完整）")
        return txt, "stdlib-zlib", warn
    warn.append("PDF 无可用文字层（可能为扫描件），需 OCR")
    return "", "none", warn


def extract_docx(path):
    blocks = []
    try:
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n == "word/document.xml"]
            if not names:
                return "", []
            root = ET.fromstring(z.read("word/document.xml"))
    except Exception:
        return "", []
    body = root.find(W + "body")
    if body is None:
        return "", []
    for child in body:
        tag = child.tag
        if tag == W + "p":
            txt = "".join(t.text or "" for t in child.iter(W + "t"))
            style = ""
            ppr = child.find(W + "pPr")
            if ppr is not None:
                st = ppr.find(W + "pStyle")
                if st is not None:
                    style = st.get(W + "val") or ""
            if txt.strip():
                blocks.append({"kind": "para", "style": style, "text": norm_ws(txt)})
        elif tag == W + "tbl":
            rows = []
            for tr in child.findall(W + "tr"):
                cells = []
                for tc in tr.findall(W + "tc"):
                    cells.append(norm_ws("".join(t.text or "" for t in tc.iter(W + "t"))))
                if any(cells):
                    rows.append(cells)
            if rows:
                blocks.append({"kind": "table", "style": "table", "text": "", "rows": rows})
    text = "\n".join((b.get("text") or " | ".join(" ; ".join(r) for r in b.get("rows", [])))
                     for b in blocks)
    return text, blocks


def extract_xlsx(path):
    blocks = []
    try:
        with zipfile.ZipFile(path) as z:
            shared = []
            if "xl/sharedStrings.xml" in z.namelist():
                sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in sroot.findall(S + "si"):
                    shared.append("".join(t.text or "" for t in si.iter(S + "t")))
            sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
            for idx, sh in enumerate(sheets, 1):
                root = ET.fromstring(z.read(sh))
                rows = []
                for row in root.iter(S + "row"):
                    vals = []
                    for c in row.findall(S + "c"):
                        t = c.get("t")
                        v = c.find(S + "v")
                        isn = c.find(S + "is")
                        if t == "s" and v is not None:
                            try:
                                vals.append(shared[int(v.text)])
                            except Exception:
                                vals.append("")
                        elif t == "inlineStr" and isn is not None:
                            vals.append("".join(x.text or "" for x in isn.iter(S + "t")))
                        else:
                            vals.append((v.text if v is not None else "") or "")
                    vals = [norm_ws(x) for x in vals]
                    while vals and vals[-1] == "":
                        vals.pop()
                    if any(vals):
                        rows.append(vals)
                if rows:
                    blocks.append({"kind": "sheet", "style": f"sheet{idx}", "rows": rows,
                                   "text": f"[sheet{idx}]"})
    except Exception:
        return "", []
    text = "\n".join("[%s] " % b["style"] + "\n".join(" | ".join(r) for r in b["rows"])
                     for b in blocks)
    return text, blocks


def extract_pptx(path):
    blocks = []
    try:
        with zipfile.ZipFile(path) as z:
            slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                            key=lambda s: int(re.findall(r"\d+", s)[-1]))
            for i, sl in enumerate(slides, 1):
                root = ET.fromstring(z.read(sl))
                texts = [norm_ws(t.text or "") for t in root.iter(A + "t")]
                texts = [t for t in texts if t]
                if texts:
                    blocks.append({"kind": "slide", "style": f"slide{i}", "text": " / ".join(texts)})
    except Exception:
        return "", []
    return "\n".join("[slide] " + b["text"] for b in blocks), blocks


def extract_csv(path):
    for enc in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                sample = f.read(8192)
                f.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
                except Exception:
                    dialect = csv.excel
                rows = [r for r in csv.reader(f, dialect) if any(x.strip() for x in r)]
            if rows:
                return rows, enc
        except Exception:
            continue
    return [], None


def image_meta(path):
    meta = {}
    try:
        with open(path, "rb") as f:
            head = f.read(64)
            f.seek(0)
            data = f.read()
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            import struct
            w, h = struct.unpack(">II", data[16:24])
            meta = {"format": "png", "width": w, "height": h}
        elif head[:2] == b"\xff\xd8":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                m = data[i + 1]
                if m in (0xC0, 0xC1, 0xC2, 0xC3):
                    import struct
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    meta = {"format": "jpeg", "width": w, "height": h}
                    break
                if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7:
                    i += 2
                    continue
                import struct
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + seg
        elif head[:6] in (b"GIF87a", b"GIF89a"):
            import struct
            w, h = struct.unpack("<HH", data[6:10])
            meta = {"format": "gif", "width": w, "height": h}
        elif head[:2] == b"BM":
            import struct
            w, h = struct.unpack("<ii", data[18:26])
            meta = {"format": "bmp", "width": w, "height": abs(h)}
    except Exception:
        pass
    meta["file_kb"] = round(os.path.getsize(path) / 1024.0, 1)
    return meta


def extract_image(path):
    """图像：返回 (text, blocks, meta, warnings)。有 tesseract 时附 OCR 文本。"""
    meta = image_meta(path)
    warn = []
    txt = ""
    rc, out = run_cmd(["tesseract", path, "stdout", "-l", "chi_sim+eng"], timeout=90)
    if rc == 0 and out.strip():
        txt = out.strip()
        meta["ocr"] = "tesseract"
    else:
        meta["ocr"] = "unavailable"
        warn.append("OCR 不可用；图像仅登记尺寸与文件名，数值不得凭空补写")
    return txt, [], meta, warn


def extract_doc(path):
    rel = os.path.basename(path)
    ext = os.path.splitext(path)[1].lower()
    d = {"path": path, "rel": rel, "name": os.path.splitext(rel)[0], "ext": ext,
         "bytes": os.path.getsize(path), "sha256": sha256_file(path)[:16],
         "text": "", "blocks": [], "meta": {}, "status": "ok", "extractor": "none",
         "warnings": []}
    try:
        if ext == ".pdf":
            d["kind"] = "pdf"
            d["text"], d["extractor"], w = extract_pdf(path)
            d["warnings"] += w
            d["status"] = "ok" if d["text"].strip() else "no_text_layer"
        elif ext == ".docx":
            d["kind"] = "docx"
            d["text"], d["blocks"] = extract_docx(path)
            d["extractor"] = "ooxml"
        elif ext == ".xlsx":
            d["kind"] = "xlsx"
            d["text"], d["blocks"] = extract_xlsx(path)
            d["extractor"] = "ooxml"
        elif ext == ".pptx":
            d["kind"] = "pptx"
            d["text"], d["blocks"] = extract_pptx(path)
            d["extractor"] = "ooxml"
        elif ext in (".csv", ".tsv"):
            d["kind"] = "table"
            rows, enc = extract_csv(path)
            d["blocks"] = [{"kind": "table", "style": "csv", "rows": rows, "text": ""}] if rows else []
            d["text"] = "\n".join(" | ".join(r) for r in rows)
            d["extractor"] = f"csv({enc})" if enc else "csv"
            if not rows:
                d["status"] = "empty"
        elif ext in (".json", ".jsonl"):
            d["kind"] = "json"
            obj = read_json(path)
            d["text"] = json.dumps(obj, ensure_ascii=False, indent=2) if obj is not None else ""
            d["extractor"] = "json"
        elif ext in (".html", ".htm"):
            d["kind"] = "html"
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                raw = f.read()
            raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
            raw = re.sub(r"(?s)<[^>]+>", " ", raw)
            import html as _h
            d["text"] = norm_ws(_h.unescape(raw))
            d["extractor"] = "html-strip"
        elif ext in IMG_EXT:
            d["kind"] = "image"
            d["text"], d["blocks"], meta, w = extract_image(path)
            d["meta"] = meta
            d["warnings"] += w
            d["extractor"] = "image-meta+ocr"
        elif ext in TEXT_EXT or ext == "":
            d["kind"] = "text"
            for enc in ("utf-8-sig", "gb18030", "latin-1"):
                try:
                    with open(path, "r", encoding=enc) as f:
                        d["text"] = f.read()
                    d["extractor"] = f"text({enc})"
                    break
                except Exception:
                    continue
        else:
            d["kind"] = "binary"
            d["status"] = "unsupported"
            d["warnings"].append(f"未支持的格式 {ext}，仅登记元数据")
    except Exception as e:
        d["status"] = "error"
        d["warnings"].append(f"抽取异常 {type(e).__name__}: {e}")
    d["chars"] = len(d["text"] or "")
    return d


# ---------------------------------------------------------------- 分块与定位

def build_blocks(docs):
    """为每份材料生成可定位的最小证据单元。locator = 文件#Lnn 或 文件#pnn/bnn"""
    out = []
    for d in docs:
        if d["blocks"]:
            for i, b in enumerate(d["blocks"], 1):
                if b.get("kind") == "table" or b.get("rows"):
                    rows = b.get("rows") or []
                    for j, r in enumerate(rows, 1):
                        out.append({"bid": f"{d['sha256'][:6]}-T{i}-R{j}", "doc": d["rel"],
                                    "kind": "table_row", "text": " | ".join(r),
                                    "locator": f"{d['rel']}#T{i}R{j}", "doc_index": d["rel"]})
                else:
                    out.append({"bid": f"{d['sha256'][:6]}-B{i}", "doc": d["rel"],
                                "kind": b.get("kind", "para"), "text": b.get("text", ""),
                                "locator": f"{d['rel']}#B{i}", "doc_index": d["rel"]})
        else:
            pages = (d["text"] or "").split("\f")
            if len(pages) > 1:
                for pi, pg in enumerate(pages, 1):
                    for li, line in enumerate([x for x in pg.split("\n") if x.strip()], 1):
                        out.append({"bid": f"{d['sha256'][:6]}-P{pi}L{li}", "doc": d["rel"],
                                    "kind": "line", "text": norm_ws(line),
                                    "locator": f"{d['rel']}#p{pi}/L{li}", "doc_index": d["rel"]})
            else:
                for li, line in enumerate([x for x in (d["text"] or "").split("\n") if x.strip()], 1):
                    out.append({"bid": f"{d['sha256'][:6]}-L{li}", "doc": d["rel"],
                                "kind": "line", "text": norm_ws(line),
                                "locator": f"{d['rel']}#L{li}", "doc_index": d["rel"]})
    return out


# ---------------------------------------------------------------- 事实抽取

def find_numbers(text):
    """返回 [(value_str, unit, raw, start, end)]"""
    hits = []
    for m in re.finditer(r"[±]?\s*-?\d+(?:\.\d+)?(?:\s*[±]\s*\d+(?:\.\d+)?)?", text):
        raw = m.group(0)
        if not re.search(r"\d", raw):
            continue
        tail = text[m.end():m.end() + 12]
        unit = ""
        for u in sorted(UNITS, key=len, reverse=True):
            if tail.lstrip().startswith(u):
                nxt = tail.lstrip()[len(u):len(u) + 1]
                if u in ("M", "A", "K", "W", "V", "J", "g", "m", "s", "h", "L") and nxt and (
                        nxt.isalnum() or nxt in "_"):
                    continue
                unit = u
                break
        hits.append((raw.replace(" ", ""), unit, raw, m.start(), m.end()))
    return hits


def facts_from_blocks(blocks, limit=4000):
    facts = []
    seen = set()
    for b in blocks:
        t = b["text"]
        if not t:
            continue
        for val, unit, raw, s, e in find_numbers(t):
            try:
                fv = float(val.split("±")[0])
            except Exception:
                continue
            if abs(fv) < 1e-12 and unit == "":
                continue
            key = (val, unit, b["locator"])
            if key in seen:
                continue
            seen.add(key)
            facts.append({"value": val, "unit": unit, "num": fv,
                          "context": clip(t[max(0, s - 60):e + 60], 160),
                          "source": b["doc"], "locator": b["locator"], "bid": b["bid"]})
            if len(facts) >= limit:
                return facts
    for i, f in enumerate(facts, 1):
        f["fact_id"] = f"F{i:03d}"
    return facts


def special_facts(text_index):
    """DOI / 引用 / 图表 / 公式 / p 值 / n= 的登记表（text_index: [(locator,text)]）"""
    out = {"doi": [], "cite": [], "fig": [], "tab": [], "eq": [], "p": [], "n": []}
    for loc, t in text_index:
        for m in DOI_RE.finditer(t):
            out["doi"].append({"value": m.group(1), "locator": loc})
        for m in CITE_BRACKET_RE.finditer(t):
            out["cite"].append({"style": "numeric", "value": m.group(0), "locator": loc})
        for m in CITE_AUTHOR_RE.finditer(t):
            out["cite"].append({"style": "author-year", "value": f"{m.group(1)} {m.group(2)}",
                                "locator": loc})
        for m in FIG_RE.finditer(t):
            out["fig"].append({"value": m.group(1), "locator": loc})
        for m in TAB_RE.finditer(t):
            out["tab"].append({"value": m.group(1), "locator": loc})
        for m in EQ_RE.finditer(t):
            out["eq"].append({"value": m.group(1), "locator": loc})
        for m in P_RE.finditer(t):
            out["p"].append({"value": f"p{m.group(1)}{m.group(2)}", "locator": loc})
        for m in N_RE.finditer(t):
            out["n"].append({"value": m.group(1), "locator": loc})
    for k in out:
        uniq, seen = [], set()
        for it in out[k]:
            kk = (it["value"], it["locator"])
            if kk in seen:
                continue
            seen.add(kk)
            uniq.append(it)
        out[k] = uniq
    return out


def uniq_list(xs):
    seen, out = set(), []
    for x in xs:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


# ---------------------------------------------------------------- 任务解析

SECTION_VOCAB = ["摘要", "关键词", "引言", "前言", "相关工作", "方法", "材料与方法", "实验",
                 "结果", "讨论", "结果与讨论", "结论", "参考文献", "致谢", "附录",
                 "研究背景", "研究目标", "研究内容", "技术路线", "可行性", "创新点",
                 "预期成果", "进度安排", "风险", "预算", "数据可得性", "利益冲突",
                 "Abstract", "Introduction", "Methods", "Results", "Discussion",
                 "Conclusion", "References"]


def parse_task(text):
    t = text or ""
    req = {"word_range": None, "min_words": None, "sections": [], "lang": None,
           "citation_style": None, "deliverables": [], "audience": None,
           "raw_len": len(t)}
    m = re.search(r"(\d{2,5})\s*[-–—~至到]\s*(\d{2,5})\s*(?:字|words?)", t)
    if m:
        req["word_range"] = [int(m.group(1)), int(m.group(2))]
    m = re.search(r"(?:不少于|至少|不低于)\s*(\d{2,5})\s*(?:字|words?)", t)
    if m:
        req["min_words"] = int(m.group(1))
    m = re.search(r"(?:不超过|不多于|少于)\s*(\d{2,5})\s*(?:字|words?)", t)
    if m:
        req["max_words"] = int(m.group(1))
    for s in SECTION_VOCAB:
        if s in t:
            req["sections"].append(s)
    req["sections"] = uniq_list(req["sections"])
    if re.search(r"(英文|English|英译|中译英)", t) and re.search(r"(中文|汉语|中译|英译中)", t):
        req["lang"] = "zh-en"
    elif re.search(r"(英文|English|英译|中译英)", t):
        req["lang"] = "en"
    elif re.search(r"(中文|汉语|简体)", t):
        req["lang"] = "zh"
    for st in ("GB/T 7714", "GB7714", "APA", "MLA", "IEEE", "Vancouver", "Chicago", "ACS", "Nature"):
        if st.lower() in t.lower():
            req["citation_style"] = st
            break
    for key, name in ((r"双语对照|bilingual", "bilingual"), (r"纯译文|只交译文|only translation", "translation_only"),
                      (r"修订标记|track(?:ed)? changes|带修订", "tracked_changes"),
                      (r"导图|mind ?map", "mindmap"), (r"表格|csv", "table"),
                      (r"图注|caption", "caption")):
        if re.search(key, t, re.I):
            req["deliverables"].append(name)
    m = re.search(r"(?:面向|针对|读者|受众)[:：]?\s*(?:为|是)?\s*([^\n。；，]{2,30})", t)
    if m:
        req["audience"] = m.group(1).strip(" ，,。")
    return req


# ---------------------------------------------------------------- result.json

STATUS = ("success", "partial", "cannot_determine", "rejected")


def contract_keys(case):
    c = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(c, dict):
        return list(c.keys())
    if isinstance(c, list):
        keys = []
        for it in c:
            if isinstance(it, str):
                keys.append(it)
            elif isinstance(it, dict):
                keys.append(it.get("name") or it.get("key") or it.get("path") or "")
        return [k for k in keys if k]
    return []


def write_result(out_dir, case, artifacts, status="partial", uncertainties=None,
                 mapping=None, extra=None):
    """artifacts: [{path, bytes, sha256, kind}]（path 相对 out_dir）。"""
    case_id = None
    if isinstance(case, dict):
        case_id = case.get("case_id") or case.get("id") or case.get("caseId")
    keys = contract_keys(case)
    mapping = mapping or {}
    res = {}
    if isinstance(case, dict):
        for k, v in case.get("output_contract", {}).items() if isinstance(case.get("output_contract"), dict) else []:
            if v not in (None, "", [], {}):
                res.setdefault("_contract_hints", {})[k] = v
    res["case_id"] = case_id if case_id else "unknown"
    res["status"] = status if status in STATUS else "partial"
    for k in keys:
        target = mapping.get(k)
        if target is None and os.path.basename(k) == "result.json":
            target = "result.json"
        if target is None:
            base = os.path.basename(k)
            for a in artifacts:
                if os.path.basename(a["path"]) == base:
                    target = a["path"]
                    break
        res[k] = target
    res["output_contract_keys"] = keys
    res["artifacts"] = [{"path": a["path"], "bytes": a["bytes"], "sha256": a["sha256"],
                         "kind": a.get("kind", "file")} for a in artifacts]
    res["artifact_count"] = len(artifacts)
    res["uncertainties"] = uncertainties or []
    if extra:
        for k, v in extra.items():
            if k not in res:
                res[k] = v
    res.setdefault("generated_at_utc", _utcnow())
    write_json(os.path.join(out_dir, "result.json"), res)
    return res


def _utcnow():
    import datetime
    return datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def collect_artifacts(out_dir, exclude=("result.json",)):
    arts = []
    for root, _d, files in os.walk(out_dir):
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, out_dir).replace("\\", "/")
            if rel in exclude:
                continue
            ext = os.path.splitext(fn)[1].lower()
            kind = ("text" if ext in TEXT_EXT else "image" if ext in IMG_EXT
                    else "office" if ext in (".docx", ".xlsx", ".pptx") else "binary")
            arts.append({"path": rel, "bytes": os.path.getsize(full),
                         "sha256": sha256_file(full), "kind": kind})
    return arts


# ---------------------------------------------------------------- 元数据落盘

def write_material_index(out_dir, docs):
    rows = []
    for d in docs:
        rows.append([d["rel"], d["kind"], d["bytes"], d["sha256"], d["chars"],
                     d["extractor"], d["status"], "; ".join(d["warnings"])[:200]])
    return write_csv(os.path.join(out_dir, "material_index.csv"),
                     ["file", "kind", "bytes", "sha256_16", "chars", "extractor", "status", "warnings"],
                     rows)


def write_facts(out_dir, facts, name="facts.csv"):
    rows = [[f["fact_id"], f["value"], f["unit"], f["locator"], f["context"]] for f in facts]
    return write_csv(os.path.join(out_dir, name),
                     ["fact_id", "value", "unit", "locator", "context"], rows)


def doc_health(docs):
    bad = [d for d in docs if d["status"] in ("no_text_layer", "error", "unsupported", "empty")]
    ok = [d for d in docs if d["chars"] > 50 or (d["kind"] == "image" and d.get("meta"))]
    return {"total": len(docs), "usable": len(ok), "problem": len(bad),
            "problem_files": [d["rel"] for d in bad]}


def status_from_health(health, need=1):
    if health["usable"] < need:
        return "cannot_determine"
    return None


# ---------------------------------------------------------------- 通用文本工具

def sentence_split(text):
    """按句末标点切句；A. B 与 0.5 之类不误切（小数点后无空白不切）。"""
    text = text or ""
    parts = re.split(r"(?<=[。！？])|(?<=[.!?;])(?=\s)|(?<=[；;])\s+", text)
    return [p.strip() for p in parts if p and p.strip()]


BAD_EDGE = set("的了在为与和及或等中对此该其各本被把将从对而但其也就都很更最又还且则如若因故")


def cn_ngrams(text, nmin=2, nmax=6):
    counts = {}
    for run in re.findall(r"[\u4e00-\u9fa5]+", text or ""):
        L = len(run)
        for n in range(nmin, min(nmax, L) + 1):
            for i in range(L - n + 1):
                g = run[i:i + n]
                if g[0] in BAD_EDGE or g[-1] in BAD_EDGE:
                    continue
                counts[g] = counts.get(g, 0) + 1
    return counts


def keyword_scores(text, top=20, min_freq_cn=2, min_freq_en=3):
    """中文用 n-gram 词频 + 子串抑制；英文要求多次出现且不是单位/列名。"""
    text = text or ""
    small = len(text) < 1500
    need = 1 if small else min_freq_cn
    counts = cn_ngrams(text)
    cands = [(g, c) for g, c in counts.items() if c >= need and len(g) >= 2]
    # 长词优先、同频取长；已被选中长词包含的短词丢弃
    cands.sort(key=lambda kv: (-len(kv[0]) * kv[1], -len(kv[0]), kv[0]))
    picked = []
    for g, c in cands:
        if any(g in p and counts.get(p, 0) >= c for p, _ in picked):
            continue
        picked.append((g, c))
        if len(picked) >= top:
            break
    # 纯靠词频时长度惩罚，避免整句被选中
    picked.sort(key=lambda kv: (-(kv[1] * min(len(kv[0]), 6)), kv[0]))
    cn = picked[:top]
    en_counts = {}
    for w in re.findall(r"[A-Za-z][A-Za-z\-]{3,}", text):
        lw = w.lower()
        if lw in STOP or lw in {u.lower() for u in UNITS}:
            continue
        if re.search(r"(before|after|_|/|%)", lw):
            continue
        en_counts[lw] = en_counts.get(lw, 0) + 1
    en = [(w, c) for w, c in en_counts.items() if c >= (2 if small else min_freq_en)]
    en.sort(key=lambda kv: (-kv[1], kv[0]))
    return [w for w, _ in cn] + [w for w, _ in en[: max(0, top // 3)]]


def guess_title(docs, task_text):
    # 1) 材料里的 Markdown 一级标题
    for d in docs:
        if d["kind"] in ("text", "docx") and d.get("text"):
            for line in d["text"].split("\n")[:12]:
                m = re.match(r"^#{1,2}\s+(.{4,60})$", line.strip())
                if m:
                    return m.group(1).strip()
    # 2) docx 首个短段落
    for d in docs:
        if d["kind"] == "docx" and d["blocks"]:
            for b in d["blocks"][:3]:
                if b.get("kind") == "para" and 6 <= len(b.get("text", "")) <= 80:
                    return b["text"]
    for line in (task_text or "").split("\n"):
        line = norm_ws(line)
        if 6 <= len(line) <= 60 and not line.startswith(("#", "-", "|", ">")):
            return line
    return "未命名研究材料整理"


def main_args(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--quiet", action="store_true")
    return ap.parse_args(argv)


# ---------------------------------------------------------------- 启动与收尾

def bootstrap(args, label=""):
    """第 0 步：先落 result.json 骨架，再读材料。返回上下文 ctx。"""
    out_dir = ensure_dir(args.out)
    work_dir = ensure_dir(args.work)
    # 0. 骨架：只读 case.json（极小），先把契约键全部写出来
    case = None
    for cand in ("case.json", "input.json", "meta.json"):
        p = os.path.join(args.input, cand)
        if os.path.isfile(p):
            case = read_json(p)
            break
    case = case if isinstance(case, dict) else {}
    write_result(out_dir, case, [], status="partial",
                 uncertainties=["骨架已落盘；产物生成中，尚未完成验收"])
    ctx = {"args": args, "out": out_dir, "work": work_dir, "case": case, "label": label,
           "unc": [], "t0": _utcnow(), "skeleton_written": True}
    # 1. 材料发现与抽取
    d = discover(args.input, work_dir)
    ctx["case"] = d["case"] if isinstance(d["case"], dict) and d["case"] else case
    ctx["task_text"] = d["task_text"]
    ctx["notes"] = d["notes"]
    ctx["docs"] = [extract_doc(p) for p in d["materials"]]
    ctx["blocks"] = build_blocks(ctx["docs"])
    ctx["facts"] = facts_from_blocks(ctx["blocks"])
    ctx["index"] = [(b["locator"], b["text"]) for b in ctx["blocks"] if b["text"]]
    ctx["special"] = special_facts(ctx["index"])
    ctx["req"] = parse_task(ctx["task_text"])
    ctx["health"] = doc_health(ctx["docs"])
    ctx["text_all"] = "\n".join(x["text"] for x in ctx["docs"] if x["text"])
    write_material_index(out_dir, ctx["docs"])
    if ctx["health"]["problem"]:
        for f in ctx["health"]["problem_files"]:
            ctx["unc"].append(f"材料 {f} 抽取不完整（见 material_index.csv 的 status/warnings）")
    if not ctx["task_text"]:
        ctx["unc"].append("未找到 task.md 或等效任务说明，体裁与字数要求按材料推断")
    if not ctx["docs"]:
        ctx["unc"].append("输入目录未发现任何材料文件")
    return ctx


def note_write(ctx, name, text):
    write_text(os.path.join(ctx["out"], name), text)


def finalize(ctx, mapping=None, status=None, extra=None, min_artifacts=1):
    out_dir = ctx["out"]
    docs = ctx["docs"]
    health = ctx["health"]
    if status is None:
        status = "cannot_determine" if health["usable"] < 1 else "partial"
    arts = collect_artifacts(out_dir)
    missing = []
    for a in arts:
        if a["bytes"] == 0:
            missing.append(a["path"])
    if missing:
        ctx["unc"].append("以下产物为空文件，已从 artifacts 剔除: " + ", ".join(missing))
        arts = [a for a in arts if a["bytes"] > 0]
    if len(arts) < min_artifacts:
        ctx["unc"].append(f"产物数量 {len(arts)} 少于预期 {min_artifacts}")
        if status == "success":
            status = "partial"
    if status == "success" and ctx["unc"]:
        status = "partial"
    res = write_result(out_dir, ctx["case"], arts, status=status,
                       uncertainties=ctx["unc"], mapping=mapping, extra=extra)
    print(json.dumps({"status": res["status"], "artifacts": [a["path"] for a in arts],
                      "contract_keys": contract_keys(ctx["case"]),
                      "uncertainties": len(res["uncertainties"])},
                     ensure_ascii=False))
    return res
