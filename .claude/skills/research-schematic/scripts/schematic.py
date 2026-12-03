"""Build an editable schematic from a source-reviewed graph; edit a supplied SVG."""
import argparse
from copy import deepcopy
from pathlib import Path
import math
import re
import shutil

import diagram_core as graph
import source_index
from vector import inspect_svg, render

KINDS = {
    "activate": ("#208172", "Positive effect"),
    "inhibit": ("#a33b3b", "Negative effect"),
    "flow": ("#1d618e", "Transfer"),
    "sequence": ("#47566d", "Sequence"),
    "association": ("#64707d", "Association"),
    "connection": ("#635487", "Connection"),
    "binding": ("#635487", "Binding"),
    "comparison": ("#975a26", "Comparison"),
}
NEUTRAL = {"association", "connection", "binding", "comparison"}
NAMES = {"association": "关联", "connection": "连接", "binding": "结合",
         "comparison": "比较", "activate": "促进", "inhibit": "抑制", "flow": "流转", "sequence": "先后"}
graph.PALETTE.update({kind: color for kind, (color, _) in KINDS.items()})
graph.ENDS.update({kind: "none" for kind in NEUTRAL})


def validate_model(spec):
    spec = deepcopy(spec)
    if not spec.get("title") or not spec.get("nodes"):
        raise ValueError("title and nodes are required")
    for key in ("groups", "edges"):
        spec.setdefault(key, [])
    node_ids = graph.checked_ids(spec["nodes"])
    group_ids = graph.checked_ids(spec["groups"])
    automatic_group = any(not node.get("group") for node in spec["nodes"])
    if automatic_group and "main-panel" not in group_ids:
        spec["groups"].append({"id": "main-panel", "label": "Main" if spec.get("lang") == "en" else "主体", "layout_only": True})
        group_ids.add("main-panel")
    all_ids = graph.checked_ids(spec["nodes"] + spec["groups"] + spec["edges"])
    if any(key.startswith("layer-") or re.search(r"-label-\d+$",key) for key in all_ids):
        raise ValueError("IDs with layer- prefixes or -label-N suffixes are reserved")
    for group in spec["groups"]:
        if not group.get("label"):
            raise ValueError(f"Group needs a visible label: {group['id']}")
    for node in spec["nodes"]:
        node.setdefault("group", "main-panel")
        if node["group"] not in group_ids or not node.get("label"):
            raise ValueError(f"Invalid group or empty label: {node['id']}")
        if node.get("kind", "node") not in ("node", "decision", "vessel", "complex"):
            raise ValueError(f"Unsupported node shape: {node['id']}")
        if node.get("value_label") and not node.get("parameters"):
            raise ValueError(f"Quantitative label needs source-bound parameters: {node['id']}")
        if not 11 <= node.get("font_size",17) <= 21:
            raise ValueError(f"Use an editable font size in 11..21: {node['id']}")
    seen_edges = set()
    for edge in spec["edges"]:
        if edge.get("kind") not in KINDS:
            raise ValueError(f"Unknown relation type: {edge['id']}")
        if edge.get("from") not in node_ids or edge.get("to") not in node_ids:
            raise ValueError(f"Unknown endpoint: {edge['id']}")
        edge["undirected"] = bool(edge.get("undirected")) or edge["kind"] in NEUTRAL
        if edge["undirected"] and edge.get("reversible"):
            raise ValueError(f"An undirected edge cannot also be bidirectional: {edge['id']}")
        signature = (edge["kind"], tuple(sorted((edge["from"], edge["to"]))) if edge["undirected"]
                     else (edge["from"], edge["to"]), edge.get("context", ""))
        if signature in seen_edges:
            raise ValueError(f"Duplicate relationship in the same context: {edge['id']}")
        seen_edges.add(signature)
    spec.setdefault("legend_labels", NAMES if spec.get("lang", "zh") == "zh" else
                    {kind: label for kind, (_, label) in KINDS.items()})
    supplied = [n for n in spec["nodes"] if "box" in n]
    for node in supplied:
        box = node["box"]
        if len(box) != 4 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in box) or min(box[2:]) <= 0:
            raise ValueError(f"Invalid manual box: {node['id']}")
    return spec


def build(source, index, out, dpi):
    spec = validate_model(graph.read(source))
    checked = dict(spec, nodes=spec["nodes"] + [g for g in spec["groups"] if not g.get("layout_only")])
    audit = source_index.audit(checked, graph.read(index), strict=False)
    out.mkdir(parents=True, exist_ok=True)
    graph.dump(out / "source-audit.json", audit)
    if not audit["ok"]:
        raise ValueError("Evidence audit failed: " + "; ".join(audit["errors"][:8]))
    # Route and validate geometry before promoting outputs to the case directory.
    import tempfile
    with tempfile.TemporaryDirectory(dir=out) as temp:
        staged = Path(temp)
        svg = graph.draw(spec, staged)
        geom = graph.read(staged / "geometry.json")
        boxes = list(geom["nodes"].items())
        width, height = geom["canvas"]
        overlap = [(i, j) for index, (i, a) in enumerate(boxes)
                   for j, b in boxes[index+1:] if graph.overlap(a, b)]
        invalid = [i for i, (x,y,w,h) in boxes if min(x,y) < 0 or x+w > width or y+h > height]
        if overlap or invalid:
            raise ValueError(f"Overlapping or off-canvas nodes: {overlap}, {invalid}")
        report = inspect_svg(svg)
        report.update(render(svg, staged / "schematic", dpi))
        graph.dump(staged / "export-check.json", report)
        svg.rename(staged / "schematic.svg")
        for file in staged.iterdir():
            shutil.move(file, out / file.name)


def edit(source, plan, out, dpi):
    from svg_edit import apply
    out.mkdir(parents=True, exist_ok=True)
    svg = out / "schematic.svg"
    report = apply(source, graph.read(plan), svg)
    report.update(inspect_svg(svg))
    report.update(render(svg, out / "schematic", dpi))
    graph.dump(out / "edit-check.json", report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("build", "edit"):
        cmd = sub.add_parser(mode)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("model" if mode == "edit" else "index", type=Path)
        cmd.add_argument("out", type=Path)
        cmd.add_argument("--dpi", type=int, default=300)
    args = parser.parse_args()
    if not 36 <= args.dpi <= 1200:
        parser.error("--dpi must be in 36..1200")
    if args.mode == "build":
        build(args.source, args.index, args.out, args.dpi)
    else:
        edit(args.source, args.model, args.out, args.dpi)


if __name__ == "__main__":
    main()
