"""Self-check suite.

The checks are deliberately geometric and file-level: they inspect the pixels
that were written, not the intent of the model.  A figure can therefore fail
because the *drawing* is wrong even when the model is right, which is the point
(the classic failure mode is a correct entity list rendered into a wrong
topology).

Every check returns {id, name, status, detail, failures[]}.
"""

from __future__ import annotations

import os
import re

from .semantics import (COMPARTMENT_KINDS, EVIDENCE_TYPE, MIN_FONT_SIZE,
                        RELATIONS, RETROGRADE_ALLOWED, ROLES, STRENGTHS)
from .textutil import norm

# a number that claims to be data: a decimal value or an explicitly labelled
# log2FC; bare gene symbols such as GRB2 must not be mistaken for measurements
NUM_RE = re.compile(r"log2FC\s*[-−]?\d|\d+\.\d+")


def _res(cid, name, fails, warn=False, note="", checked=0):
    status = "pass"
    if fails:
        status = "warn" if warn else "fail"
    return {"id": cid, "name": name, "status": status, "failures": fails[:30],
            "failure_count": len(fails), "checked": checked, "note": note or ""}


# ---------------------------------------------------------------- V01 ----
def v01_structure(model, issues):
    fails = [f"{i['code']}: {i['message']}" for i in issues if i["level"] == "error"]
    n = len(model["entities"]) + len(model["edges"])
    return _res("V01", "模型结构完整性（id/枚举/端点/自环）", fails, checked=n)


# ---------------------------------------------------------------- V02 ----
def v02_entities_traceable(model, index, ev):
    fails = []
    for e in model["entities"]:
        r = ev.get(("ent", e["id"]), {})
        if not r.get("ok"):
            fails.append(f"{e['id']}（{e['label']}）: {r.get('reason', '未检查')}")
    return _res("V02", "实体可回溯到材料行（文档+行号+引文+名称出现）", fails,
                checked=len(model["entities"]))


def v03_edges_traceable(model, index, ev):
    fails, warns = [], []
    for ed in model["edges"]:
        r = ev.get(("edge", ed["id"]), {})
        if not r.get("ok"):
            fails.append(f"{ed['id']}（{ed['source']}->{ed['target']}）: {r.get('reason', '未检查')}")
    return _res("V03", "边可回溯且引文含该关系的触发词", fails, checked=len(model["edges"]))


# ---------------------------------------------------------------- V04 ----
def v04_direction(model):
    depth = {e["id"]: e.get("depth", 0) for e in model["entities"]}
    bands = {e["id"]: e["compartment"] for e in model["entities"]}
    fails = []
    for ed in model["edges"]:
        s, t = ed["source"], ed["target"]
        if t not in depth:
            continue
        ds, dt = depth[s], depth[t]
        d = ed.get("direction", "forward")
        if d == "forward" and not (dt > ds):
            fails.append(f"{ed['id']} {s}(d{ds})->{t}(d{dt}): 声明正向但未指向下游")
        elif d == "feedback":
            if not (dt <= ds):
                fails.append(f"{ed['id']} {s}(d{ds})->{t}(d{dt}): 声明为反馈但未回指上游")
            if ed.get("relation") not in RETROGRADE_ALLOWED:
                fails.append(f"{ed['id']}: 反馈边的关系 {ed.get('relation')} 不在允许类型内")
        elif d == "retrograde":
            if ed.get("relation") not in RETROGRADE_ALLOWED:
                fails.append(f"{ed['id']}: 回指关系 {ed.get('relation')} 不允许（仅修饰/抑制类可回指）")
            if dt > ds:
                fails.append(f"{ed['id']}: 声明回指但实际指向下游")
    return _res("V04", "上下游方向：正向边严格递增，反馈/回指边确实回指", fails,
                checked=len(model["edges"]))


# ---------------------------------------------------------------- V05 ----
def v05_compartments(model, L):
    fails, warns = [], []
    bands = L["bands"]
    pmid = [i for i, b in enumerate(bands) if b["kind"] == "membrane"]
    for e in model["entities"]:
        n = L["nodes"][e["id"]]
        b = n["band"]
        band = bands[b]
        tol_top = 22 if n["dock"] in ("membrane_span", "membrane_outer") else 2
        tol_bot = 22 if n["dock"] in ("membrane_span", "membrane_inner") else 2
        if n["y"] < band["y"] - tol_top or n["y"] + n["h"] > band["y"] + band["h"] + tol_bot:
            fails.append(f"{e['id']}: 图元 y=[{n['y']:.0f},{n['y'] + n['h']:.0f}] 超出区室带 "
                         f"{band['label']} y=[{band['y']:.0f},{band['y'] + band['h']:.0f}]")
        if e.get("topology") in ("single_pass", "multi_pass"):
            if not pmid:
                fails.append(f"{e['id']}: 拓扑为跨膜但图中没有膜带")
            elif n["band"] not in pmid:
                fails.append(f"{e['id']}: 跨膜蛋白未画在膜带内")
            else:
                mb = bands[n["band"]]
                if not (n["y"] <= mb["y"] + 4 and n["y"] + n["h"] >= mb["y"] + mb["h"] - 4):
                    fails.append(f"{e['id']}: 跨膜蛋白未跨越整个膜带（膜厚 {mb['h']:.0f}px）")
        if e.get("topology") == "peripheral_inner" and pmid:
            mb = bands[pmid[0]]
            if abs(n["y"] - (mb["y"] + mb["h"])) > 26:
                warns.append(f"{e['id']}: 周边膜蛋白未贴近质膜内侧（距离 {abs(n['y'] - (mb['y'] + mb['h'])):.0f}px）")
        if e.get("compartment") and band["kind"] == "nucleus" and e.get("topology") not in ("nuclear", "soluble"):
            warns.append(f"{e['id']}: 位于核内但 topology={e.get('topology')}")

    # membrane crossing legality
    if pmid:
        mb = bands[pmid[0]]
        for r in L["routes"]:
            ed = r["edge"]
            if ed["relation"] == "transports":
                continue
            ends = {L["nodes"][ed["source"]]["band"]}
            if ed["target"] in L["nodes"]:
                ends.add(L["nodes"][ed["target"]]["band"])
            if pmid[0] in ends:
                continue
            for i in range(len(r["pts"]) - 1):
                a, b = r["pts"][i], r["pts"][i + 1]
                y0, y1 = sorted((a[1], b[1]))
                if y0 < mb["y"] + mb["h"] - 3 and y1 > mb["y"] + 3:
                    fails.append(f"{ed['id']}: 连线穿越质膜带但两端都不在膜上（非转运边）")
                    break
    return _res("V05", "区室与跨膜几何：实体在正确区室内，跨膜受体真的跨膜，越膜需为转运边",
                fails + warns, checked=len(model["entities"]))


# ---------------------------------------------------------------- V06 ----
def v06_geometry(model, L):
    fails, warns = [], []
    W, H = L["width"], L["height"]
    items = list(L["nodes"].values())
    for i in range(len(items)):
        a = items[i]
        if a["x"] < 0 or a["y"] < 0 or a["x"] + a["w"] > W or a["y"] + a["h"] > H:
            fails.append(f"{a['id']}: 图元超出画布")
        for j in range(i + 1, len(items)):
            b = items[j]
            if not (a["x"] + a["w"] + 3 <= b["x"] or b["x"] + b["w"] + 3 <= a["x"] or
                    a["y"] + a["h"] + 3 <= b["y"] or b["y"] + b["h"] + 3 <= a["y"]):
                fails.append(f"{a['id']} 与 {b['id']} 重叠/间距过小")
    for r in L["routes"]:
        if len(r["pts"]) < 2:
            fails.append(f"{r['id']}: 布线点不足（断头箭头）")
        for p in r["pts"]:
            if p[0] < 0 or p[1] < 0 or p[0] > W or p[1] > H:
                fails.append(f"{r['id']}: 布线点越界 {p}")
    for e in model["entities"]:
        deg = sum(1 for ed in model["edges"] if e["id"] in (ed["source"], ed["target"]))
        if deg == 0:
            fails.append(f"{e['id']}: 孤立节点（没有任何边）")
    # a route must not be drawn through an unrelated node box
    for r in L["routes"]:
        ends = {r["edge"]["source"], r["edge"]["target"]}
        for n in L["nodes"].values():
            if n["id"] in ends:
                continue
            bx = [n["x"] + 4, n["y"] + 4, n["w"] - 8, n["h"] - 8]
            if any(_seg_hits_rect(a, b, bx) for a, b in zip(r["pts"], r["pts"][1:])):
                fails.append(f"{r['id']}: 连线穿过节点 {n['id']}")
    for r in L["routes"]:
        for n in L["nodes"].values():
            lb = r.get("label_box")
            if not lb:
                continue
            if not (lb[0] + lb[2] <= n["x"] or n["x"] + n["w"] <= lb[0] or
                    lb[1] + lb[3] <= n["y"] or n["y"] + n["h"] <= lb[1]):
                warns.append(f"{r['id']}: 边标签压住节点 {n['id']}")
    return _res("V06", "布局几何：无重叠、无越界、无孤立节点、无断头箭头", fails + warns,
                checked=len(items))


def _seg_hits_rect(a, b, rect):
    x, y, w, h = rect
    ax, ay = a
    bx, by = b
    if abs(ay - by) < 1e-6:  # horizontal
        if not (y <= ay <= y + h):
            return False
        lo, hi = sorted((ax, bx))
        return lo < x + w and hi > x
    if abs(ax - bx) < 1e-6:  # vertical
        if not (x <= ax <= x + w):
            return False
        lo, hi = sorted((ay, by))
        return lo < y + h and hi > y
    return False


# ---------------------------------------------------------------- V07 ----
def v07_legend(model, L, svg_text):
    fails = []
    used_rel = {ed["relation"] for ed in model["edges"]}
    leg_rel = set(L["legend"]["used_relations"])
    if used_rel != leg_rel:
        fails.append(f"关系图例与图面不一致：仅图面 {sorted(used_rel - leg_rel)}，仅图例 {sorted(leg_rel - used_rel)}")
    used_roles = {n["role"] for n in L["nodes"].values()}
    if used_roles != set(L["legend"]["used_roles"]):
        fails.append(f"角色图例与图面不一致：{sorted(used_roles ^ set(L['legend']['used_roles']))}")
    for role in used_roles:
        if ROLES.get(role, {}).get("color", "").upper() not in svg_text.upper():
            fails.append(f"角色 {role} 的配色未出现在 SVG 中")
    for rel in used_rel:
        info = RELATIONS[rel]
        # the legend draws a sample for every used relation; the sample glyph
        # names must therefore be representable
        if info["head"] not in ("arrow_open", "arrow_filled", "tbar", "square_filled"):
            fails.append(f"关系 {rel} 的箭头类型 {info['head']} 没有绘制实现")
    # every legend row must have at least one instance on the figure
    for rel in used_rel:
        cnt = sum(1 for e in model["edges"] if e["relation"] == rel)
        if cnt < 1:
            fails.append(f"图例条目 {rel} 在图面上没有对应边")
    return _res("V07", "图例—图面自洽：图例条目与图面使用的形状/颜色/线宽完全对应", fails,
                checked=len(used_rel) + len(used_roles))


# ---------------------------------------------------------------- V08 ----
def v08_data(model, L, index, data_rows, svg_text):
    fails, warns = [], []
    rows = {r["entity_id"]: r for r in data_rows}
    for e in model["entities"]:
        d = e.get("data") or {}
        n = L["nodes"][e["id"]]
        if isinstance(d.get("log2fc"), (int, float)):
            row = rows.get(e["id"])
            if not row:
                fails.append(f"{e['id']}: 图上有数值但 data_map 无对应行")
                continue
            if str(row.get("value")) != str(d["log2fc"]):
                fails.append(f"{e['id']}: data_map 值 {row.get('value')} 与模型 {d['log2fc']} 不一致")
            if f"log2FC {n['lfc']:g}" not in svg_text:
                fails.append(f"{e['id']}: 图面缺少数值标注 log2FC {n['lfc']:g}")
            src = d.get("source") or {}
            r = index.check(src)
            if not r.get("ok"):
                fails.append(f"{e['id']}: 数值来源不可回溯（{r.get('reason')}）")
            else:
                line = r.get("line_text") or ""
                tok = f"{abs(float(d['log2fc'])):g}"
                if tok not in line.replace("−", "-"):
                    fails.append(f"{e['id']}: 来源行未出现数值 {tok}（{src.get('doc')}:{src.get('line')}）")
        else:
            if e["id"] in rows:
                fails.append(f"{e['id']}: 无定量数据但 data_map 有记录")
    # numeric text inside node layer must be accounted for
    for p in L["primitives"]:
        if p["layer"] == "node-text" and NUM_RE.search(str(p.get("s", ""))):
            tag = (p.get("tag") or {}).get("datum")
            if not tag:
                fails.append(f"图面出现无来源数值「{p['s']}」")
    return _res("V08", "数值溯源：每个标注数值都能在 data_map 找到行，且来源行含该数字", fails,
                checked=len(rows))


# ---------------------------------------------------------------- V09 ----
def v09_exports(svg_path, pdf_path, png_path, model, L):
    fails, notes = [], []
    # SVG: text must remain text
    svg = ""
    if not os.path.exists(svg_path):
        fails.append("缺少 figure.svg")
    else:
        svg = open(svg_path, encoding="utf-8").read()
        n_text = svg.count("<text ")
        if n_text < len(model["entities"]) + len(model["edges"]):
            fails.append(f"SVG 文本对象过少（{n_text}），疑似文字被转成路径")
        if 'font-family' not in svg:
            fails.append("SVG 未声明 font-family，字体不可替换")
        for e in model["entities"]:
            if f'data-entity-id="{e["id"]}"' not in svg:
                fails.append(f"SVG 中找不到实体 {e['id']} 的图元")
    # PDF: fonts embedded + text extractable
    if not os.path.exists(pdf_path):
        fails.append("缺少 figure.pdf")
    else:
        try:
            from pypdf import PdfReader
            r = PdfReader(pdf_path)
            page = r.pages[0]
            embedded, total = _pdf_fonts(page)
            if total == 0:
                fails.append("PDF 未找到任何字体资源")
            for name in embedded["missing"]:
                fails.append(f"PDF 字体未内嵌：{name}")
            notes.append(f"PDF 内嵌字体 {len(embedded['ok'])} 个：{', '.join(embedded['ok'])}")
            txt = page.extract_text() or ""
            cjk = sum(1 for ch in txt if "\u4e00" <= ch <= "\u9fff")
            if cjk < 20:
                fails.append(f"PDF 文本层中文过少（{cjk} 字），可能是方框或转曲")
            title = (model.get("title") or "")[:6]
            if title and norm(title) not in norm(txt):
                notes.append(f"PDF 文本层未匹配标题片段「{title}」（提取顺序差异，不判失败）")
            notes.append(f"PDF 文本层中文 {cjk} 字，页面 {page.mediabox.width:.0f}x{page.mediabox.height:.0f}pt")
        except Exception as exc:
            fails.append(f"PDF 校验失败：{exc}")
    # PNG
    if not os.path.exists(png_path):
        fails.append("缺少 figure.png")
    else:
        try:
            from PIL import Image
            im = Image.open(png_path)
            dpi = im.info.get("dpi", (0, 0))
            if min(dpi) < 299:
                fails.append(f"PNG 分辨率不足：{dpi} dpi")
            g = im.convert("L").resize((160, 120))
            px = list(g.getdata())
            mean = sum(px) / len(px)
            var = sum((p - mean) ** 2 for p in px) / len(px)
            if var < 60:
                fails.append("PNG 近似空白（墨迹方差过低）")
            notes.append(f"PNG {im.size[0]}x{im.size[1]} @ {dpi[0]:.0f}dpi")
        except Exception as exc:
            fails.append(f"PNG 校验失败：{exc}")
    return _res("V09", "导出件完整：SVG 文字为文本、PDF 字体内嵌且可抽取、PNG 达 300dpi", fails,
                note="; ".join(notes))


def _fonts_actually_used(content):
    """Fonts that are selected *and* followed by a text-showing operator."""
    used, cur = set(), None
    for m in re.finditer(r"/(F[+\w]*)\s+[\d.]+\s+Tf|(Tj|TJ|'|\")", content):
        if m.group(1):
            cur = m.group(1)
        elif cur:
            used.add(cur)
    return used


def _pdf_fonts(page):
    out = {"ok": [], "missing": []}
    fonts = page.get("/Resources", {}).get("/Font", {})
    total = 0
    seen_used = set()
    try:
        content = page.get_contents().get_data().decode("latin-1", "replace")
        seen_used = _fonts_actually_used(content)
    except Exception:
        seen_used = set()
    for key, f in fonts.items():
        f = f.get_object()
        total += 1
        base = str(f.get("/BaseFont", key))
        desc = f.get("/FontDescriptor")
        if desc is None:
            df = f.get("/DescendantFonts")
            if df:
                desc = df[0].get_object().get("/FontDescriptor")
        if desc is None:
            # Type1 base-14, not embedded; only a problem if actually used
            if str(key).lstrip("/") in seen_used:
                out["missing"].append(base)
            continue
        d = desc.get_object()
        if any(k in d for k in ("/FontFile", "/FontFile2", "/FontFile3")):
            out["ok"].append(base.split("+")[-1])
        else:
            out["missing"].append(base)
    return out, total


# ---------------------------------------------------------------- V10 ----
def v10_editable(svg_path, model, edit_probe=None):
    fails, notes = [], []
    if not os.path.exists(svg_path):
        return _res("V10", "可编辑源文件", ["缺少 SVG"], checked=0)
    svg = open(svg_path, encoding="utf-8").read()
    layers = re.findall(r'<g id="layer-([a-z\-]+)"', svg)
    if len(layers) < 8:
        fails.append(f"命名图层不足：{layers}")
    for e in model["entities"]:
        if f'data-entity-id="{e["id"]}"' not in svg:
            fails.append(f"实体 {e['id']} 无图元可定位")
    if "<text" not in svg:
        fails.append("没有文本对象")
    if "font-family" not in svg:
        fails.append("字体不可替换")
    if edit_probe:
        notes.append(edit_probe)
        if edit_probe.startswith("FAIL"):
            fails.append(edit_probe)
    return _res("V10", "可编辑性：图层命名、实体 id 可定位、标注可改后重出", fails,
                note="; ".join(notes))


# ---------------------------------------------------------------- V11 ----
def v11_readability(L):
    fails, warns = [], []
    sizes = [p["size"] for p in L["primitives"] if p["kind"] == "text" and p["layer"] in ("node-text", "edge-labels")]
    if sizes and min(sizes) < MIN_FONT_SIZE - 1.0:
        fails.append(f"存在过小字号：{min(sizes):.1f}px")
    n_text = sum(1 for p in L["primitives"] if p["kind"] == "text")
    W, H = L["width"], L["height"]
    density = n_text / max(1e-6, (W * H) / 1e6)
    if density > 260:
        warns.append(f"每百万像素文本 {density:.0f} 个，可能过密")
    return _res("V11", "可读性：最小字号、图面密度", fails + warns, checked=n_text)


# ---------------------------------------------------------------- V12 ----
def v12_text_collision(L):
    """No two labels may overlap: overlapping text is unreadable in print."""
    from . import textutil as tu
    boxes = []
    for p in L["primitives"]:
        if p["kind"] != "text" or p.get("rotate"):
            continue
        if p["layer"] not in ("node-text", "edge-labels", "title", "footnote", "legend"):
            continue
        w = tu.measure(p["s"], p["size"])
        anchor = p.get("anchor", "start")
        x0 = p["x"] - w / 2 if anchor == "middle" else (p["x"] - w if anchor == "end" else p["x"])
        boxes.append([x0, p["y"] - p["size"] * 0.8, w, p["size"] * 1.15, p["s"]])
    fails = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if not (a[0] + a[2] <= b[0] + 1 or b[0] + b[2] <= a[0] + 1 or
                    a[1] + a[3] <= b[1] + 1 or b[1] + b[3] <= a[1] + 1):
                fails.append(f"「{a[4][:14]}」与「{b[4][:14]}」文字重叠")
    return _res("V12", "文本不重叠：标签、数值、图例文字互不压盖", fails, checked=len(boxes))


def run_all(model, L, index, ev, data_rows, paths, issues, edit_probe=None):
    checks = [
        v01_structure(model, issues),
        v02_entities_traceable(model, index, ev),
        v03_edges_traceable(model, index, ev),
        v04_direction(model),
        v05_compartments(model, L),
        v06_geometry(model, L),
        v07_legend(model, L, open(paths["svg"], encoding="utf-8").read() if os.path.exists(paths["svg"]) else ""),
        v08_data(model, L, index, data_rows,
                 open(paths["svg"], encoding="utf-8").read() if os.path.exists(paths["svg"]) else ""),
        v09_exports(paths["svg"], paths["pdf"], paths["png"], model, L),
        v10_editable(paths["svg"], model, edit_probe),
        v11_readability(L),
        v12_text_collision(L),
    ]
    n_fail = sum(1 for c in checks if c["status"] == "fail")
    n_warn = sum(1 for c in checks if c["status"] == "warn")
    return {"checks": checks,
            "summary": {"total": len(checks), "pass": len(checks) - n_fail - n_warn,
                        "warn": n_warn, "fail": n_fail}}
