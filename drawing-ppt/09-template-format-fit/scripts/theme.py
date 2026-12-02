# -*- coding: utf-8 -*-
"""主题继承：让新写入的文本引用模版主题字体与主题色，而不是硬编码字体名。

为什么必须这样做：模板换主题（或换字体方案）时，硬编码 "Microsoft YaHei" 的文本
不会跟着变，导出的 PDF 就会出现字体回退与版式错乱；引用 "+mn-lt / +mj-lt" 的文本
由主题驱动，母版、版式、正文三者保持同一条继承链，可被 openxml 直接核对。
"""
from lxml import etree

from pptx.oxml.ns import qn

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS = {"a": A_NS}

FONT_REF = {"major": ("+mj-lt", "+mj-ea", "+mj-cs"), "minor": ("+mn-lt", "+mn-ea", "+mn-cs")}


def theme_parts(prs):
    out = []
    for part in prs.part.package.iter_parts():
        if str(part.partname).startswith("/ppt/theme/"):
            out.append(part)
    return out


def _text(el, path):
    node = el.find(path, NS)
    return node.get("typeface") if node is not None else None


def theme_info(prs):
    """读主题的字体方案与配色方案；读不到时返回 None 字段而不是编造。"""
    parts = theme_parts(prs)
    info = {"count": len(parts), "fonts": {}, "colors": {}}
    if not parts:
        return info
    root = etree.fromstring(parts[0].blob)
    for role in ("major", "minor"):
        base = f".//a:fontScheme/a:{role}Font"
        info["fonts"][role] = {
            "latin": _text(root, base + "/a:latin"),
            "ea": _text(root, base + "/a:ea"),
            "cs": _text(root, base + "/a:cs"),
        }
    scheme = root.find(".//a:clrScheme", NS)
    if scheme is not None:
        for slot in scheme:
            tag = etree.QName(slot).localname
            child = slot[0] if len(slot) else None
            if child is None:
                continue
            val = child.get("val") or child.get("lastClr")
            info["colors"][tag] = val
    return info


def apply_theme_font(run, role="minor"):
    """把 run 的字体改为主题引用，保留主题继承链。"""
    latin, ea, cs = FONT_REF.get(role, FONT_REF["minor"])
    rPr = run._r.get_or_add_rPr()
    for tag, face in (("a:latin", latin), ("a:ea", ea), ("a:cs", cs)):
        for old in rPr.findall(qn(tag)):
            rPr.remove(old)
        el = etree.SubElement(rPr, qn(tag))
        el.set("typeface", face)


def apply_scheme_color(run, key="tx1"):
    """把 run 的颜色改为主题色引用（schemeClr），移除原有 solidFill。"""
    rPr = run._r.get_or_add_rPr()
    for old in rPr.findall(qn("a:solidFill")):
        rPr.remove(old)
    sf = etree.Element(qn("a:solidFill"))
    clr = etree.SubElement(sf, qn("a:schemeClr"))
    clr.set("val", key)
    idx = 1 if rPr.find(qn("a:ln")) is not None else 0
    rPr.insert(idx, sf)


def apply_bold(run, on=True):
    run.font.bold = bool(on)


def style_run(run, role="minor", color="tx1", bold=False, size=None):
    if size:
        run.font.size = size
    apply_theme_font(run, role)
    apply_scheme_color(run, color)
    apply_bold(run, bold)


def font_audit(prs):
    """统计全册字体来源：主题引用 / 硬编码 / 未设置（继承）。"""
    ref, hard, inherit, sizes = 0, {}, 0, {}
    for slide in prs.slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    rPr = run._r.find(qn("a:rPr"))
                    face = None
                    if rPr is not None:
                        lat = rPr.find(qn("a:latin"))
                        if lat is not None:
                            face = lat.get("typeface")
                    if face is None:
                        inherit += 1
                    elif face.startswith("+"):
                        ref += 1
                    else:
                        hard[face] = hard.get(face, 0) + 1
                    pt = run.font.size.pt if run.font.size else None
                    if pt:
                        sizes[pt] = sizes.get(pt, 0) + 1
    total = ref + inherit + sum(hard.values())
    return {
        "runs": total,
        "theme_ref": ref,
        "hardcoded": hard,
        "inherited": inherit,
        "theme_ref_ratio": round(ref / total, 4) if total else 0.0,
        "font_sizes": {str(k): v for k, v in sorted(sizes.items(), reverse=True)},
    }
