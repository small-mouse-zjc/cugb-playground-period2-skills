"""Apply guarded edits to native slide objects and compare the saved Office package."""

import argparse
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.oxml.ns import qn

from native_deck import asset_path, fill_page, layout_for, scaled_image
from office_qa import render
from source_evidence import audit, digest, evidence_lookup, read_json, write_json


def _xml_digest(element):
    from hashlib import sha256
    from lxml import etree
    return sha256(etree.tostring(element, method="c14n", exclusive=True)).hexdigest()


def _shape_data(shape):
    item = {"id": shape.shape_id, "name": shape.name, "type": str(shape.shape_type),
            "xml_sha256": _xml_digest(shape._element),
            "bounds": [shape.left, shape.top, shape.width, shape.height]}
    if shape.has_text_frame:
        item["text"] = shape.text
    if shape.has_table:
        item["table"] = [[c.text for c in row.cells] for row in shape.table.rows]
    if shape.has_chart:
        item["chart"] = [{"name": series.name, "values": list(series.values)}
                         for series in shape.chart.series]
    if hasattr(shape, "shapes"):
        item["children"] = [_shape_data(child) for child in shape.shapes]
    return item


def inspect(presentation):
    output = []
    for index, slide in enumerate(presentation.slides, 1):
        frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        output.append({"page": index, "slide_id": slide.slide_id, "layout": slide.slide_layout.name,
                       "part": str(slide.part.partname), "notes": None if frame is None else frame.text,
                       "shapes": [_shape_data(shape) for shape in slide.shapes]})
    return output


def native_parts(path):
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()
                if re.fullmatch(r"ppt/(?:slideMasters|slideLayouts|theme)/[^/]+\.xml", name)}


def require_slide(presentation, slide_id):
    matches = [slide for slide in presentation.slides if slide.slide_id == slide_id]
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous stable slide ID {slide_id}")
    return matches[0]


def require_shape(slide, shape_id):
    def recurse(shapes):
        for shape in shapes:
            if shape.shape_id == shape_id:
                yield shape
            if hasattr(shape, "shapes"):
                yield from recurse(shape.shapes)
    matches = list(recurse(slide.shapes))
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous stable shape ID {shape_id}")
    return matches[0]


def literal_replace(frame, old, new, style=None):
    if not old or "\n" in old or "\n" in new or "\v" in new:
        raise ValueError("Use a nonempty single-paragraph literal with no soft breaks")
    hits = []
    for paragraph in frame.paragraphs:
        segments = [[]]
        runs = iter(paragraph.runs)
        for child in paragraph._p:
            if child.tag == qn("a:r"):
                segments[-1].append(next(runs))
            elif child.tag in {qn("a:br"), qn("a:fld")}:
                segments.append([])
        for segment in segments:
            text = "".join(run.text for run in segment)
            for match in re.finditer(re.escape(old), text):
                hits.append((segment, match.start(), match.end()))
    if len(hits) != 1:
        raise ValueError(f"Literal target has {len(hits)} matches in editable runs")
    runs, start, end = hits[0]
    spans = []
    point = 0
    for run in runs:
        next_point = point + len(run.text)
        if point < end and next_point > start:
            spans.append((run, max(0, start - point), min(len(run.text), end - point)))
        point = next_point
    # Leave untouched fragments in their original runs. The replacement inherits
    # the first matching run unless all styles were the same.
    if len(spans) > 1:
        styles = {_xml_digest(run._r.rPr) if run._r.rPr is not None else None for run, _, _ in spans}
        if len(styles) > 1 and style != "first":
            raise ValueError("Target crosses different run styles. Split the edits or request style=first.")
    for index, (run, left, right) in enumerate(spans):
        run.text = run.text[:left] + (new if index == 0 else "") + run.text[right:]


def swap_image(slide, shape, path):
    from PIL import Image
    blip = shape._element.find(".//" + qn("a:blip"))
    if blip is None:
        raise ValueError("Target is not a native picture")
    with Image.open(path) as image:
        area = scaled_image((shape.left, shape.top, shape.width, shape.height), image.size)
    _, rel_id = slide.part.get_or_add_image_part(str(path))
    blip.set(qn("r:embed"), rel_id)
    blip.attrib.pop(qn("r:link"), None)
    shape.left, shape.top, shape.width, shape.height = area
    shape.crop_left = shape.crop_right = shape.crop_top = shape.crop_bottom = 0


def lookup_chart_is_shared(presentation, chart_part):
    def count(shapes):
        return sum(shape.has_chart and shape.chart.part is chart_part
                   or hasattr(shape, "shapes") and count(shape.shapes)
                   for shape in shapes)
    return sum(count(slide.shapes) for slide in presentation.slides) > 1


def edit_chart(presentation, shape, action):
    if not shape.has_chart or len(shape.chart.plots) != 1:
        raise ValueError("Only single-plot native category charts support direct data replacement")
    if lookup_chart_is_shared(presentation, shape.chart.part):
        raise ValueError("The chart part is shared by multiple shapes; use a separate chart copy")
    plot = shape.chart.plots[0]
    if not hasattr(plot, "categories"):
        raise ValueError("Use a renderer/editor that supports XY and bubble chart data")
    data = CategoryChartData()
    categories = action["categories"]
    if not categories or len(action["series"]) != len(shape.chart.series):
        raise ValueError("Preserve the series count to retain native chart formatting")
    data.categories = categories
    for serie in action["series"]:
        if len(serie["values"]) != len(categories):
            raise ValueError("Chart category and series lengths differ")
        data.add_series(serie["name"], serie["values"])
    shape.chart.replace_data(data)


def apply_action(presentation, action, assets):
    operation = action["op"]
    slide = require_slide(presentation, action["slide_id"]) if "slide_id" in action else None
    if operation == "move":
        position = action["to"]
        if type(position) is not int or not 1 <= position <= len(presentation.slides):
            raise ValueError(f"Slide destination out of bounds: {position}")
        entries = presentation.slides._sldIdLst
        entry = next(e for e in entries if e.id == slide.slide_id)
        entries.remove(entry)
        entries.insert(position - 1, entry)
        return
    if operation == "insert":
        page = action["page"]
        layout = layout_for(presentation, page)
        fill_page(presentation, layout, page, assets)
        if "after" in action:
            entries = presentation.slides._sldIdLst
            entry = entries[-1]
            if type(action["after"]) is not int or not 0 <= action["after"] < len(entries) - 1:
                raise ValueError("Insert position must refer to a preexisting page or 0")
            entries.remove(entry)
            entries.insert(action["after"], entry)
        return
    if operation == "remove":
        entries = presentation.slides._sldIdLst
        entry = next(e for e in entries if e.id == slide.slide_id)
        entries.remove(entry)
        presentation.part.drop_rel(entry.rId)
        return
    if operation == "notes":
        frame = slide.notes_slide.notes_text_frame
        if frame is None:
            raise ValueError("Notes layout lacks a native notes body")
        if "expect" in action and frame.text != action["expect"]:
            raise ValueError("Old speaker note differs")
        frame.text = action["text"]
        return
    shape = require_shape(slide, action["shape_id"])
    if operation == "replace":
        frame = shape.text_frame
        if "expect" in action and frame.text != action["expect"]:
            raise ValueError("Old shape text differs from guard")
        literal_replace(frame, action["old"], action["new"], action.get("style"))
    elif operation == "table_cell":
        cell = shape.table.cell(action["row"], action["col"])
        literal_replace(cell.text_frame, action["old"], action["new"], action.get("style"))
    elif operation == "image":
        swap_image(slide, shape, asset_path(action["path"], assets))
    elif operation == "chart_data":
        edit_chart(presentation, shape, action)
    else:
        raise ValueError(f"Unsupported edit {operation}")


def compare(before, after):
    by_id = lambda pages: {page["slide_id"]: page for page in pages}
    original, revised = by_id(before), by_id(after)
    entries = []
    for slide_id in sorted(original.keys() | revised.keys()):
        older, newer = original.get(slide_id), revised.get(slide_id)
        if older is None or newer is None:
            entries.append({"slide_id": slide_id, "before": older and older["page"],
                            "after": newer and newer["page"], "change": "removed" if newer is None else "inserted"})
            continue
        a = {s["id"]: s for s in older["shapes"]}
        b = {s["id"]: s for s in newer["shapes"]}
        shapes = [key for key in sorted(a.keys() | b.keys()) if a.get(key) != b.get(key)]
        notes = older["notes"] != newer["notes"]
        layout = older["layout"] != newer["layout"]
        if shapes or notes or layout or older["page"] != newer["page"]:
            entries.append({"slide_id": slide_id, "before": older["page"], "after": newer["page"],
                            "shape_ids": shapes, "notes_changed": notes, "layout_changed": layout})
    return entries


def patch(source, plan, out, assets, index, export=True):
    source, out, assets = Path(source).resolve(), Path(out).resolve(), Path(assets).resolve()
    if source == out / "deck.pptx":
        raise ValueError("Destination would overwrite the input deck")
    out.mkdir(parents=True, exist_ok=True)
    base_hash = digest(source)
    expected = plan.get("source_sha256")
    if expected and expected != base_hash:
        raise ValueError("Edit plan refers to a different version of the deck")
    deck = Presentation(source)
    before = inspect(deck)
    lookup = evidence_lookup(index)
    issues = []
    actions = []
    for action in plan["edits"]:
        evidence = [{**item, "audit": audit(item, lookup)} for item in action.get("evidence", [])]
        issues.extend(item["audit"] for item in evidence if item["audit"] not in
                      {"matched excerpt", "visual verification declared"})
        apply_action(deck, action, assets)
        actions.append({**action, "evidence": evidence})
    if "slide_count" in plan and plan["slide_count"] != len(deck.slides):
        raise ValueError("Resulting slide count differs from the task")
    if not deck.slides:
        raise ValueError("The edit would remove every slide")
    with TemporaryDirectory(dir=out) as directory:
        candidate = Path(directory) / "edited.pptx"
        deck.save(candidate)
        after = inspect(Presentation(candidate))
        differences = compare(before, after)
        if native_parts(source) != native_parts(candidate):
            issues.append("Master/layout/theme bytes changed. Inspect the affected native structures.")
        if not differences and actions:
            issues.append("The saved slides show no effective change")
        output = out / "deck.pptx"
        candidate.replace(output)
    record = {"case_id": plan.get("case_id"), "source_sha256": base_hash, "output_sha256": digest(output),
              "page_diff": differences, "actions": actions, "issues": issues,
              "master_layout_theme_bytes_preserved": native_parts(source) == native_parts(output),
              "status": "editable_ready"}
    write_json(out / "edit-report.json", record)
    if export:
        record["render"] = render(output, out)
        issues.extend(record["render"]["issues"])
    record["status"] = "partial" if issues or not export else "ready_for_visual_review"
    write_json(out / "edit-report.json", record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspection = commands.add_parser("inspect")
    inspection.add_argument("source")
    inspection.add_argument("--out", required=True)
    edit = commands.add_parser("patch")
    edit.add_argument("source")
    edit.add_argument("plan")
    edit.add_argument("--out", required=True)
    edit.add_argument("--assets", default="/app/work")
    edit.add_argument("--index")
    edit.add_argument("--no-export", action="store_true")
    args = parser.parse_args()
    if args.command == "inspect":
        write_json(args.out, {"source_sha256": digest(args.source),
                              "pages": inspect(Presentation(args.source))})
        return
    report = patch(args.source, read_json(args.plan), args.out, args.assets,
                   read_json(args.index) if args.index else {"sources": {}}, not args.no_export)
    print(json.dumps({"status": report["status"], "changed_pages": len(report["page_diff"])}))


if __name__ == "__main__":
    main()
