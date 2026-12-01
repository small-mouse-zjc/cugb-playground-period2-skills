"""Inspect, create from a real template, or patch an existing editable PPTX."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import zipfile

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def fingerprint(payload):
    return sha256(payload).hexdigest()

def inspect_deck(path):
    from pptx import Presentation
    presentation = Presentation(str(path))
    package_hashes = {}
    with zipfile.ZipFile(path) as container:
        for name in container.namelist():
            if re.fullmatch(r"ppt/(?:slideMasters|slideLayouts|theme)/[^/]+\.xml", name):
                package_hashes[name] = fingerprint(container.read(name))
    layouts = []
    for master_index, master in enumerate(presentation.slide_masters):
        for layout_index, layout in enumerate(master.slide_layouts):
            layouts.append({"master": master_index, "layout": layout_index, "name": layout.name,
                            "part": str(layout.part.partname),
                            "placeholders": [{"idx": s.placeholder_format.idx, "type": str(s.placeholder_format.type),
                                              "name": s.name, "bounds": [s.left, s.top, s.width, s.height]}
                                             for s in layout.placeholders]})
    slides = []
    for number, slide in enumerate(presentation.slides, 1):
        notes_frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        slides.append({"slide": number, "slide_id": slide.slide_id, "layout": str(slide.slide_layout.part.partname),
                       "part": str(slide.part.partname), "notes": notes_frame.text if notes_frame else None,
                       "shapes": [{"id": s.shape_id, "name": s.name, "type": str(s.shape_type),
                                   "placeholder_idx": s.placeholder_format.idx if s.is_placeholder else None,
                                   "text": s.text if s.has_text_frame else None,
                                   "bounds": [s.left, s.top, s.width, s.height],
                                   "xml_sha256": fingerprint(s._element.xml.encode("utf-8"))}
                                  for s in slide.shapes]})
    return {"size_emu": [presentation.slide_width, presentation.slide_height],
            "template_parts": package_hashes, "layouts": layouts, "slides": slides}

def placeholder(slide, index):
    return slide.placeholders[int(index)]

def write_text(shape, content):
    if not shape.has_text_frame:
        raise ValueError(f"Shape {shape.name!r} cannot hold text")
    from pptx.util import Pt
    levels = content if isinstance(content, list) else [content]
    frame = shape.text_frame
    frame.clear()
    for index, item in enumerate(levels):
        item = {"text": item} if isinstance(item, str) else item
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = item["text"]
        if "level" in item:
            paragraph.level = item["level"]
        if "pt" in item:
            paragraph.font.size = Pt(item["pt"])

def box_asset(work, value):
    candidate = (work / value).resolve()
    if not candidate.is_relative_to(work.resolve()) or not candidate.is_file():
        raise ValueError(f"Asset missing or outside declared asset directory: {value}")
    return candidate

def fit_picture(slide, target, asset):
    from PIL import Image
    with Image.open(asset) as im:
        iw, ih = im.size
    scale = min(target.width / iw, target.height / ih)
    width, height = round(iw*scale), round(ih*scale)
    if width <= 0 or height <= 0:
        raise ValueError("Image or placeholder has zero area")
    slide.shapes.add_picture(str(asset), target.left+(target.width-width)//2,
                             target.top+(target.height-height)//2, width, height)

def speaker_notes(slide, value):
    frame = slide.notes_slide.notes_text_frame
    if frame is None:
        raise ValueError("The notes page has no body placeholder")
    frame.text = value

def make_deck(template, plan, output, assets):
    from pptx import Presentation
    presentation = Presentation(str(template))
    if len(presentation.slides) and not plan.get("append_existing"):
        # Remove exemplar slides only. Layouts, masters, themes and their relationships stay.
        slide_ids = presentation.slides._sldIdLst
        for entry in list(slide_ids):
            presentation.part.drop_rel(entry.rId)
            slide_ids.remove(entry)
    for page in plan["slides"]:
        layout = presentation.slide_masters[page["master"]].slide_layouts[page["layout"]]
        slide = presentation.slides.add_slide(layout)
        for key, value in page.get("text", {}).items():
            write_text(placeholder(slide, key), value)
        for image in page.get("images", []):
            fit_picture(slide, placeholder(slide, image["idx"]), box_asset(assets, image["path"]))
        if "notes" in page:
            speaker_notes(slide, page["notes"])
    save(presentation, output)

def patch_deck(source, plan, output):
    from pptx import Presentation
    presentation = Presentation(str(source))
    for edit in plan["edits"]:
        number = edit["slide"]
        if not 1 <= number <= len(presentation.slides):
            raise ValueError(f"Slide number out of range: {number}")
        slide = presentation.slides[number-1]
        if edit.get("layout") and str(slide.slide_layout.part.partname) != edit["layout"]:
            raise ValueError(f"Layout guard failed on slide {number}")
        for replacement in edit.get("replace", []):
            matching = [s for s in slide.shapes if s.shape_id == replacement["id"]]
            if len(matching) != 1 or not matching[0].has_text_frame:
                raise ValueError(f"Missing text shape {replacement['id']} on slide {number}")
            shape = matching[0]
            if "expect_text" in replacement and shape.text != replacement["expect_text"]:
                raise ValueError(f"Text guard failed on slide {number}, shape {shape.shape_id}")
            old, new = replacement["old"], replacement["new"]
            if not old or "\n" in old or "\n" in new:
                raise ValueError("Patch a nonempty literal within a text run")
            count = shape.text.count(old)
            runs = [r for paragraph in shape.text_frame.paragraphs for r in paragraph.runs if old in r.text]
            if count != 1 or len(runs) != 1 or runs[0].text.count(old) != 1:
                raise ValueError("Target is missing, ambiguous or crosses styled runs")
            runs[0].text = runs[0].text.replace(old, new, 1)
        if "notes" in edit:
            speaker_notes(slide, edit["notes"])
    save(presentation, output)

def save(presentation, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.stem + ".tmp.pptx")
    presentation.save(str(temporary))
    temporary.replace(output)

def diff(before, after):
    orig, revised = inspect_deck(before), inspect_deck(after)
    master_changes = sorted(k for k in orig["template_parts"].keys() | revised["template_parts"].keys()
                            if orig["template_parts"].get(k) != revised["template_parts"].get(k))
    changes = []
    old = {s["slide_id"]: s for s in orig["slides"]}
    new = {s["slide_id"]: s for s in revised["slides"]}
    for sid in sorted(old.keys() | new.keys()):
        a, b = old.get(sid), new.get(sid)
        if a is None or b is None:
            changes.append({"before": a and a["slide"], "after": b and b["slide"],
                            "slide_id": sid, "change": "added" if a is None else "removed"})
            continue
        aa, bb = ({s["id"]: s["xml_sha256"] for s in slide["shapes"]} for slide in (a, b))
        ids = sorted(k for k in aa.keys() | bb.keys() if aa.get(k) != bb.get(k))
        changed = {"before": a["slide"], "after": b["slide"], "slide_id": sid, "changed_shape_ids": ids,
                   "notes_changed": a["notes"] != b["notes"], "layout_changed": a["layout"] != b["layout"]}
        if ids or changed["notes_changed"] or changed["layout_changed"] or a["slide"] != b["slide"]:
            changes.append(changed)
    return {"canvas_changed": orig["size_emu"] != revised["size_emu"],
            "template_parts_changed": master_changes, "slides_changed": changes,
            "old_slide_count": len(old), "new_slide_count": len(new)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="mode", required=True)
    subs.add_parser("inspect").add_argument("source", type=Path)
    delta = subs.add_parser("diff")
    delta.add_argument("source", type=Path)
    delta.add_argument("new", type=Path)
    for name in ("make", "patch"):
        cmd = subs.add_parser(name)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("plan", type=Path)
        cmd.add_argument("output", type=Path)
        if name == "make":
            cmd.add_argument("--assets", type=Path, default=Path("/app/work"))
    args = parser.parse_args()
    if args.mode == "inspect":
        result = inspect_deck(args.source)
    elif args.mode == "diff":
        result = diff(args.source, args.new)
    else:
        if args.source.resolve() == args.output.resolve():
            parser.error("Use a separate output path to preserve the source")
        if args.mode == "make":
            make_deck(args.source, read_json(args.plan), args.output, args.assets)
        else:
            patch_deck(args.source, read_json(args.plan), args.output)
        result = {"file": args.output.name, "slides": len(inspect_deck(args.output)["slides"])}
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
