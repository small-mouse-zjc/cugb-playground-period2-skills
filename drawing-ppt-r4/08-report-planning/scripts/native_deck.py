"""Compose evidence-led academic slides in a native PPTX/POTX template."""

import argparse
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import PP_PLACEHOLDER as PH
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Pt

from office_qa import render
from source_evidence import audit, digest, evidence_lookup, read_json, write_json


TITLES = {PH.TITLE, PH.CENTER_TITLE, PH.VERTICAL_TITLE}
BODIES = {PH.OBJECT, PH.BODY, PH.SUBTITLE, PH.VERTICAL_OBJECT, PH.VERTICAL_BODY}
VISUALS = {PH.PICTURE, PH.CHART, PH.TABLE, PH.BITMAP}


def open_template(path):
    if Path(path).suffix.lower() != ".potx":
        return Presentation(path)
    with TemporaryDirectory() as directory:
        copy = Path(directory) / "template.pptx"
        with ZipFile(path) as source, ZipFile(copy, "w", ZIP_DEFLATED) as target:
            for name in source.namelist():
                body = source.read(name)
                if name == "[Content_Types].xml":
                    body = body.replace(b"presentationml.template.main+xml",
                                        b"presentationml.presentation.main+xml")
                target.writestr(name, body)
        return Presentation(copy)


def kind(shape):
    return shape.placeholder_format.type


def box(shape):
    values = [shape.left, shape.top, shape.width, shape.height]
    if all(v is not None for v in values) and min(values[2:]) > 0:
        return tuple(values)
    return None


def layouts(deck):
    for master, item in enumerate(deck.slide_masters):
        for index, layout in enumerate(item.slide_layouts):
            yield master, index, layout


def inspect(path):
    deck = open_template(path)
    return {"source_sha256": digest(path), "canvas_emu": [deck.slide_width, deck.slide_height],
            "layouts": [{"master": m, "layout": i, "name": layout.name,
                         "part": str(layout.part.partname),
                         "slots": [{"idx": shape.placeholder_format.idx,
                                    "type": kind(shape).name, "box_emu": box(shape)}
                                   for shape in layout.placeholders]}
                        for m, i, layout in layouts(deck)]}


def layout_for(deck, page):
    options = list(layouts(deck))
    if "layout" in page:
        selector = page["layout"]
        if isinstance(selector, list):
            found = [it for it in options if list(it[:2]) == selector]
        else:
            found = [it for it in options if selector in (it[2].name, str(it[2].part.partname))]
        if len(found) != 1:
            raise ValueError(f"Layout missing or ambiguous: {selector}")
        return found[0][2]
    def rank(entry):
        _, _, layout = entry
        kinds = [kind(s) for s in layout.placeholders if box(s)]
        score = 20 * any(k in TITLES for k in kinds)
        if page["role"] == "cover":
            return score + 16 * (PH.CENTER_TITLE in kinds) + 11 * (PH.SUBTITLE in kinds)
        title_positions = [box(s)[1] for s in layout.placeholders if kind(s) in TITLES and box(s)]
        if title_positions and min(title_positions) > deck.slide_height * .33:
            score -= 30
        score += 12 * any(k in BODIES for k in kinds) - 14 * (PH.CENTER_TITLE in kinds)
        score -= 8 * any(k in (PH.VERTICAL_TITLE, PH.VERTICAL_BODY, PH.VERTICAL_OBJECT) for k in kinds)
        if page.get("visual"):
            score += 8 * (sum(k in BODIES or k in VISUALS for k in kinds) >= 2)
            score += 10 * any(k in VISUALS for k in kinds)
        else:
            score -= 5 * any(k in VISUALS for k in kinds)
        if not page.get("visual"):
            score -= 2 * max(0, sum(k in BODIES for k in kinds) - 1)
        return score
    return max(options, key=rank)[2]


def write_shape(shape, paragraphs, size=None):
    frame = shape.text_frame
    frame.clear()
    if size is not None:
        frame.word_wrap = True
        frame.auto_size = MSO_AUTO_SIZE.NONE
    for index, entry in enumerate(paragraphs):
        line = entry if isinstance(entry, dict) else {"text": str(entry)}
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = line["text"]
        if "level" in line:
            paragraph.level = line["level"]
        point_size = line.get("pt", size)
        if point_size is not None:
            paragraph.font.size = Pt(point_size)
    return shape


def shape_text(text):
    return text["text"] if isinstance(text, dict) else str(text)


def asset_path(value, root):
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Missing asset or outside --assets: {value}")
    return path


def scaled_image(container, image_size):
    x, y, width, height = container
    iw, ih = image_size
    scale = min(width / iw, height / ih)
    w, h = round(iw * scale), round(ih * scale)
    return x + (width - w) // 2, y + (height - h) // 2, w, h


def add_visual(slide, visual, area, assets):
    if visual["kind"] == "image":
        from PIL import Image
        path = asset_path(visual["path"], assets)
        with Image.open(path) as image:
            coords = scaled_image(area, image.size)
        return slide.shapes.add_picture(str(path), *coords)
    if visual["kind"] == "table":
        rows = visual["rows"]
        if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
            raise ValueError("Table requires a rectangular nonempty rows array")
        frame = slide.shapes.add_table(len(rows), len(rows[0]), *area)
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                frame.table.cell(i, j).text = str(value)
        return frame
    if visual["kind"] in {"bar", "line"}:
        data = CategoryChartData()
        labels = list(map(str, visual["categories"]))
        data.categories = labels
        for item in visual["series"]:
            values = item["values"]
            if len(values) != len(labels) or any(
                    isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v)
                    for v in values):
                raise ValueError("Chart series must have the same length as categories and finite numeric values")
            data.add_series(item["name"], values)
        chart_type = XL_CHART_TYPE.COLUMN_CLUSTERED if visual["kind"] == "bar" else XL_CHART_TYPE.LINE_MARKERS
        frame = slide.shapes.add_chart(chart_type, *area, data)
        frame.chart.has_legend = len(visual["series"]) > 1
        if visual.get("unit"):
            axis = frame.chart.value_axis
            axis.has_title = True
            axis.axis_title.text_frame.text = visual["unit"]
        return frame
    raise ValueError(f"Unknown visual type: {visual['kind']}")


def boxes_overlap(a, b):
    return min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0]) and min(a[1] + a[3], b[1] + b[3]) > max(a[1], b[1])


def slide_notes(page, evidence):
    parts = [page.get("notes", "").strip()]
    if page.get("seconds") is not None:
        parts.append(f"预计 {page['seconds']} 秒")
    if page.get("transition"):
        parts.append("过渡  " + page["transition"])
    if page.get("qualification"):
        parts.append("范围  " + page["qualification"])
    if evidence:
        parts.append("出处  " + " / ".join(
            f"{item['source']} {', '.join(item['loc']) if isinstance(item['loc'], list) else item['loc']}"
            for item in evidence if item.get("source") and item.get("loc")))
    return "\n".join(part for part in parts if part)


def fill_page(deck, layout, page, assets):
    sw, sh = int(deck.slide_width), int(deck.slide_height)
    slide = deck.slides.add_slide(layout)
    title = slide.shapes.title
    warnings = []
    if title is None:
        title = slide.shapes.add_textbox(round(sw * .07), round(sh * .06),
                                        round(sw * .86), round(sh * .11))
        warnings.append("Layout lacks native title slot")
    claim = page["claim"]
    write_shape(title, [claim], page.get("title_pt", None if title.is_placeholder else 28))
    valid_slots = [shape for shape in slide.placeholders if box(shape)]
    body = next((shape for shape in valid_slots if kind(shape) in BODIES and shape.has_text_frame), None)
    if page.get("body_idx") is not None:
        body = slide.placeholders[page["body_idx"]]
        if not body.has_text_frame or body is title:
            raise ValueError("body_idx must identify a separate editable text slot")
    body_box = box(body) if body is not None else None
    visual = page.get("visual")
    visual_box = None
    if visual:
        candidates = [shape for shape in valid_slots if kind(shape) in VISUALS | BODIES]
        if page.get("visual_idx") is not None:
            candidates = [slide.placeholders[page["visual_idx"]]]
        for candidate in candidates:
            candidate_box = box(candidate)
            if (candidate_box and (body_box is None or candidate_box != body_box)
                    and (body_box is None or not boxes_overlap(body_box, candidate_box))):
                visual_box = candidate_box
                break
        if visual_box is None:
            x, y, w, h = body_box or (round(sw * .08), round(sh * .24), round(sw * .84), round(sh * .63))
            wide = w >= h
            if wide and page.get("body"):
                split = round(w * .43)
                body_box = (x, y, split, h)
                visual_box = (x + split + w // 30, y, w - split - w // 30, h)
            elif page.get("body"):
                split = round(h * .34)
                body_box = (x, y, w, split)
                visual_box = (x, y + split + h // 30, w, h - split - h // 30)
            else:
                visual_box = (x, y, w, h)
            warnings.append("Dedicated visual slot unavailable; adapted content region")
        if visual.get("box"):
            visual_box = tuple(round(value * scale) for value, scale in zip(visual["box"], (sw, sh, sw, sh)))
        caption = visual.get("caption")
        if caption:
            reserve = min(round(sh * .07), visual_box[3] // 4)
            caption_box = (visual_box[0], visual_box[1] + visual_box[3] - reserve,
                           visual_box[2], reserve)
            visual_box = (*visual_box[:3], visual_box[3] - reserve)
            write_shape(slide.shapes.add_textbox(*caption_box), [caption], page.get("caption_pt", 12))
        evidence_shape = add_visual(slide, visual, visual_box, assets)
    else:
        evidence_shape = None
    if page.get("body"):
        if body_box is None:
            _, ty, _, th = box(title)
            y = max(round(sh * .25), ty + th + round(sh * .04))
            body_box = (round(sw * .08), y, round(sw * .84), round(sh * .84) - y)
            warnings.append("Layout lacks native body slot")
        if body is None:
            body = slide.shapes.add_textbox(*body_box)
        elif body_box != box(body):
            body.left, body.top, body.width, body.height = body_box
        write_shape(body, page["body"], page.get("body_pt", None if body.is_placeholder else 18))
    source_notes = slide_notes(page, page.get("evidence", []))
    frame = slide.notes_slide.notes_text_frame
    if frame is not None:
        frame.text = source_notes
    else:
        warnings.append("Template notes slide has no body placeholder")
    for shape in slide.shapes:
        rect = box(shape)
        if rect and (min(rect[0:2]) < 0 or rect[0] + rect[2] > sw + 100 or rect[1] + rect[3] > sh + 100):
            warnings.append(f"Shape {shape.shape_id} exceeds canvas")
    return {"layout": str(layout.part.partname), "layout_name": layout.name,
            "master": str(layout.slide_master.part.partname),
            "title_slot": title.placeholder_format.idx if title.is_placeholder else None,
            "body_slot": body.placeholder_format.idx if body is not None and body.is_placeholder else None,
            "visual_shape_id": evidence_shape.shape_id if evidence_shape is not None else None,
            "notes": source_notes, "warnings": warnings}


def validate_plan(plan, index, mode):
    pages = plan["slides"]
    if not isinstance(pages, list) or not pages:
        raise ValueError("Plan must include at least one slide")
    count = plan.get("slide_count")
    if count is not None and count != len(pages):
        raise ValueError(f"Fixed count is {count}, but plan has {len(pages)} slides")
    limit = plan.get("max_slides")
    if limit is not None and len(pages) > limit:
        raise ValueError(f"Plan exceeds page limit {limit}")
    ids = [page["id"] for page in pages]
    if len(set(ids)) != len(ids):
        raise ValueError("Slide IDs must be unique")
    lookup = evidence_lookup(index)
    issues = list(index.get("issues", []))
    mapped = []
    for i, page in enumerate(pages, 1):
        if not page.get("claim", "").strip() or not page.get("role"):
            raise ValueError(f"Slide {i} requires a role and claim")
        evidence = page.get("evidence", [])
        if not evidence and page["role"] not in {"cover", "agenda", "section", "questions"}:
            issues.append(f"Slide {i} has no evidence binding")
        if not page.get("notes", "").strip():
            issues.append(f"Slide {i} has no speaker note")
        entries = [{**entry, "audit": audit(entry, lookup)} for entry in evidence]
        for entry in entries:
            if entry["audit"] not in {"matched excerpt", "visual verification declared"}:
                issues.append(f"Slide {i}: {entry['audit']}")
        visual = page.get("visual")
        if visual and not visual.get("caption"):
            issues.append(f"Slide {i} visual has no caption or figure/table identifier")
        mapped.append({"page": i, "id": page["id"], "role": page["role"], "claim": page["claim"],
                       "evidence": entries, "visible": [shape_text(s) for s in page.get("body", [])],
                       "visual": visual, "qualification": page.get("qualification"),
                       "seconds": page.get("seconds")})
    if mode == "talk":
        for key in ("audience", "goal", "duration_seconds"):
            if not plan.get(key):
                raise ValueError(f"Talk plan requires {key}")
        duration = plan["duration_seconds"]
        reserve = plan.get("reserve_seconds", 0)
        if duration <= 0 or reserve < 0 or reserve > duration:
            raise ValueError("Invalid talk duration or reserve")
        if any(not isinstance(p.get("seconds"), (float, int)) or p["seconds"] < 0 for p in pages):
            raise ValueError("Talk pages need explicit nonnegative seconds")
        spoken = sum(p["seconds"] for p in pages)
        if spoken + reserve > duration:
            issues.append(f"Talk uses {spoken + reserve} s including reserve, exceeding {duration} s")
        for question in plan.get("qa", []):
            if question.get("slide_id") not in ids or not question.get("answer") or not question.get("evidence"):
                issues.append("Q&A needs an existing slide ID and evidence-bound answer")
            for item in question.get("evidence", []):
                if audit(item, lookup) not in {"matched excerpt", "visual verification declared"}:
                    issues.append(f"Q&A has unverified evidence: {question.get('question', '')}")
        if not plan.get("qa"):
            issues.append("Q&A rehearsal has no entries")
    return mapped, issues


def build(template, plan, index, output, assets, mode="paper", export=True):
    output = Path(output)
    assets = Path(assets)
    output.mkdir(parents=True, exist_ok=True)
    pages, issues = validate_plan(plan, index, mode)
    report = {"status": "building", "mode": mode, "case_id": plan.get("case_id"),
              "template": {"file": Path(template).name, "sha256": digest(template)},
              "pages": pages, "issues": issues, "uncertainty": plan.get("uncertainty", []),
              "changes": plan.get("changes", []), "outputs": {}}
    write_json(output / "build.json", report)
    try:
        deck = open_template(template)
        for entry in list(deck.slides._sldIdLst):
            deck.part.drop_rel(entry.rId)
            deck.slides._sldIdLst.remove(entry)
        for page, record in zip(plan["slides"], pages):
            layout = layout_for(deck, page)
            record.update(fill_page(deck, layout, page, assets))
        with TemporaryDirectory(dir=output) as directory:
            file = Path(directory) / "deck.pptx"
            deck.save(file)
            Presentation(file)
            file.replace(output / "deck.pptx")
        report["outputs"]["deck"] = "deck.pptx"
        write_json(output / "page-map.json", pages)
        report["outputs"]["page_map"] = "page-map.json"
        deliver_notes(output, report, pages)
        if mode == "talk":
            timing = {key: plan.get(key) for key in ("audience", "goal", "duration_seconds", "reserve_seconds", "qa")}
            timing["spoken_seconds"] = sum(page["seconds"] for page in pages)
            timing["page_seconds"] = [{"page": p["page"], "id": p["id"], "seconds": p["seconds"]} for p in pages]
            write_json(output / "rehearsal.json", timing)
            report["outputs"]["rehearsal"] = "rehearsal.json"
        report["status"] = "editable_ready"
        write_json(output / "build.json", report)
        if export:
            run = render(output / "deck.pptx", output)
            report["render"] = run
            if run["status"] == "rendered":
                report["outputs"]["pdf"] = run["pdf"]
                report["outputs"]["png"] = [p["path"] for p in run["pages"]]
            issues.extend(run["issues"])
        if any("exceeds canvas" in warning for page in pages for warning in page["warnings"]):
            issues.append("Some shapes exceed canvas; adjust indicated slots and render again")
        report["status"] = "partial" if issues or not export else "ready_for_visual_review"
    except Exception as exc:
        report["status"] = "partial" if report["outputs"].get("deck") else "failed"
        issues.append(f"{type(exc).__name__}: {exc}")
        raise
    finally:
        write_json(output / "build.json", report)
    return report


def deliver_notes(output, report, pages):
    text = "\n\n".join(f"## {p['page']}  {p['claim']}\n\n{p['notes']}" for p in pages)
    (output / "speaker-notes.md").write_text("# 讲者备注\n\n" + text + "\n", encoding="utf-8")
    report["outputs"]["speaker_notes"] = "speaker-notes.md"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect_cli = commands.add_parser("inspect")
    inspect_cli.add_argument("template")
    inspect_cli.add_argument("--out", required=True)
    build_cli = commands.add_parser("make")
    build_cli.add_argument("template")
    build_cli.add_argument("plan")
    build_cli.add_argument("--index", required=True)
    build_cli.add_argument("--out", required=True)
    build_cli.add_argument("--assets", default="/app/work")
    build_cli.add_argument("--mode", choices=["paper", "talk"], default="paper")
    build_cli.add_argument("--no-export", action="store_true")
    args = parser.parse_args()
    if args.command == "inspect":
        write_json(args.out, inspect(args.template))
        return
    result = build(args.template, read_json(args.plan), read_json(args.index), args.out,
                   args.assets, args.mode, not args.no_export)
    print(f"{result['status']}: {len(result['pages'])} slides")


if __name__ == "__main__":
    main()
