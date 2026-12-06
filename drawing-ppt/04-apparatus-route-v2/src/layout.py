"""IR -> scene graph.

Two coordinated panels share one numbering scheme:

* panel A  apparatus schematic: layered left-to-right placement of the units
  found in the connection graph, orthogonal pipes with explicit arrow heads,
  recycle/back edges drawn dashed above the units;
* panel B  technical route: one lane per stage, numbered step cards in reading
  order, stage gates and milestones.

Everything the renderer draws is registered in ``scene.meta`` so the self-check
can re-measure the drawing instead of trusting the layout code.
"""
from __future__ import annotations

import math

from extract import IR
from fonts import METRICS
from scene import INK, MUTED, GRID, Style, Scene, arrow_head

W_A3, H_A3 = 1191.0, 842.0
M = 34.0

KIND_STYLE = {
    "reactor":    ("#dbe9f6", "#2c6ba0", "反应 / 核心单元"),
    "reservoir":  ("#e8f1e3", "#4b7f52", "储罐 / 气瓶"),
    "pump":       ("#fde9d9", "#b5651d", "泵 / 进样"),
    "valve":      ("#f2e6f7", "#6b4c8a", "阀 / 分流"),
    "conduit":    ("#ececec", "#666666", "管路"),
    "sensor":     ("#fff4cc", "#8a6d1f", "传感器 / 电极"),
    "instrument": ("#e6ecef", "#3d5560", "分析仪器"),
    "separator":  ("#e0f0ef", "#2f7a74", "分离 / 冷凝"),
    "thermal":    ("#fbe4e4", "#a33b3b", "温控"),
    "control":    ("#eceff4", "#4a5568", "控制 / 数据"),
    "waste":      ("#e9e9e9", "#555555", "废料 / 排空"),
    "material":   ("#fff8e1", "#8d6e63", "物料 / 试剂"),
    "device":     ("#eef2f5", "#455a64", "其他单元"),
}

S_INK = Style(stroke=INK)
S_MUTED = Style(stroke=MUTED, lw=0.7)


def wrap(s: str, maxw: float, size: float, max_lines: int = 2) -> list[str]:
    lines, cur = [], ""
    for ch in s:
        if METRICS.width(cur + ch, size) > maxw and cur:
            lines.append(cur)
            cur = ch
            if len(lines) == max_lines:
                break
        else:
            cur += ch
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines:
        rest = "".join(lines)
        if len(rest) < len(s):
            last = lines[-1]
            while last and METRICS.width(last + "…", size) > maxw:
                last = last[:-1]
            lines[-1] = last + "…"
    return lines or [""]


class Layout:
    def __init__(self, ir: IR, width: float = W_A3, height: float = H_A3):
        self.ir = ir
        self.W, self.H = width, height
        self.scene = Scene(width, height, ir.title)
        self.ent = {e.id: e for e in ir.entities}
        self.boxes: dict[str, tuple[float, float, float, float]] = {}
        self.ports: dict[str, dict[str, list[tuple[float, float]]]] = {}
        self.edges: list[dict] = []
        self.step_boxes: dict[str, tuple[float, float, float, float]] = {}
        self.sections: dict[str, tuple[float, float, float, float]] = {}
        self.notes: list[str] = []

    # ------------------------------------------------------------------ helpers
    def node_size(self, e, size=8.1, pad=14.0, minw=82.0, maxw=154.0):
        w = METRICS.width(e.name, size) + pad * 2
        w = max(minw, min(maxw, w))
        lines = wrap(e.name, w - pad * 2, size, 2)
        h = 27.0 if len(lines) == 1 else 36.0
        return w, h, lines

    # -------------------------------------------------------------- apparatus
    def build_graph(self):
        ids = [e.id for e in self.ir.entities]
        present = set(ids)
        adj: dict[str, list[str]] = {i: [] for i in ids}
        indeg: dict[str, int] = {i: 0 for i in ids}
        self.back_edges, self.long_edges = [], []
        seen = set()
        for c in self.ir.connections:
            if c.src not in present or c.dst not in present:
                continue
            if (c.src, c.dst) in seen:
                continue
            seen.add((c.src, c.dst))
            adj[c.src].append(c.dst)
            indeg[c.dst] += 1
        # break cycles: DFS back edges
        state = {i: 0 for i in ids}
        back = set()

        def dfs(u, stack):
            state[u] = 1
            for v in adj.get(u, []):
                if state.get(v, 0) == 1:
                    back.add((u, v))
                elif state.get(v, 0) == 0:
                    dfs(v, stack + [v])
            state[u] = 2

        for i in ids:
            if state[i] == 0:
                dfs(i, [i])
        deg = {i: 0 for i in ids}
        for u in ids:
            for v in adj.get(u, []):
                if (u, v) not in back:
                    deg[v] += 1
        layer = {i: 0 for i in ids}
        changed = True
        guard = 0
        while changed and guard < len(ids) + 5:
            changed = False
            guard += 1
            for u in ids:
                for v in adj.get(u, []):
                    if (u, v) in back:
                        continue
                    if layer[v] < layer[u] + 1:
                        layer[v] = layer[u] + 1
                        changed = True
        self.layer = layer
        self.back = back
        self.adj = adj
        return layer, back

    def place_apparatus(self, top: float, height: float, max_layers: int = 8):
        self.scene.set_layer("apparatus")
        layer, back = self.build_graph()
        connected = {e.id for e in self.ir.entities if any(
            c.src == e.id or c.dst == e.id for c in self.ir.connections)}
        iso = [e for e in self.ir.entities if e.id not in connected]

        # group by layer, order by barycentre of predecessors (one sweep)
        groups: dict[int, list] = {}
        for e in self.ir.entities:
            if e.id in connected:
                groups.setdefault(layer[e.id], []).append(e)
        if groups:
            maxl = max(groups)
        else:
            maxl = 0
        # recluster if too wide
        if maxl + 1 > max_layers:
            self.notes.append(f"层数 {maxl + 1} 超过 {max_layers}，按拓扑层压缩为 {max_layers} 列")
            for e in self.ir.entities:
                layer[e.id] = min(layer[e.id], max_layers - 1)
            groups = {}
            for e in self.ir.entities:
                if e.id in connected:
                    groups.setdefault(layer[e.id], []).append(e)
            maxl = max(groups) if groups else 0

        pos: dict[str, int] = {}
        for k in sorted(groups):
            preds = []
            for e in groups[k]:
                py = 0.0
                cnt = 0
                for c in self.ir.connections:
                    if c.dst == e.id and c.src in pos:
                        py += pos[c.src]
                        cnt += 1
                preds.append((py / cnt if cnt else 0.0, e))
            preds.sort(key=lambda t: t[0])
            for i, (_, e) in enumerate(preds):
                pos[e.id] = i

        gap_y = 26.0 if len(connected) <= 10 else 16.0
        # vertical extent per layer
        layer_h = {}
        for k, es in groups.items():
            hs = [self.node_size(e)[1] for e in es]
            layer_h[k] = sum(hs) + gap_y * max(0, len(es) - 1)

        total_h = max(layer_h.values()) if layer_h else 0.0
        avail = height - 26.0
        if total_h < avail * 0.72 and groups:
            slack = (avail * 0.72 - total_h) / max(1, max(len(groups[k]) for k in groups) - 1)
            gap_y = min(64.0, gap_y + slack)
            for k, es in groups.items():
                hs = [self.node_size(e)[1] for e in es]
                layer_h[k] = sum(hs) + gap_y * max(0, len(es) - 1)
            total_h = max(layer_h.values())
        if total_h > avail:
            gap_y = max(6.0, gap_y - (total_h - avail) / max(1, max(len(groups[k]) for k in groups) - 1))
            for k, es in groups.items():
                hs = [self.node_size(e)[1] for e in es]
                layer_h[k] = sum(hs) + gap_y * max(0, len(es) - 1)
            total_h = max(layer_h.values())
            if total_h > avail:
                self.notes.append("装置面板偏紧：已压缩单元间距，建议减少单元或加大画布")

        # x positions
        widths = {}
        for k, es in groups.items():
            widths[k] = max([self.node_size(e)[0] for e in es] or [90.0])
        ncols = maxl + 1
        sumw = sum(widths.get(k, 90.0) for k in range(ncols))
        avail_w = self.W - 2 * M - 8
        col_gap = max(26.0, min(118.0, (avail_w - sumw) / max(1, ncols)))
        used = sumw + col_gap * max(0, ncols - 1)
        xs = {}
        x = M + 4 + max(0.0, (avail_w - used) / 2)
        for k in range(ncols):
            xs[k] = x
            x += widths.get(k, 90.0) + col_gap

        content_h = max(layer_h.values()) if layer_h else 0.0
        y_center = top + 26 + min(max(0.0, height - 40), content_h) / 2.0
        for k, es in groups.items():
            y = y_center - layer_h[k] / 2.0 + 6
            for e in sorted(es, key=lambda e: pos[e.id]):
                w, h, lines = self.node_size(e)
                bx = xs[k] + (widths[k] - w) / 2.0
                self.boxes[e.id] = (bx, y, w, h)
                self.ports[e.id] = {"left": [], "right": [], "top": [], "bottom": []}
                y += h + gap_y

        # isolated units: bottom strip of the panel
        if iso:
            n = len(iso)
            w, h, _ = self.node_size(iso[0])
            per_row = max(1, int((self.W - 2 * M) // (w + 18)))
            rows = math.ceil(n / per_row)
            need = rows * (h + 6) + 12
            y0 = top + height - need + 8
            self.scene.text(M, y0 - 10, "未在连接关系中出现的独立单元（仍保留可追溯编号）", size=6.2, color=MUTED)
            for i, e in enumerate(iso):
                r, c = divmod(i, per_row)
                w2, h2, _ = self.node_size(e)
                self.boxes[e.id] = (M + c * (w + 18), y0 + r * (h2 + 6), w2, h2)
                self.ports[e.id] = {"left": [], "right": [], "top": [], "bottom": []}
            # shrink apparatus drawing area so boxes do not collide
            height -= need
            self.notes.append(f"{n} 个单元无连接记录，置于独立单元带")

        # ports
        outs = {e.id: [] for e in self.ir.entities}
        ins = {e.id: [] for e in self.ir.entities}
        for c in self.ir.connections:
            if c.src in outs and c.dst in ins:
                outs[c.src].append(c)
                ins[c.dst].append(c)
        for eid, (bx, by, bw, bh) in self.boxes.items():
            for key, cl in (("right", outs[eid]), ("left", ins[eid])):
                n = len(cl)
                for i in range(n):
                    yy = by + bh * (i + 1) / (n + 1)
                    self.ports[eid][key].append((bx + bw if key == "right" else bx, yy))
        # map connection -> port index
        self.port_of = {}
        for eid in self.boxes:
            for key, cl in (("right", outs[eid]), ("left", ins[eid])):
                for i, c in enumerate(cl):
                    self.port_of[(c.id, "out" if key == "right" else "in")] = self.ports[eid][key][i]

        # draw boxes
        kinds_drawn = set()
        for e in self.ir.entities:
            if e.id not in self.boxes:
                continue
            bx, by, bw, bh = self.boxes[e.id]
            fill, stroke, _ = KIND_STYLE.get(e.kind, KIND_STYLE["device"])
            kinds_drawn.add(e.kind)
            self.scene.rect(bx, by, bw, bh, Style(fill=fill, stroke=stroke, lw=0.95), rx=3.2)
            lines = wrap(e.name, bw - 12, 8.1, 2)
            ty = by + bh / 2 - (len(lines) - 1) * 4.6 + 2.8
            for ln in lines:
                self.scene.text(bx + bw / 2, ty, ln, size=8.1, anchor="middle")
                ty += 8.8
            self.scene.text(bx + 3.4, by - 2.2, e.id, size=5.2, color=MUTED)
        self.kinds_drawn = kinds_drawn

        # routes
        above = top - 1.0
        k_above = 0
        order = sorted(self.ir.connections, key=lambda c: (layer.get(c.src, 0), layer.get(c.dst, 0)))
        used_mid = {}
        for c in order:
            if (c.id, "out") not in self.port_of or (c.id, "in") not in self.port_of:
                continue
            if c.src not in self.boxes or c.dst not in self.boxes:
                continue
            p0 = self.port_of[(c.id, "out")]
            p1 = self.port_of[(c.id, "in")]
            bx0, by0, bw0, bh0 = self.boxes[c.src]
            bx1, by1, bw1, bh1 = self.boxes[c.dst]
            is_back = (c.src, c.dst) in back
            lateral = (not is_back) and abs(bx1 - bx0) < 1.0
            if is_back:
                k_above += 1
                yb = self._lane_y(c, k_above)
                xr = max(bx1 - 12, M + 6)
                pts = [(p0[0], p0[1]), (p0[0] + 9, p0[1]), (p0[0] + 9, yb),
                       (xr, yb), (xr, p1[1]), (p1[0], p1[1])]
                st = Style(stroke="#7a4b8f", lw=0.85, dash=(3.2, 2.2))
                self.scene.path(pts, st, arrow_end=True)
                self._edge_label(pts, c, color="#7a4b8f")
                self.edges.append({"cid": c.id, "src": c.src, "dst": c.dst, "pts": pts,
                                   "kind": "recycle", "arrow": "end"})
                continue
            if lateral:
                k_above += 1
                yb = self._lane_y(c, k_above)
                xr = p1[0] - 12
                pts = [(p0[0], p0[1]), (p0[0] + 10, p0[1]), (p0[0] + 10, yb),
                       (xr, yb), (xr, p1[1]), (p1[0], p1[1])]
                st = Style(stroke="#3f6b8a", lw=0.75, dash=(4.0, 2.0))
                self.scene.set_layer("connectors")
                self.scene.path(pts, st, arrow_end=True)
                self.scene.set_layer("labels")
                self._edge_label(pts, c, color="#3f6b8a")
                self.scene.set_layer("apparatus")
                self.edges.append({"cid": c.id, "src": c.src, "dst": c.dst, "pts": pts,
                                   "kind": "lateral", "arrow": "end"})
                continue
            gapkey = (layer[c.src], layer[c.dst])
            idx = used_mid.get(gapkey, 0)
            used_mid[gapkey] = idx + 1
            xm = p0[0] + 18 + (idx % 3) * 7
            if layer[c.dst] - layer[c.src] > 1:
                k_above += 1
                yb = self._lane_y(c, k_above)
                pts = [(p0[0], p0[1]), (xm, p0[1]), (xm, yb), (bx1 + bw1 + 10, yb),
                       (bx1 + bw1 + 10, p1[1]), (p1[0], p1[1])]
                st = Style(stroke="#3f6b8a", lw=0.7, dash=(5.0, 2.4))
                self.edges.append({"cid": c.id, "src": c.src, "dst": c.dst, "pts": pts,
                                   "kind": "long", "arrow": "end"})
            else:
                pts = [(p0[0], p0[1]), (xm, p0[1]), (xm, p1[1]), (p1[0], p1[1])]
                st = Style(stroke=INK, lw=0.95)
                self.edges.append({"cid": c.id, "src": c.src, "dst": c.dst, "pts": pts,
                                   "kind": "process", "arrow": "end"})
            self.scene.set_layer("connectors")
            self.scene.path(pts, st, arrow_end=True)
            self.scene.set_layer("labels")
            self._edge_label(pts, c)
            self.scene.set_layer("apparatus")

        # panel frame + caption
        self.sections["apparatus"] = (M, top, self.W - 2 * M, height)
        self.scene.text(M, top + 2, "A  实验装置与接口连接（箭头 = 输入材料中记录的方向）", size=8.6, weight="bold")

    def _lane_y(self, c, k):
        l0, l1 = self.layer.get(c.src, 0), self.layer.get(c.dst, 0)
        lo, hi = min(l0, l1), max(l0, l1)
        tops = [by for eid, (bx, by, bw, bh) in self.boxes.items()
                if lo <= self.layer.get(eid, 0) <= hi]
        y = (min(tops) if tops else 120.0) - 13 - (k % 4) * 7.5
        return max(y, 66.0)

    def _edge_label(self, pts, c, color=MUTED):
        label = c.medium or c.label
        if not label or len(label) > 18:
            if label:
                label = label[:17] + "…"
            else:
                return
        # place on the longest horizontal segment
        best = None
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if abs(y0 - y1) < 0.6:
                L = abs(x1 - x0)
                if best is None or L > best[0]:
                    best = (L, (x0 + x1) / 2, y0)
        if not best:
            return
        self.scene.text(best[1], best[2] - 2.4, label, size=6.0, anchor="middle", color=color)

    # ------------------------------------------------------------ route panel
    def place_route(self, top: float, height: float):
        self.scene.set_layer("route")
        stages = self.ir.stages
        steps = {s.id: s for s in self.ir.steps}
        if not stages:
            return
        n = len(stages)
        avail = self.W - 2 * M
        col_gap = 18.0
        colw = min(232.0, (avail - col_gap * (n - 1)) / n)
        total_w = colw * n + col_gap * (n - 1)
        x0 = M + (avail - total_w) / 2

        # rows
        max_steps = max(len(g.step_ids) for g in stages) or 1
        gap = 14.0
        head_h = 30.0
        step_h = max(24.0, min(52.0, (height - head_h - 20) / max(1, max_steps) - gap))
        need = head_h + max_steps * (step_h + gap) + 18

        self.scene.text(M, top + 2, "B  技术路线与步骤顺序（编号 = 正文顺序；◇ = 阶段里程碑）", size=8.6, weight="bold")
        ytop = top + 14

        centers = []
        for gi, g in enumerate(stages):
            gx = x0 + gi * (colw + col_gap)
            centers.append(gx + colw / 2)
            st_fill, st_stroke, _ = ("#f3f6f8", "#4a5568", "")
            self.scene.rect(gx, ytop, colw, need - 8, Style(fill="#fbfcfd", stroke="#dbe2e7", lw=0.8), rx=4)
            self.scene.rect(gx, ytop, colw, head_h, Style(fill="#eef3f7", stroke="#c9d6de", lw=0.8), rx=4)
            self.scene.text(gx + 8, ytop + 12, f"{g.id}  {g.name}"[:26], size=7.6, weight="bold")
            if g.goal:
                self.scene.text(gx + 8, ytop + 22.5, g.goal[:30], size=5.9, color=MUTED)

            y = ytop + head_h + 6
            for k, sid in enumerate(g.step_ids):
                s = steps.get(sid)
                if not s:
                    continue
                bw = colw - 16
                self.scene.rect(gx + 8, y, bw, step_h, Style(fill="#ffffff", stroke="#8fa3b0", lw=0.85), rx=3)
                self.scene.rect(gx + 8, y, 27, step_h, Style(fill="#e8eef3", stroke="#8fa3b0", lw=0.85), rx=3)
                tsize = 7.6 if step_h >= 42 else 6.9
                self.scene.text(gx + 8 + 13.5, y + step_h / 2 + 2.6, s.id, size=6.8, anchor="middle", weight="bold")
                lines = wrap(s.title, bw - 38, tsize, 2 if step_h > 28 else 1)
                ty = y + step_h / 2 - (len(lines) - 1) * (tsize * 0.55) + 2.6
                for ln in lines:
                    self.scene.text(gx + 8 + 33, ty, ln, size=tsize)
                    ty += tsize * 1.12
                self.step_boxes[s.id] = (gx + 8, y, bw, step_h)
                # arrow to next step in same stage
                if k < len(g.step_ids) - 1:
                    self.scene.path([(gx + 8 + bw / 2, y + step_h), (gx + 8 + bw / 2, y + step_h + gap - 1.5)],
                                    Style(stroke=INK, lw=0.85), arrow_end=True)
                if k == 0 and gi > 0:
                    px = centers[gi - 1] + (colw / 2) - 4
                    ymid = y + step_h / 2
                    self.scene.path([(px, ymid), (gx + 2, ymid)], Style(stroke=INK, lw=0.85), arrow_end=True)
                y += step_h + gap
            # stage milestone marker at the bottom band
            self.scene.text(gx + colw - 8, ytop + head_h - 8, "◇", size=8, anchor="end", color="#8a6d1f")

        # sequence arrows between stage lanes already drawn; record section
        self.sections["route"] = (M, top, self.W - 2 * M, height)

    # ------------------------------------------------------------------ legend
    def place_legend(self, top: float):
        self.scene.set_layer("legend")
        kinds = [k for k in KIND_STYLE if k in getattr(self, "kinds_drawn", set())]
        self.scene.text(M, top + 9, "图例", size=7.4, weight="bold")
        x, y = M + 26, top + 9
        self.scene.rect(x, y - 5.4, 9, 6.2, Style(fill="#ffffff", stroke="#8fa3b0", lw=0.7), rx=1)
        self.scene.text(x + 12, y, "单元", size=6.2)
        x += 44
        self.scene.path([(x, y - 2.4), (x + 22, y - 2.4)], Style(stroke=INK, lw=0.95), arrow_end=True)
        self.scene.text(x + 26, y, "工艺 / 物料流", size=6.2)
        x += 82
        self.scene.path([(x, y - 2.4), (x + 22, y - 2.4)], Style(stroke="#7a4b8f", lw=0.85, dash=(3.2, 2.2)), arrow_end=True)
        self.scene.text(x + 26, y, "回流 / 循环", size=6.2)
        x += 72
        self.scene.path([(x, y - 2.4), (x + 22, y - 2.4)], Style(stroke="#3f6b8a", lw=0.7, dash=(5.0, 2.4)), arrow_end=True)
        self.scene.text(x + 26, y, "跨层 / 同级连接", size=6.2)
        x += 64
        self.scene.text(x, y, "E01 / S01 = 溯源编号（见 ir_entities.json、ir_steps.json）", size=6.0, color=MUTED)

        # kind chips, second row
        y2 = top + 24
        x = M
        for k in kinds:
            fill, stroke, lab = KIND_STYLE[k]
            w = METRICS.width(lab, 6.0) + 20
            if x + w > self.W - M:
                break
            self.scene.rect(x, y2 - 6.4, 9, 7.2, Style(fill=fill, stroke=stroke, lw=0.8), rx=1.5)
            self.scene.text(x + 12.5, y2, lab, size=6.0)
            x += w + 10

    # ------------------------------------------------------------------- frame
    def header(self):
        self.scene.set_layer("background")
        self.scene.rect(0, 0, self.W, self.H, Style(fill="#ffffff", stroke=None))
        self.scene.set_layer("header")
        t = self.ir.title or "实验装置与技术路线图"
        self.scene.text(M, 38, t[:60], size=15, weight="bold")
        self.scene.text(M, 53, f"case_id: {self.ir.case_id}    entity {len(self.ir.entities)} · connection "
                               f"{len(self.ir.connections)} · step {len(self.ir.steps)} · flow {len(self.ir.flows)} · "
                               f"stage {len(self.ir.stages)}", size=6.6, color=MUTED)
        self.scene.text(self.W - M, 38, "结构化中间表示 → 布图 → 自检", size=7.0, anchor="end", color=MUTED)
        self.scene.text(self.W - M, 50, "ARMI drawing skill · v2", size=6.0, anchor="end", color=MUTED)
        self.scene.path([(M, 62), (self.W - M, 62)], Style(stroke=GRID, lw=0.8))

    def estimate_apparatus_height(self) -> float:
        layer, _ = self.build_graph()
        groups = {}
        for e in self.ir.entities:
            groups.setdefault(layer[e.id], []).append(e)
        gap = 26.0 if len(self.ir.entities) <= 10 else 16.0
        hs = [sum(self.node_size(e)[1] for e in es) + gap * max(0, len(es) - 1) for es in groups.values()]
        iso = [e for e in self.ir.entities if not any(c.src == e.id or c.dst == e.id for c in self.ir.connections)]
        iso_h = 0.0
        if iso:
            w = self.node_size(iso[0])[0]
            per_row = max(1, int((self.W - 2 * M) // (w + 18)))
            rows = math.ceil(len(iso) / per_row)
            iso_h = rows * (self.node_size(iso[0])[1] + 6) + 14
        return (max(hs) if hs else 0.0) + iso_h + 34

    def build(self) -> Scene:
        self.header()
        nsteps = max([len(g.step_ids) for g in self.ir.stages] or [3])
        step_h = 40.0 if nsteps <= 5 else 32.0
        gap = 16.0
        route_h = 54 + nsteps * (step_h + gap)
        legend_h = 48.0
        app_top = 74.0
        foot = 18.0
        est = self.estimate_apparatus_height()
        avail = self.H - app_top - legend_h - foot - 8
        route_need = 54 + nsteps * (44 + gap)
        app_h = max(170.0, min(avail - route_need - 6, est + 10))
        spare = avail - app_h - route_need
        if spare > 0:
            app_h += spare * 0.5
            route_need += spare * 0.5
        route_top = app_top + app_h + 8
        route_h = self.H - legend_h - foot - route_top - 6
        self.place_apparatus(app_top, app_h)
        self.place_route(route_top, route_h)
        self.place_legend(self.H - legend_h + 4)
        self.scene.set_layer("footer")
        self.scene.text(M, self.H - 6,
                        "来源：case.json 与 task.md 原文；每条实体/连接/步骤均携带 JSON 指针与原文引文，"
                        "自检结果见 results/check_report.json。虚线 = 回流或跨层（方向按原文），无箭头线仅用于框线。",
                        size=5.7, color=MUTED)
        self.scene.meta = {
            "boxes": self.boxes, "ports": self.ports, "edges": self.edges,
            "step_boxes": self.step_boxes, "sections": self.sections,
            "kinds": sorted(getattr(self, "kinds_drawn", [])), "notes": self.notes,
            "canvas": (self.W, self.H),
        }
        return self.scene


def build_scene(ir: IR) -> Scene:
    return Layout(ir).build()
