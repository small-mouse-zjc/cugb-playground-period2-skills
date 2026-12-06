"""Material indexing and evidence resolution.

Every entity and edge carries ``evidence = {doc, line, quote}``.  This module
turns the raw inputs into an addressable line index (Markdown/TXT/CSV directly,
PDF via pdftotext per page) and checks three things per claim:

  1. the document and line exist;
  2. the quoted fragment actually occurs on that line;
  3. the claim is *about* that line: the entity label/alias, or a relation cue
     word, appears on it.

Check 3 is what separates a real locator from a plausible-looking one; without
it an LLM can cite the right file with the wrong sentence and nothing catches
it.
"""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess

from .textutil import norm

TEXT_EXT = {".md", ".txt", ".markdown", ".rst", ".tsv", ".csv", ".json"}
PDF_EXT = {".pdf"}


class MaterialIndex:
    def __init__(self):
        self.docs = {}        # name -> {"path":..., "pages":[[line,...],...], "kind":...}
        self.notes = []

    # -- construction ------------------------------------------------------
    def add(self, name, path):
        ext = os.path.splitext(path)[1].lower()
        if ext in PDF_EXT:
            if not shutil.which("pdftotext"):
                self.notes.append(f"{name}: 缺少 pdftotext，无法索引 PDF")
                return False
            try:
                out = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
                                     capture_output=True, timeout=180, check=False)
                text = out.stdout.decode("utf-8", "replace")
            except Exception as exc:  # pragma: no cover
                self.notes.append(f"{name}: pdftotext 失败 {exc}")
                return False
            pages = [[ln.rstrip() for ln in pg.split("\n")] for pg in text.split("\f")]
            self.docs[name] = {"path": path, "kind": "pdf", "pages": pages}
            return True
        if ext in TEXT_EXT or ext == "":
            with open(path, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().split("\n")
            self.docs[name] = {"path": path, "kind": "text", "pages": [lines]}
            return True
        self.notes.append(f"{name}: 暂不索引的类型 {ext}（可作为附件列在 sources 中）")
        return False

    # -- lookup ------------------------------------------------------------
    def line(self, doc, lineno, page=None):
        d = self.docs.get(doc)
        if not d:
            return None
        pages = d["pages"]
        idx = 0 if page is None else int(page) - 1
        if idx < 0 or idx >= len(pages):
            return None
        lines = pages[idx]
        if lineno is None or int(lineno) < 1 or int(lineno) > len(lines):
            return None
        return lines[int(lineno) - 1]

    def n_lines(self, doc, page=None):
        d = self.docs.get(doc)
        if not d:
            return 0
        idx = 0 if page is None else int(page) - 1
        return len(d["pages"][idx]) if 0 <= idx < len(d["pages"]) else 0

    def search(self, needle, limit=8):
        n = norm(needle)
        hits = []
        for name, d in self.docs.items():
            for pi, lines in enumerate(d["pages"]):
                for li, line in enumerate(lines, start=1):
                    if n and n in norm(line):
                        hits.append({"doc": name, "page": pi + 1 if d["kind"] == "pdf" else None,
                                     "line": li, "text": line.strip()[:180]})
                        if len(hits) >= limit:
                            return hits
        return hits

    # -- checking ----------------------------------------------------------
    def check(self, ev, must_include_any=None, cue_words=None):
        """Return dict(ok, level, reason, line_text, doc, line, page)."""
        if not isinstance(ev, dict):
            return {"ok": False, "level": "error", "reason": "缺少 evidence 对象"}
        doc = ev.get("doc")
        line = ev.get("line")
        page = ev.get("page")
        quote = (ev.get("quote") or "").strip()
        res = {"doc": doc, "line": line, "page": page, "quote": quote,
               "line_text": None, "ok": False, "level": "error", "reason": "未检查"}

        if not doc or doc not in self.docs:
            res.update(level="error", reason=f"文档未索引：{doc}")
            return res
        text = self.line(doc, line, page)
        if text is None:
            res.update(level="error", reason=f"{doc} 第 {line} 行不存在（共 {self.n_lines(doc, page)} 行）")
            return res
        res["line_text"] = text.strip()
        if not quote:
            res.update(level="error", reason="quote 为空：无法证明该行支持此主张")
            return res
        if norm(quote) not in norm(text):
            res.update(level="error", reason=f"引文与原文不符：{doc}:{line} 中找不到「{quote[:40]}」")
            return res
        if must_include_any:
            blob = norm(text)
            if not any(norm(t) and norm(t) in blob for t in must_include_any if t):
                res.update(level="error",
                           reason=f"该行未提及实体（{must_include_any[0]} 等）：定位可能指错句子")
                return res
        if cue_words:
            blob = norm(text)
            if not any(norm(c) in blob for c in cue_words):
                res.update(level="warning",
                           reason=f"该行未见与关系对应的触发词（{cue_words[0]} 等），关系判定需人工确认")
                return res
        res.update(ok=True, level="ok", reason="已回溯到材料行")
        return res


def load_case(case_path):
    """Read case.json if present, else synthesise a minimal case from the dir."""
    if os.path.isfile(case_path):
        with open(case_path, encoding="utf-8") as fh:
            case = json.load(fh)
    else:
        case = {}
    return case


def discover_inputs(case_dir, case):
    """Return {name: path} for every material that should be indexed."""
    found = {}
    explicit = case.get("materials") or case.get("inputs") or []
    for item in explicit:
        if isinstance(item, str):
            p = item if os.path.isabs(item) else os.path.join(case_dir, item)
            if os.path.isfile(p):
                found[os.path.basename(p)] = p
        elif isinstance(item, dict):
            p = item.get("path", "")
            p = p if os.path.isabs(p) else os.path.join(case_dir, p)
            if os.path.isfile(p):
                found[item.get("name") or os.path.basename(p)] = p
    if not found and os.path.isdir(case_dir):
        for name in sorted(os.listdir(case_dir)):
            p = os.path.join(case_dir, name)
            if os.path.isfile(p) and os.path.splitext(name)[1].lower() in (TEXT_EXT | PDF_EXT):
                if name in ("case.json", "model.json", "task.md", "task.json"):
                    continue
                found[name] = p
    task = os.path.join(case_dir, "task.md")
    if os.path.isfile(task):
        found.setdefault("task.md", task)
    return found
