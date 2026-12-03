"""Build a source-traceable single-page graphical abstract or apply guarded SVG edits."""
import argparse
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import math
from pathlib import Path
import re
import shutil
import tempfile
import textwrap
import unicodedata
import xml.etree.ElementTree as ET

from source_index import audit, compact, dump
from result import read_json
from vector import inspect_svg, render

NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
W = 1160
INK, MUTED, ACCENT = "#152c3f", "#506579", "#14796d"
PALETTE = ("#8ca1b2", "#14796d", "#b76835", "#6a578c")
HEADINGS = {"en": ("Question", "Method", "Principal finding", "Conclusion"),
            "zh": ("研究问题", "研究方法", "核心结果", "结论")}
REQUIRED = ("question", "methods", "finding", "conclusion")


def svg(parent, name, text=None, **attrs):
    item = ET.SubElement(parent, f"{{{NS}}}{name}", {k.replace("_", "-"): str(v) for k, v in attrs.items()})
    item.text = text
    return item


def chars_width(text):
    return sum(1.0 if unicodedata.east_asian_width(char) in "WF" else .58 for char in text)


def lines_for(text, width, size):
    chunks = re.findall(r"[A-Za-z\d][A-Za-z\d./%+–-]*|[^\s]|\s+", str(text).strip())
    lines, line = [], ""
    for token in chunks:
        if line.strip() and chars_width(line + token)*size > width:
            if token in "，。；：、）】》,.);:":
                insert = line.rstrip()[-1:]
                lines.append(line.rstrip()[:-1])
                line = insert + token
                continue
            lines.append(line.strip())
            line = ""
        if chars_width(token)*size > width:
            divided = textwrap.wrap(token, width=max(1, int(width / size / .58)))
            lines.extend(divided[:-1])
            token = divided[-1]
        line += token
    return [part for part in (*lines, line.strip()) if part]


def add_text(parent, label, x, top, width, size=20, color=INK, bold=False, prefix=None, max_lines=None):
    lines = lines_for(label, width, size)
    if max_lines and len(lines) > max_lines:
        raise ValueError(f"{prefix or label!r} needs {len(lines)} lines; shorten the displayed text and preserve full text in its evidence")
    for idx, line in enumerate(lines):
        attrs = {} if prefix is None else {"id": f"{prefix}-line-{idx+1}"}
        svg(parent, "text", line, x=x, y=top+size+idx*size*1.27, font_size=size,
            fill=color, font_weight="700" if bold else "400", **attrs)
    return len(lines) * size * 1.27


def quantity(value, identifier):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"Non-numeric value: {identifier}") from None
    if not number.is_finite() or not math.isfinite(float(number)):
        raise ValueError(f"Non-finite value: {identifier}")
    return number


def check_model(model, index):
    model = deepcopy(model)
    if not model.get("title") or model.get("lang", "zh") not in HEADINGS:
        raise ValueError("Provide a title and a supported lang (zh/en)")
    claims = []
    for name in REQUIRED:
        block = model.get(name)
        if block is None and name != "methods":
            continue
        if name == "methods":
            if not isinstance(block, list):
                raise ValueError("methods must be an array, possibly empty")
            if len(block) > 4:
                raise ValueError("Choose up to four method stages and retain full detail in source evidence")
            claims.extend(block)
        else:
            claims.append(block)
    metric_ids = set()
    for metric in model.get("metrics", []):
        if not metric.get("id") or metric["id"] in metric_ids:
            raise ValueError("Use one stable ID per quantitative comparison")
        metric_ids.add(metric["id"])
        points = metric["points"]
        if not 2 <= len(points) <= 4 or len({p["group"] for p in points}) != len(points):
            raise ValueError(f"Comparison must have 2–4 distinct source-defined group labels: {metric['id']}")
        if not metric.get("label") or "unit" not in metric:
            raise ValueError("Comparison label and unit are required")
        values = [quantity(p["value"], p["id"]) for p in points]
        basis = metric.get("basis", "direct")
        if basis not in ("ratio", "direct"):
            raise ValueError(f"Unknown comparison basis: {metric['id']}")
        metric["encoding"] = ("bar" if basis == "ratio" and max(values) > 0 and min(values) >= 0 else "direct-value")
        for point in points:
            for quantity_key in ("value", "source_text"):
                if quantity_key not in point:
                    raise ValueError(f"Missing {quantity_key} for {point['id']}")
            point.setdefault("source_label", point["group"])
            evidence = []
            for ref in point.get("sources", []):
                if isinstance(ref, dict):
                    evidence.append(ref.get("quote") or (ref.get("visual") or {}).get("observation") or "")
            if not any(compact(point["source_label"]) in compact(excerpt)
                       and compact(point["source_text"]) in compact(excerpt) for excerpt in evidence):
                raise ValueError(f"Each comparison point needs one excerpt with its group and original quantity: {point['id']}")
            point["parameters"] = [{"value": point["value"], "unit": metric["unit"], "source_text": point["source_text"]}]
            claims.append(point)
    if len(model.get("metrics", [])) > 2:
        raise ValueError("Choose the one or two comparisons that support the main finding")
    used = set()
    reserved = {"page", "title", "question", "methods", "finding", "conclusion", "chart", "layout", "scope"}
    for claim in claims:
        identifier = claim["id"]
        if identifier in used or identifier in reserved or identifier.startswith("layer-") or re.search(r"-line-\d+$", identifier) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", identifier):
            raise ValueError(f"Invalid or duplicate claim ID: {identifier}")
        if "group" not in claim and not claim.get("text"):
            raise ValueError(f"Missing displayed text: {identifier}")
        if not any(isinstance(ref, dict) and (ref.get("quote") or ref.get("visual")) for ref in claim.get("sources", [])):
            raise ValueError(f"Use a checked quote or recorded visual observation for {identifier}")
        used.add(identifier)
    if len(reserved & metric_ids) or metric_ids & used or any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", x) or x.startswith("layer-") or re.search(r"-line-\d+$", x) for x in metric_ids):
        raise ValueError("Comparison IDs must be stable and distinct from other object IDs")
    if not claims:
        raise ValueError("No source-supported content for a graphic")
    report = audit({"nodes": claims}, index, strict=False)
    return model, report


def group_for(parent, claim):
    return svg(parent, "g", id=claim["id"], data_source_refs=" ".join(
        ref["ref"] if isinstance(ref, dict) else ref for ref in claim["sources"]))


def metrics_height(metrics):
    return sum(55 + len(m["points"])*36 for m in metrics)


def diagram(model, path):
    stacked = model.get("layout") == "stacked"
    lang = model.get("lang", "zh")
    heads = HEADINGS[lang]
    blank = "Insufficient evidence" if lang == "en" else "材料未说明"
    title_height = 34*1.27*len(lines_for(model["title"], W-112, 34))
    panels_top = 88 + title_height
    columns = ((45, 320), (383, 320), (721, 394))
    if stacked:
        columns = ((45, 1070),)*3
    records = (model.get("question"), model.get("methods", []), model.get("finding"))
    panel_heights = []
    for i, (payload, (_, wide)) in enumerate(zip(records, columns)):
        room = wide-60
        if i == 1:
            count = sum(20*1.27*len(lines_for(step["text"], room-27, 20))+18 for step in payload)
            raw = count if payload else 25
        else:
            txt = payload["text"] if payload else blank
            raw = 20*1.27*len(lines_for(txt, room, 20))
        if i == 2:
            raw += metrics_height(model.get("metrics", []))
        panel_heights.append(max(148, int(math.ceil(raw))+82))
    if not stacked:
        panel_heights[:] = [max(panel_heights)]*3
    after_panels = panels_top + (sum(panel_heights)+36 if stacked else max(panel_heights)) + 18
    conclusion = model.get("conclusion")
    conclusion_text = conclusion["text"] if conclusion else blank
    conclusion_height = 65 + math.ceil(22*1.27*len(lines_for(conclusion_text, W-152, 22)))
    height = int(math.ceil(after_panels + conclusion_height + 42))
    raw_width = float(model.get("export_width_mm", 183))
    if not math.isfinite(raw_width) or not 50 <= raw_width <= 450 or height > 1550:
        raise ValueError("Page/physical width out of bounds; shorten labels or use the requested layout in an SVG editor")
    root = ET.Element(f"{{{NS}}}svg", {"viewBox": f"0 0 {W} {height}", "width": f"{raw_width:.6f}mm",
        "height": f"{raw_width*height/W:.6f}mm", "font-family": model.get("font_family",
        "Noto Sans CJK SC, Microsoft YaHei, DejaVu Sans, sans-serif"), "role": "img"})
    svg(root, "title", model["title"])
    svg(root, "desc", "Editable graphical abstract with element sources.")
    svg(root, "rect", x=0, y=0, width=W, height=height, fill="#ffffff")
    title_layer = svg(root, "g", id="layer-title")
    svg(title_layer, "rect", x=45, y=41, width=48, height=5, rx=2.5, fill=ACCENT)
    add_text(title_layer, model["title"], 45, 60, W-90, 34, bold=True, prefix="title", max_lines=3)
    y = panels_top
    for i, ((x, wide), high, payload) in enumerate(zip(columns, panel_heights, records)):
        layer = svg(root, "g", id=f"layer-{REQUIRED[i]}")
        svg(layer, "rect", x=x, y=y, width=wide, height=high, rx=16,
            fill="#f1f8f5" if i == 2 else "#f6f8fb", stroke="#d7e1e6", stroke_width=1.5)
        add_text(layer, heads[i], x+28, y+20, wide-56, 21, color=ACCENT, bold=True)
        top = y+60
        if i == 1 and payload:
            for idx, step in enumerate(payload, 1):
                g = group_for(layer, step)
                svg(g, "circle", cx=x+36, cy=top+14, r=5.5, fill=ACCENT)
                top += add_text(g, step["text"], x+55, top, wide-84, 20,
                                prefix=step["id"], max_lines=4)+18
        elif i != 1 and payload:
            g = group_for(layer, payload)
            top += add_text(g, payload["text"], x+28, top, wide-56, 20, prefix=payload["id"], max_lines=5)
        else:
            add_text(layer, blank, x+28, top, wide-56, 20, color=MUTED)
        if i == 2:
            for metric in model.get("metrics", []):
                top = render_metric(layer, metric, x+28, top+17, wide-56)
        if stacked:
            y += high + 18
    strip = svg(root, "g", id="layer-conclusion")
    svg(strip, "rect", x=45, y=after_panels, width=W-90, height=conclusion_height, rx=15, fill="#e8f3f0")
    add_text(strip, heads[3], 76, after_panels+15, W-152, 19, color=ACCENT, bold=True)
    element = group_for(strip, conclusion) if conclusion else strip
    add_text(element, conclusion_text, 76, after_panels+44, W-152, 22, bold=True,
             prefix=conclusion["id"] if conclusion else None, max_lines=4)
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return {"view_box": [W, height], "physical_mm": [raw_width, raw_width*height/W],
            "section_support": {key: bool(model.get(key)) for key in REQUIRED},
            "numeric_encoding": {metric["id"]: metric["encoding"] for metric in model.get("metrics", [])}}


def render_metric(parent, metric, x, y, width):
    layer = svg(parent, "g", id=metric["id"])
    svg(layer, "line", x1=x, x2=x+width, y1=y, y2=y, stroke="#c1d7d0", stroke_width=1.1)
    top = y + 8 + add_text(layer, metric["label"], x, y+7, width, 17, color=MUTED, bold=True,
                           prefix=metric["id"], max_lines=1)
    working = width-102
    upper = max(quantity(p["value"], p["id"]) for p in metric["points"])
    for i, point in enumerate(metric["points"]):
        element = group_for(layer, point)
        val = quantity(point["value"], point["id"])
        unit = metric["unit"]
        amount = str(point["value"]) + (unit if unit in ("%", "‰") else (" "+unit if unit else ""))
        displayed = point.get("label", point["group"])
        add_text(element, displayed, x, top, working if metric["encoding"] == "bar" else width*.6, 15,
                 prefix=point["id"], max_lines=1)
        svg(element, "text", amount, x=x+width, y=top+15, font_size=15, fill=INK,
            font_weight="700", text_anchor="end", id=point["id"]+"-amount")
        if metric["encoding"] == "bar":
            svg(element, "rect", x=x, y=top+20, width=working, height=4, rx=2, fill="#dce7e5")
            if val:
                svg(element, "rect", x=x, y=top+20, width=f"{working*float(val/upper):.3f}", height=4,
                    rx=2, fill=PALETTE[i], data_value=str(point["value"]), data_scale="zero to within-metric maximum")
        top += 36
    return top


def build(model_path, index_path, out, dpi):
    model, report = check_model(read_json(model_path), read_json(index_path))
    out.mkdir(parents=True, exist_ok=True)
    dump(out / "source-audit.json", report)
    if not report["ok"]:
        raise ValueError("Evidence audit failed: " + "; ".join(report["errors"][:8]))
    with tempfile.TemporaryDirectory(dir=out) as temp:
        staged = Path(temp)
        fig = staged / "graphical-abstract.svg"
        check = diagram(model, fig)
        check.update(inspect_svg(fig))
        check.update(render(fig, staged / "graphical-abstract", dpi))
        dump(staged / "export-check.json", check)
        dump(staged / "figure-model.json", model)
        for file in staged.iterdir():
            shutil.move(file, out / file.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("build", "edit"):
        sub = modes.add_parser(mode)
        sub.add_argument("source", type=Path)
        sub.add_argument("instruction", type=Path)
        sub.add_argument("output", type=Path)
        sub.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    if not 36 <= args.dpi <= 1200:
        parser.error("--dpi must be in 36..1200")
    if args.mode == "build":
        build(args.source, args.instruction, args.output, args.dpi)
    else:
        from svg_edit import apply
        dst = args.output / "graphical-abstract.svg"
        result = apply(args.source, read_json(args.instruction), dst)
        result.update(inspect_svg(dst))
        result.update(render(dst, dst.with_suffix(""), args.dpi))
        dump(args.output / "edit-check.json", result)


if __name__ == "__main__":
    main()
