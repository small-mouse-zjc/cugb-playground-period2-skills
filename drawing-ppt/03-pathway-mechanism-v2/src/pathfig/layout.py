"""Deterministic compartment-band layout.

Geometry carries the mechanism:

* vertical position = compartment (extracellular / plasma membrane / cytosol /
  nucleus), so a receptor drawn across the membrane band is *visibly*
  transmembrane and a nuclear protein is visibly inside the nucleus;
* horizontal position = pathway depth (longest path over forward edges), so
  left-to-right reading order equals upstream -> downstream;
* backward edges get a dedicated lane inside the band that contains both
  endpoints, so a feedback loop never crosses an unrelated compartment.

No randomness is used anywhere: the same model produces byte-identical output.
"""

from __future__ import annotations

from collections import defaultdict

from . import textutil as tu
from .semantics import (COMPARTMENT_KINDS, MOLECULE_STYLE, MIN_FONT_SIZE,
                        RELATIONS, SIZE_ENCODING)

KIND_ORDER = {k: i for i, k in enumerate(COMPARTMENT_KINDS)}

DEFAULTS = {
    "margin": 26,
    "gutter": 40,          # left strip for rotated compartment labels
    "gap_col": 44,
    "gap_row": 30,
    "pad_band": 18,
    "min_col_w": 104,
    "lane_gap": 13,
    "lane_head": 16,
    "title_h": 92,
    "foot_h": 46,
    "sym_size": 13.5,
    "sub_size": 9.4,
    "val_size": 8.8,
    "band_label_size": 12.0,
    "max_width": 1560,
}


def _node_size(ent):
    lfc = None
    data = ent.get("data") or {}
    if isinstance(data.get("log2fc"), (int, float)):
        lfc = float(data["log2fc"])
    clamp = SIZE_ENCODING["clamp"]
    if lfc is None:
        return SIZE_ENCODING["w0"], SIZE_ENCODING["h0"], None
    k = min(abs(lfc), clamp)
    return (SIZE_ENCODING["w0"] + SIZE_ENCODING["kw"] * k,
            SIZE_ENCODING["h0"] + SIZE_ENCODING["kh"] * k, lfc)


def build(model, opts=None, font_family=None):
    o = dict(DEFAULTS)
    o.update(opts or {})
    L = {"opts": o, "nodes": {}, "routes": [], "bands": [], "issues": []}

    ents = model["entities"]
    edges = model["edges"]
    comps = model["compartments"]

    # ---- 1. compartments -> bands (top to bottom) -------------------------
    comp_sorted = sorted(enumerate(comps), key=lambda p: (KIND_ORDER.get(p[1].get("kind"), 99), p[0]))
    comps = [c for _, c in comp_sorted]
    band_of_comp = {c["id"]: i for i, c in enumerate(comps)}
    model["compartments"] = comps

    # ---- 2. columns from depth -------------------------------------------
    depths = sorted({e.get("depth", 0) for e in ents})
    col_of_depth = {d: i for i, d in enumerate(depths)}
    for e in ents:
        e["col"] = col_of_depth[e.get("depth", 0)]

    # ---- 3. node sizes and per-column width ------------------------------
    for e in ents:
        w, h, lfc = _node_size(e)
        e["_w"], e["_h"], e["_lfc"] = w, h, lfc

    ncols = max((e["col"] for e in ents), default=0) + 1
    col_w = [o["min_col_w"]] * ncols
    for e in ents:
        if e.get("dock") == "membrane_span":
            col_w[e["col"]] = max(col_w[e["col"]], e["_w"])
        else:
            col_w[e["col"]] = max(col_w[e["col"]], e["_w"])
    # Keep the whole path inside max_width by shrinking the inter-column gap.
    total = sum(col_w) + o["gap_col"] * (ncols - 1)
    avail = o["max_width"] - 2 * o["margin"] - o["gutter"]
    if total > avail and ncols > 1:
        gap = max(24.0, (avail - sum(col_w)) / (ncols - 1))
        o["gap_col"] = gap
        L["issues"].append(f"列间距压缩到 {gap:.0f}px 以适应画布宽度")

    col_x, x = [], o["margin"] + o["gutter"]
    for i in range(ncols):
        col_x.append(x + col_w[i] / 2.0)
        x += col_w[i] + o["gap_col"]
    plot_w = x - o["gap_col"] - (o["margin"] + o["gutter"])

    # ---- 4. rows inside each band ----------------------------------------
    grid = defaultdict(lambda: defaultdict(list))  # band -> col -> [ent]
    for idx, e in enumerate(ents):
        e["_order"] = idx
        b = band_of_comp.get(e.get("compartment"), 0)
        e["band"] = b
        grid[b][e["col"]].append(e)
    for b in grid:
        for c in grid[b]:
            grid[b][c].sort(key=lambda e: e["_order"])

    rows_in_band, row_h, span_h = {}, {}, {}
    for b, bycol in grid.items():
        free = {c: [e for e in v if e.get("dock") != "membrane_span"] for c, v in bycol.items()}
        spans = [e for v in bycol.values() for e in v if e.get("dock") == "membrane_span"]
        rows_in_band[b] = max([len(v) for v in free.values()] + [1])
        row_h[b] = max([e["_h"] for v in free.values() for e in v] + [40])
        if spans:
            span_h[b] = 0  # a transmembrane protein protrudes; it does not thicken the membrane

    # ---- 5. lanes for backward edges -------------------------------------
    band_kind = [c.get("kind") for c in comps]
    lanes = defaultdict(list)
    for ed in edges:
        if ed["direction"] == "transports" or str(ed.get("target", "")).startswith("CMP_"):
            continue
        s, t = ed["source"], ed["target"]
        if s not in {e["id"] for e in ents} or t not in {e["id"] for e in ents}:
            continue
        sb, tb = next(e["band"] for e in ents if e["id"] == s), next(e["band"] for e in ents if e["id"] == t)
        sc, tc = next(e["col"] for e in ents if e["id"] == s), next(e["col"] for e in ents if e["id"] == t)
        if tc > sc and ed["direction"] == "forward":
            continue
        lb = max(sb, tb)
        if band_kind[lb] == "membrane" and lb > 0:
            lb = lb  # keep the membrane band itself; it grows to host the lane
        lanes[lb].append(ed["id"])

    # ---- 6. band geometry ------------------------------------------------
    y = o["title_h"]
    for b, c in enumerate(comps):
        kind = c.get("kind")
        rows = rows_in_band.get(b, 0)
        reserve = len(lanes.get(b, [])) * o["lane_gap"] + (o["lane_head"] if lanes.get(b) else 0)
        ents_in_band = [e for v in grid.get(b, {}).values() for e in v]
        only_span = bool(ents_in_band) and all(e.get("dock") == "membrane_span" for e in ents_in_band)
        rows_n = rows_in_band.get(b, 1)
        need = 2 * o["pad_band"] + rows_n * row_h.get(b, 44) + max(0, rows_n - 1) * o["gap_row"] + reserve
        if only_span:
            need = 0
        h = max(COMPARTMENT_KINDS.get(kind, {}).get("band_h", 120), need)
        L["bands"].append({
            "id": c["id"], "label": c.get("label") or COMPARTMENT_KINDS.get(kind, {}).get("zh", c["id"]),
            "kind": kind, "x": o["margin"], "y": y, "w": plot_w + o["gutter"], "h": h,
            "fill": COMPARTMENT_KINDS.get(kind, {}).get("fill", "#F2F2F2"),
            "band_label": COMPARTMENT_KINDS.get(kind, {}).get("zh", ""),
        })
        c["_y"], c["_h"] = y, h
        y += h
    plot_bottom = y

    # ---- 7. node boxes ---------------------------------------------------
    for e in ents:
        b = e["band"]
        band = L["bands"][b]
        w, h = e["_w"], e["_h"]
        cx = col_x[e["col"]]
        cy = band["y"] + band["h"] / 2.0
        kind = band["kind"]
        dock = e.get("dock", "band_center")
        if dock == "membrane_span":
            # protrudes above and below the bilayer stripe, like a real
            # single-pass receptor drawn across the membrane
            cy = band["y"] + band["h"] / 2.0
            h = band["h"] + 36
            w = max(w, 96)
        else:
            rows = grid[b][e["col"]]
            r = rows.index(e)
            rt = rows_in_band[b]
            pitch = row_h[b] + o["gap_row"]
            top0 = band["y"] + o["pad_band"] + (band["h"] - o["pad_band"] * 2
                                                - (rt * row_h[b] + (rt - 1) * o["gap_row"])) / 2.0
            cy = top0 + r * pitch + row_h[b] / 2.0
            if dock == "membrane_inner":
                # hug the inner leaflet: top edge just below the membrane band
                if kind == "cytosol":
                    cy = band["y"] + o["pad_band"] / 2.0 + h / 2.0 + 4
                else:  # membrane band itself
                    cy = band["y"] + band["h"] - 6 - h / 2.0
            elif dock == "membrane_outer":
                cy = band["y"] + 6 + h / 2.0 if kind != "membrane" else band["y"] + h / 2.0 + 6
        node = {
            "id": e["id"], "label": e["label"], "sublabel": e.get("sublabel", ""),
            "molecule": e.get("molecule", "protein"), "role": e.get("role", "other"),
            "topology": e.get("topology", "soluble"), "dock": dock,
            "x": cx - w / 2.0, "y": cy - h / 2.0, "w": w, "h": h, "cx": cx, "cy": cy,
            "band": b, "compartment": band["id"], "col": e["col"],
            "row": rows.index(e) if dock != "membrane_span" else 0,
            "rows": len(rows) if dock != "membrane_span" else 1,
            "row_gap": o["gap_row"],
            "no_data": e["_lfc"] is None, "lfc": e["_lfc"],
            "data": e.get("data") or {},
        }
        L["nodes"][e["id"]] = node

    # ---- 8. routes -------------------------------------------------------
    lanes_used = defaultdict(int)
    label_boxes = []
    for ed in edges:
        r = _route_edge(ed, L, model, o, lanes, lanes_used, band_kind)
        if r is None:
            L["issues"].append(f"边 {ed['id']} 无法布线")
            continue
        L["routes"].append(r)

    # ---- 9. labels -------------------------------------------------------
    # the quantitative badge is an obstacle too: a label written over it makes
    # the number unreadable, which is exactly the failure the audit looks for
    L["obstacles"] = []
    for n in L["nodes"].values():
        txt = f"log2FC {n['lfc']:g}" if n["lfc"] is not None else "n.d."
        tw = tu.measure(txt, o["val_size"])
        L["obstacles"].append([n["x"] + n["w"] - 3 - tw, n["y"] + n["h"] + 2, tw, 13])
    L["plot_bottom"] = plot_bottom
    L["plot_w"] = plot_w
    L["width"] = 2 * o["margin"] + o["gutter"] + plot_w
    L["height"] = plot_bottom + o["foot_h"]
    for r in L["routes"]:
        _place_label(r, L, o, label_boxes)
    L["model"] = model
    L["font_family"] = font_family or "sans-serif"
    return L


# --------------------------------------------------------------------------
def _anchor(node, which):
    if which == "right":
        return [node["x"] + node["w"], node["cy"]]
    if which == "left":
        return [node["x"], node["cy"]]
    if which == "bottom":
        return [node["cx"], node["y"] + node["h"]]
    return [node["cx"], node["y"]]


def _route_edge(ed, L, model, o, lanes, lanes_used, band_kind):
    nodes = L["nodes"]
    src = nodes.get(ed["source"])
    if src is None:
        return None
    tgt_id = ed.get("target", "")
    is_cmp = str(tgt_id).startswith("CMP_")

    if is_cmp:
        tb = None
        for i, band in enumerate(L["bands"]):
            if band["id"] == tgt_id:
                tb = i
        if tb is None:
            return None
        down = tb > src["band"]
        p0 = _anchor(src, "bottom" if down else "top")
        ty = L["bands"][tb]["y"] + (L["bands"][tb]["h"] * 0.62 if down else L["bands"][tb]["h"] * 0.30)
        pts = [p0, [p0[0], ty]]
        return _mk_route(ed, pts, down, True, L, o, src_band=src["band"], tgt_band=tb)

    tgt = nodes.get(tgt_id)
    if tgt is None:
        return None

    sb, tb_ = src["band"], tgt["band"]
    same_band = sb == tb_
    near = abs(tgt["cx"] - src["cx"]) < (src["w"] + tgt["w"]) / 2.0 + 8
    forward = tgt["cx"] > src["cx"] + 4

    if same_band and forward and not near and abs(tgt["cy"] - src["cy"]) < 6:
        p0 = _anchor(src, "right")
        p1 = _anchor(tgt, "left")
        pts = [p0, p1]
    elif same_band and forward and not near:
        p0 = _anchor(src, "right")
        p1 = _anchor(tgt, "left")
        xm = (p0[0] + p1[0]) / 2.0
        pts = [p0, [xm, p0[1]], [xm, p1[1]], p1]
    elif same_band:
        # backward within one band -> lane below the row
        b = sb
        k = lanes_used[b]
        lanes_used[b] += 1
        ly = L["bands"][b]["y"] + L["bands"][b]["h"] - o["lane_head"] - 10 - k * o["lane_gap"]
        p0 = _anchor(src, "bottom")
        x_side = tgt["x"] + tgt["w"] + 22
        pts = [p0, [p0[0], ly], [x_side, ly], [x_side, tgt["cy"]],
               [tgt["x"] + tgt["w"], tgt["cy"]]]
    else:
        down = tb_ > sb
        p0 = _anchor(src, "bottom" if down else "top")
        p1 = _anchor(tgt, "top" if down else "bottom")
        if forward:
            mid = (L["bands"][min(sb, tb_)]["y"] + L["bands"][min(sb, tb_)]["h"] +
                   L["bands"][max(sb, tb_)]["y"]) / 2.0
            # if the target shares its column with another node, come in through
            # the free gap between rows instead of dropping through the node above
            if down and tgt.get("row", 0) > 0:
                mid = tgt["y"] - tgt.get("row_gap", 30) / 2.0
            elif (not down) and tgt.get("row", 0) + 1 < tgt.get("rows", 1):
                mid = tgt["y"] + tgt["h"] + tgt.get("row_gap", 30) / 2.0
            pts = [p0, [p0[0], mid], [p1[0], mid], p1]
        else:
            # retrograde across bands (an enzyme acting on the molecule that
            # recruited it): go up in the source column, then sideways just
            # inside the target band, then into the target
            tb = L["bands"][tb_]
            ly = tb["y"] + tb["h"] + 18 if not down else tb["y"] - 18
            sgn = -1.0 if tgt["cx"] < src["cx"] else 1.0
            xs = src["cx"] + sgn * (src["w"] / 2.0 + 18)
            pts = [[src["cx"] + sgn * src["w"] / 2.0, src["cy"]], [xs, src["cy"]],
                   [xs, ly], [tgt["cx"], ly], [tgt["cx"], tgt["y"] + tgt["h"]]]
    return _mk_route(ed, pts, True, False, L, o, src_band=sb, tgt_band=tb_)


def _mk_route(ed, pts, head_at_end, is_cmp, L, o, src_band, tgt_band):
    rel = RELATIONS[ed["relation"]]
    label = ed.get("label") or rel["zh"]
    if ed.get("consequence"):
        label = f"{label}→{ed['consequence']}"
    return {
        "id": ed["id"], "edge": ed, "pts": pts,
        "head": rel["head"], "tail": rel["tail"],
        "sw": {"established": 2.6, "moderate": 1.9, "weak": 1.3}.get(ed.get("strength"), 1.9),
        "dash": [6, 4] if ed.get("evidence_type") == "indirect" else None,
        "label": label, "is_cmp_target": is_cmp,
        "src_band": src_band, "tgt_band": tgt_band,
        "relation": ed["relation"],
    }


def _seg_len(a, b):
    return ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5


def _place_label(r, L, o, placed):
    size = 10.0
    txt = r["label"]
    tw = tu.measure(txt, size) + 7
    th = size + 4
    W, H = L["width"], L["height"]

    segs = []
    for i in range(len(r["pts"]) - 1):
        a, b = r["pts"][i], r["pts"][i + 1]
        segs.append((_seg_len(a, b), a, b, abs(a[1] - b[1]) < 1e-6))
    # horizontal runs first (a label reads best parallel to the flow), then the
    # longest vertical run; long ones first so there is room to slide
    segs.sort(key=lambda s: (0 if s[3] else 1, -s[0]))

    best = None
    for length, a, b, horizontal in segs:
        if length < 10:
            continue
        for frac in (0.5, 0.38, 0.62, 0.28, 0.72, 0.18, 0.84):
            mx = a[0] + (b[0] - a[0]) * frac
            my = a[1] + (b[1] - a[1]) * frac
            for side in (1, -1):
                if horizontal:
                    cx, cy = mx, my - side * (th / 2.0 + 2)
                else:
                    cx, cy = mx + side * (tw / 2.0 + 3), my
                box = [cx - tw / 2, cy - th / 2, tw, th]
                score = _overlap_score(box, L, placed)
                if box[0] < 2 or box[1] < 2 or box[0] + box[2] > W - 2 or box[1] + box[3] > H - 2:
                    score += 4
                if best is None or score < best[0]:
                    best = (score, box, cx, cy)
            if best and best[0] == 0:
                break
        if best and best[0] == 0:
            break
    if best is None:
        a = r["pts"][0]
        cx, cy = a[0], a[1] - 12
        best = (99, [cx - tw / 2, cy - th / 2, tw, th], cx, cy)
    _, box, cx, cy = best
    placed.append(box)
    r["label_pos"] = [cx, cy]
    r["label_box"] = box
    r["label_size"] = size
    r["label_score"] = best[0]


def _overlap_score(box, L, placed):
    x, y, w, h = box
    s = 0
    for n in L["nodes"].values():
        if _inter(box, [n["x"], n["y"], n["w"], n["h"]]):
            s += 2
    for b in placed:
        if _inter(box, b):
            s += 2
    for b in L.get("obstacles", []):
        if _inter(box, b):
            s += 2
    return s


def _inter(a, b):
    return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or
                a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])


def node_overlaps(L, pad=2.0):
    items = list(L["nodes"].values())
    out = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            if _inter([a["x"] - pad, a["y"] - pad, a["w"] + 2 * pad, a["h"] + 2 * pad],
                      [b["x"], b["y"], b["w"], b["h"]]):
                out.append((a["id"], b["id"]))
    return out
