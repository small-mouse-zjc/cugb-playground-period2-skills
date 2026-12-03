# -*- coding: utf-8 -*-
"""导出与渲染核对：pptx → PDF → 逐页 PNG，并核对导出是否与源文件一致。

导出只承认真实产物：拿不到 soffice 或 PowerPoint 就返回 unavailable，
并在 result.json 里写明限制，绝不用截图或占位图冒充导出件。
"""
import os
import shutil
import subprocess
import sys

SOFFICE_CANDIDATES = (
    "soffice",
    "/usr/bin/soffice",
    "/usr/lib/libreoffice/program/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
)


def find_soffice():
    for c in SOFFICE_CANDIDATES:
        p = shutil.which(c) if os.path.basename(c) == c else (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def via_soffice(pptx, outdir):
    exe = find_soffice()
    if not exe:
        return None, "soffice 不存在"
    cmd = [exe, "--headless", "--norestore", "--convert-to", "pdf", "--outdir", outdir, pptx]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    except Exception as exc:  # noqa: BLE001
        return None, f"soffice 调用失败：{exc}"
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
    if os.path.exists(pdf):
        return pdf, "soffice"
    return None, (r.stderr or r.stdout or "soffice 未产出 PDF")[-400:]


def via_powerpoint(pptx, outdir):
    try:
        import pythoncom  # noqa: F401
        import win32com.client as win32
    except Exception:
        return None, "pywin32 不可用"
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(pptx))[0] + ".pdf")
    app = None
    try:
        import pythoncom

        pythoncom.CoInitialize()
        app = win32.DispatchEx("PowerPoint.Application")
        pres = app.Presentations.Open(os.path.abspath(pptx), ReadOnly=True, WithWindow=False)
        pres.SaveAs(os.path.abspath(pdf), 32)
        pres.Close()
        return (pdf if os.path.exists(pdf) else None), "powerpoint"
    except Exception as exc:  # noqa: BLE001
        return None, f"PowerPoint 导出失败：{exc}"
    finally:
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass
            try:
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception:
                pass


def to_png(pdf, outdir, dpi=170):
    try:
        import fitz
    except Exception:
        return [], "PyMuPDF 不可用"
    prev = os.path.join(outdir, "preview")
    os.makedirs(prev, exist_ok=True)
    files = []
    doc = fitz.open(pdf)
    for i, page in enumerate(doc, 1):
        pix = page.get_pixmap(dpi=dpi)
        p = os.path.join(prev, f"slide_{i:02d}.png")
        pix.save(p)
        files.append(p)
    doc.close()
    return files, None


def _tokens(text):
    return [t for t in "".join(ch if ch.isalnum() else " " for ch in text).split() if len(t) >= 2]


def verify(pptx, pdf):
    out = {"pdf": pdf, "pages_pdf": None, "pages_pptx": None, "text_coverage": None, "fonts": [], "font_substituted": [], "images": 0, "issues": []}
    try:
        from pptx import Presentation
    except Exception as exc:  # noqa: BLE001
        out["issues"].append(f"python-pptx 不可用：{exc}")
        return out
    try:
        prs = Presentation(pptx)
        out["pages_pptx"] = len(prs.slides)
        slide_texts = []
        for s in prs.slides:
            buf = []
            for sh in s.shapes:
                if sh.has_text_frame:
                    buf.append(sh.text_frame.text)
            slide_texts.append(" ".join(buf))
    except Exception as exc:  # noqa: BLE001
        out["issues"].append(f"pptx 读取失败：{exc}")
        return out

    try:
        import fitz
    except Exception:
        out["issues"].append("PyMuPDF 不可用，跳过导出核对")
        return out

    doc = fitz.open(pdf)
    out["pages_pdf"] = doc.page_count
    if out["pages_pdf"] != out["pages_pptx"]:
        out["issues"].append(f"页数不一致：pptx {out['pages_pptx']} / pdf {out['pages_pdf']}")

    fonts, cov, page_no_pdf = set(), [], []
    for i, page in enumerate(doc):
        for f in page.get_fonts(full=True):
            name = (f[3] or "").split("+")[-1]
            if name:
                fonts.add(name)
        out["images"] += len(page.get_images(full=True))
        if i < len(slide_texts):
            want = _tokens(slide_texts[i])
            got = page.get_text("text") or ""
            got_flat = "".join(got.split())
            hit = sum(1 for t in want if t in got_flat)
            cov.append(hit / len(want) if want else 1.0)
        r = page.rect
        zone = page.get_text("text", clip=fitz.Rect(r.width * 0.84, r.height * 0.88, r.width, r.height)) or ""
        page_no_pdf.append(bool(zone.strip()) and str(i + 1) in zone.strip())
    doc.close()

    # 页码必须是真的域，且导出后与页序一致；封面不排页码
    fields = []
    for i, s in enumerate(prs.slides, 1):
        has = False
        for sh in s.shapes:
            if sh.is_placeholder and "SLIDE_NUMBER" in str(sh.placeholder_format.type):
                has = 'type="slidenum"' in sh._element.xml
        fields.append({"page": i, "field": has})
    out["page_numbers"] = {
        "field_pages": [f["page"] for f in fields if f["field"]],
        "cover_has_number": bool(fields and fields[0]["field"]),
        "pdf_matches_order": [i + 1 for i, ok in enumerate(page_no_pdf) if not ok],
    }
    if fields and fields[0]["field"]:
        out["issues"].append("封面出现页码，应按规则不排")
    miss = [f["page"] for f in fields[1:] if not f["field"] and f["page"] < len(fields)]
    if miss:
        out["issues"].append(f"页码域缺失：第 {miss} 页")
    bad_order = out["page_numbers"]["pdf_matches_order"]
    if len(bad_order) > 1:
        out["issues"].append(f"导出页码与页序不一致：第 {bad_order} 页")

    out["fonts"] = sorted(fonts)
    out["text_coverage"] = round(sum(cov) / len(cov), 4) if cov else None
    if out["text_coverage"] is not None and out["text_coverage"] < 0.95:
        out["issues"].append(f"导出文字覆盖率偏低：{out['text_coverage']}（可能有文字被裁或字体替换）")

    expect = ("YaHei", "雅黑", "SimSun", "宋体", "SimHei", "Noto", "Deng", "等线", "Arial")
    if fonts and not any(any(e.lower() in f.lower() for e in expect) for f in fonts):
        out["font_substituted"] = sorted(fonts)
        out["issues"].append(f"导出字体不在期望集合内，可能发生字体替换：{sorted(fonts)}")
    return out


def export_all(pptx, outdir, dpi=170):
    res = {"pdf": None, "png": [], "engine": None, "verify": {}, "issues": []}
    pdf, engine = via_soffice(pptx, outdir)
    if not pdf:
        pdf, engine2 = via_powerpoint(pptx, outdir)
        if pdf:
            engine = engine2
        else:
            res["issues"].append(engine)
            res["issues"].append(engine2)
    if pdf:
        res["pdf"] = pdf
        res["engine"] = engine
        pngs, err = to_png(pdf, outdir, dpi=dpi)
        res["png"] = pngs
        if err:
            res["issues"].append(err)
        res["verify"] = verify(pptx, pdf)
        res["issues"].extend(res["verify"].get("issues", []))
    return res


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: python export.py <deck.pptx> <outdir>")
        raise SystemExit(2)
    print(export_all(sys.argv[1], sys.argv[2]))
