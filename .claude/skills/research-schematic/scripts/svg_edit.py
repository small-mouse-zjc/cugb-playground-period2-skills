"""Apply guarded edits to identified SVG elements and prove preservation of their peers."""
import hashlib
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from vector import inspect_svg

DEFAULT_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", DEFAULT_NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")
ATTRIBUTES = {"x", "y", "width", "height", "fill", "stroke", "stroke-width", "points",
              "d", "transform", "font-size", "marker-start", "marker-end", "stroke-dasharray"}


def apply(source, plan, destination):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Use a separate output file to retain the original SVG")
    inspect_svg(source)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    tree = ET.parse(source, parser=parser)
    root = tree.getroot()
    by_id = {node.get("id"): node for node in root.iter() if node.get("id")}
    before = {key: ET.tostring(node) for key, node in by_id.items()}
    parents = {child: node for node in root.iter() for child in node}
    edited, allowed = [], set()
    if not plan.get("edits"):
        raise ValueError("Provide at least one guarded edit")
    for edit in plan["edits"]:
        key = edit["id"]
        if key in edited or key not in by_id:
            raise ValueError(f"Duplicate or absent edit target: {key}")
        target = by_id[key]
        if "text" in edit:
            label = target
            if target.tag not in {f"{{{DEFAULT_NS}}}text", f"{{{DEFAULT_NS}}}tspan"} or len(target):
                raise ValueError(f"Use the ID of a leaf text or tspan: {key}")
            if "expect_text" not in edit or label.text != edit["expect_text"]:
                raise ValueError(f"Prior text does not match: {key}")
            label.text = str(edit["text"])
        for name, value in edit.get("attributes", {}).items():
            if name not in ATTRIBUTES or name not in edit.get("expect_attributes", {}):
                raise ValueError(f"Unsupported or unguarded attribute {name}: {key}")
            if target.get(name) != edit["expect_attributes"][name]:
                raise ValueError(f"Prior attribute {name} does not match: {key}")
            if re.search(r"url\s*\(", str(value), re.I) and not re.fullmatch(r"url\(#[A-Za-z_][\w.:-]*\)", str(value)):
                raise ValueError(f"Use only internal URL references: {key}")
            target.set(name, str(value))
        if "text" not in edit and not edit.get("attributes"):
            raise ValueError(f"Edit contains no changes: {key}")
        edited.append(key)
        element = target
        while element is not None:
            if element.get("id"):
                allowed.add(element.get("id"))
            element = parents.get(element)
    changed = {key for key, node in by_id.items() if ET.tostring(node) != before[key]}
    if changed - allowed:
        raise ValueError(f"Unexpected changes to identified objects: {sorted(changed - allowed)}")
    if set(edited) - changed:
        raise ValueError(f"Requested edits were no-ops: {sorted(set(edited) - changed)}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".pending.svg")
    try:
        tree.write(temporary, encoding="utf-8", xml_declaration=True)
        inspect_svg(temporary)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return {"source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "output_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
            "edited_object_ids": edited, "changed_parent_ids": sorted(changed - set(edited)),
            "preserved_identified_subtrees": len(by_id) - len(changed)}
