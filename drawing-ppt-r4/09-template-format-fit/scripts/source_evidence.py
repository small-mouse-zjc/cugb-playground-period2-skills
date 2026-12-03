"""Index actual material and verify excerpts, without assigning scientific meaning."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    marker = path.with_name("." + path.name + ".tmp")
    marker.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    marker.replace(path)


def digest(path):
    fingerprint = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            fingerprint.update(block)
    return fingerprint.hexdigest()


def normal(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).replace("−", "-").split())


def index_pdf(path):
    import pymupdf
    passages = []
    warnings = []
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            return [], ["Encrypted PDF requires the authorized password"]
        for page in doc:
            blocks = [block for block in page.get_text("blocks", sort=True)
                      if block[6] == 0 and block[4].strip()]
            if not blocks:
                warnings.append(f"PDF p.{page.number + 1}: no text layer. Render and read/OCR this page.")
            for i, block in enumerate(blocks, 1):
                passages.append({"loc": f"p{page.number + 1}:b{i}", "text": block[4].strip(),
                                 "box_pt": [round(v, 2) for v in block[:4]]})
    return passages, warnings


def index_docx(path):
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    passages = []
    def content(element):
        return "".join(node.text or "" for node in element.findall(".//w:t", namespace))
    paragraphs = root.findall("w:body/w:p", namespace)
    for number, paragraph in enumerate(paragraphs, 1):
        if content(paragraph).strip():
            passages.append({"loc": f"p{number}", "text": content(paragraph)})
    for number, table in enumerate(root.findall("w:body/w:tbl", namespace), 1):
        for row_number, row in enumerate(table.findall("w:tr", namespace), 1):
            for col, cell in enumerate(row.findall("w:tc", namespace), 1):
                passages.append({"loc": f"t{number}:r{row_number}:c{col}", "text": content(cell)})
    return passages, []


def index_pptx(path):
    from pptx import Presentation
    presentation = Presentation(path)
    passages = []
    def scan(shapes, prefix):
        for shape in shapes:
            key = f"{prefix}:o{shape.shape_id}"
            if shape.has_text_frame and shape.text.strip():
                passages.append({"loc": key, "text": shape.text})
            if shape.has_table:
                for i, row in enumerate(shape.table.rows, 1):
                    for j, cell in enumerate(row.cells, 1):
                        passages.append({"loc": f"{key}:r{i}:c{j}", "text": cell.text})
            if hasattr(shape, "shapes"):
                scan(shape.shapes, key)
    for index, slide in enumerate(presentation.slides, 1):
        scan(slide.shapes, f"slide{index}")
        frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if frame is not None and frame.text.strip():
            passages.append({"loc": f"slide{index}:notes", "text": frame.text})
    return passages, []


def index_file(path):
    suffix = path.suffix.lower()
    if suffix in {".pdf", ".docx", ".pptx", ".potx"}:
        readers = {".pdf": index_pdf, ".docx": index_docx, ".pptx": index_pptx, ".potx": index_pptx}
        return readers[suffix](path)
    if suffix in {".csv", ".tsv"}:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream, delimiter="\t" if suffix == ".tsv" else ","))
        return [{"loc": f"r{i}:c{j}", "text": value}
                for i, row in enumerate(rows, 1) for j, value in enumerate(row, 1)], []
    if suffix in {".txt", ".md", ".tex", ".json", ".yaml", ".yml"}:
        return [{"loc": f"l{i}", "text": line}
                for i, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1)
                if line.strip()], []
    return [], ["No text extraction for this format. Read the source with a suitable tool."]


def build_index(sources):
    result = {"sources": {}, "issues": []}
    for specification in sources:
        key, path = specification.split("=", 1)
        if not re.fullmatch(r"[A-Za-z][\w.-]*", key) or key in result["sources"]:
            raise ValueError(f"Invalid or repeated source ID: {key}")
        path = Path(path).resolve()
        try:
            passages, issues = index_file(path)
            entry = {"path": str(path), "sha256": digest(path), "passages": passages}
        except (OSError, ImportError, ValueError, RuntimeError) as exc:
            entry = {"path": str(path), "passages": []}
            issues = [f"{type(exc).__name__}: {exc}"]
        result["sources"][key] = entry
        result["issues"].extend(f"{key}: {item}" for item in issues)
    return result


def evidence_lookup(index):
    return {(source, row["loc"]): row["text"]
            for source, entry in index["sources"].items() for row in entry["passages"]}


def audit(item, lookup):
    locations = item.get("loc")
    if isinstance(locations, str):
        locations = [locations]
    locations = locations or []
    key = item.get("source")
    quote = normal(item.get("quote", ""))
    if not key or not locations:
        return "missing source or locator"
    if item.get("verification") == "visual":
        return "visual verification declared" if item.get("observed") and any(
            source == key for source, _ in lookup
        ) else "missing visual observation or textual index for source"
    passages = [lookup.get((key, loc)) for loc in locations]
    if not all(passage is not None for passage in passages):
        return "locator missing from extracted index"
    corpus = normal(" ".join(passages))
    if not quote or quote not in corpus:
        return "quotation does not match located extract"
    for term in item.get("values", []):
        token = normal(term)
        if not token or not re.search(r"(?<![a-zA-Z0-9_.])" + re.escape(token) + r"(?![a-zA-Z0-9_]|\.\d)", quote):
            return f"value/unit does not match quotation: {term}"
    return "matched excerpt"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    index = commands.add_parser("index")
    index.add_argument("sources", nargs="+", metavar="ID=PATH")
    index.add_argument("--out", required=True)
    crop = commands.add_parser("crop")
    crop.add_argument("pdf")
    crop.add_argument("page", type=int)
    crop.add_argument("box", nargs=4, type=float, metavar="POINT")
    crop.add_argument("--out", required=True)
    crop.add_argument("--dpi", type=int, default=200)
    args = parser.parse_args()
    if args.command == "index":
        indexed = build_index(args.sources)
        write_json(args.out, indexed)
        print(json.dumps({"sources": {k: len(v["passages"]) for k, v in indexed["sources"].items()},
                          "issues": indexed["issues"]}, ensure_ascii=False))
    else:
        import pymupdf
        with pymupdf.open(args.pdf) as doc:
            if not 1 <= args.page <= len(doc) or not 72 <= args.dpi <= 600:
                parser.error("Page must exist and DPI must be from 72 to 600")
            page = doc[args.page - 1]
            box = pymupdf.Rect(*args.box)
            if box.is_empty or not page.rect.contains(box):
                parser.error("Crop must have positive area inside the PDF page")
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            page.get_pixmap(clip=box, dpi=args.dpi, alpha=False).save(args.out)


if __name__ == "__main__":
    main()
