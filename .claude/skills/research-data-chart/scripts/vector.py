"""Check an editable SVG and render real PDF/PNG with Inkscape or CairoSVG."""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
NS = {"s": SVG}
GEOMETRY = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text"}
CLASSES = {"defs", "marker", "style", "title", "desc", "clipPath", "mask", "pattern"}

def inspect_svg(path):
    root = ET.parse(path).getroot()
    if root.tag != f"{{{SVG}}}svg":
        raise ValueError("Expected an SVG root in the SVG namespace")
    ids = [e.get("id") for e in root.iter() if e.get("id")]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicated SVG id")
    id_set = set(ids)
    visible = []
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in {"script", "foreignObject"}:
            raise ValueError(f"SVG should use inert portable elements, found {tag}")
        for attr, val in element.attrib.items():
            if attr.rsplit("}", 1)[-1].lower().startswith("on"):
                raise ValueError("Event handlers are unsupported in figure exports")
            if attr.rsplit("}", 1)[-1] == "href" and not (val.startswith("#") or val.startswith("data:image/")):
                raise ValueError(f"Non-embedded image/link: {val}")
            if attr.rsplit("}", 1)[-1] == "href" and val.startswith("#") and val[1:] not in id_set:
                raise ValueError(f"Unresolved SVG id: {val}")
            for ref in re.findall(r"""url\(\s*['"]?#([^)\s'"]+)""", val):
                if ref not in id_set:
                    raise ValueError(f"Unresolved SVG id: {ref}")
    def collect(element):
        if not isinstance(element.tag, str):
            return
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in CLASSES:
            return
        if tag in GEOMETRY:
            visible.append(element)
        for child in element:
            collect(child)
    collect(root)
    if not visible:
        raise ValueError("No editable visible geometry or text")
    return {"editable_elements": len(visible), "groups": len(root.findall(".//s:g", NS)),
            "live_text_count": sum(e.tag == f"{{{SVG}}}text" and bool("".join(e.itertext()).strip())
                                   for e in visible), "ids": len(ids), "view_box": root.get("viewBox"),
            "width": root.get("width"), "height": root.get("height")}

def run(*args):
    subprocess.run(args, check=True, timeout=90, capture_output=True)

def render(src, out, dpi):
    png, pdf = out.with_suffix(".png"), out.with_suffix(".pdf")
    out.parent.mkdir(parents=True, exist_ok=True)
    inkscape = shutil.which("inkscape")
    if inkscape:
        run(inkscape, str(src), "--export-area-page", f"--export-filename={pdf}")
        run(inkscape, str(src), "--export-area-page", f"--export-dpi={dpi}", f"--export-filename={png}")
        engine = "Inkscape"
    else:
        try:
            import cairosvg
        except (ImportError, OSError):
            import pymupdf
            with pymupdf.open(str(src)) as doc:
                doc[0].get_pixmap(dpi=dpi).save(png)
                pdf.write_bytes(doc.convert_to_pdf())
            engine = "MuPDF"
        else:
            cairosvg.svg2pdf(url=str(src), write_to=str(pdf))
            cairosvg.svg2png(url=str(src), write_to=str(png), scale=dpi / 96)
            engine = "CairoSVG"
    with png.open("rb") as handle:
        header = handle.read(24)
    with pdf.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            raise ValueError("Invalid PDF header")
    if header[:8] != b"\x89PNG\r\n\x1a\n" or len(header) != 24:
        raise ValueError("Invalid PNG header")
    return {"renderer": engine, "png_pixels": struct.unpack(">II", header[16:24]),
            "requested_raster_dpi": dpi, "pdf": pdf.name, "png": png.name}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path)
    parser.add_argument("--render-to", type=Path, help="output stem without extension")
    parser.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    if args.dpi <= 0:
        parser.error("--dpi must be positive")
    result = inspect_svg(args.svg)
    if args.render_to:
        result.update(render(args.svg, args.render_to, args.dpi))
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
