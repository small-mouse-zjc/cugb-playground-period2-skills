"""CSV / JSON projection of the figure: the machine-checkable evidence layer.

These tables are not a by-product of the figure, they are its source of truth in
reverse: every drawn entity, edge, arrow glyph, width and number appears here
with its material locator and its pixel geometry, so a reviewer can join the
table onto the SVG by id and check any single mark.
"""

from __future__ import annotations

import csv
import json
import os

from .semantics import EVIDENCE_TYPE, RELATIONS, ROLES, STRENGTHS


def _w(path, header, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow([r.get(h, "") for h in header])


def entities(L, evidence):
    model = L["model"]
    rows = []
    for e in model["entities"]:
        n = L["nodes"][e["id"]]
        comp = next((c for c in model["compartments"] if c["id"] == e["compartment"]), {})
        ev = evidence.get(("ent", e["id"]), {})
        rows.append({
            "entity_id": e["id"],
            "label": e["label"],
            "canonical_symbol": e.get("canonical", e["label"]),
            "aliases": ";".join(e.get("aliases") or []),
            "molecule_type": e.get("molecule", "protein"),
            "role": e.get("role", "other"),
            "role_zh": ROLES.get(e.get("role"), {}).get("zh", ""),
            "compartment_id": e["compartment"],
            "compartment": comp.get("label", ""),
            "topology": e.get("topology", "soluble"),
            "pathway_depth": e.get("depth", 0),
            "data_log2fc": "" if n["lfc"] is None else n["lfc"],
            "data_p": (e.get("data") or {}).get("p", ""),
            "drawn_w": round(n["w"], 1),
            "drawn_h": round(n["h"], 1),
            "drawn_x": round(n["x"], 1),
            "drawn_y": round(n["y"], 1),
            "fill_hex": ROLES.get(e.get("role"), ROLES["other"])["color"],
            "no_data": "yes" if n["no_data"] else "no",
            "evidence_doc": (e.get("evidence") or {}).get("doc", ""),
            "evidence_line": (e.get("evidence") or {}).get("line", ""),
            "evidence_quote": (e.get("evidence") or {}).get("quote", ""),
            "evidence_status": ev.get("level", "unchecked"),
        })
    return rows


def edges(L, evidence):
    model = L["model"]
    nodes = L["nodes"]
    labs = {e["id"]: e["label"] for e in model["entities"]}
    comp_label = {c["id"]: c.get("label", "") for c in model["compartments"]}
    by_id = {r["id"]: r for r in L["routes"]}
    rows = []
    for ed in model["edges"]:
        r = by_id.get(ed["id"])
        rel = RELATIONS[ed["relation"]]
        ev = evidence.get(("edge", ed["id"]), {})
        sb = nodes[ed["source"]]["band"] if ed["source"] in nodes else -1
        tb = r["tgt_band"] if r else -1
        rows.append({
            "edge_id": ed["id"],
            "source_id": ed["source"],
            "source_label": labs.get(ed["source"], ""),
            "target_id": ed["target"],
            "target_label": labs.get(ed["target"], comp_label.get(ed["target"], "")),
            "relation_zh": rel["zh"],
            "relation_en": rel["en"],
            "head_glyph": rel["head"],
            "tail_glyph": rel["tail"],
            "direction": ed.get("direction", "forward"),
            "strength": ed.get("strength", "moderate"),
            "evidence_type": ed.get("evidence_type", "direct"),
            "width_px": STRENGTHS.get(ed.get("strength"), STRENGTHS["moderate"])["width"],
            "dash": "dashed" if ed.get("evidence_type") == "indirect" else "solid",
            "label_on_figure": r["label"] if r else "",
            "src_compartment": comp_label.get(nodes[ed["source"]]["compartment"], "") if ed["source"] in nodes else "",
            "tgt_compartment": comp_label.get(
                next((c["id"] for c in model["compartments"] if c["id"] == ed["target"]), ""),
                comp_label.get(nodes.get(ed["target"], {}).get("compartment", ""), "")),
            "crosses_band_boundary": "yes" if sb != tb else "no",
            "route_points": " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in r["pts"]) if r else "",
            "evidence_doc": (ed.get("evidence") or {}).get("doc", ""),
            "evidence_line": (ed.get("evidence") or {}).get("line", ""),
            "evidence_quote": (ed.get("evidence") or {}).get("quote", ""),
            "evidence_status": ev.get("level", "unchecked"),
            "note": ed.get("note", ""),
        })
    return rows


def compartments(L):
    model = L["model"]
    out = []
    for i, b in enumerate(L["bands"]):
        ents = [e["id"] for e in model["entities"] if e["compartment"] == b["id"]]
        out.append({
            "id": b["id"], "label": b["label"], "kind": b["kind"],
            "band_index": i, "y": round(b["y"], 1), "h": round(b["h"], 1),
            "fill": b["fill"], "entities": ents,
        })
    return {"canvas": {"width": round(L["width"], 1), "height": round(L["height"], 1)},
            "compartments": out}


def data_map(L):
    model = L["model"]
    rows = []
    for e in model["entities"]:
        n = L["nodes"][e["id"]]
        if n["lfc"] is None:
            continue
        d = e.get("data") or {}
        src = d.get("source") or {}
        rows.append({
            "datum_id": f"DAT_{e['id']}",
            "entity_id": e["id"],
            "label_on_figure": f"log2FC {n['lfc']:g}",
            "variable": "mRNA log2 fold change",
            "value": d.get("log2fc"),
            "unit": "log2FC",
            "p_value": d.get("p", ""),
            "n": d.get("n", ""),
            "encoding": "节点大小（宽/高）",
            "formula": f"w=104+12*|{n['lfc']:g}|={n['w']:.0f}; h=48+5*|{n['lfc']:g}|={n['h']:.0f}",
            "source_doc": src.get("doc", ""),
            "source_line": src.get("line", ""),
            "source_quote": src.get("quote", ""),
        })
    return rows


def legend(L):
    from .scene import mix
    rows = []
    for b in L["bands"]:
        rows.append({"legend_id": "LGD_CMP_" + b["id"].replace("CMP_", ""), "group": "compartment",
                     "channel": "纵向位置/底色", "key": b["id"], "glyph": b["fill"],
                     "label": b["label"], "meaning": "区室归属", "count_in_figure": 1})
    for role in L["legend"]["used_roles"]:
        info = ROLES.get(role, ROLES["other"])
        cnt = sum(1 for n in L["nodes"].values() if n["role"] == role)
        rows.append({"legend_id": "LGD_ROLE_" + role, "group": "role", "channel": "填充色+描边色",
                     "key": role, "glyph": info["color"], "label": info["zh"],
                     "meaning": f"分子角色 {role}", "count_in_figure": cnt})
    for rel in L["legend"]["used_relations"]:
        info = RELATIONS[rel]
        cnt = sum(1 for e in L["model"]["edges"] if e["relation"] == rel)
        rows.append({"legend_id": "LGD_REL_" + rel, "group": "relation",
                     "channel": "箭头形状(端点)", "key": rel,
                     "glyph": f"head={info['head']}; tail={info['tail']}",
                     "label": info["zh"], "meaning": info["meaning"], "count_in_figure": cnt})
    for st in L["legend"]["used_strength"]:
        cnt = sum(1 for e in L["model"]["edges"] if e.get("strength", "moderate") == st)
        rows.append({"legend_id": "LGD_STR_" + st, "group": "strength", "channel": "线宽",
                     "key": st, "glyph": f"{STRENGTHS[st]['width']}px",
                     "label": STRENGTHS[st]["zh"], "meaning": "证据强度", "count_in_figure": cnt})
    for et in L["legend"]["used_evidence"]:
        cnt = sum(1 for e in L["model"]["edges"] if e.get("evidence_type", "direct") == et)
        rows.append({"legend_id": "LGD_EV_" + et, "group": "evidence_type", "channel": "线型",
                     "key": et, "glyph": EVIDENCE_TYPE[et]["dash"] or "solid",
                     "label": EVIDENCE_TYPE[et]["zh"], "meaning": "直接/间接证据",
                     "count_in_figure": cnt})
    sized = [n for n in L["nodes"].values() if n["lfc"] is not None]
    rows.append({"legend_id": "LGD_SIZE", "group": "size", "channel": "节点大小",
                 "key": "abs_log2fc", "glyph": "w=104+12*|log2FC|",
                 "label": "|log2FC|", "meaning": "表达变化幅度", "count_in_figure": len(sized)})
    return rows


def write_all(L, outdir, evidence):
    os.makedirs(outdir, exist_ok=True)
    E = entities(L, evidence)
    G = edges(L, evidence)
    _w(os.path.join(outdir, "entities.csv"),
       ["entity_id", "label", "canonical_symbol", "aliases", "molecule_type", "role", "role_zh",
        "compartment_id", "compartment", "topology", "pathway_depth", "data_log2fc", "data_p",
        "drawn_w", "drawn_h", "drawn_x", "drawn_y", "fill_hex", "no_data",
        "evidence_doc", "evidence_line", "evidence_quote", "evidence_status"], E)
    _w(os.path.join(outdir, "edges.csv"),
       ["edge_id", "source_id", "source_label", "target_id", "target_label", "relation_zh",
        "relation_en", "head_glyph", "tail_glyph", "direction", "strength", "evidence_type",
        "width_px", "dash", "label_on_figure", "src_compartment", "tgt_compartment",
        "crosses_band_boundary", "route_points", "evidence_doc", "evidence_line",
        "evidence_quote", "evidence_status", "note"], G)
    C = compartments(L)
    with open(os.path.join(outdir, "compartments.json"), "w", encoding="utf-8") as fh:
        json.dump(C, fh, ensure_ascii=False, indent=2)
    D = data_map(L)
    _w(os.path.join(outdir, "data_map.csv"),
       ["datum_id", "entity_id", "label_on_figure", "variable", "value", "unit", "p_value", "n",
        "encoding", "formula", "source_doc", "source_line", "source_quote"], D)
    LG = legend(L)
    _w(os.path.join(outdir, "legend.csv"),
       ["legend_id", "group", "channel", "key", "glyph", "label", "meaning", "count_in_figure"], LG)
    return {"entities": E, "edges": G, "compartments": C, "data_map": D, "legend": LG}
