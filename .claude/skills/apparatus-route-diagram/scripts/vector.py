"""Check an editable SVG and render real PDF/PNG with Inkscape or CairoSVG."""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zlib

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

def write_dpi(png, dpi):
    # A pHYs chunk records physical resolution; pixel dimensions are independently checked.
    original=png.read_bytes()
    if not original.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Invalid PNG signature')
    ppm=round(dpi/.0254)
    payload=b'pHYs'+struct.pack('>IIB',ppm,ppm,1)
    resolution=struct.pack('>I',9)+payload+struct.pack('>I',zlib.crc32(payload))
    chunks=[original[:8]]
    cursor=8
    while cursor+12 <= len(original):
        length=struct.unpack_from('>I',original,cursor)[0]
        kind=original[cursor+4:cursor+8]
        end=cursor+12+length
        if end>len(original):
            raise ValueError('Truncated PNG chunk')
        if kind!=b'pHYs':
            chunks.append(original[cursor:end])
        if kind==b'IHDR':
            chunks.append(resolution)
        cursor=end
        if kind==b'IEND':
            png.write_bytes(b''.join(chunks))
            return
    raise ValueError('Incomplete PNG')

def verify_exports(svg, stem, dpi):
    png, pdf=stem.with_suffix('.png'),stem.with_suffix('.pdf')
    with png.open('rb') as handle:
        header=handle.read(45)
    if (len(header)!=45 or not header.startswith(b'\x89PNG\r\n\x1a\n') or
            header[37:41]!=b'pHYs'):
        raise ValueError('PNG metadata missing IHDR or physical DPI')
    pixels=struct.unpack_from('>II',header,16)
    with png.open('rb') as handle:
        handle.seek(41)
        x_ppm,y_ppm,units=struct.unpack('>IIB',handle.read(9))
    if units!=1 or any(abs(ppm*.0254-dpi)>.02 for ppm in (x_ppm,y_ppm)):
        raise ValueError('PNG physical DPI differs from request')
    try:
        import pymupdf
    except ImportError:
        command=shutil.which('pdfinfo')
        if not command:
            raise ValueError('Cannot verify real PDF size without PyMuPDF or pdfinfo')
        report=subprocess.run([command,str(pdf)],timeout=20,check=True,capture_output=True,text=True).stdout
        pages=re.search(r'^Pages:\s+(\d+)',report,re.M)
        size=re.search(r'^Page size:\s+([\d.]+) x ([\d.]+) pts',report,re.M)
        if not pages or pages.group(1)!='1' or not size:
            raise ValueError('Expected a readable single-page PDF')
        points=[float(dimension) for dimension in size.groups()]
    else:
        with pymupdf.open(pdf) as doc:
            if doc.page_count!=1:
                raise ValueError('Expected a single-page PDF')
            rect=doc[0].rect
            points=[rect.width,rect.height]
            pixmap=doc[0].get_pixmap(dpi=24,colorspace=pymupdf.csGRAY)
            if not pixmap.samples or min(pixmap.samples)>=245:
                raise ValueError('Rendered PDF page appears blank')
    if any(abs(actual-size/72*dpi)>2 for actual,size in zip(pixels,points)):
        raise ValueError('PDF canvas and PNG pixel dimensions disagree with requested DPI')
    root=ET.parse(svg).getroot()
    for key,actual in zip(('width','height'),points):
        dimension=root.get(key,'')
        physical=re.fullmatch(r'([\d.]+)(mm|cm|in|pt)',dimension)
        if physical:
            factor={'mm':72/25.4,'cm':72/2.54,'in':72,'pt':1}[physical[2]]
            if abs(actual-float(physical[1])*factor)>.8:
                raise ValueError(f'PDF {key} differs from declared SVG physical size')
    return {'png_pixels':list(pixels),'png_reported_dpi':[round(x_ppm*.0254,2),round(y_ppm*.0254,2)],
            'pdf_points':[round(value,4) for value in points], 'pdf_pages':1,
            'pdf_size_and_raster_scale_verified':True}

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
    write_dpi(png,dpi)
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
