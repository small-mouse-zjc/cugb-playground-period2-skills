"""Render source-mapped diagram geometry as editable SVG, without third-party packages."""
import argparse
import json
from math import hypot
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
INK = "#243449"
COLORS = {"neutral": "#526477", "blue": "#1f6087", "teal": "#176963",
          "rust": "#953f30", "plum": "#694a82"}
DIRECTED = {"directed", "activate", "inhibit", "transport", "transform", "sequence", "flow"}
ENDS = {"directed": "arrow", "activate": "arrow", "inhibit": "bar",
        "transport": "arrow", "transform": "arrow", "sequence": "arrow", "flow": "arrow"}

def el(parent, tag, value=None, **attributes):
    element = ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attributes.items()})
    element.text = value
    return element

def element_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", value):
        raise ValueError(f"Invalid SVG element id: {value!r}")
    return value

def text(parent, x, y, value, size=16, **attrs):
    if isinstance(value, str):
        value = value.splitlines() or [""]
    block = el(parent, "text", x=x, y=y, font_size=size, **attrs)
    for i, line in enumerate(value):
        el(block, "tspan", line, x=x, dy=0 if i == 0 else round(size*1.23, 2))
    return block

def box_within(x, y, w, h, width, height):
    if min(x, y) < 0 or w <= 0 or h <= 0 or x+w > width or y+h > height:
        raise ValueError("Box geometry falls outside canvas")

def draw_tip(parent, coordinates, kind, color, stroke_width):
    if kind not in ENDS:
        return
    x, y = coordinates[-1]
    previous = next(((a, b) for a, b in reversed(coordinates[:-1]) if (a, b) != (x, y)), None)
    if previous is None:
        raise ValueError("A directed edge must have a nonzero final direction")
    dx, dy = x-previous[0], y-previous[1]
    distance = hypot(dx, dy)
    ux, uy = dx/distance, dy/distance
    nx, ny = -uy, ux
    size = max(8, stroke_width*4.2)
    def point(back, side):
        return f"{x-back*ux+side*nx:.3f},{y-back*uy+side*ny:.3f}"
    tip = ENDS[kind]
    if tip == "arrow":
        el(parent, "polygon", points=" ".join((point(1, 0), point(size, size*.46),
                                                point(size, -size*.46))),
           fill=color, data_tip=tip)
    else:
        el(parent, "polyline", points=" ".join((point(1.5, size*.53), point(1.5, -size*.53))),
           stroke=color, stroke_width=max(1.5, stroke_width), fill="none", data_tip=tip)

def render(spec, filename):
    width, height = spec.get("canvas", [1200, 680])
    box_within(0, 0, width, height, width, height)
    root = ET.Element("svg", {"xmlns": SVG, "viewBox": f"0 0 {width} {height}",
                             "width": str(spec.get("width", width)), "height": str(spec.get("height", height)),
                             "font-family": spec.get("font_family", "DejaVu Sans, sans-serif"),
                             "fill": INK, "role": "img"})
    el(root, "title", spec["title"])
    el(root, "desc", spec.get("description", ""))
    el(root, "rect", x=0, y=0, width=width, height=height, fill=spec.get("background", "#ffffff"))
    if spec.get("show_title", True):
        text(root, 28, 34, spec["title"], 23, font_weight="700")
    used = set()
    def item_group(parent, item):
        eid = element_id(item["id"])
        if eid in used or eid.startswith(("layer-", "tip-")):
            raise ValueError(f"Duplicate or reserved element id: {eid}")
        used.add(eid)
        group = el(parent, "g", id=eid)
        if item.get("evidence_id"):
            group.set("data-evidence-id", item["evidence_id"])
        return group

    boundaries = el(root, "g", id="layer-boundaries")
    for area in spec.get("areas", []):
        x, y, w, h = area["box"]
        box_within(x, y, w, h, width, height)
        group = item_group(boundaries, area)
        el(group, "rect", x=x, y=y, width=w, height=h, rx=10, fill=area.get("fill", "#f1f6fa"),
           stroke="#8798aa", stroke_width=1.3)
        text(group, x+14, y+24, area["label"], 15, font_weight="700")

    edges = el(root, "g", id="layer-edges")
    edge_labels = []
    known_nodes = {n["id"] for n in spec["nodes"]}
    for line in spec.get("edges", []):
        if line["from"] not in known_nodes or line["to"] not in known_nodes:
            raise ValueError("Edge endpoint is not a defined node")
        kind = line["kind"]
        if kind not in DIRECTED | {"association", "binding", "connection", "none"}:
            raise ValueError(f"Unknown edge type: {kind}")
        coords = line["points"]
        if len(coords) < 2 or any(not (0 <= x <= width and 0 <= y <= height) for x, y in coords):
            raise ValueError("Edge needs at least two on-canvas routing points")
        color = line.get("color", "neutral")
        group = item_group(edges, line)
        group.set("data-relation", f"{line['from']} {kind} {line['to']}")
        stroke_width = line.get("stroke_width", 2.2)
        attrs = {"stroke": COLORS[color], "stroke_width": stroke_width, "fill": "none"}
        if line.get("dashed"):
            attrs["stroke_dasharray"] = "6 5"
        el(group, "polyline", points=" ".join(f"{x},{y}" for x, y in coords), **attrs)
        draw_tip(group, coords, kind, COLORS[color], stroke_width)
        if line.get("label") and line.get("label_at"):
            edge_labels.append(line)
    nodes = el(root, "g", id="layer-nodes")
    for node in spec["nodes"]:
        x, y, w, h = node["box"]
        box_within(x, y, w, h, width, height)
        group = item_group(nodes, node)
        el(group, "rect", x=x, y=y, width=w, height=h, rx=node.get("radius", 8),
           stroke=COLORS[node.get("color", "neutral")], stroke_width=1.6, fill=node.get("fill", "#ffffff"))
        labels = node["label"] if isinstance(node["label"], list) else node["label"].splitlines()
        size = node.get("font_size", 16)
        if len(labels)*size*1.23 > h-6:
            raise ValueError(f"Too many lines for node {node['id']}")
        text(group, x+w/2, y+h/2+size*.34-(len(labels)-1)*size*.615, labels, size, text_anchor="middle")

    labels = el(root, "g", id="layer-labels")
    for line in edge_labels:
        x, y = line["label_at"]
        text(labels, x, y, line["label"], 13, text_anchor="middle",
             paint_order="stroke", stroke="#ffffff", stroke_width=3, fill=INK)
    for label in spec.get("labels", []):
        group = item_group(labels, label)
        text(group, *label["at"], label["text"], label.get("size", 15))
    for legend in spec.get("legend", []):
        x, y = legend["at"]
        color = legend.get("color", "neutral")
        kind = legend["kind"]
        attrs = {"stroke": COLORS[color], "stroke_width": 2.2}
        if legend.get("dashed"):
            attrs["stroke_dasharray"] = "6 5"
        el(labels, "line", x1=x, y1=y-4, x2=x+38, y2=y-4, **attrs)
        draw_tip(labels, [(x, y-4), (x+38, y-4)], kind, COLORS[color], 2.2)
        text(labels, x+48, y, legend["label"], 13)
    filename.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(filename, encoding="utf-8", xml_declaration=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    render(json.loads(args.spec.read_text(encoding="utf-8-sig")), args.svg)

if __name__ == "__main__":
    main()
