#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出：pptx → PDF → 逐页 PNG。

三级降级，每一步的成败都记账，绝不假装成功：
1) LibreOffice headless（跨平台，Linux 容器首选）
2) Windows PowerPoint COM（本机装了 Office 时最还原）
3) matplotlib 复核图（无 Office/LibreOffice 时的诚实兜底，标注为 review-only）
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Any

SOFFICE_CANDIDATES = ["soffice", "libreoffice",
                      r"C:\Program Files\LibreOffice\program\soffice.exe"]


def _find_soffice() -> str | None:
    for c in SOFFICE_CANDIDATES:
        p = shutil.which(c) or (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def export_soffice(pptx: str, outdir: str, timeout: int = 180) -> dict:
    exe = _find_soffice()
    if not exe:
        return {"engine": "soffice", "ok": False, "reason": "soffice 未安装"}
    cmd = [exe, "--headless", "--norestore", "--convert-to", "pdf",
           "--outdir", outdir, pptx]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return {"engine": "soffice", "ok": False, "reason": str(exc)}
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
    ok = r.returncode == 0 and os.path.exists(pdf)
    return {"engine": "soffice", "ok": ok, "pdf": pdf if ok else None,
            "reason": "" if ok else (r.stderr or r.stdout or "转换失败")[-400:]}


def export_powerpoint(pptx: str, outdir: str) -> dict:
    """Windows PowerPoint COM：直接导 PDF，再逐页导 PNG。"""
    if os.name != "nt":
        return {"engine": "powerpoint", "ok": False, "reason": "非 Windows，跳过 COM"}
    try:
        import win32com.client  # type: ignore
        import pythoncom  # type: ignore
    except Exception as exc:
        return {"engine": "powerpoint", "ok": False, "reason": "pywin32 不可用: %s" % exc}
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
    app = None
    try:
        pythoncom.CoInitialize()
        app = win32com.client.Dispatch("PowerPoint.Application")
        app.Visible = 1
        pres = app.Presentations.Open(os.path.abspath(pptx), WithWindow=False)
        pres.SaveAs(os.path.abspath(pdf), 32)  # ppSaveAsPDF
        pres.Close()
        return {"engine": "powerpoint", "ok": os.path.exists(pdf), "pdf": pdf, "reason": ""}
    except Exception as exc:
        return {"engine": "powerpoint", "ok": False, "reason": str(exc)[:400]}
    finally:
        try:
            if app is not None:
                app.Quit()
        except Exception:
            pass


def pdf_to_png(pdf: str, outdir: str, dpi: int = 170) -> list[str]:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:
        try:
            import fitz  # type: ignore
        except Exception:
            return []
    files = []
    doc = fitz.open(pdf)
    for i, page in enumerate(doc, start=1):
        pix = page.get_pixmap(dpi=dpi)
        dst = os.path.join(outdir, "slide_%02d.png" % i)
        pix.save(dst)
        files.append(dst)
    doc.close()
    return files


def render_review_pages(model: list[dict], tpl: dict, outdir: str) -> list[str]:
    """matplotlib 复核图：只验版面与文字是否装得下，不冒充 Office 渲染。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    W, H = tpl["size"]
    colors = tpl["colors"]
    ts = tpl["type_scale"]
    files = []
    plt.rcParams["font.sans-serif"] = [tpl["fonts"]["cjk"], "Noto Sans CJK SC", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    for slide in model:
        fig = plt.figure(figsize=(W, H), dpi=100)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, W)
        ax.set_ylim(H, 0)
        ax.axis("off")
        ax.add_patch(Rectangle((0, 0), W, H, facecolor="#" + colors["paper"], edgecolor="none"))
        ax.add_patch(Rectangle((0, 0), W, 0.12, facecolor="#" + colors["accent"], edgecolor="none"))
        for box in slide["boxes"]:
            if box.get("rule"):
                ax.plot([box["x"], box["x"] + box["w"]], [box["y"], box["y"]],
                        color="#" + colors["rule"], lw=1.0)
            for line in box["lines"]:
                ax.text(box["x"], line["y"], line["text"], fontsize=line["size"] * 0.72,
                        color="#" + line["color"], ha="left", va="baseline", fontweight=line.get("weight", "normal"))
        dst = os.path.join(outdir, "review_%02d.png" % slide["no"])
        fig.savefig(dst, facecolor="white")
        plt.close(fig)
        files.append(dst)
    return files


def export(pptx: str, model: list[dict], tpl: dict, outdir: str) -> dict:
    os.makedirs(outdir, exist_ok=True)
    log = []
    pdf = None
    for fn in (export_soffice, export_powerpoint):
        res = fn(pptx, outdir)
        log.append({k: v for k, v in res.items() if k != "pdf"})
        if res.get("ok") and res.get("pdf"):
            pdf = res["pdf"]
            break
    pngs = pdf_to_png(pdf, outdir) if pdf else []
    review = []
    if not pngs:
        review = render_review_pages(model, tpl, outdir)
    return {
        "pdf": pdf,
        "pngs": pngs,
        "review_only": review,
        "engine_log": log,
        "status": "rendered" if pngs else ("review_only" if review else "failed"),
    }


if __name__ == "__main__":
    print("import as module", file=sys.stderr)

