# -*- coding: utf-8 -*-
"""模板探针：读出母版、版式、占位符结构，给版式分配角色，并核对继承关系。

交付里最关键的一条证据是「模板被真实套用」：新页必须来自模板的版式，
标题、正文、页脚、页码必须落在版式已有占位符上，位置与字号由版式继承，
而不是在空白页上摆文本框假装成模板。
"""
import re

from pptx.oxml.ns import qn

from geom import box, emu_to_pt

ROLE_RULES = (
    ("cover", r"封面|cover|title slide|首页|题名页"),
    ("closing", r"结束|谢谢|致谢|thank|closing|结论|end"),
    ("agenda", r"目录|agenda|content list|contents|outline|提纲"),
    ("section", r"章节|节标题|section|过渡|divider|分隔"),
    ("chart", r"图表|图示|chart|data|结果图"),
    ("twocol", r"两栏|双栏|two.?column|对比|并排"),
    ("content", r"内容|正文|content|body|标题和内容"),
)


def _ph_type(ph):
    try:
        return str(ph.placeholder_format.type)
    except Exception:
        return "NONE"


def probe_layout(layout):
    phs = []
    for ph in layout.placeholders:
        b = box(ph)
        phs.append(
            {
                "idx": ph.placeholder_format.idx,
                "type": _ph_type(ph),
                "name": ph.name,
                "bbox_in": [round(emu_to_pt(v) / 72.0, 3) for v in b] if b else None,
                "has_prompt": bool(getattr(ph, "text", "").strip()),
            }
        )
    return {
        "name": layout.name,
        "placeholders": sorted(phs, key=lambda p: p["idx"]),
        "n_placeholders": len(phs),
    }


def score_role(layout, info):
    name = (layout.name or "").lower()
    types = [p["type"] for p in info["placeholders"]]
    score = {}
    for role, pat in ROLE_RULES:
        if re.search(pat, name, re.I):
            score[role] = score.get(role, 0) + 3
    has_title = any("TITLE" in t and "SUBTITLE" not in t for t in types)
    n_body = sum(1 for t in types if "BODY" in t or "OBJECT" in t)
    has_sub = any("SUBTITLE" in t for t in types)
    if has_title and has_sub and n_body == 0:
        score["cover"] = score.get("cover", 0) + 2
    if n_body >= 2:
        score["twocol"] = score.get("twocol", 0) + 2
    if has_title and n_body == 1:
        score["content"] = score.get("content", 0) + 2
    if has_title and n_body == 0 and not has_sub:
        score["section"] = score.get("section", 0) + 2
    return score


def probe(prs):
    masters = []
    for m in prs.slide_masters:
        masters.append(
            {
                "name": m.name,
                "n_layouts": len(m.slide_layouts),
                "layouts": [probe_layout(l) for l in m.slide_layouts],
            }
        )
    rows = []
    for idx, layout in enumerate(prs.slide_layouts):
        info = probe_layout(layout)
        rows.append({"index": idx, **info, "score": score_role(layout, info)})
    roles = {}
    for row in rows:
        best = max(row["score"].items(), key=lambda kv: kv[1])[0] if row["score"] else "content"
        row["role"] = best
        roles.setdefault(best, row["index"])
    return {
        "slide_size_in": [round(prs.slide_width / 914400, 3), round(prs.slide_height / 914400, 3)],
        "n_masters": len(masters),
        "masters": masters,
        "layouts": rows,
        "roles": roles,
    }


FALLBACK = {
    "cover": ("title_only", "content", "blank"),
    "agenda": ("content", "two_col", "blank"),
    "section": ("content", "blank"),
    "content": ("two_col", "section", "blank"),
    "twocol": ("content", "blank"),
    "chart": ("content", "two_col", "blank"),
    "closing": ("content", "section", "blank"),
}


def pick_layout(prs, role, probe_info=None):
    """按角色取版式；模板缺该版式时按角色回退表逐级退让，并记录回退原因。"""
    info = probe_info or probe(prs)
    roles = info["roles"]
    if role in roles:
        idx = roles[role]
        return prs.slide_layouts[idx], {"requested": role, "used": role, "index": idx, "fallback": False}
    for alt in FALLBACK.get(role, ("content", "blank", "section")):
        if alt in roles:
            idx = roles[alt]
            return prs.slide_layouts[idx], {
                "requested": role,
                "used": alt,
                "index": idx,
                "fallback": True,
                "reason": f"模板无 {role} 版式，回退到 {alt}",
            }
    return prs.slide_layouts[0], {
        "requested": role,
        "used": "first",
        "index": 0,
        "fallback": True,
        "reason": "模板无可识别版式，回退到第一个版式",
    }


def _explicit_xfrm(shape):
    sp = shape._element
    spPr = sp.find(qn("p:spPr"))
    if spPr is None:
        return False
    return spPr.find(qn("a:xfrm")) is not None


def binding_report(slide):
    """逐形状核对：是否占位符、来自哪个版式、位置是否继承（未显式覆盖）。"""
    layout = slide.slide_layout
    lph = {ph.placeholder_format.idx: ph for ph in layout.placeholders}
    rows = []
    for sh in slide.shapes:
        if not sh.is_placeholder:
            rows.append({"name": sh.name, "placeholder": False, "source": "free_shape"})
            continue
        idx = sh.placeholder_format.idx
        rows.append(
            {
                "name": sh.name,
                "placeholder": True,
                "idx": idx,
                "on_layout": idx in lph,
                "position_inherited": not _explicit_xfrm(sh),
            }
        )
    n = len(rows) or 1
    ph_rows = [r for r in rows if r.get("placeholder")]
    return {
        "layout": layout.name,
        "shapes": rows,
        "placeholder_ratio": round(len(ph_rows) / n, 3),
        "on_layout_ratio": round(len(ph_rows) / n, 3),
        "placeholder_on_layout": round(
            sum(1 for r in ph_rows if r.get("on_layout")) / max(len(ph_rows), 1), 3
        ),
        "inherit_position_ratio": round(
            sum(1 for r in rows if r.get("position_inherited")) / max(sum(1 for r in rows if r.get("placeholder")), 1), 3
        ),
    }


def find_placeholder(slide, idx=None, types=(), name_pat=None):
    for sh in slide.shapes:
        if not sh.is_placeholder:
            continue
        if idx is not None and sh.placeholder_format.idx == idx:
            return sh
        if types and any(t in str(sh.placeholder_format.type) for t in types):
            return sh
        if name_pat and re.search(name_pat, sh.name, re.I):
            return sh
    return None


def layout_body_boxes(layout, fallback):
    """版式的正文区与标题区，用于版心计算。"""
    title = body = None
    bodies = []
    for ph in layout.placeholders:
        b = box(ph)
        if not b:
            continue
        t = str(ph.placeholder_format.type)
        if "TITLE" in t and "SUBTITLE" not in t:
            title = b
        elif "BODY" in t or "OBJECT" in t:
            bodies.append(b)
    if bodies:
        body = bodies[0] if len(bodies) == 1 else None
    return {"title": title, "body": body, "bodies": bodies, "fallback": fallback}


def _find_ph(owner, keyword):
    for ph in owner.placeholders:
        if keyword in str(ph.placeholder_format.type):
            return ph
    return None


def ensure_chrome(slide, layout, master):
    """补齐页脚与页码占位符：优先用版式自带，其次从母版克隆其占位符 XML。

    这两类占位符在多数模板里只挂在母版上，新页不会自动带；直接写文本框会丢掉
    「页码是域、页脚继承母版位置」的性质。这里按 layout → master 的顺序取原始
    占位符并原样复制到本页，位置与字号继续由模板决定。
    """
    import copy

    from pptx.oxml.ns import qn as _qn

    out = {}
    step = 0
    for key, kw in (("footer", "FOOTER"), ("slidenum", "SLIDE_NUMBER")):
        if _find_ph(slide, kw) is not None:
            out[key] = "slide"
            continue
        src, where = _find_ph(layout, kw), "layout"
        if src is None:
            src, where = _find_ph(master, kw), "master"
        if src is None:
            out[key] = None
            continue
        el = copy.deepcopy(src._element)
        for c in el.iter(_qn("p:cNvPr")):
            step += 1
            c.set("id", str(640 + step + len(slide.shapes)))
        for f in el.findall(".//" + _qn("a:fld")):
            f.getparent().remove(f)
        for t in el.iter(_qn("a:t")):
            t.text = ""
        slide.shapes._spTree.append(el)
        out[key] = where
    return out
