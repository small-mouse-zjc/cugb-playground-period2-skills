"""Export the actual deck through Office and record page-level visual review candidates."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from source_evidence import normal, write_json


def _office_candidates(source, pdf, temp):
    libre = shutil.which("soffice") or shutil.which("libreoffice")
    if libre:
        profile = (temp / "profile").as_uri()
        yield ("LibreOffice", [libre, f"-env:UserInstallation={profile}", "--headless",
                               "--convert-to", "pdf:impress_pdf_Export", "--outdir", str(temp),
                               str(source)], temp / (source.stem + ".pdf"))
    if os.name == "nt":
        process = shutil.which("pwsh") or shutil.which("powershell")
        if process:
            script = temp / "office-export.ps1"
            script.write_text("""param($InputFile, $OutputFile)
$ErrorActionPreference='Stop'
$powerpoint=New-Object -ComObject PowerPoint.Application
try {
  $deck=$powerpoint.Presentations.Open($InputFile, $true, $false, $false)
  try { $deck.SaveAs($OutputFile, 32) } finally { $deck.Close() }
} finally { $powerpoint.Quit() }
""", encoding="utf-8")
            yield ("PowerPoint", [process, "-NoProfile", "-File", str(script),
                                  str(source), str(temp / pdf.name)], temp / pdf.name)


def _page_audit(source, pdf, directory, dpi):
    import pymupdf
    from pptx import Presentation
    presentation = Presentation(source)
    width = presentation.slide_width / 12700
    height = presentation.slide_height / 12700
    records = []
    with pymupdf.open(pdf) as document:
        for i, page in enumerate(document, 1):
            slide = presentation.slides[i - 1] if i <= len(presentation.slides) else None
            title = slide.shapes.title if slide is not None else None
            normalize = lambda text: re.sub(r"[^\w]+", "", normal(text)).casefold()
            extracted = normalize(page.get_text())
            expected = normalize(title.text) if title is not None else ""
            filename = f"slide_{i:02d}.png"
            page.get_pixmap(dpi=dpi, alpha=False).save(directory / filename)
            records.append({"page": i, "path": filename, "pdf_size_pt": [page.rect.width, page.rect.height],
                            "canvas_matches": abs(page.rect.width - width) < 2
                            and abs(page.rect.height - height) < 2,
                            "editable_title_detected": expected in extracted if expected else None,
                            "review": "Inspect the actual PNG for titles, evidence, clipping, overlap and fonts."})
    return {"expected_pages": len(presentation.slides), "pages": records,
            "issues": [
                *(["PDF page count differs; check hidden slides or conversion failure"]
                  if len(records) != len(presentation.slides) else []),
                *(f"Page {r['page']}: canvas mismatch" for r in records if not r["canvas_matches"]),
                *(f"Page {r['page']}: title not found in PDF text layer; review manually"
                  for r in records if r["editable_title_detected"] is False)]}


def render(source, directory, dpi=130, timeout=120):
    source = Path(source).resolve()
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    pdf = directory / "deck.pdf"
    attempts = []
    with TemporaryDirectory(prefix="ppt-export-") as tmp:
        for engine, command, staged_pdf in _office_candidates(source, pdf, Path(tmp)):
            try:
                if staged_pdf.exists():
                    staged_pdf.unlink()
                run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                     errors="replace", timeout=timeout)
                if run.returncode or not staged_pdf.exists() or not staged_pdf.read_bytes().startswith(b"%PDF-"):
                    raise RuntimeError(f"exit={run.returncode}: {(run.stderr or run.stdout)[-500:]}")
                render_stage = Path(tmp) / "pages"
                render_stage.mkdir(exist_ok=True)
                audit = _page_audit(source, staged_pdf, render_stage, dpi)
                for r in audit["pages"]:
                    shutil.copyfile(render_stage / r["path"], directory / r["path"])
                shutil.copyfile(staged_pdf, pdf)
                report = {"status": "rendered", "engine": engine, "pdf": pdf.name,
                          "dpi": dpi, "attempts": attempts, **audit}
                write_json(directory / "render.json", report)
                return report
            except (OSError, ImportError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
                attempts.append({"engine": engine, "error": str(exc)})
    report = {"status": "unavailable", "attempts": attempts, "pages": [],
              "issues": ["Actual Office rendering unavailable. Retain editable source and report partial."]}
    write_json(directory / "render.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pptx")
    parser.add_argument("--out", required=True)
    parser.add_argument("--dpi", type=int, default=130)
    args = parser.parse_args()
    if not 72 <= args.dpi <= 300:
        parser.error("DPI must be from 72 to 300")
    result = render(args.pptx, args.out, args.dpi)
    print(f"{result['status']}: {len(result['pages'])} rendered pages")


if __name__ == "__main__":
    main()
